"""What a sweep starts from: a folder of its own in the state directory, with input.json in it.

The input holds when each source was last read up to (a source never read starts where the morning brief's account
does), the user's Slack ids, their current work, and the open items from the sources being swept, so the agents can
close what is done. It also holds the calendar events the judge hasn't seen (`events`), with every open item that
isn't an event (`relatable`), for the judge to say which of them each event relates to. The agents write what they find
and their result in the same folder. It holds message excerpts, so folders older than two days are deleted when the
next one is made.
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import calendars
import clock
import current_work
import items
from errors import Refusal
from settings import Settings
from times import iso
from workdays import WorkingDays

KEEP = timedelta(days=2)
FOLDER_TIME = "%Y%m%dT%H%M%S"


def prepare(agenda: dict, now: datetime, settings: Settings, working: WorkingDays, sources: list[str],
            state: Path) -> dict:
    """Makes the folder for a sweep of these sources and writes its input there."""
    sources = list(items.agent_sources(sources))
    if not sources:
        raise Refusal("name the sources to sweep")
    first = clock.clock(agenda, now, settings, working)["briefSince"]
    given = {
        "now": iso(now), "timezone": str(settings.timezone),
        "sources": {s: _from(agenda["sources"].get(s, {}).get("readUpTo", first)) for s in sources},
        "slack": settings.slack,
        "work": current_work.describe(agenda),
        "open": _open(agenda, ("id", "kind", "title", "createdAt", "sources"), lambda i: items.has_source(i, sources)),
    }
    events = calendars.unjudged(agenda, state, now)
    if events:
        given["events"] = events
        given["relatable"] = _open(agenda, ("id", "kind", "title"), lambda i: i["kind"] != "event")
    folder = _new_folder(state / "sweeps", now)
    (folder / "input.json").write_text(json.dumps(given, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"dir": str(folder), "sources": sources, "events": len(events)}


def folder_of(result: str, state: Path) -> dict:
    """What the journal reads from the sweep folder a result file is in: the folder's name, its input and the
    reader's candidates. Nothing for stdin or for a file outside the sweeps' folders."""
    if result == "-":
        return {}
    folder = Path(result).resolve().parent
    if not is_sweep_folder(folder, state):
        return {}
    return {"folder": folder.name, "given": given(folder), "found": found(folder)}


def is_sweep_folder(folder: Path, state: Path) -> bool:
    """Whether a folder is one `prepare` made."""
    return folder.resolve().parent == (state / "sweeps").resolve() and (folder / "input.json").is_file()


def given(folder: Path) -> object:
    """A sweep's input, or None when it can't be read."""
    return _json(folder / "input.json")


def found(folder: Path) -> object:
    """What the sweep's reader left for the judge, or None when it left nothing readable."""
    return _json(folder / "candidates.json")


def _open(agenda: dict, keys: tuple[str, ...], keep) -> list[dict]:
    """The open items `keep` takes, in id order, with these keys of each."""
    ordered = sorted(agenda["items"].values(), key=lambda i: items.numeric(i["id"]))
    return [{key: item[key] for key in keys} for item in ordered if items.is_open(item) and keep(item)]


def _json(file: Path) -> object:
    try:
        return json.loads(file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _from(since: str) -> dict:
    """Where a source's reading starts, also in Unix seconds, which Slack's search takes."""
    return {"since": since, "sinceUnix": int(datetime.fromisoformat(since).timestamp())}


def _new_folder(root: Path, now: datetime) -> Path:
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    for old in root.iterdir():
        try:
            made = datetime.strptime(old.name.split("-")[0], FOLDER_TIME).replace(tzinfo=now.tzinfo)
        except ValueError:
            continue
        if now - made > KEEP:
            shutil.rmtree(old, ignore_errors=True)
    name, n = now.strftime(FOLDER_TIME), 1
    while (root / name).exists():
        n += 1
        name = f"{now.strftime(FOLDER_TIME)}-{n}"
    (root / name).mkdir(mode=0o700)
    return root / name
