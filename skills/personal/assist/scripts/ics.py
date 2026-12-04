"""Reading a published calendar: the events of its iCalendar text in a window of time, with repeats expanded
(repeats.py).

`read` returns each occurrence that overlaps the window, in the user's timezone. An event's id is its UID, or for one
without a UID a digest of its start and title; an occurrence of a repeat adds "/" and its original start (a date for
an all-day repeat, else a UTC time), so an occurrence that moved keeps its id. A skipped or moved day given as a date
for a timed repeat, or as a time for an all-day one, still finds its occurrence. Cancelled events and occurrences are
left out, and a cancelled series takes its moved occurrences with it. A TZID may name an IANA zone, a Windows zone as
Outlook writes them, or a zone the calendar defines itself; a time with none, or with a zone none of these knows, is
in the user's timezone. An event that can't be read is left out and counted in `unread`, and so is the rest of a
repeat whose rule can't be read: its first occurrence stays.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Iterator
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import repeats
from times import overlaps
from windows_zones import WINDOWS_ZONES

NO_TITLE = "(no title)"
DURATION = re.compile(r"^([+-])?P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?$")
OFFSET = re.compile(r"^([+-])(\d{2})(\d{2})(\d{2})?$")
MARGIN = timedelta(days=2)  # wider than any zone's offset, so a repeat is expanded past the window's edges


class NotACalendar(ValueError):
    """What a link served has no VCALENDAR, such as a sign-in page."""


@dataclass(frozen=True)
class Occurrence:
    id: str
    series: str | None  # the UID, when the event repeats
    title: str
    start: datetime     # in the user's timezone; an all-day event starts and ends at midnight
    end: datetime       # exclusive: an all-day event ends at the start of the day after its last
    all_day: bool
    out_of_office: bool


@dataclass(frozen=True)
class Contents:
    """What a calendar holds in a window: its occurrences, and how many events it couldn't read."""
    events: list[Occurrence]
    unread: int


def read(text: str, tz: tzinfo, first: datetime, last: datetime) -> Contents:
    """The occurrences that overlap the window from `first` up to `last`, in order of start."""
    calendars = [c for c in _components(text).children if c.name == "VCALENDAR"]
    if not calendars:
        raise NotACalendar("no BEGIN:VCALENDAR")
    found: list[Occurrence] = []
    unread = 0
    for calendar in calendars:
        reader = _Reader(_Zones(calendar, tz), tz, first, last)
        for component in calendar.children:
            if component.name == "VEVENT":
                reader.take(component)
        found += reader.occurrences()
        unread += reader.unread
    inside = [o for o in found if overlaps(o.start, o.end, first, last)]
    return Contents(sorted(inside, key=lambda o: (o.start, o.id)), unread)


def unfolded(text: str) -> list[str]:
    """A calendar's content lines, with each line folded onto the next ones joined again."""
    lines: list[str] = []
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if raw[:1] in (" ", "\t") and lines:
            lines[-1] += raw[1:]
        else:
            lines.append(raw)
    return lines


@dataclass
class _Component:
    name: str
    props: list[tuple[str, dict[str, str], str]] = field(default_factory=list)
    children: list[_Component] = field(default_factory=list)

    def get(self, name: str) -> tuple[dict[str, str], str] | None:
        return next(((params, value) for key, params, value in self.props if key == name), None)

    def every(self, name: str) -> list[tuple[dict[str, str], str]]:
        return [(params, value) for key, params, value in self.props if key == name]

    def text(self, name: str) -> str:
        found = self.get(name)
        return found[1].strip() if found else ""


def _components(text: str) -> _Component:
    root = _Component("")
    stack = [root]
    for line in unfolded(text):
        parsed = _content_line(line)
        if not parsed:
            continue
        name, params, value = parsed
        if name == "BEGIN":
            child = _Component(value.strip().upper())
            stack[-1].children.append(child)
            stack.append(child)
        elif name == "END":
            names = [c.name for c in stack[1:]]
            if value.strip().upper() in names:
                del stack[len(names) - names[::-1].index(value.strip().upper()):]
        else:
            stack[-1].props.append((name, params, value))
    return root


def _content_line(line: str) -> tuple[str, dict[str, str], str] | None:
    """A line's name, parameters and value: NAME;PARAM=a;PARAM="b:c":value."""
    quoted, cut = False, None
    for n, char in enumerate(line):
        if char == '"':
            quoted = not quoted
        elif char == ":" and not quoted:
            cut = n
            break
    if cut is None:
        return None
    name, *params = _split_unquoted(line[:cut], ";")
    pairs = (param.partition("=") for param in params)
    return name.strip().upper(), {key.strip().upper(): value.strip('"') for key, _, value in pairs}, line[cut + 1:]


def _split_unquoted(text: str, separator: str) -> list[str]:
    parts, current, quoted = [], "", False
    for char in text:
        if char == '"':
            quoted = not quoted
        if char == separator and not quoted:
            parts.append(current)
            current = ""
        else:
            current += char
    return parts + [current]


class _Zones:
    """The zone a TZID names, found once each."""

    def __init__(self, calendar: _Component, default: tzinfo):
        self._defined = {zone.text("TZID"): zone for zone in calendar.children if zone.name == "VTIMEZONE"}
        self._default = default
        self._known: dict[str, tzinfo] = {}

    def __call__(self, tzid: str | None) -> tzinfo:
        if not tzid:
            return self._default
        if tzid not in self._known:
            name = tzid.strip().strip('"').lstrip("/")
            self._known[tzid] = (_iana(name) or _iana(WINDOWS_ZONES.get(name))
                                 or _DefinedZone.of(self._defined.get(tzid))
                                 or self._default)
        return self._known[tzid]


def _iana(name: str | None) -> tzinfo | None:
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


class _DefinedZone(tzinfo):
    """A zone the calendar defines in a VTIMEZONE, as Outlook does for a "Customized Time Zone": its STANDARD and
    DAYLIGHT parts each give an offset from their onsets on, and each onset is written in the wall time before it. A
    wall time in the hour a change repeats counts as the first of the two."""

    def __init__(self, name: str, parts: list[tuple[datetime, timedelta, timedelta, repeats.Rule | None]]):
        self._name = name
        self._parts = parts  # (onset, offset from it on, offset before it, rule)
        self._onsets: dict[int, list[tuple[datetime, timedelta, timedelta]]] = {}

    @classmethod
    def of(cls, zone: _Component | None) -> _DefinedZone | None:
        if zone is None:
            return None
        parts = []
        for part in zone.children:
            if part.name in ("STANDARD", "DAYLIGHT"):
                try:
                    onset = datetime.strptime(part.text("DTSTART")[:15], "%Y%m%dT%H%M%S")
                    rule = repeats.parse(part.text("RRULE")) if part.get("RRULE") else None
                    after = _offset(part.text("TZOFFSETTO"))
                    before = _offset(part.text("TZOFFSETFROM")) if part.get("TZOFFSETFROM") else after
                    parts.append((onset, after, before, rule))
                except ValueError:
                    continue
        return cls(zone.text("TZID"), parts) if parts else None

    def utcoffset(self, dt: datetime | None) -> timedelta:
        if dt is None:
            return self._parts[0][1]
        local = dt.replace(tzinfo=None)
        known = [onset for onset in self._year(local.year) + self._year(local.year - 1) if onset[0] <= local]
        return max(known)[1] if known else min(self._parts, key=lambda part: part[0])[1]

    def dst(self, dt: datetime | None) -> timedelta:
        return timedelta(0)

    def tzname(self, dt: datetime | None) -> str:
        return self._name

    def fromutc(self, dt: datetime) -> datetime:
        """A UTC time in the zone's wall time, found from the onsets' own moments in UTC: tzinfo's default needs a
        dst() this zone doesn't know, and would put a time on the eve of a change on the wrong side of it."""
        utc = dt.replace(tzinfo=None)
        onsets = [onset for year in (utc.year - 1, utc.year, utc.year + 1) for onset in self._year(year)]
        passed = [(moment - before, after) for moment, after, before in onsets if moment - before <= utc]
        offset = max(passed)[1] if passed else min(self._parts, key=lambda part: part[0])[1]
        return (utc + offset).replace(tzinfo=self)

    def _year(self, year: int) -> list[tuple[datetime, timedelta, timedelta]]:
        if year not in self._onsets:
            end, found = datetime(year, 12, 31, 23, 59), []
            for onset, after, before, rule in self._parts:
                times = repeats.starts(rule, onset, None, end, date(year, 1, 1)) if rule else iter([onset])
                found += [(moment, after, before) for moment in times if moment.year == year]
            self._onsets[year] = found
        return self._onsets[year]


@dataclass(frozen=True)
class _Event:
    uid: str
    title: str
    start: date          # a date for an all-day event, else a datetime in the event's own zone
    length: timedelta
    cancelled: bool
    out_of_office: bool
    rule: str | None
    excluded: tuple[date, ...]  # EXDATE's days or times, as written

    @property
    def all_day(self) -> bool:
        return not isinstance(self.start, datetime)


class _Reader:
    """The events of one VCALENDAR, gathered by UID, and the occurrences they make in the window."""

    def __init__(self, zones: _Zones, tz: tzinfo, first: datetime, last: datetime):
        self.zones, self.tz, self.first, self.last = zones, tz, first, last
        self.masters: dict[str, _Event] = {}
        self.moved: dict[str, list[tuple[date, _Event]]] = {}  # by UID: each occurrence's RECURRENCE-ID and event
        self.unread = 0

    def take(self, component: _Component) -> None:
        try:
            event = self._event(component)
            recurrence = component.get("RECURRENCE-ID")
            if recurrence:
                self.moved.setdefault(event.uid, []).append((self._when(recurrence), event))
            else:
                self.masters.setdefault(event.uid, event)
        except (ValueError, TypeError):
            self.unread += 1

    def occurrences(self) -> list[Occurrence]:
        found = []
        for uid, master in self.masters.items():
            moved = self.moved.pop(uid, [])
            if master.cancelled:
                continue
            if not master.rule:
                found.append(self._occurrence(master, master.start, uid, None))
                continue
            excluded = {_day(value, master) for value in master.excluded}
            replaced = {_day(original, master): event for original, event in moved}
            for start in self._starts(master):
                if _day(start, master) not in excluded | set(replaced):
                    found.append(self._occurrence(master, start, f"{uid}/{_key(start, master.all_day)}", uid))
            found += [self._occurrence(event, event.start, f"{uid}/{_key(_start_on(day, master), master.all_day)}", uid)
                      for day, event in replaced.items() if not event.cancelled]
        for uid, moved in self.moved.items():  # moved occurrences of a series the calendar doesn't hold
            found += [self._occurrence(event, event.start, f"{uid}/{_key(original, event.all_day)}", uid)
                      for original, event in moved if not event.cancelled]
        return found

    def _starts(self, master: _Event) -> Iterator[date]:
        """The starts of a repeat: dates for an all-day event, else datetimes in the event's own zone."""
        try:
            rule = repeats.parse(master.rule or "")
            until = self._until(rule.until, master)
        except ValueError:
            self.unread += 1
            yield master.start
            return
        if master.all_day:
            last, since = self.last.astimezone(self.tz).date(), self.first.astimezone(self.tz).date()
            yield from repeats.starts(rule, master.start, until, last, since - master.length)
            return
        zone = master.start.tzinfo
        last = self.last.astimezone(timezone.utc).replace(tzinfo=None) + MARGIN
        since = (self.first.astimezone(timezone.utc) - MARGIN - master.length).date()
        for start in repeats.starts(rule, master.start.replace(tzinfo=None), until, last, since):
            yield start.replace(tzinfo=zone)

    def _until(self, text: str | None, master: _Event) -> date | None:
        """A rule's UNTIL in the terms its expansion runs in: a date, or the event zone's wall time."""
        if text is None:
            return None
        value = self._when(({}, text))
        if master.all_day:
            return value.astimezone(self.tz).date() if isinstance(value, datetime) else value
        if not isinstance(value, datetime):
            return datetime.combine(value, time.max)
        return value.astimezone(master.start.tzinfo).replace(tzinfo=None)

    def _occurrence(self, event: _Event, start: date, occurrence_id: str, series: str | None) -> Occurrence:
        if event.all_day:
            begin = datetime.combine(start, time(), tzinfo=self.tz)
            end = datetime.combine(start + event.length, time(), tzinfo=self.tz)
        else:
            begin, end = start, start + event.length
        return Occurrence(occurrence_id, series, event.title, begin.astimezone(self.tz), end.astimezone(self.tz),
                          event.all_day, event.out_of_office)

    def _event(self, component: _Component) -> _Event:
        start_line = component.get("DTSTART")
        if not start_line:
            raise ValueError("an event needs a DTSTART")
        uid = component.text("UID") or "no-uid-" + hashlib.sha256(
            f"{start_line[1]}/{component.text('SUMMARY')}".encode()).hexdigest()[:16]
        start = self._when(start_line)
        end = self._when(component.get("DTEND")) if component.get("DTEND") else None
        if component.text("X-MICROSOFT-CDO-ALLDAYEVENT").upper() == "TRUE" and isinstance(start, datetime):
            start, end = start.date(), end.date() if isinstance(end, datetime) else end
        if isinstance(start, datetime):
            length = (end - start if isinstance(end, datetime) else _duration(component.text("DURATION")))
        else:
            length = (timedelta(days=(end - start).days) if end is not None and not isinstance(end, datetime)
                      else _duration(component.text("DURATION")))
            length = max(length, timedelta(days=1))
        excluded = tuple(self._when((params, value)) for params, values in component.every("EXDATE")
                         for value in values.split(",") if value.strip())
        return _Event(uid, _title(component.text("SUMMARY")), start, max(length, timedelta(0)),
                      component.text("STATUS").upper() == "CANCELLED",
                      component.text("X-MICROSOFT-CDO-BUSYSTATUS").upper() == "OOF",
                      component.text("RRULE") or None, excluded)

    def _when(self, line: tuple[dict[str, str], str]) -> date:
        """A DATE or DATE-TIME value: a date, or a datetime in UTC, its TZID's zone, or the user's timezone."""
        params, value = line
        value = value.strip()
        if params.get("VALUE", "").upper() == "DATE" or len(value) == 8:
            return date(int(value[0:4]), int(value[4:6]), int(value[6:8]))
        moment = datetime.strptime(value[:15], "%Y%m%dT%H%M%S")
        if value.upper().endswith("Z"):
            return moment.replace(tzinfo=timezone.utc)
        return moment.replace(tzinfo=self.zones(params.get("TZID")))


def _key(value: date, all_day: bool) -> str:
    """How an occurrence of a repeat is known in its id: its date for an all-day repeat, else its start in UTC."""
    if isinstance(value, datetime) and not all_day:
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (value.date() if isinstance(value, datetime) else value).isoformat()


def _day(value: date, master: _Event) -> date:
    """The day in the series' own wall time that a start, an EXDATE or a RECURRENCE-ID names. A repeat gives at most
    one start a day, so the day alone says which occurrence is meant. A time at the series' time of day counts by its
    day in the series' zone, and so does any other time but midnight: Outlook names some series' moved occurrences at
    midnight, in a zone that may not be the series' own, so midnight counts by its date as written. A time named for
    an all-day repeat counts by its own date."""
    if not isinstance(value, datetime):
        return value
    if master.all_day:
        return value.date()
    there = value.astimezone(master.start.tzinfo)
    return value.date() if value.time() == time() and there.time() != master.start.time() else there.date()


def _start_on(day: date, master: _Event) -> date:
    """The series' start on `day`, which a moved occurrence's id keeps."""
    return day if master.all_day else datetime.combine(day, master.start.time(), tzinfo=master.start.tzinfo)


def _title(text: str) -> str:
    """A SUMMARY's text on one line, with its escapes read."""
    chars, n = [], 0
    while n < len(text):
        if text[n] == "\\" and n + 1 < len(text):
            chars.append(" " if text[n + 1] in "nN" else text[n + 1])
            n += 2
        else:
            chars.append(text[n])
            n += 1
    return " ".join("".join(chars).split()) or NO_TITLE


def _duration(text: str) -> timedelta:
    if not text:
        return timedelta(0)
    found = DURATION.match(text.strip().upper())
    if not found:
        raise ValueError(f"a DURATION it can't read: {text}")
    sign, weeks, days, hours, minutes, seconds = found.groups()
    length = timedelta(weeks=int(weeks or 0), days=int(days or 0), hours=int(hours or 0), minutes=int(minutes or 0),
                       seconds=int(seconds or 0))
    return -length if sign == "-" else length


def _offset(text: str) -> timedelta:
    found = OFFSET.match(text.strip())
    if not found:
        raise ValueError(f"an offset it can't read: {text}")
    sign, hours, minutes, seconds = found.groups()
    length = timedelta(hours=int(hours), minutes=int(minutes), seconds=int(seconds or 0))
    return -length if sign == "-" else length
