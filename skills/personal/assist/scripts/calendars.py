"""The user's calendars, read by the heartbeat from their published links with no model, and merged into one.

`refresh` fetches each link in the settings' `calendars`, about once a sweep period and at once when the list
changes. It keeps the last copy each link served in `calendars/` beside the agenda, for when a fetch fails, and
writes `calendars.json` there: the events from the first of last month to the end of next month, the span the
pane's month grid steps over, merged by id across the calendars with every calendar's label; the work calendar's
out-of-office days; and how each calendar went, with its failures in a row. `window` reads that file for a view, and
`grid_events` gives the pane's month grid the calendars' events and the agenda's own together.

A sweep's judge sees each event from now on once (`unjudged`), and each repeat once for its series: it marks the event
routine or not, and names the open item or the part of the current work it relates to. The marks are kept by series
with the title judged, so a renamed event is judged again, and the grid's events carry them. A moved event is the same
event. Judging adds no item.

The tick hands each new reading to `apply`. Events in the next 14 days become or update event items from the source
`calendar`, and an item the calendar closed opens again when its event comes back. An open item whose event has left
the calendar in that span closes, and the work calendar's days off replace the agenda's calendar days for the span
read. When a calendar can't be read and has no copy, nothing closes, and without the work calendar the days off stay
as they were. A calendar that fails a second reading in a row is told once, by its label.

A link is a secret, since anyone who has it reads the calendar. It stays in the settings file: the merged copy holds
ids, titles and times, never a link or a description, and an error names the calendar by its label.
"""
from __future__ import annotations

import copy
import json
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import date, datetime, timedelta, tzinfo
from pathlib import Path

import clock
import fetched
import files
import ics
import items
import store
import sweep
from errors import Refusal
from settings import Calendar, Settings
from times import iso, moment_of, overlaps, parse_when

FILE = "calendars.json"
COPIES = "calendars"
SOURCE = items.CALENDAR
AHEAD = timedelta(days=14)
REMOVED = "removed from your calendar"
JUDGED_PER_SWEEP = 30
BEYOND_READING = timedelta(days=366)  # past the end of any reading


@dataclass(frozen=True)
class _Read:
    """One calendar's reading: its events in the span, from its link or its last copy (None when neither could be
    read), and how it went."""
    calendar: Calendar
    contents: ics.Contents | None
    outcome: dict


def refresh(settings: Settings, state: Path, now: datetime, force: bool = False) -> dict | None:
    """Reads the calendars and writes the merged copy, when the last reading is half a sweep period old or the
    calendars in the settings changed, or when forced. Returns the new reading, or None when none was due."""
    file = state / FILE
    if not settings.calendars:
        file.unlink(missing_ok=True)
        _drop_copies(state / COPIES, set())
        return None
    config = fetched.digest(json.dumps([[c.label, c.link, c.work] for c in settings.calendars]))
    last = load(state)
    if not force and last and last.get("config") == config:
        age = now - datetime.fromisoformat(last["readAt"])
        if timedelta(0) <= age < timedelta(minutes=settings.sweep_minutes) / 2:
            return None
    tz = settings.timezone
    first, last_day = clock.months_around(now.astimezone(tz).date())
    start, end = moment_of(first, tz), moment_of(last_day + timedelta(days=1), tz)
    failures = {o["label"]: o.get("failures", 0) for o in (last or {}).get("calendars", []) if isinstance(o, dict)}
    with ThreadPoolExecutor(max_workers=len(settings.calendars)) as pool:
        reads = list(pool.map(lambda c: _read(c, state / COPIES, now, tz, start, end, failures.get(c.label, 0)),
                              settings.calendars))
    _drop_copies(state / COPIES, {fetched.digest(c.link) for c in settings.calendars})
    reading = {"readAt": iso(now), "config": config, "from": iso(first), "to": iso(last_day),
               "complete": all(r.contents is not None for r in reads), "calendars": [r.outcome for r in reads],
               **_days_off(reads, tz, first, last_day), "events": _merged(reads)}
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    files.replace(file, json.dumps(reading, ensure_ascii=False, indent=1))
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
    are its first and last days, which cover whole days in `start`'s timezone. An entry that can't be read, in a
    damaged file, is left out rather than failing the view."""
    reading = load(directory or store.state_dir())
    found = []
    for event in reading["events"] if reading else ():
        try:
            if overlaps(*items.event_span(event, start.tzinfo), start, end):
                found.append(event)
        except (Refusal, KeyError, TypeError):
            continue
    return found


def grid_events(agenda: dict, own: list[dict], tz: tzinfo, first: str, last: str) -> list[dict]:
    """The events the pane's month grid draws from the day `first` to the day `last`, in time order: the agenda's own
    (`own`, as view.events_between gives them) and the calendars'. An event that is also an agenda item is drawn once,
    as the item, with its calendars' labels in `calendars`; an event in the calendars alone keeps its calendar id. Each
    carries the judge's marks: `routine`, and what it relates to, an open item (`related`) or current work (`work`)."""
    start = moment_of(date.fromisoformat(first), tz)
    end = moment_of(date.fromisoformat(last) + timedelta(days=1), tz)
    left = {event["id"]: event for event in window(start, end)}
    drawn = []
    for event in own:
        item = agenda["items"].get(event["id"])
        refs = items.refs(item, SOURCE) if item else []
        entries = [left.pop(ref) for ref in refs if ref in left]
        labels = [label for entry in entries for label in entry.get("labels", [])]
        key = series_of(entries[0]) if entries else (refs[0] if refs else None)
        drawn.append({**event, "calendars": list(dict.fromkeys(event["calendars"] + labels)),
                      **(_marks(agenda, key) if key else {})})
    for event in left.values():
        begins, ends = items.event_span(event, tz)
        drawn.append({"id": event["id"], "title": event["title"], "start": event["start"],
                      **({"end": event["end"]} if ends > begins else {}), "calendars": event["labels"],
                      **_marks(agenda, series_of(event))})
    return sorted(drawn, key=lambda event: (moment_of(parse_when(event["start"], tz), tz), event["id"]))


def series_of(event: dict) -> str:
    """What the judge's marks are kept by: a repeat's series, so it is judged once, or the event's own id."""
    return event.get("series") or event["id"]


def unjudged(agenda: dict, state: Path, now: datetime) -> list[dict]:
    """The events of the last reading that haven't ended and that the judge hasn't marked under their present title,
    soonest first and at most JUDGED_PER_SWEEP: each with its series as `id`, its title, start and calendars, and
    `repeats` for a repeat. A series' first occurrence that hasn't ended stands for it, so one moved occurrence with a
    title of its own doesn't have the series judged again at every sweep."""
    offered, seen = [], set()
    for event in window(now, now + BEYOND_READING, state):
        key = series_of(event)
        if key in seen:
            continue
        seen.add(key)
        title = items.one_line(event["title"])
        if agenda["eventMarks"].get(key, {}).get("title") != title:
            offered.append({"id": key, "title": title, "start": event["start"], "calendars": event.get("labels", []),
                            **({"repeats": True} if "series" in event else {})})
            if len(offered) == JUDGED_PER_SWEEP:
                break
    return offered


def _marks(agenda: dict, key: str) -> dict:
    """The judge's marks on an event, as the grid draws them. An item closed since it was named is left out."""
    mark = agenda["eventMarks"].get(key)
    if not mark:
        return {}
    related = agenda["items"].get(mark.get("related") or "")
    return {**({"routine": True} if mark["routine"] else {}),
            **({"related": related["id"]} if related and items.is_open(related) else {}),
            **({"work": mark["work"]} if mark.get("work") else {})}


def unapplied(agenda: dict, state: Path) -> dict | None:
    """The last reading, when the agenda hasn't taken it yet."""
    reading = load(state)
    taken = agenda["sources"].get(SOURCE, {}).get("checkedAt")
    if reading and (not taken or datetime.fromisoformat(reading["readAt"]) > datetime.fromisoformat(taken)):
        return reading
    return None


def apply(agenda: dict, now: datetime, tz: tzinfo, reading: dict) -> dict:
    """Takes a reading into the agenda. Returns the items added, and `failing`: a line for each calendar that has now
    failed twice in a row. A reading the agenda refuses changes nothing but the source's state, so it can't stop the
    heartbeat."""
    trial = copy.deepcopy(agenda)
    try:
        result = _take(trial, now, tz, reading)
    except (Refusal, KeyError, TypeError, ValueError) as refusal:  # a damaged calendars.json, too
        refused = sweep.apply(agenda, now, tz, {"swept": {SOURCE: {
            "ok": False, "error": f"the agenda refused the reading: {refusal}"}}})
        error = agenda["sources"][SOURCE]["error"]
        return {"added": [], "failing": [f"{SOURCE}: {error}"] if refused["failed"][SOURCE] == 2 else []}
    agenda.clear()
    agenda.update(trial)
    return {"added": result["added"], "failing": [f"{SOURCE}: {o['label']}: {o['error']}"
                                                  for o in reading["calendars"] if o.get("failures") == 2]}


def forget(agenda: dict) -> None:
    """Drops what the calendars left in the agenda once the settings list none: their source's state and their days
    off, and the judge's marks on their events. Their items stay, and pass."""
    agenda["sources"].pop(SOURCE, None)
    agenda["eventMarks"] = {}
    clock.clear_calendar_off(agenda)


def summary(reading: dict) -> dict:
    """What `agenda.py calendars` shows of a reading: how each calendar went, and the counts."""
    return {"readAt": reading["readAt"], "from": reading["from"], "to": reading["to"],
            "calendars": reading["calendars"], "events": len(reading["events"]),
            "daysOff": reading.get("daysOff")}


def _take(agenda: dict, now: datetime, tz: tzinfo, reading: dict) -> dict:
    horizon = now + AHEAD
    seen = {event["id"]: event for event in reading["events"]}
    soon = {ref for ref, event in seen.items() if overlaps(*items.event_span(event, tz), now, horizon)}
    holders = {ref: item for item in agenda["items"].values() for ref in items.refs(item, SOURCE)}
    for ref in soon:
        item = holders.get(ref)
        if item and not items.is_open(item) and item.get("closedBy") == "source":
            items.reopen(agenda, now, item["id"])
    held = {ref: item for ref, item in holders.items() if items.is_open(item)}
    doc: dict = {
        "swept": {SOURCE: _outcome(reading)},
        "add": [_event_item(event, tz) for ref, event in seen.items() if ref in soon or ref in held],
        "close": [{"source": SOURCE, "ref": ref, "reason": REMOVED} for ref, item in held.items()
                  if reading["complete"] and ref not in seen and item["kind"] == "event"
                  and overlaps(*items.event_span(item, tz), now, horizon)],
    }
    if "daysOff" in reading:
        doc["calendarOff"] = {"from": reading["from"], "to": reading["to"], "days": reading["daysOff"]}
    if reading["complete"]:  # a series no longer in the span read is judged afresh if it comes back
        kept = {series_of(event) for event in reading["events"]}
        agenda["eventMarks"] = {key: mark for key, mark in agenda["eventMarks"].items() if key in kept}
    result = sweep.apply(agenda, now, tz, doc)
    for ref, item in held.items():
        title = items.one_line(seen[ref]["title"]) if ref in seen else item["title"]
        if items.is_open(item) and item["origin"] == SOURCE and title != item["title"]:
            items.edit(agenda, now, tz, item["id"], title)
    return result


def _read(calendar: Calendar, copies: Path, now: datetime, tz: tzinfo, start: datetime, end: datetime,
          failures: int) -> _Read:
    """One calendar's events in the span, from its link or else from its last copy, and how the reading went."""
    outcome: dict = {"label": calendar.label, **({"work": True} if calendar.work else {})}
    copy_of = fetched.copy_path(copies, "", calendar.link)
    try:
        text = fetched.fetch(calendar.link)
        contents = ics.read(text, tz, start, end)
    except Exception as error:  # noqa: BLE001 - one calendar that can't be read must never stop the heartbeat
        why = ("what the link serves isn't a calendar" if isinstance(error, ics.NotACalendar)
               else fetched.why(error, calendar.link))
        outcome.update(ok=False, error=why, failures=failures + 1)
        try:
            contents = ics.read(copy_of.read_text(encoding="utf-8"), tz, start, end)
        except Exception:  # noqa: BLE001 - no copy, or one that can't be read: the calendar is missing
            return _Read(calendar, None, outcome)
        made = datetime.fromtimestamp(copy_of.stat().st_mtime, tz).replace(microsecond=0)
        outcome["error"] += f"; the copy read at {iso(made)} stands in"
    else:
        copies.mkdir(mode=0o700, parents=True, exist_ok=True)
        files.replace(copy_of, text)
        os.utime(copy_of, (now.timestamp(), now.timestamp()))  # dated by the reading, as a fixed clock has it
        outcome["ok"] = True
    outcome["events"] = len(contents.events)
    if contents.unread:
        outcome["unread"] = contents.unread
    return _Read(calendar, contents, outcome)


def _drop_copies(copies: Path, kept: set[str]) -> None:
    """Deletes the copies of links no longer in the settings."""
    for copy_of in copies.glob("*.ics") if copies.is_dir() else ():
        if copy_of.stem not in kept:
            copy_of.unlink(missing_ok=True)


def _merged(reads: list[_Read]) -> list[dict]:
    """Every calendar's events as one list: an event in several calendars once, with each one's label."""
    found: dict[str, tuple[ics.Occurrence, list[str]]] = {}
    for read in reads:
        for event in read.contents.events if read.contents else ():
            labels = found.setdefault(event.id, (event, []))[1]
            if read.calendar.label not in labels:
                labels.append(read.calendar.label)
    ordered = sorted(found.values(), key=lambda pair: (pair[0].start, pair[0].id))
    return [_entry(event, labels) for event, labels in ordered]


def _entry(event: ics.Occurrence, labels: list[str]) -> dict:
    if event.all_day:
        start, end = iso(event.start.date()), iso((event.end - timedelta(days=1)).date())
    else:
        start, end = iso(event.start), iso(event.end)
    return {"id": event.id, **({"series": event.series} if event.series else {}), "title": event.title,
            "start": start, "end": end, "allDay": event.all_day, "labels": labels}


def _days_off(reads: list[_Read], tz: tzinfo, first: date, last: date) -> dict:
    """`daysOff`: the days the work calendar's out-of-office events cover whole, none when there is no work
    calendar, and left out when the work calendar couldn't be read."""
    work = [read for read in reads if read.calendar.work]
    if work and work[0].contents is None:
        return {}
    days = set()
    for event in work[0].contents.events if work else ():
        if not event.out_of_office:
            continue
        day = event.start.date()
        if event.start > moment_of(day, tz):
            day += timedelta(days=1)
        while moment_of(day + timedelta(days=1), tz) <= event.end:
            if first <= day <= last:
                days.add(day)
            day += timedelta(days=1)
    return {"daysOff": sorted(iso(day) for day in days)}


def _outcome(reading: dict) -> dict:
    failed = [f"{c['label']}: {c['error']}" for c in reading["calendars"] if not c["ok"]]
    return {"ok": True} if not failed else {"ok": False, "error": "; ".join(failed)}


def _event_item(event: dict, tz: tzinfo) -> dict:
    """An event as the agenda's item. A timed event with no length gets the hour an item without an end is given,
    so a time it moves to always has its end."""
    end = event["end"]
    begins, ends = items.event_span(event, tz)
    if not event["allDay"] and ends <= begins:
        end = iso(begins + items.UNTIMED_EVENT)
    return {"kind": "event", "title": items.one_line(event["title"]), "source": SOURCE, "ref": event["id"],
            "start": event["start"], "end": end}
