#!/usr/bin/env python3
"""Where this machine's Claude usage went over a window, by kind of session and by agent role.

Usage:
  week.py [--since <ISO time>] [--until <ISO time>] [--projects <dir>] [--json]

cost.py costs one batch; this costs everything every session on this machine ran, so the weekly
limit can be traced to who spent it (ADR 0012). Sessions on another machine (the user's Mac) are
in the weekly reading but not here. The window defaults to the current weekly window: from the
saved reading's reset (`usage.py`'s file) less seven days, to now; with no saved reading, the last
seven days. It reads every transcript under ~/.claude/projects (--projects sets another directory)
and counts each API call stamped inside the window once, weighted as cost.py weighs it (opus-eq).

Top-level sessions (`<project>/<session id>.jsonl`) are sorted by what they ran:
  goal session   the session invoked `pursue`
  deliver run    it invoked `deliver` and not `pursue`
  assist         it invoked `assist`
  claude -p      it ran headless (`entrypoint` sdk-cli): usage readings, assist sweeps, connector calls
  interactive    anything else
Agents (cost.py's `agent_transcripts`: `<session id>/subagents/`, its workflow runs, and temporary
`tasks/<id>.output` copies) go by the agent type in their `.meta.json`. A workflow agent with no
type whose label holds ` · ` is the review wrapper for the second model (ADR 0011); Codex's own
tokens are in no transcript here. Each agent row also says how much of it ran under goal sessions.

Columns: opus-eq in millions, its share of the window's total, the share of it that is output
(what a lower effort mostly cuts; ADR 0012), and the prompt size per call: the median and the
largest for top-level sessions, the median of each agent's largest for agents. A prompt here is
input plus cache reads plus cache writes, which is what every call pays to re-read.

Delivered tickets are counted from the deliver state files in the workspaces where goal sessions
and deliver runs worked (each one's `cwd`): every batch whose `closedAt` falls in the window, its
tickets counted as cost.py counts them. The last line divides by them: orchestration (goal sessions
and deliver runs themselves) and everything under them, per delivered ticket.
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
from cost import agent_transcripts, instant, iter_usage, ticket_count  # noqa: E402

SKILL_KINDS = (("pursue", "goal session"), ("deliver", "deliver run"), ("assist", "assist"))
ORCHESTRATING = ("goal session", "deliver run")
COMMAND = re.compile(r"<command-name>/?([\w:-]+)</command-name>")
STATE_FILES = (".deliver*/state*.json", ".deliver*/archive/*/state*.json", ".deliver-*/.deliver/state*.json",
               ".deliver*/goals/*/roots/*/.deliver/state.json")


def window(since: str | None, until: str | None, now: datetime) -> tuple[datetime, datetime]:
    """The window, defaulting to the current weekly window."""
    end = instant(until) if until else now
    if since:
        return instant(since), end
    saved = usage.load_saved()
    resets = instant(saved["resetsAt"]) if saved else None
    return (resets - timedelta(days=7) if resets and resets > now else now - timedelta(days=7)), end


def read_session(path: Path) -> tuple[str, str | None]:
    """What a top-level session ran, from the skills and commands it invoked and its entrypoint,
    and the directory it worked in."""
    skills: set[str] = set()
    entry = cwd = None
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
            cwd = cwd or event.get("cwd")
            content = (event.get("message") or {}).get("content") if isinstance(event.get("message"), dict) else None
            for block in content if isinstance(content, list) else [content]:
                if isinstance(block, dict) and block.get("type") == "tool_use" and block.get("name") == "Skill":
                    skills.add(str((block.get("input") or {}).get("skill", "")))
                text = block.get("text") if isinstance(block, dict) else block
                if isinstance(text, str):
                    skills.update(COMMAND.findall(text))
    for skill, kind in SKILL_KINDS:
        if any(name == skill or name.startswith(f"{skill}:") or name.endswith(f":{skill}") for name in skills):
            return kind, cwd
    return ("claude -p" if entry == "sdk-cli" else "interactive"), cwd


def agent_role(transcript: Path) -> str:
    if transcript.suffix == ".output":
        return "unknown (temporary copy)"
    try:
        meta = json.loads(transcript.with_name(transcript.stem + ".meta.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        meta = {}
    kind = meta.get("agentType") or "workflow-subagent"
    if kind == "workflow-subagent" and " · " in str(meta.get("description") or ""):
        return "review wrapper (second model)"
    return kind


def blank() -> dict:
    return {"count": 0, "calls": 0, "opus_eq": 0.0, "output": 0.0, "prompts": [], "under_goal": 0.0}


def add_calls(row: dict, path: Path, span: tuple[datetime, datetime], per_call: bool) -> float:
    """Add a transcript's calls in the window to a row; returns its opus-eq (0 when it had none)."""
    calls = list(iter_usage(path, span))
    if not calls:
        return 0.0
    spent = sum(call.opus_eq for call in calls)
    prompts = [call.prompt for call in calls]
    row["count"] += 1
    row["calls"] += len(calls)
    row["opus_eq"] += spent
    row["output"] += sum(call.output_opus_eq for call in calls)
    row["prompts"] += prompts if per_call else [max(prompts)]
    return spent


def delivered(workspaces: set[Path], span: tuple[datetime, datetime]) -> dict:
    """Tickets of the batches closed in the window, across the workspaces' deliver state files."""
    batches: dict[str, int] = {}
    for workspace in sorted(workspaces):
        for pattern in STATE_FILES:
            for path in workspace.glob(pattern):
                try:
                    state = json.loads(path.read_text(encoding="utf-8"))
                    closed = instant((state.get("batch") or {}).get("closedAt"))
                except (OSError, ValueError, TypeError):
                    continue
                if closed and span[0] <= closed <= span[1]:
                    batches[f"{workspace}:{state['batch'].get('slug', path)}"] = ticket_count(state)
    return {"batches": len(batches), "tickets": sum(batches.values())}


def split(projects: Path, span: tuple[datetime, datetime]) -> dict:
    tops: dict[str, dict] = defaultdict(blank)
    agents: dict[str, dict] = defaultdict(blank)
    workspaces: set[Path] = set()
    for project in sorted(p for p in projects.iterdir() if p.is_dir()):
        for session in sorted(project.glob("*.jsonl")):
            kind, cwd = read_session(session)
            spent = add_calls(tops[kind], session, span, per_call=True)
            under_goal = 0.0
            for transcript in agent_transcripts(project / session.stem).values():
                role = agent_role(transcript)
                agent_spent = add_calls(agents[role], transcript, span, per_call=False)
                if kind == "goal session":
                    agents[role]["under_goal"] += agent_spent
                under_goal += agent_spent
            if kind in ORCHESTRATING and cwd and (spent or under_goal):
                workspaces.add(Path(cwd))
    total = sum(r["opus_eq"] for r in (*tops.values(), *agents.values()))
    under = sum(r["under_goal"] for r in agents.values())
    orchestration = sum(tops[k]["opus_eq"] for k in ORCHESTRATING if k in tops)
    return {"since": span[0].isoformat(), "until": span[1].isoformat(), "total": total,
            "top": {k: v for k, v in tops.items() if v["count"]}, "agents": {k: v for k, v in agents.items() if v["count"]},
            "delivered": {**delivered(workspaces, span), "orchestration": orchestration, "underGoalSessions": under,
                          "workspaces": sorted(str(w) for w in workspaces)}}


def millions(x: float) -> str:
    return f"{x / 1e6:.1f}"


def thousands(xs: list[int], pick) -> str:
    return f"{pick(xs) / 1000:.0f}k" if xs else "-"


def table(title: str, rows: dict, total: float, last: tuple[str, str], tail) -> list[str]:
    """A markdown table of rows by opus-eq, largest first: the columns every row has, then `last`'s
    two, which `tail(row)` fills."""
    lines = ["", f"| {title} | Count | Calls | Opus-eq (M) | Share | Output | {last[0]} | {last[1]} |",
             "|---|---|---|---|---|---|---|---|"]
    for name, row in sorted(rows.items(), key=lambda kv: -kv[1]["opus_eq"]):
        output = f"{100 * row['output'] / row['opus_eq']:.0f}%" if row["opus_eq"] else "-"
        lines.append(f"| {name} | {row['count']} | {row['calls']} | {millions(row['opus_eq'])} | "
                     f"{100 * row['opus_eq'] / total:.1f}% | {output} | {' | '.join(tail(row))} |")
    return lines


def render(result: dict) -> str:
    total = result["total"] or 1.0
    lines = [f"Claude usage on this machine, {result['since']} to {result['until']}: {millions(result['total'])}M opus-eq."]
    saved = usage.load_saved()
    now = datetime.now(timezone.utc)
    if saved and instant(saved["resetsAt"]) > now:
        lines.append(f"Weekly reading {float(saved['weekly']):g}% for the whole account, resets {usage.local(saved['resetsAt'])} "
                     f"(read {usage.ago(usage.age_of(saved, now))}).")
    lines += table("Top-level session", result["top"], total, ("Median prompt", "Largest prompt"),
                   lambda row: (thousands(row["prompts"], statistics.median), thousands(row["prompts"], max)))
    lines += table("Agent role", result["agents"], total, ("Under goal sessions (M)", "Median largest prompt"),
                   lambda row: (millions(row["under_goal"]), thousands(row["prompts"], statistics.median)))
    done = result["delivered"]
    if done["tickets"]:
        lines += ["", f"Delivered: {done['tickets']} tickets in {done['batches']} batches closed in the window. Per ticket: "
                      f"orchestration {millions(done['orchestration'] / done['tickets'])}M, everything under goal sessions "
                      f"{millions(done['underGoalSessions'] / done['tickets'])}M opus-eq."]
    else:
        lines += ["", "Delivered: no batch closed in the window, so nothing per ticket."]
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
    result = split(args.projects, window(args.since, args.until, datetime.now(timezone.utc)))
    if args.json:
        for rows in (result["top"], result["agents"]):
            for row in rows.values():
                row["prompts"] = {"median": statistics.median(row["prompts"]), "max": max(row["prompts"])}
        print(json.dumps(result, indent=1))
    else:
        print(render(result))


if __name__ == "__main__":
    main()
