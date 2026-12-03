"""Where the agenda lives and how it is read and changed: one JSON file, changed under a lock and replaced whole.

ASSIST_STATE_DIR names the directory; it defaults to $XDG_STATE_HOME/assist (~/.local/state/assist). The directory
and the file are readable by the user alone, since items carry summaries of their messages. A change that saves also
writes its journal entries (journal.py).
"""
from __future__ import annotations

import fcntl
import json
import os
import sys
import tempfile
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

import journal
from errors import Refusal

VERSION = 1


def state_dir() -> Path:
    if os.environ.get("ASSIST_STATE_DIR"):
        return Path(os.environ["ASSIST_STATE_DIR"])
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local" / "state"
    return Path(base) / "assist"


def empty() -> dict:
    return {"version": VERSION, "nextId": 1, "items": {}, "log": [], "owner": None, "sources": {},
            "daysOff": [], "calendarOff": [], "watch": [], "briefedOn": None, "prunedOn": None,
            "heartbeat": {}, "wakes": {}, "usage": {}, "jots": []}


@contextmanager
def opened(directory: Path, write: bool) -> Iterator[dict]:
    """The agenda, locked for the block. A block that writes saves the agenda only if it ends without an error."""
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    file = directory / "agenda.json"
    with open(directory / "agenda.lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX if write else fcntl.LOCK_SH)
        try:
            agenda = _read(file)
            yield agenda
            if write:
                pending = agenda.pop(journal.PENDING, [])
                _write(file, agenda)
                _journal(directory, pending)
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def _journal(directory: Path, entries: list[dict]) -> None:
    """Writes the change's journal entries. The change is saved by now, so a journal that can't be written is
    reported and doesn't fail it."""
    try:
        journal.write(directory, entries)
    except Exception as error:  # noqa: BLE001 - whatever went wrong, the saved change stands
        print(f"agenda: the journal couldn't be written ({type(error).__name__}: {error})", file=sys.stderr)


def _read(file: Path) -> dict:
    if not file.exists():
        return empty()
    try:
        agenda = json.loads(file.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise Refusal(f"{file} can't be read ({error}); move it aside to start a new agenda") from None
    if not isinstance(agenda, dict) or agenda.get("version") != VERSION:
        raise Refusal(f"{file} isn't an agenda of version {VERSION}")
    return {**empty(), **agenda}


def _write(file: Path, agenda: dict) -> None:
    handle, temporary = tempfile.mkstemp(dir=file.parent, prefix=".agenda-", suffix=".json")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump(agenda, out, ensure_ascii=False, indent=1)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, file)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise
