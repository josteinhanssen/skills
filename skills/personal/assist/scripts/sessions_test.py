#!/usr/bin/env python3
"""Tests for the sources the heartbeat reads itself: the user's other sessions on the devbox and their goals, and the
current work the sweeps judge messages against.

python3 sessions_test.py (testbase.py says how each test runs).
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from testbase import ASSISTANT, DEAD_PID, TODAY, AgendaTestCase, at, millis  # noqa: E402

WAITS = "Polaris readiness waits for you (input needed)"


class DevboxTestCase(AgendaTestCase):
    def setUp(self):
        super().setUp()
        self.configure(sources=[])
        self.become_assistant()
        self.ok("heartbeat", "recurring", "--cron-id", "c1")
        self.ok("briefed")

    def tick(self, now: str = TODAY) -> dict:
        result = self.run_agenda("tick", now=now)
        self.assertIn(result.returncode, (0, 10), result.stderr)
        return json.loads(result.stdout)

    def waiting(self, since: str, pid: int | None = None, session: str = "work-1", **fields) -> None:
        self.session_file(session, pid or os.getpid(), status="waiting", waitingFor="input needed",
                          statusUpdatedAt=millis(since), name="Polaris readiness", cwd="/home/u/Dev/polaris",
                          **fields)

    def goal(self, slug: str, phase: str = "active", owner: str | None = None, **questions) -> Path:
        workspace = self.root / "workspace"
        self.workspaces.write_text(f"{workspace}\n")
        file = workspace / ".deliver" / "goals" / slug / "goal.json"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(json.dumps({"slug": slug, "phase": phase, "statement": "Get Polaris production ready",
                                    "questions": questions, **({"owner": owner} if owner else {})}))
        return file


def question(title: str, status: str = "open") -> dict:
    return {"title": title, "kind": "decision", "status": status, "askedAt": "2026-12-02T08:00+01:00"}


class Sessions(DevboxTestCase):
    def test_a_session_waiting_a_quarter_hour_is_a_todo_and_a_push(self):
        self.waiting(at("08:40"))
        self.assertEqual(self.tick()["push"], [WAITS])
        self.assertEqual(self.section("sessions"), [WAITS])
        self.assertNotIn("push", self.tick(at("09:15")))

    def test_a_short_wait_is_no_item(self):
        self.waiting(at("08:50"))
        self.assertNotIn("push", self.tick())
        self.assertEqual(self.section("sessions"), [])

    def test_the_item_closes_when_the_session_moves_on(self):
        self.waiting(at("08:40"))
        self.tick()
        self.session_file("work-1", os.getpid(), status="busy", statusUpdatedAt=millis(at("09:05")))
        self.tick(at("09:10"))
        self.assertEqual(self.section("sessions", now=at("09:10")), [])

    def test_a_second_wait_is_a_second_item(self):
        self.waiting(at("08:40"))
        self.tick()
        self.session_file("work-1", os.getpid(), status="busy", statusUpdatedAt=millis(at("09:05")))
        self.tick(at("09:10"))
        self.waiting(at("09:20"))
        self.assertEqual(self.tick(at("09:40"))["push"], [WAITS])

    def test_a_session_whose_process_has_gone_waits_for_no_one(self):
        self.waiting(at("08:00"), pid=DEAD_PID)
        self.waiting(at("08:00"), session="work-2", procStart="1")  # this test's pid, started by another process
        self.tick()
        self.assertEqual(self.section("sessions"), [])

    def test_an_unreadable_sessions_folder_closes_nothing(self):
        self.waiting(at("08:40"))
        self.tick()
        for file in self.sessions.iterdir():
            file.unlink()
        self.sessions.rmdir()
        self.tick(at("09:15"))
        view = self.ok("view", now=at("09:15"))
        self.assertEqual((self.section("sessions", now=at("09:15")), view["failing"]), ([WAITS], ["session"]))

    def test_a_bad_status_time_is_no_wait(self):
        for n, changed in enumerate(("NaN", "1e20", "-5")):
            (self.sessions / f"{n}-work-{n}.json").write_text(
                '{"pid": %d, "sessionId": "work-%d", "status": "waiting", "statusUpdatedAt": %s}'
                % (os.getpid(), n, changed))
        self.tick()
        self.assertEqual(self.section("sessions"), [])

    def test_a_second_failure_in_a_row_is_told_once(self):
        for file in self.sessions.iterdir():
            file.unlink()
        self.sessions.rmdir()
        self.assertNotIn("failing", self.tick())
        self.assertEqual([line.split(":")[0] for line in self.tick(at("09:15"))["failing"]], ["session"])
        self.assertNotIn("failing", self.tick(at("09:30")))

    def test_the_assistant_itself_is_never_an_item(self):
        self.waiting(at("08:00"), session=ASSISTANT)
        self.tick()
        self.assertEqual(self.section("sessions"), [])

    def test_a_quiet_evening_adds_the_item_without_a_push(self):
        self.waiting(at("18:40"))
        self.assertNotIn("push", self.tick(at("19:00")))
        self.assertEqual(self.section("sessions", now=at("19:00")), [WAITS])


class Goals(DevboxTestCase):
    def test_an_open_question_is_a_todo_until_it_is_answered(self):
        file = self.goal("polaris-ready", Q1=question("Promote the backend to test?"),
                         Q2=question("Seed test?", status="answered"))
        doc = self.tick()
        self.assertNotIn("push", doc)
        self.assertEqual(self.section("sessions"), ["Goal polaris-ready: Promote the backend to test?"])
        file.write_text(json.dumps({"slug": "polaris-ready", "phase": "active",
                                    "questions": {"Q1": question("Promote the backend to test?", "answered")}}))
        self.tick(at("09:15"))
        self.assertEqual(self.section("sessions", now=at("09:15")), [])

    def test_a_goal_that_is_done_asks_nothing(self):
        self.goal("polaris-ready", phase="done", Q1=question("Promote the backend to test?"))
        self.tick()
        self.assertEqual(self.section("sessions"), [])

    def test_an_unreadable_goal_closes_nothing(self):
        file = self.goal("polaris-ready", Q1=question("Promote the backend to test?"))
        self.tick()
        file.write_text("{")
        self.tick(at("09:15"))
        view = self.ok("view", now=at("09:15"))
        self.assertEqual(len(view["sections"][2]["items"]), 1)
        self.assertEqual(view["failing"], ["goal"])

    def test_a_workspace_that_has_gone_takes_its_questions_with_it(self):
        self.goal("polaris-ready", Q1=question("Promote the backend to test?"))
        self.tick()
        self.workspaces.write_text(f"{self.root / 'gone'}\n")
        self.tick(at("09:15"))
        view = self.ok("view", now=at("09:15"))
        self.assertEqual((len(view["sections"][2]["items"]), view["failing"]), (0, []))

    def test_no_goal_workspaces_is_no_failure(self):
        self.tick()
        self.assertEqual(self.ok("view")["failing"], [])


class CurrentWork(DevboxTestCase):
    def test_what_the_sweeps_judge_against(self):
        self.ok("watch", "Atex allowlist")
        self.add("note", "Ask Mayen about kill files", "--text", "before Friday")
        self.goal("polaris-ready")
        self.session_file("work-1", os.getpid(), name="Polaris readiness", cwd="/home/u/Dev/polaris")
        self.session_file("work-2", DEAD_PID, name="Old work", cwd="/home/u/Dev/old")
        made = self.ok("sweep-input", "slack")
        given = json.loads((Path(made["dir"]) / "input.json").read_text())
        self.assertEqual(given["work"], {
            "topics": ["Atex allowlist"],
            "notes": ["Ask Mayen about kill files: before Friday"],
            "goals": [{"goal": "polaris-ready", "statement": "Get Polaris production ready"}],
            "sessions": [{"name": "Polaris readiness", "repository": "/home/u/Dev/polaris"}],
        })


PAGE = "https://claude.ai/code/session_01ABC"


class PaneWork(DevboxTestCase):
    """What the pane's Know column draws of the current work, and which session a session's or goal's to-do is in."""

    def test_goals_and_the_sessions_at_work(self):
        self.goal("polaris-ready", owner="work-1", q1=question("PDF or JSON for web notices?"))
        self.goal("orion-ready", owner="gone")
        self.goal("done-one", phase="done")
        self.session_file("work-1", os.getpid(), name="Polaris readiness", cwd="/home/u/Dev/polaris", status="busy",
                          bridgeSessionId="session_01ABC")
        self.session_file("work-2", os.getpid(), name="Quiet one", cwd="/home/u/Dev/quiet", status="idle")
        self.session_file("work-3", DEAD_PID, name="Old work", cwd="/home/u/Dev/old", status="busy")
        self.assertEqual(self.ok("view")["work"], {
            "goals": [
                {"slug": "orion-ready", "statement": "Get Polaris production ready", "state": "running",
                 "session": None},
                {"slug": "polaris-ready", "statement": "Get Polaris production ready", "state": "waits",
                 "session": {"name": "Polaris readiness", "link": PAGE}},
            ],
            "sessions": [{"name": "Polaris readiness", "repository": "/home/u/Dev/polaris", "status": "busy",
                          "link": PAGE}],
            "idle": 1,
            "unread": [],
        })

    def homes(self, now: str = TODAY) -> dict:
        return {item["title"]: item.get("home") for item in self.ok("view", now=now)["sections"][2]["items"]}

    def test_a_session_or_goal_todo_carries_its_session_and_the_words_that_name_it(self):
        self.goal("prod-release", owner="work-1", q1=question("Promote test to prod?"))
        self.waiting(at("08:40"), bridgeSessionId="session_01ABC")
        self.tick()
        home = {"name": "Polaris readiness", "link": PAGE}
        self.assertEqual(self.homes(), {
            "Goal prod-release: Promote test to prod?": {**home, "lead": "Goal prod-release"},
            WAITS: {**home, "lead": "Polaris readiness"},
        })

    def test_a_renamed_session_keeps_the_words_its_todo_was_made_with(self):
        self.waiting(at("08:40"))
        self.tick()
        self.session_file("work-1", os.getpid(), status="waiting", waitingFor="input needed",
                          statusUpdatedAt=millis(at("08:40")), name="Polaris go-live", cwd="/home/u/Dev/polaris")
        self.assertEqual(self.homes(), {WAITS: {"name": "Polaris go-live", "link": None, "lead": "Polaris readiness"}})

    def test_a_todo_whose_session_has_gone_carries_none(self):
        self.goal("prod-release", owner="gone", q1=question("Promote test to prod?"))
        self.tick()
        self.assertEqual(self.homes(), {"Goal prod-release: Promote test to prod?": None})

    def test_what_cant_be_read_is_said_not_shown_as_no_work(self):
        file = self.goal("prod-release", owner="work-1")
        file.write_text("{")
        self.sessions.chmod(0)
        try:
            view = self.ok("view")
        finally:
            self.sessions.chmod(0o755)
        self.assertEqual((view["work"]["sessions"], view["work"]["unread"]), ([], ["sessions", "goals"]))


if __name__ == "__main__":
    unittest.main()
