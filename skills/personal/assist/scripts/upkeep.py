"""Keeping the agenda current: reminders that fall due, heads-ups that expire, and what is old enough to delete."""
from __future__ import annotations

from datetime import datetime, timedelta, tzinfo

import items
from errors import Refusal
from times import iso, parse_moment
from workdays import WorkingDays

HEADS_UP_WORKING_DAYS = 3
KEEP = timedelta(days=30)
LATE = timedelta(minutes=10)


def due(agenda: dict, now: datetime, tz: tzinfo) -> list[dict]:
    """Open, unsnoozed items whose reminder time has come and that haven't reminded yet, oldest first."""
    found = []
    for item in agenda["items"].values():
        if item["status"] != "open" or "remind" not in item or "remindedAt" in item:
            continue
        remind = parse_moment(item["remind"], tz)
        if remind <= now and not items.is_snoozed(item, now, tz):
            found.append((remind, items.numeric(item["id"]), {
                "id": item["id"], "kind": item["kind"], "title": item["title"], "remind": item["remind"],
                "late": now - remind > LATE}))
    return [entry for *_, entry in sorted(found, key=lambda f: f[:2])]


def reminded(agenda: dict, now: datetime, item_id: str) -> dict:
    item = items.find(agenda, item_id)
    if "remind" not in item:
        raise Refusal(f"item {item_id} has no reminder")
    item["remindedAt"] = iso(now)
    return item


def prune(agenda: dict, now: datetime, tz: tzinfo, working: WorkingDays) -> dict:
    expired = []
    for item in list(agenda["items"].values()):
        if item["kind"] == "heads-up" and item["status"] == "open" and _heads_up_ends(item, tz, working) <= now:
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
    if item["status"] != "open":
        return parse_moment(item["closedAt"], tz) <= cutoff
    if item["kind"] == "event":
        return items.event_span(item, tz)[1] <= cutoff
    return False
