#!/usr/bin/env python3
"""Read the account's weekly plan usage from this machine's own `claude`.

Usage:
  usage.py [--json] [--max-age <minutes>]

A session the desktop app runs over SSH could read plan usage with the app's `get_usage` tool, but
that is a Mac-bound tool (CONTEXT.md): it answers only while the app on the user's Mac does, and a
goal session that asked for it at night waited until morning. This script asks the machine's
`claude` instead: a one-line `claude -p` on Haiku, with no tools, no MCP servers and none of the
session's environment, so it signs in as `claude` does in a login shell. Its output stream carries a
`rate_limit_event` with the weekly window's utilization and reset time. The reply itself is unused.

Every reading is saved to `~/.cache/deliver/usage.json` (`DELIVER_USAGE_FILE` sets another file),
which every session on the machine shares. A saved reading younger than --max-age minutes (default
5) is reused without asking `claude`, so goals that read after every ticket don't each pay for a
call; --max-age 0 always asks.

When `claude` gives no reading (signed out, missing, offline, or no weekly window in its answer),
the last saved reading stands in while it is under two hours old, and the output says how old it
is and why there's no new one. After that there is no reading, and the exit is 4: a goal session
starts no new ticket and raises an open question, and a deliver run stops. A saved reading from
before its window reset is never used.

Prints `<percent>% of the weekly limit used, resets <time> (read <age>)`, and names any window at
its limit (status `rejected`, such as `five_hour`) after `at its limit:`. With --json: {"weekly": 34,
"resetsAt": ..., "readAt": ..., "status": "allowed", "limited": [], "windows": {...}, "ageMinutes": 0,
"stale": false}, plus "error" on a stale reading. `claude` is given 60 s (`DELIVER_USAGE_TIMEOUT`),
less than the two minutes a tool call gets. Exit 0 with a reading, 4 without one.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Only what a login shell would give `claude`: none of the desktop app's variables, so it signs in
# with the machine's own login rather than the session's.
KEPT_ENV = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TMPDIR")
STALE_AFTER = timedelta(hours=2)
# Under the 2 minutes a tool call gets, so a hung `claude` still leaves time for the fallback.
TIMEOUT_SECONDS = float(os.environ.get("DELIVER_USAGE_TIMEOUT") or 60)
PROMPT = "Reply with the word ok."
NO_READING_EXIT = 4


def usage_file() -> Path:
    return Path(os.environ.get("DELIVER_USAGE_FILE") or Path.home() / ".cache" / "deliver" / "usage.json")


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).isoformat(timespec="seconds")


def from_epoch(seconds) -> str | None:
    try:
        return stamp(datetime.fromtimestamp(float(seconds), timezone.utc))
    except (TypeError, ValueError, OverflowError):
        return None


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text)


def command(executable: str) -> list[str]:
    return [executable, "-p", "--model", "haiku", "--output-format", "stream-json", "--verbose",
            "--setting-sources", "project", "--strict-mcp-config", "--no-session-persistence", "--tools", ""]


def reading_from(event: dict, read_at: datetime) -> dict | None:
    """The reading in a `rate_limit_event`'s `rate_limit_info`, or None when it has no weekly window."""
    windows = {}
    for name, window in (event.get("unifiedWindows") or {}).items():
        try:
            percent = round(float(window["utilization"]) * 100, 1)
        except (TypeError, KeyError, ValueError):
            continue
        windows[name] = {"percent": percent, "resetsAt": from_epoch(window.get("resetsAt")), "status": window.get("status")}
    weekly = windows.get("seven_day")
    if not weekly or not weekly["resetsAt"]:
        return None
    limited = sorted(name for name, window in windows.items() if window["status"] == "rejected")
    if event.get("status") == "rejected" and event.get("rateLimitType") and event["rateLimitType"] not in limited:
        limited.append(str(event["rateLimitType"]))
    return {"weekly": weekly["percent"], "resetsAt": weekly["resetsAt"], "status": weekly["status"],
            "limited": limited, "windows": windows, "readAt": stamp(read_at)}


def ask_claude() -> tuple[dict | None, str]:
    """A fresh reading from `claude -p`, or None and why there is none."""
    executable = os.environ.get("DELIVER_CLAUDE") or shutil.which("claude")
    if not executable:
        return None, "this machine has no `claude` to read usage with"
    env = {key: os.environ[key] for key in KEPT_ENV if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="deliver-usage-") as folder:
        try:
            done = subprocess.run(command(executable), input=PROMPT, capture_output=True, text=True, cwd=folder,
                                  env=env, timeout=TIMEOUT_SECONDS)
        except subprocess.TimeoutExpired:
            return None, f"`claude` gave no answer within {TIMEOUT_SECONDS:g} s"
        except OSError as error:
            return None, f"`claude` couldn't be started ({error})"
    event, failure = None, None
    for line in done.stdout.splitlines():
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(entry, dict):
            continue
        if entry.get("type") == "rate_limit_event":
            event = entry.get("rate_limit_info") or {}
        elif entry.get("type") == "result" and entry.get("is_error"):
            failure = str(entry.get("result") or entry.get("subtype") or "an error")
    if event is not None:
        reading = reading_from(event, now_utc())
        if reading:
            return reading, ""
        return None, "`claude` reported no weekly window"
    if failure:
        return None, f"`claude` ended with {failure}"
    tail = (done.stderr or "").strip().splitlines()
    return None, f"`claude` exited {done.returncode} without a reading" + (f": {tail[-1]}" if tail else "")


def load_saved() -> dict | None:
    try:
        saved = json.loads(usage_file().read_text(encoding="utf-8"))
        parse(saved["readAt"]), parse(saved["resetsAt"]), float(saved["weekly"])
        return saved
    except (OSError, ValueError, KeyError, TypeError):
        return None


def save(reading: dict) -> None:
    path = usage_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, prefix=".usage-", delete=False) as handle:
        json.dump(reading, handle, indent=1)
    os.replace(handle.name, path)


def age_of(reading: dict, now: datetime) -> timedelta:
    return now - parse(reading["readAt"])


def usable(reading: dict | None, now: datetime, within: timedelta) -> bool:
    """A saved reading still describes the current window and is younger than `within`."""
    return bool(reading) and parse(reading["resetsAt"]) > now and age_of(reading, now) <= within


def ago(delta: timedelta) -> str:
    minutes = int(delta.total_seconds() // 60)
    if minutes < 1:
        return "just now"
    if minutes < 120:
        return f"{minutes} min ago"
    return f"{minutes // 60} h ago"


def local(text: str) -> str:
    return parse(text).astimezone().strftime("%Y-%m-%d %H:%M %Z").strip()


def read(max_age: timedelta, now: datetime) -> tuple[dict | None, str]:
    """The reading to use and, for a stale one or none, why `claude` gave no new one."""
    saved = load_saved()
    if usable(saved, now, max_age):
        return saved, ""
    fresh, why = ask_claude()
    if fresh:
        save(fresh)
        return fresh, ""
    if usable(saved, now, STALE_AFTER):
        return saved, why
    return None, why


def main() -> None:
    parser = argparse.ArgumentParser(description="Read the account's weekly plan usage from this machine's own claude.")
    parser.add_argument("--json", action="store_true", help="print the reading as JSON")
    parser.add_argument("--max-age", type=float, default=5, help="reuse a saved reading younger than this many minutes")
    args = parser.parse_args()
    now = now_utc()
    reading, why = read(timedelta(minutes=max(args.max_age, 0)), now)
    if not reading:
        saved = load_saved()
        since = f" since {local(saved['readAt'])}" if saved else ""
        message = f"no usage reading{since}: {why}"
        print(json.dumps({"error": message}) if args.json else message)
        sys.exit(NO_READING_EXIT)
    age = max(age_of(reading, now_utc()), timedelta(0))
    out = dict(reading, ageMinutes=int(age.total_seconds() // 60), stale=bool(why))
    if why:
        out["error"] = why
    if args.json:
        print(json.dumps(out))
        return
    line = f"{reading['weekly']:g}% of the weekly limit used, resets {local(reading['resetsAt'])} (read {ago(age)})"
    if reading.get("limited"):
        line += f", at its limit: {', '.join(reading['limited'])}"
    if why:
        line += f"; no newer reading: {why}"
    print(line)


if __name__ == "__main__":
    main()
