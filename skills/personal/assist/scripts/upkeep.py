"""Keeping the agenda current: reminders that fall due, heads-ups that expire, and what is old enough to delete."""
from __future__ import annotations

from datetime import datetime, timedelta, tzinfo

import items
from times import parse_moment
from workdays import WorkingDays

HEADS_UP_WORKING_DAYS = 3
KEEP = timedelta(days=30)
LATE = timedelta(minutes=10)


def due(agenda: dict, now: datetime, tz: tzinfo) -> list[dict]:
    """Open, unsnoozed items whose reminder time has come and that haven't reminded yet, oldest first.

    A reminder is late when it is more than ten minutes past its time, or past the end of the snooze that held it.
    """
    found = []
    for item in agenda["items"].values():
        if not items.is_open(item) or "remind" not in item or "remindedAt" in item:
            continue
        remind = parse_moment(item["remind"], tz)
        if remind > now or items.is_snoozed(item, now, tz):
            continue
        owed = max(remind, parse_moment(item["snoozedUntil"], tz)) if "snoozedUntil" in item else remind
        found.append((remind, items.numeric(item["id"]), {
            "id": item["id"], "kind": item["kind"], "title": item["title"], "remind": item["remind"],
            "late": now - owed > LATE}))
    return [entry for *_, entry in sorted(found, key=lambda f: f[:2])]


def prune(agenda: dict, now: datetime, tz: tzinfo, working: WorkingDays) -> dict:
    """Expires heads-ups from a source after three working days, and deletes what has been closed for 30 days."""
    expired = []
    for item in list(agenda["items"].values()):
        if (item["kind"] == "heads-up" and items.is_open(item) and item["origin"] != items.USER
                and _heads_up_ends(item, tz, working) <= now):
            items.expire(agenda, now, item)
            expired.append(item["id"])
    cutoff = now - KEEP
    deleted = [item["id"] for item in agenda["items"].values() if _old(item, cutoff, tz)]
    for item_id in deleted:
        del agenda["items"][item_id]
    agenda["log"] = [entry for entry in agenda["log"] if parse_moment(entry["at"], tz) > cutoff]
    return {"expired": sorted(expired, key=items.numeric), "deleted": sorted(deleted, key=items.numeric)}


def _heads_up_ends(item: dict, tz: tzinfo, working: WorkingDays) -> datetime:
    created = parse_moment(item["createdAt"], tz)
    last = working.add(created.date(), HEADS_UP_WORKING_DAYS)
    return datetime.combine(last, created.timetz())


def _old(item: dict, cutoff: datetime, tz: tzinfo) -> bool:
    if not items.is_open(item):
        return parse_moment(item["closedAt"], tz) <= cutoff
    if item["kind"] == "event":
        return items.event_span(item, tz)[1] <= cutoff
    return False
