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


def _topic(topic: str) -> str:
    topic = topic.strip()
    if not topic or "\n" in topic:
        raise Refusal("a topic is one line of text")
    return topic
