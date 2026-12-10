#!/usr/bin/env python3
"""Tests for goal.py's machine-wide ticket count: python3 goal_test.py

Two workspaces of the test's own, each with goals written as files, and a slot directory of its own.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

GOAL = Path(__file__).resolve().parent / "goal.py"


class CapacityTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.here, self.there = root / "here", root / "there"
        self.env = dict(os.environ, DELIVER_SLOT_DIR=str(root / "slots"), DELIVER_SLOTS="3",
                        CLAUDE_CODE_SESSION_ID="session-there")
        self.goal(self.here, "mine", "active", {"T-1": "building", "T-2": "merged"})
        self.goal(self.there, "theirs", "active", {"T-3": "building"})
        self.goal(self.there, "finished", "done", {"T-4": "building"})
        self.goal(self.there, "resting", "paused", {"T-6": "building"})
        self.goal(self.here, "asking", "active", {"T-7": "building", "T-8": "building", "T-9": "building"},
                  parked={"T-7": "Q1"}, batches={"b": {"parkedOn": "Q2"}}, in_batch={"T-8": "b", "T-9": "c"})

    def tearDown(self):
        self.tmp.cleanup()

    def goal(self, workspace: Path, slug: str, phase: str, tickets: dict[str, str], parked: dict | None = None,
             batches: dict | None = None, in_batch: dict | None = None) -> None:
        path = workspace / ".deliver" / "goals" / slug / "goal.json"
        path.parent.mkdir(parents=True)
        records = {t: {"state": s} for t, s in tickets.items()}
        for ticket, question in (parked or {}).items():
            records[ticket]["parkedOn"] = question
        for ticket, batch in (in_batch or {}).items():
            records[ticket]["batch"] = batch
        path.write_text(json.dumps({"phase": phase, "owner": "session-there", "tickets": records,
                                    "batches": batches or {}}))

    def goal_py(self, workspace: Path, *args: str, slots: str = "3") -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GOAL), *args], cwd=workspace, env=dict(self.env, DELIVER_SLOTS=slots),
                              capture_output=True, text=True, timeout=30)

    def test_counts_only_this_workspace_until_another_has_written(self):
        result = self.goal_py(self.here, "capacity")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("2 tickets building across 2 goals on this machine, 3 slots: 1 more may start", result.stdout)
        self.assertIn("T-9 (asking,", result.stdout)
        self.assertNotIn("T-7", result.stdout)
        self.assertNotIn("T-8", result.stdout)

    def test_a_write_in_another_workspace_makes_its_goals_count(self):
        self.assertEqual(self.goal_py(self.there, "--slug", "theirs", "ticket", "T-5", "set", "state=queued").returncode, 0)
        result = self.goal_py(self.here, "capacity")
        self.assertEqual(result.returncode, 3, result.stderr)
        self.assertIn("3 tickets building across 3 goals on this machine, 3 slots: start none until one is merged",
                      result.stdout)
        self.assertIn("T-3 (theirs,", result.stdout)
        self.assertNotIn("T-4", result.stdout)
        self.assertNotIn("T-6", result.stdout)

    def test_exit_3_when_the_machine_is_full(self):
        self.goal_py(self.there, "--slug", "theirs", "ticket", "T-5", "set", "state=queued")
        result = self.goal_py(self.here, "capacity", slots="3")
        self.assertEqual(result.returncode, 3)
        self.assertIn("start none until one is merged", result.stdout)


class CapTest(unittest.TestCase):
    """`goal.py cap` reading usage itself, through a stand-in for deliver's usage.py (`PURSUE_USAGE`)."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.workspace = root / "workspace"
        (self.workspace / "docs" / "agents").mkdir(parents=True)
        (self.workspace / "docs" / "agents" / "delivery-profile.md").write_text("# Profile\n")
        self.usage = root / "usage.py"
        self.env = dict(os.environ, CLAUDE_CODE_SESSION_ID="the-session", PURSUE_USAGE=str(self.usage),
                        DELIVER_SLOT_DIR=str(root / "slots"), TZ="Europe/Oslo")
        result = self.goal_py("init", "--slug", "g", "--statement", "ship it", "--environment", "dev", "--pace", "20",
                              "--working-days", "1-7")
        self.assertEqual(result.returncode, 0, result.stderr)

    def tearDown(self):
        self.tmp.cleanup()

    def goal_py(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(GOAL), *args], cwd=self.workspace, env=self.env,
                              capture_output=True, text=True, timeout=30)

    def usage_prints(self, reading: dict, code: int = 0) -> None:
        self.usage.write_text(f"import sys\nprint({json.dumps(json.dumps(reading))})\nsys.exit({code})\n")

    def pace(self) -> dict:
        return json.loads((self.workspace / ".deliver" / "goals" / "g" / "goal.json").read_text())["pace"]

    def test_reads_usage_itself_and_records_the_readings_own_time(self):
        self.usage_prints({"weekly": 4, "resetsAt": "2026-12-16T00:00:00+00:00", "readAt": "2026-12-10T13:00:00+00:00",
                           "stale": False})
        result = self.goal_py("cap", "--now", "2026-12-10T14:00:00+01:00")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("4% used, today's cap 40% (2 working days x 20%)", result.stdout)
        self.assertEqual(self.pace()["lastReading"], 4)
        self.assertEqual(self.pace()["readAt"][:16], "2026-12-10T14:00")  # 13:00 UTC in the machine's zone
        self.assertEqual(self.pace()["resetsAt"], "2026-12-16T00:00:00+00:00")

    def test_says_when_the_reading_is_an_old_one(self):
        self.usage_prints({"weekly": 4, "resetsAt": "2026-12-16T00:00:00+00:00", "readAt": "2026-12-10T12:00:00+00:00",
                           "stale": True, "ageMinutes": 80, "error": "`claude` exited 1 without a reading"})
        result = self.goal_py("cap", "--now", "2026-12-10T14:20:00+01:00")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("a reading from 80 min ago: `claude` exited 1", result.stdout)

    def test_no_reading_exits_4_and_says_to_wait_and_ask(self):
        self.usage_prints({"error": "no usage reading since 2026-12-10 11:00 CET: `claude` exited 1"}, code=4)
        result = self.goal_py("cap", "--now", "2026-12-10T14:00:00+01:00")
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn("no usage reading since", result.stdout)
        self.assertIn("goal.py wait --cap --until 2026-12-10T14:30", result.stdout)
        self.assertIn("--reason 'no usage reading'", result.stdout)
        self.assertNotIn("lastReading", self.pace())

    def test_an_old_reading_at_the_cap_still_stops_new_tickets(self):
        self.usage_prints({"weekly": 45, "resetsAt": "2026-12-16T00:00:00+00:00", "readAt": "2026-12-10T12:00:00+00:00",
                           "stale": True, "ageMinutes": 80, "error": "`claude` gave no answer within 60 s"})
        result = self.goal_py("cap", "--now", "2026-12-10T14:20:00+01:00")
        self.assertEqual(result.returncode, 3, result.stdout + result.stderr)
        self.assertIn("at the cap: 45% used (a reading from 80 min ago", result.stdout)

    def test_no_reading_keeps_a_longer_wait_that_is_running(self):
        self.assertEqual(self.goal_py("wait", "--cap", "--until", "2026-12-11T07:00:00+01:00", "--reason", "daily cap").returncode, 0)
        self.usage_prints({"error": "no usage reading: `claude` exited 1"}, code=4)
        result = self.goal_py("cap", "--now", "2026-12-10T23:00:00+01:00")
        self.assertEqual(result.returncode, 4, result.stdout + result.stderr)
        self.assertIn("keep the wait until 2026-12-11T07:00", result.stdout)
        self.assertNotIn("goal.py wait --cap --until", result.stdout)

    def test_a_reading_given_by_hand_still_works(self):
        result = self.goal_py("cap", "--weekly", "30", "--resets", "2026-12-16T00:00:00+00:00",
                              "--now", "2026-12-10T14:00:00+01:00")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.pace()["lastReading"], 30)
        self.assertFalse(self.usage.exists())

    def test_weekly_without_resets_is_refused(self):
        self.assertNotEqual(self.goal_py("cap", "--weekly", "90").returncode, 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
