#!/usr/bin/env python3
"""Tests for `agenda.py tick`, the assistant's heartbeat: what each beat tells the session to do.

python3 heartbeat_test.py (testbase.py says how each test runs).
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import LINK, TODAY, AgendaTestCase, at  # noqa: E402

EVERY_QUARTER = "4,19,34,49 * * * *"
ALL_SOURCES = ["slack", "linear", "mail", "calendar"]


class TickTestCase(AgendaTestCase):
    def setUp(self):
        super().setUp()
        self.become_assistant()

    def tick(self, now: str = TODAY, session: str | None = None) -> tuple[int, dict]:
        result = self.run_agenda("tick", now=now, session=session)
        self.assertIn(result.returncode, (0, 10), result.stderr)
        return result.returncode, json.loads(result.stdout)

    def beats(self, kind: str, cron_id: str, *args: str, now: str = TODAY) -> None:
        self.ok("heartbeat", kind, "--cron-id", cron_id, *args, now=now)

    def swept(self, *sources: str, now: str = TODAY) -> None:
        self.apply({"swept": {source: {"ok": True} for source in sources}}, now=now)


class Heartbeat(TickTestCase):
    def test_the_first_beat_asks_for_the_recurring_heartbeat(self):
        code, doc = self.tick()
        self.assertEqual(code, 10)
        self.assertEqual(doc["heartbeat"], {"make": "recurring", "cron": EVERY_QUARTER})

    def test_a_recorded_heartbeat_is_left_alone(self):
        self.beats("recurring", "c1")
        self.assertNotIn("heartbeat", self.tick(at("09:15"))[1])

    def test_an_evening_waits_for_the_next_working_morning(self):
        self.beats("recurring", "c1")
        self.assertEqual(self.tick(at("18:30"))[1]["heartbeat"],
                         {"make": "once", "at": at("07:30", "2026-12-03"), "cron": "30 7 3 12 *", "replace": "c1"})

    def test_a_weekend_waits_for_monday(self):
        self.beats("recurring", "c1", now=at("09:00", "2026-12-04"))
        self.assertEqual(self.tick(at("18:30", "2026-12-04"))[1]["heartbeat"]["at"], at("07:30", "2026-12-07"))

    def test_the_morning_beat_makes_the_recurring_heartbeat_again(self):
        self.beats("once", "c2", "--at", at("07:30", "2026-12-03"), now=at("18:30"))
        self.assertEqual(self.tick(at("07:30", "2026-12-03"))[1]["heartbeat"],
                         {"make": "recurring", "cron": EVERY_QUARTER})

    def test_a_new_day_off_moves_the_morning_beat(self):
        self.beats("once", "c2", "--at", at("07:30", "2026-12-03"), now=at("18:30"))
        self.assertNotIn("heartbeat", self.tick(at("18:40"))[1])
        self.ok("off", "2026-12-03", now=at("18:45"))
        self.assertEqual(self.tick(at("18:50"))[1]["heartbeat"],
                         {"make": "once", "at": at("07:30", "2026-12-04"), "cron": "30 7 4 12 *", "replace": "c2"})

    def test_the_heartbeat_is_made_again_before_it_expires(self):
        self.beats("recurring", "c1")
        self.assertNotIn("heartbeat", self.tick(at("09:00", "2026-12-21"))[1])
        self.assertEqual(self.tick(at("09:00", "2026-12-28"))[1]["heartbeat"],
                         {"make": "recurring", "cron": EVERY_QUARTER, "replace": "c1"})

    def test_a_short_wait_keeps_the_recurring_heartbeat(self):
        self.beats("recurring", "c1", now=at("07:00"))
        self.assertNotIn("heartbeat", self.tick(at("07:10"))[1])

    def test_the_period_follows_the_sweep_setting(self):
        self.configure(sweepMinutes=20)
        self.assertEqual(self.tick()[1]["heartbeat"]["cron"], "4,24,44 * * * *")

    def test_a_new_sweep_period_remakes_the_heartbeat(self):
        self.beats("recurring", "c1")
        self.configure(sweepMinutes=30)
        self.assertEqual(self.tick(at("09:15"))[1]["heartbeat"],
                         {"make": "recurring", "cron": "4,34 * * * *", "replace": "c1"})

    def test_a_restart_makes_the_heartbeat_and_wakes_again(self):
        self.configure(sources=[])
        self.add("todo", "Call Kari", "--remind", at("09:07"))
        self.beats("recurring", "c1")
        self.tick()
        self.ok("heartbeat", "none", now=at("09:01"))
        doc = self.tick(at("09:02"))[1]
        self.assertEqual(doc["heartbeat"], {"make": "recurring", "cron": EVERY_QUARTER})
        self.assertEqual(doc["wake"], [{"at": at("09:07"), "cron": "7 9 2 12 *"}])

    def test_a_session_that_is_not_the_assistant_is_told_to_stop(self):
        code, doc = self.tick(session="other-2")
        self.assertEqual(code, 10)
        self.assertEqual(set(doc), {"stop"})
        self.assertIn("assistant-1", doc["stop"])

    def test_only_the_assistant_records_a_heartbeat(self):
        self.assertIn("assistant-1", self.refused("heartbeat", "recurring", "--cron-id", "c9", session="other-2"))

    def test_a_beat_with_nothing_to_do_says_nothing(self):
        self.configure(sources=[])
        self.beats("recurring", "c1")
        self.ok("briefed")
        self.tick(at("09:05"))
        self.assertEqual(self.tick(at("09:20")), (0, {}))


class Reminders(TickTestCase):
    def setUp(self):
        super().setUp()
        self.configure(sources=[])
        self.beats("recurring", "c1")
        self.ok("briefed")

    def test_a_reminder_whose_time_has_come(self):
        todo = self.add("todo", "Call Kari", "--remind", at("09:10"))
        code, doc = self.tick(at("09:10"))
        self.assertEqual(code, 10)
        self.assertEqual(doc["remind"], [{"id": todo, "kind": "todo", "title": "Call Kari", "remind": at("09:10"),
                                          "late": False}])
        self.ok("reminded", todo, now=at("09:11"))
        self.assertNotIn("remind", self.tick(at("09:12"))[1])

    def test_an_event_reminder_says_when_it_starts(self):
        event = self.add("event", "Design review", "--start", at("09:15"), "--remind", at("09:05"))
        self.assertEqual(self.tick(at("09:05"))[1]["remind"],
                         [{"id": event, "kind": "event", "title": "Design review", "remind": at("09:05"),
                           "start": at("09:15"), "late": False}])

    def test_a_reminder_before_the_next_beat_gets_a_wake_once(self):
        self.add("todo", "Call Kari", "--remind", at("09:07"))
        self.add("todo", "Later", "--remind", at("09:40"))
        self.assertEqual(self.tick()[1]["wake"], [{"at": at("09:07"), "cron": "7 9 2 12 *"}])
        self.assertNotIn("wake", self.tick(at("09:01"))[1])

    def test_a_reminder_with_seconds_wakes_the_minute_after(self):
        self.add("todo", "Call Kari", "--remind", "2026-12-02T09:07:30+01:00")
        self.assertEqual(self.tick()[1]["wake"], [{"at": at("09:08"), "cron": "8 9 2 12 *"}])

    def test_reminders_overnight_wake_the_session(self):
        self.beats("once", "c2", "--at", at("07:30", "2026-12-03"), now=at("18:30"))
        self.add("todo", "Take out the bins", "--remind", at("21:00"), now=at("18:31"))
        self.assertEqual(self.tick(at("18:32"))[1]["wake"], [{"at": at("21:00"), "cron": "0 21 2 12 *"}])

    def test_a_reminder_a_minute_away_is_given_now(self):
        todo = self.add("todo", "Call Kari", "--remind", at("09:02"))
        doc = self.tick("2026-12-02T09:00:30+01:00")[1]
        self.assertEqual([r["id"] for r in doc["remind"]], [todo])
        self.assertNotIn("wake", doc)

    def test_a_new_assistant_makes_its_own_wakes(self):
        self.add("todo", "Call Kari", "--remind", at("09:07"))
        self.tick()
        self.session_file("assistant-2", os.getpid())
        self.ok("claim", "--force", session="assistant-2", now=at("09:01"))
        self.assertEqual(self.tick(at("09:02"), session="assistant-2")[1]["wake"],
                         [{"at": at("09:07"), "cron": "7 9 2 12 *"}])

    def test_a_snoozed_reminder_wakes_when_the_snooze_ends(self):
        todo = self.add("todo", "Call Kari", "--remind", at("08:50"), now=at("08:40"))
        self.ok("snooze", todo, at("09:10"), now=at("08:55"))
        self.assertEqual(self.tick()[1]["wake"], [{"at": at("09:10"), "cron": "10 9 2 12 *"}])


class Jots(TickTestCase):
    """What the user jots with the view's /jot goes to the assistant at its next beat, to read for a time."""

    def setUp(self):
        super().setUp()
        self.configure(sources=[])
        self.beats("recurring", "c1")
        self.ok("briefed")

    def test_a_jot_is_handed_to_the_assistant_once_with_when_it_was_jotted(self):
        todo = self.add("todo", "call Kari tomorrow at 10", "--jotted", now=at("23:50", "2026-12-01"))
        code, doc = self.tick(at("09:05"))
        self.assertEqual(code, 10)
        self.assertEqual(doc["jots"], [{"id": todo, "kind": "todo", "title": "call Kari tomorrow at 10",
                                        "jottedAt": at("23:50", "2026-12-01")}])
        self.assertNotIn("jots", self.tick(at("09:06"))[1])

    def test_a_long_jot_comes_with_its_words(self):
        words = "ask Ola for the allowlist review before the demo on Thursday at 13"
        waiting = self.add("waiting", "ask Ola for the allowlist review…", "--text", words, "--jotted")
        self.assertEqual(self.tick(at("09:05"))[1]["jots"],
                         [{"id": waiting, "kind": "waiting", "title": "ask Ola for the allowlist review…",
                           "jottedAt": TODAY, "text": words}])

    def test_a_jot_closed_before_the_beat_is_left_out(self):
        todo = self.add("todo", "call Kari", "--jotted")
        self.ok("done", todo)
        self.assertNotIn("jots", self.tick(at("09:05"))[1])

    def test_another_session_leaves_the_jots_for_the_assistant(self):
        todo = self.add("todo", "call Kari at 14", "--jotted")
        self.tick(session="other-2")
        self.assertEqual([jot["id"] for jot in self.tick(at("09:05"))[1]["jots"]], [todo])

    def test_a_jot_is_the_users_own(self):
        self.assertIn("the user's own", self.refused("add", "todo", "Review OPS-42", "--jotted",
                                                     "--source", "linear", "--ref", "OPS-42", "--link", LINK))

    def test_only_a_todo_or_waiting_on_is_jotted(self):
        for kind in ("note", "heads-up", "event"):
            self.assertIn("to-do or waiting-on", self.refused("add", kind, "the freeze moved", "--jotted"))


class Sweeps(TickTestCase):
    def setUp(self):
        super().setUp()
        self.beats("recurring", "c1", now=at("07:00"))
        self.ok("briefed")

    def test_every_source_is_swept_each_period_in_working_hours(self):
        self.assertEqual(self.tick()[1]["sweep"], ALL_SOURCES)
        self.swept(*ALL_SOURCES, now=at("09:02"))
        self.assertNotIn("sweep", self.tick(at("09:05"))[1])
        self.assertEqual(self.tick(at("09:15"))[1]["sweep"], ALL_SOURCES)

    def test_only_the_sources_in_the_settings(self):
        self.configure(sources=["slack", "linear"])
        self.swept("slack", now=at("08:55"))
        self.assertEqual(self.tick()[1]["sweep"], ["linear"])

    def test_no_sweeps_in_the_evening_or_at_the_weekend(self):
        self.assertNotIn("sweep", self.tick(at("19:00"))[1])
        self.assertNotIn("sweep", self.tick(at("10:00", "2026-12-05"))[1])

    def test_the_morning_brief_comes_with_the_first_sweep(self):
        doc = self.tick(at("07:45", "2026-12-03"))[1]
        self.assertEqual((doc["sweep"], doc["brief"]), (ALL_SOURCES, {"since": at("18:00")}))
        self.ok("briefed", now=at("07:50", "2026-12-03"))
        self.assertNotIn("brief", self.tick(at("08:00", "2026-12-03"))[1])

    def test_working_hours_start_before_the_brief(self):
        doc = self.tick(at("07:35", "2026-12-03"))[1]
        self.assertEqual(doc["sweep"], ALL_SOURCES)
        self.assertNotIn("brief", doc)


class SweepInput(TickTestCase):
    def test_a_sweep_starts_from_what_each_source_last_read(self):
        self.configure(slack={"userId": "U01", "selfDm": "D01"})
        self.swept("slack", now=at("08:30"))
        reply = self.from_slack("todo", "Reply to Kari", "C1/1.0")
        self.add("todo", "Renew the certificate")
        self.ok("watch", "Atex allowlist")
        made = self.ok("sweep-input", "slack", "linear")
        folder = Path(made["dir"])
        given = json.loads((folder / "input.json").read_text())
        self.assertEqual((given["now"], given["timezone"], given["slack"]), (TODAY, "Europe/Oslo",
                                                                             {"userId": "U01", "selfDm": "D01"}))
        self.assertEqual(given["sources"], {"slack": {"since": at("08:30"), "sinceUnix": 1796196600},
                                            "linear": {"since": at("18:00", "2026-12-01"), "sinceUnix": 1796144400}})
        self.assertEqual(given["open"], [{"id": reply, "kind": "todo", "title": "Reply to Kari", "createdAt": TODAY,
                                          "sources": [{"source": "slack", "ref": "C1/1.0", "link": LINK}]}])
        self.assertEqual(given["work"]["topics"], ["Atex allowlist"])
        self.assertEqual(folder.parent.stat().st_mode & 0o777, 0o700)

    def test_old_sweeps_are_deleted(self):
        old = Path(self.ok("sweep-input", "slack", now=at("09:00", "2026-11-28"))["dir"])
        self.ok("sweep-input", "slack")
        self.assertFalse(old.exists())

    def test_only_the_sources_agents_read(self):
        self.assertIn("session", self.refused("sweep-input", "session"))
        self.refused("sweep-input")


if __name__ == "__main__":
    unittest.main()
