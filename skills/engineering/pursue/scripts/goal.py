#!/usr/bin/env python3
"""A goal session's state: .deliver/goals/<slug>/goal.json.

Usage (run from the workspace root the delivery profile names; a batch root below it works too):
  goal.py init --slug <slug> --statement <the user's words> --environment <env> [--goal-issue <id>]
               [--authority <the user's words>] [--pace <percent>] [--working-days 1-5]
               [--day-starts 07:00] [--round-gap <hours>] [--round-hold <hours>]
  goal.py show | status | active | list | view
  goal.py claim --slug <slug>
  goal.py set key=value [key=value ...]          dotted keys reach into objects: pace.percentPerDay=20
  goal.py ticket <id> set key=value [...]        lane, why, repo, batch, state, parkedOn
  goal.py batch <slug> set key=value [...]       lane, root, stackedOn, readyAt, expectReadyBy, mergedAt, prs, parkedOn, reverted
  goal.py root <batch slug> --lane deliver|quick [--stacked-on <batch slug>]
  goal.py check add <text>
  goal.py check set <n> passed|failed|open [--evidence <text>]
  goal.py question add --title <text> --kind decision|action --blocks <id,...> --file <markdown file>
  goal.py question answer <Qn> --answer <the user's words>
  goal.py question next | list
  goal.py cap [--weekly <percent> --resets <ISO time>] [--now <ISO time>]
  goal.py wait --until <ISO time> --reason <text> [--cap] | wait --clear
  goal.py round [--now <ISO time>]
  goal.py round done --batches <slug,...> --prs <text,...>
  goal.py lock acquire|release|show --name <name> [--holder <label>]
  goal.py pause --words <the user's words> | resume
  goal.py authority end|grant --words <the user's words>
  goal.py heartbeat [--now <ISO time>]
  goal.py capacity

Commands act on this session's goal ($CLAUDE_CODE_SESSION_ID names the session); `--slug` before
the command picks another. A goal has one owner: `init` records the session, and writes from any
other session are refused until it runs `claim`, which the playbook has it do only after asking the
user. A session owns one open goal at a time. Every write holds `.deliver/goals/<slug>/goal.lock`
and replaces the file in one rename. Values parse as JSON when they can (numbers, lists, objects,
true/false/null) and are strings otherwise.

Phases: `active`; `paused` (only a message from the user that names it pauses, `resume` undoes
it); `blocked` (completely blocked: nothing can move until the user answers or acts); `done`.

`question add` parks every ticket and batch it blocks (`parkedOn`) and copies the markdown file to
`questions/<Qn>.md`. `--blocks` holds ticket ids already in the goal, `batch:<slug>` and
`promotion`. `question answer` records the user's words, unparks what no other open question still
blocks, and moves a blocked goal back to active. `question next` prints the open question that
unblocks the most tickets.

`root` makes a batch's root, `.deliver/goals/<goal>/roots/<batch>/`: deliver's scripts work from
the current directory, so the root links the workspace's `.claude` and `docs` and holds its own
`.deliver/`. Run deliver's scripts from there for that batch.

`cap` turns the daily pace into today's cap: the pace times the working days from the start of the
usage week (its reset time minus seven days) through today. Exit 3 at or over the cap, with the
start of the next working day to wait for. Without --weekly and --resets it reads them with deliver's
`usage.py`, from this machine's own `claude` (`PURSUE_USAGE` names another script), and records the
reading's own time. A reading up to two hours old stands in when `claude` gives none, and the output
says so. With no reading at all, exit 4: start no new ticket, wait 30 minutes, and ask the user.

`wait` records that the goal waits for a time. With `--cap` (the daily cap) only new tickets wait:
batches already started go on through review and delivery, and the heartbeat and the Stop hook keep
them moving. Without it, nothing is left to do until then (the next merge round, say).

`round` says whether a merge round is due: a batch is ready (`readyAt`), the last round was at
least `rounds.minGapHours` ago, and no other open batch expects to be ready (`expectReadyBy`) within
`rounds.holdHours`, unless the oldest ready batch has already waited that long. Exit 0 when due.

`lock` takes a named workspace lock, `.deliver/locks/<name>.json`, which every goal in the
workspace shares (`merge` for a merge round and its deploy, `full-rung` for a full test rung). The
holder is the goal and a label (a batch slug, or `round`), so two batches of one goal don't share
it. A lock older than `lockStaleHours` (default 3) may be taken over. Exit 1 when someone else holds
it.

`view` prints everything the goal view (the optional sidebar pane, `view/` beside `scripts/`) draws, as
one JSON document. The write commands append what they change to the goal's `events.jsonl`, which
the view shows as Recent.

`heartbeat` records the beat and prints what the heartbeat turn has to do. Exit 0: nothing; the
turn ends at once. Exit 10: act on the lines printed.

`capacity` says whether this goal may start a ticket (ADR 0007): only while fewer tickets are
`building` across every active goal on the machine than deliver's `slot.py count` prints. A parked
ticket, a ticket in a parked batch and a paused or blocked goal's tickets have no agent at work, so
they don't count: pausing a goal frees its share. Every write
notes its workspace in the slot directory's `goal-workspaces`, so goals in other workspaces count
too. Exit 0 when a ticket may start; 3 when none may, with the tickets building listed.
"""
from __future__ import annotations

import argparse
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from pathlib import Path

GOALS = Path(".deliver/goals")
LOCKS = Path(".deliver/locks")
SESSION = os.environ.get("CLAUDE_CODE_SESSION_ID") or None
PHASES = ("active", "paused", "blocked", "done")
TICKET_STATES = ("queued", "building", "merged", "delivered", "promoted", "dropped")
LANES = ("deliver", "quick")
CHECK_STATES = ("open", "passed", "failed")
IN_FLIGHT_PHASES = {"building", "final-review", "fixing", "delivering", "closing"}
DELIVER_SCRIPTS = Path(__file__).resolve().parent.parent.parent / "deliver" / "scripts"
HEARTBEAT_MAX_DAYS = 6  # session cron jobs expire after seven days
HOOK_GRACE_MINUTES = 60
DEFAULTS = {
    "pace": {"percentPerDay": 20, "workingDays": [1, 2, 3, 4, 5], "dayStartsAt": "07:00"},
    "rounds": {"minGapHours": 2, "holdHours": 1},
    "lockStaleHours": 3,
}


# --- time -----------------------------------------------------------------------------------------

def local_now() -> datetime:
    return datetime.now().astimezone()


def parse_time(text: str) -> datetime:
    value = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    return value if value.tzinfo else value.astimezone()


def stamp(value: datetime) -> str:
    return value.astimezone().isoformat(timespec="minutes")


def ago(text: str | None, now: datetime) -> str:
    if not text:
        return "never"
    minutes = int((now - parse_time(text)).total_seconds() // 60)
    if minutes < 0:
        return f"in {-minutes} min"
    if minutes < 90:
        return f"{minutes} min ago"
    if minutes < 60 * 36:
        return f"{minutes // 60} h ago"
    return f"{minutes // (60 * 24)} days ago"


def short(text: str | None) -> str:
    if not text:
        return "-"
    return parse_time(text).strftime("%a %H:%M")


def parse_days(text: str) -> list[int]:
    """`1-5` or `1,2,3,4,5` (ISO weekdays, Monday 1) as a list."""
    days: set[int] = set()
    for part in str(text).split(","):
        low, sep, high = part.strip().partition("-")
        days.update(range(int(low), int(high) + 1) if sep else [int(low)])
    if not days or not days <= set(range(1, 8)):
        sys.exit(f"working days {text!r}: ISO weekdays 1 (Monday) to 7, as 1-5 or 1,2,3")
    return sorted(days)


# --- files ----------------------------------------------------------------------------------------

def workspace(start: Path) -> Path:
    """The workspace root: the nearest directory at or above `start` that holds `.deliver/goals/`. A
    batch root sits below it and has a `.deliver/` of its own, so a shell that moved into one still
    finds its goal. Without any goal yet, `start` itself."""
    start = start.resolve()
    for directory in (start, *start.parents):
        if (directory / GOALS).is_dir():
            return directory
    return start


def goal_dir(slug: str) -> Path:
    return GOALS / slug


def goal_file(slug: str) -> Path:
    return goal_dir(slug) / "goal.json"


def load(slug: str) -> dict:
    return json.loads(goal_file(slug).read_text(encoding="utf-8"))


@contextmanager
def locked(slug: str):
    path = goal_dir(slug) / "goal.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def save(slug: str, goal: dict) -> None:
    path = goal_file(slug)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(goal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    register_workspace()


def slot_dir() -> Path:
    return Path(os.environ.get("DELIVER_SLOT_DIR") or Path.home() / ".cache" / "deliver" / "slots")


def register_workspace() -> None:
    """Note this workspace in the machine's list, so `capacity` run from any workspace counts its goals."""
    path = slot_dir() / "goal-workspaces"
    here = str(Path.cwd().resolve())
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        if here not in (path.read_text().splitlines() if path.exists() else []):
            with open(path, "a", encoding="utf-8") as handle:
                handle.write(here + "\n")
    except OSError:
        pass


def all_goals() -> list[tuple[str, dict]]:
    found = []
    for path in sorted(GOALS.glob("*/goal.json")):
        try:
            found.append((path.parent.name, json.loads(path.read_text(encoding="utf-8"))))
        except (OSError, json.JSONDecodeError):
            continue
    return found


def goal_of(session: str | None, include_done: bool = False) -> tuple[str, dict] | None:
    """This session's open goal; with include_done, its most recent goal when none is open."""
    if not session:
        return None
    mine = [(s, g) for s, g in all_goals() if g.get("owner") == session]
    for slug, goal in mine:
        if goal.get("phase") != "done":
            return slug, goal
    if include_done and mine:
        return max(mine, key=lambda item: item[1].get("closedAt") or item[1].get("updatedAt") or "")
    return None


def pick(slug: str | None, include_done: bool = False) -> str:
    if slug:
        if not goal_file(slug).is_file():
            sys.exit(f"no goal {slug} under {GOALS.resolve()}")
        return slug
    mine = goal_of(SESSION, include_done)
    if mine:
        return mine[0]
    sys.exit("no open goal owned by this session; `goal.py list` shows the workspace's goals. Pass --slug, "
             "or `claim` one after asking the user")


def setting(goal: dict, *keys: str):
    value = goal
    default = DEFAULTS
    for key in keys:
        value = value.get(key, {}) if isinstance(value, dict) else {}
        default = default.get(key, {}) if isinstance(default, dict) else {}
    return default if value == {} else value


def parse_value(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def assign(target: dict, pairs: list[str], top: bool = False) -> None:
    for pair in pairs:
        key, sep, raw = pair.partition("=")
        if not sep or not key:
            sys.exit(f"not key=value: {pair!r}")
        *path, last = key.split(".")
        if top and not path and last == "checks":
            sys.exit("checks are written with `goal.py check add <text>`, not `set`")
        node = target
        for part in path:
            node = node.setdefault(part, {})
        value = parse_value(raw)
        if top and not path and last == "phase" and value not in PHASES:
            sys.exit(f"phase {value!r} is not one of {', '.join(PHASES)}")
        if last == "state" and value not in TICKET_STATES:
            sys.exit(f"state {value!r} is not one of {', '.join(TICKET_STATES)}")
        if last == "lane" and value not in LANES:
            sys.exit(f"lane {value!r} is not one of {', '.join(LANES)}")
        node[last] = value


def write(slug: str, change):
    """Apply change(goal) under the lock, refusing a session that doesn't own the goal. Returns what
    change returns, or the goal when it returns nothing."""
    with locked(slug):
        goal = load(slug)
        owner = goal.get("owner")
        if owner and SESSION and owner != SESSION:
            sys.exit(f"goal {slug} belongs to session {owner}; `claim` it only after the user says that session has stopped")
        result = change(goal)
        goal["updatedAt"] = stamp(local_now())
        save(slug, goal)
        return goal if result is None else result


def log_event(slug: str, text: str) -> None:
    """Append a line to the goal's event log, `events.jsonl`, which the goal view shows as Recent."""
    with open(goal_dir(slug) / "events.jsonl", "a", encoding="utf-8") as handle:
        handle.write(json.dumps({"at": stamp(local_now()), "text": text}, ensure_ascii=False) + "\n")


def read_events(slug: str, limit: int) -> list[dict]:
    try:
        lines = (goal_dir(slug) / "events.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    events = []
    for line in lines[-limit:]:
        try:
            events.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return events[::-1]


def pair_values(pairs: list[str]) -> dict:
    return {key: parse_value(raw) for key, _, raw in (pair.partition("=") for pair in pairs)}


def checks_of(goal: dict) -> list[dict]:
    return [c if isinstance(c, dict) else {"text": str(c), "status": "open"} for c in goal.get("checks") or []]


# --- reading batches ------------------------------------------------------------------------------

def root_state(batch: dict) -> dict | None:
    root = batch.get("root")
    if not root:
        return None
    try:
        return json.loads((Path(root) / ".deliver" / "state.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def root_phase(batch: dict) -> str | None:
    return ((root_state(batch) or {}).get("batch") or {}).get("phase")


def batch_phase(batch: dict) -> str:
    if batch.get("parkedOn"):
        return f"parked on {batch['parkedOn']}" + (" (reverted)" if batch.get("reverted") else "")
    if batch.get("mergedAt"):
        return "merged"
    if batch.get("readyAt"):
        return "ready"
    return root_phase(batch) or "not started"


def in_flight(goal: dict) -> list[str]:
    """Started batches that still need the session: not merged, not parked, not waiting for a merge round."""
    return sorted(name for name, batch in goal.get("batches", {}).items()
                  if not batch.get("mergedAt") and not batch.get("parkedOn") and not batch.get("readyAt")
                  and root_phase(batch) in IN_FLIGHT_PHASES)


def active_wait(goal: dict, now: datetime) -> dict | None:
    wait = goal.get("wait")
    return wait if wait and parse_time(wait["until"]) > now else None


# --- commands -------------------------------------------------------------------------------------

def cmd_init(args) -> None:
    if not SESSION:
        sys.exit("CLAUDE_CODE_SESSION_ID is not set: run this from the goal session")
    mine = goal_of(SESSION)
    if mine:
        sys.exit(f"this session already drives goal {mine[0]}; one goal per session")
    if goal_file(args.slug).exists():
        sys.exit(f"goal {args.slug} exists; pick another slug, or `claim` it")
    now = stamp(local_now())
    goal = {
        "slug": args.slug,
        "statement": args.statement,
        "environment": args.environment,
        "goalIssue": args.goal_issue,
        "owner": SESSION,
        "phase": "active",
        "startedAt": now,
        "checks": [],
        "tickets": {},
        "batches": {},
        "questions": {},
        "mergeAuthority": {"granted": args.authority is not None, "words": args.authority, "at": now},
        "pace": {"percentPerDay": args.pace, "workingDays": parse_days(args.working_days), "dayStartsAt": args.day_starts},
        "rounds": {"minGapHours": args.round_gap, "holdHours": args.round_hold, "done": []},
        "wait": None,
        "heartbeat": {},
        "hook": {},
        "notified": {},
    }
    (goal_dir(args.slug) / "questions").mkdir(parents=True, exist_ok=True)
    with locked(args.slug):
        save(args.slug, goal)
    log_event(args.slug, f"Goal set: {args.statement[:100]} (to {args.environment})")
    print(goal_file(args.slug).resolve())


def cmd_show(args) -> None:
    print(json.dumps(load(pick(args.slug, include_done=True)), indent=2, ensure_ascii=False))


def cmd_active(args) -> None:
    mine = goal_of(SESSION)
    if not mine:
        sys.exit(1)
    print(mine[0])


def cmd_list(args) -> None:
    goals = all_goals()
    if not goals:
        print("no goals")
    for slug, goal in goals:
        whose = "this session" if goal.get("owner") == SESSION else f"session {goal.get('owner')}"
        print(f"{slug}: {goal.get('phase')}, {whose}, updated {goal.get('updatedAt', '-')}: {goal.get('statement', '')[:80]}")


def cmd_claim(args) -> None:
    if not SESSION:
        sys.exit("CLAUDE_CODE_SESSION_ID is not set")
    if not goal_file(args.slug).is_file():
        sys.exit(f"no goal {args.slug} under {GOALS.resolve()}")
    mine = goal_of(SESSION)
    if mine and mine[0] != args.slug:
        sys.exit(f"this session already drives goal {mine[0]}; one goal per session")
    with locked(args.slug):
        goal = load(args.slug)
        previous = goal.get("owner")
        goal["owner"] = SESSION
        goal["heartbeat"] = {}  # the old session's cron jobs died with it
        goal.setdefault("claims", []).append({"from": previous, "at": stamp(local_now())})
        save(args.slug, goal)
    log_event(args.slug, "Claimed by a new session")
    print(f"goal {args.slug}: owner {previous} -> {SESSION}")


def cmd_set(args) -> None:
    slug = pick(args.slug)
    write(slug, lambda goal: assign(goal, args.pairs, top=True))
    phase = pair_values(args.pairs).get("phase")
    if phase:
        log_event(slug, {"blocked": "Completely blocked: waiting for you", "done": "Goal reached",
                         "active": "Goal active again"}.get(phase, f"Goal {phase}"))


def cmd_ticket(args) -> None:
    slug = pick(args.slug)

    def change(goal):
        ticket = goal["tickets"].setdefault(args.id, {"state": "queued"})
        before = ticket.get("state"), ticket.get("lane")
        assign(ticket, args.pairs)
        return [before]
    [(state_before, lane_before)] = write(slug, change)
    values = pair_values(args.pairs)
    # Batches and merge rounds log the rest; a line per ticket would bury them.
    if values.get("state") == "dropped" and state_before != "dropped":
        log_event(slug, f"{args.id} dropped")
    if lane_before and values.get("lane") and values["lane"] != lane_before:
        log_event(slug, f"{args.id} moved to the {values['lane']} lane")


def cmd_batch(args) -> None:
    slug = pick(args.slug)
    write(slug, lambda goal: assign(goal["batches"].setdefault(args.id, {}), args.pairs))
    values = pair_values(args.pairs)
    if values.get("readyAt"):
        log_event(slug, f"{args.id} ready for the next merge round")
    if values.get("reverted"):
        log_event(slug, f"{args.id} reverted ({values['reverted']})")
    if values.get("prs") and not values.get("readyAt"):
        log_event(slug, f"{args.id} pull request: {values['prs']}")


def cmd_root(args) -> None:
    slug = pick(args.slug)
    workspace_root = Path(".").resolve()
    root = (goal_dir(slug) / "roots" / args.batch).resolve()
    (root / ".deliver").mkdir(parents=True, exist_ok=True)
    for name in (".claude", "docs"):
        link, target = root / name, workspace_root / name
        if not target.exists():
            sys.exit(f"the workspace has no {name}/ to link; run this from the workspace root")
        if not link.exists():
            link.symlink_to(target)

    def change(goal):
        batch = goal["batches"].setdefault(args.batch, {})
        batch.update({"lane": args.lane, "root": str(root)})
        if args.stacked_on:
            batch["stackedOn"] = args.stacked_on
    write(slug, change)
    log_event(slug, f"{args.batch} started ({args.lane} lane" + (f", stacked on {args.stacked_on})" if args.stacked_on else ")"))
    print(root)


def cmd_check(args) -> None:
    def change(goal):
        checks = checks_of(goal)
        if args.action == "add":
            checks.append({"text": args.text, "status": "open"})
        else:
            if not 1 <= args.n <= len(checks):
                sys.exit(f"no check {args.n}; the goal has {len(checks)}")
            checks[args.n - 1].update({"status": args.status, "evidence": args.evidence, "at": stamp(local_now())})
        goal["checks"] = checks
        return checks
    slug = pick(args.slug)
    checks = write(slug, change)
    if args.action == "set":
        log_event(slug, f"Check {args.n} {args.status}: {checks[args.n - 1]['text'][:80]}")


def blocked_tickets(goal: dict, question: dict) -> set[str]:
    tickets = set()
    for item in question.get("blocks", []):
        if item.startswith("batch:"):
            name = item.split(":", 1)[1]
            tickets.update(t for t, v in goal["tickets"].items() if v.get("batch") == name)
        elif item in goal["tickets"]:
            tickets.add(item)
    return tickets


def weight(goal: dict, question: dict) -> int:
    return len(blocked_tickets(goal, question)) + question.get("blocks", []).count("promotion")


def first_question(goal: dict) -> tuple[str, dict] | None:
    open_questions = [(q, v) for q, v in goal.get("questions", {}).items() if v.get("status") == "open"]
    if not open_questions:
        return None
    return max(open_questions, key=lambda item: (weight(goal, item[1]), -int(item[0][1:])))


def cmd_question(args) -> None:
    slug = pick(args.slug)
    if args.action == "add":
        source = Path(args.file)
        if not source.is_file():
            sys.exit(f"no file {source}")

        def add(goal):
            blocks = [b.strip() for b in args.blocks.split(",") if b.strip()]
            unknown = [b for b in blocks if b != "promotion" and not b.startswith("batch:") and b not in goal["tickets"]]
            if unknown:
                sys.exit(f"unknown tickets {', '.join(unknown)}: record them with `goal.py ticket <id> set ...` first")
            qid = f"Q{len(goal['questions']) + 1}"
            target = goal_dir(slug) / "questions" / f"{qid}.md"
            target.parent.mkdir(exist_ok=True)
            shutil.copyfile(source, target)
            goal["questions"][qid] = {"title": args.title, "kind": args.kind, "blocks": blocks, "file": str(target.resolve()),
                                      "status": "open", "askedAt": stamp(local_now())}
            for item in blocks:
                if item.startswith("batch:"):
                    parked = goal["batches"].setdefault(item.split(":", 1)[1], {})
                elif item in goal["tickets"]:
                    parked = goal["tickets"][item]
                else:
                    continue
                if not parked.get("parkedOn"):
                    parked["parkedOn"] = qid
            return qid
        qid = write(slug, add)
        log_event(slug, f"{qid} raised: {args.title}")
        print(qid)
    elif args.action == "answer":
        def answer(goal):
            question = goal["questions"].get(args.qid)
            if not question:
                sys.exit(f"no question {args.qid}")
            question.update({"status": "answered", "answer": args.answer, "answeredAt": stamp(local_now())})
            still_open = [(q, v) for q, v in goal["questions"].items() if v.get("status") == "open"]
            freed = []
            items = [(t, v, v.get("batch")) for t, v in goal["tickets"].items()]
            items += [(f"batch:{b}", v, b) for b, v in goal["batches"].items()]
            for name, item, batch in items:
                if item.get("parkedOn") != args.qid:
                    continue
                other = next((q for q, v in still_open if {name, f"batch:{batch}"} & set(v.get("blocks", []))), None)
                item["parkedOn"] = other
                if not other:
                    freed.append(name)
            if goal.get("phase") == "blocked":
                goal["phase"] = "active"
                goal.setdefault("notified", {})["blockedAt"] = None
            return freed
        freed = write(slug, answer)
        log_event(slug, f"{args.qid} answered: {args.answer[:80]}" + (f"; unparked {', '.join(freed)}" if freed else ""))
        print(f"{args.qid} answered; unparked: {', '.join(freed) or 'nothing'}")
    elif args.action == "next":
        goal = load(slug)
        first = first_question(goal)
        if not first:
            print("no open questions")
            return
        qid, question = first
        remaining = sum(1 for v in goal["questions"].values() if v.get("status") == "open") - 1
        print(f"{qid} ({question['kind']}): {question['title']}; blocks {', '.join(question['blocks'])}; "
              f"asked {ago(question.get('askedAt'), local_now())}; {remaining} more after it")
        print()
        print(Path(question["file"]).read_text(encoding="utf-8").rstrip())
    else:
        goal = load(slug)
        if not goal["questions"]:
            print("no questions")
        for qid, question in goal["questions"].items():
            line = f"{qid} {question['status']:<8} {question['kind']:<8} {question['title']} (blocks {', '.join(question['blocks'])})"
            if question.get("answer"):
                line += f": {question['answer']}"
            print(line)


def today_cap(goal: dict, resets: datetime, now: datetime) -> tuple[float, int, datetime]:
    pace = setting(goal, "pace")
    per_day = float(pace.get("percentPerDay", 20))
    days = set(pace.get("workingDays", [1, 2, 3, 4, 5]))
    start = (resets - timedelta(days=7)).astimezone(now.tzinfo).date()
    count, day = 0, start
    while day <= now.date():
        count += day.isoweekday() in days
        day += timedelta(days=1)
    hour, minute = (int(part) for part in str(pace.get("dayStartsAt", "07:00")).split(":"))
    nxt = now.date() + timedelta(days=1)
    while nxt.isoweekday() not in days:
        nxt += timedelta(days=1)
    next_start = datetime.combine(nxt, time(hour, minute)).astimezone()
    return min(100.0, per_day * count), count, next_start


def read_usage() -> dict:
    """deliver's `usage.py --json`: the weekly reading from this machine's own `claude`, or {"error": ...}."""
    script = Path(os.environ.get("PURSUE_USAGE") or DELIVER_SCRIPTS / "usage.py")
    try:
        done = subprocess.run([sys.executable, str(script), "--json"], capture_output=True, text=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as error:
        return {"error": f"{script} couldn't run ({error})"}
    try:
        reading = json.loads(done.stdout.strip().splitlines()[-1])
    except (IndexError, json.JSONDecodeError):
        reading = {}
    if done.returncode != 0 or not isinstance(reading, dict) or "weekly" not in reading:
        tail = (done.stderr or "").strip().splitlines()
        return {"error": reading.get("error") if isinstance(reading, dict) and reading.get("error")
                else f"{script.name} exited {done.returncode}" + (f": {tail[-1]}" if tail else "")}
    return reading


def cmd_cap(args) -> None:
    slug = pick(args.slug)
    now = parse_time(args.now) if args.now else local_now()
    goal = load(slug)
    if (args.weekly is None) != (args.resets is None):
        sys.exit("give both --weekly and --resets, or neither to read usage from this machine's claude")
    weekly, resets, read_at, note = args.weekly, args.resets, stamp(now), ""
    if weekly is None:
        reading = read_usage()
        if "error" in reading and "weekly" not in reading:
            retry = now + timedelta(minutes=30)
            wait = active_wait(goal, now)
            log_event(slug, "No usage reading")
            if wait and wait.get("cap") and parse_time(wait["until"]) >= retry:
                todo = f"Start no new ticket, and keep the wait until {stamp(parse_time(wait['until']))} ({wait['reason']})"
            else:
                todo = f"Start no new ticket: run `goal.py wait --cap --until {stamp(retry)} --reason 'no usage reading'`"
            print(f"{reading['error']}. {todo}. Unless an open question already asks it, raise one (kind action, "
                  f"`--blocks ''`) for the user to check this machine's `claude` login.")
            sys.exit(4)
        weekly, resets, read_at = float(reading["weekly"]), reading["resetsAt"], stamp(parse_time(reading["readAt"]))
        if reading.get("stale"):
            note = f" (a reading from {reading.get('ageMinutes', '?')} min ago: {reading.get('error')})"
    cap, count, next_start = today_cap(goal, parse_time(resets), now)

    def record(g):
        g.setdefault("pace", dict(DEFAULTS["pace"])).update(
            {"lastReading": weekly, "readAt": read_at, "todayCap": cap, "resetsAt": resets})
    write(slug, record)
    per_day = setting(goal, "pace").get("percentPerDay", 20)
    if weekly >= cap:
        print(f"at the cap: {weekly:g}% used{note}, today's cap {cap:g}% ({count} working days x {per_day:g}%). Start no "
              f"new ticket; run `goal.py wait --cap --until {stamp(next_start)} --reason 'daily cap'`.")
        sys.exit(3)
    print(f"{weekly:g}% used{note}, today's cap {cap:g}% ({count} working days x {per_day:g}%): {cap - weekly:g}% left today")


def cmd_wait(args) -> None:
    if not args.clear and not (args.until and args.reason):
        sys.exit("wait needs --until and --reason, or --clear")

    def change(goal):
        goal["wait"] = None if args.clear else {"until": stamp(parse_time(args.until)), "reason": args.reason, "cap": args.cap}
    slug = pick(args.slug)
    write(slug, change)
    log_event(slug, "Wait cleared" if args.clear else f"Waiting until {short(args.until)}: {args.reason}")


def round_decision(goal: dict, now: datetime) -> tuple[bool, str]:
    gap = float(setting(goal, "rounds").get("minGapHours", 2))
    hold = float(setting(goal, "rounds").get("holdHours", 1))
    live = {b: v for b, v in goal.get("batches", {}).items() if not v.get("mergedAt") and not v.get("parkedOn")}
    ready = {b: v for b, v in live.items() if v.get("readyAt")}
    if not ready:
        return False, "no batch is ready to merge"
    done = (goal.get("rounds") or {}).get("done") or []
    if done:
        earliest = parse_time(done[-1]["at"]) + timedelta(hours=gap)
        if now < earliest:
            return False, f"{', '.join(sorted(ready))} ready; the last round was {ago(done[-1]['at'], now)}, next from {stamp(earliest)}"
    oldest = min(parse_time(v["readyAt"]) for v in ready.values())
    coming = {b: parse_time(v["expectReadyBy"]) for b, v in live.items()
              if b not in ready and v.get("expectReadyBy") and parse_time(v["expectReadyBy"]) <= now + timedelta(hours=hold)}
    if coming and now < oldest + timedelta(hours=hold):
        until = min(max(coming.values()), oldest + timedelta(hours=hold))
        return False, f"{', '.join(sorted(ready))} ready; hold until {stamp(until)} for {', '.join(sorted(coming))}"
    return True, f"due: {', '.join(sorted(ready))}"


def cmd_round(args) -> None:
    slug = pick(args.slug)
    now = parse_time(args.now) if args.now else local_now()
    if args.action == "done":
        batches = [b.strip() for b in args.batches.split(",") if b.strip()]
        if not batches:
            sys.exit("round done needs --batches")

        def change(goal):
            goal.setdefault("rounds", dict(DEFAULTS["rounds"])).setdefault("done", []).append(
                {"at": stamp(now), "batches": batches, "prs": [p.strip() for p in args.prs.split(",") if p.strip()]})
            for name in batches:
                goal["batches"].setdefault(name, {})["mergedAt"] = stamp(now)
        write(slug, change)
        log_event(slug, f"Merge round: {', '.join(batches)}" + (f" ({args.prs})" if args.prs else ""))
        print(f"round recorded: {', '.join(batches)}")
        return
    due, why = round_decision(load(slug), now)
    print(why)
    sys.exit(0 if due else 1)


def cmd_lock(args) -> None:
    slug = pick(args.slug)
    LOCKS.mkdir(parents=True, exist_ok=True)
    path = LOCKS / f"{args.name}.json"
    holder = f"{slug}/{args.holder or 'goal'} ({SESSION or 'no session'})"
    now = local_now()

    def current() -> dict | None:
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None

    held = current()
    if args.action == "show":
        print(f"{args.name}: held by {held['holder']} since {held['at']}" if held else f"{args.name}: free")
        return
    if args.action == "release":
        if held and held.get("holder") != holder:
            sys.exit(f"{args.name} is held by {held['holder']}, not {holder}")
        path.unlink(missing_ok=True)
        print(f"{args.name}: released")
        return
    record = json.dumps({"holder": holder, "at": stamp(now)}) + "\n"
    if held is None:
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            held = current()
            print(f"{args.name}: held by {held['holder'] if held else 'someone'} (taken just now)")
            sys.exit(1)
        with os.fdopen(fd, "w") as handle:
            handle.write(record)
        print(f"{args.name}: held by {holder}")
        return
    stale = float(load(slug).get("lockStaleHours", DEFAULTS["lockStaleHours"]))
    if held.get("holder") != holder and now - parse_time(held["at"]) < timedelta(hours=stale):
        print(f"{args.name}: held by {held['holder']} since {held['at']}")
        sys.exit(1)
    tmp = path.with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(record, encoding="utf-8")
    tmp.replace(path)
    note = f" (took over from {held['holder']}, stale)" if held.get("holder") != holder else " (renewed)"
    print(f"{args.name}: held by {holder}{note}")


def cmd_pause(args) -> None:
    def change(goal):
        goal["phase"] = "paused"
        goal["paused"] = {"words": args.words, "at": stamp(local_now())}
    slug = pick(args.slug)
    write(slug, change)
    log_event(slug, "Paused")


def cmd_resume(args) -> None:
    def change(goal):
        if goal.get("phase") == "paused":
            goal["phase"] = "active"
            goal.setdefault("paused", {})["resumedAt"] = stamp(local_now())
    slug = pick(args.slug)
    write(slug, change)
    log_event(slug, "Resumed")


def cmd_authority(args) -> None:
    def change(goal):
        authority = goal.setdefault("mergeAuthority", {})
        if args.action == "end":
            authority.update({"granted": False, "endedWords": args.words, "endedAt": stamp(local_now())})
        else:
            authority.update({"granted": True, "words": args.words, "at": stamp(local_now()), "endedAt": None})
    slug = pick(args.slug)
    write(slug, change)
    log_event(slug, "Merge authority ended" if args.action == "end" else "Merge authority granted")


def status_lines(slug: str, goal: dict, now: datetime) -> list[str]:
    tickets = goal.get("tickets", {})
    count = lambda *states: sum(1 for t in tickets.values() if t.get("state") in states)
    parked_batches = {b for b, v in goal.get("batches", {}).items() if v.get("parkedOn")}
    parked = sum(1 for t in tickets.values() if t.get("parkedOn") or t.get("batch") in parked_batches)
    lanes = {lane: sum(1 for t in tickets.values() if t.get("lane") == lane) for lane in LANES}
    checks = checks_of(goal)
    passed = sum(1 for c in checks if c.get("status") == "passed")
    env = goal.get("environment", "?")
    days = (now.date() - parse_time(goal["startedAt"]).date()).days + 1
    lines = [
        f"Goal {slug} ({goal.get('phase')}, day {days}) -> {env}: {goal.get('statement', '')[:90]}",
        f"Tickets: {len(tickets)} ({lanes['deliver']} deliver, {lanes['quick']} quick): {count('delivered', 'promoted')} delivered, "
        f"{count('promoted')} promoted to {env}, {count('building', 'merged')} in batches, {count('queued')} queued, {parked} parked"
        + (f"; checks {passed}/{len(checks)} passed" if checks else ""),
    ]
    open_batches = [(b, v) for b, v in goal.get("batches", {}).items() if not v.get("mergedAt")]
    if open_batches:
        parts = []
        for name, batch in open_batches:
            members = sum(1 for t in tickets.values() if t.get("batch") == name)
            prs = f", PR {batch['prs']}" if batch.get("prs") else ""
            parts.append(f"{name} {batch.get('lane', '?')} {batch_phase(batch)} ({members} ticket{'s' * (members != 1)}{prs})")
        lines.append("Batches: " + " | ".join(parts))
    lines.append(f"Merge round: {round_decision(goal, now)[1]}")
    pace = goal.get("pace") or {}
    if pace.get("todayCap") is not None:
        lines.append(f"Usage: {float(pace.get('lastReading') or 0):g}% of today's cap {pace['todayCap']:g}% (read {ago(pace.get('readAt'), now)})")
    first = first_question(goal)
    if first:
        total = sum(1 for v in goal.get("questions", {}).values() if v.get("status") == "open")
        lines.append(f"Open questions: {total}; first {first[0]}: {first[1]['title']} (blocks {weight(goal, first[1])})")
    else:
        lines.append("Open questions: none")
    wait = active_wait(goal, now)
    if wait:
        lines.append(f"Waiting until {short(wait['until'])}: {wait['reason']}" + (" (new tickets only)" if wait.get("cap") else ""))
    authority = goal.get("mergeAuthority") or {}
    lines.append("Merge authority: " + (f"on (\"{(authority.get('words') or '')[:60]}\")" if authority.get("granted")
                                         else f"off since {short(authority.get('endedAt'))}"))
    beat, hook = goal.get("heartbeat") or {}, goal.get("hook") or {}
    lines.append(f"Heartbeat: {beat.get('kind') or 'none'}, last beat {ago(beat.get('lastBeatAt'), now)}; "
                 f"Stop hook last ran {ago(hook.get('lastSeenAt'), now)}")
    return lines[:15]


def cmd_status(args) -> None:
    slug = pick(args.slug, include_done=True)
    print("\n".join(status_lines(slug, load(slug), local_now())))


LIVENESS = ("check each batch in flight ({batches}) from its root: `workflow.py agents <latest run id>`, handled as run.md's "
            "Liveness says; relaunch a gone or stopped agent as a continuation")


def heartbeat_lines(goal: dict, now: datetime) -> tuple[list[str], bool]:
    """What a heartbeat turn has to do, and whether it has to act."""
    phase = goal.get("phase")
    beat = goal.get("heartbeat") or {}
    cron = beat.get("cronId", "<id>")
    if phase == "done":
        return [f"the goal is done: CronDelete {cron}, and `goal.py set heartbeat.kind=none`"], True
    if phase in ("paused", "blocked"):
        todo = []
        if phase == "blocked" and not (goal.get("notified") or {}).get("blockedAt"):
            todo.append("completely blocked and the user hasn't been told: send the push notification, "
                        "`goal.py set notified.blockedAt=<now>`")
        if beat.get("kind") in ("recurring", "once"):
            todo.append(f"{phase}: no heartbeat is needed until the user writes; CronDelete {cron}, `goal.py set heartbeat.kind=none`")
        return todo or [f"{phase}: nothing to do until the user writes"], bool(todo)
    todo: list[str] = []
    flying = in_flight(goal)
    due, why = round_decision(goal, now)
    wait = active_wait(goal, now)
    if wait:
        if wait.get("cap") and flying:
            todo.append(LIVENESS.format(batches=", ".join(flying)) + f"; start no new ticket ({wait['reason']})")
        if due:
            todo.append(f"merge round {why}")
        if todo:
            return todo, True
        return [f"waiting until {stamp(parse_time(wait['until']))}: {wait['reason']}"], False
    if goal.get("wait"):
        todo.append(f"the wait ({goal['wait']['reason']}) is over: `goal.py wait --clear`, then `goal.py cap` and act on "
                    f"its exit (reference/goal.md, Usage), carry on")
    if beat.get("kind") != "recurring" or not beat.get("createdAt") or now - parse_time(beat["createdAt"]) > timedelta(days=HEARTBEAT_MAX_DAYS):
        todo.append("recreate the recurring heartbeat (reference/goal.md, step 1.7): CronDelete any old job, CronCreate, "
                    "`goal.py set heartbeat.kind=recurring heartbeat.cronId=<id> heartbeat.createdAt=<now>`")
    hook = goal.get("hook") or {}
    if not hook.get("lastSeenAt") and now - parse_time(goal["startedAt"]) > timedelta(minutes=HOOK_GRACE_MINUTES):
        todo.append("the Stop hook has never run in this session: make it an open question (reference/setup.md, Stop hook)")
    if due:
        todo.append(f"merge round {why}")
    todo.append((LIVENESS.format(batches=", ".join(flying)) + "; then" if flying else "nothing is in flight:")
                + " take the next step that can move, or record a wait until the next merge round")
    return todo, True


def cmd_heartbeat(args) -> None:
    slug = pick(args.slug, include_done=True)
    now = parse_time(args.now) if args.now else local_now()

    def beat(goal):
        goal.setdefault("heartbeat", {})["lastBeatAt"] = stamp(now)
        return heartbeat_lines(goal, now)
    lines, act = write(slug, beat)
    print("\n".join(lines))
    sys.exit(10 if act else 0)


# --- the Stop hook --------------------------------------------------------------------------------

DONE_TASK_STATES = {"completed", "complete", "done", "failed", "killed", "stopped", "cancelled", "canceled", "error"}


def stop_decision(hook: dict) -> str | None:
    """The reason to block this stop, or None to let the turn end. Reads and records only this
    session's open goal; any other session, or a session with no goal, is let through."""
    session = hook.get("session_id") or SESSION
    os.chdir(workspace(Path(hook.get("cwd") or ".")))
    mine = goal_of(session)
    if not mine:
        return None
    slug, _ = mine
    now = local_now()
    with locked(slug):
        goal = load(slug)
        goal.setdefault("hook", {})["lastSeenAt"] = stamp(now)
        save(slug, goal)
    if hook.get("stop_hook_active"):
        return None  # one nudge per stop; the heartbeat backs it up
    if goal.get("phase") in ("paused", "blocked"):
        return None
    tasks = hook.get("background_tasks")
    running = isinstance(tasks, list) and any(
        str(t.get("status", "running")).lower() not in DONE_TASK_STATES for t in tasks if isinstance(t, dict))
    crons = hook.get("session_crons")
    if isinstance(crons, list) and not any(f"pursue heartbeat {slug}" in str(c.get("prompt", "")) for c in crons if isinstance(c, dict)):
        return (f"Goal {slug} has no heartbeat scheduled in this session (a resume, a claim or the seven-day expiry drops it). "
                f"Create it as reference/goal.md, step 1.7, says, or a one-shot one at the end of a wait, record it with "
                f"`goal.py set heartbeat.kind=... heartbeat.cronId=<id> heartbeat.createdAt=<now>`, then end your turn.")
    wait = active_wait(goal, now)
    if wait:
        flying = in_flight(goal)
        if wait.get("cap") and flying and not running:
            return (f"Goal {slug} waits ({wait['reason']}), which stops only new tickets: batches {', '.join(flying)} are in "
                    f"flight and nothing of them is running. Carry them on through review and delivery (reference/goal.md, "
                    f"Usage), or end your turn again if they are waiting for something that will notify you.")
        return None
    if running:
        return None
    return (f"Goal {slug} isn't done, and nothing of it is running in the background. Run `goal.py status` and take the "
            f"next step in reference/goal.md. End your turn only when the goal is done, when nothing can move until the "
            f"user answers (`goal.py set phase=blocked`, with the open questions recorded), when everything left waits for "
            f"a time (`goal.py wait`), or when work of this goal is running in the background; if that is so now, end it again.")


# --- the goal view --------------------------------------------------------------------------------

VIEW_VERSION = 1
EVENTS_SHOWN = 12


def sections(markdown: str) -> dict[str, str]:
    """A question file's `## ` sections by lowercased heading; text before the first heading is `intro`."""
    found: dict[str, list[str]] = {"intro": []}
    current = "intro"
    for line in markdown.splitlines():
        if line.startswith("## "):
            current = line[3:].strip().lower()
            found[current] = []
        else:
            found.setdefault(current, []).append(line)
    return {name: "\n".join(lines).strip() for name, lines in found.items() if "\n".join(lines).strip()}


def options_of(text: str) -> list[dict]:
    """The items of an Options section. An item that starts with a bold label (`- **Keep it**: why`)
    keeps that label; otherwise the label is the item's first clause."""
    items: list[list[str]] = []
    for line in text.splitlines():
        stripped = line.strip()
        bullet = stripped[:2] in ("- ", "* ") or (stripped[:1].isdigit() and ". " in stripped[:4])
        if bullet and not line.startswith((" ", "\t")):
            items.append([stripped.split(" ", 1)[1] if " " in stripped else ""])
        elif items and stripped:
            items[-1].append(stripped)
    options = []
    for parts in items:
        body = " ".join(parts).strip()
        if body.startswith("**") and "**" in body[2:]:
            label, rest = body[2:].split("**", 1)
            rest = rest.lstrip(" :.-–—")
        else:
            cut = min([i for i in (body.find(": "), body.find(" - "), body.find(". ")) if i > 0] or [len(body)])
            label, rest = body[:cut], body[cut:].lstrip(" :.-–—")
        label = label.strip().rstrip(":.")
        options.append({"label": label[:60] + ("…" if len(label) > 60 else ""), "text": rest.strip()})
    return options


def question_view(goal: dict, qid: str, question: dict, now: datetime) -> dict:
    try:
        parts = sections(Path(question["file"]).read_text(encoding="utf-8"))
    except (OSError, KeyError):
        parts = {}
    options = options_of(parts.get("options", ""))
    recommendation = parts.get("recommendation", "")
    named = [i for i, o in enumerate(options) if o["label"] and recommendation.lower().startswith(o["label"].lower().rstrip("…"))]
    named = named or [i for i, o in enumerate(options) if o["label"] and o["label"].lower().rstrip("…") in recommendation.lower()]
    recommended = named[0] if named else 0
    return {
        "id": qid,
        "title": question.get("title", ""),
        "kind": question.get("kind", "decision"),
        "blocks": question.get("blocks", []),
        "weight": weight(goal, question),
        "askedAt": question.get("askedAt"),
        "asked": ago(question.get("askedAt"), now),
        "context": parts.get("context") or parts.get("intro", ""),
        "options": [dict(o, recommended=i == recommended) for i, o in enumerate(options)],
        "recommendation": recommendation,
        "applying": parts.get("applying the answer", ""),
    }


def goal_view(slug: str, goal: dict, now: datetime) -> dict:
    tickets = goal.get("tickets", {})
    batches = goal.get("batches", {})
    parked_batches = {b for b, v in batches.items() if v.get("parkedOn")}
    count = lambda *states: sum(1 for t in tickets.values() if t.get("state") in states)
    open_questions = [(q, v) for q, v in goal.get("questions", {}).items() if v.get("status") == "open"]
    open_questions.sort(key=lambda item: (-weight(goal, item[1]), int(item[0][1:])))
    batch_rows = []
    for name, batch in batches.items():
        members = sorted(t for t, v in tickets.items() if v.get("batch") == name)
        batch_rows.append({
            "slug": name, "lane": batch.get("lane"), "phase": batch_phase(batch), "tickets": members,
            "prs": batch.get("prs"), "parkedOn": batch.get("parkedOn"), "stackedOn": batch.get("stackedOn"),
            "readyAt": batch.get("readyAt"), "mergedAt": batch.get("mergedAt"), "reverted": batch.get("reverted"),
            "isOpen": not batch.get("mergedAt"),
        })
    batch_rows.sort(key=lambda b: (not b["isOpen"], b["mergedAt"] or "", b["slug"]))
    due, why = round_decision(goal, now)
    pace = goal.get("pace") or {}
    wait = active_wait(goal, now)
    authority = goal.get("mergeAuthority") or {}
    beat, hook = goal.get("heartbeat") or {}, goal.get("hook") or {}
    checks = checks_of(goal)
    return {
        "slug": slug,
        "statement": goal.get("statement", ""),
        "environment": goal.get("environment"),
        "goalIssue": goal.get("goalIssue"),
        "phase": goal.get("phase"),
        "day": (now.date() - parse_time(goal["startedAt"]).date()).days + 1 if goal.get("startedAt") else 1,
        "updatedAt": goal.get("updatedAt"),
        "tickets": {
            "total": len(tickets),
            "deliver": sum(1 for t in tickets.values() if t.get("lane") == "deliver"),
            "quick": sum(1 for t in tickets.values() if t.get("lane") == "quick"),
            "delivered": count("delivered", "promoted"),
            "promoted": count("promoted"),
            "inBatches": count("building", "merged"),
            "queued": count("queued"),
            "dropped": count("dropped"),
            "parked": sum(1 for t in tickets.values() if t.get("parkedOn") or t.get("batch") in parked_batches),
        },
        "checks": [{"text": c.get("text", ""), "status": c.get("status", "open")} for c in checks],
        "batches": batch_rows,
        "inFlight": in_flight(goal),
        "round": {"due": due, "text": why, "last": ((goal.get("rounds") or {}).get("done") or [{}])[-1].get("at")},
        "usage": None if pace.get("todayCap") is None else {
            "reading": float(pace.get("lastReading") or 0), "cap": float(pace["todayCap"]), "read": ago(pace.get("readAt"), now)},
        "wait": None if not wait else {"until": wait["until"], "untilText": short(wait["until"]), "reason": wait.get("reason", ""),
                                       "cap": bool(wait.get("cap"))},
        "authority": {"on": bool(authority.get("granted")), "words": authority.get("words")},
        "heartbeat": {"kind": beat.get("kind") or "none", "lastBeat": ago(beat.get("lastBeatAt"), now)},
        "hook": {"lastSeen": ago(hook.get("lastSeenAt"), now), "seen": bool(hook.get("lastSeenAt"))},
        "questions": [question_view(goal, q, v, now) for q, v in open_questions],
        "answered": sum(1 for v in goal.get("questions", {}).values() if v.get("status") == "answered"),
        "events": [dict(e, ago=ago(e.get("at"), now), time=short(e.get("at"))) for e in read_events(slug, EVENTS_SHOWN)],
    }


def cmd_view(args) -> None:
    """Everything the goal view draws, as one JSON document: this session's goal (or --slug's), and the
    workspace's other goals. Read-only, and never exits non-zero for a session with no goal."""
    now = local_now()
    mine = (args.slug, load(args.slug)) if args.slug and goal_file(args.slug).is_file() else goal_of(SESSION, include_done=True)
    others = [{"slug": s, "phase": g.get("phase"), "statement": g.get("statement", "")[:100], "updatedAt": g.get("updatedAt")}
              for s, g in all_goals() if not mine or s != mine[0]]
    print(json.dumps({
        "version": VIEW_VERSION,
        "now": stamp(now),
        "workspace": str(Path(".").resolve()),
        "session": SESSION,
        "goal": goal_view(*mine, now) if mine else None,
        "others": others,
    }, ensure_ascii=False))


# --- capacity -------------------------------------------------------------------------------------

def machine_slots() -> int:
    result = subprocess.run([sys.executable, str(DELIVER_SCRIPTS / "slot.py"), "count"], capture_output=True, text=True)
    match = re.match(r"\s*(\d+)", result.stdout)
    if result.returncode != 0 or not match:
        sys.exit(f"can't read the slot count from {DELIVER_SCRIPTS / 'slot.py'}: {(result.stderr or result.stdout).strip()}")
    return int(match.group(1))


def building_tickets() -> list[tuple[str, str, str]]:
    """(workspace, goal, ticket) for each ticket at work in an active goal on this machine: building, and
    neither it nor its batch parked."""
    places = {str(Path.cwd().resolve())}
    listed = slot_dir() / "goal-workspaces"
    if listed.exists():
        places.update(line.strip() for line in listed.read_text(encoding="utf-8").splitlines() if line.strip())
    found = []
    for place in sorted(places):
        for path in sorted((Path(place) / GOALS).glob("*/goal.json")):
            try:
                goal = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if goal.get("phase") != "active":
                continue
            batches = goal.get("batches") or {}
            for ticket, value in (goal.get("tickets") or {}).items():
                if not isinstance(value, dict) or value.get("state") != "building" or value.get("parkedOn"):
                    continue
                batch = batches.get(value.get("batch") or "")
                if isinstance(batch, dict) and batch.get("parkedOn"):
                    continue
                found.append((place, path.parent.name, ticket))
    return found


def cmd_capacity(args) -> None:
    slots = machine_slots()
    building = building_tickets()
    free = slots - len(building)
    goals = {(place, goal) for place, goal, _ in building}
    print(f"{len(building)} ticket{'' if len(building) == 1 else 's'} building across {len(goals)} "
          f"goal{'' if len(goals) == 1 else 's'} on this machine, {slots} slots: "
          + (f"{free} more may start" if free > 0 else "start none until one is merged"))
    for place, goal, ticket in building:
        print(f"  {ticket} ({goal}, {place})")
    sys.exit(0 if free > 0 else 3)


# --- arguments ------------------------------------------------------------------------------------

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slug", help="the goal to act on (default: this session's open goal)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init")
    p.add_argument("--slug", dest="slug", required=True)
    p.add_argument("--statement", required=True)
    p.add_argument("--environment", required=True)
    p.add_argument("--goal-issue")
    p.add_argument("--authority", help="the user's words granting merge authority; omit when they said not to merge")
    p.add_argument("--pace", type=float, default=DEFAULTS["pace"]["percentPerDay"])
    p.add_argument("--working-days", default="1-5")
    p.add_argument("--day-starts", default=DEFAULTS["pace"]["dayStartsAt"])
    p.add_argument("--round-gap", type=float, default=DEFAULTS["rounds"]["minGapHours"])
    p.add_argument("--round-hold", type=float, default=DEFAULTS["rounds"]["holdHours"])
    p.set_defaults(func=cmd_init)

    for name, func in (("show", cmd_show), ("status", cmd_status), ("active", cmd_active), ("list", cmd_list),
                       ("view", cmd_view)):
        sub.add_parser(name).set_defaults(func=func)
    p = sub.add_parser("claim")
    p.add_argument("--slug", dest="slug", required=True)
    p.set_defaults(func=cmd_claim)
    p = sub.add_parser("set")
    p.add_argument("pairs", nargs="+")
    p.set_defaults(func=cmd_set)
    for name, func in (("ticket", cmd_ticket), ("batch", cmd_batch)):
        p = sub.add_parser(name)
        p.add_argument("id")
        p.add_argument("verb", choices=["set"])
        p.add_argument("pairs", nargs="+")
        p.set_defaults(func=func)
    p = sub.add_parser("root")
    p.add_argument("batch")
    p.add_argument("--lane", required=True, choices=LANES)
    p.add_argument("--stacked-on")
    p.set_defaults(func=cmd_root)

    p = sub.add_parser("check")
    c = p.add_subparsers(dest="action", required=True)
    a = c.add_parser("add")
    a.add_argument("text")
    a = c.add_parser("set")
    a.add_argument("n", type=int)
    a.add_argument("status", choices=CHECK_STATES)
    a.add_argument("--evidence")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("question")
    q = p.add_subparsers(dest="action", required=True)
    a = q.add_parser("add")
    a.add_argument("--title", required=True)
    a.add_argument("--kind", required=True, choices=["decision", "action"])
    a.add_argument("--blocks", required=True)
    a.add_argument("--file", required=True)
    a = q.add_parser("answer")
    a.add_argument("qid")
    a.add_argument("--answer", required=True)
    q.add_parser("next")
    q.add_parser("list")
    p.set_defaults(func=cmd_question)

    p = sub.add_parser("cap")
    p.add_argument("--weekly", type=float)
    p.add_argument("--resets")
    p.add_argument("--now")
    p.set_defaults(func=cmd_cap)
    p = sub.add_parser("wait")
    p.add_argument("--until")
    p.add_argument("--reason")
    p.add_argument("--cap", action="store_true", help="the daily cap: only new tickets wait")
    p.add_argument("--clear", action="store_true")
    p.set_defaults(func=cmd_wait)
    p = sub.add_parser("round")
    p.add_argument("action", nargs="?", choices=["done"])
    p.add_argument("--batches", default="")
    p.add_argument("--prs", default="")
    p.add_argument("--now")
    p.set_defaults(func=cmd_round)
    p = sub.add_parser("lock")
    p.add_argument("action", choices=["acquire", "release", "show"])
    p.add_argument("--name", required=True)
    p.add_argument("--holder", help="what in the goal holds it: a batch slug, or `round`")
    p.set_defaults(func=cmd_lock)
    p = sub.add_parser("pause")
    p.add_argument("--words", required=True)
    p.set_defaults(func=cmd_pause)
    sub.add_parser("resume").set_defaults(func=cmd_resume)
    p = sub.add_parser("authority")
    p.add_argument("action", choices=["end", "grant"])
    p.add_argument("--words", required=True)
    p.set_defaults(func=cmd_authority)
    p = sub.add_parser("heartbeat")
    p.add_argument("--now")
    p.set_defaults(func=cmd_heartbeat)
    sub.add_parser("capacity").set_defaults(func=cmd_capacity)

    args = parser.parse_args()
    os.chdir(workspace(Path.cwd()))
    if args.command == "init" and not Path("docs/agents/delivery-profile.md").is_file():
        sys.exit("no docs/agents/delivery-profile.md here: run init from the workspace root (deliver setup writes the profile)")
    args.func(args)


if __name__ == "__main__":
    main()
