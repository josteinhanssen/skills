#!/usr/bin/env python3
"""Tests for a sweep's reader: `agenda.py read` runs it in a `claude -p` of its own, with none of the session's
environment, and says how it went.

python3 reader_test.py (testbase.py says how each test runs).
"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import TODAY, AgendaTestCase, at  # noqa: E402

SLACK_READS = ["mcp__claude_ai_Slack__slack_search_public_and_private", "mcp__claude_ai_Slack__slack_read_channel",
               "mcp__claude_ai_Slack__slack_read_thread"]
LINEAR_READS = ["mcp__claude_ai_Linear__list_issues", "mcp__claude_ai_Linear__get_issue",
                "mcp__claude_ai_Linear__get_notifications", "mcp__claude_ai_Linear__list_comments"]


class Reader(AgendaTestCase):
    def sweep(self, *sources: str) -> Path:
        return Path(self.ok("sweep-input", *sources)["dir"])

    def called(self, folder: Path) -> dict:
        return json.loads((folder / "called.json").read_text())

    def allowed(self, folder: Path) -> list[str]:
        args = self.called(folder)["args"]
        return args[args.index("--allowedTools") + 1:]

    def flag(self, folder: Path, name: str) -> str:
        args = self.called(folder)["args"]
        return args[args.index(name) + 1]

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

    def test_the_reader_is_haiku_in_the_sweeps_folder_with_the_brief_filled_in(self):
        self.fake_claude()
        folder = self.sweep("slack")
        read = self.ok("read", str(folder))
        called = self.called(folder)
        self.assertEqual((self.flag(folder, "--model"), self.flag(folder, "--session-id")), ("haiku", read["session"]))
        self.assertEqual(self.flag(folder, "--permission-mode"), "dontAsk")
        self.assertEqual(self.flag(folder, "--setting-sources"), "project")
        self.assertEqual(called["cwd"], str(folder.parent))
        self.assertIn(f"Read `{folder}/input.json`", called["brief"])
        self.assertNotIn("DIR", called["brief"])

    def test_the_reader_may_write_only_in_its_folder_and_call_only_the_swept_sources_read_tools(self):
        self.fake_claude()
        folder = self.sweep("slack")
        self.ok("read", str(folder))
        self.assertEqual(self.flag(folder, "--tools"), "Read,Write,ToolSearch")
        self.assertEqual(self.allowed(folder), [f"Read(/{folder}/**)", f"Edit(/{folder}/**)",
                                                "Read(~/.claude/projects/**/tool-results/**)", *SLACK_READS])

        self.fake_claude()
        both = self.sweep("slack", "linear")
        self.ok("read", str(both))
        self.assertEqual(self.allowed(both)[3:], [*SLACK_READS, *LINEAR_READS])

    def test_a_reader_that_fails_says_why_and_wrote_nothing(self):
        self.fake_claude('sys.stderr.write("starting\\nNot logged in\\n"); sys.exit(1)\n')
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual((read["error"], read["wrote"], read["candidates"]), ("the reader failed: Not logged in", False, 0))

    def test_a_reader_that_ends_in_an_error_says_it(self):
        self.fake_claude('print(json.dumps({"is_error": True, "result": "Credit balance is too low"})); sys.exit(1)\n')
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual(read["error"], "the reader failed: Credit balance is too low")

    def test_a_reader_past_its_time_is_stopped(self):
        self.fake_claude("time.sleep(10)\n")
        self.env["ASSIST_READER_SECONDS"] = "1"
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual(read["error"], "the reader didn't finish within 1 seconds and was stopped")

    def test_without_claude_the_reader_says_so(self):
        self.env["ASSIST_CLAUDE"] = str(self.root / "no-claude")
        read = self.ok("read", str(self.sweep("slack")))
        self.assertEqual(read["error"], "the devbox has no `claude` to run the reader with")

    def test_only_a_folder_sweep_input_made_is_read(self):
        self.fake_claude()
        self.assertIn("sweep's folder", self.refused("read", str(self.root)))
        self.assertFalse((self.root / "called.json").exists())

    def test_a_source_the_reader_was_not_asked_to_read_keeps_its_state(self):
        folder = self.sweep("slack")
        (folder / "result.json").write_text(json.dumps({"swept": {
            "slack": {"ok": True}, "mail": {"ok": False, "error": "its tools aren't connected on the devbox"}}}))
        self.assertEqual(self.ok("apply", str(folder / "result.json"))["failed"], {})
        agenda = json.loads((self.root / "state" / "agenda.json").read_text())
        self.assertEqual(list(agenda["sources"]), ["slack"])
        journal = [json.loads(line) for line in (self.root / "state" / "journal.jsonl").read_text().splitlines()]
        self.assertEqual(list(journal[-1]["swept"]), ["slack"])

    def test_the_agenda_keeps_the_readers_sessions_for_three_days(self):
        self.fake_claude()
        folder = str(self.sweep("slack"))
        self.ok("read", folder, now=at("09:00", "2026-11-28"))
        kept = self.ok("read", folder, now=at("09:00", "2026-11-30"))["session"]
        today = self.ok("read", folder, now=TODAY)["session"]
        readers = json.loads((self.root / "state" / "agenda.json").read_text())["usage"]["readers"]
        self.assertEqual([r["session"] for r in readers], [kept, today])


if __name__ == "__main__":
    unittest.main()
