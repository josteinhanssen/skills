"""The journal: what the assistant did, kept for 90 days so a review can check what it caught and how soon.

`journal.jsonl` in the state directory holds one JSON object per line, in ASCII. An `item` entry is a change to an
item, as the agenda's log has it, with the item's kind, origin and refs; the log goes after 30 days and the journal
keeps it longer. A `sweep` entry is a sweep's result being applied: how each source went and, from the sweep's
folder, when it started, where each source started reading, and what became of each candidate the reader found
(sweep.py). The journal keeps refs, ids and one-line titles, never message text, and only the user can read it.

A change adds its entries to the agenda's `journalPending`, and the store writes them here once the agenda is
saved, so a refused change journals nothing.
"""
from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

PENDING = "journalPending"
FILE = "journal.jsonl"
KEEP = timedelta(days=90)
TRIM_AFTER = KEEP + timedelta(days=1)  # so the file is rewritten about once a day, not on every change
LONG_AGO = datetime.min.replace(tzinfo=timezone.utc)


def note(agenda: dict, entry: dict) -> None:
    agenda.setdefault(PENDING, []).append(entry)


def write(directory: Path, entries: list[dict]) -> None:
    """Appends the entries. Once the oldest is more than 91 days older than the newest, the file is rewritten
    with the last 90 days."""
    if not entries:
        return
    file = directory / FILE
    lines = "".join(json.dumps(entry) + "\n" for entry in entries)
    handle = os.open(file, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        size = os.fstat(handle).st_size
        torn = size > 0 and os.pread(handle, 1, size - 1) != b"\n"  # a line a crash cut short
        os.write(handle, (("\n" if torn else "") + lines).encode("ascii"))
    finally:
        os.close(handle)
    newest = _at(lines.splitlines()[-1])
    if _at(_first_line(file)) < newest - TRIM_AFTER:
        _keep_since(file, newest - KEEP)


def _keep_since(file: Path, cutoff: datetime) -> None:
    kept = [line for line in file.read_text(encoding="utf-8", errors="replace").splitlines(keepends=True)
            if _at(line) >= cutoff]
    handle, temporary = tempfile.mkstemp(dir=file.parent, prefix=".journal-", suffix=".jsonl")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.writelines(kept)
            out.flush()
            os.fsync(out.fileno())
        os.replace(temporary, file)
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise


def _first_line(file: Path) -> str:
    with open(file, encoding="utf-8", errors="replace") as lines:
        return lines.readline()


def _at(line: str) -> datetime:
    """When an entry was made. A line cut short, or one without a time and its zone, counts as old and goes."""
    try:
        moment = datetime.fromisoformat(json.loads(line)["at"])
    except (ValueError, KeyError, TypeError):
        return LONG_AGO
    return moment if moment.tzinfo else LONG_AGO
