"""The user's day: working days, working hours, the morning brief and days off."""
from __future__ import annotations

from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from errors import Refusal
from settings import Settings
from times import is_moment, iso, parse_when
from workdays import WorkingDays, holiday_calendar


def working_days(agenda: dict, settings: Settings, cache_dir: Path) -> WorkingDays:
    days_off = {date.fromisoformat(day) for day in agenda["daysOff"]}
    return WorkingDays(holiday_calendar(settings.country, settings.ics, cache_dir), days_off)


def clock(agenda: dict, now: datetime, settings: Settings, working: WorkingDays) -> dict:
    """Whether now is a working day, inside working hours, quiet for pushes, and owed its morning brief."""
    today, at = now.date(), now.time()
    working_day = working.is_working(today)
    in_hours = settings.start <= at < settings.end
    brief_due = working_day and settings.brief <= at < settings.end and agenda["briefedOn"] != iso(today)
    return {"now": iso(now), "workingDay": working_day, "inHours": in_hours, "quiet": not (working_day and in_hours),
            "briefDue": brief_due}


def briefed(agenda: dict, now: datetime) -> dict:
    agenda["briefedOn"] = iso(now.date())
    return {"briefedOn": agenda["briefedOn"]}


def set_off(agenda: dict, tz: tzinfo, first: object, last: object | None, clear: bool) -> dict:
    """Marks the days from `first` to `last`, both included, as days off, or clears them."""
    start = _day(first, tz)
    end = _day(last, tz) if last is not None else start
    if end < start:
        raise Refusal("the last day off comes on or after the first")
    span = {iso(start + timedelta(days=n)) for n in range((end - start).days + 1)}
    marked = set(agenda["daysOff"])
    agenda["daysOff"] = sorted(marked - span if clear else marked | span)
    return {"daysOff": agenda["daysOff"]}


def _day(value: object, tz: tzinfo) -> date:
    day = parse_when(value, tz)
    if is_moment(day):
        raise Refusal(f"a day off is a date, such as 2026-12-24, not {value}")
    return day
