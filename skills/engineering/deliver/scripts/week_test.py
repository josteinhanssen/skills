#!/usr/bin/env python3
"""Tests for week.py, the account's usage by session kind and agent role: python3 week_test.py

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

import week  # noqa: E402

OPUS, HAIKU = "claude-opus-5-5", "claude-haiku-5-5"


def call(msg_id: str, at: str, model: str = OPUS, cread: int = 0, cwrite: int = 0, out: int = 0) -> dict:
    return {"type": "assistant", "timestamp": at, "message": {
        "id": msg_id, "model": model, "role": "assistant", "content": [],
        "usage": {"input_tokens": 0, "cache_read_input_tokens": cread, "cache_creation_input_tokens": cwrite,
                  "output_tokens": out}}}


def user(text: str, at: str = "2026-12-10T09:00:00Z", entrypoint: str = "claude-desktop") -> dict:
    return {"type": "user", "timestamp": at, "entrypoint": entrypoint, "message": {"role": "user", "content": text}}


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
        path = self.projects / project / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        return path

    def agent(self, session: Path, agent_id: str, meta: dict, events: list[dict], run: str | None = None) -> None:
        folder = session.with_suffix("") / "subagents"
        if run:
            folder = folder / "workflows" / run
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"agent-{agent_id}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events), encoding="utf-8")
        (folder / f"agent-{agent_id}.meta.json").write_text(json.dumps(meta), encoding="utf-8")

    def split(self, since: str = "2026-12-09T00:00:00+00:00", until: str = "2026-12-16T00:00:00+00:00") -> dict:
        return week.split(self.projects, (since, until))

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
        self.assertAlmostEqual(roles["general-purpose"]["opus_eq"], 200)
        self.assertAlmostEqual(roles["general-purpose"]["under_goal"], 50)

    def test_only_calls_inside_the_window_count_once_each(self) -> None:
        self.session("chat", [user("hello"),
                              call("early", "2026-12-08T23:59:59Z", out=1000),
                              call("in", "2026-12-09T08:00:00.500Z", out=1),
                              call("in", "2026-12-09T08:00:00.500Z", out=1),
                              call("late", "2026-12-16T00:00:01Z", out=1000)])
        self.session("old", [user("hello"), call("o1", "2026-12-01T10:00:00Z", out=5)])
        result = self.split()
        self.assertEqual(result["top"]["interactive"]["calls"], 1)
        self.assertEqual(result["top"]["interactive"]["count"], 1)
        self.assertAlmostEqual(result["total"], 5)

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
        self.assertEqual(week.window(None, None, now), ("2026-12-09T00:00:00+00:00", "2026-12-14T12:00:00+00:00"))
        (self.root / "usage.json").unlink()
        self.assertEqual(week.window(None, None, now)[0], "2026-12-07T12:00:00+00:00")

    def test_the_command_prints_both_tables(self) -> None:
        goal = self.session("goal", [user("go"), skill("pursue"), call("g1", "2026-12-10T10:00:00Z", cread=100_000)])
        self.agent(goal, "f1", {"agentType": "deliver-fixer"}, [call("f1a", "2026-12-10T11:00:00Z", cread=50_000)], run="wf_1")
        done = subprocess.run([sys.executable, str(WEEK), "--projects", str(self.projects), "--since", "2026-12-09T00:00:00+00:00",
                               "--until", "2026-12-16T00:00:00+00:00"], capture_output=True, text=True, env=os.environ)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("| goal session | 1 | 1 | 0.0 | 66.7% | 0% | 100k | 100k |", done.stdout)
        self.assertIn("| deliver-fixer | 1 | 1 | 0.0 | 33.3% | 0% | 0.0 | 50k |", done.stdout)
        as_json = subprocess.run([sys.executable, str(WEEK), "--projects", str(self.projects), "--since", "2026-12-09T00:00:00+00:00",
                                  "--json"], capture_output=True, text=True, env=os.environ)
        self.assertEqual(json.loads(as_json.stdout)["top"]["goal session"]["prompts"], {"median": 100_000, "max": 100_000})


if __name__ == "__main__":
    unittest.main()
