"""The user's other Claude sessions on the devbox, and the goals pursue drives in them: the sources session and goal.

The heartbeat reads both from files, with no agent:

- The Claude Code CLI keeps a file per process in ASSIST_SESSIONS_DIR (default ~/.claude/sessions) with its pid,
  session id, name, directory and status. The file outlives its process, so a session counts only while its pid is
  alive and, where the file records when the process started, the process with that pid is the same one.
- Pursue lists the workspaces that hold goals in ASSIST_GOAL_WORKSPACES (default
  ~/.cache/deliver/slots/goal-workspaces) and keeps each goal in <workspace>/.deliver/goals/<slug>/goal.json.

A session that has waited for the user for a quarter of an hour is a to-do until it moves on. Each open question of
a goal that isn't done is a to-do until it is answered. The assistant session itself is never one.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import items
from items import SourceRef

WAIT = timedelta(minutes=15)
STATEMENT_LIMIT = 300


@dataclass(frozen=True)
class Session:
    id: str
    name: str
    cwd: str
    interactive: bool
    alive: bool
    waiting_for: str | None  # what it waits for, while it waits for the user
    changed: int | None      # when its status last changed, in milliseconds since the epoch

    @property
    def label(self) -> str:
        return self.name or Path(self.cwd).name or self.id

    @property
    def since(self) -> datetime | None:
        return datetime.fromtimestamp(self.changed / 1000).astimezone() if self.changed is not None else None


@dataclass(frozen=True)
class Question:
    id: str
    title: str
    asked: str


@dataclass(frozen=True)
class Goal:
    slug: str
    statement: str
    done: bool
    questions: tuple[Question, ...]  # the open ones


def sessions_dir() -> Path:
    return Path(os.environ.get("ASSIST_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def workspaces_file() -> Path:
    return Path(os.environ.get("ASSIST_GOAL_WORKSPACES")
                or Path.home() / ".cache" / "deliver" / "slots" / "goal-workspaces")


def read_sessions(directory: Path | None = None) -> list[Session]:
    """Every session file that can be read, live or not. Raises OSError when the directory can't be listed."""
    found = []
    for file in sorted((directory or sessions_dir()).glob("*.json")):
        try:
            record = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(record, dict) and isinstance(record.get("sessionId"), str):
            found.append(_session(record))
    return found


def running(session_id: str) -> bool:
    try:
        return any(s.id == session_id and s.alive for s in read_sessions())
    except OSError:
        return False


def others(own: str | None) -> list[Session]:
    """The user's live interactive sessions, the assistant left out."""
    return [s for s in read_sessions() if s.alive and s.interactive and s.id != own]


def read_goals(file: Path | None = None) -> tuple[list[Goal], list[str]]:
    """The goals in pursue's workspaces, and what couldn't be read. No workspace list means no goals."""
    file = file or workspaces_file()
    if not file.exists():
        return [], []
    goals, errors = [], []
    try:
        workspaces = [Path(line.strip()) for line in file.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as error:
        return [], [f"{file}: {error}"]
    for workspace in workspaces:
        for goal_file in sorted(workspace.glob(".deliver/goals/*/goal.json")):
            try:
                goals.append(_goal(json.loads(goal_file.read_text(encoding="utf-8"))))
            except (OSError, ValueError, TypeError, AttributeError, KeyError) as error:
                errors.append(f"{goal_file}: {error}")
    return goals, errors


def look(agenda: dict, now: datetime, own: str | None) -> dict:
    """A sweep's result for the sources session and goal, as `sweep.apply` takes it."""
    doc: dict = {"swept": {}, "add": [], "close": []}
    try:
        waits = {f"{s.id}@{s.changed}": _line(f"{s.label} waits for you ({s.waiting_for})")
                 for s in others(own) if s.waiting_for is not None and s.since and now - s.since >= WAIT}
    except OSError as error:
        doc["swept"]["session"] = {"ok": False, "error": str(error)}
    else:
        doc["swept"]["session"] = {"ok": True}
        _found(agenda, doc, "session", waits, "the session no longer waits for you", closing=True)
    goals, errors = read_goals()
    asks = {f"{goal.slug}/{q.id}@{q.asked}": _line(f"Goal {goal.slug}: {q.title}")
            for goal in goals if not goal.done for q in goal.questions}
    doc["swept"]["goal"] = {"ok": not errors, **({"error": "; ".join(errors[:3])} if errors else {})}
    _found(agenda, doc, "goal", asks, "the goal no longer asks it", closing=not errors)
    return doc


def _found(agenda: dict, doc: dict, source: str, seen: dict[str, str], reason: str, closing: bool) -> None:
    """Adds the refs no item holds yet, and closes the open items whose ref the source no longer shows."""
    for ref, title in seen.items():
        if not items.holder(agenda, SourceRef(source, ref)):
            doc["add"].append({"kind": "todo", "title": title, "source": source, "ref": ref})
    if not closing:
        return
    for item in filter(items.is_open, agenda["items"].values()):
        for held in item["sources"]:
            if held["source"] == source and held["ref"] not in seen:
                doc["close"].append({"source": source, "ref": held["ref"], "reason": reason})


def _line(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= items.TITLE_LIMIT else line[:items.TITLE_LIMIT - 1] + "…"


def _session(record: dict) -> Session:
    waiting = record.get("status") == "waiting"
    changed = record.get("statusUpdatedAt")
    return Session(id=record["sessionId"], name=str(record.get("name") or ""), cwd=str(record.get("cwd") or ""),
                   interactive=record.get("kind", "interactive") == "interactive", alive=_alive(record),
                   waiting_for=str(record.get("waitingFor") or "input") if waiting else None,
                   changed=int(changed) if isinstance(changed, (int, float)) and not isinstance(changed, bool)
                   else None)


def _goal(record: dict) -> Goal:
    open_questions = tuple(Question(qid, str(q["title"]), str(q.get("askedAt", "")))
                           for qid, q in record.get("questions", {}).items() if q.get("status") == "open")
    return Goal(slug=str(record["slug"]), statement=str(record.get("statement") or "")[:STATEMENT_LIMIT],
                done=record.get("phase") == "done", questions=open_questions)


def _alive(record: dict) -> bool:
    pid = record.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        pass
    started = record.get("procStart")
    return started is None or _started(pid) in (None, str(started))


def _started(pid: int) -> str | None:
    """When the process with this pid started, in clock ticks since boot, where /proc says."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    return stat.rsplit(")", 1)[1].split()[19]
