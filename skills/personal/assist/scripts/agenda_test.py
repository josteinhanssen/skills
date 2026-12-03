#!/usr/bin/env python3
"""Tests for agenda.py, the assistant's agenda: python3 agenda_test.py (testbase.py says how each test runs)."""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import DEAD_PID, LINK, AgendaTestCase, at  # noqa: E402

SECTIONS = ["overdue", "today", "sessions", "asks", "waiting", "headsUps", "upcoming"]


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
        self.from_slack("todo", "Reply to Kari", "C1/1")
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
        self.assertEqual(self.ok("view", now=at("10:05"))["next"]["title"], "Standup")
        self.assertEqual(self.ok("view", now=at("10:20"))["next"]["title"], "Planning")

    def test_notes_and_links_stay_out_of_the_sections(self):
        self.add("note", "Ask Per about the certificate", "--text", "Before it expires in January")
        self.add("link", "Runbook", "--url", "https://example.com/runbook")
        view = self.ok("view")
        self.assertEqual([item for s in view["sections"] for item in s["items"]], [])
        self.assertEqual([n["text"] for n in view["notes"]], ["Before it expires in January"])
        self.assertEqual([link["url"] for link in view["links"]], ["https://example.com/runbook"])

    def test_a_source_ref_belongs_to_one_item(self):
        first = self.ok("add", "todo", "Review ATE-42", "--source", "linear", "--ref", "ATE-42", "--link", LINK)
        again = self.ok("add", "todo", "Review ATE-42", "--source", "linear", "--ref", "ATE-42", "--link", LINK)
        self.assertEqual(again, {"id": first["id"], "merged": True})
        self.ok("done", first["id"])
        self.assertEqual(self.add("todo", "Review ATE-42", "--source", "linear", "--ref", "ATE-42", "--link", LINK),
                         first["id"])
        self.assertEqual(self.section("asks"), [])

    def test_an_item_must_be_one_line_and_complete(self):
        self.refused("add", "todo", "two\nlines")
        self.refused("add", "link", "Runbook")
        self.refused("add", "event", "Standup")
        self.refused("add", "todo", "Reply", "--source", "slack")
        self.refused("add", "todo", "Reply", "--source", "myspace", "--ref", "1", "--link", LINK)
        self.refused("add", "note", "A thought", "--remind", "2026-12-02T14:00")
        self.refused("add", "todo", "Soon", "--due", "next week")
        self.refused("add", "todo", "Soon", "--due", "none")
        self.assertEqual(self.section("asks"), [])

    def test_an_item_from_a_source_holds_a_line_and_a_link(self):
        self.refused("add", "todo", "Reply to Kari", "--source", "slack", "--ref", "C1/1")
        self.refused("add", "todo", "Reply to Kari", "--source", "slack", "--ref", "C1/1", "--link", LINK,
                     "--text", "The whole message, which the agenda doesn't keep")
        self.add("todo", "Answer Q2 in the Amedia goal", "--source", "goal", "--ref", "amedia/Q2")
        self.assertEqual(self.section("sessions"), ["Answer Q2 in the Amedia goal"])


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

    def test_a_snoozed_item_is_listed_apart_until_its_time(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("snooze", item, "2026-12-02T13:00")
        self.assertEqual(self.section("asks"), [])
        view = self.ok("view")
        self.assertEqual([i["title"] for i in view["snoozed"]], ["Renew the certificate"])
        self.assertEqual(view["counts"]["snoozed"], 1)
        self.assertEqual(self.section("asks", now=at("13:00")), ["Renew the certificate"])

    def test_snoozing_until_none_wakes_an_item(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("snooze", item, "2026-12-03")
        self.ok("snooze", item, "none")
        self.assertEqual(self.section("asks"), ["Renew the certificate"])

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

    def test_a_ref_on_one_item_cannot_be_attached_to_another(self):
        self.from_slack("todo", "Reply to Kari", "C1/1")
        other = self.add("todo", "Call the bank")
        self.assertIn("C1/1", self.refused("attach", other, "--source", "slack", "--ref", "C1/1", "--link", LINK))

    def test_watch_topics(self):
        self.ok("watch", "Amedia paywall")
        self.ok("watch", "Label sizing")
        self.ok("unwatch", "Label sizing")
        self.assertEqual(self.ok("view")["watch"], ["Amedia paywall"])


class Sweeps(AgendaTestCase):
    def test_apply_adds_merges_and_records_the_sources(self):
        kari = self.from_slack("todo", "Reply to Kari", "C1/1")
        result = self.apply({
            "swept": {"slack": {"ok": True, "readUpTo": at("08:58")},
                      "mail": {"ok": False, "error": "the connector needs signing in"}},
            "add": [
                {"kind": "heads-up", "title": "Deploy freeze on Friday", "source": "slack", "ref": "C2/9", "link": LINK},
                {"kind": "todo", "title": "Reply to Kari, again", "source": "slack", "ref": "C1/1", "link": LINK},
            ],
        })
        self.assertEqual(len(result["added"]), 1)
        self.assertEqual(result["merged"], [kari])
        view = self.ok("view")
        self.assertEqual(self.section("headsUps"), ["Deploy freeze on Friday"])
        self.assertEqual(view["failing"], ["mail"])
        self.assertEqual(view["sources"]["mail"]["error"], "the connector needs signing in")
        self.assertEqual(view["sources"]["slack"]["readUpTo"], at("08:58"))

    def test_a_failed_sweep_keeps_what_was_read_before(self):
        self.apply({"swept": {"slack": {"ok": True}}}, now=at("08:55"))
        self.apply({"swept": {"slack": {"ok": False, "error": "rate limited"}}}, now=at("09:15"))
        slack = self.ok("view")["sources"]["slack"]
        self.assertEqual((slack["ok"], slack["readUpTo"], slack["checkedAt"]), (False, at("08:55"), at("09:15")))

    def test_a_source_counts_its_failures_in_a_row(self):
        failed = [self.apply({"swept": {"slack": {"ok": False, "error": "rate limited"}, "linear": {"ok": True}}},
                             now=at(minute))["failed"] for minute in ("09:00", "09:15")]
        self.assertEqual(failed, [{"slack": 1}, {"slack": 2}])
        self.assertEqual(self.ok("view")["sources"]["slack"]["failures"], 2)
        self.apply({"swept": {"slack": {"ok": True}}}, now=at("09:30"))
        self.assertEqual(self.ok("view")["sources"]["slack"]["failures"], 0)

    def test_a_sweep_moves_an_event_it_added(self):
        meeting = {"kind": "event", "title": "Design review", "source": "calendar", "ref": "evt-1", "link": LINK,
                   "start": "2026-12-02T10:00", "end": "2026-12-02T11:00"}
        added = self.apply({"add": [meeting]})["added"][0]
        result = self.apply({"add": [dict(meeting, start="2026-12-02T14:00", end="2026-12-02T15:00")]})
        self.assertEqual(result["merged"], [added])
        self.assertEqual(self.item(added)["start"], at("14:00"))
        self.assertIn("start", self.ok("view")["log"][0]["what"])

    def test_a_note_to_self_keeps_its_reminder_and_url(self):
        jot = {"kind": "todo", "title": "Call Kari", "source": "slack", "ref": "D01/5.0", "link": LINK,
               "remind": "2026-12-02T10:00"}
        saved = {"kind": "link", "title": "Atex docs", "source": "slack", "ref": "D01/6.0", "link": LINK,
                 "url": "https://atex.example/docs"}
        todo, link = self.apply({"add": [jot, saved]})["added"]
        self.ok("edit", todo, "--remind", at("11:00"))
        self.apply({"add": [jot]})
        self.assertEqual(self.item(todo)["remind"], at("11:00"))
        self.assertEqual(self.item(link)["url"], "https://atex.example/docs")

    def test_one_new_ask_seen_in_two_sources(self):
        result = self.apply({"add": [{"kind": "todo", "title": "Reply about the deploy", "source": "slack",
                                      "ref": "C1/5", "link": LINK,
                                      "also": [{"source": "linear", "ref": "ATE-5", "link": LINK}]}]})
        closed = self.apply({"close": [{"source": "linear", "ref": "ATE-5", "reason": "ATE-5 was closed"}]})
        self.assertEqual(closed["closed"], result["added"])

    def test_a_dismissed_heads_up_stays_dismissed(self):
        freeze = {"kind": "heads-up", "title": "Deploy freeze on Friday", "source": "slack", "ref": "C2/9",
                  "link": LINK}
        item = self.apply({"add": [freeze]})["added"][0]
        self.ok("dismiss", item)
        self.assertEqual(self.apply({"add": [freeze]})["ignored"], [item])
        self.assertEqual(self.section("headsUps"), [])

    def test_a_source_closes_its_item_and_says_why(self):
        kari = self.from_slack("todo", "Reply to Kari", "C1/1")
        self.apply({"attach": [{"id": kari, "source": "linear", "ref": "ATE-1", "link": LINK}]})
        result = self.apply({"close": [{"source": "linear", "ref": "ATE-1", "reason": "ATE-1 was closed"}]})
        self.assertEqual(result["closed"], [kari])
        self.assertEqual(self.section("asks"), [])
        self.assertIn("ATE-1 was closed", self.ok("view")["log"][0]["what"])

    def test_a_press_during_a_sweep_does_not_drop_it(self):
        done = self.from_slack("todo", "Reply to Kari", "C1/1")
        gone = self.from_slack("todo", "Reply to Per", "C1/2")
        self.ok("done", done)
        self.ok("delete", gone)
        result = self.apply({
            "attach": [{"id": done, "source": "linear", "ref": "ATE-1", "link": LINK},
                       {"id": gone, "source": "linear", "ref": "ATE-2", "link": LINK}],
            "add": [{"kind": "todo", "title": "Review ATE-3", "source": "linear", "ref": "ATE-3", "link": LINK}],
        })
        self.assertEqual((result["attached"], result["skipped"], len(result["added"])), ([done], [gone], 1))

    def test_apply_never_closes_what_the_user_entered(self):
        bank = self.add("todo", "Call the bank")
        self.ok("attach", bank, "--source", "mail", "--ref", "msg-1", "--link", LINK)
        result = self.apply({"close": [{"source": "mail", "ref": "msg-1", "reason": "you answered"}]})
        self.assertEqual(result["closed"], [])
        self.assertEqual(result["skipped"], [bank])
        self.assertEqual(self.section("asks"), ["Call the bank"])

    def test_apply_changes_nothing_when_one_entry_is_bad(self):
        self.refused("apply", "-", stdin=json.dumps({
            "swept": {"slack": {"ok": True}},
            "add": [{"kind": "todo", "title": "Fine", "source": "slack", "ref": "C1/2", "link": LINK},
                    {"kind": "todo", "source": "slack", "ref": "C1/3", "link": LINK}],
        }))
        view = self.ok("view")
        self.assertEqual([item for s in view["sections"] for item in s["items"]], [])
        self.assertEqual(view["sources"], {})

    def test_a_sweep_item_keeps_no_message_text(self):
        self.refused("apply", "-", stdin=json.dumps({"add": [
            {"kind": "todo", "title": "Reply to Kari", "source": "slack", "ref": "C1/2", "link": LINK,
             "text": "The whole message"}]}))

    def test_a_bad_entry_says_where_it_is(self):
        self.assertIn("close[0]", self.refused("apply", "-", stdin=json.dumps(
            {"close": [{"source": "myspace", "ref": "1", "reason": "gone"}]})))

    def test_calendar_days_off_follow_the_calendar(self):
        december = {"from": "2026-12-01", "to": "2026-12-31"}
        self.apply({"calendarOff": dict(december, days=["2026-12-04"])})
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.assertIn("calendar", self.refused("off", "--clear", "2026-12-04"))
        self.apply({"calendarOff": dict(december, days=[])})
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])


class Reminders(AgendaTestCase):
    def test_a_reminder_is_due_once_its_time_has_come(self):
        item = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.assertEqual(self.ok("due", now=at("13:59")), [])
        due = self.ok("due", now=at("14:00"))
        self.assertEqual([(r["id"], r["late"]) for r in due], [(item, False)])
        self.ok("reminded", item, now=at("14:00"))
        self.assertEqual(self.ok("due", now=at("14:01")), [])
        self.assertEqual(self.ok("view")["log"][0]["what"], "reminded")

    def test_a_reminder_missed_while_the_session_was_down_is_late(self):
        self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.assertTrue(self.ok("due", now=at("15:00"))[0]["late"])

    def test_editing_the_reminder_sets_it_again(self):
        item = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        self.ok("reminded", item, now=at("14:00"))
        self.ok("edit", item, "--remind", "2026-12-02T16:00")
        self.assertEqual([r["id"] for r in self.ok("due", now=at("16:00"))], [item])

    def test_a_snoozed_or_closed_item_does_not_remind(self):
        snoozed = self.add("todo", "Call the bank", "--remind", "2026-12-02T14:00")
        done = self.add("todo", "Pay the invoice", "--remind", "2026-12-02T14:00")
        self.ok("snooze", snoozed, "2026-12-02T15:00")
        self.ok("done", done)
        self.assertEqual(self.ok("due", now=at("14:30")), [])
        due = self.ok("due", now=at("15:00"))
        self.assertEqual([(r["id"], r["late"]) for r in due], [(snoozed, False)])
        self.refused("reminded", done)


class Cleanup(AgendaTestCase):
    def test_a_heads_up_from_a_source_expires_after_three_working_days(self):
        item = self.from_slack("heads-up", "Deploy freeze on Friday", "C2/9", now=at("10:00", "2026-12-03"))
        self.assertEqual(self.ok("prune", now=at("12:00", "2026-12-07"))["expired"], [])
        self.assertEqual(self.ok("prune", now=at("10:00", "2026-12-08"))["expired"], [item])
        self.assertEqual(self.section("headsUps", now=at("10:00", "2026-12-08")), [])

    def test_a_heads_up_the_user_entered_stays_until_dismissed(self):
        self.add("heads-up", "Kari is away next week", now=at("10:00", "2026-12-03"))
        self.assertEqual(self.ok("prune", now=at("10:00", "2026-12-10"))["expired"], [])
        self.assertEqual(self.section("headsUps", now=at("10:00", "2026-12-10")), ["Kari is away next week"])

    def test_closed_items_go_after_thirty_days_and_notes_stay(self):
        item = self.add("todo", "Renew the certificate")
        self.ok("done", item)
        self.add("note", "Ask Per about the certificate")
        self.assertEqual(self.ok("prune", now=at("09:00", "2026-12-31"))["deleted"], [])
        self.assertEqual(self.ok("prune", now=at("09:00", "2027-01-02"))["deleted"], [item])
        self.assertEqual([n["title"] for n in self.ok("view", now=at("09:00", "2027-01-02"))["notes"]],
                         ["Ask Per about the certificate"])
        self.refused("reopen", item, now=at("09:00", "2027-01-02"))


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
        self.ok("beat", now=at("10:00"))
        self.assertEqual(self.ok("view")["assistant"]["seenAt"], at("10:00"))

    def test_the_view_says_whether_the_assistant_is_up(self):
        self.assertEqual(self.ok("view")["assistant"], {"session": None, "up": False, "seenAt": None})
        self.session_file("assistant-1", DEAD_PID)
        self.ok("claim")
        self.assertFalse(self.ok("view")["assistant"]["up"])
        self.session_file("assistant-1", os.getpid())
        self.assertTrue(self.ok("view")["assistant"]["up"])


class Clock(AgendaTestCase):
    def test_a_working_morning_before_and_after_the_brief(self):
        early = self.ok("clock", now=at("07:40"))
        self.assertEqual((early["workingDay"], early["inHours"], early["briefDue"], early["quiet"]),
                         (True, True, False, False))
        self.assertTrue(self.ok("clock", now=at("07:45"))["briefDue"])
        self.ok("briefed", now=at("07:46"))
        self.assertFalse(self.ok("clock", now=at("08:00"))["briefDue"])
        self.assertTrue(self.ok("clock", now=at("07:45", "2026-12-03"))["briefDue"])

    def test_the_brief_covers_since_the_last_working_day_ended(self):
        self.assertEqual(self.ok("clock")["briefSince"], at("18:00", "2026-12-01"))
        self.assertEqual(self.ok("clock", now=at("07:45", "2026-12-07"))["briefSince"], at("18:00", "2026-12-04"))

    def test_a_late_brief_is_still_due(self):
        self.assertTrue(self.ok("clock", now=at("11:00"))["briefDue"])

    def test_evenings_are_quiet(self):
        evening = self.ok("clock", now=at("19:00"))
        self.assertEqual((evening["inHours"], evening["quiet"]), (False, True))

    def test_holidays_weekends_and_days_off_are_not_working_days(self):
        for now in (at("09:00", "2026-05-14", "+02:00"), at("09:00", "2026-12-05")):  # Ascension Day, a Saturday
            clock = self.ok("clock", now=now)
            self.assertEqual((clock["workingDay"], clock["briefDue"], clock["quiet"]), (False, False, True), now)
        self.ok("off", "2026-12-04")
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.ok("off", "--clear", "2026-12-04")
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])

    def test_a_span_of_days_off(self):
        self.ok("off", "2026-12-21", "2026-12-23")
        self.assertEqual([self.ok("clock", now=at("09:00", f"2026-12-{d}"))["workingDay"] for d in (18, 21, 23, 24)],
                         [True, False, False, True])
        self.refused("off", "2026-01-01", "2028-01-01")


class PaneCalendar(AgendaTestCase):
    """What the pane's When column draws: the holidays and days off around the months it shows, whether now is
    working hours, and the events in that span."""

    def test_the_span_runs_from_last_month_to_the_end_of_next_month(self):
        calendar = self.ok("view")["calendar"]
        self.assertEqual((calendar["from"], calendar["to"]), ("2026-11-01", "2027-01-31"))

    def test_holidays_have_their_names_and_days_off_are_listed(self):
        self.ok("off", "2026-12-21", "2026-12-23")
        self.ok("off", "2027-03-01")
        calendar = self.ok("view")["calendar"]
        self.assertEqual(calendar["holidays"], {"2026-12-25": "Christmas Day", "2026-12-26": "Boxing Day",
                                                "2027-01-01": "New Year's Day"})
        self.assertEqual(calendar["daysOff"], ["2026-12-21", "2026-12-22", "2026-12-23"])

    def test_now_is_working_hours_quiet_hours_or_a_day_off(self):
        self.ok("off", "2026-12-04")
        self.assertEqual(self.ok("view")["calendar"]["hours"], "working")
        self.assertEqual(self.ok("view", now=at("19:00"))["calendar"]["hours"], "quiet")
        self.assertEqual(self.ok("view", now=at("10:00", "2026-12-05"))["calendar"]["hours"], "quiet")
        self.assertEqual(self.ok("view", now=at("10:00", "2026-12-04"))["calendar"]["hours"], "dayOff")

    def test_the_events_in_the_span(self):
        review = self.add("event", "Design review", "--start", at("13:00", "2026-12-10"),
                          "--end", at("14:00", "2026-12-10"))
        self.add("event", "Far off", "--start", at("13:00", "2027-03-10"))
        self.assertEqual(self.ok("view")["calendar"]["events"], [
            {"id": review, "title": "Design review", "start": at("13:00", "2026-12-10"),
             "end": at("14:00", "2026-12-10"), "calendars": []},
        ])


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

    def test_the_brief_comes_in_working_hours(self):
        self.configure(brief="07:00")
        self.assertIn("brief", self.refused("view"))
        self.configure(brief="18:00")
        self.assertIn("brief", self.refused("view"))

    def test_the_sweep_period_divides_the_hour(self):
        self.configure(sweepMinutes=25)
        self.assertIn("sweepMinutes", self.refused("view"))
        self.configure(sweepMinutes=20)
        self.assertEqual(self.ok("config")["settings"]["sweepMinutes"], 20)

    def test_sources_are_the_ones_sweeps_read(self):
        self.assertEqual(self.ok("config")["settings"]["sources"], ["slack", "linear", "mail", "calendar"])
        for sources in (["slack", "teams"], ["session"], ["slack", "slack"]):
            self.configure(sources=sources)
            self.assertIn("sources", self.refused("view"))
        self.configure(sources=["slack", "linear"])
        self.assertEqual(self.ok("config")["settings"]["sources"], ["slack", "linear"])

    def test_the_users_slack_ids(self):
        self.configure(slack={"userId": "U01", "selfDm": "D01"})
        self.assertEqual(self.ok("config")["settings"]["slack"], {"userId": "U01", "selfDm": "D01"})
        self.configure(slack={"user": "U01"})
        self.assertIn("slack", self.refused("view"))

    def test_settings_change_the_clock(self):
        self.config.write_text(json.dumps({"timezone": "Europe/London", "hours": {"start": "09:00", "end": "17:30"},
                                           "brief": "09:15"}))
        clock = self.ok("clock", now=at("09:10", offset="+00:00"))
        self.assertEqual((clock["inHours"], clock["briefDue"]), (True, False))
        self.assertEqual(clock["now"], at("09:10", offset="+00:00"))

    def test_an_ics_calendar_replaces_the_built_in_one(self):
        ics = Path(self.tmp.name) / "holidays.ics"
        ics.write_text("BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261204\r\nSUMMARY:Company day\r\n"
                       "END:VEVENT\r\nEND:VCALENDAR\r\n")
        self.config.write_text(json.dumps({"holidays": {"ics": str(ics)}}))
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-05-14", "+02:00"))["workingDay"])
        self.config.write_text(json.dumps({"holidays": {"country": "NO", "ics": ics.as_uri()}}))
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-05-14", "+02:00"))["workingDay"])


if __name__ == "__main__":
    unittest.main()
