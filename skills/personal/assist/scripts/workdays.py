"""Working days: Monday to Friday, less public holidays and the user's days off.

Holidays come from built-in rules for a country (Norway), from an ICS calendar file or URL, or both.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from functools import cache
from pathlib import Path
from typing import Callable, Iterable

import fetched
import files
import ics
from errors import Refusal

ICS_SCHEMES = ("http://", "https://", "file://")
ICS_CACHE_SECONDS = 7 * 24 * 3600
FETCH_TIMEOUT = 10
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
ONE_DAY = timedelta(days=1)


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


@dataclass(frozen=True)
class IcsHolidays:
    """The days the events of a holiday calendar cover, read a year at a time (ics.py)."""
    text: str = ""

    def of_year(self, year: int) -> set[date]:
        if not self.text:
            return set()
        first, last = datetime(year, 1, 1, tzinfo=timezone.utc), datetime(year + 1, 1, 1, tzinfo=timezone.utc)
        days = set()
        for event in ics.read(self.text, timezone.utc, first, last).events:
            day, after = event.start.date(), event.end.date() if event.all_day else event.start.date() + ONE_DAY
            while day < after:
                if day.year == year:
                    days.add(day)
                day += ONE_DAY
        return days


def parse_ics(text: str) -> IcsHolidays:
    """A holiday calendar, with its repeats expanded as for the user's calendars. A calendar that holds an event or a
    rule this can't read is refused rather than guessed at."""
    try:
        unread = ics.read(text, timezone.utc, EPOCH, EPOCH).unread
    except ics.NotACalendar:
        raise Refusal("the holiday calendar isn't an ICS calendar") from None
    if unread:
        raise Refusal(f"the holiday calendar has {unread} event(s) this can't read; "
                      "use a calendar that lists each year's days")
    return IcsHolidays(text)


def ics_days(source: str, cache_dir: Path) -> IcsHolidays:
    """The days in an ICS calendar at a path or URL. A URL's copy is kept a week, and used when a fetch fails."""
    if source.startswith(ICS_SCHEMES):
        return parse_ics(_fetched(source, cache_dir))
    file = Path(source).expanduser()
    try:
        return parse_ics(file.read_text(encoding="utf-8"))
    except OSError as error:
        raise Refusal(f"can't read the holiday calendar {file}: {error.strerror}") from None


def _fetched(url: str, cache_dir: Path) -> str:
    cached = fetched.copy_path(cache_dir, "holidays-", url)
    if cached.exists() and time.time() - cached.stat().st_mtime < ICS_CACHE_SECONDS:
        return cached.read_text(encoding="utf-8")
    try:
        text = fetched.fetch(url, FETCH_TIMEOUT)
    except (OSError, ValueError) as error:
        if cached.exists():
            return cached.read_text(encoding="utf-8")
        raise Refusal(f"can't fetch the holiday calendar {url}: {fetched.why(error, url)}") from None
    cache_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    files.replace(cached, text)
    return text


def holiday_calendar(country: str | None, ics: str | None, cache_dir: Path) -> Callable[[int], dict[date, str]]:
    """The holidays of a year with their names, from a country's rules and an ICS calendar. The calendar is read on
    first use, and its days have no names of their own here."""
    rules = COUNTRIES[country] if country else None

    @cache
    def calendar() -> IcsHolidays:
        return ics_days(ics, cache_dir) if ics else IcsHolidays()

    @cache
    def of_year(year: int) -> dict[date, str]:
        return {**{day: "Holiday" for day in calendar().of_year(year)}, **(rules(year) if rules else {})}

    return of_year


class WorkingDays:
    SEARCH_DAYS = 3660  # ten years: a calendar with no working day in that time is wrong

    def __init__(self, holidays: Callable[[int], dict[date, str]], days_off: Iterable[date] = ()):
        self._holidays = holidays
        self._days_off = set(days_off)

    def is_working(self, day: date) -> bool:
        return day.weekday() < 5 and day not in self._holidays(day.year) and day not in self._days_off

    def is_day_off(self, day: date) -> bool:
        return day in self._days_off

    def holidays_between(self, first: date, last: date) -> dict[date, str]:
        """The holidays from `first` to `last`, with their names."""
        return {day: name for year in range(first.year, last.year + 1)
                for day, name in sorted(self._holidays(year).items()) if first <= day <= last}

    def days_off_between(self, first: date, last: date) -> list[date]:
        return sorted(day for day in self._days_off if first <= day <= last)

    def add(self, start: date, count: int) -> date:
        """The day `count` working days after `start`."""
        day = start
        for _ in range(count):
            day = self._next(day, 1)
        return day

    def previous(self, day: date) -> date:
        """The last working day before `day`."""
        return self._next(day, -1)

    def _next(self, start: date, step: int) -> date:
        day = start
        for _ in range(self.SEARCH_DAYS):
            day += timedelta(days=step)
            if self.is_working(day):
                return day
        raise Refusal(f"the holiday calendar leaves no working day within ten years of {start}")
