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
import subprocess
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from errors import Refusal

BRIEF = Path(__file__).resolve().parent.parent / "reference" / "reader.md"
MODEL = "haiku"
SECONDS = 480  # a reader takes about 75 seconds and has taken 200; the session's Bash call waits 600 at most
KEPT_ENV = ("HOME", "PATH", "USER", "LOGNAME", "SHELL", "LANG", "LC_ALL", "TMPDIR")
TOOLS = "Read,Write,ToolSearch"
READ_TOOLS = {
    "slack": tuple(f"mcp__claude_ai_Slack__{t}" for t in
                   ("slack_search_public_and_private", "slack_read_channel", "slack_read_thread")),
    "linear": tuple(f"mcp__claude_ai_Linear__{t}" for t in
                    ("list_issues", "get_issue", "get_notifications", "list_comments")),
    "mail": ("mcp__claude_ai_Microsoft_365",),  # the connector only searches and reads, so all of it
}


@dataclass(frozen=True)
class Reading:
    """One run of the reader: the sweep's folder, the sources it sweeps, and the session id its transcript gets."""
    folder: Path
    sources: tuple[str, ...]
    session: str = field(default_factory=lambda: str(uuid.uuid4()))

    @classmethod
    def of(cls, folder: str, state: Path) -> Reading:
        path = Path(folder).resolve()
        if path.parent != (state / "sweeps").resolve() or not (path / "input.json").is_file():
            raise Refusal(f"{folder} isn't a sweep's folder; `sweep-input` makes one")
        try:
            sources = tuple(json.loads((path / "input.json").read_text(encoding="utf-8"))["sources"])
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise Refusal(f"{path / 'input.json'} can't be read ({error})") from None
        return cls(path, sources)

    def command(self) -> list[str]:
        allowed = [f"Read(/{self.folder}/**)", f"Edit(/{self.folder}/**)", "Read(~/.claude/projects/**/tool-results/**)",
                   *(tool for source in self.sources for tool in READ_TOOLS.get(source, ()))]
        return [_claude(), "-p", "--model", MODEL, "--output-format", "json", "--session-id", self.session,
                "--setting-sources", "project", "--permission-mode", "dontAsk", "--tools", TOOLS,
                "--allowedTools", *allowed]

    def brief(self) -> str:
        return BRIEF.read_text(encoding="utf-8").replace("DIR", str(self.folder))


def run(reading: Reading) -> dict:
    """Runs the reader and says how it went: its one-line reply, or why there is none, whether it wrote `result.json`,
    and how many candidates it found. A run past its time is stopped."""
    began = time.monotonic()
    outcome = {"dir": str(reading.folder), "session": reading.session}
    try:
        done = subprocess.run(reading.command(), cwd=reading.folder.parent, env=_environment(), input=reading.brief(),
                              capture_output=True, text=True, timeout=_seconds())
    except FileNotFoundError:
        outcome["error"] = "the devbox has no `claude` to run the reader with"
    except subprocess.TimeoutExpired:
        outcome["error"] = f"the reader didn't finish within {_seconds():g} seconds and was stopped"
    else:
        outcome.update(_reported(done))
    outcome["seconds"] = round(time.monotonic() - began)
    outcome["wrote"] = (reading.folder / "result.json").is_file()
    outcome["candidates"] = _candidates(reading.folder)
    return outcome


def _candidates(folder: Path) -> int:
    """How many candidates the reader left for the judge."""
    try:
        found = json.loads((folder / "candidates.json").read_text(encoding="utf-8"))["candidates"]
    except (OSError, ValueError, KeyError, TypeError):
        return 0
    return len(found) if isinstance(found, list) else 0


def _environment() -> dict:
    """Only what a login shell on the devbox would give `claude`: none of the desktop app's variables, so the reader
    signs in with the devbox's own login and asks the app for nothing."""
    return {key: os.environ[key] for key in KEPT_ENV if key in os.environ}


def _claude() -> str:
    return os.environ.get("ASSIST_CLAUDE") or shutil.which("claude") or "claude"


def _seconds() -> float:
    return float(os.environ.get("ASSIST_READER_SECONDS") or SECONDS)


def _reported(done: subprocess.CompletedProcess) -> dict:
    """The reader's reply from `claude -p`'s JSON, or the error it ended with."""
    try:
        report = json.loads(done.stdout)
    except ValueError:
        last = (done.stderr.strip().splitlines() or [f"exit {done.returncode}"])[-1]
        return {"error": f"the reader failed: {last[:200]}"}
    reply = " ".join(str(report.get("result") or "").split())[:300]
    if done.returncode != 0 or report.get("is_error"):
        return {"error": f"the reader failed: {reply or report.get('subtype') or f'exit {done.returncode}'}"}
    return {"reply": reply}
