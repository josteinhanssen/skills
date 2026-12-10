#!/usr/bin/env python3
"""Tests for the second model's review path (ADR 0011): python3 codex_test.py

Each test runs codex.py, workflow.py and the rendered workflow script the way a session would, against
a fake `codex` on PATH that answers from environment variables. Every switch, record, slot and
CODEX_HOME directory is the test's own, so nothing touches the machine's real switch or sign-in.
The workflow script's test needs `node` on PATH and is skipped without it.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
CODEX = HERE / "codex.py"
WORKFLOW = HERE / "workflow.py"
TEMPLATES = HERE.parent / "templates" / "agents"

FAKE_CODEX = r'''#!/usr/bin/env python3
import json, os, sys, time, uuid
from pathlib import Path

args = sys.argv[1:]
home = Path(os.environ.get("CODEX_HOME", "~/.codex")).expanduser()
mode = os.environ.get("FAKE_CODEX_MODE", "ok")
if args[:1] == ["--version"]:
    print("codex-cli 0.175.0")
    sys.exit(0)
if args[:2] == ["login", "status"]:
    signed = (home / "auth.json").exists()
    print("Logged in using ChatGPT" if signed else "Not logged in", file=sys.stderr)
    sys.exit(0 if signed else 1)
if args[:1] != ["exec"]:
    sys.exit(2)
prompt = sys.stdin.read() if args[-1] == "-" else args[-1]
out = Path(args[args.index("-o") + 1])
with open(os.environ["FAKE_CODEX_LOG"], "a") as log:
    root = args[args.index("-C") + 1]
    log.write(json.dumps({"args": args, "root": root, "rootExists": os.path.isdir(root), "prompt": prompt,
                          "profile": os.environ.get("DELIVER_PROFILE")}) + "\n")
thread = str(uuid.uuid4())
print(json.dumps({"type": "thread.started", "thread_id": thread}), flush=True)
print(json.dumps({"type": "turn.started"}), flush=True)
rollout = home / "sessions" / "2026" / "12" / "10" / f"rollout-2026-12-10T10-00-00-{thread}.jsonl"
rollout.parent.mkdir(parents=True, exist_ok=True)
resets = int(os.environ.get("FAKE_CODEX_RESETS", "0"))

def reading(percent):
    window = {"used_percent": percent, "window_minutes": 10080, "resets_at": resets}
    return json.dumps({"timestamp": "2026-12-10T10:00:00Z", "type": "event_msg",
                       "payload": {"type": "token_count", "info": None,
                                   "rate_limits": {"limit_id": "codex", "primary": window, "secondary": None}}})

with rollout.open("a") as f:
    f.write(reading(21.0) + "\n")
time.sleep(float(os.environ.get("FAKE_CODEX_SECONDS", "0")))
failures = {
    "limit": "You’ve hit your usage limit. Visit https://chatgpt.com/settings/usage to purchase more credits",
    "signin": "Your access token could not be refreshed because your refresh token has expired. Please log out and sign in again.",
}
if mode in failures:
    with rollout.open("a") as f:
        f.write(reading(100.0 if mode == "limit" else 21.0) + "\n")
    print(json.dumps({"type": "error", "message": failures[mode]}))
    print(json.dumps({"type": "turn.failed", "error": {"message": failures[mode]}}))
    sys.exit(1)
if mode == "crash":
    print("thread 'main' panicked", file=sys.stderr)
    sys.exit(101)
with rollout.open("a") as f:
    f.write(reading(23.5) + "\n")
if "-s" in args and args[args.index("-s") + 1] == "read-only":
    answer = "ready"
    out.write_text(answer)
else:
    answer = os.environ.get("FAKE_CODEX_ANSWER") or json.dumps({
        "reviewed_head": "abc", "follow_ups": [], "refactors_left": [], "carry_list": [{"item": "1", "ruling": "resolved in abc"}],
        "verified": "Read the whole diff.", "added_tickets": [],
        "findings": [
            {"severity": "Blocking", "location": "api/src/a.py:3", "defect": "The lock is taken after the read",
             "fix": "Take it before.", "outside_batch": False},
            {"severity": "Nit", "location": "api/src/b.py:9", "defect": "A misleading name.", "fix": "Rename it",
             "outside_batch": True}]})
    out.write_text(answer)
print(json.dumps({"type": "item.completed", "item": {"id": "1", "type": "agent_message", "text": answer}}))
print(json.dumps({"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 0, "output_tokens": 200}}))
'''


def git(*args: str, cwd: Path) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


class SecondModelTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.root = root
        bin_dir = root / "bin"
        bin_dir.mkdir()
        (bin_dir / "codex").write_text(FAKE_CODEX)
        (bin_dir / "codex").chmod(0o755)
        self.home = root / "codex-home"
        self.home.mkdir()
        (self.home / "auth.json").write_text("{}")
        self.log = root / "codex.log"
        self.log.write_text("")
        self.repo = root / "ws" / "api"
        self.repo.mkdir(parents=True)
        git("init", "-q", "-b", "main", cwd=self.repo)
        git("config", "user.email", "t@example.com", cwd=self.repo)
        git("config", "user.name", "T", cwd=self.repo)
        for n in range(3):
            (self.repo / f"f{n}.txt").write_text(f"{n}\n")
            git("add", ".", cwd=self.repo)
            git("commit", "-q", "-m", f"c{n}", cwd=self.repo)
        self.head = git("rev-parse", "HEAD", cwd=self.repo)
        self.ws = root / "ws"
        agents = self.ws / ".claude" / "agents"
        agents.mkdir(parents=True)
        for path in TEMPLATES.glob("deliver-*.md"):
            (agents / path.name).write_text(path.read_text().replace("{profile extract", "Profile facts {profile extract"))
        (self.ws / "docs" / "agents").mkdir(parents=True)
        (self.ws / "docs" / "agents" / "delivery-profile.md").write_text("# Delivery profile\n")
        self.brief = self.ws / ".deliver" / "b1" / "briefs" / "correctness.md"
        self.brief.parent.mkdir(parents=True)
        self.brief.write_text("Review batch b1: base abc, head def.\n")
        self.resets = int((datetime.now(timezone.utc) + timedelta(days=2)).timestamp())
        self.env = dict(os.environ, PATH=f"{bin_dir}{os.pathsep}{os.environ['PATH']}", CODEX_HOME=str(self.home),
                        DELIVER_SECOND_MODEL_SWITCH=str(root / "switch.json"), DELIVER_SECOND_MODEL_DIR=str(root / "record"),
                        DELIVER_SLOT_DIR=str(root / "slots"), FAKE_CODEX_LOG=str(self.log),
                        FAKE_CODEX_RESETS=str(self.resets))
        for name in ("DELIVER_CODEX", "DELIVER_PROFILE", "FAKE_CODEX_MODE", "FAKE_CODEX_SECONDS", "FAKE_CODEX_ANSWER"):
            self.env.pop(name, None)

    def tearDown(self):
        for pid_file in self.root.glob("**/*.pid"):
            try:
                os.killpg(int(pid_file.read_text()), signal.SIGKILL)
            except (ProcessLookupError, ValueError, PermissionError):
                pass
        self.tmp.cleanup()

    def codex(self, *args: str, env: dict | None = None, cwd: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(CODEX), *args], env={**self.env, **(env or {})}, cwd=cwd or self.ws,
                              capture_output=True, text=True, timeout=120)

    def switch_on(self, **settings) -> None:
        (self.root / "switch.json").write_text(json.dumps({"on": True, "homes": [str(self.home)], **settings}))

    def review(self, *extra: str, label: str = "correctness", wait: str = "30", env: dict | None = None,
               worktree: str = "wt-correctness") -> subprocess.CompletedProcess:
        return self.codex("review", "--agent-type", "deliver-correctness-reviewer", "--label", label, "--slug", "b1",
                          "--brief", str(self.brief), "--runs", str(self.ws / ".deliver" / "b1" / "second-model"),
                          "--agents-dir", str(self.ws / ".claude" / "agents"),
                          "--worktree", str(self.repo), str(self.repo / ".worktrees" / worktree), self.head,
                          "--wait", wait, *extra, env=env)

    def exec_calls(self) -> list[dict]:
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def record(self) -> dict:
        return json.loads((self.root / "record" / "status.json").read_text())

    # The switch

    def test_off_without_a_switch_file(self):
        status = self.codex("status")
        self.assertIn("switch: off", status.stdout)
        self.assertIn("reviews now: Claude (off)", status.stdout)
        review = self.review()
        self.assertEqual(review.returncode, 4)
        self.assertEqual(review.stdout.strip(), "SECOND MODEL UNAVAILABLE: the switch is off")
        self.assertEqual(self.exec_calls(), [])

    def test_on_needs_a_warm_up_and_the_parallel_test(self):
        refused = self.codex("on")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("hasn't been warmed up", refused.stdout)
        warm = self.codex("warm-up")
        self.assertEqual(warm.returncode, 0, warm.stdout + warm.stderr)
        refused = self.codex("on")
        self.assertIn("the parallel test hasn't passed", refused.stdout)
        test = self.codex("parallel-test", "--repo", str(self.repo), "--range", "HEAD~2..HEAD")
        self.assertEqual(test.returncode, 0, test.stdout + test.stderr)
        self.assertEqual(test.stdout.count(": ok"), 3)
        self.assertEqual(len([c for c in self.exec_calls() if "-s" in c["args"] and "workspace-write" in c["args"]]), 3)
        turned = self.codex("on")
        self.assertEqual(turned.returncode, 0, turned.stdout)
        switch = json.loads((self.root / "switch.json").read_text())
        self.assertTrue(switch["on"])
        self.assertEqual(switch["homes"], [str(self.home)])
        profile = (self.home / "deliver-review.config.toml").read_text()
        self.assertIn('model_reasoning_effort = "high"', profile)
        self.assertIn('approval_policy = "never"', profile)
        self.assertIn("network_access = true", profile)
        self.assertIn("reviews now: the second model", self.codex("status").stdout)
        self.assertEqual(self.codex("off").returncode, 0)
        self.assertIn("reviews now: Claude (off)", self.codex("status").stdout)

    def test_a_sign_in_failure_in_the_parallel_test_asks_for_a_sign_in_per_slot(self):
        self.assertEqual(self.codex("warm-up").returncode, 0)
        test = self.codex("parallel-test", "--repo", str(self.repo), "--range", "HEAD~1..HEAD",
                          env={"FAKE_CODEX_MODE": "signin"})
        self.assertEqual(test.returncode, 1)
        self.assertIn("Sign in once per review slot", test.stdout)
        self.assertFalse(self.record()["parallelTest"]["passed"])
        self.assertIn("parallel failure", self.codex("status").stdout)

    # One review

    def test_a_review_renders_the_findings_and_removes_its_worktree(self):
        self.switch_on()
        review = self.review()
        self.assertEqual(review.returncode, 0, review.stdout + review.stderr)
        lines = review.stdout.splitlines()
        self.assertEqual(lines[0], "# Correctness findings: b1")
        self.assertRegex(lines[2], r"^Reviewed by: gpt-6\.2-astra; Codex CLI 0\.175\.0, reasoning high, \d+ min; "
                                   r"Codex weekly 21% to 23\.5% used, resets ")
        self.assertIn("## Blocking\n1. api/src/a.py:3: The lock is taken after the read. Fix: Take it before.", review.stdout)
        self.assertIn("## Nit\n1. api/src/b.py:9: A misleading name (outside the batch). Fix: Rename it.", review.stdout)
        self.assertIn("## Should-fix\nnone", review.stdout)
        self.assertIn("| 1 | resolved in abc |", review.stdout)
        call = self.exec_calls()[0]
        worktree = str(self.repo / ".worktrees" / "wt-correctness")
        self.assertEqual(call["root"], worktree)
        self.assertTrue(call["rootExists"], "the worktree exists while Codex runs")
        for flag in ("--json", "--output-schema", "-p", "deliver-review", "workspace-write", "gpt-6.2-astra"):
            self.assertIn(flag, call["args"])
        self.assertEqual(call["args"][call["args"].index("--add-dir") + 1], str(self.root / "slots"))
        self.assertEqual(call["profile"], str(self.ws / "docs" / "agents" / "delivery-profile.md"))
        self.assertIn("# The role\n\nYou are the correctness reviewer", call["prompt"])
        self.assertIn("Profile facts {profile extract", call["prompt"])
        self.assertIn("# Your brief\n\nReview batch b1", call["prompt"])
        self.assertIn(f"`{worktree}` for `{self.repo}` at `{self.head}`", call["prompt"])
        self.assertFalse(Path(worktree).exists())
        self.assertNotIn(worktree, git("worktree", "list", cwd=self.repo))
        self.assertEqual(self.record()["weekly"]["usedPercent"], 23.5)
        runs = (self.root / "record" / "runs.jsonl").read_text().splitlines()
        self.assertEqual(json.loads(runs[-1])["outcome"], "ok")
        again = self.review()
        self.assertEqual(again.stdout, review.stdout)
        self.assertEqual(len(self.exec_calls()), 1, "the same brief returns the finished run instead of starting another")

    def test_a_long_review_answers_still_running_and_is_picked_up_again(self):
        self.switch_on()
        slow = {"FAKE_CODEX_SECONDS": "3"}
        first = self.review(wait="0.5", env=slow)
        self.assertEqual(first.returncode, 3, first.stdout + first.stderr)
        self.assertIn("still running", first.stdout)
        second = self.review(wait="30", env=slow)
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(len(self.exec_calls()), 1)

    def test_a_usage_limit_falls_back_and_holds_until_the_reset(self):
        self.switch_on()
        review = self.review(env={"FAKE_CODEX_MODE": "limit"})
        self.assertEqual(review.returncode, 4)
        self.assertEqual(review.stdout.strip(), "SECOND MODEL UNAVAILABLE: Codex is at its usage limit")
        until = datetime.strptime(self.record()["limit"]["until"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        self.assertEqual(int(until.timestamp()), self.resets)
        self.assertIn("reviews now: Claude (Codex is at its usage limit until", self.codex("status").stdout)
        self.assertFalse((self.repo / ".worktrees" / "wt-correctness").exists())
        later = self.review(label="quality", worktree="wt-quality")
        self.assertEqual(later.returncode, 4)
        self.assertIn("SECOND MODEL UNAVAILABLE: Codex is at its usage limit until", later.stdout)
        self.assertEqual(len(self.exec_calls()), 1, "a recorded limit spends no second run")

    def test_an_expired_sign_in_holds_until_the_user_signs_in_again(self):
        self.switch_on()
        review = self.review(env={"FAKE_CODEX_MODE": "signin"})
        self.assertEqual(review.returncode, 4)
        self.assertIn("sign-in has expired", review.stdout)
        self.assertIn("reviews now: Claude (Codex's sign-in expired at", self.codex("status").stdout)
        later = time.time() + 120
        os.utime(self.home / "auth.json", (later, later))
        self.assertIn("reviews now: the second model", self.codex("status").stdout)
        fine = self.review(label="quality-retry", worktree="wt-retry")
        self.assertEqual(fine.returncode, 0, fine.stdout)
        self.assertNotIn("signIn", self.record())

    def test_a_crash_falls_back_without_holding_later_reviews(self):
        self.switch_on()
        review = self.review(env={"FAKE_CODEX_MODE": "crash"})
        self.assertEqual(review.returncode, 4)
        self.assertIn("the Codex run failed: thread 'main' panicked", review.stdout)
        self.assertIn("reviews now: the second model", self.codex("status").stdout)

    def test_a_review_past_its_time_limit_is_stopped(self):
        self.switch_on(timeoutMinutes=0.03)
        review = self.review(env={"FAKE_CODEX_SECONDS": "60"})
        self.assertEqual(review.returncode, 4, review.stdout)
        self.assertIn("ran past its 0.03-minute limit", review.stdout)

    def test_a_dead_review_starts_once_more_then_gives_up(self):
        self.switch_on()
        slow = {"FAKE_CODEX_SECONDS": "60"}
        runs = self.ws / ".deliver" / "b1" / "second-model"

        def kill_run():
            run = next(p for p in runs.iterdir() if ".died-" not in p.name)
            for name in ("supervisor.pid", "codex.pid"):
                deadline = time.time() + 10
                while not (run / name).exists() and time.time() < deadline:
                    time.sleep(0.1)
                try:
                    os.killpg(int((run / name).read_text()), signal.SIGKILL)
                except (ProcessLookupError, FileNotFoundError):
                    pass
            time.sleep(0.3)

        self.assertEqual(self.review(wait="0.5", env=slow).returncode, 3)
        kill_run()
        again = self.review(wait="0.5", env=slow)
        self.assertEqual(again.returncode, 3, again.stdout)
        self.assertEqual(len([p for p in runs.iterdir() if ".died-1" in p.name]), 1)
        kill_run()
        last = self.review(wait="0.5", env=slow)
        self.assertEqual(last.returncode, 4, last.stdout)
        self.assertIn("died twice", last.stdout)

    def test_an_existing_path_that_is_not_a_review_worktree_is_left_alone(self):
        self.switch_on()
        taken = self.repo / ".worktrees" / "wt-correctness"
        git("worktree", "add", "-q", "-b", "batch/b1", str(taken), cwd=self.repo)
        review = self.review()
        self.assertEqual(review.returncode, 4)
        self.assertIn("isn't a detached worktree", review.stdout)
        self.assertTrue(taken.exists())

    # Rendering the workflow

    def render(self, *agent_types: str, extra: tuple = ()) -> tuple[subprocess.CompletedProcess, str]:
        args = [sys.executable, str(WORKFLOW), "render", "--slug", "b1", "--step", "final review", "--phase", "Final review"]
        for t in agent_types:
            args += ["--agent-type", t]
        result = subprocess.run([*args, *extra], cwd=self.ws, env=self.env, capture_output=True, text=True, timeout=60)
        script = Path(result.stdout.splitlines()[0]).read_text() if result.returncode == 0 else ""
        return result, script

    def test_render_with_the_switch_off_changes_nothing(self):
        result, script = self.render("deliver-correctness-reviewer", "deliver-quality-reviewer")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("const SECOND = null", script)
        self.assertNotIn("second model", result.stdout)
        settings = subprocess.run([sys.executable, str(WORKFLOW), "settings"], cwd=self.ws, env=self.env,
                                  capture_output=True, text=True)
        self.assertNotIn("review-wrapper", settings.stdout)
        self.assertNotIn("reviews:", settings.stdout)

    def test_render_with_the_switch_on_puts_reviewers_on_the_second_model(self):
        self.switch_on()
        result, script = self.render("deliver-correctness-reviewer", "deliver-quality-reviewer")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("second model: deliver-correctness-reviewer, deliver-quality-reviewer review on gpt-6.2-astra", result.stdout)
        second = json.loads(re.search(r"^const SECOND = (.*)$", script, re.MULTILINE).group(1))
        self.assertEqual(second["agentTypes"], ["deliver-correctness-reviewer", "deliver-quality-reviewer"])
        self.assertEqual(second["wrapper"]["settings"], {"model": "claude-haiku-5-5", "effort": "low"})
        self.assertIn("Exit 3 means the review is still running", second["wrapper"]["prompt"])
        self.assertEqual(second["runs"], str((self.ws / ".deliver" / "b1" / "second-model").resolve()))
        _, spot = self.render("deliver-correctness-reviewer", extra=("--claude",))
        self.assertIn("const SECOND = null", spot)
        _, fix = self.render("deliver-fixer")
        self.assertIn("const SECOND = null", fix)
        settings = subprocess.run([sys.executable, str(WORKFLOW), "settings"], cwd=self.ws, env=self.env,
                                  capture_output=True, text=True)
        self.assertIn("review-wrapper", settings.stdout)
        self.assertIn("reviews: on the second model", settings.stdout)

    def test_render_with_codex_unable_says_why(self):
        self.switch_on()
        (self.home / "auth.json").unlink()
        result, script = self.render("deliver-correctness-reviewer")
        self.assertIn("const SECOND = null", script)
        self.assertIn("second model: Claude reviews, because no Codex home is signed in", result.stdout)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_the_workflow_falls_back_to_claude_unless_at_the_cap(self):
        self.switch_on()
        _, script = self.render("deliver-correctness-reviewer", "deliver-quality-reviewer")
        body = re.sub(r"^export const meta = \{.*?\n\}\n", "", script, flags=re.DOTALL)
        harness = self.root / "harness.mjs"
        harness.write_text(
            "const replies = JSON.parse(process.argv[2]); const calls = [];\n"
            "const agent = async (prompt, opts) => { calls.push({prompt, opts}); const r = replies[opts.label];"
            " if (r === 'THROW') throw new Error('not found'); return r ?? null };\n"
            "const parallel = thunks => Promise.all(thunks.map(t => t().catch(() => null)));\n"
            "const phase = () => {}; const log = () => {}; const args = JSON.parse(process.argv[3]);\n"
            "const result = await (async () => {\n" + body + "\n})();\n"
            "console.log(JSON.stringify({result, calls}));\n")
        brief = str(self.brief)
        entries = [{"label": "correctness", "agentType": "deliver-correctness-reviewer", "briefFile": brief,
                    "worktrees": [{"repo": str(self.repo), "path": "/w/c", "head": "abc"}]},
                   {"label": "quality", "agentType": "deliver-quality-reviewer", "briefFile": brief,
                    "worktrees": [{"repo": str(self.repo), "path": "/w/q", "head": "abc"}]}]

        def run(replies: dict, at_cap: bool = False) -> dict:
            out = subprocess.run(["node", str(harness), json.dumps(replies), json.dumps({"agents": entries, "atCap": at_cap})],
                                 capture_output=True, text=True, timeout=60)
            self.assertEqual(out.returncode, 0, out.stderr)
            return json.loads(out.stdout)

        both = run({"correctness · gpt-6.2-astra": "# Correctness findings: b1", "quality · gpt-6.2-astra": "# Quality findings: b1"})
        self.assertEqual(both["result"], {"correctness · gpt-6.2-astra": "# Correctness findings: b1",
                                          "quality · gpt-6.2-astra": "# Quality findings: b1"})
        wrapper = both["calls"][0]
        self.assertEqual(wrapper["opts"]["model"], "claude-haiku-5-5")
        self.assertNotIn("agentType", wrapper["opts"])
        self.assertIn("'--worktree' '" + str(self.repo) + "' '/w/c' 'abc'", wrapper["prompt"])
        self.assertIn("'--agent-type' 'deliver-correctness-reviewer'", wrapper["prompt"])

        fallback = run({"correctness · gpt-6.2-astra": "SECOND MODEL UNAVAILABLE: Codex is at its usage limit",
                        "quality · gpt-6.2-astra": "THROW", "correctness": "# Correctness findings: b1 (Claude)",
                        "quality": "# Quality findings: b1 (Claude)"})
        self.assertEqual(fallback["result"]["correctness"], "# Correctness findings: b1 (Claude)")
        self.assertEqual(fallback["result"]["correctness · gpt-6.2-astra"], "SECOND MODEL UNAVAILABLE: Codex is at its usage limit")
        self.assertTrue(fallback["result"]["quality · gpt-6.2-astra"].startswith("SECOND MODEL UNAVAILABLE: the wrapper agent failed"))
        claude = [c for c in fallback["calls"] if c["opts"]["label"] == "correctness"][0]
        self.assertEqual(claude["opts"]["agentType"], "deliver-correctness-reviewer")
        self.assertEqual(claude["opts"]["model"], "claude-opus-5-5")
        self.assertEqual(claude["prompt"], f"Your brief is in {brief}. Read that file first: it is your whole brief.")

        capped = run({"correctness · gpt-6.2-astra": None, "quality · gpt-6.2-astra": "# Quality findings: b1"}, at_cap=True)
        self.assertEqual(capped["result"]["correctness · gpt-6.2-astra"], "SECOND MODEL UNAVAILABLE: the wrapper ended without a report")
        self.assertNotIn("correctness", capped["result"])
        self.assertEqual(len(capped["calls"]), 2)


if __name__ == "__main__":
    unittest.main()
