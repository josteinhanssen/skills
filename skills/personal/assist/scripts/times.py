"""The agenda's clock and the times it reads.

A time is either a date (2026-12-04) or a moment (2026-12-04T09:00). A moment without an offset is read in the
configured timezone, and every stored moment carries its offset.
"""
from __future__ import annotations

import os
import re
from datetime import date, datetime, time, timedelta, tzinfo

from errors import Refusal

DATE_ONLY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def now(tz: tzinfo) -> datetime:
    """The current moment, or ASSIST_NOW when a test fixes the clock."""
    fixed = os.environ.get("ASSIST_NOW")
    moment = parse_moment(fixed, tz) if fixed else datetime.now(tz)
    return moment.replace(microsecond=0)


def is_moment(value: date) -> bool:
    return isinstance(value, datetime)


def parse_when(text: object, tz: tzinfo) -> date:
    """A date or a moment, from ISO 8601 text."""
    if not isinstance(text, str):
        raise Refusal(f"not a date or time: {text!r}")
    text = text.strip()
    try:
        if DATE_ONLY.match(text):
            return date.fromisoformat(text)
        moment = datetime.fromisoformat(text)
    except ValueError:
        raise Refusal(f"not a date or time: {text!r}; write 2026-12-04 or 2026-12-04T09:00") from None
    return moment.replace(tzinfo=tz) if moment.tzinfo is None else moment.astimezone(tz)


def parse_moment(text: object, tz: tzinfo) -> datetime:
    value = parse_when(text, tz)
    if not is_moment(value):
        raise Refusal(f"{text} needs a time of day, such as {text}T09:00")
    return value


def moment_of(value: date, tz: tzinfo) -> datetime:
    """A moment as it is, and a date as the start of that day."""
    if is_moment(value):
        return value
    return datetime.combine(value, time(), tzinfo=tz)


def day_of(value: date) -> date:
    return value.date() if is_moment(value) else value


def next_day(value: date) -> date:
    return value + timedelta(days=1)


def iso(value: date) -> str:
    return value.isoformat()


def overlaps(begins: datetime, ends: datetime, start: datetime, end: datetime) -> bool:
    """Whether a span from `begins` to `ends` meets the time from `start` up to `end`. A span with no length meets it
    when it falls inside."""
    return begins < end and (ends > start if ends > begins else begins >= start)
