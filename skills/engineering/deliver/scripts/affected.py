#!/usr/bin/env python3
"""Pick the tests a ticket's change affects, or say the whole unit rung has to run (ADR 0007).

Usage:
  affected.py --base <sha> [--sources GLOB...] [--shared PATTERN...]
              [--tests DIR --names REGEX [--most SHARE]] [--item FORMAT] [--join TEXT]

Run it anywhere in the worktree: paths are the repository root's. The change is every file that
differs from --base, committed or not, and every untracked file. It doesn't run a test: `rung.py`
puts what it prints into the profile's affected rung, or runs the unit rung instead.

- A changed or deleted file that matches a --shared pattern (test support, configuration, project or
  package files, migrations) can affect any test: exit 3, and say which file.
- Of the rest, only files that match a --sources glob count (default every file). A deleted one:
  exit 3, since what used it can't be found from it. None changed: print nothing and exit 0, since
  there is nothing to test.
- Without --tests, the selection is those files themselves, for a runner that finds the tests that
  import them (Vitest's `related`). That runner decides how wide the run is; slot.py sizes it from
  the rung's earlier peaks.
- With --tests and --names, the selection is the changed files under DIR and the test files under
  DIR that name a type a changed file declares (REGEX's first group, as a whole word), so a changed
  test helper picks the tests that use it. Exit 3 when a changed file outside DIR declares no name,
  when no test names a name declared outside DIR, or when the selection is more than --most
  (default a third) of the test files under DIR.

Each selected file is printed through --item (default `{path}`, shell-quoted; `{stem}` is the file
name up to its first dot, `{name}` the file name), joined by --join (default a space).

Patterns: one ending in `/` matches every path under it; any other is a glob over the whole path,
in which `*` also crosses `/`.

Exit codes: 0 with the selection (empty when nothing needs testing); 3 when the whole unit rung
must run, with the reason on stderr; 64 on a usage error; 1 when git fails.
"""
from __future__ import annotations

import argparse
import fnmatch
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

EX_WHOLE = 3
EX_USAGE = 64


def git(*args: str) -> list[str]:
    result = subprocess.run(["git", *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise SystemExit(f"affected: git {' '.join(args)} failed: {result.stderr.strip()}")
    return [line for line in result.stdout.splitlines() if line]


def changed_files(base: str) -> tuple[list[str], list[str]]:
    """The changed and untracked files, and the deleted ones, relative to the repository root."""
    tracked = git("diff", "--name-only", "--no-renames", "--diff-filter=d", base)
    untracked = git("ls-files", "--others", "--exclude-standard")
    deleted = git("diff", "--name-only", "--no-renames", "--diff-filter=D", base)
    return sorted(set(tracked) | set(untracked)), sorted(deleted)


def matches(path: str, pattern: str) -> bool:
    if pattern.endswith("/"):
        return path.startswith(pattern)
    return fnmatch.fnmatchcase(path, pattern)


def under(path: str, directory: str) -> bool:
    return path.startswith(directory.rstrip("/") + "/")


def item(path: str, form: str) -> str:
    name = Path(path).name
    return form.replace("{path}", shlex.quote(path)).replace("{stem}", name.split(".")[0]).replace("{name}", name)


def select(args: argparse.Namespace) -> tuple[int, list[str], str]:
    """The exit code, the selected files, and the reason when it is the whole rung."""
    changed, deleted = changed_files(args.base)
    for path in changed + deleted:
        for pattern in args.shared:
            if matches(path, pattern):
                return EX_WHOLE, [], f"{path} is shared ({pattern})"

    def counts(path: str) -> bool:
        return not args.sources or any(matches(path, glob) for glob in args.sources)

    for path in deleted:
        if counts(path):
            return EX_WHOLE, [], f"{path} was deleted, and what used it can't be found from it"
    sources = [path for path in changed if counts(path)]
    if not sources:
        return 0, [], ""
    if not args.tests:
        return 0, sources, ""

    tests_dir = args.tests.rstrip("/")
    every_test = sorted(str(path) for path in Path(tests_dir).rglob("*") if path.is_file() and counts(str(path)))
    picked = {path for path in sources if under(path, tests_dir)}
    declares = re.compile(args.names)
    outside: set[str] = set()
    inside: set[str] = set()
    for path in sources:
        try:
            declared = {match.group(1) for match in declares.finditer(Path(path).read_text(errors="replace"))}
        except OSError:
            continue
        if under(path, tests_dir):
            inside |= declared
        elif declared:
            outside |= declared
        else:
            return EX_WHOLE, [], f"{path} declares no name to look for"
    texts = {path: Path(path).read_text(errors="replace") for path in every_test}

    def naming(names: set[str]) -> set[str]:
        if not names:
            return set()
        word = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, names))) + r")\b")
        return {path for path, text in texts.items() if word.search(text)}

    found = naming(outside)
    if outside and not found:
        return EX_WHOLE, [], f"no test under {tests_dir} names {', '.join(sorted(outside)[:5])}"
    picked |= found | naming(inside)
    if every_test and len(picked) > args.most * len(every_test):
        return EX_WHOLE, [], f"{len(picked)} of {len(every_test)} test files are affected"
    return 0, sorted(picked), ""


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(add_help=True, usage=__doc__.split("\n\n")[1])
    parser.add_argument("--base", required=True)
    parser.add_argument("--sources", nargs="+", default=[])
    parser.add_argument("--shared", nargs="+", default=[])
    parser.add_argument("--tests")
    parser.add_argument("--names")
    parser.add_argument("--most", type=float, default=1 / 3)
    parser.add_argument("--item", default="{path}")
    parser.add_argument("--join", default=" ")
    try:
        args = parser.parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else EX_USAGE
    if bool(args.tests) != bool(args.names):
        print("affected: --tests and --names go together", file=sys.stderr)
        return EX_USAGE
    try:
        os.chdir(git("rev-parse", "--show-toplevel")[0])
        status, picked, reason = select(args)
    except SystemExit as error:
        print(error, file=sys.stderr)
        return 1
    if status == EX_WHOLE:
        print(f"affected: the whole unit rung: {reason}", file=sys.stderr)
        return status
    print(args.join.join(dict.fromkeys(item(path, args.item) for path in picked)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
