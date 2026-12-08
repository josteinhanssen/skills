#!/usr/bin/env python3
"""Tests for a sweep's reader: `agenda.py read` runs it in a `claude -p` of its own, with none of the session's
environment, and says how it went.

python3 reader_test.py (testbase.py says how each test runs).
"""
from __future__ import annotations

import json
import os
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import TODAY, AgendaTestCase, at  # noqa: E402

SLACK_READS = ["mcp__claude_ai_Slack__slack_search_public_and_private", "mcp__claude_ai_Slack__slack_read_channel",
               "mcp__claude_ai_Slack__slack_read_thread"]
LINEAR_READS = ["mcp__claude_ai_Linear__list_issues", "mcp__claude_ai_Linear__get_issue",
                "mcp__claude_ai_Linear__get_notifications", "mcp__claude_ai_Linear__list_comments"]
WRITES_RESULT = '(folder / "result.json").write_text(json.dumps({"swept": {}}))\n'


class Reader(AgendaTestCase):
    def sweep(self, *sources: str, **kw) -> Path:
        return Path(self.ok("sweep-input", *sources, **kw)["dir"])

    def called(self, folder: Path) -> dict:
        return json.loads((folder / "called.json").read_text())

    def flag(self, folder: Path, name: str) -> str:
        args = self.called(folder)["args"]
        return args[args.index(name) + 1]

    def allowed(self, folder: Path) -> list[str]:
        args = self.called(folder)["args"]
        return args[args.index("--allowedTools") + 1:]

    def test_the_reader_reports_its_reply_and_what_it_left_for_the_judge(self):
        self.fake_claude()
        folder = self.sweep("slack", "linear")
        read = self.ok("read", str(folder))
        self.assertEqual(read["reply"], "2 candidates; slack ok, linear ok")
        self.assertEqual((read["wrote"], read["candidates"], read["dir"]), (True, 2, str(folder)))
        self.assertNotIn("error", read)

    def test_the_reader_has_none_of_the_sessions_environment(self):
        self.fake_claude()
        self.env["CLAUDE_CODE_OAUTH_TOKEN"] = "the app's token"
        folder = self.sweep("slack")
        self.ok("read", str(folder))
        env = self.called(folder)["env"]
        self.assertIn("HOME", env)
        self.assertEqual([k for k in env if k.startswith(("CLAUDE", "ASSIST"))], [])

    def test_the_reader_is_haiku_in_a_folder_of_its_own_with_the_brief_filled_in(self):
        self.fake_claude()
        folder = self.sweep("slack")
        read = self.ok("read", str(folder))
        called = self.called(folder)
        self.assertEqual((self.flag(folder, "--model"), self.flag(folder, "--session-id")), ("haiku", read["session"]))
        self.assertEqual((self.flag(folder, "--permission-mode"), self.flag(folder, "--setting-sources")),
                         ("dontAsk", "project"))
        self.assertEqual((called["cwd"], self.flag(folder, "--add-dir")),
                         (str(self.root / "state" / "reader"), str(folder)))
        self.assertIn(f"Read `{folder}/input.json`", called["brief"])
        self.assertNotIn("DIR", called["brief"])

    def test_the_reader_may_write_only_in_its_folder_and_call_only_the_swept_sources_read_tools(self):
        self.fake_claude()
        folder = self.sweep("slack")
        session = self.ok("read", str(folder))["session"]
        self.assertEqual(self.flag(folder, "--tools"), "Read,Write,ToolSearch")
        absolute = "//" + str(folder).lstrip("/")
        self.assertEqual(self.allowed(folder), [f"Read({absolute}/**)", f"Edit({absolute}/**)",
                                                f"Read(~/.claude/projects/*/{session}/tool-results/**)", *SLACK_READS])

        both = self.sweep("slack", "linear")
        self.ok("read", str(both))
        self.assertEqual(self.allowed(both)[3:], [*SLACK_READS, *LINEAR_READS])

        mail = self.sweep("mail")
        self.ok("read", str(mail))
        self.assertEqual(len(self.allowed(mail)), 3, "mail's tools aren't named yet")

    def test_a_reader_that_fails_says_why_and_leaves_nothing_to_apply(self):
        self.fake_claude(WRITES_RESULT + 'sys.stderr.write("starting\\nNot logged in\\n"); sys.exit(1)\n')
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual((read["error"], read["wrote"], read["candidates"]),
                         ("the reader failed: Not logged in", False, 0))

    def test_a_reader_that_ends_in_an_error_says_it(self):
        self.fake_claude('print(json.dumps({"is_error": True, "result": "Credit balance is too low"})); sys.exit(1)\n')
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual(read["error"], "the reader failed: Credit balance is too low")

    def test_a_reader_with_no_report_or_no_result_says_so(self):
        self.fake_claude(WRITES_RESULT + 'print("not json")\n')
        self.assertEqual(self.ok("read", str(self.sweep("slack")))["error"], "the reader failed: exit 0, and no report")
        self.fake_claude('print(json.dumps({"result": "done"}))\n')
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual((read["error"], read["wrote"]), ("the reader wrote no result.json", False))

    def test_a_reader_past_its_time_is_stopped_with_what_it_started(self):
        self.fake_claude('child = subprocess.Popen(["sleep", "30"])\n'
                         '(folder / "child.pid").write_text(str(child.pid))\n'
                         'time.sleep(30)\n')
        self.env["ASSIST_READER_SECONDS"] = "2"
        folder = self.sweep("slack")
        read = self.ok("read", str(folder))
        self.assertEqual(read["error"], "the reader didn't finish within 2 seconds and was stopped")
        self.assertFalse(self.alive(int((folder / "child.pid").read_text())))

    def alive(self, pid: int) -> bool:
        """Whether a process runs, giving a killed one a moment to be reaped."""
        for _ in range(20):
            try:
                state = Path(f"/proc/{pid}/stat").read_text().split(")")[-1].split()[0]
            except OSError:
                return False
            if state == "Z":
                return False
            time.sleep(0.1)
        return True

    def test_without_claude_the_reader_says_so(self):
        self.env["ASSIST_CLAUDE"] = str(self.root / "no-claude")
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual((read["error"], read["wrote"]), ("the devbox has no `claude` to run the reader with", False))

    def test_only_a_sweep_folder_not_read_yet_is_read(self):
        self.fake_claude()
        self.assertIn("sweep's folder", self.refused("read", str(self.root)))
        folder = self.sweep("slack")
        self.ok("read", str(folder))
        os.remove(folder / "called.json")
        self.assertIn("read already", self.refused("read", str(folder)))
        self.assertFalse((folder / "called.json").exists())

    def test_a_sweep_folder_with_a_broken_input_is_refused(self):
        self.fake_claude()
        folder = self.sweep("slack")
        (folder / "input.json").write_text("{")
        self.assertIn("names no sources", self.refused("read", str(folder)))

    def test_the_agenda_keeps_the_readers_sessions_for_three_days(self):
        self.fake_claude()
        self.ok("read", str(self.sweep("slack")), now=at("09:00", "2026-11-28"))
        kept = self.ok("read", str(self.sweep("slack")), now=at("09:00", "2026-11-30"))["session"]
        today = self.ok("read", str(self.sweep("slack")), now=TODAY)["session"]
        readers = json.loads((self.root / "state" / "agenda.json").read_text())["usage"]["readers"]
        self.assertEqual([r["session"] for r in readers], [kept, today])


if __name__ == "__main__":
    unittest.main()
