"""A sweep's input, and its result applied to the agenda in one step.

`prepare` makes a folder for one sweep in the state directory and writes input.json there: when each source was last
read up to, the user's Slack ids, their current work, and the open items that came from the sources being swept, so
the agents can close what is done. The agents write their findings and the result in the same folder, which holds
message excerpts and is deleted after two days.

The result, every part optional:

    {"swept":       {"slack": {"ok": true, "readUpTo": "<when it read up to>"},
                     "mail": {"ok": false, "error": "..."}},
     "add":         [{"kind": "todo", "title": "...", "source": "slack", "ref": "...", "link": "...",
                      "due": "...", "also": [{"source": "linear", "ref": "ATE-1", "link": "..."}]}],
                    (an added item may also carry "start" and "end", and "remind" or a link's "url" when new)
     "attach":      [{"id": "7", "source": "linear", "ref": "ATE-1", "link": "..."}],
     "close":       [{"source": "slack", "ref": "...", "reason": "you replied in the thread"}],
     "calendarOff": {"from": "2026-12-01", "to": "2027-02-28", "days": ["2026-12-24"]}}

A malformed entry refuses the whole document, so a result lands whole or not at all. What the user changed while
the sweep ran doesn't: an attach to an item they deleted is skipped. An added item whose ref the agenda already
holds is merged into that item if it is open, and ignored if it is closed. `readUpTo` defaults to now; a failed
source keeps the time it last read up to.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, tzinfo
from pathlib import Path

import clock
import current_work
import items
import sessions
from errors import Refusal
from items import SourceRef
from settings import Settings
from times import iso, parse_moment
from workdays import WorkingDays

KEYS = ("swept", "add", "attach", "close", "calendarOff")
KEEP_SWEEPS = timedelta(days=2)
FOLDER_TIME = "%Y%m%dT%H%M%S"
CREATED_FIELDS = ("remind", "url")  # set when a sweep adds an item, such as a note the user sent themselves, never after
ADD_KEYS = {"kind", "title", "source", "ref", "link", "also", *items.SOURCE_FIELDS, *CREATED_FIELDS}
REF_KEYS = {"source", "ref", "link"}


def prepare(agenda: dict, now: datetime, settings: Settings, working: WorkingDays, sources: list[str],
            state: Path) -> dict:
    """Makes the folder for a sweep of these sources and writes its input there."""
    if not sources or set(sources) - set(items.AGENT_SOURCES):
        raise Refusal(f"a sweep reads one or more of {', '.join(items.AGENT_SOURCES)}; "
                      "the heartbeat reads the devbox's sessions and goals itself")
    first = clock.clock(agenda, now, settings, working)["briefSince"]  # a source never read starts there
    own = (agenda["owner"] or {}).get("session")
    try:
        others = sessions.others(own)
    except OSError:
        others = []
    given = {
        "now": iso(now), "timezone": str(settings.timezone),
        "sources": {s: {"since": agenda["sources"].get(s, {}).get("readUpTo", first)} for s in sources},
        "slack": settings.effective["slack"],
        "work": current_work.describe(agenda, sessions.read_goals()[0], others),
        "open": [{key: item[key] for key in ("id", "kind", "title", "createdAt", "sources")}
                 for item in sorted(agenda["items"].values(), key=lambda i: items.numeric(i["id"]))
                 if items.is_open(item) and items.has_source(item, sources)],
    }
    folder = _sweeps_folder(state, now)
    folder.mkdir(mode=0o700)
    (folder / "input.json").write_text(json.dumps(given, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"dir": str(folder), "sources": sources}


def _sweeps_folder(state: Path, now: datetime) -> Path:
    """A new folder for this sweep, the sweeps of more than two days ago deleted."""
    root = state / "sweeps"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in root.iterdir():
        try:
            made = datetime.strptime(old.name.split("-")[0], FOLDER_TIME).replace(tzinfo=now.tzinfo)
        except ValueError:
            continue
        if now - made > KEEP_SWEEPS:
            shutil.rmtree(old, ignore_errors=True)
    name, n = now.strftime(FOLDER_TIME), 1
    while (root / name).exists():
        n += 1
        name = f"{now.strftime(FOLDER_TIME)}-{n}"
    return root / name


def apply(agenda: dict, now: datetime, tz: tzinfo, doc: object) -> dict:
    if not isinstance(doc, dict):
        raise Refusal("a sweep's result is a JSON object")
    unknown = sorted(set(doc) - set(KEYS))
    if unknown:
        raise Refusal(f"a sweep's result has no {', '.join(unknown)}; its parts are {', '.join(KEYS)}")
    result: dict[str, list[str]] = {name: [] for name in
                                    ("added", "merged", "ignored", "attached", "closed", "skipped")}
    _located("swept", _swept, agenda, now, tz, doc.get("swept", {}))
    for where, entry in _entries(doc, "add", ADD_KEYS):
        _located(where, _add, agenda, now, tz, entry, result)
    for where, entry in _entries(doc, "attach", {"id"} | REF_KEYS):
        _located(where, _attach, agenda, now, entry, result)
    for where, entry in _entries(doc, "close", REF_KEYS | {"reason"}):
        _located(where, _close, agenda, now, entry, result)
    if "calendarOff" in doc:
        _located("calendarOff", _calendar_off, agenda, tz, doc["calendarOff"])
    return result


def _swept(agenda: dict, now: datetime, tz: tzinfo, swept: object) -> None:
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
            state.pop("error", None)
        else:
            state["error"] = str(outcome.get("error") or "no reason given")
        agenda["sources"][source] = state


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
