#!/usr/bin/env python3
"""Tests for workdays.py, the holiday rules and the working-day count: python3 workdays_test.py"""
from __future__ import annotations

import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from errors import Refusal  # noqa: E402
from workdays import WorkingDays, norway, parse_ics  # noqa: E402


def calendar(*events: str) -> str:
    return "BEGIN:VCALENDAR\r\n" + "".join(f"BEGIN:VEVENT\r\n{e}END:VEVENT\r\n" for e in events) + "END:VCALENDAR\r\n"


class NorwayTest(unittest.TestCase):
    def test_2026(self):
        self.assertEqual(sorted(norway(2026)), [
            date(2026, 1, 1), date(2026, 4, 2), date(2026, 4, 3), date(2026, 4, 5), date(2026, 4, 6),
            date(2026, 5, 1), date(2026, 5, 14), date(2026, 5, 17), date(2026, 5, 24), date(2026, 5, 25),
            date(2026, 12, 25), date(2026, 12, 26),
        ])

    def test_2027_whit_monday_falls_on_constitution_day(self):
        days = norway(2027)
        self.assertEqual(days[date(2027, 3, 26)], "Good Friday")
        self.assertEqual(days[date(2027, 5, 6)], "Ascension Day")
        self.assertEqual(len(days), 11)


class IcsTest(unittest.TestCase):
    def test_dates_spans_times_and_folded_lines(self):
        holidays = parse_ics(calendar(
            "DTSTART;VALUE=DATE:20261224\r\nDTEND;VALUE=DATE:20261227\r\n"
            "SUMMARY:Christmas, a long name that the calendar\r\n  folds onto a second line\r\n",
            "DTSTART:20261231T000000Z\r\nSUMMARY:New Year's Eve\r\n",
            "DTSTART;VALUE=DATE:\r\n 20270101\r\n",
        ))
        self.assertEqual(holidays.of_year(2026), {date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26),
                                                  date(2026, 12, 31)})
        self.assertEqual(holidays.of_year(2027), {date(2027, 1, 1)})

    def test_a_yearly_rule(self):
        holidays = parse_ics(calendar(
            "DTSTART;VALUE=DATE:20250704\r\nRRULE:FREQ=YEARLY\r\nSUMMARY:Independence Day\r\n",
            "DTSTART;VALUE=DATE:20250101\r\nRRULE:FREQ=YEARLY;UNTIL=20270101\r\n",
            "DTSTART;VALUE=DATE:20251111\r\nRRULE:FREQ=YEARLY;COUNT=2\r\n",
        ))
        self.assertEqual(holidays.of_year(2024), set())
        self.assertIn(date(2028, 7, 4), holidays.of_year(2028))
        self.assertIn(date(2027, 1, 1), holidays.of_year(2027))
        self.assertNotIn(date(2028, 1, 1), holidays.of_year(2028))
        self.assertIn(date(2026, 11, 11), holidays.of_year(2026))
        self.assertNotIn(date(2027, 11, 11), holidays.of_year(2027))

    def test_a_yearly_weekday(self):
        holidays = parse_ics(calendar("DTSTART;VALUE=DATE:20251127\r\nRRULE:FREQ=YEARLY;BYMONTH=11;BYDAY=4TH\r\n"
                                      "SUMMARY:Thanksgiving\r\n"))
        self.assertEqual(holidays.of_year(2026), {date(2026, 11, 26)})

    def test_a_rule_it_cannot_read_is_refused(self):
        with self.assertRaises(Refusal):
            parse_ics(calendar("DTSTART:20251127T090000Z\r\nRRULE:FREQ=HOURLY;COUNT=3\r\n"))


class WorkingDaysTest(unittest.TestCase):
    def setUp(self):
        self.days = WorkingDays(holidays=norway, days_off={date(2026, 12, 4)})

    def test_weekends_holidays_and_days_off(self):
        self.assertTrue(self.days.is_working(date(2026, 12, 3)))
        self.assertFalse(self.days.is_working(date(2026, 12, 4)))
        self.assertFalse(self.days.is_working(date(2026, 12, 5)))
        self.assertFalse(self.days.is_working(date(2026, 12, 25)))

    def test_counting_over_easter(self):
        self.assertEqual(self.days.add(date(2026, 4, 1), 1), date(2026, 4, 7))
        self.assertEqual(self.days.add(date(2026, 12, 2), 3), date(2026, 12, 8))

    def test_the_working_day_before(self):
        self.assertEqual(self.days.previous(date(2026, 12, 7)), date(2026, 12, 3))
        self.assertEqual(self.days.previous(date(2026, 4, 7)), date(2026, 4, 1))

    def test_a_calendar_with_no_working_days_is_refused(self):
        every_day = WorkingDays(holidays=lambda year: {date(year, 1, 1) + timedelta(days=n): "Holiday" for n in range(366)})
        with self.assertRaises(Refusal):
            every_day.add(date(2026, 1, 1), 1)
        with self.assertRaises(Refusal):
            every_day.previous(date(2026, 1, 1))


if __name__ == "__main__":
    unittest.main()
