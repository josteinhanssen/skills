"""A sweep's result, applied to the agenda in one step.

The document a sweep agent returns:

    {"swept":  {"slack": {"ok": true}, "mail": {"ok": false, "error": "..."}},
     "add":    [{"kind": "todo", "title": "...", "source": "slack", "ref": "...", "link": "...", "due": "..."}],
     "attach": [{"id": "7", "source": "linear", "ref": "ATE-1", "link": "..."}],
     "close":  [{"source": "slack", "ref": "...", "reason": "you replied in the thread"}],
     "off":    ["2026-12-24"]}

Every key is optional. An entry that is wrong refuses the whole document, so a sweep's result lands whole or not
at all. An added item whose source ref is already on an open item is merged into it.
"""
from __future__ import annotations

from datetime import datetime, tzinfo

import days
import items
from errors import Refusal
from times import iso

KEYS = ("swept", "add", "attach", "close", "off")
ADD_KEYS = {"kind", "title", "source", "ref", "link", "due", "remind", "start", "end", "url", "text"}


def apply(agenda: dict, now: datetime, tz: tzinfo, doc: object) -> dict:
    if not isinstance(doc, dict):
        raise Refusal("a sweep's result is a JSON object")
    unknown = sorted(set(doc) - set(KEYS))
    if unknown:
        raise Refusal(f"a sweep's result has no {', '.join(unknown)}; its parts are {', '.join(KEYS)}")
    result: dict[str, list[str]] = {"added": [], "merged": [], "attached": [], "closed": [], "skipped": []}
    _swept(agenda, now, doc.get("swept", {}))
    for where, entry in _entries(doc, "add", ADD_KEYS):
        if not entry.get("source") or not entry.get("ref"):
            raise Refusal(f"{where}: an item a sweep adds needs its source and ref")
        fields = dict(entry)
        kind, title = fields.pop("kind", None), fields.pop("title", None)
        source, ref, link = fields.pop("source"), fields.pop("ref"), fields.pop("link", None)
        outcome = _at(where, items.add, agenda, now, tz, kind, title, source=source, ref=ref, link=link, **fields)
        result["merged" if outcome["merged"] else "added"].append(outcome["id"])
    for where, entry in _entries(doc, "attach", {"id", "source", "ref", "link"}):
        item = _at(where, items.attach, agenda, now, str(entry.get("id")), entry.get("source"), entry.get("ref"),
                   entry.get("link"))
        result["attached"].append(item["id"])
    for where, entry in _entries(doc, "close", {"source", "ref", "reason"}):
        if not all(isinstance(entry.get(key), str) and entry[key] for key in ("source", "ref", "reason")):
            raise Refusal(f"{where}: closing needs a source, a ref and the reason")
        closed, skipped = items.close_by_source(agenda, now, entry["source"], entry["ref"], entry["reason"])
        result["closed"] += closed
        result["skipped"] += skipped
    off = doc.get("off", [])
    if not isinstance(off, list):
        raise Refusal("off is a list of dates")
    for n, day in enumerate(off):
        _at(f"off[{n}]", days.set_off, agenda, tz, day, None, False)
    return result


def _swept(agenda: dict, now: datetime, swept: object) -> None:
    if not isinstance(swept, dict):
        raise Refusal('swept maps each source to {"ok": true} or {"ok": false, "error": "..."}')
    for source, outcome in swept.items():
        if source not in items.SOURCES:
            raise Refusal(f"swept: unknown source {source!r}")
        if not isinstance(outcome, dict) or not isinstance(outcome.get("ok"), bool):
            raise Refusal(f'swept.{source} must be {{"ok": true}} or {{"ok": false, "error": "..."}}')
        state = {"ok": outcome["ok"], "at": iso(now)}
        if not outcome["ok"]:
            state["error"] = str(outcome.get("error") or "no reason given")
        agenda["sources"][source] = state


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


def _at(where: str, change, *args, **kwargs):
    try:
        return change(*args, **kwargs)
    except Refusal as refusal:
        raise Refusal(f"{where}: {refusal}") from None
