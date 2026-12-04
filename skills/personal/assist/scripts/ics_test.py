#!/usr/bin/env python3
"""Tests for ics.py, reading a published calendar and expanding its repeats: python3 ics_test.py

The calendars are written by hand in the shapes Outlook and iCloud publish. "Today" is Wednesday 2026-12-02 in Oslo, and
the window read runs from Thursday 26 November to the end of January.
"""
from __future__ import annotations

import sys
import unittest
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ics  # noqa: E402
from windows_zones import WINDOWS_ZONES  # noqa: E402

OSLO = ZoneInfo("Europe/Oslo")
FIRST = datetime(2026, 11, 26, tzinfo=OSLO)
LAST = datetime(2027, 2, 1, tzinfo=OSLO)
UID = "040000008200E00074C5B7101A82E00800000000A0B1C2D3E4F5A6B7C8D9E0F1A2B3C4D5"

OUTLOOK_ZONE = """BEGIN:VTIMEZONE
TZID:W. Europe Standard Time
BEGIN:STANDARD
DTSTART:16010101T030000
TZOFFSETFROM:+0200
TZOFFSETTO:+0100
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=10
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:+0100
TZOFFSETTO:+0200
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=-1SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
"""

# A zone Outlook names itself, here with the United States' rules, so it can't pass for the user's own.
CUSTOM_ZONE = """BEGIN:VTIMEZONE
TZID:Customized Time Zone
BEGIN:STANDARD
DTSTART:16010101T020000
TZOFFSETFROM:-0400
TZOFFSETTO:-0500
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=1SU;BYMONTH=11
END:STANDARD
BEGIN:DAYLIGHT
DTSTART:16010101T020000
TZOFFSETFROM:-0500
TZOFFSETTO:-0400
RRULE:FREQ=YEARLY;INTERVAL=1;BYDAY=2SU;BYMONTH=3
END:DAYLIGHT
END:VTIMEZONE
"""


def outlook(*events: str, zones: str = OUTLOOK_ZONE) -> str:
    """A calendar as Outlook publishes it at "titles and locations"."""
    head = ("BEGIN:VCALENDAR\nMETHOD:PUBLISH\nPRODID:Microsoft Exchange Server 2010\nVERSION:2.0\n"
            "X-WR-CALNAME:Calendar\n")
    body = "".join(
        f"BEGIN:VEVENT\n{event}CLASS:PUBLIC\nPRIORITY:5\nDTSTAMP:20261202T080000Z\nTRANSP:OPAQUE\n"
        "SEQUENCE:0\nX-MICROSOFT-CDO-APPT-SEQUENCE:0\nX-MICROSOFT-CDO-IMPORTANCE:1\n"
        "BEGIN:VALARM\nDESCRIPTION:REMINDER\nTRIGGER;RELATED=START:-PT15M\nACTION:DISPLAY\nEND:VALARM\n"
        "END:VEVENT\n"
        for event in events)
    return (head + zones + body + "END:VCALENDAR\n").replace("\n", "\r\n")


def icloud(*events: str) -> str:
    """A calendar as iCloud publishes a public calendar."""
    head = ("BEGIN:VCALENDAR\nVERSION:2.0\nPRODID:-//Apple Inc.//iCloud Web Calendar 2614B53//EN\n"
            "X-WR-CALNAME:Personal\nCALSCALE:GREGORIAN\n")
    body = "".join(f"BEGIN:VEVENT\n{event}DTSTAMP:20261202T080000Z\nSEQUENCE:0\nEND:VEVENT\n" for event in events)
    return (head + body + "END:VCALENDAR\n").replace("\n", "\r\n")


def windows(when: str) -> str:
    return f";TZID=W. Europe Standard Time:{when}"


def read(text: str, first: datetime = FIRST, last: datetime = LAST) -> ics.Contents:
    return ics.read(text, OSLO, first, last)


def starts(text: str, first: datetime = FIRST, last: datetime = LAST) -> list[str]:
    return [event.start.isoformat() for event in read(text, first, last).events]


def oslo(day: str, clock: str) -> str:
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=OSLO).isoformat()


class Outlook(unittest.TestCase):
    def test_a_meeting_in_a_windows_zone(self):
        [event] = read(outlook(f"UID:{UID}\nSUMMARY:Design review\nLOCATION:Room 3\n"
                               f"DTSTART{windows('20261203T100000')}\nDTEND{windows('20261203T110000')}\n"
                               "X-MICROSOFT-CDO-BUSYSTATUS:BUSY\nX-MICROSOFT-CDO-ALLDAYEVENT:FALSE\n")).events
        self.assertEqual((event.id, event.series, event.title), (UID, None, "Design review"))
        self.assertEqual((event.start.isoformat(), event.end.isoformat()),
                         (oslo("2026-12-03", "10:00"), oslo("2026-12-03", "11:00")))
        self.assertEqual((event.all_day, event.out_of_office), (False, False))

    def test_every_weekday_until_a_day_with_skipped_days(self):
        feed = outlook(f"UID:{UID}\nSUMMARY:Stand-up\n"
                       "RRULE:FREQ=WEEKLY;UNTIL=20261204T080000Z;INTERVAL=1;BYDAY=MO,TU,WE,TH,FR;WKST=MO\n"
                       f"EXDATE{windows('20261202T090000,20261203T090000')}\n"
                       f"DTSTART{windows('20261130T090000')}\nDTEND{windows('20261130T091500')}\n")
        self.assertEqual(starts(feed), [oslo("2026-11-30", "09:00"), oslo("2026-12-01", "09:00"),
                                        oslo("2026-12-04", "09:00")])
        last = read(feed).events[-1]
        self.assertEqual((last.id, last.series, last.end.isoformat()),
                         (f"{UID}/2026-12-04T08:00:00Z", UID, oslo("2026-12-04", "09:15")))

    def test_a_moved_occurrence_keeps_its_id_and_a_cancelled_one_goes(self):
        feed = outlook(
            f"UID:{UID}\nSUMMARY:Planning\nRRULE:FREQ=WEEKLY;COUNT=4;INTERVAL=1;BYDAY=MO,WE;WKST=MO\n"
            f"DTSTART{windows('20261207T091500')}\nDTEND{windows('20261207T100000')}\n",
            f"UID:{UID}\nRECURRENCE-ID{windows('20261209T091500')}\nSUMMARY:Planning (moved)\n"
            f"DTSTART{windows('20261209T130000')}\nDTEND{windows('20261209T134500')}\n",
            f"UID:{UID}\nRECURRENCE-ID{windows('20261214T091500')}\nSUMMARY:Planning\nSTATUS:CANCELLED\n"
            f"DTSTART{windows('20261214T091500')}\nDTEND{windows('20261214T100000')}\n")
        events = read(feed).events
        self.assertEqual([e.start.isoformat() for e in events],
                         [oslo("2026-12-07", "09:15"), oslo("2026-12-09", "13:00"), oslo("2026-12-16", "09:15")])
        moved = events[1]
        self.assertEqual((moved.id, moved.title, moved.end.isoformat()),
                         (f"{UID}/2026-12-09T08:15:00Z", "Planning (moved)", oslo("2026-12-09", "13:45")))

    def test_occurrences_named_at_midnight_are_found_by_their_day(self):
        # Outlook names some series' moved occurrences at midnight, whatever time the series runs at.
        feed = outlook(
            f"UID:{UID}\nSUMMARY:Standup\nRRULE:FREQ=WEEKLY;COUNT=4;INTERVAL=1;BYDAY=WE;WKST=MO\n"
            f"EXDATE{windows('20261223T000000')}\n"
            f"DTSTART{windows('20261202T093000')}\nDTEND{windows('20261202T100000')}\n",
            f"UID:{UID}\nRECURRENCE-ID{windows('20261209T000000')}\nSUMMARY:Standup\n"
            f"DTSTART{windows('20261209T093000')}\nDTEND{windows('20261209T100000')}\n",
            f"UID:{UID}\nRECURRENCE-ID{windows('20261216T000000')}\nSUMMARY:Standup (Thursday)\n"
            f"DTSTART{windows('20261217T093000')}\nDTEND{windows('20261217T100000')}\n")
        self.assertEqual([(e.id, e.start.isoformat()) for e in read(feed).events],
                         [(f"{UID}/2026-12-02T08:30:00Z", oslo("2026-12-02", "09:30")),
                          (f"{UID}/2026-12-09T08:30:00Z", oslo("2026-12-09", "09:30")),
                          (f"{UID}/2026-12-16T08:30:00Z", oslo("2026-12-17", "09:30"))])

    def test_a_cancelled_meeting_is_left_out(self):
        self.assertEqual(starts(outlook(f"UID:{UID}\nSUMMARY:Canceled: Retro\nSTATUS:CANCELLED\n"
                                        f"DTSTART{windows('20261203T100000')}\n")), [])

    def test_every_other_week_counts_weeks_from_the_week_start(self):
        rule = "UID:{}\nSUMMARY:Sync\nRRULE:FREQ=WEEKLY;COUNT=4;INTERVAL=2;BYDAY=TU,SU;WKST={}\n" \
               f"DTSTART{windows('20261201T120000')}\n"
        self.assertEqual([s[:10] for s in starts(outlook(rule.format(UID, "MO")))],
                         ["2026-12-01", "2026-12-06", "2026-12-15", "2026-12-20"])
        self.assertEqual([s[:10] for s in starts(outlook(rule.format(UID, "SU")))],
                         ["2026-12-01", "2026-12-13", "2026-12-15", "2026-12-27"])

    def test_the_second_tuesday_and_the_last_weekday_by_position(self):
        second_tuesday = outlook(f"UID:a\nSUMMARY:Board\nRRULE:FREQ=MONTHLY;INTERVAL=1;BYDAY=TU;BYSETPOS=2\n"
                                 f"DTSTART{windows('20261110T140000')}\n")
        self.assertEqual([s[:10] for s in starts(second_tuesday)], ["2026-12-08", "2027-01-12"])
        last_weekday = outlook(f"UID:b\nSUMMARY:Payroll\nRRULE:FREQ=MONTHLY;BYDAY=MO,TU,WE,TH,FR;BYSETPOS=-1\n"
                               f"DTSTART{windows('20261030T080000')}\n")
        self.assertEqual([s[:10] for s in starts(last_weekday)], ["2026-11-30", "2026-12-31", "2027-01-29"])

    def test_a_day_of_the_month_and_a_count_from_before_the_window(self):
        feed = outlook(f"UID:a\nSUMMARY:Invoice\nRRULE:FREQ=MONTHLY;COUNT=2;INTERVAL=1;BYMONTHDAY=15\n"
                       f"DTSTART{windows('20261115T080000')}\n",
                       f"UID:b\nSUMMARY:Month end\nRRULE:FREQ=MONTHLY;BYMONTHDAY=-1\n"
                       f"DTSTART{windows('20261031T150000')}\n",
                       f"UID:c\nSUMMARY:The 31st\nRRULE:FREQ=MONTHLY\nDTSTART{windows('20261031T070000')}\n")
        by_id: dict[str, list[str]] = {}
        for event in read(feed).events:
            by_id.setdefault(event.series, []).append(event.start.date().isoformat())
        self.assertEqual(by_id, {"a": ["2026-12-15"], "b": ["2026-11-30", "2026-12-31", "2027-01-31"],
                                 "c": ["2026-12-31", "2027-01-31"]})

    def test_a_yearly_day(self):
        feed = outlook("UID:a\nSUMMARY:Christmas Eve\nRRULE:FREQ=YEARLY;INTERVAL=1;BYMONTHDAY=24;BYMONTH=12\n"
                       "DTSTART;VALUE=DATE:20201224\nDTEND;VALUE=DATE:20201225\n")
        [event] = read(feed).events
        self.assertEqual((event.id, event.all_day, event.start.isoformat(), event.end.isoformat()),
                         ("a/2026-12-24", True, oslo("2026-12-24", "00:00"), oslo("2026-12-25", "00:00")))

    def test_out_of_office_all_day(self):
        feed = outlook("UID:a\nSUMMARY:Ferie\nDTSTART;VALUE=DATE:20261228\nDTEND;VALUE=DATE:20261231\n"
                       "X-MICROSOFT-CDO-BUSYSTATUS:OOF\nX-MICROSOFT-CDO-ALLDAYEVENT:TRUE\n",
                       f"UID:b\nSUMMARY:Seminar\nDTSTART{windows('20261210T000000')}\n"
                       f"DTEND{windows('20261211T000000')}\nX-MICROSOFT-CDO-BUSYSTATUS:OOF\n"
                       "X-MICROSOFT-CDO-ALLDAYEVENT:TRUE\n")
        seminar, holiday = read(feed).events
        self.assertEqual((holiday.all_day, holiday.out_of_office, holiday.start.isoformat(), holiday.end.isoformat()),
                         (True, True, oslo("2026-12-28", "00:00"), oslo("2026-12-31", "00:00")))
        self.assertEqual((seminar.all_day, seminar.id), (True, "b"))

    def test_an_all_day_repeat_skips_and_moves_days_written_as_midnight(self):
        feed = outlook(f"UID:a\nSUMMARY:Gym\nRRULE:FREQ=WEEKLY;COUNT=3;BYDAY=MO\nX-MICROSOFT-CDO-ALLDAYEVENT:TRUE\n"
                       f"DTSTART{windows('20261130T000000')}\nDTEND{windows('20261201T000000')}\n"
                       f"EXDATE{windows('20261207T000000')}\n",
                       f"UID:a\nRECURRENCE-ID{windows('20261214T000000')}\nSUMMARY:Gym\n"
                       "DTSTART;VALUE=DATE:20261215\nDTEND;VALUE=DATE:20261216\n")
        self.assertEqual([(e.id, e.start.date().isoformat()) for e in read(feed).events],
                         [("a/2026-11-30", "2026-11-30"), ("a/2026-12-14", "2026-12-15")])

    def test_a_cancelled_series_takes_its_moved_occurrences_with_it(self):
        feed = icloud("UID:A1\nSUMMARY:Choir\nSTATUS:CANCELLED\nDTSTART;TZID=Europe/Oslo:20261204T100000\n"
                      "RRULE:FREQ=WEEKLY\n",
                      "UID:A1\nRECURRENCE-ID;TZID=Europe/Oslo:20261211T100000\nSUMMARY:Choir\n"
                      "DTSTART;TZID=Europe/Oslo:20261211T150000\n")
        self.assertEqual(starts(feed), [])

    def test_a_zone_the_feed_defines_itself(self):
        feed = outlook("UID:a\nSUMMARY:Call with Boston\nDTSTART;TZID=Customized Time Zone:20261210T100000\n"
                       "DTEND;TZID=Customized Time Zone:20261210T110000\n",
                       "UID:b\nSUMMARY:Call after their spring change\n"
                       "DTSTART;TZID=Customized Time Zone:20270320T100000\n",
                       zones=CUSTOM_ZONE)
        self.assertEqual(starts(feed, last=datetime(2027, 4, 1, tzinfo=OSLO)),
                         [oslo("2026-12-10", "16:00"), oslo("2027-03-20", "15:00")])

    def test_a_utc_time_in_a_zone_the_feed_defines_on_the_eve_of_its_change(self):
        # 04:30 UTC on 14 March 2027 is 23:30 on the 13th in Boston, which moves its clocks at 02:00 that night.
        feed = outlook("UID:a\nSUMMARY:Late call\nRRULE:FREQ=DAILY;COUNT=4\nEXDATE:20270314T043000Z\n"
                       "DTSTART;TZID=Customized Time Zone:20270312T233000\n", zones=CUSTOM_ZONE)
        self.assertEqual([e.id for e in read(feed, last=datetime(2027, 4, 1, tzinfo=OSLO)).events],
                         ["a/2027-03-13T04:30:00Z", "a/2027-03-15T03:30:00Z", "a/2027-03-16T03:30:00Z"])

    def test_a_series_in_another_zone_than_the_users(self):
        # 20:00 in New York is the next day in Oslo. Outlook names the moved one at midnight in Paris, which is
        # still the day before in New York. The skips name days in New York: the 10th's start in UTC and as
        # midnight on Cape Verde, which is the call's time, and the 12th as a date.
        feed = outlook("UID:a\nSUMMARY:Evening call\nRRULE:FREQ=DAILY;COUNT=5\n"
                       "EXDATE:20261211T010000Z\nEXDATE;TZID=Cape Verde Standard Time:20261211T000000\n"
                       "EXDATE;VALUE=DATE:20261212\n"
                       "DTSTART;TZID=Eastern Standard Time:20261208T200000\n",
                       "UID:a\nRECURRENCE-ID;TZID=Romance Standard Time:20261209T000000\nSUMMARY:Evening call\n"
                       "DTSTART;TZID=Eastern Standard Time:20261209T180000\n")
        self.assertEqual([(e.id, e.start.isoformat()) for e in read(feed).events],
                         [("a/2026-12-09T01:00:00Z", oslo("2026-12-09", "02:00")),
                          ("a/2026-12-10T01:00:00Z", oslo("2026-12-10", "00:00")),
                          ("a/2026-12-12T01:00:00Z", oslo("2026-12-12", "02:00"))])

    def test_a_repeat_keeps_its_hour_over_daylight_saving(self):
        feed = outlook(f"UID:a\nSUMMARY:Weekly\nRRULE:FREQ=WEEKLY;COUNT=3;BYDAY=MO\n"
                       f"DTSTART{windows('20270315T090000')}\nDTEND{windows('20270315T100000')}\n")
        self.assertEqual(starts(feed, datetime(2027, 3, 1, tzinfo=OSLO), datetime(2027, 5, 1, tzinfo=OSLO)),
                         ["2027-03-15T09:00:00+01:00", "2027-03-22T09:00:00+01:00", "2027-03-29T09:00:00+02:00"])


class ICloud(unittest.TestCase):
    def test_utc_times_and_iana_zones(self):
        feed = icloud("UID:A1\nSUMMARY:Julebord\nDTSTART:20261205T170000Z\nDTEND:20261205T200000Z\n",
                      "UID:A2\nSUMMARY:Call New York\nDTSTART;TZID=America/New_York:20261206T120000\n"
                      "DTEND;TZID=America/New_York:20261206T123000\n")
        self.assertEqual([(e.title, e.start.isoformat(), e.end.isoformat()) for e in read(feed).events], [
            ("Julebord", oslo("2026-12-05", "18:00"), oslo("2026-12-05", "21:00")),
            ("Call New York", oslo("2026-12-06", "18:00"), oslo("2026-12-06", "18:30"))])

    def test_every_other_tuesday_with_a_duration_and_a_skipped_day(self):
        feed = icloud("UID:A1\nSUMMARY:Football\nDTSTART;TZID=Europe/Oslo:20261103T170000\nDURATION:PT1H30M\n"
                      "RRULE:FREQ=WEEKLY;INTERVAL=2;BYDAY=TU\nEXDATE;TZID=Europe/Oslo:20261201T170000\n")
        events = read(feed).events
        self.assertEqual([e.start.date().isoformat() for e in events],
                         ["2026-12-15", "2026-12-29", "2027-01-12", "2027-01-26"])
        self.assertEqual(events[0].end.isoformat(), oslo("2026-12-15", "18:30"))

    def test_a_yearly_all_day_event(self):
        [event] = read(icloud("UID:A1\nSUMMARY:Lucia\nDTSTART;VALUE=DATE:20191213\nDTEND;VALUE=DATE:20191214\n"
                              "RRULE:FREQ=YEARLY\n")).events
        self.assertEqual((event.id, event.all_day), ("A1/2026-12-13", True))

    def test_ordinal_weekdays(self):
        feed = icloud("UID:A1\nSUMMARY:Last Friday\nDTSTART;TZID=Europe/Oslo:20261127T160000\n"
                      "RRULE:FREQ=MONTHLY;BYDAY=-1FR\n",
                      "UID:A2\nSUMMARY:Second Tuesday\nDTSTART;TZID=Europe/Oslo:20261110T190000\n"
                      "RRULE:FREQ=MONTHLY;BYDAY=2TU\n")
        self.assertEqual([(e.series, e.start.date().isoformat()) for e in read(feed).events], [
            ("A1", "2026-11-27"), ("A2", "2026-12-08"), ("A1", "2026-12-25"), ("A2", "2027-01-12"),
            ("A1", "2027-01-29")])

    def test_every_other_day_three_times(self):
        feed = icloud("UID:A1\nSUMMARY:Pills\nDTSTART:20261130T070000Z\nRRULE:FREQ=DAILY;INTERVAL=2;COUNT=3\n")
        self.assertEqual(starts(feed), [oslo("2026-11-30", "08:00"), oslo("2026-12-02", "08:00"),
                                        oslo("2026-12-04", "08:00")])

    def test_an_occurrence_moved_into_the_window_and_one_moved_out(self):
        feed = icloud("UID:A1\nSUMMARY:Choir\nDTSTART;TZID=Europe/Oslo:20270108T100000\nRRULE:FREQ=WEEKLY\n",
                      "UID:A1\nRECURRENCE-ID;TZID=Europe/Oslo:20270205T100000\nSUMMARY:Choir\n"
                      "DTSTART;TZID=Europe/Oslo:20270129T150000\n",
                      "UID:A1\nRECURRENCE-ID;TZID=Europe/Oslo:20270122T100000\nSUMMARY:Choir\n"
                      "DTSTART;TZID=Europe/Oslo:20270203T100000\n")
        self.assertEqual(starts(feed), [oslo("2027-01-08", "10:00"), oslo("2027-01-15", "10:00"),
                                        oslo("2027-01-29", "10:00"), oslo("2027-01-29", "15:00")])

    def test_an_occurrence_named_in_utc_on_the_day_before(self):
        feed = icloud("UID:A1\nSUMMARY:Night shift\nDTSTART;TZID=Europe/Oslo:20261209T003000\n"
                      "RRULE:FREQ=WEEKLY;COUNT=2\n",
                      "UID:A1\nRECURRENCE-ID:20261215T233000Z\nSUMMARY:Night shift\n"
                      "DTSTART;TZID=Europe/Oslo:20261216T013000\n")
        self.assertEqual([(e.id, e.start.isoformat()) for e in read(feed).events],
                         [("A1/2026-12-08T23:30:00Z", oslo("2026-12-09", "00:30")),
                          ("A1/2026-12-15T23:30:00Z", oslo("2026-12-16", "01:30"))])

    def test_floating_times_are_in_the_users_zone(self):
        self.assertEqual(starts(icloud("UID:A1\nSUMMARY:Dentist\nDTSTART:20261207T080000\n")),
                         [oslo("2026-12-07", "08:00")])

    def test_escaped_text_folded_lines_and_an_alarm(self):
        feed = icloud("UID:A1\nSUMMARY:Lunch\\, then a walk\\nwith Kari and a title long enough that iCloud\n"
                      "  folds it\nDTSTART;TZID=Europe/Oslo:20261207T113000\nBEGIN:VALARM\nSUMMARY:Alarm\n"
                      "TRIGGER:-PT10M\nACTION:DISPLAY\nEND:VALARM\n")
        self.assertEqual(read(feed).events[0].title,
                         "Lunch, then a walk with Kari and a title long enough that iCloud folds it")


class Reading(unittest.TestCase):
    def test_events_across_the_window_start(self):
        feed = icloud("UID:A1\nSUMMARY:Night shift\nDTSTART;TZID=Europe/Oslo:20261125T230000\n"
                      "DTEND;TZID=Europe/Oslo:20261126T010000\n",
                      "UID:A2\nSUMMARY:Evening\nDTSTART;TZID=Europe/Oslo:20261125T200000\n"
                      "DTEND;TZID=Europe/Oslo:20261126T000000\n")
        self.assertEqual([e.title for e in read(feed).events], ["Night shift"])

    def test_an_event_without_an_end(self):
        feed = icloud("UID:A1\nSUMMARY:Reminder\nDTSTART;TZID=Europe/Oslo:20261207T090000\n",
                      "UID:A2\nSUMMARY:Birthday\nDTSTART;VALUE=DATE:20261208\n")
        timed, day = read(feed).events
        self.assertEqual(timed.end, timed.start)
        self.assertEqual(day.end.isoformat(), oslo("2026-12-09", "00:00"))

    def test_a_rule_it_cannot_read_keeps_the_first_occurrence(self):
        feed = read(icloud("UID:A1\nSUMMARY:Hourly\nDTSTART;TZID=Europe/Oslo:20261207T090000\n"
                           "RRULE:FREQ=HOURLY;COUNT=3\n",
                           "UID:A2\nSUMMARY:Broken\nDTSTART;TZID=Europe/Oslo:2026120\n"))
        self.assertEqual(([e.title for e in feed.events], feed.unread), (["Hourly"], 2))

    def test_an_event_without_a_uid_is_known_by_its_start_and_title(self):
        feed = icloud("SUMMARY:Lunch\nDTSTART;TZID=Europe/Oslo:20261207T113000\n")
        [event] = read(feed).events
        self.assertEqual(event.id, read(feed).events[0].id)
        self.assertNotEqual(event.id, read(feed.replace("Lunch", "Dinner")).events[0].id)

    def test_what_isnt_a_calendar_is_refused(self):
        with self.assertRaises(ics.NotACalendar):
            read("<html><body>Sign in</body></html>")

    def test_every_windows_zone_is_one_the_system_knows(self):
        for name, zone in WINDOWS_ZONES.items():
            with self.subTest(name=name):
                ZoneInfo(zone)


if __name__ == "__main__":
    unittest.main()
