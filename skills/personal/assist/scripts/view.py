"""The agenda as the views and the session read it: open items in sections, ordered by when they need the user.

Sections, in order: overdue to-dos; today's to-dos and events; sessions that wait on the user; other asks; waiting-ons;
heads-ups; and what is upcoming after today. Notes, links and snoozed items are lists of their own. `next` is the
event in progress, or else the next one with a time of day.

The pane adds what it draws beside the agenda (`pane`): the span its month grid can show, with the events in it, the
current work and today's spend. A session's or goal's to-do carries its session (`home`), as `home_of` gives it.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, tzinfo

import items
from times import day_of, is_moment, moment_of, parse_moment, parse_when

SECTIONS = ("overdue", "today", "sessions", "asks", "waiting", "headsUps", "upcoming")
KIND_SECTIONS = {"waiting": "waiting", "heads-up": "headsUps"}  # the kinds that always go to one section
LISTS = {"note": "notes", "link": "links"}
NEWEST_FIRST = {"headsUps"}
LOG_LENGTH = 20


def build(agenda: dict, now: datetime, tz: tzinfo, assistant: dict, pane: dict,
          home_of: Callable[[dict], dict | None]) -> dict:
    placed: dict[str, list] = {name: [] for name in SECTIONS}
    lists: dict[str, list[dict]] = {name: [] for name in LISTS.values()}
    snoozed = []
    for item in filter(items.is_open, agenda["items"].values()):
        if items.is_snoozed(item, now, tz):
            snoozed.append((parse_moment(item["snoozedUntil"], tz), items.numeric(item["id"]), item))
        elif item["kind"] in LISTS:
            lists[LISTS[item["kind"]]].append(item)
        else:
            spot = _place(item, now, tz)
            if spot:
                placed[spot[0]].append((spot[1], items.numeric(item["id"]), item))
    def housed(item: dict) -> dict:
        home = home_of(item)
        return {**item, "home": home} if home else item

    sections = [{"name": name, "items": [housed(item) for item in _ordered(placed[name], name in NEWEST_FIRST)]}
                for name in SECTIONS]
    sources = agenda["sources"]
    return {
        "now": now.isoformat(),
        "assistant": assistant,
        "next": _next_event(agenda, now, tz),
        "sections": sections,
        "counts": {**{s["name"]: len(s["items"]) for s in sections}, "snoozed": len(snoozed)},
        "snoozed": [housed(item) for item in _ordered(snoozed, False)],
        **{name: _newest_first(found, tz) for name, found in lists.items()},
        "watch": agenda["watch"],
        "sources": sources,
        "failing": sorted(name for name, state in sources.items() if not state["ok"]),
        "log": agenda["log"][::-1][:LOG_LENGTH],
        **pane,
    }


def events_between(agenda: dict, tz: tzinfo, first: str, last: str) -> list[dict]:
    """The open events that start from the day `first` to the day `last`, in time order, as the pane's month grid and
    day draw them. `calendars` names the calendars each is in; an event the user entered is in none."""
    found = []
    for item in filter(items.is_open, agenda["items"].values()):
        if item["kind"] == "event" and first <= item["start"][:10] <= last:
            found.append((items.event_span(item, tz)[0], items.numeric(item["id"]), item))
    return [{"id": item["id"], "title": item["title"], "start": item["start"],
             **({"end": item["end"]} if "end" in item else {}), "calendars": []}
            for *_, item in sorted(found, key=lambda e: e[:2])]


def _place(item: dict, now: datetime, tz: tzinfo) -> tuple[str, datetime] | None:
    """The section an open item goes in and the moment it sorts by, or None for an event that has ended."""
    kind = item["kind"]
    if kind in KIND_SECTIONS:
        return KIND_SECTIONS[kind], parse_moment(item["createdAt"], tz)
    if kind == "event":
        start, end = items.event_span(item, tz)
        if end <= now:
            return None
        return ("today" if start.date() <= now.date() else "upcoming"), start
    if "due" not in item:
        section = "sessions" if items.has_source(item, items.DEVBOX_SOURCES) else "asks"
        return section, parse_moment(item["createdAt"], tz)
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
    for item in filter(items.is_open, agenda["items"].values()):
        if item["kind"] != "event" or items.is_snoozed(item, now, tz):
            continue
        if not is_moment(parse_when(item["start"], tz)):
            continue
        start, end = items.event_span(item, tz)
        if end > now:
            (current if start <= now else coming).append((start, items.numeric(item["id"]), item))
    chosen = min(current or coming, key=lambda e: e[:2], default=None)
    return chosen[2] if chosen else None
