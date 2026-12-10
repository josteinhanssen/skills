#!/usr/bin/env python3
"""Reviews on the second model, Codex on the user's ChatGPT sign-in, and the switch that turns them on (ADR 0011).

Usage:
  codex.py status
  codex.py warm-up [--home <dir>] [--model <model>]
  codex.py parallel-test --repo <path> [--range <a>..<b>] [--runs <n>] [--home <dir>] [--model <model>]
  codex.py on [--home <dir>]... [--model <model>] [--effort <effort>] [--network on|off] [--timeout <minutes>]
              [--without-parallel-test]
  codex.py off
  codex.py review --agent-type <reviewer agent> --label <label> --slug <slug> --brief <file> --runs <dir>
                  --agents-dir <dir> --worktree <repo> <head> [--worktree ...] [--out <file>] [--wait <seconds>]
  codex.py review --role-file <file> --heading <heading> --label <label> --slug <slug> --brief <file> --runs <dir>
                  (--worktree <repo> <head> | --cwd <dir>) [--out <file>] [--wait <seconds>]
  codex.py available

**The switch** is machine-wide: `~/.config/deliver/second-model.json` (DELIVER_SECOND_MODEL_SWITCH
sets another path), read by every session and workspace on the machine. Without the file it is off.
Off, `workflow.py render` puts no review on Codex, and every review runs on Claude as before. On, it
holds Codex's model and reasoning effort, the CODEX_HOME directories signed in for reviews, whether
the review's sandbox has network access, and a review's time limit. `on` turns it on only when the
CLI is installed, every home is signed in and warmed up, and, with one home, the parallel test has
passed; `off` turns it off and keeps the settings.

**Whether Codex can review now** (`availability`, which `workflow.py render` asks): the switch is on,
`codex` is on PATH, no usage limit is recorded whose reset is still ahead, and a home is signed in
(`codex login status` exits 0) with no expired sign-in recorded that the user hasn't signed in
again since (its `auth.json` changed after it was recorded). `status` prints the answer and why, and the machine-wide
record in `~/.cache/deliver/second-model/` (DELIVER_SECOND_MODEL_DIR): `status.json`, and
`runs.jsonl` with one line per finished run.

**`review`** is the command the Haiku wrapper agent runs. The first call starts the review in the
background and every call waits up to --wait seconds (default 540) for it, so the wrapper's Bash
call stays under its 10-minute limit. Exit 3 prints `still running`, and the same command again
waits on, or returns the result. Exit 0 prints the findings in the role's format; exit 4 prints
one line, `SECOND MODEL UNAVAILABLE: <reason>`, when the switch is off, Codex is at its usage limit,
its sign-in has expired, or the run failed, timed out or died twice. A review that would start while
Codex can't review (a recorded limit or expired sign-in) returns that line at once. A run is keyed by its label
and a digest of its inputs under --runs, so a continuation wrapper with the same brief picks up the
same run, finished or not, and a new brief starts a new one. A run that ended without findings is
started afresh by a later call once Codex can review again. --out also saves a finished review's
report to that file, which the orchestrator copies instead of the wrapper's message.

The run starts a supervisor in a session of its own, which outlives the wrapper. It takes a home
(with several, the first signed-in one no other review holds, waiting for one), makes a detached
worktree of each --worktree <repo> at <head> inside the run's directory, where no other review or
agent works, and runs

  codex exec --json -o <run>/last-message.json --output-schema <schema> -m <model> -p deliver-review
             -s workspace-write -C <first worktree> --add-dir <each other worktree> --add-dir <slots dir> -

with the prompt on stdin: `templates/second-model/codex-brief.md`, then the role agent's
instructions (`deliver-<role>.md` below its frontmatter, Profile section included, from --agents-dir
or else `~/.claude/agents`, as Claude Code finds it), then the brief. `-p deliver-review` layers `<home>/deliver-review.config.toml`, which
the run writes: the reasoning effort, `approval_policy = "never"` and the sandbox's network access.
A run past the time limit gets SIGTERM, and SIGKILL 30 seconds later. The supervisor then reads
the events, renders `last-message.json` (JSON in `templates/second-model/findings.schema.json`)
into the role's markdown under a `Reviewed by: <model>; ...` line, removes the worktrees, and
records the outcome. A usage limit is recorded until the window that ran out resets (from the
session's rollout file, else for an hour), and an expired sign-in, per home, until the user signs in
again. A run whose supervisor died is started once more, after its Codex process is stopped and its
worktrees removed. A failed sign-in while another live review held the same home is also recorded as a parallel failure, which
`status` turns into advice: give each review slot a sign-in of its own. Codex's weekly reading,
before and after the run, comes from the `token_count` events of the run's rollout file
(`<home>/sessions/**/rollout-*-<thread id>.jsonl`, the `codex` limit's 10080-minute window), since
`--json` carries no rate limits.

**A review from a role file** (`--role-file`, the `code-review` skill's axes) takes its role from
that file instead of a deliver agent, and renders Codex's findings under --heading: a section one
level below it per severity, then Follow-up when there are any, then Verified. It runs in Codex's
read-only sandbox, in a worktree the run makes (--worktree) or in --cwd as it stands, uncommitted
work included, with `templates/second-model/codex-brief-role-file.md` as the preamble.
**`available`** prints `second model` and exits 0 when Codex can review now, and otherwise prints
`Claude: <why>` and exits 1.

**`warm-up`** runs one short `codex exec` on a home, so its first-run setup happens before any two
runs share it, and records it. --model, here or on `parallel-test`, sets the switch's model first,
since the model is part of what they test. **`parallel-test`** starts --runs reviews (default 3) of one commit
range at once on one home, the way parallel reviews share a sign-in, and reports each run, and
whether a token refresh happened while they ran. It exits 1 when any run fails; a failed sign-in
means each review slot needs a sign-in of its own (`on --home <dir> --home <dir> ...`, one
`codex login --device-auth` each with CODEX_HOME set to that dir). A home without a token refresh
during the test passed without testing the lock; the first reviews keep testing it.
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).absolute().parent
sys.path.insert(0, str(HERE))

from slot import slot_dir  # noqa: E402  the slots' directory, which Codex may write in
TEMPLATES = HERE.parent / "templates" / "second-model"
SCHEMA = TEMPLATES / "findings.schema.json"
BRIEF_PREAMBLE = TEMPLATES / "codex-brief.md"
ROLE_FILE_PREAMBLE = TEMPLATES / "codex-brief-role-file.md"
WRAPPER_PROMPT = TEMPLATES / "review-wrapper.md"
PROFILE_NAME = "deliver-review"
UNAVAILABLE = "SECOND MODEL UNAVAILABLE"
EXIT_RUNNING = 3
EXIT_UNAVAILABLE = 4
# The reviewer roles the second model takes over, with the heading their findings start with.
REVIEWERS = {
    "deliver-correctness-reviewer": "# Correctness findings",
    "deliver-quality-reviewer": "# Quality findings",
    "deliver-stand-in-reviewer": None,
}
DEFAULTS = {"on": False, "model": "gpt-6.2-astra", "effort": "high", "homes": [], "network": True,
            "timeoutMinutes": 120}
# Codex's reasoning efforts (`codex debug models`), which aren't Claude's: Codex has ultra too.
EFFORTS = ("low", "medium", "high", "xhigh", "max", "ultra")
WEEK_MINUTES = 10080
LIMIT = re.compile(r"hit your usage limit|usage_limit_reached", re.IGNORECASE)
# Every expired, revoked or reused sign-in ends "Please log out and sign in again"; a bare "Failed to
# refresh token: <error>" is a network error that the next run may not meet, so it isn't one.
SIGN_IN = re.compile(r"sign in again|not logged in|login required", re.IGNORECASE)
REUSED = re.compile(r"already used|refresh_token_reused", re.IGNORECASE)
TEST_PROMPT = """Review the commits in {range} of the repository in your working directory, which is a
detached worktree at {head}. Look for bugs the commits introduce. Read with `git log`, `git show`
and `git diff`. Don't run builds or tests, and change no file. Your final message is a JSON object in
the output schema you were given: put each defect under `findings`, and leave the fields you have no
use for empty. Spend no more than about ten minutes."""
# Where a review from a role file reads, for its preamble's {place}.
READ_WORKTREE = """**You read a worktree the script made: {places}.** It is a detached checkout of the reviewed head.
  Run your commands there, in Codex's read-only sandbox: they can read any file and write nothing. Don't build, test or
  install anything, and never create, move or remove a worktree."""
READ_CHECKOUT = """**You read the user's checkout, `{cwd}`, as it stands, uncommitted work included.** Run your commands
  there, in Codex's read-only sandbox: they can read any file and write nothing. Don't build, test or install anything."""


# Places and the record

def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def stamp(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_stamp(text: str | None) -> datetime | None:
    if not text:
        return None
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def local(text: str | None) -> str:
    moment = parse_stamp(text)
    return moment.astimezone().strftime("%Y-%m-%d %H:%M") if moment else "unknown"


def switch_path() -> Path:
    return Path(os.environ.get("DELIVER_SECOND_MODEL_SWITCH") or Path.home() / ".config" / "deliver" / "second-model.json")


def record_dir() -> Path:
    directory = Path(os.environ.get("DELIVER_SECOND_MODEL_DIR") or Path.home() / ".cache" / "deliver" / "second-model")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def default_home() -> str:
    return os.environ.get("CODEX_HOME") or str(Path.home() / ".codex")


def read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{os.getpid()}")
    temporary.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def read_switch() -> dict:
    stored = read_json(switch_path()) or {}
    switch = {**DEFAULTS, **stored}
    if not switch["homes"]:
        switch["homes"] = [default_home()]
    return switch


def write_switch(switch: dict) -> None:
    write_json(switch_path(), {**switch, "changedAt": stamp(utcnow())})


def change_status(change) -> dict:
    """Apply change(status) to `status.json` under its lock, and return the new status."""
    directory = record_dir()
    with open(directory / "status.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        status = read_json(directory / "status.json") or {}
        change(status)
        write_json(directory / "status.json", status)
        return status


def read_status() -> dict:
    return read_json(record_dir() / "status.json") or {}


# The CLI

def codex_binary() -> str | None:
    return os.environ.get("DELIVER_CODEX") or shutil.which("codex")


def codex_env(home: str) -> dict:
    return dict(os.environ, CODEX_HOME=home)


def cli_version(binary: str) -> str:
    try:
        result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    words = result.stdout.split()
    return words[-1] if result.returncode == 0 and words else "unknown"


def logged_in(binary: str, home: str) -> bool:
    """`codex login status` exits 0 when the home holds a sign-in; it reads the stored credentials only."""
    try:
        result = subprocess.run([binary, "login", "status"], env=codex_env(home), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return result.returncode == 0


def auth_changed_at(home: str) -> datetime | None:
    try:
        return datetime.fromtimestamp((Path(home) / "auth.json").stat().st_mtime, timezone.utc)
    except FileNotFoundError:
        return None


def write_profile(home: str, switch: dict) -> None:
    """`<home>/deliver-review.config.toml`, which `-p deliver-review` layers over the home's config.toml.
    Replaced whole, never written in place, since a review starting on the same home may be reading it."""
    text = (f'model = "{switch["model"]}"\nmodel_reasoning_effort = "{switch["effort"]}"\napproval_policy = "never"\n\n'
            f'[sandbox_workspace_write]\nnetwork_access = {"true" if switch["network"] else "false"}\n')
    path = Path(home) / f"{PROFILE_NAME}.config.toml"
    if not path.is_file() or path.read_text(encoding="utf-8") != text:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(f".{path.name}.{os.getpid()}")
        temporary.write_text(text, encoding="utf-8")
        temporary.replace(path)


def availability() -> tuple[bool, str]:
    """(True, "") when Codex can take a review now; otherwise False and why, `off` for a switch that is off."""
    switch = read_switch()
    if not switch["on"]:
        return False, "off"
    binary = codex_binary()
    if not binary:
        return False, "the Codex CLI isn't installed (no `codex` on PATH)"
    status = read_status()
    limit = status.get("limit") or {}
    until = parse_stamp(limit.get("until"))
    if until and until > utcnow():
        return False, f"Codex is at its usage limit until {local(limit['until'])}"
    expired = expired_homes(status)
    if switch["homes"] and all(home in expired for home in switch["homes"]):
        first = expired[switch["homes"][0]]
        return False, (f"Codex's sign-in has expired (at {local(first.get('expiredAt'))}); the user signs in again on the "
                       f"devbox with `CODEX_HOME={switch['homes'][0]} codex login --device-auth`")
    if not any(logged_in(binary, home) for home in switch["homes"] if home not in expired):
        return False, "no Codex home is signed in (`codex login status`)"
    return True, ""


def expired_homes(status: dict) -> dict[str, dict]:
    """The homes whose sign-in a run found expired and the user hasn't signed in again since, with that record."""
    return {home: record for home, record in (status.get("signIn") or {}).items()
            if isinstance(record, dict) and not signed_in_again(home, record)}


def signed_in_again(home: str, expired: dict) -> bool:
    """Whether the home's `auth.json` changed since the failed sign-in was recorded: a new sign-in rewrites it."""
    changed = auth_changed_at(home)
    seen = expired.get("authChangedAt")
    return bool(changed and (seen is None or changed.timestamp() > float(seen) + 1))  # a new sign-in is a person, seconds later


def render_config(agent_types: list[str], slug: str, runs: Path, agents_dir: Path, wrapper: dict) -> dict:
    """The SECOND literal `workflow.py render` writes into a review step's script."""
    switch = read_switch()
    return {"agentTypes": agent_types, "model": switch["model"], "command": str(HERE / "codex.py"), "slug": slug,
            "runs": str(runs.resolve()), "agentsDir": str(agents_dir.resolve()),
            "wrapper": {"prompt": body_of(WRAPPER_PROMPT), "settings": wrapper}}


def body_of(path: Path) -> str:
    """A markdown file's text below its frontmatter."""
    text = path.read_text(encoding="utf-8")
    if text.startswith("---\n"):
        text = text.split("\n---\n", 1)[1]
    return text.strip()


def agent_file(agents_dir: Path, agent_type: str) -> Path | None:
    """A role agent's file: in agents_dir, else in `~/.claude/agents`, the order Claude Code reads them in."""
    for directory in (agents_dir, Path.home() / ".claude" / "agents"):
        path = directory / f"{agent_type}.md"
        if path.is_file():
            return path
    return None


# Running one review

def digest(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode("utf-8")).hexdigest()[:10]


def alive(pid: int, marker: str) -> bool:
    """Whether pid runs and, where /proc shows it, its command line names marker (a run directory).

    A zombie has an empty command line, and so, for a moment, has a process that is still in its
    exec: Popen can return before the kernel has set the new program's arguments. So an empty one
    is read again for up to a second, and counts as dead only for a zombie or a process that ends."""
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    proc = Path(f"/proc/{pid}")
    if not proc.exists():
        return True
    for _ in range(20):
        try:
            state = (proc / "stat").read_text().rsplit(")", 1)[1].split()[0]
            text = (proc / "cmdline").read_bytes().replace(b"\x00", b" ").decode("utf-8", "replace")
        except (OSError, IndexError):
            return False
        if state in ("Z", "X"):
            return False
        if text.strip():
            return marker in text
        time.sleep(0.05)
    return False


def supervisor_alive(run: Path) -> bool:
    try:
        pid = int((run / "supervisor.pid").read_text().strip())
    except (FileNotFoundError, ValueError):
        return False
    return alive(pid, str(run))


def start(run: Path, request: dict) -> None:
    """Write the run's request and start its supervisor in a session of its own."""
    run.mkdir(parents=True, exist_ok=True)
    write_json(run / "request.json", request)
    with open(run / "supervisor.log", "a") as log:
        process = subprocess.Popen([sys.executable, str(HERE / "codex.py"), "supervise", str(run)],
                                   stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    (run / "supervisor.pid").write_text(f"{process.pid}\n")


def unavailable(reason: str) -> dict:
    return {"status": "unavailable", "reason": reason, "report": f"{UNAVAILABLE}: {reason}"}


def ensure_running(run: Path, request: dict) -> dict | None:
    """The run's result when it has one; otherwise start it, or start it again once after it died."""
    result = read_json(run / "result.json")
    if result or supervisor_alive(run):
        return result
    earlier = read_json(run / "request.json")
    if earlier:
        attempts = int(earlier.get("attempts", 1))
        if attempts >= 2:
            result = unavailable("the review died twice before it finished")
            write_json(run / "result.json", result)
            return result
        set_aside(run, earlier, f"died-{attempts}")
        request = {**request, "attempts": attempts + 1}
    start(run, request)
    return None


def set_aside(run: Path, request: dict, suffix: str) -> None:
    """Move a run that won't finish out of its key's way: stop its Codex process and remove its worktrees first."""
    try:
        pid = int((run / "codex.pid").read_text().strip())
        if alive(pid, str(run)):
            os.killpg(pid, signal.SIGKILL)
    except (FileNotFoundError, ValueError, ProcessLookupError, PermissionError):
        pass
    for worktree in request.get("worktrees") or []:
        remove_worktree(worktree)
    n = 1
    while run.with_name(f"{run.name}.{suffix}" + (f"-{n}" if n > 1 else "")).exists():
        n += 1
    run.rename(run.with_name(f"{run.name}.{suffix}" + (f"-{n}" if n > 1 else "")))


def wait_for(run: Path, seconds: float) -> dict | None:
    deadline = time.monotonic() + seconds
    while True:
        result = read_json(run / "result.json")
        if result or time.monotonic() >= deadline:
            return result
        if not supervisor_alive(run):
            time.sleep(1)
            return read_json(run / "result.json")
        time.sleep(min(5.0, max(0.1, deadline - time.monotonic())))


def cmd_review(args) -> int:
    switch = read_switch()
    if not switch["on"]:
        print(f"{UNAVAILABLE}: the switch is off")
        return EXIT_UNAVAILABLE
    if bool(args.worktree) == bool(args.cwd):
        sys.exit("name the place to review: a --worktree per repository, or --cwd")
    if args.agent_type:
        if args.agent_type not in REVIEWERS:
            sys.exit(f"{args.agent_type} isn't a reviewer the second model takes over ({', '.join(REVIEWERS)})")
        if not args.agents_dir or args.cwd:
            sys.exit("a deliver reviewer needs --agents-dir and a --worktree per repository")
        agents_dir = Path(args.agents_dir)
        role = agent_file(agents_dir, args.agent_type)
        if not role:
            sys.exit(f"no role agent {args.agent_type}.md in {agents_dir} or ~/.claude/agents")
        profile, sandbox = os.environ.get("DELIVER_PROFILE") or find_profile(agents_dir), "workspace-write"
    else:
        if not args.heading:
            sys.exit("a review from --role-file needs the --heading its report goes under")
        role = Path(args.role_file).resolve()
        if not role.is_file():
            sys.exit(f"no role file {role}")
        profile, sandbox = None, "read-only"
    brief = Path(args.brief).read_text(encoding="utf-8")
    sources = [(str(Path(r).resolve()), h) for r, h in args.worktree or []]
    cwd = str(Path(args.cwd).resolve()) if args.cwd else None
    key = digest(args.agent_type or str(role), args.heading or "", args.label, brief, json.dumps([sources, cwd]),
                 switch["model"], switch["effort"])
    run = (Path(args.runs) / f"{re.sub(r'[^A-Za-z0-9_.-]+', '-', args.label)}-{key}").absolute()
    worktrees = [{"repo": repo, "path": str(run / f"worktree-{n}-{Path(repo).name}"), "head": head}
                 for n, (repo, head) in enumerate(sources, 1)]
    prompt = (build_prompt(role, brief, worktrees, switch["network"]) if args.agent_type
              else role_file_prompt(role, brief, worktrees, cwd))
    request = {
        "kind": "review", "agentType": args.agent_type, "roleFile": None if args.agent_type else str(role),
        "heading": args.heading, "label": args.label, "slug": args.slug, "prompt": prompt, "worktrees": worktrees,
        "cwd": cwd, "sandbox": sandbox, "model": switch["model"], "effort": switch["effort"], "homes": switch["homes"],
        "network": switch["network"], "timeoutMinutes": switch["timeoutMinutes"], "attempts": 1,
        "startedAt": stamp(utcnow()), "profile": profile,
    }
    if not supervisor_alive(run):
        earlier = read_json(run / "result.json")
        ok, why = availability()
        if earlier and earlier.get("status") != "ok" and ok:
            set_aside(run, read_json(run / "request.json") or {}, "unavailable")  # Codex can review again: try afresh
        elif not earlier and not ok:  # a recorded limit or expired sign-in: don't spend a run finding it again
            print(f"{UNAVAILABLE}: {why}")
            return EXIT_UNAVAILABLE
    deadline = time.monotonic() + args.wait
    result = ensure_running(run, request)
    while result is None:
        result = wait_for(run, max(0.0, deadline - time.monotonic()))
        if result is not None or supervisor_alive(run) or time.monotonic() >= deadline:
            break
        result = ensure_running(run, request)  # the supervisor died: start it once more, or give up
    if not result:
        started = parse_stamp((read_json(run / "request.json") or {}).get("startedAt")) or utcnow()
        print(f"still running: {int((utcnow() - started).total_seconds() // 60)} min since it started "
              f"({run}). Run the same command again.")
        return EXIT_RUNNING
    if result["status"] == "ok" and args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(result["report"].rstrip() + "\n", encoding="utf-8")
    print(result["report"])
    return 0 if result["status"] == "ok" else EXIT_UNAVAILABLE


def cmd_available(args) -> int:
    ok, why = availability()
    print("second model" if ok else f"Claude: {'the switch is off' if why == 'off' else why}")
    return 0 if ok else 1


def find_profile(agents_dir: Path) -> str | None:
    """The workspace's delivery profile, next to the `.claude/agents` the role came from."""
    candidate = agents_dir.resolve().parent.parent / "docs" / "agents" / "delivery-profile.md"
    return str(candidate) if candidate.is_file() else None


def places(worktrees: list[dict]) -> str:
    return "; ".join(f"`{w['path']}` for `{w['repo']}` at `{w['head']}`" for w in worktrees)


def prompt_of(preamble: str, role: Path, brief: str) -> str:
    return f"{preamble.strip()}\n\n# The role\n\n{body_of(role)}\n\n# Your brief\n\n{brief.strip()}\n"


def build_prompt(role: Path, brief: str, worktrees: list[dict], network: bool) -> str:
    """A deliver reviewer's prompt: the deliver preamble, with its worktrees and network access."""
    preamble = (BRIEF_PREAMBLE.read_text(encoding="utf-8").replace("{worktrees}", places(worktrees))
                .replace("{network}", "on: you can reach databases and servers on this machine" if network else "off"))
    return prompt_of(preamble, role, brief)


def role_file_prompt(role: Path, brief: str, worktrees: list[dict], cwd: str | None) -> str:
    """A role file's prompt: the read-only preamble, naming the checkout or the worktree it reads."""
    place = READ_CHECKOUT.format(cwd=cwd) if cwd else READ_WORKTREE.format(places=places(worktrees))
    return prompt_of(ROLE_FILE_PREAMBLE.read_text(encoding="utf-8").replace("{place}", place), role, brief)


# The supervisor

def take_home(homes: list[str], log) -> tuple[str, object | None]:
    """A home for this run. With one home every run shares it; with several, each run holds one whose
    sign-in hasn't expired."""
    if len(homes) == 1:
        return homes[0], None
    told = False
    while True:
        expired = expired_homes(read_status())
        if all(home in expired for home in homes):
            raise RuntimeError("the sign-in has expired on every Codex home")
        for home in (h for h in homes if h not in expired):
            lock = open(record_dir() / f"home-{digest(home)}.lock", "w")
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return home, lock
            except BlockingIOError:
                lock.close()
        if not told:
            print(f"{stamp(utcnow())} waiting for one of {len(homes)} signed-in homes", file=log, flush=True)
            told = True
        time.sleep(10)


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], capture_output=True, text=True)


def make_worktree(worktree: dict) -> None:
    path = Path(worktree["path"])
    if path.exists():
        branch = git("-C", str(path), "symbolic-ref", "-q", "HEAD")
        top = git("-C", str(path), "rev-parse", "--show-toplevel")
        if top.returncode != 0 or Path(top.stdout.strip()).resolve() != path.resolve() or branch.returncode == 0:
            raise RuntimeError(f"{path} exists and isn't a detached worktree left by an earlier review; not touching it")
        removed = git("-C", worktree["repo"], "worktree", "remove", "--force", str(path))
        if removed.returncode != 0:
            raise RuntimeError(f"couldn't remove the leftover worktree {path}: {removed.stderr.strip()}")
    added = git("-C", worktree["repo"], "worktree", "add", "--detach", str(path), worktree["head"])
    if added.returncode != 0:
        raise RuntimeError(f"couldn't make the worktree {path} at {worktree['head']}: {added.stderr.strip()}")


def remove_worktree(worktree: dict) -> None:
    git("-C", worktree["repo"], "worktree", "remove", "--force", worktree["path"])
    git("-C", worktree["repo"], "worktree", "prune")


def run_codex(binary: str, run: Path, request: dict, home: str, log) -> tuple[int, bool]:
    """Run codex exec for the request; return its exit code and whether it was stopped at the time limit."""
    worktrees = request["worktrees"]
    sandbox = request.get("sandbox") or "workspace-write"
    command = [binary, "exec", "--json", "-o", str(run / "last-message.json"), "--output-schema", str(SCHEMA),
               "-m", request["model"], "-p", PROFILE_NAME, "-s", sandbox, "-C", request.get("cwd") or worktrees[0]["path"]]
    env = codex_env(home)
    if sandbox == "workspace-write":
        for w in worktrees[1:]:
            command += ["--add-dir", w["path"]]
        command += ["--add-dir", str(slot_dir())]
    else:
        env["GIT_OPTIONAL_LOCKS"] = "0"  # git status may not refresh the index in a read-only sandbox
    command.append("-")
    if request.get("profile"):
        env["DELIVER_PROFILE"] = request["profile"]
    (run / "last-message.json").unlink(missing_ok=True)
    print(f"{stamp(utcnow())} {' '.join(command)}", file=log, flush=True)
    with open(run / "prompt.md", "w", encoding="utf-8") as prompt:
        prompt.write(request["prompt"])
    with open(run / "prompt.md", encoding="utf-8") as stdin, open(run / "events.jsonl", "w") as stdout, \
            open(run / "stderr.log", "w") as stderr:
        process = subprocess.Popen(command, stdin=stdin, stdout=stdout, stderr=stderr, env=env, start_new_session=True)
        (run / "codex.pid").write_text(f"{process.pid}\n")
        try:
            return process.wait(timeout=float(request["timeoutMinutes"]) * 60), False
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
            return process.returncode, True


def read_events(run: Path) -> tuple[str | None, list[str], dict]:
    """The thread id, the error messages and the last turn's token usage from `events.jsonl`."""
    try:
        return parse_events((run / "events.jsonl").read_text(encoding="utf-8", errors="replace").splitlines())
    except FileNotFoundError:
        return None, [], {}


def parse_events(lines: list[str]) -> tuple[str | None, list[str], dict]:
    """The thread id, the fatal error messages and the last turn's token usage from `codex exec --json` lines."""
    thread, errors, usage = None, [], {}
    for line in lines:
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        kind = event.get("type")
        if kind == "thread.started":
            thread = event.get("thread_id")
        elif kind == "turn.completed":
            usage = event.get("usage") or {}
        elif kind == "turn.failed":
            errors.append(str((event.get("error") or {}).get("message", "")))
        elif kind == "error":
            errors.append(str(event.get("message", "")))
    return thread, [e for e in errors if e], usage


def limit_readings(home: str, thread: str | None) -> list[list[dict]]:
    """Each `codex` limit reading in the run's rollout file, oldest first: its windows, each with its length
    in minutes, used percent and reset time. The first comes after the run's first model call."""
    if not thread:
        return []
    readings = []
    for path in sorted((Path(home) / "sessions").glob(f"**/rollout-*-{thread}.jsonl")):
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            payload = entry.get("payload") if isinstance(entry, dict) else None
            if not isinstance(payload, dict) or payload.get("type") != "token_count":
                continue
            limits = payload.get("rate_limits") or {}
            if not isinstance(limits, dict) or limits.get("limit_id") not in (None, "codex"):
                continue
            windows = [window_of(w) for w in (limits.get("primary"), limits.get("secondary")) if isinstance(w, dict)]
            if windows:
                readings.append(windows)
    return readings


def window_of(window: dict) -> dict:
    try:
        resets = stamp(datetime.fromtimestamp(float(window["resets_at"]), timezone.utc))
    except (KeyError, TypeError, ValueError, OverflowError, OSError):
        resets = None
    try:
        used, minutes = float(window.get("used_percent") or 0), float(window.get("window_minutes") or 0)
    except (TypeError, ValueError):
        used, minutes = 0.0, 0.0
    return {"minutes": minutes, "usedPercent": used, "resetsAt": resets}


def weekly(readings: list[list[dict]]) -> dict | None:
    """Codex's weekly window over the run: used percent at its first and last reading, and when it resets."""
    week = [w for windows in readings for w in windows if abs(w["minutes"] - WEEK_MINUTES) <= WEEK_MINUTES * 0.05]
    return {"atStart": week[0]["usedPercent"], "atEnd": week[-1]["usedPercent"], "resetsAt": week[-1]["resetsAt"]} if week else None


def limit_resets(readings: list[list[dict]]) -> str | None:
    """When a usage limit lifts: the latest reset among the last reading's windows that ran out, else None."""
    spent = [w["resetsAt"] for w in (readings[-1] if readings else []) if w["usedPercent"] >= 100 and w["resetsAt"]]
    return max(spent) if spent else None


def assess(run: Path, request: dict, home: str, code: int, timed_out: bool) -> dict:
    """The run's result: its rendered report when Codex finished, or why it couldn't review."""
    thread, errors, usage = read_events(run)
    readings = limit_readings(home, thread)
    week = weekly(readings)
    try:
        stderr_tail = (run / "stderr.log").read_text(encoding="utf-8", errors="replace").strip().splitlines()[-20:]
    except FileNotFoundError:
        stderr_tail = []
    text = "\n".join(errors + stderr_tail)
    base = {"thread": thread, "usage": usage, "weekly": week, "home": home, "exitCode": code}
    if timed_out:
        return {**base, **unavailable(f"the review ran past its {request['timeoutMinutes']}-minute limit and was stopped"),
                "cause": "failed"}
    findings = read_json(run / "last-message.json")
    if code == 0 and findings is not None:
        try:
            report = render_report(request, findings, reviewed_by(request, week))
        except (KeyError, TypeError, AttributeError) as error:
            return {**base, **unavailable(f"Codex's answer didn't fit the findings schema: {error!r}"), "cause": "failed"}
        return {**base, "status": "ok", "reason": "", "report": report, "cause": "ok"}
    if LIMIT.search(text):
        return {**base, **unavailable("Codex is at its usage limit"), "cause": "limit", "resetsAt": limit_resets(readings)}
    if SIGN_IN.search(text):
        return {**base, **unavailable("Codex's sign-in has expired; the user signs in again on the devbox"),
                "cause": "sign-in", "reused": bool(REUSED.search(text))}
    detail = (errors or stderr_tail or [f"exit {code} with no final message"])[-1].strip()[:300]
    return {**base, **unavailable(f"the Codex run failed: {detail}"), "cause": "failed"}


def reviewed_by(request: dict, weekly: dict | None) -> str:
    started = parse_stamp(request.get("startedAt")) or utcnow()
    minutes = int((utcnow() - started).total_seconds() // 60)
    line = f"Reviewed by: {request['model']}; Codex CLI {request.get('cliVersion', 'unknown')}, reasoning {request['effort']}, {minutes} min"
    if weekly:
        line += (f"; Codex weekly {weekly['atStart']:g}% to {weekly['atEnd']:g}% used, "
                 f"resets {local(weekly['resetsAt'])}")
    return line


# Rendering Codex's JSON into the role's findings format

def sentence(text: str) -> str:
    text = " ".join(str(text).split())
    return text if text.endswith((".", "?", "!")) else f"{text}."


def finding_line(n: int, f: dict, scope: str = "the batch") -> str:
    outside = f" (outside {scope})" if f.get("outside_batch") else ""
    return f"{n}. {f['location']}: {sentence(f['defect'])[:-1]}{outside}. Fix: {sentence(f['fix'])}"


def follow_up_line(n: int, f: dict) -> str:
    needs = " `needs you`" if f.get("needs_you") else ""
    return f"{n}. {f['location']}: {' '.join(str(f['defect']).split()).rstrip('.')}, {sentence(f['why'])}{needs}"


def render_report(request: dict, data: dict, model_line: str) -> str:
    agent_type = request.get("agentType")
    findings = data.get("findings") or []
    follow_ups = data.get("follow_ups") or []
    if request.get("heading"):
        return render_under_heading(request["heading"], findings, follow_ups, data, model_line)
    if agent_type == "deliver-stand-in-reviewer" or request.get("kind") == "test":
        lines = [f"Reviewed head {data.get('reviewed_head') or 'unknown'}", "", model_line, ""]
        for f in findings:
            lines.append(f"{f['severity']} {f['location']}: {sentence(f['defect'])} Fix: {sentence(f['fix'])}")
        if not findings:
            lines.append("No findings.")
        lines += ["", "## Follow-ups"]
        lines += [follow_up_line(n, f) for n, f in enumerate(follow_ups, 1)] or ["none"]
        return "\n".join(lines)
    heading = REVIEWERS[agent_type]
    lines = [f"{heading}: {request['slug']}", "", model_line, ""]
    for severity in ("Blocking", "Should-fix", "Nit"):
        mine = [f for f in findings if f.get("severity") == severity]
        lines.append(f"## {severity}")
        lines += [finding_line(n, f) for n, f in enumerate(mine, 1)] or ["none"]
        lines.append("")
    lines.append("## Follow-up")
    lines += [follow_up_line(n, f) for n, f in enumerate(follow_ups, 1)] or ["none"]
    lines.append("")
    if agent_type == "deliver-quality-reviewer":
        lines.append("## Refactors left")
        lines += [f"- {' '.join(str(r).split())}" for r in data.get("refactors_left") or []] or ["none"]
        lines.append("")
    lines += ["## Carry list", "| Item | Ruling |", "|---|---|"]
    lines += [f"| {c['item']} | {' '.join(str(c['ruling']).split())} |" for c in data.get("carry_list") or []]
    lines += ["", "## Verified", str(data.get("verified") or "").strip() or "nothing recorded"]
    tickets = data.get("added_tickets") or []
    if tickets:
        lines += ["", "## Added tickets"]
        for ticket in tickets:
            lines += [f"### {' '.join(str(ticket['title']).split())}", str(ticket["draft"]).strip(), ""]
    return "\n".join(lines).rstrip()


def render_under_heading(heading: str, findings: list, follow_ups: list, data: dict, model_line: str) -> str:
    """A role file's report: the heading, then a section one level below it per severity, Follow-up and Verified."""
    level = (len(heading) - len(heading.lstrip("#"))) or 1
    section = "#" * (level + 1)
    lines = [heading, "", model_line, ""]
    for severity in ("Blocking", "Should-fix", "Nit"):
        mine = [f for f in findings if f.get("severity") == severity]
        lines.append(f"{section} {severity}")
        lines += [finding_line(n, f, "the change") for n, f in enumerate(mine, 1)] or ["none"]
        lines.append("")
    if follow_ups:
        lines.append(f"{section} Follow-up")
        lines += [follow_up_line(n, f) for n, f in enumerate(follow_ups, 1)]
        lines.append("")
    lines += [f"{section} Verified", str(data.get("verified") or "").strip() or "nothing recorded"]
    return "\n".join(lines)


def record_outcome(run: Path, request: dict, result: dict) -> None:
    """Keep the machine-wide record: the limit, an expired sign-in, Codex's weekly reading, and the run's line."""
    now = utcnow()
    home = result.get("home") or default_home()
    sharing = [p for p in (record_dir() / "active").glob("*.json") if p.stem != run.name and live_on(p, home)]

    def change(status: dict) -> None:
        if result["cause"] == "ok":
            status.pop("limit", None)
            (status.get("signIn") or {}).pop(home, None)
        elif result["cause"] == "limit":
            resets = result.get("resetsAt")
            until = resets if resets and parse_stamp(resets) > now else stamp(now + timedelta(hours=1))
            status["limit"] = {"until": until, "seenAt": stamp(now)}
        elif result["cause"] == "sign-in":
            auth = auth_changed_at(home)
            status.setdefault("signIn", {})[home] = {"expiredAt": stamp(now), "detail": result["reason"],
                                                     "authChangedAt": auth.timestamp() if auth else None}
            if sharing or result.get("reused"):
                status["parallelFailure"] = {"at": stamp(now), "home": home,
                                             "detail": "a sign-in failed while another review used the same home"}
        if result.get("weekly"):
            status["weekly"] = {"usedPercent": result["weekly"]["atEnd"], "resetsAt": result["weekly"]["resetsAt"],
                                "readAt": stamp(now)}
    change_status(change)
    line = {"at": stamp(now), "run": str(run), "kind": request.get("kind"), "label": request.get("label"),
            "slug": request.get("slug"), "agentType": request.get("agentType"), "roleFile": request.get("roleFile"),
            "model": request.get("model"),
            "effort": request.get("effort"), "home": result.get("home"), "outcome": result["cause"],
            "reason": result.get("reason"), "weekly": result.get("weekly"), "usage": result.get("usage"),
            "startedAt": request.get("startedAt")}
    with open(record_dir() / "runs.jsonl", "a", encoding="utf-8") as log:
        log.write(json.dumps(line, ensure_ascii=False) + "\n")


def live_on(active: Path, home: str) -> bool:
    """Whether the review an `active/` record names still runs, on home; a dead supervisor's record doesn't count."""
    record = read_json(active) or {}
    pid = record.get("pid")
    return record.get("home") == home and isinstance(pid, int) and pid > 0 and alive(pid, str(record.get("run") or "supervise"))


def cmd_supervise(args) -> int:
    run = Path(args.run)
    request = read_json(run / "request.json")
    if not request:
        sys.exit(f"no request in {run}")
    active = record_dir() / "active" / f"{run.name}.json"
    made: list[dict] = []
    lease = None
    home = request["homes"][0]
    with open(run / "supervisor.log", "a") as log:
        try:
            binary = codex_binary()
            if not binary:
                raise RuntimeError("the Codex CLI isn't installed (no `codex` on PATH)")
            request["cliVersion"] = cli_version(binary)
            home, lease = take_home(request["homes"], log)
            write_json(active, {"home": home, "startedAt": stamp(utcnow()), "pid": os.getpid(), "run": str(run)})
            write_profile(home, {"model": request["model"], "effort": request["effort"], "network": request["network"]})
            for worktree in request["worktrees"]:
                make_worktree(worktree)
                made.append(worktree)
            code, timed_out = run_codex(binary, run, request, home, log)
            result = assess(run, request, home, code, timed_out)
        except Exception as error:  # noqa: BLE001 (any failure here is a review Claude does instead)
            result = {**unavailable(f"the review couldn't run: {error}"), "cause": "failed", "home": home}
        finally:
            for worktree in made:
                remove_worktree(worktree)
            active.unlink(missing_ok=True)
            if lease:
                lease.close()
        record_outcome(run, request, result)
        write_json(run / "result.json", result)
        print(f"{stamp(utcnow())} {result['cause']}: {result.get('reason') or 'findings ready'}", file=log, flush=True)
    return 0


# Setup: status, warm-up, the parallel test, the switch

def cmd_status(args) -> int:
    switch = read_switch()
    status = read_status()
    binary = codex_binary()
    print(f"switch: {'on' if switch['on'] else 'off'} ({switch_path()}); model {switch['model']}, reasoning {switch['effort']}, "
          f"network {'on' if switch['network'] else 'off'}, time limit {switch['timeoutMinutes']} min")
    print(f"Codex CLI: {f'{binary} ({cli_version(binary)})' if binary else 'not installed'}")
    for home in switch["homes"]:
        signed = logged_in(binary, home) if binary else False
        warm = (status.get("warmUp") or {}).get(home)
        expired = expired_homes(status).get(home)
        print(f"home {home}: {'signed in' if signed else 'not signed in'}; warm-up {local(warm) if warm else 'not run'}"
              + (f"; sign-in expired at {local(expired.get('expiredAt'))}" if expired else ""))
    test = status.get("parallelTest")
    if test:
        print(f"parallel test {local(test.get('at'))}: {'passed' if test.get('passed') else 'failed'}, {test.get('runs')} runs "
              f"on {test.get('home')}; token refreshed during it: {'yes' if test.get('refreshed') else 'no'}"
              + (f"; {test['detail']}" if test.get("detail") else ""))
    else:
        print("parallel test: not run")
    if status.get("parallelFailure"):
        failure = status["parallelFailure"]
        print(f"parallel failure {local(failure.get('at'))} on {failure.get('home')}: {failure.get('detail')}. "
              f"Give each review slot a sign-in of its own (deliver's reference/setup.md, The second model).")
    if status.get("weekly"):
        weekly = status["weekly"]
        print(f"Codex weekly: {weekly['usedPercent']:g}% used at {local(weekly['readAt'])}, resets {local(weekly['resetsAt'])}")
    ok, why = availability()
    print(f"reviews now: {'the second model' if ok else 'Claude'}" + ("" if ok else f" ({why})"))
    try:
        lines = (record_dir() / "runs.jsonl").read_text(encoding="utf-8").splitlines()[-5:]
    except FileNotFoundError:
        lines = []
    for line in lines:
        entry = json.loads(line)
        print(f"  {local(entry['at'])} {entry.get('slug') or '-'} {entry.get('label') or entry.get('kind')}: {entry['outcome']}"
              + (f" ({entry['reason']})" if entry.get("reason") else ""))
    return 0


def quick_run(binary: str, home: str, switch: dict, prompt: str, directory: Path) -> tuple[bool, str]:
    """One short read-only codex exec in directory; (passed, what happened)."""
    write_profile(home, switch)
    out = directory / "last-message.txt"
    command = [binary, "exec", "--json", "--skip-git-repo-check", "-o", str(out), "-m", switch["model"], "-p", PROFILE_NAME,
               "-s", "read-only", "-C", str(directory), prompt]
    try:
        result = subprocess.run(command, env=codex_env(home), capture_output=True, text=True, timeout=600)
    except subprocess.TimeoutExpired:
        return False, "no answer in 10 minutes"
    if result.returncode == 0 and out.is_file() and out.read_text(encoding="utf-8").strip():
        return True, out.read_text(encoding="utf-8").strip()[:80]
    _, errors, _ = parse_events(result.stdout.splitlines())
    detail = (errors or result.stderr.strip().splitlines() or [f"exit {result.returncode}"])[-1]
    return False, detail.strip()[:300]


def with_model(args) -> dict:
    """The switch, after --model, when given, has become its model."""
    switch = read_switch()
    if args.model and args.model != switch["model"]:
        switch["model"] = args.model
        write_switch(switch)
        print(f"model {args.model} is the switch's model now")
    return switch


def cmd_warm_up(args) -> int:
    binary = codex_binary()
    if not binary:
        sys.exit("no `codex` on PATH: install the Codex CLI first (npm install -g @openai/codex)")
    home = args.home or default_home()
    if not logged_in(binary, home):
        sys.exit(f"{home} holds no sign-in. The user signs in on the devbox: CODEX_HOME={home} codex login --device-auth")
    directory = record_dir() / "warm-up"
    directory.mkdir(exist_ok=True)
    passed, detail = quick_run(binary, home, with_model(args), "Reply with the single word: ready", directory)
    if not passed:
        print(f"warm-up on {home} failed: {detail}")
        return 1
    change_status(lambda status: status.setdefault("warmUp", {}).__setitem__(home, stamp(utcnow())))
    print(f"warm-up on {home} passed ({cli_version(binary)}): {detail}")
    return 0


def cmd_parallel_test(args) -> int:
    binary = codex_binary()
    if not binary:
        sys.exit("no `codex` on PATH: install the Codex CLI first")
    switch = with_model(args)
    home = args.home or switch["homes"][0]
    if not (read_status().get("warmUp") or {}).get(home):
        sys.exit(f"run `codex.py warm-up --home {home}` first: the first run on a home sets it up, and two shouldn't do that at once")
    repo = str(Path(args.repo).resolve())
    head = git("-C", repo, "rev-parse", args.range.split("..")[-1] or "HEAD")
    if head.returncode != 0:
        sys.exit(f"{args.range} doesn't resolve in {repo}: {head.stderr.strip()}")
    head = head.stdout.strip()
    batch = record_dir() / "parallel-test" / utcnow().strftime("%Y%m%dT%H%M%SZ")
    auth_before = auth_changed_at(home)
    runs = []
    for n in range(1, args.runs + 1):
        run = batch / f"run-{n}"
        request = {"kind": "test", "label": f"parallel test {n}", "slug": "parallel-test", "agentType": None,
                   "prompt": TEST_PROMPT.format(range=args.range, head=head),
                   "worktrees": [{"repo": repo, "path": str(batch / f"worktree-{n}"), "head": head}],
                   "model": switch["model"], "effort": switch["effort"], "homes": [home], "network": switch["network"],
                   "timeoutMinutes": args.minutes, "attempts": 2, "startedAt": stamp(utcnow()), "profile": None}
        start(run, request)
        runs.append(run)
    print(f"started {args.runs} reviews of {args.range} at once on {home}; waiting for them (up to {args.minutes} min)")
    results = []
    for run in runs:
        result = None
        while result is None:
            result = wait_for(run, 60)
            if result is None and not supervisor_alive(run):
                result = unavailable("its supervisor died")
        results.append(result)
    refreshed = auth_changed_at(home) != auth_before
    failed = [(n, r) for n, r in enumerate(results, 1) if r["status"] != "ok"]
    for n, result in enumerate(results, 1):
        print(f"run {n}: {'ok' if result['status'] == 'ok' else result['reason']}")
    sign_in = any(r.get("cause") == "sign-in" for _, r in failed)
    detail = ("a run failed on its sign-in: give each review slot a sign-in of its own" if sign_in
              else f"{len(failed)} of {args.runs} runs failed" if failed else "")
    change_status(lambda status: status.__setitem__("parallelTest", {
        "at": stamp(utcnow()), "home": home, "runs": args.runs, "passed": not failed, "refreshed": refreshed, "detail": detail}))
    print(f"token refreshed during the test: {'yes' if refreshed else 'no, so the test passed without exercising the sign-in lock'}")
    if sign_in:
        print("A run failed on its sign-in. Sign in once per review slot, each in a CODEX_HOME of its own "
              "(CODEX_HOME=<dir> codex login --device-auth, then codex.py warm-up --home <dir>), "
              "and turn the switch on with one --home per slot.")
    return 1 if failed else 0


def cmd_on(args) -> int:
    binary = codex_binary()
    if not binary:
        sys.exit("no `codex` on PATH: install the Codex CLI first (npm install -g @openai/codex)")
    switch = read_switch()
    homes = [str(Path(h).expanduser()) for h in args.home] if args.home else switch["homes"]
    status = read_status()
    problems = []
    for home in homes:
        if not logged_in(binary, home):
            problems.append(f"{home} holds no sign-in: the user runs CODEX_HOME={home} codex login --device-auth")
        elif not (status.get("warmUp") or {}).get(home):
            problems.append(f"{home} hasn't been warmed up: codex.py warm-up --home {home}")
    test = status.get("parallelTest") or {}
    if len(homes) == 1 and not args.without_parallel_test and not (test.get("passed") and test.get("home") == homes[0]):
        problems.append(f"the parallel test hasn't passed on {homes[0]}: codex.py parallel-test --repo <a repository>")
    if problems:
        print("The switch stays off:\n- " + "\n- ".join(problems))
        return 1
    switch.update({"on": True, "homes": homes})
    if args.model:
        switch["model"] = args.model
    if args.effort:
        switch["effort"] = args.effort
    if args.network:
        switch["network"] = args.network == "on"
    if args.timeout:
        switch["timeoutMinutes"] = args.timeout
    for home in homes:
        write_profile(home, switch)
    write_switch(switch)
    print(f"The switch is on: reviews run on {switch['model']} at {switch['effort']} reasoning, on {len(homes)} "
          f"sign-in{'s' if len(homes) > 1 else ''}, for every workspace on this machine. Claude reviews whenever Codex can't.")
    return 0


def cmd_off(args) -> int:
    switch = read_switch()
    switch["on"] = False
    write_switch(switch)
    print("The switch is off: every review runs on Claude.")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("status")
    p_warm = sub.add_parser("warm-up")
    p_warm.add_argument("--home")
    p_warm.add_argument("--model", help="make this the switch's model first")
    p_test = sub.add_parser("parallel-test")
    p_test.add_argument("--repo", required=True)
    p_test.add_argument("--range", default="HEAD~3..HEAD")
    p_test.add_argument("--runs", type=int, default=3)
    p_test.add_argument("--home")
    p_test.add_argument("--minutes", type=int, default=30)
    p_test.add_argument("--model", help="make this the switch's model first")
    p_on = sub.add_parser("on")
    p_on.add_argument("--home", action="append")
    p_on.add_argument("--model")
    p_on.add_argument("--effort", choices=EFFORTS)
    p_on.add_argument("--network", choices=("on", "off"))
    p_on.add_argument("--timeout", type=int, help="a review's time limit in minutes")
    p_on.add_argument("--without-parallel-test", action="store_true")
    sub.add_parser("off")
    p_review = sub.add_parser("review")
    role = p_review.add_mutually_exclusive_group(required=True)
    role.add_argument("--agent-type", help="a deliver reviewer, its role agent read from --agents-dir")
    role.add_argument("--role-file", help="a reviewer's instructions in a file of their own, reported under --heading")
    p_review.add_argument("--agents-dir")
    p_review.add_argument("--heading", help="the markdown heading a --role-file review's report goes under")
    p_review.add_argument("--label", required=True)
    p_review.add_argument("--slug", required=True)
    p_review.add_argument("--brief", required=True)
    p_review.add_argument("--runs", required=True)
    p_review.add_argument("--worktree", nargs=2, action="append", metavar=("REPO", "HEAD"),
                          help="a repository and the head to review in it; the run makes the worktree")
    p_review.add_argument("--cwd", help="with --role-file: review this checkout as it stands, read-only")
    p_review.add_argument("--out", help="also save a finished review's report here")
    p_review.add_argument("--wait", type=float, default=540)
    sub.add_parser("available")
    p_supervise = sub.add_parser("supervise")
    p_supervise.add_argument("run")
    args = parser.parse_args()
    commands = {"status": cmd_status, "warm-up": cmd_warm_up, "parallel-test": cmd_parallel_test, "on": cmd_on,
                "off": cmd_off, "review": cmd_review, "available": cmd_available, "supervise": cmd_supervise}
    sys.exit(commands[args.command](args))


if __name__ == "__main__":
    main()
