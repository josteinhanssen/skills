#!/usr/bin/env python3
"""Tests for usage.py: python3 usage_test.py

Each test points usage.py at a fake `claude` of its own (`DELIVER_CLAUDE`) and a usage file of its own
(`DELIVER_USAGE_FILE`). The fake prints the stream a real `claude -p --output-format stream-json`
prints, and writes the environment and arguments it was given next to it.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

USAGE = Path(__file__).resolve().parent / "usage.py"
RESETS = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=3)

FAKE = """#!/usr/bin/env python3
import json, os, sys
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls.jsonl"), "a") as log:
    log.write(json.dumps({"argv": sys.argv[1:], "env": dict(os.environ), "stdin": sys.stdin.read()}) + "\\n")
for line in json.loads(%r):
    print(json.dumps(line))
sys.exit(%d)
"""


def event(utilization: float, status: str = "allowed", resets: datetime = RESETS) -> dict:
    epoch = int(resets.timestamp())
    return {"type": "rate_limit_event", "rate_limit_info": {
        "status": status, "resetsAt": epoch, "rateLimitType": "seven_day",
        "unifiedWindows": {"seven_day": {"utilization": utilization, "resetsAt": epoch, "status": status}}}}


RESULT = {"type": "result", "subtype": "success", "is_error": False, "result": "ok"}


class UsageTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.file = self.root / "cache" / "usage.json"
        self.calls = self.root / "calls.jsonl"

    def tearDown(self):
        self.tmp.cleanup()

    def fake(self, lines: list[dict], code: int = 0) -> None:
        path = self.root / "claude"
        path.write_text(FAKE % (json.dumps(lines), code))
        path.chmod(0o755)

    def run_usage(self, *args: str, extra_env: dict | None = None) -> subprocess.CompletedProcess:
        env = dict(os.environ, DELIVER_CLAUDE=str(self.root / "claude"), DELIVER_USAGE_FILE=str(self.file),
                   CLAUDE_CODE_SESSION_ID="the-session", CLAUDE_CODE_OAUTH_TOKEN="the-session-token")
        env.update(extra_env or {})
        return subprocess.run([sys.executable, str(USAGE), *args], env=env, capture_output=True, text=True, timeout=30)

    def call_count(self) -> int:
        return len(self.calls.read_text().splitlines()) if self.calls.exists() else 0

    def save(self, weekly: float, read_minutes_ago: float, resets: datetime = RESETS) -> None:
        self.file.parent.mkdir(parents=True, exist_ok=True)
        read_at = datetime.now(timezone.utc) - timedelta(minutes=read_minutes_ago)
        self.file.write_text(json.dumps({"weekly": weekly, "resetsAt": resets.isoformat(), "status": "allowed",
                                         "windows": {}, "readAt": read_at.isoformat(timespec="seconds")}))

    def test_reads_the_weekly_window_and_saves_it(self):
        self.fake([{"type": "system", "subtype": "init"}, event(0.34), RESULT])
        result = self.run_usage("--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        reading = json.loads(result.stdout)
        self.assertEqual(reading["weekly"], 34.0)
        self.assertEqual(reading["resetsAt"], RESETS.isoformat())
        self.assertFalse(reading["stale"])
        self.assertEqual(json.loads(self.file.read_text())["weekly"], 34.0)

    def test_asks_claude_without_the_sessions_environment_tools_or_servers(self):
        self.fake([event(0.1), RESULT])
        self.run_usage()
        call = json.loads(self.calls.read_text().splitlines()[0])
        self.assertNotIn("CLAUDE_CODE_SESSION_ID", call["env"])
        self.assertNotIn("CLAUDE_CODE_OAUTH_TOKEN", call["env"])
        self.assertEqual(call["env"].get("HOME"), os.environ.get("HOME"))
        for flag in ("-p", "--no-session-persistence", "--strict-mcp-config"):
            self.assertIn(flag, call["argv"])
        self.assertEqual(call["argv"][call["argv"].index("--tools") + 1], "")
        self.assertEqual(call["argv"][call["argv"].index("--model") + 1], "haiku")

    def test_prints_the_percent_and_says_when_a_window_is_at_its_limit(self):
        self.fake([event(1.0, status="rejected"), {"type": "result", "is_error": True, "result": "limit reached"}], code=1)
        result = self.run_usage()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("100% of the weekly limit used", result.stdout)
        self.assertIn("at its limit", result.stdout)

    def test_a_young_saved_reading_is_reused_without_asking(self):
        self.save(20, read_minutes_ago=2)
        self.fake([event(0.5), RESULT])
        result = self.run_usage("--json")
        self.assertEqual(json.loads(result.stdout)["weekly"], 20)
        self.assertEqual(self.call_count(), 0)

    def test_max_age_zero_always_asks(self):
        self.save(20, read_minutes_ago=0)
        self.fake([event(0.5), RESULT])
        result = self.run_usage("--json", "--max-age", "0")
        self.assertEqual(json.loads(result.stdout)["weekly"], 50.0)
        self.assertEqual(self.call_count(), 1)

    def test_a_reading_under_two_hours_old_stands_in_when_claude_gives_none(self):
        self.save(41, read_minutes_ago=90)
        self.fake([{"type": "result", "is_error": True, "result": "Invalid API key"}], code=1)
        result = self.run_usage("--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        reading = json.loads(result.stdout)
        self.assertEqual(reading["weekly"], 41)
        self.assertTrue(reading["stale"])
        self.assertIn("Invalid API key", reading["error"])
        self.assertIn("no newer reading", self.run_usage().stdout)

    def test_no_reading_after_two_hours_exits_4(self):
        self.save(41, read_minutes_ago=121)
        self.fake([], code=1)
        result = self.run_usage()
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn("no usage reading since", result.stdout)

    def test_no_reading_ever_exits_4(self):
        result = self.run_usage("--json", extra_env={"DELIVER_CLAUDE": str(self.root / "missing")})
        self.assertEqual(result.returncode, 4)
        self.assertIn("couldn't be started", json.loads(result.stdout)["error"])

    def test_a_reading_from_before_its_reset_is_never_used(self):
        self.save(95, read_minutes_ago=1, resets=datetime.now(timezone.utc) - timedelta(minutes=5))
        self.fake([], code=1)
        self.assertEqual(self.run_usage().returncode, 4)

    def test_a_hung_claude_gives_up_in_time_and_falls_back(self):
        path = self.root / "claude"
        path.write_text("#!/bin/sh\nsleep 30\n")
        path.chmod(0o755)
        self.save(30, read_minutes_ago=60)
        result = self.run_usage("--json", extra_env={"DELIVER_USAGE_TIMEOUT": "1"})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        reading = json.loads(result.stdout)
        self.assertTrue(reading["stale"])
        self.assertIn("no answer within 1 s", reading["error"])

    def test_names_the_five_hour_window_at_its_limit(self):
        hit = event(0.2)
        hit["rate_limit_info"]["unifiedWindows"]["five_hour"] = {"utilization": 1.0, "resetsAt": int(RESETS.timestamp()),
                                                                 "status": "rejected"}
        self.fake([hit, RESULT])
        result = self.run_usage()
        self.assertIn("20% of the weekly limit used", result.stdout)
        self.assertIn("at its limit: five_hour", result.stdout)

    def test_a_limit_named_only_at_the_top_counts(self):
        hit = event(0.2)
        hit["rate_limit_info"].update(status="rejected", rateLimitType="five_hour")
        self.fake([hit, RESULT])
        self.assertEqual(json.loads(self.run_usage("--json").stdout)["limited"], ["five_hour"])

    def test_a_window_it_cant_read_is_skipped(self):
        odd = event(0.34)
        odd["rate_limit_info"]["unifiedWindows"]["opus"] = {"utilization": "n/a", "status": "allowed"}
        self.fake([odd, RESULT])
        result = self.run_usage("--json")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        reading = json.loads(result.stdout)
        self.assertEqual(sorted(reading["windows"]), ["seven_day"])
        self.assertGreaterEqual(reading["ageMinutes"], 0)

    def test_an_answer_with_no_weekly_window_is_no_reading(self):
        self.fake([{"type": "rate_limit_event", "rate_limit_info": {"status": "allowed", "unifiedWindows": {}}}, RESULT])
        result = self.run_usage()
        self.assertEqual(result.returncode, 4)
        self.assertIn("no weekly window", result.stdout)


if __name__ == "__main__":
    unittest.main()
