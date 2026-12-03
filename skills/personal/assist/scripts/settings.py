"""The assistant's settings: a JSON file that the user or `/assist setup` writes, read over the defaults.

ASSIST_CONFIG names the file; it defaults to $XDG_CONFIG_HOME/assist/config.json (~/.config/assist/config.json).
A setting the file doesn't name keeps its default, and a setting the agenda doesn't know is refused.

`calendars` lists the user's published calendars (calendars.py). A calendar's link is a secret, since anyone who has it
reads the calendar: it lives in this file only. `effective`, what `agenda.py config` shows, keeps a link's host and
hides the rest, and a refusal names a calendar by its place and label, never by its link.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from errors import Refusal
from items import AGENT_SOURCES, agent_sources
from workdays import COUNTRIES

DEFAULTS: dict = {
    "timezone": "Europe/Oslo",
    "hours": {"start": "07:30", "end": "18:00"},
    "brief": "07:45",
    "sweepMinutes": 15,
    "dailyCapPercent": 3,
    "holidays": {"country": "NO"},
    "sources": list(AGENT_SOURCES),
    "slack": {},
    "calendars": [],
}
SWEEP_MINUTES = (5, 6, 10, 12, 15, 20, 30, 60)  # the heartbeat runs on the clock, so a period divides the hour
SLACK_KEYS = {"userId", "selfDm"}
CLOCK_TIME = re.compile(r"^\d{2}:\d{2}$")
CALENDAR_KEYS = {"label", "ics", "work"}
CALENDAR_SHAPE = 'each calendar is {"label": "work", "ics": "<its published link>", "work": true}, with "work" ' \
                 'only on the one whose out-of-office days are your days off'
LINK_SCHEMES = {"https": "https", "webcal": "https", "webcals": "https", "file": "file"}  # never http: a link is secret


@dataclass(frozen=True)
class Calendar:
    """One of the user's calendars: its label, its published link, and whether it is the work calendar."""
    label: str
    link: str  # with webcal:// read as https://; a secret, never shown
    work: bool


@dataclass(frozen=True)
class Settings:
    """The settings the agenda acts on. `effective` is the whole file over the defaults, as `agenda.py config`
    shows it."""
    timezone: ZoneInfo
    start: time
    end: time
    brief: time
    sweep_minutes: int
    cap_percent: float
    sources: tuple[str, ...]
    slack: dict[str, str]  # the user's member id and self-DM channel, as /assist setup finds them
    country: str | None
    ics: str | None
    calendars: tuple[Calendar, ...]
    effective: dict


def path() -> Path:
    if os.environ.get("ASSIST_CONFIG"):
        return Path(os.environ["ASSIST_CONFIG"])
    base = os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config"
    return Path(base) / "assist" / "config.json"


def load(file: Path | None = None) -> Settings:
    file = file or path()
    given: dict = {}
    if file.exists():
        try:
            given = json.loads(file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise Refusal(f"can't read the settings in {file}: {error}") from None
        if not isinstance(given, dict):
            raise Refusal(f"{file} must hold a JSON object")
    unknown = sorted(set(given) - set(DEFAULTS))
    if unknown:
        raise Refusal(f"{file}: unknown setting {', '.join(unknown)}; the settings are {', '.join(DEFAULTS)}")
    try:
        return _parse({**DEFAULTS, **given})
    except Refusal as refusal:
        raise Refusal(f"{file}: {refusal}") from None


def _parse(effective: dict) -> Settings:
    try:
        timezone = ZoneInfo(str(effective["timezone"]))
    except (ZoneInfoNotFoundError, ValueError):
        raise Refusal(f"timezone {effective['timezone']!r} isn't one the system knows, such as Europe/Oslo") from None
    hours = effective["hours"]
    if not isinstance(hours, dict) or set(hours) != {"start", "end"}:
        raise Refusal('hours must be {"start": "07:30", "end": "18:00"}')
    start, end = _clock("hours.start", hours["start"]), _clock("hours.end", hours["end"])
    if start >= end:
        raise Refusal("hours.start must come before hours.end")
    sweep = effective["sweepMinutes"]
    if isinstance(sweep, bool) or not isinstance(sweep, int) or sweep not in SWEEP_MINUTES:
        raise Refusal(f"sweepMinutes must divide the hour: {', '.join(map(str, SWEEP_MINUTES))}")
    cap = effective["dailyCapPercent"]
    if isinstance(cap, bool) or not isinstance(cap, (int, float)) or not 0 < cap <= 100:
        raise Refusal("dailyCapPercent must be a number above 0 and at most 100")
    brief = _clock("brief", effective["brief"])
    if not start <= brief < end:
        raise Refusal("brief must be inside working hours, since sweeps run only then")
    country, ics = _holidays(effective["holidays"])
    try:
        sources = agent_sources(effective["sources"])
    except Refusal as refusal:
        raise Refusal(f"sources: {refusal}") from None
    calendars = _calendars(effective["calendars"])
    shown = [{**entry, "ics": _hidden(calendar.link)} for entry, calendar in zip(effective["calendars"], calendars)]
    return Settings(timezone, start, end, brief, sweep, cap, sources, _slack(effective["slack"]), country, ics,
                    calendars, {**effective, "calendars": shown})


def _calendars(value: object) -> tuple[Calendar, ...]:
    if not isinstance(value, list):
        raise Refusal(f"calendars is a list: {CALENDAR_SHAPE}")
    found: list[Calendar] = []
    for n, entry in enumerate(value):
        if not isinstance(entry, dict) or set(entry) - CALENDAR_KEYS or not {"label", "ics"} <= set(entry):
            raise Refusal(f"calendars[{n}]: {CALENDAR_SHAPE}")
        label, work = entry["label"], entry.get("work", False)
        if not isinstance(label, str) or not label.strip():
            raise Refusal(f"calendars[{n}]: its label is a short name, such as work or personal")
        where = f"calendars[{n}] ({label.strip()})"
        if not isinstance(work, bool):
            raise Refusal(f"{where}: work is true or false")
        link = _link(entry["ics"])
        if link is None:
            raise Refusal(f"{where}: ics is the calendar's published link, starting with https:// or webcal:// "
                          "(or file:// for a file on this machine)")
        if any(calendar.label == label.strip() for calendar in found):
            raise Refusal(f"{where}: another calendar has this label; give each its own")
        found.append(Calendar(label.strip(), link, work))
    if sum(calendar.work for calendar in found) > 1:
        raise Refusal("calendars: at most one is the work calendar, whose out-of-office days are your days off")
    return tuple(found)


def _link(value: object) -> str | None:
    """A published link with webcal:// read as https://, or None for what isn't one."""
    if not isinstance(value, str):
        return None
    scheme, separator, rest = value.strip().partition("://")
    if not separator or not rest or scheme.lower() not in LINK_SCHEMES:
        return None
    return f"{LINK_SCHEMES[scheme.lower()]}://{rest}"


def _hidden(link: str) -> str:
    """A link as the settings show it: its host and port, and the rest hidden, a user and password among it."""
    parts = urlsplit(link)
    port = f":{parts.port}" if parts.port else ""
    return f"{parts.scheme}://{parts.hostname or ''}{port}/…"


def _slack(value: object) -> dict[str, str]:
    if (not isinstance(value, dict) or set(value) - SLACK_KEYS
            or not all(isinstance(v, str) and v.strip() for v in value.values())):
        raise Refusal('slack holds the user\'s ids, as /assist setup finds them: {"userId": "U…", "selfDm": "D…"}')
    return dict(value)


def _clock(name: str, value: object) -> time:
    if not isinstance(value, str) or not CLOCK_TIME.match(value):
        raise Refusal(f"{name} must be a time of day such as 07:45")
    try:
        return time.fromisoformat(value)
    except ValueError:
        raise Refusal(f"{name} must be a time of day such as 07:45") from None


def _holidays(value: object) -> tuple[str | None, str | None]:
    if not isinstance(value, dict) or not value or set(value) - {"country", "ics"}:
        raise Refusal('holidays must name a country, an ICS calendar or both: {"country": "NO", "ics": "<file or URL>"}')
    country, ics = value.get("country"), value.get("ics")
    if country is not None:
        if not isinstance(country, str) or country.upper() not in COUNTRIES:
            raise Refusal(f"there are no built-in holiday rules for {country!r} (only {', '.join(COUNTRIES)}); "
                          'give your country\'s public holiday calendar instead: "holidays": {"ics": "<file or URL>"}')
        country = country.upper()
    if ics is not None and (not isinstance(ics, str) or not ics.strip()):
        raise Refusal("holidays.ics must be a file path or a URL")
    return country, ics
