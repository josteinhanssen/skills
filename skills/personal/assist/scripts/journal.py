"""The journal: what the assistant did, kept for 90 days so a review can check what it caught and how soon.

`journal.jsonl` in the state directory holds one JSON object per line. An `item` entry is a change to an item, as
the agenda's log has it; the log goes after 30 days and the journal keeps it longer. A `sweep` entry is a sweep's
result being applied: when the sweep started, where each source started reading, how each source went, and what
became of each candidate the reader found, the item that holds it or none. The journal keeps refs, ids and
one-line titles, never message text, and only the user can read it.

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


def note(agenda: dict, entry: dict) -> None:
    agenda.setdefault(PENDING, []).append(entry)


def write(directory: Path, entries: list[dict]) -> None:
    """Appends the entries, then drops those more than 90 days older than the newest."""
    if not entries:
        return
    file = directory / FILE
    handle = os.open(file, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(handle, "a", encoding="utf-8") as out:
        out.writelines(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
    cutoff = datetime.fromisoformat(entries[-1]["at"]) - KEEP
    if _at(_first_line(file)) < cutoff:
        kept = [line for line in file.read_text(encoding="utf-8").splitlines(keepends=True) if _at(line) >= cutoff]
        handle, temporary = tempfile.mkstemp(dir=directory, prefix=".journal-", suffix=".jsonl")
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.writelines(kept)
        os.replace(temporary, file)


def _first_line(file: Path) -> str:
    with open(file, encoding="utf-8") as lines:
        return lines.readline()


def _at(line: str) -> datetime:
    """When an entry was made. A line cut short, as by a crash while appending, counts as old and goes."""
    try:
        return datetime.fromisoformat(json.loads(line)["at"])
    except (ValueError, KeyError, TypeError):
        return datetime.min.replace(tzinfo=timezone.utc)
