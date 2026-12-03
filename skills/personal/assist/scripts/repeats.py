"""A repeating event's rule (RFC 5545's RRULE), expanded into its starts in the wall time of the event's zone.

It reads the rules Outlook and iCloud write: daily, weekly, monthly and yearly repeats with an INTERVAL; BYDAY, with
ordinals such as 2TU or -1FR; BYMONTHDAY, BYMONTH and BYSETPOS; WKST; and a COUNT or an UNTIL. A rule with any other
part is refused with UnreadableRule, since the days it would give can't be guessed.
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Iterator

FREQUENCIES = ("DAILY", "WEEKLY", "MONTHLY", "YEARLY")
WEEKDAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
PARTS = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
MOST_PERIODS = 100_000  # a rule still going after this many days, weeks, months or years is stopped


class UnreadableRule(ValueError):
    pass


@dataclass(frozen=True)
class Rule:
    freq: str
    interval: int = 1
    count: int | None = None
    until: str | None = None  # as the rule writes it: the reader knows the event's zone
    by_day: tuple[tuple[int, int], ...] = ()  # (ordinal, weekday from 0 for Monday); ordinal 0 is every one
    by_month_day: tuple[int, ...] = ()
    by_month: tuple[int, ...] = ()
    by_set_pos: tuple[int, ...] = ()
    week_start: int = 0


def parse(text: str) -> Rule:
    try:
        parts = dict(part.split("=", 1) for part in text.strip().upper().split(";") if part)
        rule = Rule(
            freq=parts["FREQ"],
            interval=int(parts.get("INTERVAL", 1)),
            count=int(parts["COUNT"]) if "COUNT" in parts else None,
            until=parts.get("UNTIL"),
            by_day=tuple(_weekday(day) for day in _listed(parts, "BYDAY")),
            by_month_day=tuple(map(int, _listed(parts, "BYMONTHDAY"))),
            by_month=tuple(map(int, _listed(parts, "BYMONTH"))),
            by_set_pos=tuple(map(int, _listed(parts, "BYSETPOS"))),
            week_start=WEEKDAYS.index(parts.get("WKST", "MO")),
        )
    except (KeyError, ValueError):
        raise UnreadableRule(text) from None
    if (set(parts) - PARTS or rule.freq not in FREQUENCIES or rule.interval < 1
            or (rule.count is not None and rule.count < 1)
            or not all(1 <= abs(day) <= 31 for day in rule.by_month_day)
            or not all(1 <= month <= 12 for month in rule.by_month)
            or not all(1 <= abs(pos) <= 366 for pos in rule.by_set_pos)):
        raise UnreadableRule(text)
    return rule


def starts(rule: Rule, first: date, until: date | None, last: date, since: date) -> Iterator[date]:
    """The starts the rule gives, in order: `first`, the event's own start, which always counts, then each one after
    it up to `until` (included) and the rule's count, and none after `last`. `first`, `until` and `last` are all
    dates or all naive datetimes in the event's wall time; a repeat with a time of day keeps `first`'s. Periods that
    end before the day `since` may be skipped when the rule has no count, so starts before it may be left out."""
    if first > last:
        return
    yield first
    given = 1
    timed = isinstance(first, datetime)
    day0 = first.date() if timed else first
    last_day = last.date() if isinstance(last, datetime) else last
    start = 0 if rule.count is not None else _skipped(rule, day0, since)
    for k in range(start, start + MOST_PERIODS):
        begin, days = _period(rule, day0, k)
        if begin > last_day:
            return
        for day in _chosen(rule, days):
            moment = datetime.combine(day, first.time()) if timed else day
            if moment <= first:
                continue
            if (until is not None and moment > until) or moment > last:
                return
            yield moment
            given += 1
            if rule.count is not None and given >= rule.count:
                return


def _weekday(text: str) -> tuple[int, int]:
    ordinal, name = text[:-2], text[-2:]
    if not -53 <= int(ordinal or 0) <= 53:
        raise ValueError(text)
    return int(ordinal or 0), WEEKDAYS.index(name)


def _listed(parts: dict[str, str], key: str) -> list[str]:
    return [value for value in parts.get(key, "").split(",") if value]


def _skipped(rule: Rule, day0: date, since: date) -> int:
    """How many periods end before `since`, or fewer."""
    if since <= day0:
        return 0
    months = (since.year - day0.year) * 12 + since.month - day0.month
    periods = {"DAILY": (since - day0).days, "WEEKLY": (since - day0).days // 7, "MONTHLY": months,
               "YEARLY": since.year - day0.year}[rule.freq]
    return max(0, periods // rule.interval - 1)


def _period(rule: Rule, day0: date, k: int) -> tuple[date, list[date]]:
    """The k-th period of the rule (a day, week, month or year, an interval apart): its first day, and its days that
    the rule's weekdays, month days and months allow."""
    step = k * rule.interval
    if rule.freq == "DAILY":
        day = day0 + timedelta(days=step)
        return day, [day]
    if rule.freq == "WEEKLY":
        begin = day0 - timedelta(days=(day0.weekday() - rule.week_start) % 7) + timedelta(weeks=step)
        wanted = {weekday for _, weekday in rule.by_day} or {day0.weekday()}
        week = (begin + timedelta(days=n) for n in range(7))
        return begin, [day for day in week if day.weekday() in wanted]
    if rule.freq == "MONTHLY":
        years, month = divmod(day0.month - 1 + step, 12)
        return date(day0.year + years, month + 1, 1), _in_month(rule, day0.year + years, month + 1, day0)
    year = day0.year + step
    return date(year, 1, 1), _in_year(rule, year, day0)


def _chosen(rule: Rule, days: list[date]) -> list[date]:
    """A period's days, limited by the parts that only limit at its frequency, in order and picked by BYSETPOS."""
    if rule.freq != "YEARLY" and rule.by_month:
        days = [day for day in days if day.month in rule.by_month]
    if rule.freq == "DAILY" and rule.by_day:
        days = [day for day in days if day.weekday() in {weekday for _, weekday in rule.by_day}]
    if rule.freq == "DAILY" and rule.by_month_day:
        days = [day for day in days if _month_day(day) & set(rule.by_month_day)]
    days = sorted(set(days))
    if rule.by_set_pos:
        days = sorted({days[pos - 1 if pos > 0 else pos] for pos in rule.by_set_pos if abs(pos) <= len(days)})
    return days


def _in_month(rule: Rule, year: int, month: int, day0: date) -> list[date]:
    length = calendar.monthrange(year, month)[1]
    if not rule.by_day and not rule.by_month_day:
        return [date(year, month, day0.day)] if day0.day <= length else []
    every = [date(year, month, n) for n in range(1, length + 1)]
    days = every
    if rule.by_month_day:
        days = [day for day in days if _month_day(day) & set(rule.by_month_day)]
    if rule.by_day:
        days = [day for day in days if day in _weekdays(every, rule.by_day)]
    return days


def _in_year(rule: Rule, year: int, day0: date) -> list[date]:
    if rule.by_month or rule.by_month_day:
        return [day for month in (sorted(rule.by_month) or range(1, 13)) for day in _in_month(rule, year, month, day0)]
    if rule.by_day:
        every = [date(year, 1, 1) + timedelta(days=n) for n in range(366 if calendar.isleap(year) else 365)]
        return sorted(_weekdays(every, rule.by_day))
    try:
        return [day0.replace(year=year)]
    except ValueError:  # 29 February, in a year without one
        return []


def _weekdays(span: list[date], by_day: tuple[tuple[int, int], ...]) -> set[date]:
    """The days of a month or year that BYDAY names: every Tuesday, or the second (2TU) or last (-1TU) one."""
    found: set[date] = set()
    for ordinal, weekday in by_day:
        matching = [day for day in span if day.weekday() == weekday]
        if ordinal == 0:
            found.update(matching)
        elif abs(ordinal) <= len(matching):
            found.add(matching[ordinal - 1 if ordinal > 0 else ordinal])
    return found


def _month_day(day: date) -> set[int]:
    """The day's number in its month, counted from the start and from the end (-1 for the last)."""
    return {day.day, day.day - calendar.monthrange(day.year, day.month)[1] - 1}
