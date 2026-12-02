"""The agenda as the views and the session read it: open items in sections, ordered by when they need the user.

Sections, in order: overdue to-dos; today's to-dos and events; sessions that wait on the user; other asks; waiting-ons;
heads-ups; and what is upcoming after today. Notes and links are lists of their own, and snoozed items are only
counted. `next` is the event in progress, or else the next one with a time of day.
"""
from __future__ import annotations

from datetime import datetime, tzinfo

import items
from times import day_of, is_moment, moment_of, parse_moment, parse_when

SECTIONS = ("overdue", "today", "sessions", "asks", "waiting", "headsUps", "upcoming")
NEWEST_FIRST = {"headsUps"}
SESSION_SOURCES = {"session", "goal"}
LOG_LENGTH = 20


def build(agenda: dict, now: datetime, tz: tzinfo, assistant: dict) -> dict:
    placed: dict[str, list] = {name: [] for name in SECTIONS}
    notes, links, snoozed = [], [], 0
    for item in agenda["items"].values():
        if item["status"] != "open":
            continue
        if items.is_snoozed(item, now, tz):
            snoozed += 1
        elif item["kind"] == "note":
            notes.append(item)
        elif item["kind"] == "link":
            links.append(item)
        else:
            spot = _place(item, now, tz)
            if spot:
                placed[spot[0]].append((spot[1], items.numeric(item["id"]), item))
    sections = [{"name": name, "items": _ordered(placed[name], name in NEWEST_FIRST)} for name in SECTIONS]
    sources = agenda["sources"]
    return {
        "now": now.isoformat(),
        "assistant": assistant,
        "next": _next_event(agenda, now, tz),
        "sections": sections,
        "counts": {s["name"]: len(s["items"]) for s in sections},
        "snoozed": snoozed,
        "notes": _newest_first(notes, tz),
        "links": _newest_first(links, tz),
        "watch": agenda["watch"],
        "sources": sources,
        "failing": sorted(name for name, state in sources.items() if not state["ok"]),
        "log": agenda["log"][::-1][:LOG_LENGTH],
    }


def _place(item: dict, now: datetime, tz: tzinfo) -> tuple[str, datetime] | None:
    kind, created = item["kind"], parse_moment(item["createdAt"], tz)
    if kind == "event":
        start, end = items.event_span(item, tz)
        if end <= now:
            return None
        return ("today" if start.date() <= now.date() else "upcoming"), start
    if kind == "waiting":
        return "waiting", created
    if kind == "heads-up":
        return "headsUps", created
    if "due" not in item:
        return ("sessions" if items.has_source(item, SESSION_SOURCES) else "asks"), created
    due = parse_when(item["due"], tz)
    overdue = due < now if is_moment(due) else day_of(due) < now.date()
    if overdue:
        return "overdue", moment_of(due, tz)
    return ("today" if day_of(due) == now.date() else "upcoming"), moment_of(due, tz)


def _ordered(entries: list, newest_first: bool) -> list[dict]:
    return [item for *_, item in sorted(entries, key=lambda e: e[:2], reverse=newest_first)]


def _newest_first(found: list[dict], tz: tzinfo) -> list[dict]:
    return sorted(found, key=lambda i: (parse_moment(i["createdAt"], tz), items.numeric(i["id"])), reverse=True)


def _next_event(agenda: dict, now: datetime, tz: tzinfo) -> dict | None:
    """The timed event in progress that started first, or else the soonest one to come."""
    current, coming = [], []
    for item in agenda["items"].values():
        if item["kind"] != "event" or item["status"] != "open" or items.is_snoozed(item, now, tz):
            continue
        if not is_moment(parse_when(item["start"], tz)):
            continue
        start, end = items.event_span(item, tz)
        if end > now:
            (current if start <= now else coming).append((start, items.numeric(item["id"]), item))
    chosen = min(current or coming, key=lambda e: e[:2], default=None)
    return chosen[2] if chosen else None
