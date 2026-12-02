"""Which session is the assistant, and whether it is still running.

One assistant session runs at a time. A session claims the agenda; another may take it over when the first one's
process has gone, or when told to. Whether a session runs comes from the CLI's session files (sessions.py).
"""
from __future__ import annotations

from datetime import datetime

from errors import Refusal
from sessions import running
from times import iso


def current(agenda: dict) -> str | None:
    """The assistant session's id, or None before any session claimed the agenda."""
    return (agenda["owner"] or {}).get("session")


def claim(agenda: dict, now: datetime, session: str | None, force: bool) -> dict:
    if not session:
        raise Refusal("claiming needs the session's id (CLAUDE_CODE_SESSION_ID or --session)")
    current_session = current(agenda)
    if current_session and current_session != session and running(current_session) and not force:
        raise Refusal(f"assistant session {current_session} is still running; claim --force to take the agenda over")
    agenda["owner"] = {"session": session, "claimedAt": iso(now), "seenAt": iso(now)}
    return {"session": session, "tookOverFrom": current_session if current_session != session else None}


def check(agenda: dict, session: str | None) -> None:
    """Refuses a change only the assistant makes, such as its heartbeat, from any other session."""
    if not session or session != current(agenda):
        raise Refusal(f"this session isn't the assistant; {current(agenda) or 'no session'} is")


def beat(agenda: dict, now: datetime, session: str | None) -> dict:
    check(agenda, session)
    agenda["owner"]["seenAt"] = iso(now)
    return {"seenAt": agenda["owner"]["seenAt"]}


def status(agenda: dict) -> dict:
    session = current(agenda)
    return {"session": session, "up": bool(session) and running(session),
            "seenAt": (agenda["owner"] or {}).get("seenAt")}
