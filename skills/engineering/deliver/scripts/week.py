#!/usr/bin/env python3
"""Where the account's Claude usage went over a window, by kind of session and by agent role.

Usage:
  week.py [--since <ISO time>] [--until <ISO time>] [--projects <dir>] [--json]

cost.py costs one batch; this costs everything every session on the machine ran, so the weekly
limit can be traced to who spent it (ADR 0012). The window defaults to the current weekly window:
from the saved reading's reset (`usage.py`'s file) less seven days, to now; with no saved reading,
the last seven days. It reads every transcript under ~/.claude/projects (--projects sets another
directory) and counts each API call stamped inside the window once, weighted as cost.py weighs it
(opus-eq).

Top-level sessions (`<project>/<session id>.jsonl`) are sorted by what they ran:
  goal session   the session invoked `pursue`
  deliver run    it invoked `deliver` and not `pursue`
  assist         it invoked `assist`
  claude -p      it ran headless (`entrypoint` sdk-cli): usage readings, assist sweeps, connector calls
  interactive    anything else
Agents (`<session id>/subagents/**/agent-<id>.jsonl`) go by the agent type in their `.meta.json`. A
workflow agent with no type whose label holds ` · ` is the review wrapper for the second model
(ADR 0011); Codex's own tokens are in no transcript here. Each agent row also says how much of it
ran under goal sessions.

Columns: opus-eq in millions, its share of the window's total, the share of it that is output
(what a lower effort mostly cuts; ADR 0012), and the prompt size per call: the median and the
largest for top-level sessions, the median of each agent's largest for agents. A prompt here is
input plus cache reads plus cache writes, which is what every call pays to re-read.
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import usage  # noqa: E402
from cost import WEIGHTS, call_opus_eq, iter_usage, model_factor  # noqa: E402

SKILL_KINDS = (("pursue", "goal session"), ("deliver", "deliver run"), ("assist", "assist"))
COMMAND = re.compile(r"<command-name>/?([\w:-]+)</command-name>")


def window(since: str | None, until: str | None, now: datetime) -> tuple[str, str]:
    """The window as ISO strings in UTC, defaulting to the current weekly window."""
    end = datetime.fromisoformat(until) if until else now
    if since:
        start = datetime.fromisoformat(since)
    else:
        saved = usage.load_saved()
        resets = usage.parse(saved["resetsAt"]) if saved else None
        start = resets - timedelta(days=7) if resets and resets > now else now - timedelta(days=7)
    return usage.stamp(start), usage.stamp(end)


def top_kind(path: Path) -> str:
    """What a top-level session ran, from the skills and commands it invoked and its entrypoint."""
    skills: set[str] = set()
    entry = None
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            if '"Skill"' not in line and "command-name" not in line and entry is not None:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(event, dict):
                continue
            entry = entry or event.get("entrypoint")
            content = (event.get("message") or {}).get("content") if isinstance(event.get("message"), dict) else None
            for block in content if isinstance(content, list) else [content]:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
                    skills.add(str((block.get("input") or {}).get("skill", "")))
                text = block.get("text") if isinstance(block, dict) else block
                if isinstance(text, str):
                    skills.update(COMMAND.findall(text))
    for skill, kind in SKILL_KINDS:
        if any(name == skill or name.startswith(f"{skill}:") or name.endswith(f":{skill}") for name in skills):
            return kind
    return "claude -p" if entry == "sdk-cli" else "interactive"


def agent_role(transcript: Path) -> str:
    meta_path = transcript.with_name(transcript.stem + ".meta.json")
    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    kind = meta.get("agentType") or "workflow-subagent"
    if kind == "workflow-subagent" and " · " in str(meta.get("description") or ""):
        return "review wrapper (second model)"
    return kind


def blank() -> dict:
    return {"count": 0, "calls": 0, "opus_eq": 0.0, "output": 0.0, "prompts": [], "under_goal": 0.0}


def add_calls(row: dict, path: Path, span: tuple[str, str], per_call: bool) -> float:
    """Add a transcript's calls in the window to a row; returns its opus-eq (0 when it had none)."""
    calls = list(iter_usage(path, span))
    if not calls:
        return 0.0
    spent = 0.0
    prompts = []
    for model_id, inp, cread, cwrite, out in calls:
        spent += call_opus_eq(model_id, inp, cread, cwrite, out)
        row["output"] += out * WEIGHTS["output"] * model_factor(model_id, inp + cread + cwrite)
        prompts.append(inp + cread + cwrite)
    row["count"] += 1
    row["calls"] += len(calls)
    row["opus_eq"] += spent
    row["prompts"] += prompts if per_call else [max(prompts)]
    return spent


def split(projects: Path, span: tuple[str, str]) -> dict:
    tops: dict[str, dict] = defaultdict(blank)
    agents: dict[str, dict] = defaultdict(blank)
    for project in sorted(p for p in projects.iterdir() if p.is_dir()):
        for session in sorted(project.glob("*.jsonl")):
            kind = top_kind(session)
            add_calls(tops[kind], session, span, per_call=True)
            for transcript in sorted((project / session.stem / "subagents").rglob("agent-*.jsonl")):
                role = agent_role(transcript)
                spent = add_calls(agents[role], transcript, span, per_call=False)
                if kind == "goal session":
                    agents[role]["under_goal"] += spent
    total = sum(r["opus_eq"] for r in (*tops.values(), *agents.values()))
    return {"since": span[0], "until": span[1], "total": total,
            "top": {k: v for k, v in tops.items() if v["count"]}, "agents": {k: v for k, v in agents.items() if v["count"]}}


def millions(x: float) -> str:
    return f"{x / 1e6:.1f}"


def thousands(xs: list[int], pick) -> str:
    return f"{pick(xs) / 1000:.0f}k" if xs else "-"


def render(result: dict) -> str:
    total = result["total"] or 1.0
    lines = [f"Claude usage {result['since']} to {result['until']}: {millions(result['total'])}M opus-eq."]
    saved = usage.load_saved()
    if saved and usage.parse(saved["resetsAt"]) > datetime.now(timezone.utc):
        lines.append(f"Weekly reading {float(saved['weekly']):g}%, resets {usage.local(saved['resetsAt'])} "
                     f"(read {usage.ago(usage.age_of(saved, datetime.now(timezone.utc)))}).")

    def share(row: dict) -> str:
        return f"{100 * row['opus_eq'] / total:.1f}%"

    def out_share(row: dict) -> str:
        return f"{100 * row['output'] / row['opus_eq']:.0f}%" if row["opus_eq"] else "-"

    lines += ["", "| Top-level session | Sessions | Calls | Opus-eq (M) | Share | Output | Median prompt | Largest prompt |",
              "|---|---|---|---|---|---|---|---|"]
    for kind, row in sorted(result["top"].items(), key=lambda kv: -kv[1]["opus_eq"]):
        lines.append(f"| {kind} | {row['count']} | {row['calls']} | {millions(row['opus_eq'])} | {share(row)} | "
                     f"{out_share(row)} | {thousands(row['prompts'], statistics.median)} | {thousands(row['prompts'], max)} |")
    lines += ["", "| Agent role | Agents | Calls | Opus-eq (M) | Share | Output | Under goal sessions (M) | Median largest prompt |",
              "|---|---|---|---|---|---|---|---|"]
    for role, row in sorted(result["agents"].items(), key=lambda kv: -kv[1]["opus_eq"]):
        lines.append(f"| {role} | {row['count']} | {row['calls']} | {millions(row['opus_eq'])} | {share(row)} | "
                     f"{out_share(row)} | {millions(row['under_goal'])} | {thousands(row['prompts'], statistics.median)} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--since", help="the window's start, an ISO time (default: the weekly window's start)")
    parser.add_argument("--until", help="the window's end, an ISO time (default: now)")
    parser.add_argument("--projects", type=Path, default=Path.home() / ".claude" / "projects")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if not args.projects.is_dir():
        sys.exit(f"no transcripts directory at {args.projects}")
    span = window(args.since, args.until, datetime.now(timezone.utc))
    result = split(args.projects, span)
    if args.json:
        for rows in (result["top"], result["agents"]):
            for row in rows.values():
                row["prompts"] = {"median": statistics.median(row["prompts"]), "max": max(row["prompts"])}
        print(json.dumps(result, indent=1))
    else:
        print(render(result))


if __name__ == "__main__":
    main()
