"""A sweep's reader: its own `claude -p` on the devbox, with the devbox's login and connectors.

A session in the desktop app gets its connectors from the app on the user's Mac, which approves each call, so while
the Mac is offline every Slack and Linear call fails. The reader runs apart from the session for that reason (ADR
0008): Haiku, the brief in reference/reader.md, no shell, writing only in the sweep's folder, and calling only the
sources' read tools. Its environment holds none of the session's, so it signs in as the devbox's own `claude` does.
Its transcript is kept under a session id the agenda records, so the assistant's spend counts it.
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

import sweep_input
from errors import Refusal

BRIEF = Path(__file__).resolve().parent.parent / "reference" / "reader.md"
MODEL = "haiku"
STOP_AFTER_SECONDS = 480  # a reader takes about 75 seconds and has taken 200; the session's Bash call waits 600
KEPT_ENV = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TMPDIR")
TOOLS = "Read,Write,ToolSearch"
READ_TOOLS = {
    "slack": tuple(f"mcp__claude_ai_Slack__{t}" for t in
                   ("slack_search_public_and_private", "slack_read_channel", "slack_read_thread")),
    "linear": tuple(f"mcp__claude_ai_Linear__{t}" for t in
                    ("list_issues", "get_issue", "get_notifications", "list_comments")),
    "mail": (),  # named one by one once the Microsoft 365 connector can be used; until then mail fails to read
}


@dataclass(frozen=True)
class Reading:
    """One run of the reader: the sweep's folder, the sources it sweeps, its brief, the session id its transcript
    gets, and `home`, the empty folder it runs in, so it reads no other sweep's folder."""
    folder: Path
    sources: tuple[str, ...]
    brief: str
    home: Path
    session: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def of(cls, folder: str, state: Path) -> Reading:
        """A reading for a folder `sweep-input` made, refused when the folder isn't one, has been read already, or
        names a source the reader has no tools for."""
        path = Path(folder).resolve()
        if not sweep_input.is_sweep_folder(path, state):
            raise Refusal(f"{folder} isn't a sweep's folder; `sweep-input` makes one")
        if (path / "result.json").exists():
            raise Refusal(f"{folder} has been read already; `sweep-input` makes a new folder for the next sweep")
        given = sweep_input.given(path)
        sources = given.get("sources") if isinstance(given, dict) else None
        if not isinstance(sources, dict):
            raise Refusal(f"{path / 'input.json'} names no sources to read")
        unknown = sorted(set(sources) - set(READ_TOOLS))
        if unknown:
            raise Refusal(f"the reader has no tools for {', '.join(unknown)}")
        try:
            brief = BRIEF.read_text(encoding="utf-8").replace("DIR", str(path))
        except OSError as error:
            raise Refusal(f"the reader's brief can't be read ({error})") from None
        return cls(path, tuple(sources), brief, state / "reader")

    def command(self) -> list[str]:
        """`claude -p` with nothing but what the reader needs. `--setting-sources project` leaves out the user's
        settings, so no mod or hook of theirs loads; `dontAsk` refuses every tool the allow-list doesn't name, the
        list being the folder (`//` starts an absolute path), the reader's own large results, and the sources' read
        tools. `--allowedTools` takes the rest of the line, so it comes last and the brief goes in on stdin."""
        allowed = [f"Read(/{self.folder}/**)", f"Edit(/{self.folder}/**)",
                   f"Read(~/.claude/projects/*/{self.session}/tool-results/**)",
                   *(tool for source in self.sources for tool in READ_TOOLS[source])]
        return [_claude(), "-p", "--model", MODEL, "--output-format", "json", "--session-id", self.session,
                "--add-dir", str(self.folder), "--setting-sources", "project", "--permission-mode", "dontAsk",
                "--tools", TOOLS, "--allowedTools", *allowed]


def run(reading: Reading) -> dict:
    """Runs the reader and says how it went: its one-line reply, or why there is none, whether it left a result to
    apply, and how many candidates it found. A run past its time is stopped with everything it started. A reader
    that failed leaves no result to apply, even when it wrote one, since it may have stopped before its candidates."""
    began = time.monotonic()
    outcome = {"dir": str(reading.folder), "session": reading.session}
    outcome.update(_launched(reading))
    outcome["seconds"] = round(time.monotonic() - began)
    if "error" not in outcome and not (reading.folder / "result.json").is_file():
        outcome["error"] = "the reader wrote no result.json"
    outcome["wrote"] = "error" not in outcome
    found = sweep_input.found(reading.folder) if outcome["wrote"] else None
    candidates = found.get("candidates") if isinstance(found, dict) else None
    outcome["candidates"] = len(candidates) if isinstance(candidates, list) else 0
    return outcome


def _launched(reading: Reading) -> dict:
    """Runs `claude` in a process group of its own and returns its reply or the error it ended with."""
    reading.home.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        process = subprocess.Popen(reading.command(), cwd=reading.home, env=_environment(), text=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   start_new_session=True)
    except FileNotFoundError:
        return {"error": "the devbox has no `claude` to run the reader with"}
    except OSError as error:
        return {"error": f"`claude` couldn't be started ({error})"}
    try:
        stdout, stderr = process.communicate(reading.brief, timeout=_stop_after())
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)  # its own group, so what it started goes too
        process.communicate()
        return {"error": f"the reader didn't finish within {_stop_after():g} seconds and was stopped"}
    return _reported(process.returncode, stdout, stderr)


def _environment() -> dict:
    """Only what a login shell on the devbox would give `claude`: none of the desktop app's variables, so the reader
    signs in with the devbox's own login and asks the app for nothing."""
    return {key: os.environ[key] for key in KEPT_ENV if key in os.environ}


def _claude() -> str:
    return os.environ.get("ASSIST_CLAUDE") or shutil.which("claude") or "claude"


def _stop_after() -> float:
    return float(os.environ.get("ASSIST_READER_SECONDS") or STOP_AFTER_SECONDS)


def _reported(code: int, stdout: str, stderr: str) -> dict:
    """The reader's reply from `claude -p`'s JSON, or the error it ended with."""
    try:
        report = json.loads(stdout)
    except ValueError:
        report = None
    if not isinstance(report, dict):
        last = (stderr.strip().splitlines() or [f"exit {code}, and no report"])[-1]
        return {"error": f"the reader failed: {last[:200]}"}
    reply = " ".join(str(report.get("result") or "").split())[:300]
    if code != 0 or report.get("is_error"):
        return {"error": f"the reader failed: {reply or report.get('subtype') or f'exit {code}'}"}
    return {"reply": reply}
