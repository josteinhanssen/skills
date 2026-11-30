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


if __name__ == "__main__":
    unittest.main(verbosity=2)
