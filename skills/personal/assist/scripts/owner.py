"""Which session is the assistant, and whether it is still running.

One assistant session runs at a time. A session claims the agenda; another may take it over when the first one's
process has gone, or when told to. A session's process is found through the files the Claude Code CLI keeps in
ASSIST_SESSIONS_DIR (default ~/.claude/sessions): one per process, with its pid and session id. Those files outlive
their processes, so a session counts as running only while one of its pids is alive.
"""
from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

from errors import Refusal
from times import iso


def sessions_dir() -> Path:
    return Path(os.environ.get("ASSIST_SESSIONS_DIR") or Path.home() / ".claude" / "sessions")


def running(session: str, directory: Path | None = None) -> bool:
    for file in (directory or sessions_dir()).glob("*.json"):
        try:
            record = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if isinstance(record, dict) and record.get("sessionId") == session and _alive(record.get("pid")):
            return True
    return False


def claim(agenda: dict, now: datetime, session: str | None, force: bool) -> dict:
    if not session:
        raise Refusal("claiming needs the session's id (CLAUDE_CODE_SESSION_ID or --session)")
    current = (agenda["owner"] or {}).get("session")
    if current and current != session and running(current) and not force:
        raise Refusal(f"assistant session {current} is still running; claim --force to take the agenda over")
    agenda["owner"] = {"session": session, "claimedAt": iso(now), "seenAt": iso(now)}
    return {"session": session, "tookOverFrom": current if current != session else None}


def beat(agenda: dict, now: datetime, session: str | None) -> dict:
    current = (agenda["owner"] or {}).get("session")
    if not session or session != current:
        raise Refusal(f"this session isn't the assistant; {current or 'no session'} is")
    agenda["owner"]["seenAt"] = iso(now)
    return {"seenAt": agenda["owner"]["seenAt"]}


def status(agenda: dict) -> dict:
    owner = agenda["owner"] or {}
    session = owner.get("session")
    return {"session": session, "up": bool(session) and running(session), "seenAt": owner.get("seenAt")}


def _alive(pid: object) -> bool:
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OverflowError:
        return False
    return True
