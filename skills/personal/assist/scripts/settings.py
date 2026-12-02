"""The assistant's settings: a JSON file that the user or `/assist setup` writes, read over the defaults.

ASSIST_CONFIG names the file; it defaults to $XDG_CONFIG_HOME/assist/config.json (~/.config/assist/config.json).
A setting the file doesn't name keeps its default, and a setting the agenda doesn't know is refused.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from datetime import time
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from errors import Refusal
from items import AGENT_SOURCES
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
}
SWEEP_MINUTES = (5, 6, 10, 12, 15, 20, 30, 60)  # the heartbeat runs on the clock, so a period divides the hour
SLACK_KEYS = {"userId", "selfDm"}
CLOCK_TIME = re.compile(r"^\d{2}:\d{2}$")


@dataclass(frozen=True)
class Settings:
    """The settings the agenda acts on. `effective` is the whole file over the defaults, as `agenda.py config`
    shows it; the playbook reads the user's Slack ids from there."""
    timezone: ZoneInfo
    start: time
    end: time
    brief: time
    sweep_minutes: int
    cap_percent: float
    sources: tuple[str, ...]
    country: str | None
    ics: str | None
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
    country, ics = _holidays(effective["holidays"])
    _slack(effective["slack"])
    return Settings(timezone, start, end, _clock("brief", effective["brief"]), sweep, cap,
                    _sources(effective["sources"]), country, ics, effective)


def _sources(value: object) -> tuple[str, ...]:
    if (not isinstance(value, list) or not all(isinstance(s, str) for s in value)
            or len(set(value)) != len(value) or set(value) - set(AGENT_SOURCES)):
        raise Refusal(f"sources lists the sources sweeps read, each once, from {', '.join(AGENT_SOURCES)}; "
                      "the devbox's sessions and goals are always read")
    return tuple(value)


def _slack(value: object) -> None:
    if (not isinstance(value, dict) or set(value) - SLACK_KEYS
            or not all(isinstance(v, str) and v.strip() for v in value.values())):
        raise Refusal('slack holds the user\'s ids, as /assist setup finds them: {"userId": "U…", "selfDm": "D…"}')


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
