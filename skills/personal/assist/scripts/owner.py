"""Which session is the assistant, and whether it is still running.

One assistant session runs at a time. A session claims the agenda; another may take it over when the first one's
process has gone, or when told to. Whether a session runs comes from the CLI's session files (sessions.py).
"""
from __future__ import annotations

from datetime import datetime

from errors import Refusal
from sessions import running
from times import iso


def claim(agenda: dict, now: datetime, session: str | None, force: bool) -> dict:
    if not session:
        raise Refusal("claiming needs the session's id (CLAUDE_CODE_SESSION_ID or --session)")
    current = (agenda["owner"] or {}).get("session")
    if current and current != session and running(current) and not force:
        raise Refusal(f"assistant session {current} is still running; claim --force to take the agenda over")
    agenda["owner"] = {"session": session, "claimedAt": iso(now), "seenAt": iso(now)}
    return {"session": session, "tookOverFrom": current if current != session else None}


def check(agenda: dict, session: str | None) -> None:
    """Refuses a change only the assistant makes, such as its heartbeat, from any other session."""
    current = (agenda["owner"] or {}).get("session")
    if not session or session != current:
        raise Refusal(f"this session isn't the assistant; {current or 'no session'} is")


def beat(agenda: dict, now: datetime, session: str | None) -> dict:
    check(agenda, session)
    agenda["owner"]["seenAt"] = iso(now)
    return {"seenAt": agenda["owner"]["seenAt"]}


def status(agenda: dict) -> dict:
    owner = agenda["owner"] or {}
    session = owner.get("session")
    return {"session": session, "up": bool(session) and running(session), "seenAt": owner.get("seenAt")}
