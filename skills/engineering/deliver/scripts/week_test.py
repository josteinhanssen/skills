#!/usr/bin/env python3
"""Tests for week.py, this machine's usage by session kind and agent role: python3 week_test.py

Each test builds a transcripts directory of its own, shaped as ~/.claude/projects is: a top-level
`<session>.jsonl` per session and `<session>/subagents/**/agent-<id>.jsonl` with a `.meta.json` per
agent, and a usage file of its own (`DELIVER_USAGE_FILE`).
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEEK = HERE / "week.py"
sys.path.insert(0, str(HERE))

import cost  # noqa: E402
import week  # noqa: E402

OPUS, HAIKU = "claude-opus-5-5", "claude-haiku-5-5"


def call(msg_id: str, at: str, model: str = OPUS, cread: int = 0, cwrite: int = 0, out: int = 0) -> dict:
    return {"type": "assistant", "timestamp": at, "message": {
        "id": msg_id, "model": model, "role": "assistant", "content": [],
        "usage": {"input_tokens": 0, "cache_read_input_tokens": cread, "cache_creation_input_tokens": cwrite,
                  "output_tokens": out}}}


def user(text: str, at: str = "2026-12-10T09:00:00Z", entrypoint: str = "claude-desktop", cwd: str | None = None) -> dict:
    event = {"type": "user", "timestamp": at, "entrypoint": entrypoint, "message": {"role": "user", "content": text}}
    return {**event, "cwd": cwd} if cwd else event


def write_jsonl(path: Path, events: list[dict]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
    return path


def skill(name: str, at: str = "2026-12-10T09:00:01Z") -> dict:
    return {"type": "assistant", "timestamp": at, "message": {"id": f"skill-{name}", "role": "assistant", "content": [
        {"type": "tool_use", "name": "Skill", "input": {"skill": name}}]}}


class WeekTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.projects = self.root / "projects"
        os.environ["DELIVER_USAGE_FILE"] = str(self.root / "usage.json")

    def tearDown(self) -> None:
        os.environ.pop("DELIVER_USAGE_FILE", None)
        self.tmp.cleanup()

    def session(self, name: str, events: list[dict], project: str = "-home-u-Dev-ws") -> Path:
        return write_jsonl(self.projects / project / f"{name}.jsonl", events)

    def agent(self, session: Path, agent_id: str, meta: dict, events: list[dict], run: str | None = None) -> None:
        folder = session.with_suffix("") / "subagents"
        if run:
            folder = folder / "workflows" / run
        write_jsonl(folder / f"agent-{agent_id}.jsonl", events)
        (folder / f"agent-{agent_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8")

    def state(self, workspace: Path, relative: str, slug: str, closed: str | None, phases: list[str]) -> None:
        tickets = {f"T-{i}": {"phase": phase} for i, phase in enumerate(phases)}
        write_jsonl(workspace / relative, [])
        (workspace / relative).write_text(json.dumps({"batch": {"slug": slug, "closedAt": closed}, "tickets": tickets}), encoding="utf-8")

    def split(self, since: str = "2026-12-09T00:00:00+00:00", until: str = "2026-12-16T00:00:00+00:00") -> dict:
        return week.split(self.projects, (week.instant(since), week.instant(until)))

    def test_sessions_go_by_the_skill_they_invoked_and_their_entrypoint(self) -> None:
        self.session("goal", [user("act as orchestrator"), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", cread=100_000)])
        self.session("run", [user("<command-name>/deliver</command-name>"), call("d1", "2026-12-10T10:00:00Z", cread=10)])
        self.session("helper", [user("brief", entrypoint="sdk-cli"), call("p1", "2026-12-10T10:00:00Z", cread=10)])
        self.session("chat", [user("hello"), call("c1", "2026-12-10T10:00:00Z", cread=10)])
        self.session("agenda", [user("hi"), skill("assist"), call("a1", "2026-12-10T10:00:00Z", cread=10)])
        kinds = self.split()["top"]
        self.assertEqual(set(kinds), {"goal session", "deliver run", "claude -p", "interactive", "assist"})
        self.assertAlmostEqual(kinds["goal session"]["opus_eq"], 10_000)

    def test_pursue_wins_over_deliver_in_a_goal_session(self) -> None:
        self.session("goal", [user("go"), skill("deliver"), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", out=1)])
        self.assertEqual(list(self.split()["top"]), ["goal session"])

    def test_agents_go_by_their_type_and_the_wrapper_by_its_label(self) -> None:
        goal = self.session("goal", [user("go"), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", out=1)])
        chat = self.session("chat", [user("hello"), call("c1", "2026-12-10T10:00:00Z", out=1)])
        self.agent(goal, "i1", {"agentType": "deliver-implementer"}, [call("i1a", "2026-12-10T11:00:00Z", cwrite=1000)], run="wf_1")
        self.agent(goal, "w1", {"agentType": "workflow-subagent", "description": "correctness · gpt-6.3-astra"},
                   [call("w1a", "2026-12-10T11:00:00Z", model=HAIKU, out=100)], run="wf_2")
        self.agent(goal, "x1", {"agentType": "general-purpose"}, [call("x1a", "2026-12-10T11:00:00Z", out=10)])
        self.agent(chat, "x2", {"agentType": "general-purpose"}, [call("x2a", "2026-12-10T11:00:00Z", out=30)])
        roles = self.split()["agents"]
        self.assertEqual(set(roles), {"deliver-implementer", "review wrapper (second model)", "general-purpose"})
        self.assertAlmostEqual(roles["deliver-implementer"]["opus_eq"], 2000)
        self.assertAlmostEqual(roles["review wrapper (second model)"]["opus_eq"], 500 * 0.025)
        self.assertEqual(roles["general-purpose"]["count"], 2)
        self.assertEqual(self.split()["delivered"]["tickets"], 0)
        self.assertAlmostEqual(roles["general-purpose"]["opus_eq"], 200)
        self.assertAlmostEqual(roles["general-purpose"]["under_goal"], 50)

    def test_only_calls_inside_the_window_count_once_each(self) -> None:
        self.session("chat", [user("hello"),
                              call("early", "2026-12-08T23:59:59.999Z", out=1000),
                              call("in", "2026-12-09T08:00:00.500Z", out=1),
                              call("in", "2026-12-09T08:00:00.500Z", out=1),
                              call("edge", "2026-12-16T00:00:00.000Z", out=2),
                              call("late", "2026-12-16T00:00:00.001Z", out=1000)])
        self.session("old", [user("hello"), call("o1", "2026-12-01T10:00:00Z", out=5)])
        result = self.split()
        self.assertEqual(result["top"]["interactive"]["calls"], 1)
        self.assertEqual(result["top"]["interactive"]["count"], 1)
        self.assertAlmostEqual(result["total"], 5)
        self.assertAlmostEqual(self.split(since="2026-12-16T00:00:00Z", until="2026-12-23T00:00:00Z")["total"], 10 + 5000)

    def test_a_repeated_call_belongs_to_its_first_copy_and_an_undated_one_to_no_window(self) -> None:
        self.session("chat", [user("hello"), call("r", "2026-12-15T23:59:59.900Z", out=1),
                              call("r", "2026-12-16T00:00:00.100Z", out=1),
                              {**call("undated", "x", out=100), "timestamp": None}])
        self.assertAlmostEqual(self.split()["total"], 5)
        self.assertAlmostEqual(self.split(since="2026-12-16T00:00:00Z", until="2026-12-23T00:00:00Z")["total"], 0)
        batch = cost.usage_of_file(self.projects / "-home-u-Dev-ws" / "chat.jsonl", ("2026-12-09T00:00:00Z", "2026-12-16T00:00:00Z"))
        self.assertAlmostEqual(batch["opus_eq"], 5 + 500)

    def test_bounds_keep_their_fractions(self) -> None:
        self.session("chat", [user("hello"), call("a", "2026-12-09T09:00:00.100Z", out=1),
                              call("b", "2026-12-09T09:00:00.900Z", out=2)])
        self.assertAlmostEqual(self.split(since="2026-12-09T09:00:00.500Z")["total"], 10)

    def test_a_temporary_copy_counts_under_its_own_role(self) -> None:
        chat = self.session("chat", [user("hello"), call("c1", "2026-12-10T10:00:00Z", out=1)])
        write_jsonl(chat.with_suffix("") / "tasks" / "a77.output", [call("t1", "2026-12-10T11:00:00Z", out=4)])
        self.assertAlmostEqual(self.split()["agents"]["unknown (temporary copy)"]["opus_eq"], 20)

    def test_tickets_delivered_in_the_window_from_the_workspaces_goal_sessions_worked_in(self) -> None:
        ws = self.root / "ws"
        goal = self.session("goal", [user("go", cwd=str(ws)), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", cread=300_000)])
        self.agent(goal, "i1", {"agentType": "deliver-implementer"}, [call("i1a", "2026-12-10T11:00:00Z", cread=100_000)], run="wf_1")
        self.session("chat", [user("hi", cwd=str(self.root / "elsewhere")), call("c1", "2026-12-10T10:00:00Z", out=1)])
        self.state(ws, ".deliver/goals/g/roots/b1/.deliver/state.json", "b1", "2026-12-11T10:00:00Z", ["merged", "merged", "queued"])
        self.state(ws, ".deliver/archive/old/state.json", "b0", "2026-12-08T10:00:00Z", ["merged"])
        self.state(ws, ".deliver/archive/state-b4-20261213T100000Z.json", "b4", "2026-12-13T09:00:00Z", ["merged"])
        self.state(ws, ".deliver/goals/g/roots/b1/.deliver/archive/state-b1-20261211T100000Z.json", "b1",
                   "2026-12-11T10:00:00Z", ["merged", "merged", "queued"])
        self.state(ws, ".deliver/state.json", "b2", None, ["building"])
        self.state(ws, ".deliver-side/.deliver/state.json", "b3", "2026-12-12T10:00:00Z", ["merged", "moved"])
        self.state(self.root / "elsewhere", ".deliver/state.json", "x", "2026-12-11T10:00:00Z", ["merged"])
        done = self.split()["delivered"]
        self.assertEqual((done["tickets"], done["batches"]), (4, 3))
        self.assertAlmostEqual(done["orchestration"], 30_000)
        self.assertAlmostEqual(done["underOrchestration"], 10_000)

    def test_same_named_batches_of_two_goals_count_apart_and_a_batch_root_finds_its_workspace(self) -> None:
        ws = self.root / "ws"
        root = ws / ".deliver" / "goals" / "a" / "roots" / "b1"
        self.session("goal", [user("go", cwd=str(root)), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", out=1)])
        self.state(ws, ".deliver/goals/a/roots/b1/.deliver/state.json", "b1", "2026-12-11T10:00:00Z", ["merged"])
        self.state(ws, ".deliver/goals/b/roots/b1/.deliver/state.json", "b1", "2026-12-12T10:00:00Z", ["merged", "merged"])
        self.state(ws, ".deliver/state.json", "edge", "2026-12-16T00:00:00Z", ["merged"])
        self.state(ws, ".deliver/archive/state-r1-20261210T100000Z.json", "r1", "2026-12-10T10:00:00Z", ["merged"])
        self.state(ws, ".deliver/archive/state-r1-20261213T100000Z.json", "r1", "2026-12-13T10:00:00Z", ["merged"])
        (self.root / "link").symlink_to(ws, target_is_directory=True)
        self.session("again", [user("go", cwd=str(self.root / "link" / ".deliver" / "goals" / "a")), skill("pursue"),
                               call("g2", "2026-12-10T10:00:00Z", out=1)])
        self.assertEqual(self.split()["delivered"]["tickets"], 5)
        self.assertEqual(self.split()["delivered"]["workspaces"], [str(ws.resolve())])

    def test_output_share_and_prompt_sizes(self) -> None:
        self.session("chat", [user("hello"), call("c1", "2026-12-10T10:00:00Z", cread=100_000, out=2_000),
                              call("c2", "2026-12-10T10:01:00Z", cread=300_000, out=0)])
        row = self.split()["top"]["interactive"]
        self.assertAlmostEqual(row["opus_eq"], 10_000 + 10_000 + 30_000)
        self.assertAlmostEqual(row["output"], 10_000)
        self.assertEqual(sorted(row["prompts"]), [100_000, 300_000])

    def test_the_default_window_is_the_saved_weekly_window(self) -> None:
        now = datetime(2026, 12, 14, 12, 0, tzinfo=timezone.utc)
        resets = now + timedelta(days=1, hours=12)
        (self.root / "usage.json").write_text(json.dumps({"weekly": 72, "resetsAt": resets.isoformat(),
                                                          "readAt": now.isoformat()}), encoding="utf-8")
        reading = week.current_reading(now)
        self.assertEqual(week.window(None, None, now, reading), (datetime(2026, 12, 9, tzinfo=timezone.utc), now))
        self.assertIsNone(week.current_reading(resets + timedelta(seconds=1)))
        self.assertEqual(week.window(None, None, now, None)[0], now - timedelta(days=7))

    def test_the_command_prints_both_tables_and_the_per_ticket_line(self) -> None:
        ws = self.root / "ws"
        goal = self.session("goal", [user("go", cwd=str(ws)), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", cread=100_000)])
        self.state(ws, ".deliver/state.json", "b1", "2026-12-11T10:00:00Z", ["merged", "merged"])
        self.agent(goal, "f1", {"agentType": "deliver-fixer"}, [call("f1a", "2026-12-10T11:00:00Z", cread=50_000)], run="wf_1")
        command = [sys.executable, str(WEEK), "--projects", str(self.projects), "--since", "2026-12-09T00:00:00+00:00",
                   "--until", "2026-12-16T00:00:00+00:00"]
        done = subprocess.run(command, capture_output=True, text=True, env=os.environ)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("| goal session | 1 | 1 | 0.0 | 66.7% | 0% | 100k | 100k |", done.stdout)
        self.assertIn("| deliver-fixer | 1 | 1 | 0.0 | 33.3% | 0% | 0.0 | 50k |", done.stdout)
        self.assertIn("Delivered: 2 tickets in 1 batches closed in the window. Per ticket: orchestration 0.0M", done.stdout)
        as_json = subprocess.run([*command, "--json"], capture_output=True, text=True, env=os.environ)
        self.assertEqual(json.loads(as_json.stdout)["top"]["goal session"]["prompts"], {"median": 100_000, "max": 100_000})


if __name__ == "__main__":
    unittest.main()
