"""The user's current work, as the sweeps judge messages against it: the topics they asked the assistant to watch,
their notes, the goals of their goal sessions, and their other sessions on the devbox. The sweep agents add the
Linear issues assigned to the user and in progress, which only Linear knows."""
from __future__ import annotations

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
    try:
        live = sessions.others(owner.current(agenda))
    except OSError:
        live = []
    return {
        "topics": agenda["watch"],
        "notes": [f"{n['title']}: {n['text']}" if n.get("text") else n["title"] for n in notes],
        "goals": [{"goal": g.slug, "statement": g.statement} for g in goals.read_goals()[0] if not g.done],
        "sessions": sorted(({"name": s.label, "repository": s.cwd} for s in live),
                           key=lambda s: (s["name"], s["repository"])),
    }


def for_pane(agenda: dict) -> dict:
    """The current work as the pane draws it, and which session each session's and goal's to-do is in.

    `work` holds the goals that aren't done, each with whether it waits for the user and the session that drives it,
    and the live sessions that are busy or waiting, with how many others sit idle. `homes` names, for each live
    session (`session:<id>`) and each goal whose session is live (`goal:<slug>`), the session as the sidebar shows it
    and its page on claude.ai, if it has one. What can't be read is left out."""
    try:
        live = sessions.others(owner.current(agenda))
    except OSError:
        live = []
    home = {s.id: {"name": s.label, "link": s.link} for s in live}
    found = sorted((g for g in goals.read_goals()[0] if not g.done), key=lambda g: g.slug)
    work = {
        "goals": [{"slug": g.slug, "statement": g.statement, "state": "waits" if g.questions else "running",
                   "session": home.get(g.owner) if g.owner else None} for g in found],
        "sessions": [{"name": s.label, "repository": s.cwd, "status": s.status, "link": s.link}
                     for s in sorted(live, key=lambda s: (s.label, s.cwd)) if s.status != "idle"],
        "idle": sum(1 for s in live if s.status == "idle"),
    }
    homes = {**{f"goal:{g.slug}": home[g.owner] for g in found if g.owner in home},
             **{f"session:{sid}": found_home for sid, found_home in home.items()}}
    return {"work": work, "homes": homes}


def _topic(topic: str) -> str:
    topic = topic.strip()
    if not topic or "\n" in topic:
        raise Refusal("a topic is one line of text")
    return topic
