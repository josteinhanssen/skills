"""The sources the heartbeat reads from the devbox's own files, with no agent: session and goal.

A session that has waited for the user for a quarter of an hour is a to-do until it moves on. Each open question of a
goal that isn't done is a to-do until it is answered. The assistant session itself is never one. A source that can't
be read is reported failed and closes nothing, since a to-do it closed would never come back.
"""
from __future__ import annotations

from datetime import datetime, timedelta

import goals
import items
import sessions
from items import SourceRef

WAIT = timedelta(minutes=15)
WAITS = " waits for you"


def look(agenda: dict, now: datetime, own: str | None) -> dict:
    """A sweep's result for the sources session and goal, as `sweep.apply` takes it."""
    doc: dict = {"swept": {}, "add": [], "close": []}
    try:
        live = sessions.others(own)
    except OSError as error:
        doc["swept"]["session"] = {"ok": False, "error": str(error)}
    else:
        waits = {f"{s.id}@{s.changed}": _line(f"{s.label}{WAITS} ({s.waiting_for})")
                 for s in live if s.waiting_for is not None and s.since and now - s.since >= WAIT}
        doc["swept"]["session"] = {"ok": True}
        _found(agenda, doc, "session", waits, "the session no longer waits for you", closing=True)
    found, errors = goals.read_goals()
    asks = {f"{goal.slug}/{q.id}@{q.asked}": _line(f"Goal {goal.slug}: {q.title}")
            for goal in found if not goal.done for q in goal.questions}
    doc["swept"]["goal"] = {"ok": not errors, **({"error": "; ".join(errors[:3])} if errors else {})}
    _found(agenda, doc, "goal", asks, "the goal no longer asks it", closing=not errors)
    return doc


def asker(item: dict) -> tuple[str, str] | None:
    """The session (`session`, its id) or goal (`goal`, its slug) a to-do from these sources is for."""
    first = item["sources"][0] if item["sources"] else None
    if not first or first["source"] not in ("session", "goal"):
        return None
    return first["source"], first["ref"].split("@" if first["source"] == "session" else "/")[0]


def lead(item: dict) -> str | None:
    """The words at the start of a to-do from these sources that name its asker: the session's name when the to-do
    was made, or `Goal <slug>`."""
    found = asker(item)
    if not found:
        return None
    kind, name = found
    if kind == "goal":
        return f"Goal {name}" if item["title"].startswith(f"Goal {name}:") else None
    return item["title"].split(WAITS)[0] if WAITS in item["title"] else None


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
