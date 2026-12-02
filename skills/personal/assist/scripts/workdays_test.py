#!/usr/bin/env python3
"""Tests for workdays.py, the holiday rules and the working-day count: python3 workdays_test.py"""
from __future__ import annotations

import sys
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from workdays import WorkingDays, norway, parse_ics  # noqa: E402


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
        text = (
            "BEGIN:VCALENDAR\r\n"
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261224\r\nDTEND;VALUE=DATE:20261227\r\n"
            "SUMMARY:Christmas, a long name that the calendar\r\n  folds onto a second line\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART:20261231T000000Z\r\nSUMMARY:New Year's Eve\r\nEND:VEVENT\r\n"
            "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:\r\n 20270101\r\nEND:VEVENT\r\n"
            "END:VCALENDAR\r\n"
        )
        self.assertEqual(parse_ics(text), {date(2026, 12, 24), date(2026, 12, 25), date(2026, 12, 26),
                                           date(2026, 12, 31), date(2027, 1, 1)})


class WorkingDaysTest(unittest.TestCase):
    def setUp(self):
        self.days = WorkingDays(holidays=lambda year: set(norway(year)), days_off={date(2026, 12, 4)})

    def test_weekends_holidays_and_days_off(self):
        self.assertTrue(self.days.is_working(date(2026, 12, 3)))
        self.assertFalse(self.days.is_working(date(2026, 12, 4)))
        self.assertFalse(self.days.is_working(date(2026, 12, 5)))
        self.assertFalse(self.days.is_working(date(2026, 12, 25)))

    def test_counting_over_easter(self):
        self.assertEqual(self.days.add(date(2026, 4, 1), 1), date(2026, 4, 7))
        self.assertEqual(self.days.add(date(2026, 12, 2), 3), date(2026, 12, 8))


if __name__ == "__main__":
    unittest.main()
