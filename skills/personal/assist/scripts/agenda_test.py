#!/usr/bin/env python3
"""Tests for agenda.py, the assistant's agenda: python3 agenda_test.py

Each test gets its own state directory, config file and session directory, and sets the clock through ASSIST_NOW.
"Today" is Wednesday 2026-12-02 in Oslo unless a test says otherwise.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

AGENDA = Path(__file__).resolve().parent / "agenda.py"
TODAY = "2026-12-02T09:00:00+01:00"
DEAD_PID = 99_999_999  # above Linux's highest pid_max, so never a live process
SECTIONS = ["overdue", "today", "sessions", "asks", "waiting", "headsUps", "upcoming"]


class AgendaTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.sessions = root / "sessions"
        self.sessions.mkdir()
        self.config = root / "config.json"
        self.env = dict(os.environ, ASSIST_STATE_DIR=str(root / "state"), ASSIST_CONFIG=str(self.config),
                        ASSIST_SESSIONS_DIR=str(self.sessions), CLAUDE_CODE_SESSION_ID="assistant-1")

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
        return result.stderr

    def add(self, *args: str, **kw) -> str:
        return self.ok("add", *args, **kw)["id"]

    def section(self, name: str, now: str = TODAY) -> list[str]:
        view = self.ok("view", now=now)
        return [item["title"] for item in next(s for s in view["sections"] if s["name"] == name)["items"]]

    def session_file(self, session: str, pid: int) -> None:
        (self.sessions / f"{pid}.json").write_text(json.dumps({"pid": pid, "sessionId": session, "status": "idle"}))


class Adding(AgendaTestCase):
    def test_a_todo_without_a_due_time_is_an_ask(self):
        first = self.add("todo", "Renew the certificate")
        second = self.add("todo", "Book the dentist")
        self.assertNotEqual(first, second)
        self.assertEqual(self.section("asks"), ["Renew the certificate", "Book the dentist"])

    def test_the_view_has_every_section_in_agenda_order(self):
        self.assertEqual([s["name"] for s in self.ok("view")["sections"]], SECTIONS)

    def test_due_times_place_a_todo(self):
        self.add("todo", "Yesterday", "--due", "2026-12-01")
        self.add("todo", "Tonight", "--due", "2026-12-02T20:00")
        self.add("todo", "This morning", "--due", "2026-12-02T08:00")
        self.add("todo", "Today, any time", "--due", "2026-12-02")
        self.add("todo", "Friday", "--due", "2026-12-04")
        self.assertEqual(self.section("overdue"), ["Yesterday", "This morning"])
        self.assertEqual(self.section("today"), ["Today, any time", "Tonight"])
        self.assertEqual(self.section("upcoming"), ["Friday"])

    def test_a_session_waiting_comes_before_other_asks(self):
        self.add("todo", "Reply to Kari", "--source", "slack", "--ref", "C1/1")
        self.add("todo", "Answer Q2 in the Amedia goal", "--source", "goal", "--ref", "amedia/Q2")
        self.assertEqual(self.section("sessions"), ["Answer Q2 in the Amedia goal"])
        self.assertEqual(self.section("asks"), ["Reply to Kari"])

    def test_events_show_today_and_the_next_one(self):
        self.add("event", "Standup", "--start", "2026-12-02T10:00", "--end", "2026-12-02T10:15")
        self.add("event", "Planning", "--start", "2026-12-03T13:00")
        self.add("event", "Retro", "--start", "2026-12-02T08:00", "--end", "2026-12-02T08:30")
        self.assertEqual(self.section("today"), ["Standup"])
        self.assertEqual(self.section("upcoming"), ["Planning"])
        self.assertEqual(self.ok("view")["next"]["title"], "Standup")
        self.assertEqual(self.ok("view", now="2026-12-02T10:05:00+01:00")["next"]["title"], "Standup")
        self.assertEqual(self.ok("view", now="2026-12-02T10:20:00+01:00")["next"]["title"], "Planning")

    def test_notes_and_links_stay_out_of_the_sections(self):
        self.add("note", "Ask Per about the certificate", "--text", "Before it expires in January")
        self.add("link", "Runbook", "--url", "https://example.com/runbook")
        view = self.ok("view")
        self.assertEqual([item for s in view["sections"] for item in s["items"]], [])
        self.assertEqual([n["text"] for n in view["notes"]], ["Before it expires in January"])
        self.assertEqual([link["url"] for link in view["links"]], ["https://example.com/runbook"])

    def test_the_same_source_ref_is_one_item_while_it_is_open(self):
        first = self.ok("add", "todo", "Review PR 42", "--source", "github", "--ref", "repo#42")
        again = self.ok("add", "todo", "Review PR 42", "--source", "github", "--ref", "repo#42")
        self.assertEqual(again, {"id": first["id"], "merged": True})
        self.ok("done", first["id"])
        later = self.ok("add", "todo", "Review PR 42", "--source", "github", "--ref", "repo#42")
        self.assertFalse(later["merged"])
        self.assertNotEqual(later["id"], first["id"])

    def test_an_item_must_be_one_line_and_complete(self):
        self.refused("add", "todo", "two\nlines")
        self.refused("add", "link", "Runbook")
        self.refused("add", "event", "Standup")
        self.refused("add", "todo", "Reply", "--source", "slack")
        self.refused("add", "todo", "Reply", "--source", "myspace", "--ref", "1")
        self.refused("add", "note", "A thought", "--remind", "2026-12-02T14:00")
        self.refused("add", "todo", "Soon", "--due", "next week")
        self.assertEqual(self.section("asks"), [])


class Changing(AgendaTestCase):
    def test_done_and_reopen(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("done", item)
        self.assertEqual(self.section("asks"), [])
        self.ok("reopen", item)
        self.assertEqual(self.section("asks"), ["Renew the certificate"])

    def test_an_event_is_dismissed_not_done(self):
        item = self.add("event", "Standup", "--start", "2026-12-02T10:00")
        self.refused("done", item)
        self.ok("dismiss", item)
        self.assertEqual(self.section("today"), [])

    def test_a_snoozed_item_is_hidden_until_its_time(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("snooze", item, "2026-12-02T13:00")
        self.assertEqual(self.section("asks"), [])
        self.assertEqual(self.ok("view")["snoozed"], 1)
        self.assertEqual(self.section("asks", now="2026-12-02T13:00:00+01:00"), ["Renew the certificate"])

    def test_edit_moves_a_todo(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("edit", item, "--due", "2026-12-01")
        self.assertEqual(self.section("overdue"), ["Renew the certificate"])
        self.ok("edit", item, "--due", "none")
        self.assertEqual(self.section("asks"), ["Renew the certificate"])

    def test_delete_removes_a_note(self):
        item = self.add("note", "Ask Per about the certificate")
        self.ok("delete", item)
        self.assertEqual(self.ok("view")["notes"], [])
        self.refused("done", item)

    def test_watch_topics(self):
        self.ok("watch", "Amedia paywall")
        self.ok("watch", "Label sizing")
        self.ok("unwatch", "Label sizing")
        self.assertEqual(self.ok("view")["watch"], ["Amedia paywall"])


class Sweeps(AgendaTestCase):
    def apply(self, doc: dict, **kw):
        return self.ok("apply", "-", stdin=json.dumps(doc), **kw)

    def test_apply_adds_merges_and_records_the_sources(self):
        kari = self.add("todo", "Reply to Kari", "--source", "slack", "--ref", "C1/1")
        result = self.apply({
            "swept": {"slack": {"ok": True}, "mail": {"ok": False, "error": "the connector needs signing in"}},
            "add": [
                {"kind": "heads-up", "title": "Deploy freeze on Friday", "source": "slack", "ref": "C2/9",
                 "link": "https://example.slack.com/archives/C2/p9"},
                {"kind": "todo", "title": "Reply to Kari, again", "source": "slack", "ref": "C1/1"},
            ],
        })
        self.assertEqual(len(result["added"]), 1)
        self.assertEqual(result["merged"], [kari])
        view = self.ok("view")
        self.assertEqual(self.section("headsUps"), ["Deploy freeze on Friday"])
        self.assertEqual(view["failing"], ["mail"])
        self.assertEqual(view["sources"]["mail"]["error"], "the connector needs signing in")

    def test_a_source_closes_its_item_and_says_why(self):
        kari = self.add("todo", "Reply to Kari", "--source", "slack", "--ref", "C1/1")
        self.apply({"attach": [{"id": kari, "source": "linear", "ref": "ATE-1"}]})
        result = self.apply({"close": [{"source": "linear", "ref": "ATE-1", "reason": "ATE-1 was closed"}]})
        self.assertEqual(result["closed"], [kari])
        self.assertEqual(self.section("asks"), [])
        self.assertIn("ATE-1 was closed", self.ok("view")["log"][0]["what"])

    def test_apply_never_closes_what_the_user_entered(self):
        bank = self.add("todo", "Call the bank")
        self.ok("attach", bank, "--source", "mail", "--ref", "msg-1")
        result = self.apply({"close": [{"source": "mail", "ref": "msg-1", "reason": "you answered"}]})
        self.assertEqual(result["closed"], [])
        self.assertEqual(result["skipped"], [bank])
        self.assertEqual(self.section("asks"), ["Call the bank"])

    def test_apply_changes_nothing_when_one_entry_is_bad(self):
        self.refused("apply", "-", stdin=json.dumps({
            "swept": {"slack": {"ok": True}},
            "add": [{"kind": "todo", "title": "Fine", "source": "slack", "ref": "C1/2"},
                    {"kind": "todo", "source": "slack", "ref": "C1/3"}],
        }))
        view = self.ok("view")
        self.assertEqual([item for s in view["sections"] for item in s["items"]], [])
        self.assertEqual(view["sources"], {})

    def test_apply_adds_days_off(self):
        self.apply({"off": ["2026-12-04"]})
        self.assertFalse(self.ok("clock", now="2026-12-04T09:00:00+01:00")["workingDay"])


class Reminders(AgendaTestCase):
    def test_a_reminder_is_due_once_its_time_has_come(self):
        item = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.assertEqual(self.ok("due", now="2026-12-02T13:59:00+01:00"), [])
        due = self.ok("due", now="2026-12-02T14:00:00+01:00")
        self.assertEqual([(r["id"], r["late"]) for r in due], [(item, False)])
        self.ok("reminded", item, now="2026-12-02T14:00:00+01:00")
        self.assertEqual(self.ok("due", now="2026-12-02T14:01:00+01:00"), [])

    def test_a_reminder_missed_while_the_session_was_down_is_late(self):
        self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.assertTrue(self.ok("due", now="2026-12-02T15:00:00+01:00")[0]["late"])

    def test_editing_the_reminder_sets_it_again(self):
        item = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.ok("reminded", item, now="2026-12-02T14:00:00+01:00")
        self.ok("edit", item, "--remind", "2026-12-02T16:00")
        self.assertEqual([r["id"] for r in self.ok("due", now="2026-12-02T16:00:00+01:00")], [item])

    def test_a_snoozed_or_closed_item_does_not_remind(self):
        snoozed = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        done = self.add("todo", "Pay the invoice", "--remind", "2026-12-02T14:00")
        self.ok("snooze", snoozed, "2026-12-02T15:00")
        self.ok("done", done)
        self.assertEqual(self.ok("due", now="2026-12-02T14:30:00+01:00"), [])
        self.assertEqual([r["id"] for r in self.ok("due", now="2026-12-02T15:00:00+01:00")], [snoozed])


class Cleanup(AgendaTestCase):
    def test_a_heads_up_expires_after_three_working_days(self):
        item = self.add("heads-up", "Deploy freeze on Friday", now="2026-12-03T10:00:00+01:00")
        self.assertEqual(self.ok("prune", now="2026-12-07T12:00:00+01:00")["expired"], [])
        self.assertEqual(self.ok("prune", now="2026-12-08T10:00:00+01:00")["expired"], [item])
        self.assertEqual(self.section("headsUps", now="2026-12-08T10:00:00+01:00"), [])

    def test_closed_items_go_after_thirty_days_and_notes_stay(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("done", item)
        self.add("note", "Ask Per about the certificate")
        self.assertEqual(self.ok("prune", now="2026-12-31T09:00:00+01:00")["deleted"], [])
        self.assertEqual(self.ok("prune", now="2027-01-02T09:00:00+01:00")["deleted"], [item])
        self.assertEqual([n["title"] for n in self.ok("view", now="2027-01-02T09:00:00+01:00")["notes"]],
                         ["Ask Per about the certificate"])
        self.refused("reopen", item, now="2027-01-02T09:00:00+01:00")


class Ownership(AgendaTestCase):
    def test_one_assistant_at_a_time(self):
        self.session_file("assistant-1", os.getpid())
        self.ok("claim")
        self.assertIn("assistant-1", self.refused("claim", session="assistant-2"))
        taken = self.ok("claim", "--force", session="assistant-2")
        self.assertEqual(taken, {"session": "assistant-2", "tookOverFrom": "assistant-1"})

    def test_a_dead_assistant_can_be_taken_over(self):
        self.session_file("assistant-1", DEAD_PID)
        self.ok("claim")
        self.assertEqual(self.ok("claim", session="assistant-2")["tookOverFrom"], "assistant-1")

    def test_only_the_owner_beats(self):
        self.session_file("assistant-1", os.getpid())
        self.ok("claim")
        self.refused("beat", session="assistant-2")
        self.ok("beat", now="2026-12-02T10:00:00+01:00")
        self.assertEqual(self.ok("view")["assistant"]["seenAt"], "2026-12-02T10:00:00+01:00")

    def test_the_view_says_whether_the_assistant_is_up(self):
        self.assertEqual(self.ok("view")["assistant"], {"session": None, "up": False, "seenAt": None})
        self.session_file("assistant-1", DEAD_PID)
        self.ok("claim")
        self.assertFalse(self.ok("view")["assistant"]["up"])
        self.session_file("assistant-1", os.getpid())
        self.assertTrue(self.ok("view")["assistant"]["up"])


class Clock(AgendaTestCase):
    def test_a_working_morning_before_and_after_the_brief(self):
        early = self.ok("clock", now="2026-12-02T07:40:00+01:00")
        self.assertEqual((early["workingDay"], early["inHours"], early["briefDue"], early["quiet"]),
                         (True, True, False, False))
        self.assertTrue(self.ok("clock", now="2026-12-02T07:45:00+01:00")["briefDue"])
        self.ok("briefed", now="2026-12-02T07:46:00+01:00")
        self.assertFalse(self.ok("clock", now="2026-12-02T08:00:00+01:00")["briefDue"])
        self.assertTrue(self.ok("clock", now="2026-12-03T07:45:00+01:00")["briefDue"])

    def test_a_late_brief_is_still_due(self):
        self.assertTrue(self.ok("clock", now="2026-12-02T11:00:00+01:00")["briefDue"])

    def test_evenings_are_quiet(self):
        evening = self.ok("clock", now="2026-12-02T19:00:00+01:00")
        self.assertEqual((evening["inHours"], evening["quiet"]), (False, True))

    def test_holidays_weekends_and_days_off_are_not_working_days(self):
        for now in ("2026-05-14T09:00:00+02:00", "2026-12-05T09:00:00+01:00"):  # Ascension Day, a Saturday
            clock = self.ok("clock", now=now)
            self.assertEqual((clock["workingDay"], clock["briefDue"], clock["quiet"]), (False, False, True), now)
        self.ok("off", "2026-12-04")
        self.assertFalse(self.ok("clock", now="2026-12-04T09:00:00+01:00")["workingDay"])
        self.ok("off", "--clear", "2026-12-04")
        self.assertTrue(self.ok("clock", now="2026-12-04T09:00:00+01:00")["workingDay"])

    def test_a_span_of_days_off(self):
        self.ok("off", "2026-12-21", "2026-12-23")
        self.assertEqual([self.ok("clock", now=f"2026-12-{d}T09:00:00+01:00")["workingDay"] for d in (18, 21, 23, 24)],
                         [True, False, False, True])


class Config(AgendaTestCase):
    def test_the_defaults(self):
        config = self.ok("config")["settings"]
        self.assertEqual((config["timezone"], config["hours"], config["brief"], config["holidays"]),
                         ("Europe/Oslo", {"start": "07:30", "end": "18:00"}, "07:45", {"country": "NO"}))

    def test_an_unknown_setting_is_refused(self):
        self.config.write_text(json.dumps({"brif": "08:00"}))
        self.assertIn("brif", self.refused("view"))

    def test_a_country_without_rules_is_refused(self):
        self.config.write_text(json.dumps({"holidays": {"country": "SE"}}))
        self.assertIn("ics", self.refused("clock"))

    def test_settings_change_the_clock(self):
        self.config.write_text(json.dumps({"timezone": "Europe/London", "hours": {"start": "09:00", "end": "17:30"},
                                           "brief": "09:15"}))
        clock = self.ok("clock", now="2026-12-02T09:10:00+00:00")
        self.assertEqual((clock["inHours"], clock["briefDue"]), (True, False))
        self.assertEqual(clock["now"], "2026-12-02T09:10:00+00:00")

    def test_an_ics_calendar_replaces_the_built_in_one(self):
        ics = Path(self.tmp.name) / "holidays.ics"
        ics.write_text("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261204\r\nSUMMARY:Company day\r\n"
                       "END:VEVENT\r\nEND:VCALENDAR\r\n")
        self.config.write_text(json.dumps({"holidays": {"ics": str(ics)}}))
        self.assertFalse(self.ok("clock", now="2026-12-04T09:00:00+01:00")["workingDay"])
        self.assertTrue(self.ok("clock", now="2026-05-14T09:00:00+02:00")["workingDay"])
        self.config.write_text(json.dumps({"holidays": {"country": "NO", "ics": ics.as_uri()}}))
        self.assertFalse(self.ok("clock", now="2026-12-04T09:00:00+01:00")["workingDay"])
        self.assertFalse(self.ok("clock", now="2026-05-14T09:00:00+02:00")["workingDay"])


if __name__ == "__main__":
    unittest.main()
