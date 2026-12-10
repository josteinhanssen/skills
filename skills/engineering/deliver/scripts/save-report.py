#!/usr/bin/env python3
"""Save a sub-agent's final message to a file, straight from its transcript.

Usage:
  save-report.py --agent <agent id> --out <path> [--heading "<prefix>"] [--section "<heading>"] [--reviewed-by] [--session-dir <dir>]
  save-report.py --run <workflow run id> --label <label> --out <path> [--heading "<prefix>"] [--section "<heading>"] [--reviewed-by]
  save-report.py --file <report> --out <path> [--heading "<prefix>"] [--section "<heading>"] [--reviewed-by]

The final reviewers return their findings as their last message, because the harness refuses
report files written by sub-agents. Copying that message into `findings-*.md` with a Write would
cost the orchestrator the whole report again as output tokens; this script copies it from
`<session dir>/subagents/agent-<id>.jsonl` instead, or from
`<session dir>/subagents/workflows/<run id>/agent-<id>.jsonl` for an agent that ran in a workflow.
Without --session-dir it looks the agent up under ~/.claude/projects/, preferring this session
($CLAUDE_CODE_SESSION_ID). With --run and --label it takes the agent of that label that finished in the
run, and prints its id; exit 1 when that agent is still running, failed or was killed.

An agent may hand its report back through a `SubagentHandback` tool call and then end with a
one-line summary. The report is then that call's `message`, so hand-backs come first: the message
saved is the last hand-back (for a resumed agent, its latest report), else the last assistant
message with text. With --heading it is the last one of those whose text starts with that prefix,
such as "# Correctness findings". A message's text blocks are joined as they stand. Prints the
path, the word count and the first line. Exit 1 when the transcript is missing or no message
matches.

With --section, such as "## Added tickets", only that section of the message is saved: its heading
line and everything after it up to the next heading of the same or a higher level. Headings inside
code fences don't count. Exit 1 when the message has no such section; for an agent that writes the
section only when it has something in it, that means it had nothing.

With --reviewed-by, a review's report records the model that reviewed (ADR 0011): a line
`Reviewed by: <model>` goes under the report's first line, with the model id of the agent's last
message, unless the report already has a `Reviewed by:` line. A report from the second model has
one, which `codex.py` wrote with the second model's id, so its Haiku wrapper's id never lands there.
The line it saved is printed.

With --file, the report comes from that file instead of a transcript: the report `codex.py review
--out` saved, so a second-model review is saved from what Codex wrote, not from the wrapper's copy
of it. --heading then checks that the file starts with that prefix, and --reviewed-by needs the
file's own `Reviewed by:` line, since no transcript names a model.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

from workflow import find_run_dir, run_agents


def find_transcript(agent: str, session_dir: str | None) -> Path | None:
    name = f"agent-{agent}.jsonl"
    places = (name, f"workflows/*/{name}")
    if session_dir:
        for place in places:
            for path in (Path(session_dir) / "subagents").glob(place):
                return path
        return None
    projects = Path.home() / ".claude" / "projects"
    session = os.environ.get("CLAUDE_CODE_SESSION_ID")
    for owner in ([session] if session else []) + ["*"]:
        for place in places:
            for path in projects.glob(f"*/{owner}/subagents/{place}"):
                return path
    return None


def agent_of_run(run: str, label: str) -> tuple[str, Path]:
    """The id and transcript of the one agent of that label that finished in the run."""
    run_dir = find_run_dir(run)
    if not run_dir:
        sys.exit(f"no workflow run {run} under ~/.claude/projects/")
    labelled = [a for a in run_agents(run_dir) if a["label"] == label]
    done = [a for a in labelled if a["status"] == "done" and a["agentId"]]
    if not labelled:
        sys.exit(f"run {run} has no agent labelled {label!r}")
    if not done:
        sys.exit(f"run {run}: {label} has not finished ({', '.join(a['status'] for a in labelled)}); no report saved")
    if len(done) > 1:
        sys.exit(f"run {run} has {len(done)} finished agents labelled {label!r}; pass --agent with one of their ids")
    return done[0]["agentId"], run_dir / f"agent-{done[0]['agentId']}.jsonl"


def last_model(path: Path) -> str | None:
    """The model id of the agent's last assistant message, such as `claude-opus-5-5`."""
    model = None
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("type") == "assistant" and isinstance(entry.get("message"), dict):
            model = entry["message"].get("model") or model
    return model


def with_reviewed_by(text: str, model: str) -> str:
    """The report with `Reviewed by: <model>` under its first line, set off by blank lines."""
    lines = text.splitlines()
    rest = lines[1:]
    return "\n".join([lines[0], "", f"Reviewed by: {model}"] + ([""] if rest and rest[0].strip() else []) + rest)


def reports(path: Path) -> tuple[list[str], list[str]]:
    """The agent's hand-back messages, and the text of each assistant message, both in order.

    One assistant message can span several JSONL lines."""
    handbacks: list[str] = []
    messages: dict[str, list[str]] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") or {}
        content = message.get("content")
        blocks = [c for c in content if isinstance(c, dict)] if isinstance(content, list) else []
        for block in blocks:
            if block.get("type") == "tool_use" and block.get("name") == "SubagentHandback":
                text = (block.get("input") or {}).get("message", "")
                if isinstance(text, str) and text.strip():
                    handbacks.append(text.strip("\n"))
        texts = [b.get("text", "") for b in blocks if b.get("type") == "text"]
        messages.setdefault(message.get("id") or f"line-{len(messages)}", []).extend(texts)
    joined = ("\n\n".join(b.strip("\n") for b in blocks if b.strip()) for blocks in messages.values())
    return handbacks, [text for text in joined if text]


def section(text: str, heading: str) -> str | None:
    """The part of text from the line that is exactly `heading` to the next heading at its level or higher."""
    want = heading.strip()
    level = len(want) - len(want.lstrip("#"))
    found: list[str] | None = None
    fence = None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped[:3] in ("```", "~~~"):
            if fence is None:
                fence = stripped[:3]
            elif stripped.startswith(fence) and not stripped.lstrip(fence[0]).strip():
                fence = None
        elif fence is None and stripped.startswith("#"):
            hashes = len(stripped) - len(stripped.lstrip("#"))
            if stripped[hashes:hashes + 1] in ("", " "):
                if found is not None and hashes <= level:
                    break
                if found is None and stripped == want:
                    found = [line]
                    continue
        if found is not None:
            found.append(line)
    return "\n".join(found).rstrip() if found else None


def read_transcript(transcript: Path, heading: str | None) -> str | None:
    """The agent's report: its last hand-back, else its last message with text; with heading, the last starting with it."""
    for candidates in reports(transcript):
        if heading:
            candidates = [m for m in candidates if m.lstrip().startswith(heading)]
        if candidates:
            return candidates[-1]
    return None


def read_file(path: Path, heading: str | None) -> str:
    try:
        text = path.read_text(encoding="utf-8").strip("\n")
    except FileNotFoundError:
        sys.exit(f"no report at {path}")
    if not text.strip() or (heading and not text.lstrip().startswith(heading)):
        sys.exit(f"{path} holds no report{f' starting with {heading!r}' if heading else ''}; nothing saved")
    return text


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--agent")
    parser.add_argument("--run")
    parser.add_argument("--label")
    parser.add_argument("--file", help="read the report from this file, such as the one `codex.py review --out` saved")
    parser.add_argument("--out", required=True)
    parser.add_argument("--heading", help="save the last message that starts with this text")
    parser.add_argument("--section", help="save only the section of the message under this heading, e.g. '## Added tickets'")
    parser.add_argument("--reviewed-by", action="store_true",
                        help="add a `Reviewed by: <model>` line under the first line, unless the report has one")
    parser.add_argument("--session-dir")
    args = parser.parse_args()
    if sum(map(bool, (args.agent, args.run, args.file))) != 1 or bool(args.run) != bool(args.label):
        parser.error("give --agent, --run with --label, or --file")
    if args.section is not None and not args.section.strip().startswith("#"):
        parser.error("--section takes a Markdown heading, such as '## Added tickets'")
    transcript = None
    if args.file:
        source = f"the report in {args.file}"
        text = read_file(Path(args.file), args.heading)
    else:
        if args.run:
            args.agent, transcript = agent_of_run(args.run, args.label)
            print(f"agent {args.agent}")
        else:
            transcript = find_transcript(args.agent, args.session_dir)
        if not transcript or not transcript.is_file():
            sys.exit(f"no transcript for agent {args.agent} under ~/.claude/projects/ (pass --session-dir)")
        source = f"agent {args.agent}"
        text = read_transcript(transcript, args.heading)
        if text is None:
            wanted = f"starting with {args.heading!r}" if args.heading else "with text"
            sys.exit(f"agent {args.agent} has no hand-back or message {wanted} ({transcript})")
    if args.section:
        text = section(text, args.section)
        if text is None:
            sys.exit(f"{source} has no {args.section.strip()!r} section; nothing saved")
    reviewed_by = None
    if args.reviewed_by:
        found = re.search(r"^Reviewed by:.*$", text, re.MULTILINE)
        if found:
            reviewed_by = found.group(0)
        else:
            model = last_model(transcript) if transcript else None
            if not model:
                sys.exit(f"{source} has no `Reviewed by:` line and no transcript names its model; nothing saved")
            text = with_reviewed_by(text, model)
            reviewed_by = f"Reviewed by: {model}"
    out = Path(args.out)
    replaced = " (replaced the existing file)" if out.exists() else ""
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text + "\n", encoding="utf-8")
    first = text.splitlines()[0][:100]
    print(f"saved {out}{replaced}: {len(text.split())} words; first line: {first}")
    if reviewed_by:
        print(reviewed_by)


if __name__ == "__main__":
    main()
