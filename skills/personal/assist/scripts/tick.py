"""The assistant's heartbeat: what the session does on each beat.

The session runs `agenda.py tick` when its heartbeat fires and after it sets a reminder. A tick reads the devbox's
sessions and goals into the agenda (devbox.py), and the user's calendars when `agenda.py` has read them anew
(calendars.py), expires and deletes what is old once a day, and says what is left for the session, each part only
when there is something:

    stop       this session isn't the assistant: delete its heartbeat and wakes, and nothing else
    remind     reminders owed now, or within two minutes since a cron job may fire early: push each, then `reminded`
    jots       what the user jotted with the view's /jot since the last beat and hasn't closed: read each for a time
    push       sessions that began waiting on the user, outside quiet hours
    failing    the devbox's sessions or goals, or the calendars, failed to read for the second time in a row: tell the
               user once
    sweep      the sources whose sweep is due, and `capped` when the assistant is over its daily cap
    brief      the morning brief is due, covering what came in since `since`
    heartbeat  the cron job to make, and the one it replaces
    wake       one-shot cron jobs for reminders owed before the next beat

The heartbeat recurs every sweep period in working hours on working days. Outside them, when working hours next start
more than two periods away, it is a single job at that time, so a night or a weekend costs one turn rather than a
hundred, and each reminder in between gets a wake of its own. A recurring job expires after 30 days, so the tick asks
for a new one after 25, and for one at the new period when the sweep setting changes. Past the daily cap, sources are
swept once an hour.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

import calendars
import clock
import devbox
import items
import owner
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


def tick(agenda: dict, now: datetime, settings: Settings, state: Path, session: str | None) -> dict:
    assistant = owner.current(agenda)
    if not session or session != assistant:
        return {"stop": f"{assistant or 'no session'} is the assistant, not this session: delete this session's "
                        "assistant heartbeat and wakes (CronList, CronDelete), and run claim only if the user asks"}
    owner.beat(agenda, now, session)
    own = _own_sources(agenda, now, settings, state, session)
    return _Beat(agenda, now, settings, clock.working_days(agenda, settings, state), session).run(own)


def _own_sources(agenda: dict, now: datetime, settings: Settings, state: Path, session: str) -> dict:
    """Takes in the sources the heartbeat reads itself: the devbox's sessions and goals, and the calendars' reading
    when it is new. Returns the items added, and `failing`: a line for each source, or calendar, that has now failed
    twice in a row. The working days are counted after this, since the work calendar may have changed the days off."""
    tz = settings.timezone
    from_devbox = sweep.apply(agenda, now, tz, devbox.look(agenda, now, session))
    added = list(from_devbox["added"])
    failing = [f"{source}: {agenda['sources'][source]['error']}"
               for source, failures in from_devbox["failed"].items() if failures == 2]
    reading = calendars.unapplied(agenda, state)
    if not settings.calendars:
        calendars.forget(agenda)
    elif reading:
        from_calendars = calendars.apply(agenda, now, tz, reading)
        added += from_calendars["added"]
        failing += from_calendars["failing"]
    return {"added": added, "failing": failing}


def record_heartbeat(agenda: dict, now: datetime, settings: Settings, session: str | None, kind: str,
                     cron_id: str | None, at: str | None) -> dict:
    """Records the cron job the session made for its heartbeat. `none` records that the session has no heartbeat and
    no wakes, after it deleted them, so the next tick asks for all of them again."""
    owner.check(agenda, session)
    if kind == "none":
        agenda["heartbeat"], agenda["wakes"] = {}, {}
        return agenda["heartbeat"]
    if not cron_id:
        raise Refusal("a heartbeat needs the cron job's id, which CronCreate returned")
    if (kind == "once") != (at is not None):
        raise Refusal("a one-shot heartbeat needs --at, the time it fires; a recurring one takes none")
    timing = {"at": iso(parse_moment(at, settings.timezone))} if at else {"cron": _every(settings.sweep_minutes)}
    agenda["heartbeat"] = {"session": session, "kind": kind, "cronId": cron_id, "createdAt": iso(now), **timing}
    return agenda["heartbeat"]


@dataclass(frozen=True)
class _Beat:
    """One tick of the assistant's heartbeat, in the assistant session."""
    agenda: dict
    now: datetime
    settings: Settings
    working: WorkingDays
    session: str

    def run(self, own: dict) -> dict:
        tz = self.settings.timezone
        day = clock.clock(self.agenda, self.now, self.settings, self.working)
        if self.agenda["prunedOn"] != iso(self.now.date()):
            upkeep.prune(self.agenda, self.now, tz, self.working)
            self.agenda["prunedOn"] = iso(self.now.date())
        out: dict = {}
        owed = upkeep.due(self.agenda, self.now, tz, LEAD)
        if owed:
            out["remind"] = owed
        jots = self._jots()
        if jots:
            out["jots"] = jots
        waiting = [self.agenda["items"][i]["title"] for i in own["added"]
                   if items.has_source(self.agenda["items"][i], ("session",))]
        if waiting and not day["quiet"]:
            out["push"] = waiting
        if own["failing"]:
            out["failing"] = own["failing"]
        if clock.working_now(self.now, self.settings, self.working):
            out.update(self._sweeps())
        if day["briefDue"]:
            out["brief"] = {"since": day["briefSince"]}
        heartbeat = self._heartbeat()
        if heartbeat:
            out["heartbeat"] = heartbeat
        wakes = self._schedule_wakes(heartbeat)
        if wakes:
            out["wake"] = wakes
        return out

    @property
    def period(self) -> timedelta:
        return timedelta(minutes=self.settings.sweep_minutes)

    def _jots(self) -> list[dict]:
        """The open items the user jotted since the last beat, each handed to the session once."""
        jotted, self.agenda["jots"] = self.agenda["jots"], []
        found = [self.agenda["items"].get(item_id) for item_id in jotted]
        return [{"id": item["id"], "kind": item["kind"], "title": item["title"], "jottedAt": item["createdAt"],
                 **({"text": item["text"]} if "text" in item else {})}
                for item in found if item and items.is_open(item)]

    def _held(self) -> dict:
        """This session's recorded heartbeat, or {} when it has none."""
        held = self.agenda["heartbeat"]
        return held if held.get("session") == self.session else {}

    def _sweeps(self) -> dict:
        if not self.settings.sources:
            return {}
        spent = spend.record_today(self.agenda, self.now, self.settings.timezone, self.session)
        capped = spent is not None and spent >= self.settings.cap_percent
        gap = (CAPPED_GAP if capped else self.period) - self.period / 2  # a beat may fire a little early
        due = [source for source in self.settings.sources if self.now - self._checked(source) >= gap]
        if not due:
            return {}
        return {"sweep": due, **({"capped": {"percent": spent, "cap": self.settings.cap_percent}} if capped else {})}

    def _checked(self, source: str) -> datetime:
        checked = self.agenda["sources"].get(source, {}).get("checkedAt")
        return datetime.fromisoformat(checked) if checked else datetime.min.replace(tzinfo=self.now.tzinfo)

    def _heartbeat(self) -> dict | None:
        """The heartbeat to make, or None when the recorded one is right."""
        held = self._held()
        pending = held.get("kind") == "recurring" or (held.get("kind") == "once" and _at(held) > self.now)
        replace = {"replace": held["cronId"]} if pending else {}
        working = clock.working_now(self.now, self.settings, self.working)
        morning = None if working else clock.next_morning(self.now, self.settings, self.working)
        if morning is None or morning - self.now <= 2 * self.period:
            cron = _every(self.settings.sweep_minutes)
            if (held.get("kind") == "recurring" and held.get("cron") == cron
                    and self.now - datetime.fromisoformat(held["createdAt"]) < RENEW):
                return None
            return {"make": "recurring", "cron": cron, **replace}
        if held.get("kind") == "once" and _at(held) == morning:
            return None
        return {"make": "once", "at": iso(morning), "cron": _cron(morning), **replace}

    def _schedule_wakes(self, heartbeat: dict | None) -> list[dict]:
        """Records and returns one-shot jobs for the reminders owed after those this tick gives and before the next
        beat: the one-shot heartbeat's time, or a period and a half from now while the heartbeat recurs."""
        once = self._next_once(heartbeat)
        horizon = once or self.now + 1.5 * self.period
        held = self.agenda["wakes"] if self.agenda["wakes"].get("session") == self.session else {}
        known = {w for w in map(datetime.fromisoformat, held.get("at", [])) if w > self.now}
        new = sorted({_minute_after(owed) for _, owed in upkeep.owed_reminders(self.agenda, self.settings.timezone)
                      if self.now + LEAD < owed <= horizon} - known)
        self.agenda["wakes"] = {"session": self.session, "at": sorted(iso(w) for w in known | set(new))}
        return [{"at": iso(w), "cron": _cron(w)} for w in new]

    def _next_once(self, heartbeat: dict | None) -> datetime | None:
        """When the heartbeat in place after this tick fires, if it is a one-shot job."""
        if heartbeat:
            return _at(heartbeat) if heartbeat["make"] == "once" else None
        held = self._held()
        return _at(held) if held.get("kind") == "once" else None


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
