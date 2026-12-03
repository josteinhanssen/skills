"""The user's current work, as the sweeps judge messages against it: the topics they asked the assistant to watch,
their notes, the goals of their goal sessions, and their other sessions on the devbox. The sweep agents add the
Linear issues assigned to the user and in progress, which only Linear knows."""
from __future__ import annotations

from collections.abc import Callable

import devbox
import goals
import items
import owner
import sessions
from errors import Refusal


def watch(agenda: dict, topic: str) -> dict:
    topic = _topic(topic)
    if topic not in agenda["watch"]:
        agenda["watch"].append(topic)
    return {"watch": agenda["watch"]}


def unwatch(agenda: dict, topic: str) -> dict:
    topic = _topic(topic)
    if topic not in agenda["watch"]:
        raise Refusal(f"{topic!r} isn't watched; the topics are {agenda['watch']}")
    agenda["watch"].remove(topic)
    return {"watch": agenda["watch"]}


def describe(agenda: dict) -> dict:
    """The current work, from the agenda and the devbox's files. What can't be read is left out."""
    notes = sorted((n for n in agenda["items"].values() if n["kind"] == "note" and items.is_open(n)),
                   key=lambda n: items.numeric(n["id"]))
    live = _live(agenda) or []
    return {
        "topics": agenda["watch"],
        "notes": [f"{n['title']}: {n['text']}" if n.get("text") else n["title"] for n in notes],
        "goals": [{"goal": g.slug, "statement": g.statement} for g in goals.read_goals()[0] if not g.done],
        "sessions": sorted(({"name": s.label, "repository": s.cwd} for s in live),
                           key=lambda s: (s["name"], s["repository"])),
    }


def for_pane(agenda: dict) -> tuple[dict, Callable[[dict], dict | None]]:
    """The current work as the pane draws it, and which session each session's and goal's to-do is in.

    The work holds the goals that aren't done, each with whether it waits for the user and the session that drives
    it; the live sessions that are busy or waiting, with how many others sit idle; and `unread`, the sessions or goals
    that couldn't be read. The function gives a to-do's session as the sidebar names it, its page on claude.ai if it
    has one, and the words of the to-do's title that name it (`lead`); None for a to-do of no live session."""
    live = _live(agenda)
    found, errors = goals.read_goals()
    home = {s.id: {"name": s.label, "link": s.link} for s in live or []}
    owners = {g.slug: g.owner for g in found}
    doing = sorted((g for g in found if not g.done), key=lambda g: g.slug)
    work = {
        "goals": [{"slug": g.slug, "statement": g.statement, "state": "waits" if g.questions else "running",
                   "session": home.get(g.owner) if g.owner else None} for g in doing],
        "sessions": [{"name": s.label, "repository": s.cwd, "status": s.status, "link": s.link}
                     for s in sorted(live or [], key=lambda s: (s.label, s.cwd)) if s.status != "idle"],
        "idle": sum(1 for s in live or [] if s.status == "idle"),
        "unread": [*(["sessions"] if live is None else []), *(["goals"] if errors else [])],
    }

    def home_of(item: dict) -> dict | None:
        asker = devbox.asker(item)
        session = (owners.get(asker[1]) if asker[0] == "goal" else asker[1]) if asker else None
        if session not in home:
            return None
        lead = devbox.lead(item)
        return {**home[session], **({"lead": lead} if lead else {})}

    return work, home_of


def _live(agenda: dict) -> list[sessions.Session] | None:
    """The user's other live sessions, or None when the sessions folder can't be read."""
    try:
        return sessions.others(owner.current(agenda))
    except OSError:
        return None


def _topic(topic: str) -> str:
    topic = topic.strip()
    if not topic or "\n" in topic:
        raise Refusal("a topic is one line of text")
    return topic
