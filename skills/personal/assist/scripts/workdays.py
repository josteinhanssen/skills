"""Working days: Monday to Friday, less public holidays and the user's days off.

Holidays come from built-in rules for a country (Norway), from an ICS calendar file or URL, or both.
"""
from __future__ import annotations

import hashlib
import os
import time
import urllib.request
from datetime import date, timedelta
from functools import cache
from pathlib import Path
from typing import Callable, Iterable

from errors import Refusal

ICS_SCHEMES = ("http://", "https://", "file://")
ICS_CACHE_SECONDS = 7 * 24 * 3600
FETCH_TIMEOUT = 10


def easter(year: int) -> date:
    """Easter Sunday in the Gregorian calendar (the anonymous Gregorian algorithm)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7  # noqa: E741 (the algorithm's own name)
    m = (a + 11 * h + 22 * l) // 451
    month, day = divmod(h + l - 7 * m + 114, 31)
    return date(year, month, day + 1)


def norway(year: int) -> dict[date, str]:
    """Norway's public holidays (helligdager), Sundays among them."""
    sunday = easter(year)
    moving = {-3: "Maundy Thursday", -2: "Good Friday", 0: "Easter Sunday", 1: "Easter Monday",
              39: "Ascension Day", 49: "Whit Sunday", 50: "Whit Monday"}
    days = {date(year, 1, 1): "New Year's Day", date(year, 5, 1): "Labour Day",
            date(year, 5, 17): "Constitution Day", date(year, 12, 25): "Christmas Day",
            date(year, 12, 26): "Boxing Day"}
    for offset, name in moving.items():
        days.setdefault(sunday + timedelta(days=offset), name)
    return days


COUNTRIES: dict[str, Callable[[int], dict[date, str]]] = {"NO": norway}


def parse_ics(text: str) -> set[date]:
    """The days an ICS calendar's events cover. An all-day event's DTEND is the day after its last."""
    days: set[date] = set()
    in_event = False
    start = end = None
    for line in _unfolded(text):
        name, _, value = line.partition(":")
        key, value = name.split(";", 1)[0].strip().upper(), value.strip()
        if key == "BEGIN" and value.upper() == "VEVENT":
            in_event, start, end = True, None, None
        elif key == "END" and value.upper() == "VEVENT":
            if start:
                days |= _event_days(start, end)
            in_event = False
        elif in_event and key == "DTSTART":
            start = value
        elif in_event and key == "DTEND":
            end = value
    return days


def _unfolded(text: str) -> list[str]:
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


def _ics_date(value: str) -> date:
    try:
        return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
    except ValueError:
        raise Refusal(f"the holiday calendar has a date it can't read: {value!r}") from None


def _event_days(start: str, end: str | None) -> set[date]:
    first = _ics_date(start)
    all_day = len(start) == 8 and end is not None and len(end) == 8
    if not all_day:
        return {first}
    after = _ics_date(end)
    return {first + timedelta(days=n) for n in range(max(1, (after - first).days))}


def ics_days(source: str, cache_dir: Path) -> set[date]:
    """The days in an ICS calendar at a path or URL. A URL's copy is kept a week, and used when a fetch fails."""
    if source.startswith(ICS_SCHEMES):
        return parse_ics(_fetched(source, cache_dir))
    file = Path(source).expanduser()
    try:
        return parse_ics(file.read_text(encoding="utf-8"))
    except OSError as error:
        raise Refusal(f"can't read the holiday calendar {file}: {error.strerror}") from None


def _fetched(url: str, cache_dir: Path) -> str:
    cached = cache_dir / f"holidays-{hashlib.sha256(url.encode()).hexdigest()[:16]}.ics"
    if cached.exists() and time.time() - cached.stat().st_mtime < ICS_CACHE_SECONDS:
        return cached.read_text(encoding="utf-8")
    try:
        with urllib.request.urlopen(url, timeout=FETCH_TIMEOUT) as response:
            text = response.read().decode("utf-8")
    except (OSError, ValueError) as error:
        if cached.exists():
            return cached.read_text(encoding="utf-8")
        raise Refusal(f"can't fetch the holiday calendar {url}: {error}") from None
    cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    partial = cached.with_suffix(".part")
    partial.write_text(text, encoding="utf-8")
    os.replace(partial, cached)
    return text


def holiday_calendar(country: str | None, ics: str | None, cache_dir: Path) -> Callable[[int], set[date]]:
    """The holidays of a year, from a country's rules and an ICS calendar. The calendar is read on first use."""
    rules = COUNTRIES[country] if country else None

    @cache
    def calendar_days() -> frozenset[date]:
        return frozenset(ics_days(ics, cache_dir)) if ics else frozenset()

    @cache
    def of_year(year: int) -> set[date]:
        days = set(rules(year)) if rules else set()
        return days | {day for day in calendar_days() if day.year == year}

    return of_year


class WorkingDays:
    def __init__(self, holidays: Callable[[int], set[date]], days_off: Iterable[date] = ()):
        self._holidays = holidays
        self._days_off = set(days_off)

    def is_working(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self._holidays(day.year) and day not in self._days_off

    def add(self, start: date, count: int) -> date:
        """The day `count` working days after `start`."""
        day = start
        while count > 0:
            day += timedelta(days=1)
            if self.is_working(day):
                count -= 1
        return day
