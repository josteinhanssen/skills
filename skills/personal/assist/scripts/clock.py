"""The user's clock: working days and hours, when the morning brief is due and what it covers, and days off.

Days off come from two places kept apart: days the user marks, and the all-day out-of-office days the heartbeat
reads from their work calendar (calendars.py). Each reading replaces the calendar's days for the span it read, so a
cancelled day off goes away; a calendar day off is changed in the calendar, not here.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

from errors import Refusal
from settings import Settings
from times import is_moment, iso, parse_when
from workdays import WorkingDays, holiday_calendar

LONGEST_SPAN = 366


def working_days(agenda: dict, settings: Settings, cache_dir: Path) -> WorkingDays:
    days_off = {date.fromisoformat(day) for day in agenda["daysOff"] + agenda["calendarOff"]}
    return WorkingDays(holiday_calendar(settings.country, settings.ics, cache_dir), days_off)


def clock(agenda: dict, now: datetime, settings: Settings, working: WorkingDays) -> dict:
    """Whether now is a working day, inside working hours, quiet for pushes, and owed its morning brief.

    `briefSince` is when the last working day's hours ended, where the brief's account of what came in starts.
    """
    today, at = now.date(), now.time()
    working_day = working.is_working(today)
    in_hours = settings.start <= at < settings.end
    brief_due = working_day and settings.brief <= at < settings.end and agenda["briefedOn"] != iso(today)
    since = datetime.combine(working.previous(today), settings.end, tzinfo=settings.timezone)
    return {"now": iso(now), "workingDay": working_day, "inHours": in_hours, "quiet": not (working_day and in_hours),
            "briefDue": brief_due, "briefSince": iso(since)}


def working_now(now: datetime, settings: Settings, working: WorkingDays) -> bool:
    return working.is_working(now.date()) and settings.start <= now.time() < settings.end


def next_morning(now: datetime, settings: Settings, working: WorkingDays) -> datetime:
    """When working hours next start."""
    today = now.date()
    day = today if working.is_working(today) and now.time() < settings.start else working.add(today, 1)
    return datetime.combine(day, settings.start, tzinfo=settings.timezone)


def briefed(agenda: dict, now: datetime) -> dict:
    agenda["briefedOn"] = iso(now.date())
    return {"briefedOn": agenda["briefedOn"]}


def set_off(agenda: dict, tz: tzinfo, first: object, last: object | None, clear: bool) -> dict:
    """Marks the days from `first` to `last`, both included, as the user's days off, or clears them."""
    span = _span(first, last if last is not None else first, tz)
    from_calendar = sorted(span & set(agenda["calendarOff"]))
    if clear and from_calendar:
        raise Refusal(f"{', '.join(from_calendar)} is out of office in your calendar; change it there")
    marked = set(agenda["daysOff"])
    agenda["daysOff"] = sorted(marked - span if clear else marked | span)
    return {"daysOff": agenda["daysOff"], "calendarOff": agenda["calendarOff"]}


def set_calendar_off(agenda: dict, tz: tzinfo, first: object, last: object, days: list) -> None:
    """Replaces the calendar's days off from `first` to `last` with `days`."""
    span = _span(first, last, tz)
    given = {iso(_day(day, tz)) for day in days}
    if given - span:
        raise Refusal(f"{', '.join(sorted(given - span))} is outside {first} to {last}")
    agenda["calendarOff"] = sorted((set(agenda["calendarOff"]) - span) | given)


def clear_calendar_off(agenda: dict) -> None:
    """Drops every day off the calendar gave, once no calendar is read."""
    agenda["calendarOff"] = []


def _span(first: object, last: object, tz: tzinfo) -> set[str]:
    start, end = _day(first, tz), _day(last, tz)
    if end < start:
        raise Refusal("the last day comes on or after the first")
    if (end - start).days >= LONGEST_SPAN:
        raise Refusal(f"a span of days off is at most {LONGEST_SPAN} days")
    return {iso(start + timedelta(days=n)) for n in range((end - start).days + 1)}


def _day(value: object, tz: tzinfo) -> date:
    day = parse_when(value, tz)
    if is_moment(day):
        raise Refusal(f"a day off is a date, such as 2026-12-24, not {value}")
    return day


def span(now: datetime, settings: Settings, working: WorkingDays) -> dict:
    """The span the pane's month grid can show around now, from the first of last month to the end of next month:
    the holidays in it by name, the user's days off in it, and whether now is in working hours, in quiet hours, or on
    a day off."""
    start, end = months_around(now.date())
    hours = ("dayOff" if working.is_day_off(now.date())
             else "working" if working_now(now, settings, working) else "quiet")
    return {"from": iso(start), "to": iso(end),
            "holidays": {iso(day): name for day, name in working.holidays_between(start, end).items()},
            "daysOff": [iso(day) for day in working.days_off_between(start, end)], "hours": hours}


def months_around(today: date) -> tuple[date, date]:
    """The days the pane's month grid can show, which the calendars are read for: from the first of last month to the
    end of next month."""
    first = today.replace(day=1)
    return _month(first, -1), _month(first, 2) - timedelta(days=1)


def _month(first: date, months: int) -> date:
    """The first of the month `months` from the month `first` begins."""
    index = first.year * 12 + first.month - 1 + months
    return date(index // 12, index % 12 + 1, 1)
