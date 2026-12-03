"""Makes the view's test fixture: a neutral agenda built through agenda.py's own CLI, and `view` printed from it.

Run it from anywhere: python3 make_fixture.py. It writes hooks/view.fixture.ts beside it. Keep the names made up.
"""
import atexit
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

here = Path(__file__).resolve().parent
scripts, out_dir = here.parent / "scripts", here / "hooks"
root = Path(tempfile.mkdtemp(prefix="assist-fixture-"))
atexit.register(shutil.rmtree, root, True)
(root / "sessions").mkdir()
# The assistant session runs while this script does.
(root / "sessions" / f"{os.getpid()}-assistant-1.json").write_text(
    json.dumps({"pid": os.getpid(), "sessionId": "assistant-1", "cwd": "/home/user", "kind": "interactive",
                "status": "idle"}))
# The user's other sessions: one waits for them and has a page on claude.ai, one is at work, one sits idle.
for n, (session, fields) in enumerate({
    "sess-1": {"name": "Orion readiness", "cwd": "/home/user/Dev/orion", "status": "waiting",
               "bridgeSessionId": "session_01ORION"},
    "sess-2": {"name": "Polaris release notes", "cwd": "/home/user/Dev/polaris", "status": "busy"},
    "sess-3": {"name": "Spike on the importer", "cwd": "/home/user/Dev/importer", "status": "idle"},
}.items()):
    (root / "sessions" / f"{n}-{session}.json").write_text(
        json.dumps({"pid": os.getpid(), "sessionId": session, "kind": "interactive", **fields}))
# A goal whose session is sess-1, with the question its to-do came from.
goal = root / "workspace" / ".deliver" / "goals" / "orion-ready" / "goal.json"
goal.parent.mkdir(parents=True)
goal.write_text(json.dumps({"slug": "orion-ready", "phase": "active", "statement": "Get Orion production ready",
                            "owner": "sess-1", "questions": {"Q4": {
                                "title": "PDF or JSON for the web export?", "kind": "decision", "status": "open",
                                "askedAt": "2026-12-02T10:25+01:00"}}}))
(root / "workspaces").write_text(f"{root / 'workspace'}\n")
env = dict(os.environ, ASSIST_STATE_DIR=str(root / "state"), ASSIST_CONFIG=str(root / "config.json"),
           ASSIST_SESSIONS_DIR=str(root / "sessions"), ASSIST_GOAL_WORKSPACES=str(root / "workspaces"),
           ASSIST_PROJECTS_DIR=str(root / "projects"), CLAUDE_CODE_SESSION_ID="assistant-1", TZ="Europe/Oslo")


def run(*args, now="2026-12-02T08:00", stdin=None):
    done = subprocess.run([sys.executable, str(scripts / "agenda.py"), *args], env=dict(env, ASSIST_NOW=now),
                          input=stdin, capture_output=True, text=True)
    if done.returncode != 0:
        sys.exit(f"{args}: {done.stderr}")
    return json.loads(done.stdout) if done.stdout.strip() else None


def add(*args, now="2026-12-02T08:00"):
    return run("add", *args, now=now)["id"]


run("claim")
renew = add("todo", "Renew the TLS certificate for staging", "--due", "2026-12-01", now="2026-11-30T09:00")
travel = add("todo", "Book travel for the customer demo", now="2026-12-01T09:00")
add("note", "Band idea: count down to the next meeting", "--text", "before the demo on Thursday", now="2026-12-01T16:00")
add("note", "Ask Erik how the test environment seeds its data", now="2026-12-02T08:10")
add("link", "Orion readiness checklist", "--url", "https://docs.example/orion", now="2026-12-01T10:00")
add("waiting", "Ola: review of the allowlist PR", "--due", "2026-12-04", now="2026-12-01T11:00")
add("event", "1:1 with Ola", "--start", "2026-12-02T14:00", "--end", "2026-12-02T14:30",
    "--remind", "2026-12-02T13:55", now="2026-12-01T12:00")
add("event", "Standup", "--start", "2026-12-02T09:00", "--end", "2026-12-02T09:15", now="2026-12-01T12:00")
add("event", "Design review: report builder", "--start", "2026-12-02T11:00", "--end", "2026-12-02T12:00",
    "--source", "calendar", "--ref", "evt-review", "--link", "https://calendar.example/evt/1")
add("event", "Orion sync", "--start", "2026-12-03T10:00", "--end", "2026-12-03T10:30",
    "--source", "calendar", "--ref", "evt-orion", "--link", "https://calendar.example/evt/2")
add("todo", "Reply to Kari about the vendor allowlist", "--due", "2026-12-02T15:00",
    "--source", "slack", "--ref", "C01/1.1", "--link", "https://slack.example/archives/C01/p1", now="2026-12-02T09:30")
add("todo", "OPS-142: live test orders for Contoso", "--due", "2026-12-02",
    "--source", "linear", "--ref", "OPS-142", "--link", "https://linear.example/OPS-142", now="2026-12-02T08:05")
add("todo", "Answer Nina on when the import can be tested",
    "--source", "slack", "--ref", "D02/2.2", "--link", "https://slack.example/archives/D02/p2", now="2026-12-02T10:05")
add("todo", "Orion readiness waits for you (input needed)", "--source", "session", "--ref", "sess-1@1",
    now="2026-12-02T10:20")
add("todo", "Goal orion-ready: PDF or JSON for the web export?", "--source", "goal", "--ref", "orion-ready/Q4@x",
    now="2026-12-02T10:25")
add("waiting", "Northwind: answers to the consolidated follow-up",
    "--source", "mail", "--ref", "msg-77", "--link", "https://mail.example/77", now="2026-12-01T15:00")
add("heads-up", "The support desk moved to the new SSO",
    "--source", "slack", "--ref", "C03/3.3", "--link", "https://slack.example/archives/C03/p3", now="2026-12-02T09:00")
add("heads-up", "The vendor deprecates order replace in API v3 next quarter",
    "--source", "mail", "--ref", "msg-81", "--link", "https://mail.example/81", now="2026-12-02T09:10")
add("heads-up", "Deploy freeze on test from Friday 16:00", now="2026-12-02T09:40")
add("todo", "Send the December invoice summary", "--due", "2026-12-07", now="2026-12-02T10:00")
gone = add("todo", "Order the new badge", now="2026-12-02T08:30")
run("done", gone, now="2026-12-02T10:30")
run("snooze", travel, "2026-12-03T08:00", now="2026-12-02T10:35")
run("apply", "-", now="2026-12-02T10:38", stdin=json.dumps({"swept": {
    "slack": {"ok": True, "readUpTo": "2026-12-02T10:37:00+01:00"},
    "linear": {"ok": False, "error": "rate limited by Linear; trying again next sweep"}}}))
run("off", "2026-12-21", "2026-12-23", now="2026-12-02T10:39")
run("beat", now="2026-12-02T10:34")

view = run("view", now="2026-12-02T10:40")
assert view["assistant"]["up"], view["assistant"]
out_dir.mkdir(parents=True, exist_ok=True)
(out_dir / "view.fixture.ts").write_text(
    "// `agenda.py view` at Wed 2 Dec 2026, 10:40 in Oslo, from an agenda made through the CLI with made-up names.\n"
    "// make_fixture.py makes it; run that again when the view's shape changes.\n"
    "import type { View } from '../types'\n\n"
    f"export const VIEW: View = {json.dumps(view, indent=2, ensure_ascii=False)}\n")
print(json.dumps(view["counts"]))
