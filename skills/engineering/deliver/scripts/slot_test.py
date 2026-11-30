#!/usr/bin/env python3
"""Tests for slot.py and run-quiet.sh: python3 slot_test.py

Each test runs slot.py as other agents would, with jobs that sleep for about a second and use no
memory to speak of, in a slot directory of its own. It never touches the machine's real slots.
"""
from __future__ import annotations

import importlib.util
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SLOT = HERE / "slot.py"
RUN_QUIET = HERE / "run-quiet.sh"

spec = importlib.util.spec_from_file_location("slot", SLOT)
slot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(slot)

JOB = "import sys, time; log, name, seconds = sys.argv[1:]; " \
      "open(log, 'a').write(f'start {name} {time.time()}\\n'); time.sleep(float(seconds)); " \
      "open(log, 'a').write(f'end {name} {time.time()}\\n')"


class SlotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.log = self.dir / "jobs.log"
        self.env = dict(os.environ, DELIVER_SLOT_DIR=str(self.dir / "slots"), DELIVER_SLOTS="2")
        self.env.pop("DELIVER_SLOT_HELD", None)

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, name: str, seconds: float, *options: str) -> subprocess.Popen:
        command = [sys.executable, str(SLOT), *options, "--label", name, "--",
                   sys.executable, "-c", JOB, str(self.log), name, str(seconds)]
        return subprocess.Popen(command, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

    def finish(self, job: subprocess.Popen) -> str:
        """Wait for a job started with start(), check it passed, and return its stderr."""
        _, err = job.communicate(timeout=30)
        self.assertEqual(job.returncode, 0, err)
        return err

    def spans(self) -> dict[str, tuple[float, float]]:
        events: dict[str, dict[str, float]] = {}
        for line in self.log.read_text().splitlines():
            kind, name, at = line.split()
            events.setdefault(name, {})[kind] = float(at)
        return {name: (e["start"], e["end"]) for name, e in events.items()}

    def test_count_follows_installed_memory(self):
        cases = {16: 1, 24: 2, 30: 3, 36: 4, 46: 6, 48: 7}
        original = slot.installed_bytes
        saved = os.environ.pop("DELIVER_SLOTS", None)
        try:
            for gib, expected in cases.items():
                slot.installed_bytes = lambda gib=gib: gib * slot.GIB
                self.assertEqual(slot.slot_count()[0], expected, f"{gib} GiB")
        finally:
            slot.installed_bytes = original
            if saved is not None:
                os.environ["DELIVER_SLOTS"] = saved

    def test_reads_this_machines_memory(self):
        self.assertGreater(slot.installed_bytes(), slot.GIB)

    def test_never_more_jobs_than_slots(self):
        jobs = [self.start(f"job{n}", 0.8) for n in range(5)]
        for job in jobs:
            self.finish(job)
        spans = sorted(self.spans().values())
        self.assertEqual(len(spans), 5)
        most = max(sum(1 for start, end in spans if start <= at < end) for at, _ in spans)
        self.assertEqual(most, 2)

    def test_a_job_needing_every_slot_is_not_overtaken(self):
        first = self.start("first", 1.0)
        time.sleep(0.4)
        big = self.start("big", 0.3, "--slots", "2")
        time.sleep(0.4)
        small = self.start("small", 0.3)
        self.finish(first)
        big_err = self.finish(big)
        self.finish(small)
        spans = self.spans()
        self.assertGreaterEqual(spans["big"][0], spans["first"][1])
        self.assertGreaterEqual(spans["small"][0], spans["big"][0])
        self.assertIn("big waits for 2 of 2 slots", big_err)

    def test_a_command_that_grew_before_takes_more_slots(self):
        command = [sys.executable, "-c", JOB, str(self.log), "grown", "0.3"]
        slots = self.dir / "slots"
        slots.mkdir()
        earlier = ["2026-11-30T10:00:00", "grown", "1", "0", "60", "9000", "0", "/tmp", slot.shlex.join(command)]
        (slots / "runs.log").write_text("\t".join(earlier) + "\n")
        first = self.start("first", 1.0)
        time.sleep(0.4)
        grown = subprocess.Popen([sys.executable, str(SLOT), "--label", "grown", "--", *command], env=self.env,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        err = self.finish(grown)
        self.finish(first)
        self.assertIn("grown takes 2 slots, not 1: its last runs peaked at 8.8 GiB", err)
        self.assertGreaterEqual(self.spans()["grown"][0], self.spans()["first"][1])

    def test_slots_are_capped_at_the_count(self):
        result = subprocess.run([sys.executable, str(SLOT), "--slots", "9", "--", "true"], env=self.env, timeout=30)
        self.assertEqual(result.returncode, 0)

    def test_a_nested_call_takes_no_second_slot(self):
        env = dict(self.env, DELIVER_SLOTS="1")
        inner = [sys.executable, str(SLOT), "--", "true"]
        result = subprocess.run([sys.executable, str(SLOT), "--wait", "0.1", "--", *inner], env=env, timeout=30)
        self.assertEqual(result.returncode, 0)

    def test_gives_up_after_the_wait(self):
        env = dict(self.env, DELIVER_SLOTS="1")
        self.env = env
        holder = self.start("holder", 3.0)
        time.sleep(0.5)
        result = subprocess.run([sys.executable, str(SLOT), "--wait", "0.02", "--label", "late", "--", "true"],
                                env=env, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, slot.EX_TEMPFAIL)
        self.assertIn("no slot came free for late", result.stderr)
        self.assertIn("holder", result.stderr)
        self.finish(holder)

    def test_a_killed_holder_frees_its_slot(self):
        env = dict(self.env, DELIVER_SLOTS="1")
        self.env = env
        holder = self.start("holder", 2.0)
        time.sleep(0.5)
        holder.send_signal(signal.SIGKILL)
        holder.communicate(timeout=30)
        began = time.time()
        result = subprocess.run([sys.executable, str(SLOT), "--wait", "0.05", "--", "true"], env=env, timeout=30)
        self.assertEqual(result.returncode, 0)
        self.assertLess(time.time() - began, 2.0)

    def test_passes_on_the_exit_status(self):
        result = subprocess.run([sys.executable, str(SLOT), "--", "sh", "-c", "exit 3"], env=self.env, timeout=30)
        self.assertEqual(result.returncode, 3)
        result = subprocess.run([sys.executable, str(SLOT), "--", "sh", "-c", "kill -TERM $$"], env=self.env, timeout=30)
        self.assertEqual(result.returncode, 128 + signal.SIGTERM)
        result = subprocess.run([sys.executable, str(SLOT), "--", "no-such-command-here"], env=self.env,
                                capture_output=True, timeout=30)
        self.assertEqual(result.returncode, slot.EX_NOTFOUND)

    def test_status_shows_holders_and_the_log(self):
        holder = self.start("holder", 1.5)
        time.sleep(0.5)
        status = subprocess.run([sys.executable, str(SLOT), "status"], env=self.env, capture_output=True,
                                text=True, timeout=30).stdout
        self.assertIn("2 slots, from DELIVER_SLOTS", status)
        self.assertIn("holder (1 slot", status)
        self.assertIn("free", status)
        self.finish(holder)
        status = subprocess.run([sys.executable, str(SLOT), "status"], env=self.env, capture_output=True,
                                text=True, timeout=30).stdout
        self.assertIn("\tholder\t1\t", status)

    def test_run_quiet_takes_a_slot(self):
        env = dict(self.env, DELIVER_SLOTS="1")
        self.env = env
        holder = self.start("holder", 1.5)
        time.sleep(0.5)
        result = subprocess.run([str(RUN_QUIET), "--slots", "1", "quiet", "echo", "hello"], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("PASS quiet"))
        self.assertIn("slot: quiet waits for 1 of 1 slots; held by holder", result.stdout)
        self.finish(holder)
        result = subprocess.run([str(RUN_QUIET), "--slots", "0", "light", "sh", "-c", "exit 4"], env=env,
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 4)
        self.assertIn("FAIL light (exit 4", result.stderr)


    def test_merge_ticket_gives_each_check_its_own_slots(self):
        repo = self.dir / "repo"
        remote = self.dir / "remote.git"
        subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
        subprocess.run(["git", "clone", "-q", str(remote), str(repo)], check=True, capture_output=True)

        def git(*args):
            subprocess.run(["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                           check=True, capture_output=True)

        for name, branch in (("base", None), ("ticket", "ticket"), ("moved", None)):
            if branch:
                git("checkout", "-q", "-b", branch)
            (repo / f"{name}.txt").write_text(name)
            git("add", f"{name}.txt")
            git("commit", "-qm", name)
            if name == "base":
                git("branch", "-M", "batch")
            if branch:
                git("checkout", "-q", "batch")
        git("push", "-q", "origin", "batch")
        env = dict(self.env, DELIVER_SLOTS="3")
        result = subprocess.run(["bash", str(HERE / "merge-ticket.sh"), "--scratch", str(repo), "--ticket-branch", "ticket",
                                 "--ticket", "T-1", "--title", "test", "--slots", "2", "--check", "true unit",
                                 "--slots", "1", "--check", "true typecheck", "--check", "true other"],
                                env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("merged T-1", result.stdout)
        runs = [line.split("\t") for line in (self.dir / "slots" / "runs.log").read_text().splitlines()]
        self.assertEqual([(run[1], run[2]) for run in runs], [("true unit", "2"), ("true typecheck", "1"), ("true other", "1")])


if __name__ == "__main__":
    unittest.main(verbosity=2)
