"""What the agenda's tests share: each test runs agenda.py as the session would, against its own state directory,
config file, CLI session files, goal workspaces and transcripts, with the clock fixed through ASSIST_NOW.

"Today" is Wednesday 2026-12-02 in Oslo unless a test says otherwise.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

AGENDA = Path(__file__).resolve().parent / "agenda.py"
TODAY = "2026-12-02T09:00:00+01:00"
DEAD_PID = 99_999_999  # above Linux's highest pid_max, so never a live process
LINK = "https://example.slack.com/archives/C1/p1"
ASSISTANT = "assistant-1"
FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, pathlib, subprocess, sys, time
brief = sys.stdin.read()
folder = pathlib.Path(sys.argv[sys.argv.index("--add-dir") + 1])
(folder / "called.json").write_text(json.dumps({"args": sys.argv[1:], "env": sorted(os.environ), "cwd": os.getcwd(),
                                                "brief": brief}))
"""
READER_SUCCEEDS = """
(folder / "result.json").write_text(json.dumps({"swept": {}, "add": [], "close": []}))
(folder / "candidates.json").write_text(json.dumps({"linear": [], "candidates": [{"ref": "1"}, {"ref": "2"}]}))
print(json.dumps({"type": "result", "is_error": False, "result": "2 candidates;\\nslack ok, linear ok"}))
"""


def at(clock: str, day: str = "2026-12-02", offset: str = "+01:00") -> str:
    return f"{day}T{clock}:00{offset}"


def millis(moment: str) -> int:
    """A moment as the CLI's session files hold it: milliseconds since the epoch."""
    return int(datetime.fromisoformat(moment).timestamp() * 1000)


class AgendaTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.sessions = self.root / "sessions"
        self.sessions.mkdir()
        self.projects = self.root / "projects"
        self.projects.mkdir()
        self.workspaces = self.root / "goal-workspaces"
        self.config = self.root / "config.json"
        self.env = dict(os.environ, ASSIST_STATE_DIR=str(self.root / "state"), ASSIST_CONFIG=str(self.config),
                        ASSIST_SESSIONS_DIR=str(self.sessions), ASSIST_GOAL_WORKSPACES=str(self.workspaces),
                        ASSIST_PROJECTS_DIR=str(self.projects), CLAUDE_CODE_SESSION_ID=ASSISTANT, TZ="Europe/Oslo")

    def tearDown(self):
        self.tmp.cleanup()

    def run_agenda(self, *args: str, now: str = TODAY, session: str | None = None,
                   stdin: str | None = None) -> subprocess.CompletedProcess:
        env = dict(self.env, ASSIST_NOW=now)
        if session:
            env["CLAUDE_CODE_SESSION_ID"] = session
        return subprocess.run([sys.executable, str(AGENDA), *args], env=env, input=stdin,
                              capture_output=True, text=True, timeout=30)

    def ok(self, *args: str, **kw):
        result = self.run_agenda(*args, **kw)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    def refused(self, *args: str, **kw) -> str:
        result = self.run_agenda(*args, **kw)
        self.assertEqual(result.returncode, 2, f"expected a refusal, got {result.returncode}: {result.stdout}")
        self.assertTrue(result.stderr.strip(), "a refusal says why")
        self.assertNotIn("Traceback", result.stderr)
        return result.stderr

    def configure(self, **settings) -> None:
        self.config.write_text(json.dumps(settings))

    def add(self, *args: str, **kw) -> str:
        return self.ok("add", *args, **kw)["id"]

    def from_slack(self, kind: str, title: str, ref: str, **kw) -> str:
        return self.add(kind, title, "--source", "slack", "--ref", ref, "--link", LINK, **kw)

    def apply(self, doc: dict, **kw) -> dict:
        return self.ok("apply", "-", stdin=json.dumps(doc), **kw)

    def section(self, name: str, now: str = TODAY) -> list[str]:
        view = self.ok("view", now=now)
        return [item["title"] for item in next(s for s in view["sections"] if s["name"] == name)["items"]]

    def item(self, item_id: str, now: str = TODAY) -> dict:
        view = self.ok("view", now=now)
        every = [i for s in view["sections"] for i in s["items"]] + view["notes"] + view["links"] + view["snoozed"]
        return next(i for i in every if i["id"] == item_id)

    def session_file(self, session: str, pid: int, **fields) -> None:
        """A CLI session file. A live session uses this test's own pid."""
        record = {"pid": pid, "sessionId": session, "status": "idle", "kind": "interactive", **fields}
        (self.sessions / f"{pid}-{session}.json").write_text(json.dumps(record))

    def fake_claude(self, then: str = READER_SUCCEEDS) -> None:
        """A `claude` for `agenda.py read` to run. It keeps how it was called in the sweep's folder as `called.json`,
        then runs `then`, Python with the sweep's `folder` at hand."""
        script = self.root / "claude"
        script.write_text(FAKE_CLAUDE + then)
        script.chmod(0o755)
        self.env["ASSIST_CLAUDE"] = str(script)

    def become_assistant(self) -> None:
        self.session_file(ASSISTANT, os.getpid())
        self.ok("claim")
