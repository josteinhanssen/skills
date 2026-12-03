"""The agenda's items: what each kind may hold, adding them, and the changes made to them.

An item is open until it is done (a to-do or waiting-on), dismissed, closed by its source, or expired (a heads-up
from a source). A source ref belongs to one item for as long as the agenda keeps it: adding the ref again finds that
item, takes the source's new times if it is open, and leaves it closed if it is closed. An item from a source keeps
a one-line title and a link to the message, never the message itself.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, tzinfo
from typing import Callable, Collection

import journal
from errors import Refusal
from times import day_of, is_moment, iso, moment_of, next_day, parse_moment, parse_when

AGENT_SOURCES = ("slack", "linear", "mail")  # read by sweep agents
DEVBOX_SOURCES = ("session", "goal")  # read by the heartbeat from the devbox's files
CALENDAR = "calendar"  # read by the heartbeat from the user's published calendars (calendars.py)
HEARTBEAT_SOURCES = DEVBOX_SOURCES + (CALENDAR,)  # their items have no link, and are found by their ref alone
SOURCES = AGENT_SOURCES + HEARTBEAT_SOURCES
TITLE_LIMIT = 200
UNTIMED_EVENT = timedelta(hours=1)
CLEAR = "none"
USER = "user"


@dataclass(frozen=True)
class Kind:
    fields: frozenset[str]   # the times or URL it may hold, beyond a title and the user's text
    required: frozenset[str]
    done: bool               # it is done, as a to-do or waiting-on is
    dismissed: bool          # it can be dismissed and snoozed


KINDS: dict[str, Kind] = {
    "todo": Kind(frozenset({"due", "remind"}), frozenset(), done=True, dismissed=True),
    "event": Kind(frozenset({"start", "end", "remind"}), frozenset({"start"}), done=False, dismissed=True),
    "waiting": Kind(frozenset({"due"}), frozenset(), done=True, dismissed=True),
    "heads-up": Kind(frozenset(), frozenset(), done=False, dismissed=True),
    "note": Kind(frozenset(), frozenset(), done=False, dismissed=False),
    "link": Kind(frozenset({"url"}), frozenset({"url"}), done=False, dismissed=False),
}


@dataclass(frozen=True)
class Field:
    help: str
    read: Callable[[object, tzinfo], str]


def _when(value: object, tz: tzinfo) -> str:
    return iso(parse_when(value, tz))


def _moment(value: object, tz: tzinfo) -> str:
    return iso(parse_moment(value, tz))


def _text(value: object, tz: tzinfo) -> str:
    if not isinstance(value, str) or not value.strip():
        raise Refusal("the text is empty")
    return value.strip()


def _url(value: object, tz: tzinfo) -> str:
    if not isinstance(value, str) or "://" not in value:
        raise Refusal(f"{value!r} isn't a URL")
    return value.strip()


FIELDS: dict[str, Field] = {
    "due": Field("when a to-do or waiting-on is due: a date, or a date and time", _when),
    "remind": Field("when to remind: a date and time", _moment),
    "start": Field("when an event starts: a date for all day, or a date and time", _when),
    "end": Field("when an event ends; for an all-day event, its last day", _when),
    "url": Field("a link's URL", _url),
    "text": Field("more than the title holds; the user's own items only", _text),
}
SOURCE_FIELDS = ("due", "start", "end")  # the times a source owns and a sweep keeps current


def agent_sources(names: object) -> tuple[str, ...]:
    """Checked names of sources the sweep agents read, each once."""
    if (not isinstance(names, list) or not all(isinstance(n, str) for n in names)
            or len(set(names)) != len(names) or set(names) - set(AGENT_SOURCES)):
        raise Refusal(f"sweeps read {', '.join(AGENT_SOURCES)}, each named once; the heartbeat reads the devbox's "
                      "sessions and goals itself, and the calendars the calendars setting lists")
    return tuple(names)


@dataclass(frozen=True)
class SourceRef:
    """Where an item was seen: a source, the source's own id for it, and a link to it there."""
    source: str
    ref: str
    link: str | None = None

    @classmethod
    def of(cls, source: object, ref: object, link: object = None, link_needed: bool = True) -> SourceRef:
        """A checked ref. Finding an item by its ref, as closing does, needs no link."""
        if not source or not ref:
            raise Refusal("an item from a source needs both the source and its ref")
        if source not in SOURCES:
            raise Refusal(f"unknown source {source!r}; the sources are {', '.join(SOURCES)}")
        if not isinstance(ref, str) or (link is not None and not isinstance(link, str)):
            raise Refusal("a source's ref and link are text")
        if link_needed and not link and source not in HEARTBEAT_SOURCES:
            raise Refusal(f"an item from {source} needs the link to it there")
        return cls(source, ref, link or None)

    def on(self, item: dict) -> bool:
        return any(s["source"] == self.source and s["ref"] == self.ref for s in item["sources"])

    def as_dict(self) -> dict:
        return {"source": self.source, "ref": self.ref, **({"link": self.link} if self.link else {})}

    def __str__(self) -> str:
        return f"{self.source} {self.ref}"


def add(agenda: dict, now: datetime, tz: tzinfo, kind: object, title: object, refs: tuple[SourceRef, ...] = (),
        **fields: str | None) -> dict:
    """Adds an item, or finds the one that holds one of its refs. `merged` says it was found."""
    if kind not in KINDS:
        raise Refusal(f"unknown kind {kind!r}; the kinds are {', '.join(KINDS)}")
    origin = refs[0].source if refs else USER
    if origin != USER and fields.get("text") is not None:
        raise Refusal("an item from a source keeps a one-line title and a link, not the message's text")
    item = {"id": str(agenda["nextId"]), "kind": kind, "title": _title(title), "origin": origin, "status": "open",
            "createdAt": iso(now), "updatedAt": iso(now), "sources": [ref.as_dict() for ref in refs]}
    _set_fields(item, fields, tz, clearing=False)
    _check_complete(item, tz)
    known = next(filter(None, (holder(agenda, ref) for ref in refs)), None)
    if known:
        _merge(agenda, now, tz, known, item, refs)
        return {"id": known["id"], "merged": True}
    agenda["nextId"] += 1
    agenda["items"][item["id"]] = item
    record(agenda, now, item, "added")
    return {"id": item["id"], "merged": False}


def edit(agenda: dict, now: datetime, tz: tzinfo, item_id: str, title: str | None = None,
         **fields: str | None) -> dict:
    item = find(agenda, item_id)
    if fields.get("text") not in (None, CLEAR) and item["origin"] != USER:
        raise Refusal("an item from a source keeps a one-line title and a link, not the message's text")
    if title is not None:
        item["title"] = _title(title)
    _set_fields(item, fields, tz, clearing=True)
    _check_complete(item, tz)
    item["updatedAt"] = iso(now)
    record(agenda, now, item, "edited")
    return item


def attach(agenda: dict, now: datetime, item_id: str, ref: SourceRef) -> dict:
    """Records that an item was also seen in another source. The ref may not be on another item."""
    item = find(agenda, item_id)
    other = holder(agenda, ref)
    if other and other is not item:
        raise Refusal(f"{ref} is already on item {other['id']}")
    if not other:
        item["sources"].append(ref.as_dict())
        item["updatedAt"] = iso(now)
        record(agenda, now, item, f"also seen in {ref.source}")
    return item


def done(agenda: dict, now: datetime, item_id: str) -> dict:
    item = _open(agenda, item_id)
    if not KINDS[item["kind"]].done:
        raise Refusal(f"a {item['kind']} isn't done; dismiss it instead")
    return _close(agenda, now, item, "done", USER)


def dismiss(agenda: dict, now: datetime, item_id: str) -> dict:
    item = _open(agenda, item_id)
    if not KINDS[item["kind"]].dismissed:
        raise Refusal(f"a {item['kind']} isn't dismissed; delete it instead")
    return _close(agenda, now, item, "dismissed", USER)


def expire(agenda: dict, now: datetime, item: dict) -> dict:
    return _close(agenda, now, item, "expired", "expiry")


def close_by_source(agenda: dict, now: datetime, ref: SourceRef, reason: str) -> tuple[list[str], list[str]]:
    """Closes the open item a source ref shows done. One the user entered stays open and comes back as skipped."""
    item = holder(agenda, ref)
    if not item or not is_open(item):
        return [], []
    if item["origin"] == USER:
        return [], [item["id"]]
    _close(agenda, now, item, "closed", "source", reason)
    return [item["id"]], []


def reopen(agenda: dict, now: datetime, item_id: str) -> dict:
    item = find(agenda, item_id)
    if is_open(item):
        raise Refusal(f"item {item_id} is already open")
    for key in ("closedAt", "closedBy", "reason"):
        item.pop(key, None)
    item.update(status="open", updatedAt=iso(now))
    record(agenda, now, item, "reopened")
    return item


def snooze(agenda: dict, now: datetime, tz: tzinfo, item_id: str, until: str) -> dict:
    """Hides an open item until a date or time; `none` wakes it."""
    item = _open(agenda, item_id)
    if not KINDS[item["kind"]].dismissed:
        raise Refusal(f"a {item['kind']} has no time to snooze")
    if until == CLEAR:
        item.pop("snoozedUntil", None)
        item["updatedAt"] = iso(now)
        record(agenda, now, item, "woken")
        return item
    moment = moment_of(parse_when(until, tz), tz)
    if moment <= now:
        raise Refusal("snooze until a time after now")
    item.update(snoozedUntil=iso(moment), updatedAt=iso(now))
    record(agenda, now, item, f"snoozed until {iso(moment)}")
    return item


def reminded(agenda: dict, now: datetime, item_id: str) -> dict:
    item = _open(agenda, item_id)
    if "remind" not in item:
        raise Refusal(f"item {item_id} has no reminder")
    item.update(remindedAt=iso(now), updatedAt=iso(now))
    record(agenda, now, item, "reminded")
    return item


def delete(agenda: dict, now: datetime, item_id: str) -> dict:
    item = find(agenda, item_id)
    del agenda["items"][item_id]
    record(agenda, now, item, "deleted")
    return {"deleted": item_id}


def find(agenda: dict, item_id: str) -> dict:
    item = agenda["items"].get(str(item_id))
    if item is None:
        raise Refusal(f"there is no item {item_id}")
    return item


def holder(agenda: dict, ref: SourceRef) -> dict | None:
    """The item a source ref belongs to, if the agenda still keeps it."""
    return next((item for item in agenda["items"].values() if ref.on(item)), None)


def is_open(item: dict) -> bool:
    return item["status"] == "open"


def is_snoozed(item: dict, now: datetime, tz: tzinfo) -> bool:
    return "snoozedUntil" in item and parse_moment(item["snoozedUntil"], tz) > now


def has_source(item: dict, sources: Collection[str]) -> bool:
    return any(s["source"] in sources for s in item["sources"])


def refs(item: dict, source: str) -> list[str]:
    """The refs an item holds from one source."""
    return [s["ref"] for s in item["sources"] if s["source"] == source]


def one_line(text: str) -> str:
    """A source's text as a title: on one line, and cut to the title's limit."""
    line = " ".join(text.split())
    return line if len(line) <= TITLE_LIMIT else line[:TITLE_LIMIT - 1] + "…"


def event_span(item: dict, tz: tzinfo) -> tuple[datetime, datetime]:
    """When an event starts and ends. An all-day event covers its days whole; one with no end lasts an hour."""
    start = parse_when(item["start"], tz)
    end = parse_when(item["end"], tz) if "end" in item else None
    if not is_moment(start):
        last = day_of(end) if end is not None else start
        return moment_of(start, tz), moment_of(next_day(last), tz)
    if end is None:
        return start, start + UNTIMED_EVENT
    return start, end if is_moment(end) else moment_of(next_day(end), tz)


def record(agenda: dict, now: datetime, item: dict, what: str) -> None:
    agenda["log"].append({"at": iso(now), "id": item["id"], "title": item["title"], "what": what})
    journal.note(agenda, {"entry": "item", **agenda["log"][-1], "kind": item["kind"], "origin": item["origin"],
                          "refs": [{"source": s["source"], "ref": s["ref"]} for s in item["sources"]]})


def numeric(item_id: str) -> int:
    return int(item_id)


def _merge(agenda: dict, now: datetime, tz: tzinfo, known: dict, seen: dict, refs: tuple[SourceRef, ...]) -> None:
    """Takes what a source says again about an item it holds: its other refs and, while it is open, its times."""
    for ref in refs:
        if not holder(agenda, ref):
            attach(agenda, now, known["id"], ref)
    if not is_open(known) or known["kind"] != seen["kind"]:
        return
    moved = [key for key in SOURCE_FIELDS if key in seen and seen[key] != known.get(key)]
    if moved:
        known.update({key: seen[key] for key in moved}, updatedAt=iso(now))
        _check_complete(known, tz)
        record(agenda, now, known, "moved: " + ", ".join(f"{key} {seen[key]}" for key in moved))


def _open(agenda: dict, item_id: str) -> dict:
    item = find(agenda, item_id)
    if not is_open(item):
        raise Refusal(f"item {item_id} is {item['status']}; reopen it first")
    return item


def _close(agenda: dict, now: datetime, item: dict, status: str, by: str, reason: str | None = None) -> dict:
    item.update(status=status, closedAt=iso(now), closedBy=by, updatedAt=iso(now))
    item.pop("snoozedUntil", None)
    if reason:
        item["reason"] = reason
    record(agenda, now, item, f"{status}: {reason}" if reason else status)
    return item


def _title(text: object) -> str:
    if not isinstance(text, str) or not text.strip():
        raise Refusal("an item needs a title")
    text = text.strip()
    if "\n" in text or "\r" in text:
        raise Refusal("a title is one line")
    if len(text) > TITLE_LIMIT:
        raise Refusal(f"a title is at most {TITLE_LIMIT} characters")
    return text


def _set_fields(item: dict, fields: dict[str, str | None], tz: tzinfo, clearing: bool) -> None:
    for key, value in fields.items():
        if value is None:
            continue
        if key not in FIELDS:
            raise Refusal(f"an item has no field {key!r}")
        if value == CLEAR:
            if not clearing or key in KINDS[item["kind"]].required:
                raise Refusal(f"{key} can't be cleared here")
            item.pop(key, None)
        elif key == "text" or key in KINDS[item["kind"]].fields:
            item[key] = FIELDS[key].read(value, tz)
        else:
            raise Refusal(f"a {item['kind']} has no {key}")
        if key == "remind":
            item.pop("remindedAt", None)


def _check_complete(item: dict, tz: tzinfo) -> None:
    missing = sorted(KINDS[item["kind"]].required - set(item))
    if missing:
        raise Refusal(f"a {item['kind']} needs {', '.join(missing)}")
    if item["kind"] == "event":
        start, end = event_span(item, tz)
        if end <= start:
            raise Refusal("an event ends after it starts")
