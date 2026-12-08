#!/usr/bin/env python3
"""Tests for what the assistant spends: its cost from the machine's transcripts, the account's weekly usage recorded
at each morning brief, and the daily cap that slows its sweeps.

python3 spend_test.py (testbase.py says how each test runs).
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from datetime import datetime, timezone
from itertools import count
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import ASSISTANT, AgendaTestCase, at  # noqa: E402

M = 1_000_000
WEEK = "2026-12-08T23:59:59.804Z"
NEXT_WEEK = "2026-12-15T23:59:59.804Z"
DAY_TWO = "2026-12-03"


class SpendTestCase(AgendaTestCase):
    ids = count()

    def transcript(self, session: str, moment: str, model: str, usage: dict, subagent: bool = False,
                   project: str = "-home-u-Dev", n: int | None = None, ids: bool = True) -> None:
        """One API response as Claude Code writes it: a line per content block, each with the response's usage."""
        folder = self.projects / project / session / "subagents" if subagent else self.projects / project
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / ("agent-a1.jsonl" if subagent else f"{session}.jsonl")
        n = next(self.ids) if n is None else n
        stamp = datetime.fromisoformat(moment).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        line = {"type": "assistant", "timestamp": stamp, "sessionId": session, "requestId": f"req-{n}",
                "message": {"id": f"msg-{n}", "model": model, "usage": usage}}
        if not ids:
            del line["requestId"], line["message"]["id"]
        with file.open("a") as out:
            out.write(json.dumps({"type": "user", "timestamp": stamp, "message": {"content": "usage?"}}) + "\n")
            out.write(json.dumps(line) + "\n" + json.dumps(line) + "\n")
        moment_seconds = datetime.fromisoformat(moment).timestamp()
        os.utime(file, (moment_seconds, max(moment_seconds, file.stat().st_mtime)))

    def usage(self, percent: int, resets: str = WEEK, now: str = at("09:00")) -> dict:
        return self.ok("usage", "--weekly", str(percent), "--resets", resets, now=now)

    def calibrate(self) -> None:
        """One percent of the weekly limit comes to two dollars: the machine spent $10 while usage rose 5 points."""
        self.usage(20)
        self.transcript("other-1", at("12:00"), "claude-opus-5-5", {"input_tokens": 2 * M})
        self.transcript(ASSISTANT, at("13:00"), "claude-sonnet-5-5", {"input_tokens": M})
        self.usage(25, now=at("09:00", DAY_TWO))


class Cost(SpendTestCase):
    def test_the_assistant_counts_its_own_turns_and_agents_once(self):
        self.transcript(ASSISTANT, at("08:00"), "claude-sonnet-5-5", {"input_tokens": M})
        self.transcript(ASSISTANT, at("08:10"), "claude-haiku-5-5", {"output_tokens": M}, subagent=True)
        self.transcript("other-1", at("08:20"), "claude-opus-5-5", {"input_tokens": M})
        self.transcript(ASSISTANT, at("23:00", "2026-12-01"), "claude-sonnet-5-5", {"input_tokens": M})
        self.assertEqual(self.usage(20)["assistant"]["today"], {"usd": 2.5, "percent": None})

    def test_a_sweep_readers_turns_count_as_the_assistants(self):
        self.fake_claude()
        reader = self.ok("read", self.ok("sweep-input", "slack", now=at("08:25"))["dir"], now=at("08:25"))["session"]
        self.transcript(reader, at("08:30"), "claude-haiku-5-5", {"output_tokens": M}, project="-sweeps")
        self.transcript("other-1", at("08:40"), "claude-haiku-5-5", {"output_tokens": M}, project="-sweeps")
        self.assertEqual(self.usage(20)["assistant"]["today"]["usd"], 0.5)

    def test_a_response_in_two_transcripts_counts_once(self):
        self.transcript(ASSISTANT, at("08:00"), "claude-sonnet-5-5", {"input_tokens": M}, n=900)
        self.transcript(ASSISTANT, at("08:00"), "claude-sonnet-5-5", {"input_tokens": M}, n=900, subagent=True)
        self.assertEqual(self.usage(20)["assistant"]["today"]["usd"], 2.0)

    def test_responses_without_ids_each_count(self):
        for minute in ("08:00", "08:05"):
            self.transcript(ASSISTANT, at(minute), "claude-sonnet-5-5", {"input_tokens": M}, ids=False)
        self.assertEqual(self.usage(20)["assistant"]["today"]["usd"], 8.0)

    def test_a_malformed_response_is_skipped(self):
        self.transcript(ASSISTANT, at("08:00"), "claude-sonnet-5-5", {"input_tokens": "5"})
        self.transcript(ASSISTANT, at("08:01"), "claude-sonnet-5-5", {"input_tokens": float("nan")})
        self.transcript(ASSISTANT, at("08:05"), "claude-sonnet-5-5", {"input_tokens": M})
        file = self.projects / "-home-u-Dev" / f"{ASSISTANT}.jsonl"
        with file.open("a") as out:
            out.write(json.dumps({"type": "assistant", "timestamp": "2026-12-02T07:10:00.000Z",
                                  "message": {"id": ["m1"], "model": "claude-sonnet-5-5",
                                              "usage": {"input_tokens": M}}}) + "\n")
        self.assertEqual(self.usage(20)["assistant"]["today"]["usd"], 2.0)

    def test_cache_reads_and_writes_cost_what_the_api_charges(self):
        self.transcript(ASSISTANT, at("08:00"), "claude-sonnet-5-5", {
            "cache_read_input_tokens": 10 * M, "cache_creation_input_tokens": 3 * M,
            "cache_creation": {"ephemeral_5m_input_tokens": 2 * M, "ephemeral_1h_input_tokens": M}})
        self.assertEqual(self.usage(20)["assistant"]["today"]["usd"], 1.0 + 5.0 + 4.0)


class Calibration(SpendTestCase):
    def test_the_second_record_prices_one_percent(self):
        self.assertIsNone(self.usage(20)["usdPerPercent"])
        self.transcript("other-1", at("12:00"), "claude-opus-5-5", {"input_tokens": 2 * M})
        self.transcript(ASSISTANT, at("13:00"), "claude-sonnet-5-5", {"input_tokens": M})
        recorded = self.usage(25, now=at("09:00", DAY_TWO))
        self.assertEqual(recorded["usdPerPercent"], 2.0)
        self.assertEqual(recorded["assistant"]["yesterday"], {"usd": 2.0, "percent": 1.0})

    def test_a_new_week_keeps_the_last_price(self):
        self.calibrate()
        self.transcript("other-1", at("12:00", DAY_TWO), "claude-opus-5-5", {"input_tokens": 10 * M})
        self.assertEqual(self.usage(3, NEXT_WEEK, now=at("09:00", "2026-12-04"))["usdPerPercent"], 2.0)

    def test_a_rise_of_one_point_is_too_coarse_to_price(self):
        self.usage(20)
        self.transcript("other-1", at("12:00"), "claude-opus-5-5", {"input_tokens": 2 * M})
        self.assertIsNone(self.usage(21, now=at("09:00", DAY_TWO))["usdPerPercent"])

    def test_a_bad_record_is_refused(self):
        self.refused("usage", "--weekly", "120", "--resets", WEEK)
        self.refused("usage", "--weekly", "20", "--resets", "soon")


class Cap(SpendTestCase):
    def test_an_assistant_over_its_cap_sweeps_hourly(self):
        self.calibrate()
        self.transcript(ASSISTANT, at("08:00", DAY_TWO), "claude-sonnet-5-5", {"input_tokens": 3 * M})
        self.become_assistant()
        self.ok("heartbeat", "recurring", "--cron-id", "c1", now=at("09:00", DAY_TWO))
        self.ok("briefed", now=at("09:00", DAY_TWO))
        self.apply({"swept": {s: {"ok": True} for s in ("slack", "linear", "mail", "calendar")}},
                   now=at("09:30", DAY_TWO))
        quarter = self.run_agenda("tick", now=at("09:50", DAY_TWO))
        self.assertNotIn("sweep", json.loads(quarter.stdout))
        hour = json.loads(self.run_agenda("tick", now=at("10:25", DAY_TWO)).stdout)
        self.assertEqual(hour["capped"], {"percent": 3.0, "cap": 3})
        self.assertIn("sweep", hour)

    def test_the_view_shows_what_the_last_beat_found_spent_today(self):
        self.assertEqual(self.ok("view")["spend"], {"percent": None, "cap": 3, "at": None})
        self.calibrate()
        self.transcript(ASSISTANT, at("08:00", DAY_TWO), "claude-sonnet-5-5", {"input_tokens": M})
        self.become_assistant()
        self.ok("heartbeat", "recurring", "--cron-id", "c1", now=at("09:00", DAY_TWO))
        self.ok("briefed", now=at("09:00", DAY_TWO))
        self.run_agenda("tick", now=at("09:45", DAY_TWO))
        self.assertEqual(self.ok("view", now=at("09:50", DAY_TWO))["spend"],
                         {"percent": 1.0, "cap": 3, "at": at("09:45", DAY_TWO)})

    def test_under_the_cap_sweeps_each_period(self):
        self.calibrate()
        self.become_assistant()
        self.ok("heartbeat", "recurring", "--cron-id", "c1", now=at("09:00", DAY_TWO))
        self.ok("briefed", now=at("09:00", DAY_TWO))
        self.apply({"swept": {s: {"ok": True} for s in ("slack", "linear", "mail", "calendar")}},
                   now=at("09:30", DAY_TWO))
        doc = json.loads(self.run_agenda("tick", now=at("09:45", DAY_TWO)).stdout)
        self.assertIn("sweep", doc)
        self.assertNotIn("capped", doc)


if __name__ == "__main__":
    unittest.main()
