"""The user's Claude sessions on the devbox, from the files the Claude Code CLI keeps for them.

The CLI keeps a file per process in ASSIST_SESSIONS_DIR (default ~/.claude/sessions) with its pid, session id, name,
directory and status. A file outlives its process, so a session counts as alive only while its pid is, and, where the
file records when the process started, while the process with that pid is the same one.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

LATEST = 32_503_680_000_000  # the year 3000 in milliseconds; a status time past it is nonsense


@dataclass(frozen=True)
class Session:
    id: str
    name: str
    cwd: str
    interactive: bool
    alive: bool
    waiting_for: str | None  # what it waits for, while it waits for the user
    changed: int | None      # when its status last changed, in milliseconds since the epoch

    @property
    def label(self) -> str:
        return self.name or Path(self.cwd).name or self.id

    @property
    def since(self) -> datetime | None:
        return datetime.fromtimestamp(self.changed / 1000).astimezone() if self.changed is not None else None


def sessions_dir() -> Path:
    return Path(os.environ.get("ASSIST_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def read_sessions() -> list[Session]:
    """Every session file that can be read, live or not. Raises OSError when the folder can't be listed."""
    folder = sessions_dir()
    found = []
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".json"):
            continue
        try:
            record = json.loads((folder / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(record, dict) and isinstance(record.get("sessionId"), str):
            found.append(_session(record))
    return found


def running(session_id: str) -> bool:
    try:
        return any(s.id == session_id and s.alive for s in read_sessions())
    except OSError:
        return False


def others(own: str | None) -> list[Session]:
    """The user's live interactive sessions, the assistant left out. Raises OSError as read_sessions does."""
    return [s for s in read_sessions() if s.alive and s.interactive and s.id != own]


def _session(record: dict) -> Session:
    changed = record.get("statusUpdatedAt")
    known = (isinstance(changed, (int, float)) and not isinstance(changed, bool) and math.isfinite(changed)
             and 0 <= changed < LATEST)
    return Session(id=record["sessionId"], name=str(record.get("name") or ""), cwd=str(record.get("cwd") or ""),
                   interactive=record.get("kind", "interactive") == "interactive", alive=_alive(record),
                   waiting_for=str(record.get("waitingFor") or "input") if record.get("status") == "waiting" else None,
                   changed=int(changed) if known else None)


def _alive(record: dict) -> bool:
    pid = record.get("pid")
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except (ProcessLookupError, OverflowError):
        return False
    except PermissionError:
        pass
    started = record.get("procStart")
    return started is None or _started(pid) in (None, str(started))


def _started(pid: int) -> str | None:
    """When the process with this pid started, in clock ticks since boot, where /proc says."""
    try:
        stat = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return None
    return stat.rsplit(")", 1)[1].split()[19]
