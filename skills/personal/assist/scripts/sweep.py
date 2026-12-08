"""A sweep's result, applied to the agenda in one step (sweep_input.py makes what a sweep starts from).

The result, every part optional:

    {"swept":       {"slack": {"ok": true, "readUpTo": "<when it read up to>"},
                     "mail": {"ok": false, "error": "..."}},
     "add":         [{"kind": "todo", "title": "...", "source": "slack", "ref": "...", "link": "...",
                      "due": "...", "also": [{"source": "linear", "ref": "ATE-1", "link": "..."}]}],
                    (an added item may also carry "start" and "end", and "remind" or a link's "url" when new)
     "attach":      [{"id": "7", "source": "linear", "ref": "ATE-1", "link": "..."}],
     "close":       [{"source": "slack", "ref": "...", "reason": "you replied in the thread"}],
     "calendarOff": {"from": "2026-12-01", "to": "2027-02-28", "days": ["2026-12-24"]},
                    (the work calendar's days off for a span, which the heartbeat's reading of the calendars gives)
     "events":      [{"id": "<a series or event id>", "routine": false, "related": "7", "work": "orion-ready"}]}
                    (the judge's marks on the events the sweep's input gave it; `related` and `work` are optional,
                     and an event it leaves out is marked neither routine nor related)

A malformed entry refuses the whole document, so a result lands whole or not at all. What the user changed while
the sweep ran doesn't: an attach to an item they deleted is skipped. An added item whose ref the agenda already
holds is merged into that item if it is open, and ignored if it is closed. `readUpTo` defaults to now; a failed
source keeps the time it last read up to and counts its failures in a row, which the result's `failed` reports. When
the result comes from a sweep's folder, `swept` counts only for the sources its input named: a reader that reports on
a source it wasn't asked to read, such as one that isn't connected, leaves that source's state alone.
"""
from __future__ import annotations

from datetime import datetime, tzinfo

import clock
import items
from errors import Refusal
from items import SourceRef
from times import iso, parse_moment

KEYS = ("swept", "add", "attach", "close", "calendarOff", "events")
CREATED_FIELDS = ("remind", "url")  # set only when a sweep adds the item, as for a note the user sent themselves
ADD_KEYS = {"kind", "title", "source", "ref", "link", "also", *items.SOURCE_FIELDS, *CREATED_FIELDS}
REF_KEYS = {"source", "ref", "link"}
CANDIDATE_KEYS = ("source", "ref", "at", "why")  # what the journal keeps of a candidate: never its text
OUTCOME_KEYS = ("ok", "readUpTo", "error")  # and of how a source went
MARK_KEYS = ("id", "routine", "related", "work")
WORK_CHARS = 60


def apply(agenda: dict, now: datetime, tz: tzinfo, doc: object, given: object = None) -> dict:
    """Applies a result. `given` is the input the sweep started from, whose `events` are the ones the judge may mark."""
    if not isinstance(doc, dict):
        raise Refusal("a sweep's result is a JSON object")
    unknown = sorted(set(doc) - set(KEYS))
    if unknown:
        raise Refusal(f"a sweep's result has no {', '.join(unknown)}; its parts are {', '.join(KEYS)}")
    result: dict = {name: [] for name in ("added", "merged", "ignored", "attached", "closed", "skipped", "marked")}
    result["failed"] = _located("swept", _swept, agenda, now, tz, _swept_asked(doc, given))
    for where, entry in _entries(doc, "add", ADD_KEYS):
        _located(where, _add, agenda, now, tz, entry, result)
    for where, entry in _entries(doc, "attach", {"id"} | REF_KEYS):
        _located(where, _attach, agenda, now, entry, result)
    for where, entry in _entries(doc, "close", REF_KEYS | {"reason"}):
        _located(where, _close, agenda, now, entry, result)
    if "calendarOff" in doc:
        _located("calendarOff", _calendar_off, agenda, tz, doc["calendarOff"])
    offered = _given(given, "events")
    relatable = set(_given(given, "relatable"))
    for where, entry in _entries(doc, "events", set(MARK_KEYS)):
        _located(where, _mark, agenda, now, entry, offered, relatable, result)
    if "events" in doc:  # one the judge left out is offered no more
        for key in [key for key in offered if key not in result["marked"]]:
            _mark(agenda, now, {"id": key, "routine": False}, offered, relatable, result)
    return result


def _swept_asked(doc: dict, given: object) -> object:
    """The result's `swept`, holding only the sources the sweep's input named when there is an input."""
    swept = doc.get("swept", {})
    asked = given.get("sources") if isinstance(given, dict) else None
    if not isinstance(asked, dict) or not isinstance(swept, dict):
        return swept
    return {source: outcome for source, outcome in swept.items() if source in asked}


def _given(given: object, key: str) -> dict[str, dict]:
    """The entries of a list in the sweep's input, by id."""
    found = given.get(key) if isinstance(given, dict) else None
    return {e["id"]: e for e in found if isinstance(e, dict) and "id" in e} if isinstance(found, list) else {}


def _mark(agenda: dict, now: datetime, entry: dict, offered: dict, relatable: set, result: dict) -> None:
    """Keeps the judge's marks on an event the input offered, by its series, with the title it judged. An item the
    user closed or deleted while the sweep ran is named no more."""
    key = entry.get("id")
    if key not in offered:
        raise Refusal(f"{key!r} is no event the sweep's input gave the judge")
    if not isinstance(entry.get("routine"), bool):
        raise Refusal("routine is true or false")
    related, work = entry.get("related"), entry.get("work")
    if related is not None and related not in relatable:
        raise Refusal(f"related names no item the sweep's input gave the judge: {related!r}")
    if work is not None and (not isinstance(work, str) or not work.strip() or "\n" in work or len(work) > WORK_CHARS):
        raise Refusal(f"work is one line of at most {WORK_CHARS} characters")
    if related and (related not in agenda["items"] or not items.is_open(agenda["items"][related])):
        related = None
    agenda["eventMarks"][key] = {"title": offered[key]["title"], "routine": entry["routine"],
                                 **({"related": related} if related else {}),
                                 **({"work": work.strip()} if work else {}), "at": iso(now)}
    result["marked"].append(key)


def journaled(agenda: dict, now: datetime, doc: dict, folder: str | None = None, given: object = None,
              found: object = None, marked: list[str] | None = None) -> dict:
    """The journal's entry for a result just applied: how each source went and, when the result came from a sweep's
    folder, the folder's name, when the sweep started (`given`, its input), where each source started reading, and
    each candidate the reader found (`found`) with the item now holding it. Only these plain values are kept, so
    nothing a reader wrote beside them, such as a message's text, reaches the journal. The events marked go in as the
    agenda kept them."""
    entry: dict = {"at": iso(now), "entry": "sweep"}
    if folder:
        entry["folder"] = folder
    if isinstance(given, dict):
        if isinstance(given.get("now"), str):
            entry["started"] = given["now"]
        if isinstance(given.get("sources"), dict):
            entry["since"] = {source: start["since"] for source, start in given["sources"].items()
                              if isinstance(start, dict) and isinstance(start.get("since"), str)}
    entry["swept"] = {source: {key: outcome[key] for key in OUTCOME_KEYS if key in outcome}
                      for source, outcome in _swept_asked(doc, given).items()}
    candidates = found.get("candidates") if isinstance(found, dict) else None
    if isinstance(candidates, list):
        entry["candidates"] = [_candidate(agenda, c) for c in candidates if isinstance(c, dict)]
    if marked:
        entry["events"] = [{"id": key, **{k: v for k, v in agenda["eventMarks"][key].items() if k in MARK_KEYS}}
                           for key in marked]
    return entry


def _candidate(agenda: dict, found: dict) -> dict:
    kept = {key: found[key] if isinstance(found.get(key), str) else None for key in CANDIDATE_KEYS}
    holding = items.holder(agenda, SourceRef(kept["source"], kept["ref"]))
    return {**kept, "item": holding["id"] if holding else None}


def _swept(agenda: dict, now: datetime, tz: tzinfo, swept: object) -> dict[str, int]:
    """Records how each source's sweep went, and returns the failed ones with their failures in a row."""
    if not isinstance(swept, dict):
        raise Refusal('it maps each source to {"ok": true} or {"ok": false, "error": "..."}')
    for source, outcome in swept.items():
        if source not in items.SOURCES:
            raise Refusal(f"unknown source {source!r}")
        if not isinstance(outcome, dict) or not isinstance(outcome.get("ok"), bool):
            raise Refusal(f'{source} must be {{"ok": true}} or {{"ok": false, "error": "..."}}')
        state = dict(agenda["sources"].get(source, {}), ok=outcome["ok"], checkedAt=iso(now))
        if outcome["ok"]:
            state["readUpTo"] = iso(parse_moment(outcome["readUpTo"], tz)) if "readUpTo" in outcome else iso(now)
            state["failures"] = 0
            state.pop("error", None)
        else:
            state["error"] = str(outcome.get("error") or "no reason given")
            state["failures"] = state.get("failures", 0) + 1
        agenda["sources"][source] = state
    return {source: agenda["sources"][source]["failures"] for source in swept if not swept[source]["ok"]}


def _add(agenda: dict, now: datetime, tz: tzinfo, entry: dict, result: dict) -> None:
    also = entry.get("also", [])
    if not isinstance(also, list) or not all(isinstance(a, dict) and set(a) <= REF_KEYS for a in also):
        raise Refusal("also is a list of {source, ref, link}")
    refs = (_ref(entry), *(_ref(a) for a in also))
    fields = {key: entry[key] for key in (*items.SOURCE_FIELDS, *CREATED_FIELDS) if key in entry}
    outcome = items.add(agenda, now, tz, entry.get("kind"), entry.get("title"), refs, **fields)
    if not outcome["merged"]:
        result["added"].append(outcome["id"])
    elif items.is_open(items.find(agenda, outcome["id"])):
        result["merged"].append(outcome["id"])
    else:
        result["ignored"].append(outcome["id"])


def _attach(agenda: dict, now: datetime, entry: dict, result: dict) -> None:
    ref, item_id = _ref(entry), str(entry.get("id"))
    if item_id not in agenda["items"]:
        result["skipped"].append(item_id)
        return
    items.attach(agenda, now, item_id, ref)
    result["attached"].append(item_id)


def _close(agenda: dict, now: datetime, entry: dict, result: dict) -> None:
    if not isinstance(entry.get("reason"), str) or not entry["reason"].strip():
        raise Refusal("closing needs the reason")
    closed, skipped = items.close_by_source(agenda, now, _ref(entry, link_needed=False), entry["reason"].strip())
    result["closed"] += closed
    result["skipped"] += skipped


def _calendar_off(agenda: dict, tz: tzinfo, span: object) -> None:
    if not isinstance(span, dict) or set(span) != {"from", "to", "days"} or not isinstance(span["days"], list):
        raise Refusal('it is {"from": "<date>", "to": "<date>", "days": ["<date>", ...]}')
    clock.set_calendar_off(agenda, tz, span["from"], span["to"], span["days"])


def _ref(entry: dict, link_needed: bool = True) -> SourceRef:
    return SourceRef.of(entry.get("source"), entry.get("ref"), entry.get("link"), link_needed=link_needed)


def _entries(doc: dict, key: str, allowed: set[str]):
    entries = doc.get(key, [])
    if not isinstance(entries, list):
        raise Refusal(f"{key} is a list")
    for n, entry in enumerate(entries):
        where = f"{key}[{n}]"
        if not isinstance(entry, dict):
            raise Refusal(f"{where} is an object")
        extra = sorted(set(entry) - allowed)
        if extra:
            raise Refusal(f"{where} has no {', '.join(extra)}")
        yield where, entry


def _located(where: str, change, *args):
    """Runs one part of the result, naming the part in any refusal."""
    try:
        return change(*args)
    except Refusal as refusal:
        raise Refusal(f"{where}: {refusal}") from None
