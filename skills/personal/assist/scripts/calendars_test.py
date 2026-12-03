#!/usr/bin/env python3
"""Tests for the user's calendars, which the heartbeat reads from published links: the settings, the merged copy a
view reads, and the items and days off a tick makes of them.

python3 calendars_test.py (testbase.py says how each test runs). The links are file URLs to calendars each test
writes, in the shapes ics_test.py gives Outlook and iCloud, so no test reaches the network.
"""
from __future__ import annotations

import json
import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import calendars  # noqa: E402
from ics_test import icloud, outlook, windows  # noqa: E402
from testbase import TODAY, AgendaTestCase, at  # noqa: E402

OSLO = ZoneInfo("Europe/Oslo")
REVIEW = f"UID:evt-review\nSUMMARY:Design review\nDTSTART{windows('20261203T100000')}\n" \
         f"DTEND{windows('20261203T110000')}\n"
DINNER = "UID:A1\nSUMMARY:Dinner\nDTSTART;TZID=Europe/Oslo:20261205T180000\nDTEND;TZID=Europe/Oslo:20261205T210000\n"
LATER = f"UID:evt-later\nSUMMARY:Year planning\nDTSTART{windows('20261221T100000')}\n"


def off(day: str, uid: str = "evt-off") -> str:
    return (f"UID:{uid}\nSUMMARY:Off\nDTSTART;VALUE=DATE:{day}\nDTEND;VALUE=DATE:{int(day) + 1}\n"
            "X-MICROSOFT-CDO-BUSYSTATUS:OOF\nX-MICROSOFT-CDO-ALLDAYEVENT:TRUE\n")


class CalendarTestCase(AgendaTestCase):
    def setUp(self):
        super().setUp()
        self.published = self.root / "published"
        self.published.mkdir()
        self.publish("work", REVIEW)
        self.publish("family", DINNER)
        self.read_from("work", "family")
        self.become_assistant()
        self.ok("heartbeat", "recurring", "--cron-id", "c1")
        self.ok("briefed")

    def link(self, label: str) -> str:
        return (self.published / f"{label}.ics").as_uri()

    def publish(self, label: str, *events: str) -> None:
        shape = outlook if label == "work" else icloud
        (self.published / f"{label}.ics").write_text(shape(*events), newline="")

    def read_from(self, *labels: str, **settings) -> None:
        self.configure(sources=[], calendars=[{"label": label, "ics": self.link(label), **({"work": True}
                                               if label == "work" else {})} for label in labels], **settings)

    def tick(self, now: str = TODAY) -> dict:
        result = self.run_agenda("tick", now=now)
        self.assertIn(result.returncode, (0, 10), result.stderr)
        return json.loads(result.stdout)

    def events(self, now: str = TODAY) -> list[str]:
        return self.section("today", now) + self.section("upcoming", now)

    def window(self, first: str, last: str) -> list[dict]:
        return calendars.window(datetime.fromisoformat(first).replace(tzinfo=OSLO),
                                datetime.fromisoformat(last).replace(tzinfo=OSLO), self.root / "state")


class Items(CalendarTestCase):
    def test_events_in_the_next_14_days_become_items(self):
        self.publish("work", REVIEW, LATER)
        self.tick()
        self.assertEqual(self.events(), ["Design review", "Dinner"])
        review = self.ok("view")["sections"][6]["items"][0]
        self.assertEqual((review["start"], review["end"], review["sources"]),
                         (at("10:00", "2026-12-03"), at("11:00", "2026-12-03"),
                          [{"source": "calendar", "ref": "evt-review"}]))

    def test_an_event_already_over_is_no_item(self):
        self.publish("work", "UID:early\nSUMMARY:Breakfast\nDTSTART;TZID=Europe/Berlin:20261202T070000\n"
                             "DTEND;TZID=Europe/Berlin:20261202T080000\n")
        self.tick()
        self.assertEqual(self.events(), ["Dinner"])

    def test_a_repeat_is_an_item_for_each_occurrence_in_the_next_14_days(self):
        self.publish("work", "UID:standup\nSUMMARY:Stand-up\nRRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;WKST=MO\n"
                             f"DTSTART{windows('20261102T091500')}\nDTEND{windows('20261102T093000')}\n")
        self.publish("family")
        self.tick()
        days = [item["start"][:10] for item in self.ok("view")["sections"][1]["items"]
                + self.ok("view")["sections"][6]["items"]]
        self.assertEqual(days, ["2026-12-02", "2026-12-03", "2026-12-04", "2026-12-07", "2026-12-08", "2026-12-09",
                                "2026-12-10", "2026-12-11", "2026-12-14", "2026-12-15"])

    def test_an_event_in_two_calendars_is_one_event_with_both_labels(self):
        shared = "UID:shared-1\nSUMMARY:Board meeting\nDTSTART:20261204T120000Z\nDTEND:20261204T140000Z\n"
        self.publish("work", shared)
        self.publish("family", shared)
        self.tick()
        self.assertEqual(self.events(), ["Board meeting"])
        [event] = self.window("2026-12-04T00:00", "2026-12-05T00:00")
        self.assertEqual(event, {"id": "shared-1", "title": "Board meeting", "start": at("13:00", "2026-12-04"),
                                 "end": at("15:00", "2026-12-04"), "allDay": False, "labels": ["work", "family"]})

    def test_a_moved_or_renamed_event_changes_its_item(self):
        self.tick()
        self.publish("work", REVIEW.replace("20261203T1", "20261204T1").replace("Design review", "Design review 2"))
        self.tick(at("09:15"))
        self.assertEqual(self.events(at("09:15")), ["Design review 2", "Dinner"])
        self.assertEqual(self.ok("view", now=at("09:15"))["sections"][6]["items"][0]["start"],
                         at("10:00", "2026-12-04"))

    def test_an_event_moved_past_the_14_days_keeps_its_item_in_step(self):
        self.tick()
        self.publish("work", REVIEW.replace("20261203T1", "20261221T1"))
        self.tick(at("09:15"))
        self.assertEqual(self.ok("view", now=at("09:15"))["sections"][6]["items"][1]["start"],
                         at("10:00", "2026-12-21"))

    def test_an_event_moved_later_without_an_end_moves_its_item(self):
        self.tick()
        self.publish("work", f"UID:evt-review\nSUMMARY:Design review\nDTSTART{windows('20261203T150000')}\n")
        self.tick(at("09:15"))
        review = self.ok("view", now=at("09:15"))["sections"][6]["items"][0]
        self.assertEqual((review["start"], review["end"]), (at("15:00", "2026-12-03"), at("16:00", "2026-12-03")))

    def test_an_event_back_in_the_calendar_opens_its_item_again(self):
        self.tick()
        self.publish("work")
        self.tick(at("09:15"))
        self.publish("work", REVIEW)
        self.tick(at("09:30"))
        self.assertEqual(self.events(at("09:30")), ["Design review", "Dinner"])

    def test_an_event_that_left_the_calendar_closes_its_item(self):
        self.tick()
        self.publish("work")
        self.tick(at("09:15"))
        self.assertEqual(self.events(at("09:15")), ["Dinner"])
        self.assertEqual(self.ok("view", now=at("09:15"))["log"][0]["what"], "closed: removed from your calendar")

    def test_a_dismissed_event_stays_dismissed(self):
        self.tick()
        review = self.ok("view")["sections"][6]["items"][0]["id"]
        self.ok("dismiss", review)
        self.tick(at("09:15"))
        self.assertEqual(self.events(at("09:15")), ["Dinner"])

    def test_the_calendars_are_read_about_once_a_period(self):
        self.tick()
        self.publish("work")
        self.tick(at("09:05"))
        self.assertEqual(self.events(at("09:05")), ["Design review", "Dinner"])
        self.tick(at("09:08"))
        self.assertEqual(self.events(at("09:08")), ["Dinner"])

    def test_a_calendar_added_to_the_settings_is_read_at_the_next_beat(self):
        self.read_from("work")
        self.tick()
        self.read_from("work", "family")
        self.tick(at("09:01"))
        self.assertEqual(self.events(at("09:01")), ["Design review", "Dinner"])


class Failures(CalendarTestCase):
    def test_a_calendar_that_cannot_be_read_closes_nothing_and_is_told_the_second_time(self):
        (self.published / "family.ics").unlink()
        self.assertNotIn("failing", self.tick())
        self.publish("work")
        doc = self.tick(at("09:15"))
        self.assertEqual(self.events(at("09:15")), ["Design review"])
        self.assertEqual(doc["failing"], ["calendar: family: No such file or directory"])
        self.assertEqual(self.ok("view", now=at("09:15"))["failing"], ["calendar"])

    def test_two_calendars_failing_once_each_are_not_told(self):
        (self.published / "work.ics").unlink()
        self.tick()
        self.publish("work", REVIEW)
        (self.published / "family.ics").unlink()
        self.assertNotIn("failing", self.tick(at("09:15")))
        failing = self.tick(at("09:30"))["failing"]
        self.assertEqual(len(failing), 1)
        self.assertTrue(failing[0].startswith("calendar: family: No such file or directory; the copy read at "))

    def test_a_reading_the_agenda_refuses_fails_without_stopping_the_beat(self):
        self.tick()
        file = self.root / "state" / "calendars.json"
        reading = json.loads(file.read_text())
        reading["readAt"] = at("09:01")
        reading["events"].append({"id": "bad", "title": "Bad", "start": "soon", "end": "later", "allDay": False,
                                  "labels": ["work"]})
        file.write_text(json.dumps(reading))
        self.tick(at("09:02"))
        calendar = self.ok("view", now=at("09:02"))["sources"]["calendar"]
        self.assertFalse(calendar["ok"])
        self.assertIn("soon", calendar["error"])

    def test_the_last_good_copy_stands_in_when_a_fetch_fails(self):
        self.tick()
        (self.published / "family.ics").unlink()
        self.publish("work")
        self.tick(at("09:15"))
        self.assertEqual(self.events(at("09:15")), ["Dinner"])
        error = self.ok("view", now=at("09:15"))["sources"]["calendar"]["error"]
        self.assertTrue(error.startswith("family: No such file or directory; the copy read at "), error)
        self.assertEqual([e["title"] for e in self.window("2026-12-05T00:00", "2026-12-06T00:00")], ["Dinner"])

    def test_what_isnt_a_calendar_is_a_failure(self):
        (self.published / "family.ics").write_text("<html>Sign in</html>")
        self.tick()
        self.assertEqual(self.ok("view")["sources"]["calendar"]["error"],
                         "family: what the link serves isn't a calendar")

    def test_a_reading_again_clears_the_failure(self):
        (self.published / "family.ics").unlink()
        self.tick()
        self.publish("family", DINNER)
        self.tick(at("09:15"))
        self.assertEqual(self.ok("view", now=at("09:15"))["sources"]["calendar"]["ok"], True)


    def test_calendars_taken_out_of_the_settings_leave_no_failure_or_days_off(self):
        (self.published / "family.ics").unlink()
        self.publish("work", off("20261204"))
        self.tick()
        self.read_from()
        self.tick(at("09:15"))
        view = self.ok("view", now=at("09:15"))
        self.assertEqual((view["failing"], "calendar" in view["sources"]), ([], False))
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.assertFalse((self.root / "state" / "calendars.json").exists())

    def test_a_damaged_copy_of_the_reading_is_read_again(self):
        self.tick()
        (self.root / "state" / "calendars.json").write_text('{"events": []}')
        self.publish("work")
        self.tick(at("09:01"))
        self.assertEqual(self.events(at("09:01")), ["Dinner"])


class DaysOff(CalendarTestCase):
    def test_out_of_office_days_in_the_work_calendar_are_days_off(self):
        self.read_from("family", "work")
        self.publish("work", off("20261204"))
        self.publish("family", off("20261207", "family-off"))
        self.tick()
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-12-07"))["workingDay"])
        self.assertIn("calendar", self.refused("off", "--clear", "2026-12-04"))
        self.publish("work")
        self.tick(at("09:15"))
        self.assertTrue(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])

    def test_a_day_off_read_in_the_evening_moves_the_morning_beat(self):
        self.publish("work", off("20261203"))
        self.assertEqual(self.tick(at("18:30"))["heartbeat"]["at"], at("07:30", "2026-12-04"))

    def test_a_work_calendar_that_cannot_be_read_leaves_the_days_off(self):
        self.publish("work", off("20261204"))
        self.tick()
        (self.published / "work.ics").unlink()
        (self.root / "state" / "calendars").rename(self.root / "copies-gone")
        self.tick(at("09:15"))
        self.assertFalse(self.ok("clock", now=at("09:00", "2026-12-04"))["workingDay"])


class Window(CalendarTestCase):
    def test_a_view_reads_the_events_of_any_day_from_last_month_to_the_next(self):
        self.publish("work", REVIEW, LATER, off("20261228"),
                     f"UID:nov\nSUMMARY:Retro\nDTSTART{windows('20261102T140000')}\n",
                     f"UID:jan\nSUMMARY:Kick-off\nDTSTART{windows('20270129T090000')}\n",
                     f"UID:feb\nSUMMARY:Too far\nDTSTART{windows('20270201T090000')}\n")
        self.tick()
        self.assertEqual([e["title"] for e in self.window("2026-10-01T00:00", "2027-03-01T00:00")],
                         ["Retro", "Design review", "Dinner", "Year planning", "Off", "Kick-off"])
        [holiday] = self.window("2026-12-28T12:00", "2026-12-28T13:00")
        self.assertEqual((holiday["start"], holiday["end"], holiday["allDay"]), ("2026-12-28", "2026-12-28", True))

    def test_the_pane_draws_each_event_once_with_its_calendars(self):
        shared = "UID:shared-1\nSUMMARY:Board meeting\nDTSTART:20261204T120000Z\nDTEND:20261204T140000Z\n"
        self.publish("work", REVIEW, LATER, shared)
        self.publish("family", DINNER, shared)
        self.tick()
        self.add("event", "Dentist", "--start", at("08:00", "2026-12-07"))
        view = self.ok("view")
        events = view["span"]["events"]
        self.assertEqual([(e["title"], e["calendars"]) for e in events], [
            ("Design review", ["work"]), ("Board meeting", ["work", "family"]), ("Dinner", ["family"]),
            ("Dentist", []), ("Year planning", ["work"])])
        self.assertEqual(events[0]["id"], view["sections"][6]["items"][0]["id"])
        self.assertEqual(events[-1], {"id": "evt-later", "title": "Year planning", "start": at("10:00", "2026-12-21"),
                                      "calendars": ["work"]})

    def test_before_the_first_reading_there_is_nothing(self):
        self.assertEqual(self.window("2026-12-01T00:00", "2027-01-01T00:00"), [])

    def test_reading_the_calendars_now_says_what_each_holds(self):
        result = self.run_agenda("calendars")
        self.assertEqual(result.returncode, 0, result.stderr)
        doc = json.loads(result.stdout)
        self.assertEqual(doc["calendars"], [{"label": "work", "work": True, "ok": True, "events": 1},
                                            {"label": "family", "ok": True, "events": 1}])
        self.assertEqual((doc["from"], doc["to"], doc["events"], doc["daysOff"]),
                         ("2026-11-01", "2027-01-31", 2, []))
        self.assertNotIn(str(self.published), result.stdout)


STANDUP = ("UID:standup\nSUMMARY:Stand-up\nRRULE:FREQ=WEEKLY;BYDAY=MO,TU,WE,TH,FR;WKST=MO\n"
           f"DTSTART{windows('20261102T091500')}\nDTEND{windows('20261102T093000')}\n")


class Judging(CalendarTestCase):
    """The sweep's judge marks each event once: routine or not, and the open item or current work it relates to."""

    def setUp(self):
        super().setUp()
        self.publish("work", REVIEW, LATER, STANDUP)
        self.tick()
        self.notes = self.add("todo", "Prepare the notes for the design review")

    def sweep(self, now: str = TODAY) -> tuple[Path, dict]:
        made = self.ok("sweep-input", "slack", now=now)
        return Path(made["dir"]), json.loads((Path(made["dir"]) / "input.json").read_text())

    def judge(self, folder: Path, *marks: dict, now: str = TODAY) -> dict:
        (folder / "result.json").write_text(json.dumps({"swept": {"slack": {"ok": True}}, "events": list(marks)}))
        return self.ok("apply", str(folder / "result.json"), now=now)

    def marked(self, now: str = TODAY) -> dict[str, dict]:
        return {e["title"]: {k: e[k] for k in ("routine", "related", "work") if k in e}
                for e in self.ok("view", now=now)["span"]["events"]}

    def test_the_judge_sees_each_event_and_each_series_once_with_the_open_items(self):
        folder, given = self.sweep()
        self.assertEqual([(e["id"], e["title"], e.get("repeats", False)) for e in given["events"]], [
            ("standup", "Stand-up", True), ("evt-review", "Design review", False), ("A1", "Dinner", False),
            ("evt-later", "Year planning", False)])
        self.assertEqual(given["relatable"], [{"id": self.notes, "kind": "todo",
                                               "title": "Prepare the notes for the design review"}])
        result = self.judge(folder, {"id": "standup", "routine": True},
                            {"id": "evt-review", "routine": False, "related": self.notes},
                            {"id": "evt-later", "routine": False, "work": "orion-ready"},
                            {"id": "A1", "routine": False})
        self.assertEqual(result["marked"], ["standup", "evt-review", "evt-later", "A1"])
        self.assertEqual(self.ok("sweep-input", "slack")["events"], 0)

        marks = self.marked()
        self.assertEqual(marks["Stand-up"], {"routine": True})
        self.assertEqual(marks["Design review"], {"related": self.notes})
        self.assertEqual((marks["Year planning"], marks["Dinner"]), ({"work": "orion-ready"}, {}))
        journaled = json.loads((self.root / "state" / "journal.jsonl").read_text().splitlines()[-1])
        self.assertEqual(journaled["events"][1], {"id": "evt-review", "routine": False, "related": self.notes})

    def test_no_events_to_judge_leaves_the_input_as_it_was(self):
        folder, _ = self.sweep()
        self.judge(folder, *({"id": key, "routine": False} for key in ("standup", "evt-review", "A1", "evt-later")))
        made = self.ok("sweep-input", "slack")
        given = json.loads((Path(made["dir"]) / "input.json").read_text())
        self.assertEqual((made["events"], "events" in given, "relatable" in given), (0, False, False))

    def test_a_renamed_event_is_judged_again(self):
        folder, _ = self.sweep()
        self.judge(folder, {"id": "evt-review", "routine": False, "related": self.notes})
        self.publish("work", REVIEW.replace("Design review", "Design review: report builder"), LATER, STANDUP)
        self.tick(at("10:00"))
        self.assertIn("Design review: report builder", [e["title"] for e in self.sweep(at("10:05"))[1]["events"]])

    def test_an_event_already_over_is_not_judged(self):
        titles = [e["title"] for e in self.sweep(at("11:00", "2026-12-03"))[1]["events"]]
        self.assertNotIn("Design review", titles)

    def test_the_judge_marks_only_what_it_was_given_and_names_only_items_that_exist(self):
        folder, _ = self.sweep()
        for marks, why in (({"id": "nope", "routine": False}, "no event the sweep's input gave the judge"),
                           ({"id": "A1", "routine": "no"}, "routine is true or false"),
                           ({"id": "A1", "routine": False, "related": "999"}, "related names no item the sweep"),
                           ({"id": "A1", "routine": False, "work": "x" * 61}, "at most 60 characters")):
            (folder / "result.json").write_text(json.dumps({"events": [marks]}))
            self.assertIn(why, self.refused("apply", str(folder / "result.json")))
        self.assertIn("no event the sweep's input gave",
                      self.refused("apply", "-", stdin=json.dumps({"events": [{"id": "A1", "routine": True}]})))

    def test_an_item_closed_is_no_longer_named(self):
        folder, _ = self.sweep()
        self.judge(folder, {"id": "evt-review", "routine": False, "related": self.notes})
        self.ok("done", self.notes)
        self.assertEqual(self.marked()["Design review"], {})

    def test_a_series_judged_once_whatever_its_moved_occurrence_is_called(self):
        moved = ("UID:standup\nRECURRENCE-ID" + windows("20261204T091500") + "\nSUMMARY:Stand-up with demo\n"
                 f"DTSTART{windows('20261204T100000')}\nDTEND{windows('20261204T103000')}\n")
        self.publish("work", REVIEW, LATER, STANDUP, moved)
        self.tick(at("10:00"))
        folder, given = self.sweep(at("10:05"))
        self.assertEqual([e["title"] for e in given["events"] if e["id"] == "standup"], ["Stand-up"])
        self.judge(folder, *({"id": e["id"], "routine": True} for e in given["events"]), now=at("10:05"))
        for hour in ("10:20", "10:35"):
            self.assertEqual(self.ok("sweep-input", "slack", now=at(hour))["events"], 0)

    def test_an_event_the_judge_leaves_out_is_offered_no_more(self):
        folder, _ = self.sweep()
        self.judge(folder, {"id": "standup", "routine": True})
        self.assertEqual(self.ok("sweep-input", "slack")["events"], 0)
        self.assertEqual(self.marked()["Dinner"], {})

    def test_a_failed_sweep_marks_nothing(self):
        folder, _ = self.sweep()
        (folder / "failed.json").write_text(json.dumps({"swept": {"slack": {"ok": False, "error": "down"}}}))
        self.ok("apply", str(folder / "failed.json"))
        self.assertEqual(self.ok("sweep-input", "slack")["events"], 4)

    def test_an_item_deleted_during_the_sweep_is_named_no_more_and_the_rest_applies(self):
        folder, _ = self.sweep()
        self.ok("delete", self.notes)
        (folder / "result.json").write_text(json.dumps({
            "swept": {"slack": {"ok": True}},
            "add": [{"kind": "heads-up", "title": "Kari moved the review", "source": "slack", "ref": "C1/1.1",
                     "link": "https://example.slack.com/archives/C1/p1"}],
            "events": [{"id": "evt-review", "routine": False, "related": self.notes}]}))
        self.ok("apply", str(folder / "result.json"))
        self.assertEqual(self.marked()["Design review"], {})
        self.assertIn("Kari moved the review", self.section("headsUps"))
        journaled = json.loads((self.root / "state" / "journal.jsonl").read_text().splitlines()[-1])
        self.assertEqual(journaled["events"][0], {"id": "evt-review", "routine": False})

    def test_calendars_taken_out_of_the_settings_take_their_marks(self):
        folder, _ = self.sweep()
        self.judge(folder, {"id": "evt-review", "routine": True})
        self.read_from()
        self.tick(at("10:00"))
        self.assertEqual(self.marked(at("10:00"))["Design review"], {})

    def test_a_series_gone_from_every_calendar_is_judged_afresh_when_it_comes_back(self):
        folder, _ = self.sweep()
        self.judge(folder, {"id": "A1", "routine": True})
        self.publish("family")
        self.tick(at("10:00"))
        self.publish("family", DINNER)
        self.tick(at("11:00"))
        self.assertIn("Dinner", [e["title"] for e in self.sweep(at("11:05"))[1]["events"]])


class Secrets(CalendarTestCase):
    def test_a_link_shows_only_its_host(self):
        self.configure(calendars=[{"label": "personal", "ics": "webcal://p01-caldav.icloud.com/published/2/SECRET"},
                                  {"label": "work", "ics": "https://me:SECRET@outlook.office365.com:443/owa/x.ics"}])
        result = self.run_agenda("config")
        self.assertNotIn("SECRET", result.stdout)
        self.assertEqual(json.loads(result.stdout)["settings"]["calendars"],
                         [{"label": "personal", "ics": "https://p01-caldav.icloud.com/…"},
                          {"label": "work", "ics": "https://outlook.office365.com:443/…"}])

    def test_no_link_or_description_is_kept(self):
        self.publish("work", REVIEW.replace("SUMMARY", "DESCRIPTION:Bring the SECRET numbers\nSUMMARY"))
        (self.published / "family.ics").unlink()
        self.tick()
        self.tick(at("09:15"))
        state = self.root / "state"
        for file in ("calendars.json", "agenda.json", "journal.jsonl"):
            text = (state / file).read_text()
            self.assertNotIn(str(self.published), text, file)
            self.assertNotIn("SECRET", text, file)

    def test_bad_calendar_settings_are_refused_without_the_link(self):
        link = "https://outlook.office365.com/owa/calendar/SECRET/reachcalendar.ics"
        two_at_work = [{"label": "work", "ics": link, "work": True}, {"label": "home", "ics": link, "work": True}]
        for calendars_setting, says in (
                (two_at_work, "at most one"),
                ([{"label": "work", "ics": link}, {"label": "work", "ics": link}], "label"),
                ([{"label": "work"}], "ics"),
                ([{"label": "work", "ics": "ftp://example.com/SECRET.ics"}], "webcal"),
                ([{"label": "work", "ics": "http://example.com/SECRET.ics"}], "webcal"),
                ([{"label": "work", "ics": link, "owner": "me"}], "label")):
            self.configure(calendars=calendars_setting)
            refusal = self.refused("view")
            self.assertIn(says, refusal)
            self.assertNotIn("SECRET", refusal)

    def test_the_calendar_is_no_longer_a_sweep_source(self):
        self.configure(sources=["slack", "calendar"])
        self.assertIn("calendars", self.refused("view"))

    def test_reading_needs_calendars_in_the_settings(self):
        self.configure(sources=[])
        self.assertIn("setup", self.refused("calendars"))


if __name__ == "__main__":
    unittest.main()
