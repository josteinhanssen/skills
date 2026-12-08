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
SLACK_OK = {"slack": {"ok": True, "readUpTo": at("08:45")}}


class JournalTestCase(AgendaTestCase):
    @property
    def file(self) -> Path:
        return self.root / "state" / "journal.jsonl"

    def journal(self) -> list[dict]:
        return [json.loads(line) for line in self.file.read_text().splitlines()] if self.file.exists() else []

    def sweep_folder(self, now: str = at("08:45")) -> Path:
        return Path(self.ok("sweep-input", "slack", now=now)["dir"])

    def apply_from(self, folder: Path, result: dict, candidates: object = None, name: str = "result.json",
                   **kw) -> dict:
        if candidates is not None:
            text = candidates if isinstance(candidates, str) else json.dumps({"linear": [], "candidates": candidates})
            (folder / "candidates.json").write_text(text)
        (folder / name).write_text(json.dumps(result))
        return self.ok("apply", str(folder / name), **kw)


class ItemChanges(JournalTestCase):
    def test_each_change_to_an_item_is_journaled_with_its_kind_origin_and_refs(self):
        item = self.from_slack("todo", "Reply to Kari", "C1/1.0")
        self.ok("done", item, now=at("10:00"))
        about = {"id": item, "title": "Reply to Kari", "kind": "todo", "origin": "slack",
                 "refs": [{"source": "slack", "ref": "C1/1.0"}]}
        self.assertEqual(self.journal(), [{"entry": "item", "at": TODAY, "what": "added", **about},
                                          {"entry": "item", "at": at("10:00"), "what": "done", **about}])
        agenda = json.loads((self.root / "state" / "agenda.json").read_text())
        self.assertEqual(len(agenda["log"]), 2)
        self.assertNotIn("journalPending", agenda)

    def test_a_refused_change_journals_nothing(self):
        self.refused("apply", "-", stdin=json.dumps({
            "add": [{"kind": "todo", "title": "Look at the allowlist", "source": "slack", "ref": "C1/1.0",
                     "link": LINK}],
            "close": [{"source": "myspace", "ref": "1", "reason": "gone"}]}))
        self.assertEqual(self.journal(), [])

    def test_a_journal_that_cannot_be_written_does_not_fail_the_change(self):
        self.file.parent.mkdir(parents=True)
        self.file.mkdir()
        run = self.run_agenda("add", "todo", "Renew the certificate")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("journal couldn't be written", run.stderr)
        self.assertEqual(self.section("asks"), ["Renew the certificate"])


class Sweeps(JournalTestCase):
    def test_a_sweep_is_journaled_with_what_became_of_each_candidate(self):
        folder = self.sweep_folder()
        since = json.loads((folder / "input.json").read_text())["sources"]["slack"]["since"]
        added = self.apply_from(folder, {"swept": SLACK_OK, "add": [
            {"kind": "todo", "title": "Look at the allowlist for Kari", "source": "slack", "ref": "C1/1.0",
             "link": LINK}]}, [KARI, PER], now=at("08:47"))["added"]
        self.assertEqual(self.journal()[-1], {
            "entry": "sweep", "at": at("08:47"), "folder": folder.name, "started": at("08:45"),
            "since": {"slack": since}, "swept": SLACK_OK, "candidates": [
                {"source": "slack", "ref": "C1/1.0", "at": at("08:40"), "why": "mention", "item": added[0]},
                {"source": "slack", "ref": "C2/2.0", "at": at("08:41"), "why": "topic: Atex", "item": None}]})

    def test_a_candidate_attached_to_an_open_item_names_it(self):
        kari = self.from_slack("todo", "Reply to Kari", "C1/0.5")
        self.apply_from(self.sweep_folder(), {"swept": SLACK_OK, "attach": [
            {"id": kari, "source": "slack", "ref": "C1/1.0", "link": LINK}]}, [KARI])
        self.assertEqual(self.journal()[-1]["candidates"][0]["item"], kari)

    def test_a_failed_sweep_keeps_what_the_reader_found(self):
        failed = {"swept": {"slack": {"ok": False, "error": "the judge's result was refused twice"}}}
        self.apply_from(self.sweep_folder(), failed, [KARI], name="failed.json", now=at("09:15"))
        entry = self.journal()[-1]
        self.assertEqual((entry["swept"], entry["candidates"][0]["item"]), (failed["swept"], None))

    def test_a_source_the_sweep_did_not_read_keeps_its_state(self):
        not_asked = {"mail": {"ok": False, "error": "its tools aren't connected on the devbox"}}
        applied = self.apply_from(self.sweep_folder(), {"swept": {**SLACK_OK, **not_asked}})
        agenda = json.loads((self.root / "state" / "agenda.json").read_text())
        self.assertEqual((applied["failed"], list(agenda["sources"]), list(self.journal()[-1]["swept"])),
                         ({}, ["slack"], ["slack"]))

    def test_a_result_from_stdin_is_journaled_with_its_outcome(self):
        self.apply({"swept": {"slack": {"ok": False, "error": "rate limited"}}}, now=at("09:15"))
        self.assertEqual(self.journal(), [
            {"entry": "sweep", "at": at("09:15"), "swept": {"slack": {"ok": False, "error": "rate limited"}}}])

    def test_a_result_outside_the_sweep_folders_is_not_read_as_a_sweep(self):
        elsewhere = self.root / "elsewhere"
        elsewhere.mkdir()
        self.apply_from(elsewhere, {"swept": SLACK_OK}, [KARI])
        self.assertEqual(self.journal(), [{"entry": "sweep", "at": TODAY, "swept": SLACK_OK}])


class NoMessageText(JournalTestCase):
    def test_a_candidate_keeps_its_ref_time_and_why_only(self):
        self.apply_from(self.sweep_folder(), {"swept": SLACK_OK}, [KARI, PER])
        text = self.file.read_text()
        for kept_out in ("allowlist before Friday", "Lunch", "Kari", "#platform", "#random", LINK):
            self.assertNotIn(kept_out, text)

    def test_what_a_reader_adds_to_an_outcome_is_left_out(self):
        self.apply_from(self.sweep_folder(), {"swept": {"slack": {"ok": True, "note": "Kari said: see you Friday"}}})
        self.assertEqual(self.journal()[-1]["swept"], {"slack": {"ok": True}})

    def test_a_candidate_value_that_is_not_text_is_left_out(self):
        self.apply_from(self.sweep_folder(), {"swept": SLACK_OK},
                        [{**KARI, "ref": {"text": "Can you look at the allowlist?"}, "why": ["mention"]}])
        candidate = self.journal()[-1]["candidates"][0]
        self.assertEqual((candidate["ref"], candidate["why"], candidate["item"]), (None, None, None))


class BrokenFiles(JournalTestCase):
    def test_a_sweep_applies_when_its_candidates_cannot_be_read(self):
        self.apply_from(self.sweep_folder(), {"swept": SLACK_OK}, "not JSON")
        self.assertNotIn("candidates", self.journal()[-1])

    def test_a_sweep_applies_when_its_input_is_malformed(self):
        folder = self.sweep_folder()
        (folder / "input.json").write_text(json.dumps({"now": 5, "sources": ["slack"]}))
        self.apply_from(folder, {"swept": SLACK_OK})
        self.assertEqual(self.journal()[-1], {"entry": "sweep", "at": TODAY, "folder": folder.name,
                                              "swept": SLACK_OK})

    def test_a_line_a_crash_cut_short_leaves_the_next_entry_whole(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_text('{"entry": "item", "at": "2026-12-02T08:')
        self.add("todo", "Renew the certificate")
        lines = self.file.read_text().splitlines()
        self.assertEqual(json.loads(lines[-1])["title"], "Renew the certificate")

    def test_the_journal_is_ascii_so_a_cut_cannot_split_a_letter(self):
        self.add("todo", "Svar Bjørn om løypa")
        self.file.read_bytes().decode("ascii")
        self.assertEqual(self.journal()[0]["title"], "Svar Bjørn om løypa")


class Keeping(JournalTestCase):
    def test_entries_go_once_they_are_more_than_ninety_days_old(self):
        self.add("todo", "Renew the certificate")
        self.add("todo", "Book the dentist", now=at("09:00", "2027-03-03"))
        self.assertEqual(len(self.journal()), 2, "the file is trimmed about once a day, not on every change")
        self.add("todo", "Order the parts", now=at("09:00", "2027-03-04"))
        self.assertEqual([e["title"] for e in self.journal()], ["Book the dentist", "Order the parts"])

    def test_trimming_drops_a_line_that_is_not_valid_text(self):
        self.file.parent.mkdir(parents=True)
        self.file.write_bytes(b'{"entry": "item", "title": "Bj\xc3\n')
        self.add("todo", "Renew the certificate")
        self.assertEqual([e["title"] for e in self.journal()], ["Renew the certificate"])

    def test_only_the_user_reads_the_journal(self):
        self.add("todo", "Renew the certificate")
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600)
        self.add("todo", "Order the parts", now=at("09:00", "2027-03-04"))
        self.assertEqual(self.file.stat().st_mode & 0o777, 0o600, "a trimmed journal is still the user's alone")


if __name__ == "__main__":
    unittest.main()
