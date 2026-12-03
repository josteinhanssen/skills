#!/usr/bin/env python3
"""Tests for the journal, what the assistant did, kept for a review: python3 journal_test.py."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import LINK, TODAY, AgendaTestCase, at  # noqa: E402

KARI = {"source": "slack", "ref": "C1/1.0", "link": LINK, "at": at("08:40"), "from": "Kari", "where": "#platform",
        "why": "mention", "text": "Can you look at the allowlist before Friday?"}
PER = {"source": "slack", "ref": "C2/2.0", "link": LINK, "at": at("08:41"), "from": "Per", "where": "#random",
       "why": "topic: Atex", "text": "Lunch at the usual place?"}


class Journal(AgendaTestCase):
    def journal(self) -> list[dict]:
        file = self.root / "state" / "journal.jsonl"
        return [json.loads(line) for line in file.read_text().splitlines()] if file.exists() else []

    def sweep_folder(self, now: str) -> Path:
        return Path(self.ok("sweep-input", "slack", now=now)["dir"])

    def test_each_change_to_an_item_is_journaled(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("done", item, now=at("10:00"))
        self.assertEqual(self.journal(), [
            {"at": TODAY, "kind": "item", "id": item, "title": "Renew the certificate", "what": "added"},
            {"at": at("10:00"), "kind": "item", "id": item, "title": "Renew the certificate", "what": "done"},
        ])
        agenda = json.loads((self.root / "state" / "agenda.json").read_text())
        self.assertEqual(len(agenda["log"]), 2)
        self.assertNotIn("journalPending", agenda)

    def test_a_sweep_is_journaled_with_what_became_of_each_candidate(self):
        folder = self.sweep_folder(at("08:45"))
        since = json.loads((folder / "input.json").read_text())["sources"]["slack"]["since"]
        (folder / "candidates.json").write_text(json.dumps({"linear": [], "candidates": [KARI, PER]}))
        swept = {"slack": {"ok": True, "readUpTo": at("08:45")}}
        (folder / "result.json").write_text(json.dumps({"swept": swept, "add": [
            {"kind": "todo", "title": "Look at the allowlist for Kari", "source": "slack", "ref": "C1/1.0",
             "link": LINK}]}))
        added = self.ok("apply", str(folder / "result.json"), now=at("08:47"))["added"]
        self.assertEqual(self.journal(), [
            {"at": at("08:47"), "kind": "item", "id": added[0], "title": "Look at the allowlist for Kari",
             "what": "added"},
            {"at": at("08:47"), "kind": "sweep", "folder": folder.name, "started": at("08:45"),
             "since": {"slack": since}, "swept": swept, "candidates": [
                 {"source": "slack", "ref": "C1/1.0", "at": at("08:40"), "why": "mention", "item": added[0]},
                 {"source": "slack", "ref": "C2/2.0", "at": at("08:41"), "why": "topic: Atex", "item": None}]},
        ])

    def test_the_journal_keeps_no_message_text(self):
        folder = self.sweep_folder(at("08:45"))
        (folder / "candidates.json").write_text(json.dumps({"linear": [], "candidates": [KARI, PER]}))
        (folder / "result.json").write_text(json.dumps({"swept": {"slack": {"ok": True}}}))
        self.ok("apply", str(folder / "result.json"))
        text = (self.root / "state" / "journal.jsonl").read_text()
        for kept_out in ("allowlist before Friday", "Lunch", "#platform", "#random", LINK):
            self.assertNotIn(kept_out, text)

    def test_a_candidate_attached_to_an_open_item_names_it(self):
        kari = self.from_slack("todo", "Reply to Kari", "C1/0.5")
        folder = self.sweep_folder(at("08:45"))
        (folder / "candidates.json").write_text(json.dumps({"linear": [], "candidates": [KARI]}))
        (folder / "result.json").write_text(json.dumps({"swept": {"slack": {"ok": True}}, "attach": [
            {"id": kari, "source": "slack", "ref": "C1/1.0", "link": LINK}]}))
        self.ok("apply", str(folder / "result.json"))
        self.assertEqual(self.journal()[-1]["candidates"][0]["item"], kari)

    def test_a_failed_sweep_from_stdin_is_journaled_with_its_outcome(self):
        self.apply({"swept": {"slack": {"ok": False, "error": "rate limited"}}}, now=at("09:15"))
        self.assertEqual(self.journal(), [
            {"at": at("09:15"), "kind": "sweep", "swept": {"slack": {"ok": False, "error": "rate limited"}}}])

    def test_a_sweep_applies_when_its_candidates_cannot_be_read(self):
        folder = self.sweep_folder(at("08:45"))
        (folder / "candidates.json").write_text("not JSON")
        (folder / "result.json").write_text(json.dumps({"swept": {"slack": {"ok": True}}}))
        self.ok("apply", str(folder / "result.json"))
        self.assertNotIn("candidates", self.journal()[-1])

    def test_a_refused_result_journals_nothing(self):
        self.refused("apply", "-", stdin=json.dumps({"close": [{"source": "myspace", "ref": "1", "reason": "gone"}]}))
        self.assertEqual(self.journal(), [])

    def test_entries_older_than_ninety_days_go(self):
        self.add("todo", "Renew the certificate")
        self.add("todo", "Book the dentist", now=at("09:00", "2027-03-02"))
        self.assertEqual(len(self.journal()), 2)
        self.add("todo", "Order the parts", now=at("09:00", "2027-03-03"))
        self.assertEqual([e["title"] for e in self.journal()], ["Book the dentist", "Order the parts"])

    def test_only_the_user_reads_the_journal(self):
        self.add("todo", "Renew the certificate")
        self.assertEqual((self.root / "state" / "journal.jsonl").stat().st_mode & 0o777, 0o600)


if __name__ == "__main__":
    unittest.main()
