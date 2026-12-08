"""What the assistant spends, as a share of the account's weekly usage limit.

Plan usage is reported for the whole account only, in whole percent. The assistant's part is estimated from the
transcripts Claude Code keeps on this machine in ASSIST_PROJECTS_DIR (default ~/.claude/projects): each response's
tokens, priced at the API's rates for its model, give a cost. At each morning brief the session records the account's
weekly usage. The machine's cost between two records, over the points usage rose between them, is what one percent
costs; the assistant's cost today over that is its share. Its sweep readers run as sessions of their own (reader.py),
so the agenda keeps their ids and their transcripts count as the assistant's. Usage on other machines makes a percent
look cheaper, so the estimate errs high, which is the safe side for a cap.
"""
from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, tzinfo
from pathlib import Path

from errors import Refusal
from times import iso, parse_moment

MIN_RISE = 2  # points of weekly usage between two records before they price a percent
SAME_WEEK = timedelta(hours=1)  # two reset times this close are the same usage week
READERS_KEPT = timedelta(days=3)  # the brief asks for yesterday's spend, the oldest any caller wants
READER_RUNS = timedelta(minutes=10)  # longer than reader.py lets a reader run


@dataclass(frozen=True)
class Price:
    """US dollars per million tokens."""
    input: float
    output: float
    cache_read: float


PRICES = {"fable": Price(8.0, 40.0, 0.20), "opus": Price(4.0, 20.0, 0.20), "sonnet": Price(2.0, 10.0, 0.10),
          "haiku": Price(0.10, 0.50, 0.01)}
CACHE_WRITE = {"ephemeral_5m_input_tokens": 1.25, "ephemeral_1h_input_tokens": 2.0}  # times the input price


def projects_dir() -> Path:
    return Path(os.environ.get("ASSIST_PROJECTS_DIR") or Path.home() / ".claude" / "projects")


def response_cost(model: str, usage: dict) -> float:
    price = next((p for family, p in PRICES.items() if family in model), PRICES["opus"])
    tokens = {key: usage.get(key) or 0 for key in
              ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens")}
    split = usage.get("cache_creation") or {"ephemeral_5m_input_tokens": tokens["cache_creation_input_tokens"]}
    writes = sum((split.get(key) or 0) * factor for key, factor in CACHE_WRITE.items())
    return (tokens["input_tokens"] * price.input + tokens["output_tokens"] * price.output
            + tokens["cache_read_input_tokens"] * price.cache_read + writes * price.input) / 1_000_000


def cost(files: list[Path], start: datetime, end: datetime) -> float:
    """What the responses in these transcripts between `start` and `end` cost.

    Claude Code writes a line per content block, each with the whole response's usage, and a resumed or forked session
    copies earlier responses into its own transcript, so a response counts once by its message and request ids. A
    malformed line is skipped.
    """
    responses: dict[object, float] = {}
    for file in files:
        try:
            lines = file.open(encoding="utf-8", errors="replace")
        except OSError:
            continue
        with lines:
            for n, line in enumerate(lines):
                if '"usage"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                    message = entry["message"]
                    at = datetime.fromisoformat(entry["timestamp"])
                    if at.tzinfo is None or not start <= at < end:
                        continue
                    price = response_cost(str(message.get("model") or ""), message["usage"])
                    ids = (message.get("id"), entry.get("requestId"))
                    if not math.isfinite(price) or not all(i is None or isinstance(i, str) for i in ids):
                        continue
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
                responses[ids if any(ids) else (str(file), n)] = price
    return sum(responses.values())


def sessions_files(sessions: set[str]) -> list[Path]:
    """These sessions' transcripts and their agents' transcripts, found in one pass over the projects."""
    projects = projects_dir()
    return sorted([*(f for f in projects.glob("*/*.jsonl") if f.stem in sessions),
                   *(f for f in projects.glob("*/*/subagents/*.jsonl") if f.parent.parent.name in sessions)])


def machine_files(since: datetime) -> list[Path]:
    """Every transcript on the machine written to since `since`."""
    projects = projects_dir()
    found = []
    for file in [*projects.glob("*/*.jsonl"), *projects.glob("*/*/subagents/*.jsonl")]:
        try:
            if file.stat().st_mtime >= since.timestamp():
                found.append(file)
        except OSError:
            continue
    return found


def record(agenda: dict, now: datetime, tz: tzinfo, percent: object, resets: object, session: str | None,
           cap: float) -> dict:
    """Records the account's weekly usage, prices a percent from the last record when it can, and reports the
    assistant's spend yesterday and today."""
    if isinstance(percent, bool) or not isinstance(percent, (int, float)) or not 0 <= percent <= 100:
        raise Refusal("weekly usage is a percent from 0 to 100")
    resets_at = parse_moment(resets, tz)
    usage = agenda["usage"]
    last = usage.get("last")
    if last and _same_week(parse_moment(last["resetsAt"], tz), resets_at) and percent - last["percent"] >= MIN_RISE:
        since = parse_moment(last["at"], tz)
        spent = cost(machine_files(since), since, now)
        if spent > 0:
            usage.update(usdPerPercent=round(spent / (percent - last["percent"]), 4), pricedAt=iso(now))
    usage["last"] = {"at": iso(now), "percent": percent, "resetsAt": iso(resets_at)}
    today = _midnight(now.date(), tz)
    return {"weeklyPercent": percent, "usdPerPercent": usage.get("usdPerPercent"), "capPercent": cap,
            "assistant": {"yesterday": share(agenda, session, today - timedelta(days=1), today),
                          "today": share(agenda, session, today, now)}}


def reader_started(agenda: dict, now: datetime, session: str) -> None:
    """Records a sweep reader's session, which runs apart from the assistant's, so the assistant's spend counts it.
    Readers older than the oldest spend asked for are let go."""
    readers = [r for r in agenda["usage"].get("readers", []) if now - parse_moment(r["at"], now.tzinfo) < READERS_KEPT]
    agenda["usage"]["readers"] = [*readers, {"session": session, "at": iso(now)}]


def share(agenda: dict, session: str | None, start: datetime, end: datetime) -> dict:
    """The assistant's cost between two moments, with its sweep readers' that ran then, and the percent of the weekly
    limit it comes to once priced."""
    readers = {r["session"] for r in agenda["usage"].get("readers", [])
               if start - READER_RUNS < parse_moment(r["at"], start.tzinfo) < end}
    usd = cost(sessions_files({session, *readers} - {None}), start, end)
    price = agenda["usage"].get("usdPerPercent")
    return {"usd": round(usd, 4), "percent": round(usd / price, 2) if price else None}


def record_today(agenda: dict, now: datetime, tz: tzinfo, session: str | None) -> float | None:
    """The percent of the weekly limit the assistant spent today, recorded in the agenda for the pane, or None until a
    percent is priced; until then the transcripts aren't read."""
    if not agenda["usage"].get("usdPerPercent"):
        return None
    percent = share(agenda, session, _midnight(now.date(), tz), now)["percent"]
    if percent is not None:
        agenda["usage"]["today"] = {"at": iso(now), "percent": percent}
    return percent


def recorded_today(agenda: dict, now: datetime, tz: tzinfo, cap: float) -> dict:
    """What the last beat found the assistant spent today, as the pane draws it beside the cap. A record from an
    earlier day says nothing of today."""
    found = agenda["usage"].get("today") or {}
    if not found or parse_moment(found["at"], tz).date() != now.date():
        found = {}
    return {"percent": found.get("percent"), "cap": cap, "at": found.get("at")}


def _same_week(a: datetime, b: datetime) -> bool:
    return abs(a - b) < SAME_WEEK


def _midnight(day: date, tz: tzinfo) -> datetime:
    return datetime.combine(day, time(), tzinfo=tz)
