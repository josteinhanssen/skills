"""The assistant's heartbeat: what the session does on each beat.

The session runs `agenda.py tick` when its heartbeat fires and after it sets a reminder. A tick reads the devbox's
sessions and goals into the agenda (sessions.py), expires and deletes what is old once a day, and says what is left
for the session, each part only when there is something:

    stop       this session isn't the assistant: delete its heartbeat and wakes, and nothing else
    remind     reminders owed now, or within two minutes since a cron job may fire early: push each, then `reminded`
    push       sessions that began waiting on the user, outside quiet hours
    sweep      the sources whose sweep is due, and `capped` when the assistant is over its daily cap
    brief      the morning brief is due, covering what came in since `since`
    heartbeat  the cron job to make, and the one it replaces
    wake       one-shot cron jobs for reminders owed before the next beat

The heartbeat recurs every sweep period while the user works: on working days, from the start of working hours or
the brief, whichever is earlier, until working hours end. Outside that, when the next working morning is more than two
periods away, it is a single job at that morning, so a night or a weekend costs one turn rather than a hundred, and
each reminder in between gets a wake of its own. A recurring job expires after 30 days, so the tick asks for a new one
after 25. Past the daily cap, sources are swept once an hour.
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta

import clock
import items
import sessions
import spend
import sweep
import upkeep
from errors import Refusal
from settings import Settings
from times import iso, parse_moment
from workdays import WorkingDays

LEAD = timedelta(minutes=2)
RENEW = timedelta(days=25)
CAPPED_GAP = timedelta(hours=1)
FIRST_MINUTE = 4  # the heartbeat stays off :00 and :30, where every other scheduled job lands


def tick(agenda: dict, now: datetime, settings: Settings, working: WorkingDays, session: str | None) -> dict:
    owner = (agenda["owner"] or {}).get("session")
    if not session or session != owner:
        return {"stop": f"{owner or 'no session'} is the assistant, not this session: delete this session's "
                        "assistant heartbeat and wakes (CronList, CronDelete), and run claim only if the user asks"}
    tz = settings.timezone
    agenda["owner"]["seenAt"] = iso(now)
    looked = sweep.apply(agenda, now, tz, sessions.look(agenda, now, session))
    told = clock.clock(agenda, now, settings, working)
    if agenda["prunedOn"] != iso(now.date()):
        upkeep.prune(agenda, now, tz, working)
        agenda["prunedOn"] = iso(now.date())
    out: dict = {}
    owed = upkeep.due(agenda, now, tz, LEAD)
    if owed:
        out["remind"] = owed
    waiting = [agenda["items"][i]["title"] for i in looked["added"]
               if items.has_source(agenda["items"][i], ("session",))]
    if waiting and not told["quiet"]:
        out["push"] = waiting
    if _working_now(now, settings, working):
        out.update(_sweeps(agenda, now, settings, session))
    if told["briefDue"]:
        out["brief"] = {"since": told["briefSince"]}
    beat = _heartbeat(agenda, now, settings, working, session)
    if beat:
        out["heartbeat"] = beat
    wakes = _wakes(agenda, now, settings, session, beat)
    if wakes:
        out["wake"] = wakes
    return out


def record_heartbeat(agenda: dict, now: datetime, settings: Settings, session: str | None, kind: str,
                     cron_id: str | None, at: str | None) -> dict:
    """Records the cron job the session made for its heartbeat, or that it has none."""
    if kind == "none":
        agenda["heartbeat"] = {}
        return agenda["heartbeat"]
    if not cron_id:
        raise Refusal("a heartbeat needs the cron job's id, which CronCreate returned")
    if (kind == "once") != (at is not None):
        raise Refusal("a one-shot heartbeat needs --at, the time it fires; a recurring one takes none")
    agenda["heartbeat"] = {"session": session, "kind": kind, "cronId": cron_id, "createdAt": iso(now),
                           **({"at": iso(parse_moment(at, settings.timezone))} if at else {})}
    return agenda["heartbeat"]


def _working_now(now: datetime, settings: Settings, working: WorkingDays) -> bool:
    return working.is_working(now.date()) and _day_starts(settings) <= now.time() < settings.end


def _day_starts(settings: Settings) -> time:
    return min(settings.start, settings.brief)


def _next_morning(now: datetime, settings: Settings, working: WorkingDays) -> datetime:
    today = now.date()
    day: date = today if working.is_working(today) and now.time() < _day_starts(settings) else working.add(today, 1)
    return datetime.combine(day, _day_starts(settings), tzinfo=settings.timezone)


def _sweeps(agenda: dict, now: datetime, settings: Settings, session: str) -> dict:
    if not settings.sources:
        return {}
    spent = spend.today(agenda, now, settings.timezone, session)
    capped = spent["percent"] is not None and spent["percent"] >= settings.cap_percent
    period = timedelta(minutes=settings.sweep_minutes)
    gap = (CAPPED_GAP if capped else period) - period / 2  # a beat fires a little before a full period has passed
    due = [source for source in settings.sources if now - _checked(agenda, source, now) >= gap]
    if not due:
        return {}
    return {"sweep": due, **({"capped": {"percent": spent["percent"], "cap": settings.cap_percent}} if capped else {})}


def _checked(agenda: dict, source: str, now: datetime) -> datetime:
    checked = agenda["sources"].get(source, {}).get("checkedAt")
    return datetime.fromisoformat(checked) if checked else datetime.min.replace(tzinfo=now.tzinfo)


def _heartbeat(agenda: dict, now: datetime, settings: Settings, working: WorkingDays, session: str) -> dict | None:
    period = timedelta(minutes=settings.sweep_minutes)
    held = agenda["heartbeat"] if agenda["heartbeat"].get("session") == session else {}
    pending = held.get("kind") == "recurring" or (held.get("kind") == "once" and _at(held) > now)
    replace = {"replace": held["cronId"]} if pending else {}
    morning = None if _working_now(now, settings, working) else _next_morning(now, settings, working)
    if morning is None or morning - now <= 2 * period:
        if held.get("kind") == "recurring" and now - datetime.fromisoformat(held["createdAt"]) < RENEW:
            return None
        return {"make": "recurring", "cron": _every(settings.sweep_minutes), **replace}
    if held.get("kind") == "once" and _at(held) == morning:
        return None
    return {"make": "once", "at": iso(morning), "cron": _cron(morning), **replace}


def _wakes(agenda: dict, now: datetime, settings: Settings, session: str, beat: dict | None) -> list[dict]:
    """One-shot jobs for the reminders owed after the reminders this tick gives and before the next beat."""
    next_beat = beat or (agenda["heartbeat"] if agenda["heartbeat"].get("session") == session else {})
    once = next_beat.get("make", next_beat.get("kind")) == "once"
    horizon = _at(next_beat) if once else now + 1.5 * timedelta(minutes=settings.sweep_minutes)
    held = agenda["wakes"]
    known = {w for w in held.get("at", []) if datetime.fromisoformat(w) > now} if held.get("session") == session \
        else set()
    new = sorted({_minute_after(owed) for _, owed in upkeep.owed_reminders(agenda, settings.timezone)
                  if now + LEAD < owed <= horizon} - {datetime.fromisoformat(w) for w in known})
    agenda["wakes"] = {"session": session, "at": sorted(known | {iso(w) for w in new})}
    return [{"at": iso(w), "cron": _cron(w)} for w in new]


def _at(beat: dict) -> datetime:
    return datetime.fromisoformat(beat["at"])


def _minute_after(moment: datetime) -> datetime:
    """The first whole minute at or after a moment, when a cron job can fire."""
    whole = moment.replace(second=0, microsecond=0)
    return whole if whole == moment else whole + timedelta(minutes=1)


def _every(minutes: int) -> str:
    return f"{','.join(str(m) for m in range(FIRST_MINUTE % minutes, 60, minutes))} * * * *"


def _cron(moment: datetime) -> str:
    """A one-shot cron expression in the machine's own timezone, which is the one cron jobs run in."""
    local = moment.astimezone()
    return f"{local.minute} {local.hour} {local.day} {local.month} *"
