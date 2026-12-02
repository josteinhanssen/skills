"""The topics the user asked the assistant to watch, part of their current work."""
from __future__ import annotations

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


def _topic(topic: str) -> str:
    topic = topic.strip()
    if not topic or "\n" in topic:
        raise Refusal("a topic is one line of text")
    return topic
