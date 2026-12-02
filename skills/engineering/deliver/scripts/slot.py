#!/usr/bin/env python3
"""Run a heavy command in one of the machine's heavy-job slots.

Usage:
  slot.py [--slots N] [--label TEXT] [--wait MINUTES] [--] <command> [args...]
  slot.py count
  slot.py status

Builds, tests, typechecks, dev servers: every agent and every session on the machine runs them
through this script (or through run-quiet.sh, which calls it), so they queue for memory instead of
piling on. On 2026-11-30 seven agents from two sessions each ran their own test runs at once on a
30 GiB devbox; one vitest run reached 13 GB, and the box stopped answering.

The machine has `count` slots, worked out from installed memory (/proc/meminfo on Linux,
`sysctl hw.memsize` on macOS):

  slots = (75% of installed memory - 8 GiB) / 4 GiB, rounded down, at least 1

- 75%: earlyoom stops the biggest process at 15% free memory, and the other 10% absorbs a run that
  grows past its slots until it does.
- 8 GiB: what isn't a heavy job: the Claude sessions (20 of them held 3.6 GB on 2026-11-30),
  Docker's databases and the desktop.
- 4 GiB a slot: one `dotnet test` host (3.4 to 3.8 GB measured), a `next dev` server (2 GB) with
  two browser workers, or three `tsc` runs (1.1 to 1.4 GB each). A bigger run asks for more slots.

So a 30 GiB machine has 3 slots, 46 GiB has 6, and a 16 GB Mac has 1. DELIVER_SLOTS sets the count
instead; set it in the environment of every session (the `env` block of ~/.claude/settings.json),
or sessions disagree about how many slots there are.

A command waits until it holds --slots slots (default 1, at most the machine's count), or more when
the same command grew past that before: it takes enough slots for the biggest peak of its last five
runs in runs.log, so a run the profile hasn't measured yet is sized right from its second run on.

Jobs go in the order they asked, so a job that needs every slot isn't starved by small ones. The
first in line takes its slots only when all of them are free at once, so it never holds one idle
while it waits for the rest. A job behind it may **backfill** (ADR 0007): take free slots out of turn
when the longest of the last five runs under its label says it ends before the first in line could
start, judged from when the holders that first in line waits for are due to end at the soonest (the
shortest of their own last five runs). A job keeps its turn when its label has no runs yet, when it
waits behind a holder whose end can't be told, or when it gave no --label: the default label, the
first two words of the command, covers too many commands, so such a job's history is its exact
command's. A label's runs also size its slots, from the second-biggest peak of its last five, so it
takes two runs to grow a label: on 2026-12-01 one targeted run whose filter matched the whole suite
peaked at 22 GiB, and the next five targeted runs, seconds each, took every slot. A slot is an flock on
a file in DELIVER_SLOT_DIR (default ~/.cache/deliver/slots), so a slot whose holder dies, even
killed with SIGKILL, is free at once. The command runs with DELIVER_SLOT_HELD set, and a slot.py
inside it runs its command directly, so run-quiet.sh inside slot.py, or a test runner's own web
server, takes no second slot.

No job starts while the one-minute load average is at or above the machine's core count, or
DELIVER_LOAD_LIMIT when it is set: the slots budget memory, and this keeps the CPU from being the
next thing a full machine runs out of.

While the command runs, the script samples the memory of its process tree every two seconds. It
appends one line per run to runs.log in the slot directory, with the load average it started at,
and prints one `slot:` line to stderr when the command waited for its slots, ran out of turn, or
grew past what its slots are sized for.

Exit codes: the command's own (128 + the signal when a signal ended it); 75 when no slot came free
within --wait minutes (default 30; 0 waits as long as it takes); 64 on a usage error; 127 when the
command isn't found.

`count` prints the number of slots and how it was worked out. `status` prints who holds each slot,
who waits, and the last runs.
"""
from __future__ import annotations

import errno
import fcntl
import json
import os
import shlex
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

GIB = 1024**3
SHARE = 0.75
RESERVE_GIB = 8
SLOT_GIB = 4
DEFAULT_WAIT_MINUTES = 30
POLL_SECONDS = 1.0
SAMPLE_SECONDS = 2.0
REPORT_AFTER_WAIT_SECONDS = 5
WAITER_STALE_SECONDS = 30
LOG_MAX_BYTES = 512 * 1024
LOG_KEEP_LINES = 1000
LEARN_FROM_RUNS = 5
LOG_FIELDS = "end, label, slots, waited s, ran s, peak MiB, exit, directory, command, load at start"
EX_USAGE = 64
USAGE = "usage: slot.py [--slots N] [--label TEXT] [--wait MINUTES] [--] <command> [args...] | count | status"
EX_TEMPFAIL = 75
EX_NOTFOUND = 127


def slot_dir() -> Path:
    directory = Path(os.environ.get("DELIVER_SLOT_DIR") or Path.home() / ".cache" / "deliver" / "slots")
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def installed_bytes() -> int:
    try:
        with open("/proc/meminfo") as meminfo:
            for line in meminfo:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) * 1024
    except FileNotFoundError:
        pass
    try:
        result = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, check=True)
        return int(result.stdout.strip())
    except (OSError, subprocess.CalledProcessError, ValueError) as error:
        raise SystemExit(f"slot: can't read installed memory ({error}); set DELIVER_SLOTS") from error


def slot_count() -> tuple[int, str]:
    configured = os.environ.get("DELIVER_SLOTS")
    if configured:
        if not configured.isdigit() or int(configured) < 1:
            raise SystemExit(f"slot: DELIVER_SLOTS must be a whole number of 1 or more, not {configured!r}")
        return int(configured), f"{configured} slots, from DELIVER_SLOTS"
    total = installed_bytes() / GIB
    count = max(1, int((total * SHARE - RESERVE_GIB) // SLOT_GIB))
    return count, (f"{count} slots of {SLOT_GIB} GiB: {total:.1f} GiB installed, {SHARE:.0%} of it "
                   f"less {RESERVE_GIB} GiB for the sessions, Docker and the desktop")


def load_limit() -> float:
    configured = os.environ.get("DELIVER_LOAD_LIMIT")
    if configured:
        try:
            return float(configured)
        except ValueError:
            raise SystemExit(f"slot: DELIVER_LOAD_LIMIT must be a number, not {configured!r}") from None
    return float(os.cpu_count() or 1)


def load_average() -> float | None:
    try:
        return os.getloadavg()[0]
    except (OSError, AttributeError):
        return None


def try_lock(path: Path) -> int | None:
    """An fd holding an exclusive flock on path, or None when another process holds it."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        os.close(fd)
        if error.errno in (errno.EAGAIN, errno.EACCES, errno.EWOULDBLOCK):
            return None
        raise
    return fd


def unlock(fd: int) -> None:
    fcntl.flock(fd, fcntl.LOCK_UN)
    os.close(fd)


def write_record(fd: int, record: dict) -> None:
    data = json.dumps(record).encode()
    os.ftruncate(fd, 0)
    os.pwrite(fd, data, 0)


def read_record(path: Path) -> dict:
    try:
        return json.loads(path.read_text() or "{}")
    except (OSError, ValueError):
        return {}


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def duration(seconds: float) -> str:
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds}s"
    if seconds < 3600:
        return f"{seconds // 60}m{seconds % 60:02d}s"
    return f"{seconds // 3600}h{seconds % 3600 // 60:02d}m"


def describe(record: dict, now: float) -> str:
    if not record:
        return "a job still gathering its slots"
    since = record.get("since")
    age = duration(now - since) if since else "?"
    slots = record.get("slots", 1)
    return (f"{record.get('label', '?')} ({slots} slot{'' if slots == 1 else 's'}, {age}, "
            f"pid {record.get('pid', '?')}, {record.get('cwd', '?')})")


def holders(directory: Path, count: int) -> list[tuple[int, dict | None]]:
    """Each slot with its holder's record, or None when it is free. A held slot's record is empty while
    its holder still gathers the rest of its slots."""
    result = []
    for index in range(count):
        path = directory / f"slot-{index}"
        fd = try_lock(path)
        if fd is None:
            result.append((index, read_record(path)))
        else:
            unlock(fd)
            result.append((index, None))
    return result


def waiters(directory: Path) -> list[dict]:
    """The jobs waiting for slots, first in line first. A waiter touches its file every poll, so a file
    whose process died, or whose pid a new process reused, goes stale and is removed."""
    found = []
    now = time.time()
    for path in directory.glob("wait-*.json"):
        record = read_record(path)
        pid = record.get("pid")
        try:
            stale = now - path.stat().st_mtime > WAITER_STALE_SECONDS
        except FileNotFoundError:
            continue
        if not isinstance(pid, int):
            continue
        if stale or not alive(pid):
            path.unlink(missing_ok=True)
        else:
            found.append(record)
    return sorted(found, key=lambda record: (record.get("since", 0), record.get("pid", 0)))


def write_atomically(path: Path, record: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(record))
    os.replace(temporary, path)


class Slots:
    """The slots this process holds, taken in turn through the queue lock."""

    def __init__(self, directory: Path, count: int):
        self.directory = directory
        self.count = count
        self.held: list[int] = []
        self.fds: list[int] = []
        self.out_of_turn: tuple[str, float] | None = None

    def acquire(self, need: int, record: dict, deadline: float | None) -> bool:
        """Wait until this process holds `need` slots; False at the deadline. The first in line, holding
        the queue lock, takes its slots only when all of them are free at once. Anyone behind it takes
        slots only by backfill. Nobody takes a slot while the load average is at the limit."""
        wait_file = self.directory / f"wait-{os.getpid()}.json"
        write_atomically(wait_file, record)
        told = told_load = False
        queue_fd = None
        try:
            while True:
                try:
                    os.utime(wait_file)
                except FileNotFoundError:
                    write_atomically(wait_file, record)
                load, limit = load_average(), load_limit()
                if load is not None and load >= limit:
                    if not told_load:
                        told_load = True
                        print(f"slot: {record['label']} waits for the load average ({load:.1f}) to fall below "
                              f"{limit:g}", file=sys.stderr, flush=True)
                else:
                    if queue_fd is None and self.first_in_line(record):
                        queue_fd = try_lock(self.directory / "queue")
                    if queue_fd is not None:
                        if self.take_together(need, record):
                            return True
                    elif self.backfill(need, record):
                        return True
                if deadline is not None and time.time() >= deadline:
                    self.release()
                    return False
                if not told:
                    told = True
                    self.tell_waiting(need, record)
                time.sleep(POLL_SECONDS)
        finally:
            if queue_fd is not None:
                unlock(queue_fd)
            wait_file.unlink(missing_ok=True)

    def take_together(self, need: int, record: dict, free: list[int] | None = None) -> bool:
        """Take `need` free slots at once and record this process in them, or take none."""
        if free is None:
            free = [index for index, holder in holders(self.directory, self.count) if holder is None]
        if len(free) < need:
            return False
        for index in free[:need]:
            fd = try_lock(self.directory / f"slot-{index}")
            if fd is None:
                self.release()
                return False
            self.held.append(index)
            self.fds.append(fd)
        holder = dict(record, since=time.time())
        for fd in self.fds:
            write_record(fd, holder)
        return True

    def backfill(self, need: int, record: dict) -> bool:
        """Take free slots out of turn when this job's runs say it ends before the first in line could
        start. The first in line can start once enough of the holders it waits for have ended, each at the
        soonest its runs have taken; a holder whose end can't be told counts as ending now, which leaves
        no room to backfill."""
        estimate = record.get("estimate")
        if estimate is None:
            return False
        lock = try_lock(self.directory / "backfill")
        if lock is None:
            return False
        try:
            now = time.time()
            slots = holders(self.directory, self.count)
            free = [index for index, holder in slots if holder is None]
            queued = waiters(self.directory)
            if len(free) < need or not queued or queued[0].get("pid") == record["pid"]:
                return False
            first = queued[0]
            gathering = sum(1 for _, holder in slots if holder == {})
            missing = min(int(first.get("slots", self.count)), self.count) - gathering - len(free)
            if missing <= 0:
                return False
            ends: dict[object, tuple[float, int]] = {}
            for _, holder in slots:
                if holder:
                    known = holder.get("shortest") is not None and holder.get("since")
                    end = holder["since"] + holder["shortest"] if known else now
                    ends[holder.get("pid")] = (end, int(holder.get("slots", 1)))
            freed, start = 0, None
            for end, count in sorted(ends.values()):
                freed += count
                if freed >= missing:
                    start = end
                    break
            if start is None or now + estimate >= start:
                return False
            if not self.take_together(need, record, free):
                return False
            self.out_of_turn = (first.get("label", "?"), start - now)
            return True
        finally:
            unlock(lock)

    def first_in_line(self, record: dict) -> bool:
        queued = waiters(self.directory)
        return not queued or queued[0].get("pid") == record["pid"]

    def tell_waiting(self, need: int, record: dict) -> None:
        now = time.time()
        busy = [describe(holder, now) for _, holder in holders(self.directory, self.count) if holder is not None]
        queued = [w.get("pid") for w in waiters(self.directory)]
        ahead = queued.index(record["pid"]) if record["pid"] in queued else len(queued)
        line = f"slot: {record['label']} waits for {need} of {self.count} slots; held by {'; '.join(busy) or 'none'}"
        if ahead:
            line += f"; {ahead} job(s) ahead of it"
        print(line, file=sys.stderr, flush=True)

    def release(self) -> None:
        for fd in self.fds:
            os.ftruncate(fd, 0)
            unlock(fd)
        self.held, self.fds = [], []


def tree_rss_bytes(root: int) -> int:
    """Resident memory of root and every process below it, from one portable `ps` call."""
    try:
        listing = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,rss="], capture_output=True, text=True).stdout
    except OSError:
        return 0
    children: dict[int, list[int]] = {}
    rss: dict[int, int] = {}
    for line in listing.splitlines():
        parts = line.split()
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            continue
        pid, ppid, kib = (int(part) for part in parts)
        children.setdefault(ppid, []).append(pid)
        rss[pid] = kib * 1024
    total, stack, seen = 0, [root], set()
    while stack:
        pid = stack.pop()
        if pid in seen:
            continue
        seen.add(pid)
        total += rss.get(pid, 0)
        stack.extend(children.get(pid, []))
    return total


def learned(directory: Path, command: str, label: str | None = None) -> tuple[int, int]:
    """The slots the biggest peak among this command's last runs needs or, given a label, the
    second-biggest among that label's (a rung's command changes with its placeholders, and one stray run
    under a label must not size its next five), whichever is more; and that peak in bytes."""
    path = directory / "runs.log"
    if not path.exists():
        return 0, 0
    by_command, by_label = [], []
    for line in path.read_text().splitlines():
        fields = line.split("\t")
        if len(fields) >= 9 and fields[5].isdigit():
            if fields[8] == command:
                by_command.append(int(fields[5]) * 1024 * 1024)
            if label is not None and fields[1] == label:
                by_label.append(int(fields[5]) * 1024 * 1024)
    second_biggest = sorted(by_label[-LEARN_FROM_RUNS:])[-2:-1]
    peak = max(by_command[-LEARN_FROM_RUNS:] + second_biggest, default=0)
    return -(-peak // (SLOT_GIB * GIB)), peak


def run_lengths(directory: Path, label: str, command: str | None) -> list[int]:
    """How long the last runs under this label took, in seconds; with a command, only that command's."""
    path = directory / "runs.log"
    if not path.exists():
        return []
    ran = [int(fields[4]) for fields in (line.split("\t") for line in path.read_text().splitlines())
           if len(fields) >= 9 and fields[1] == label and fields[4].isdigit() and command in (None, fields[8])]
    return ran[-LEARN_FROM_RUNS:]


def append_log(directory: Path, fields: list[str]) -> None:
    path = directory / "runs.log"
    line = "\t".join(field.replace("\t", " ").replace("\n", " ") for field in fields) + "\n"
    with open(path, "a") as log:
        log.write(line)
    if path.stat().st_size > LOG_MAX_BYTES:
        lines = path.read_text().splitlines(keepends=True)[-LOG_KEEP_LINES:]
        path.write_text("".join(lines))


def run(argv: list[str]) -> int:
    need, label, wait_minutes = 1, "", float(DEFAULT_WAIT_MINUTES)
    args = list(argv)
    try:
        while args and args[0].startswith("--"):
            option = args.pop(0)
            if option == "--":
                break
            if option == "--slots":
                need = int(args.pop(0))
            elif option == "--label":
                label = args.pop(0)
            elif option == "--wait":
                wait_minutes = float(args.pop(0))
            else:
                raise ValueError(f"unknown option {option}")
    except IndexError:
        print(f"slot: {option} needs a value\n{USAGE}", file=sys.stderr)
        return EX_USAGE
    except ValueError as error:
        print(f"slot: {error}\n{USAGE}", file=sys.stderr)
        return EX_USAGE
    if not args or need < 1 or wait_minutes < 0:
        print(f"slot: {'no command' if not args else '--slots takes 1 or more, --wait 0 or more'}\n{USAGE}", file=sys.stderr)
        return EX_USAGE
    explicit = bool(label)
    label = label or " ".join(args[:2])

    if os.environ.get("DELIVER_SLOT_HELD"):
        return exec_command(args)

    directory = slot_dir()
    count, _ = slot_count()
    command = shlex.join(args)
    grown, grown_peak = learned(directory, command, label if explicit else None)
    if grown > need:
        print(f"slot: {label} takes {min(grown, count)} slots, not {need}: its last runs peaked at "
              f"{grown_peak / GIB:.1f} GiB", file=sys.stderr, flush=True)
    need = min(max(need, grown), count)
    lengths = run_lengths(directory, label, None if explicit else command)
    record = {"pid": os.getpid(), "label": label, "slots": need, "cwd": os.getcwd(), "since": time.time(),
              "estimate": max(lengths, default=None), "shortest": min(lengths, default=None)}
    slots = Slots(directory, count)
    asked = time.time()
    deadline = asked + wait_minutes * 60 if wait_minutes > 0 else None
    if not slots.acquire(need, record, deadline):
        now = time.time()
        busy = [describe(holder, now) for _, holder in holders(directory, count) if holder is not None]
        load, limit = load_average(), load_limit()
        why = (f"the load average stayed at or above {limit:g} ({load:.1f} now)" if load is not None and load >= limit
               else f"held by {'; '.join(busy) or 'none'}")
        print(f"slot: no slot came free for {label} within {duration(now - asked)}; {why}. "
              "Run it again later, through slot.py; never outside it.", file=sys.stderr)
        return EX_TEMPFAIL
    if slots.out_of_turn:
        first, start = slots.out_of_turn
        print(f"slot: {label} took {need} free slot{'' if need == 1 else 's'} out of turn: its runs take up to "
              f"{duration(record['estimate'])}, and {first} can't start for {duration(start)}", file=sys.stderr, flush=True)
    load = load_average()
    started = time.time()
    try:
        status, peak = run_measured(args, label)
    finally:
        slots.release()
    ended = time.time()
    waited = started - asked
    append_log(directory, [time.strftime("%Y-%m-%dT%H:%M:%S"), label, str(need), str(int(waited)),
                           str(int(ended - started)), str(peak // (1024 * 1024)), str(status), os.getcwd(), command,
                           "" if load is None else f"{load:.2f}"])
    sized = need * SLOT_GIB * GIB
    if waited >= REPORT_AFTER_WAIT_SECONDS or peak > sized:
        line = (f"slot: {label} waited {duration(waited)} for {need} of {count} slots, ran {duration(ended - started)}, "
                f"peak {peak / GIB:.1f} GiB")
        if peak > sized:
            line += (f", past the {need * SLOT_GIB} GiB its slots are sized for; its next run takes more slots, "
                     "unless it gets fewer workers")
            if explicit:
                line += ", and so do other commands under its label once another of its runs peaks this high"
        print(line, file=sys.stderr, flush=True)
    return status


def exec_command(args: list[str]) -> int:
    try:
        os.execvp(args[0], args)
    except FileNotFoundError:
        print(f"slot: command not found: {args[0]}", file=sys.stderr)
        return EX_NOTFOUND


def run_measured(args: list[str], label: str) -> tuple[int, int]:
    """Run the command with DELIVER_SLOT_HELD set; return its exit status and its tree's peak memory."""
    try:
        child = subprocess.Popen(args, env=dict(os.environ, DELIVER_SLOT_HELD=label))
    except FileNotFoundError:
        print(f"slot: command not found: {args[0]}", file=sys.stderr)
        return EX_NOTFOUND, 0

    def forward(signum, _frame):
        if child.poll() is None:
            child.send_signal(signum)

    for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(signum, forward)

    peak = [0]
    done = threading.Event()

    def sample():
        while not done.wait(SAMPLE_SECONDS):
            peak[0] = max(peak[0], tree_rss_bytes(child.pid))

    sampler = threading.Thread(target=sample, daemon=True)
    sampler.start()
    status = child.wait()
    done.set()
    sampler.join()
    return (128 - status if status < 0 else status), peak[0]


def show_count() -> int:
    print(slot_count()[1])
    return 0


def show_status() -> int:
    directory = slot_dir()
    count, how = slot_count()
    now = time.time()
    print(how)
    for index, holder in holders(directory, count):
        print(f"slot {index}: {'free' if holder is None else describe(holder, now)}")
    queued = waiters(directory)
    print(f"waiting: {len(queued)}")
    for record in queued:
        print(f"  {describe(record, now)}")
    log = directory / "runs.log"
    if log.exists():
        print(f"last runs ({LOG_FIELDS}):")
        for line in log.read_text().splitlines()[-5:]:
            print(f"  {line}")
    return 0


def main(argv: list[str]) -> int:
    if argv and argv[0] == "count":
        return show_count()
    if argv and argv[0] == "status":
        return show_status()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else EX_USAGE
    return run(argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
