"""The user's calendars, read by the heartbeat from their published links with no model, and merged into one.

`refresh` fetches each link in the settings' `calendars`, about once a sweep period and at once when the list
changes. It keeps the last copy each link served in `calendars/` beside the agenda, for when a fetch fails, and
writes `calendars.json` there: the events from the first of last month to the end of next month, the span the
pane's month grid steps over, merged by id across the calendars with every calendar's label, and the work calendar's
out-of-office days. `window` reads that file for a view. The tick hands each new reading to `apply`: events in the
next 14 days become or update event items from the source `calendar`, an open one that has left the calendar in
that span closes, and the work calendar's days off replace the agenda's calendar days for the span read. When a
calendar can't be read and has no copy, nothing closes, and without the work calendar the days off stay as they
were.

A link is a secret, since anyone who has it reads the calendar. It stays in the settings file: the merged copy holds
ids, titles and times, never a link or a description, and an error names the calendar by its label.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path
from urllib.parse import urlsplit

import clock
import ics
import items
import store
import sweep
from settings import Calendar, Settings
from times import iso

FILE = "calendars.json"
COPIES = "calendars"
SOURCE = items.CALENDAR
AHEAD = timedelta(days=14)
FETCH_TIMEOUT = 20
MOST_BYTES = 20 * 1024 * 1024
USER_AGENT = "assist-calendar-reader/1.0"
REMOVED = "removed from your calendar"


def refresh(settings: Settings, state: Path, now: datetime, force: bool = False) -> dict | None:
    """Reads the calendars and writes the merged copy, when the last reading is half a sweep period old or the
    calendars in the settings changed, or when forced. Returns the new reading, or None when none was due."""
    file = state / FILE
    if not settings.calendars:
        file.unlink(missing_ok=True)
        _drop_copies(state / COPIES, set())
        return None
    config = _digest(json.dumps([[c.label, c.link, c.work] for c in settings.calendars]))
    last = load(state)
    if not force and last and last.get("config") == config:
        age = now - datetime.fromisoformat(last["readAt"])
        if timedelta(0) <= age < timedelta(minutes=settings.sweep_minutes) / 2:
            return None
    tz = settings.timezone
    first, last_day = clock.months_around(now.astimezone(tz).date())
    start, end = _midnight(first, tz), _midnight(last_day + timedelta(days=1), tz)
    with ThreadPoolExecutor(max_workers=len(settings.calendars)) as pool:
        read = list(pool.map(lambda c: _read(c, state / COPIES, now, tz, start, end), settings.calendars))
    _drop_copies(state / COPIES, {_digest(c.link) for c in settings.calendars})
    reading = {"readAt": iso(now), "config": config, "from": iso(first), "to": iso(last_day),
               "complete": all(feed is not None for feed, _ in read), "calendars": [outcome for _, outcome in read],
               **_days_off(settings.calendars, read, tz, first, last_day), "events": _merged(settings.calendars, read)}
    _write(state, file, reading)
    return reading


def load(state: Path) -> dict | None:
    """The last reading, or None before the first or for a file that isn't one."""
    try:
        reading = json.loads((state / FILE).read_text(encoding="utf-8"))
        datetime.fromisoformat(reading["readAt"])
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return reading if isinstance(reading.get("events"), list) else None


def window(start: datetime, end: datetime, directory: Path | None = None) -> list[dict]:
    """The merged events of the last reading that overlap the time from `start` up to `end`, in order: each an id,
    title, start, end, allDay, labels, and for an occurrence of a repeat its series. An all-day event's start and end
    are its first and last days, which cover whole days in `start`'s timezone."""
    reading = load(directory or store.state_dir())
    if not reading:
        return []
    found = []
    for event in reading["events"]:
        begins, ends = _bounds(event, start.tzinfo)
        if begins < end and (ends > start if ends > begins else begins >= start):
            found.append(event)
    return found


def unapplied(agenda: dict, state: Path) -> dict | None:
    """The last reading, when the agenda hasn't taken it yet."""
    reading = load(state)
    taken = agenda["sources"].get(SOURCE, {}).get("checkedAt")
    if reading and (not taken or datetime.fromisoformat(reading["readAt"]) > datetime.fromisoformat(taken)):
        return reading
    return None


def forget(agenda: dict) -> None:
    """Drops what the calendars left in the agenda once the settings list none: their source's state and their days
    off. Their items stay, and pass."""
    agenda["sources"].pop(SOURCE, None)
    agenda["calendarOff"] = []


def apply(agenda: dict, now: datetime, tz: tzinfo, reading: dict) -> dict:
    """Takes a reading into the agenda, as `sweep.apply` takes a sweep's result, and returns what that gives."""
    horizon = now + AHEAD
    seen = {event["id"]: event for event in reading["events"]}
    held = {ref["ref"]: item for item in agenda["items"].values() if items.is_open(item)
            for ref in item["sources"] if ref["source"] == SOURCE}
    doc: dict = {
        "swept": {SOURCE: _outcome(reading)},
        "add": [_event_item(event) for event in reading["events"]
                if event["id"] in held or _overlaps(_bounds(event, tz), now, horizon)],
        "close": [{"source": SOURCE, "ref": ref, "reason": REMOVED} for ref, item in held.items()
                  if reading["complete"] and ref not in seen and item["kind"] == "event"
                  and _overlaps(items.event_span(item, tz), now, horizon)],
    }
    if "daysOff" in reading:
        doc["calendarOff"] = {"from": reading["from"], "to": reading["to"], "days": reading["daysOff"]}
    result = sweep.apply(agenda, now, tz, doc)
    for ref, item in held.items():
        title = _line(seen[ref]["title"]) if ref in seen else item["title"]
        if items.is_open(item) and item["origin"] == SOURCE and title != item["title"]:
            items.edit(agenda, now, tz, item["id"], title)
    return result


def summary(reading: dict) -> dict:
    """What `agenda.py calendars` shows of a reading: how each calendar went, and the counts."""
    return {"readAt": reading["readAt"], "from": reading["from"], "to": reading["to"],
            "calendars": reading["calendars"], "events": len(reading["events"]),
            "daysOff": reading.get("daysOff")}


def _read(calendar: Calendar, copies: Path, now: datetime, tz: tzinfo, start: datetime,
          end: datetime) -> tuple[ics.Feed | None, dict]:
    """One calendar's events in the window, from its link or else from its last copy, and how the reading went."""
    outcome: dict = {"label": calendar.label, **({"work": True} if calendar.work else {})}
    copy = copies / f"{_digest(calendar.link)}.ics"
    try:
        text = _fetched(calendar.link)
        feed = ics.read(text, tz, start, end)
    except Exception as error:  # noqa: BLE001 - one calendar's link or feed must never stop the heartbeat
        outcome.update(ok=False, error=_why(error, calendar.link))
        try:
            feed = ics.read(copy.read_text(encoding="utf-8"), tz, start, end)
        except Exception:  # noqa: BLE001 - no copy, or one that can't be read: the calendar is missing
            return None, outcome
        made = datetime.fromtimestamp(copy.stat().st_mtime, tz).replace(microsecond=0)
        outcome["error"] += f"; the copy read at {iso(made)} stands in"
    else:
        _keep(copies, copy, text, now)
        outcome["ok"] = True
    outcome["events"] = len(feed.events)
    if feed.unread:
        outcome["unread"] = feed.unread
    return feed, outcome


def _fetched(link: str) -> str:
    request = urllib.request.Request(link, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:
        data = response.read(MOST_BYTES + 1)
    if len(data) > MOST_BYTES:
        raise _TooLarge()
    return data.decode("utf-8", errors="replace")


class _TooLarge(ValueError):
    pass


def _why(error: Exception, link: str) -> str:
    """Why a fetch failed, in words that hold no part of the link."""
    if isinstance(error, urllib.error.HTTPError):
        text = f"the server answered {error.code}"
    elif isinstance(error, urllib.error.URLError):
        text = "it timed out" if isinstance(error.reason, TimeoutError) else _reason(error.reason)
    elif isinstance(error, TimeoutError):
        text = "it timed out"
    elif isinstance(error, ics.NotACalendar):
        text = "what the link serves isn't a calendar"
    elif isinstance(error, _TooLarge):
        text = f"what the link serves is over {MOST_BYTES // 1024 // 1024} MB"
    elif isinstance(error, OSError):
        text = _reason(error)
    else:
        text = f"it can't be read ({type(error).__name__})"
    parts = urlsplit(link)
    for secret in (link, parts.path, parts.query):
        if len(secret) > 1:
            text = text.replace(secret, "…")
    return text


def _reason(reason: object) -> str:
    return reason.strerror if isinstance(reason, OSError) and reason.strerror else "the server can't be reached"


def _keep(copies: Path, copy: Path, text: str, now: datetime) -> None:
    copies.mkdir(mode=0o700, parents=True, exist_ok=True)
    _replace(copy, text)
    os.utime(copy, (now.timestamp(), now.timestamp()))


def _drop_copies(copies: Path, kept: set[str]) -> None:
    """Deletes the copies of links no longer in the settings."""
    for copy in copies.glob("*.ics") if copies.is_dir() else ():
        if copy.stem not in kept:
            copy.unlink(missing_ok=True)


def _write(state: Path, file: Path, reading: dict) -> None:
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    _replace(file, json.dumps(reading, ensure_ascii=False, indent=1))


def _replace(file: Path, text: str) -> None:
    handle, temporary = tempfile.mkstemp(dir=file.parent, prefix=f".{file.stem}-", suffix=file.suffix)
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        os.replace(temporary, file)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _merged(calendars: tuple[Calendar, ...], read: list[tuple[ics.Feed | None, dict]]) -> list[dict]:
    """Every calendar's events as one list: an event in several calendars once, with each one's label."""
    found: dict[str, tuple[ics.Occurrence, list[str]]] = {}
    for calendar, (feed, _) in zip(calendars, read):
        for event in feed.events if feed else ():
            labels = found.setdefault(event.id, (event, []))[1]
            if calendar.label not in labels:
                labels.append(calendar.label)
    ordered = sorted(found.values(), key=lambda found_event: (found_event[0].start, found_event[0].id))
    return [_entry(event, labels) for event, labels in ordered]


def _entry(event: ics.Occurrence, labels: list[str]) -> dict:
    if event.all_day:
        start, end = iso(event.start.date()), iso((event.end - timedelta(days=1)).date())
    else:
        start, end = iso(event.start), iso(event.end)
    return {"id": event.id, **({"series": event.series} if event.series else {}), "title": event.title,
            "start": start, "end": end, "allDay": event.all_day, "labels": labels}


def _days_off(calendars: tuple[Calendar, ...], read: list[tuple[ics.Feed | None, dict]], tz: tzinfo, first: date,
              last: date) -> dict:
    """`daysOff`: the days the work calendar's out-of-office events cover whole, none when there is no work
    calendar, and left out when the work calendar couldn't be read."""
    work = [feed for calendar, (feed, _) in zip(calendars, read) if calendar.work]
    if work and work[0] is None:
        return {}
    days = set()
    for event in work[0].events if work else ():
        if not event.out_of_office:
            continue
        day = event.start.date()
        if event.start > _midnight(day, tz):
            day += timedelta(days=1)
        while _midnight(day + timedelta(days=1), tz) <= event.end:
            if first <= day <= last:
                days.add(day)
            day += timedelta(days=1)
    return {"daysOff": sorted(iso(day) for day in days)}


def _outcome(reading: dict) -> dict:
    failed = [f"{c['label']}: {c['error']}" for c in reading["calendars"] if not c["ok"]]
    return {"ok": True} if not failed else {"ok": False, "error": "; ".join(failed)}


def _event_item(event: dict) -> dict:
    timed_and_empty = not event["allDay"] and event["end"] <= event["start"]
    return {"kind": "event", "title": _line(event["title"]), "source": SOURCE, "ref": event["id"],
            "start": event["start"], **({} if timed_and_empty else {"end": event["end"]})}


def _bounds(event: dict, tz: tzinfo) -> tuple[datetime, datetime]:
    if event["allDay"]:
        return (_midnight(date.fromisoformat(event["start"]), tz),
                _midnight(date.fromisoformat(event["end"]) + timedelta(days=1), tz))
    return datetime.fromisoformat(event["start"]), datetime.fromisoformat(event["end"])


def _overlaps(span: tuple[datetime, datetime], start: datetime, end: datetime) -> bool:
    return span[0] < end and span[1] > start


def _midnight(day: date, tz: tzinfo) -> datetime:
    return datetime.combine(day, time(), tzinfo=tz)


def _line(title: str) -> str:
    return title if len(title) <= items.TITLE_LIMIT else title[:items.TITLE_LIMIT - 1] + "…"


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:16]
