"""The agenda's items: what each kind may hold, adding them, and the changes made to them.

An item is open until it is done (a to-do or waiting-on), dismissed, closed by its source, or expired (a heads-up).
An item from a source is open once per source ref: adding the same ref again finds the open item instead.
"""
from __future__ import annotations

from datetime import datetime, timedelta, tzinfo

from errors import Refusal
from times import day_of, is_moment, iso, moment_of, next_day, parse_moment, parse_when

KINDS = ("todo", "event", "waiting", "heads-up", "note", "link")
SOURCES = ("slack", "linear", "mail", "calendar", "session", "goal", "github", "azure-devops")
TITLE_LIMIT = 200
UNTIMED_EVENT = timedelta(hours=1)
CLEAR = "none"

DONE_KINDS = {"todo", "waiting"}
DISMISSED_KINDS = {"todo", "waiting", "event", "heads-up"}  # also the kinds that snooze
FIELD_KINDS = {"due": {"todo", "waiting"}, "remind": {"todo", "event"}, "start": {"event"}, "end": {"event"},
               "url": {"link"}, "text": set(KINDS)}


def add(agenda: dict, now: datetime, tz: tzinfo, kind: object, title: object, *, source: str | None = None,
        ref: str | None = None, link: str | None = None, **fields: str | None) -> dict:
    if kind not in KINDS:
        raise Refusal(f"unknown kind {kind!r}; the kinds are {', '.join(KINDS)}")
    _check_source(source, ref, link)
    item = {"id": str(agenda["nextId"]), "kind": kind, "title": _title(title), "origin": source or "user",
            "status": "open", "createdAt": iso(now), "updatedAt": iso(now),
            "sources": [_source(source, ref, link)] if source else []}
    _set_fields(item, fields, tz)
    _check_complete(item, tz)
    if source:
        for known in agenda["items"].values():
            if known["status"] == "open" and _has(known, source, ref):
                return {"id": known["id"], "merged": True}
    agenda["nextId"] += 1
    agenda["items"][item["id"]] = item
    record(agenda, now, item, "added")
    return {"id": item["id"], "merged": False}


def edit(agenda: dict, now: datetime, tz: tzinfo, item_id: str, title: str | None = None,
         **fields: str | None) -> dict:
    item = find(agenda, item_id)
    if title is not None:
        item["title"] = _title(title)
    _set_fields(item, fields, tz)
    _check_complete(item, tz)
    item["updatedAt"] = iso(now)
    record(agenda, now, item, "edited")
    return item


def attach(agenda: dict, now: datetime, item_id: str, source: str, ref: str, link: str | None = None) -> dict:
    """Records that an open item was also seen in another source."""
    item = _open(agenda, item_id)
    if not source or not ref:
        raise Refusal("attaching needs a source and a ref")
    _check_source(source, ref, link)
    if not _has(item, source, ref):
        item["sources"].append(_source(source, ref, link))
        item["updatedAt"] = iso(now)
        record(agenda, now, item, f"also seen in {source}")
    return item


def done(agenda: dict, now: datetime, item_id: str) -> dict:
    item = _open(agenda, item_id)
    if item["kind"] not in DONE_KINDS:
        raise Refusal(f"a {item['kind']} isn't done; dismiss it instead")
    return _close(agenda, now, item, "done", "user")


def dismiss(agenda: dict, now: datetime, item_id: str) -> dict:
    item = _open(agenda, item_id)
    if item["kind"] not in DISMISSED_KINDS:
        raise Refusal(f"a {item['kind']} isn't dismissed; delete it instead")
    return _close(agenda, now, item, "dismissed", "user")


def expire(agenda: dict, now: datetime, item: dict) -> dict:
    return _close(agenda, now, item, "expired", "expiry")


def close_by_source(agenda: dict, now: datetime, source: str, ref: str, reason: str) -> tuple[list[str], list[str]]:
    """Closes the open items a source ref shows done. Items the user entered are left open and listed as skipped."""
    _check_source(source, ref, None)
    closed, skipped = [], []
    for item in list(agenda["items"].values()):
        if item["status"] != "open" or not _has(item, source, ref):
            continue
        if item["origin"] == "user":
            skipped.append(item["id"])
        else:
            _close(agenda, now, item, "closed", "source", reason)
            closed.append(item["id"])
    return closed, skipped


def reopen(agenda: dict, now: datetime, item_id: str) -> dict:
    item = find(agenda, item_id)
    if item["status"] == "open":
        raise Refusal(f"item {item_id} is already open")
    for key in ("closedAt", "closedBy", "reason"):
        item.pop(key, None)
    item.update(status="open", updatedAt=iso(now))
    record(agenda, now, item, "reopened")
    return item


def snooze(agenda: dict, now: datetime, tz: tzinfo, item_id: str, until: str) -> dict:
    item = _open(agenda, item_id)
    if item["kind"] not in DISMISSED_KINDS:
        raise Refusal(f"a {item['kind']} has no time to snooze")
    moment = moment_of(parse_when(until, tz), tz)
    if moment <= now:
        raise Refusal("snooze until a time after now")
    item.update(snoozedUntil=iso(moment), updatedAt=iso(now))
    record(agenda, now, item, f"snoozed until {iso(moment)}")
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


def is_snoozed(item: dict, now: datetime, tz: tzinfo) -> bool:
    return "snoozedUntil" in item and parse_moment(item["snoozedUntil"], tz) > now


def has_source(item: dict, sources: set[str]) -> bool:
    return any(s["source"] in sources for s in item["sources"])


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


def numeric(item_id: str) -> int:
    return int(item_id)


def _open(agenda: dict, item_id: str) -> dict:
    item = find(agenda, item_id)
    if item["status"] != "open":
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
        raise Refusal("a title is one line; put the rest in the item's text")
    if len(text) > TITLE_LIMIT:
        raise Refusal(f"a title is at most {TITLE_LIMIT} characters; put the rest in the item's text")
    return text


def _check_source(source: str | None, ref: str | None, link: str | None) -> None:
    if not source and not ref and not link:
        return
    if not source or not ref:
        raise Refusal("an item from a source needs both the source and its ref")
    if source not in SOURCES:
        raise Refusal(f"unknown source {source!r}; the sources are {', '.join(SOURCES)}")
    if not isinstance(ref, str) or (link is not None and not isinstance(link, str)):
        raise Refusal("a source's ref and link are text")


def _source(source: str, ref: str, link: str | None) -> dict:
    return {"source": source, "ref": ref, **({"link": link} if link else {})}


def _has(item: dict, source: str, ref: str) -> bool:
    return any(s["source"] == source and s["ref"] == ref for s in item["sources"])


def _set_fields(item: dict, fields: dict[str, str | None], tz: tzinfo) -> None:
    for key, value in fields.items():
        if value is None:
            continue
        if key not in FIELD_KINDS:
            raise Refusal(f"an item has no field {key!r}")
        if value == CLEAR and key != "url":
            item.pop(key, None)
            if key == "remind":
                item.pop("remindedAt", None)
            continue
        if item["kind"] not in FIELD_KINDS[key]:
            raise Refusal(f"a {item['kind']} has no {key}")
        item[key] = _field(key, value, tz)
        if key == "remind":
            item.pop("remindedAt", None)


def _field(key: str, value: object, tz: tzinfo) -> str:
    if key == "remind":
        return iso(parse_moment(value, tz))
    if key in ("due", "start", "end"):
        return iso(parse_when(value, tz))
    if not isinstance(value, str) or not value.strip():
        raise Refusal(f"{key} must be text")
    if key == "url" and "://" not in value:
        raise Refusal(f"{value!r} isn't a URL")
    return value.strip()


def _check_complete(item: dict, tz: tzinfo) -> None:
    if item["kind"] == "event":
        if "start" not in item:
            raise Refusal("an event needs a start")
        start, end = event_span(item, tz)
        if end <= start:
            raise Refusal("an event ends after it starts")
    if item["kind"] == "link" and "url" not in item:
        raise Refusal("a link needs a URL")
