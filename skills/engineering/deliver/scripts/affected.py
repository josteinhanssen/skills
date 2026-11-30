#!/usr/bin/env python3
"""Pick the tests a ticket's change affects, or say the whole unit rung has to run (ADR 0007).

Usage:
  affected.py --base <sha> [--sources GLOB...] [--shared PATTERN...]
              [--tests DIR --names REGEX [--most SHARE]] [--item FORMAT] [--join TEXT]

Run it in the worktree. The change is every file that differs from --base, committed or not, and
every untracked file. It doesn't run a test: `rung.py` puts what it prints into the profile's
affected rung, or runs the unit rung instead.

- A changed file that matches a --shared pattern (test support, configuration, project or package
  files, migrations) can affect any test: exit 3, and say which file.
- Of the rest, only files that match a --sources glob count (default every file). None: print
  nothing and exit 0, since there is nothing to test.
- Without --tests, the selection is those files themselves, for a runner that finds the tests that
  import them (Vitest's `related`).
- With --tests and --names, the selection is the test files under DIR that name a type the changed
  files declare: REGEX's first group, matched in each changed file outside DIR, as a whole word in
  each test file. Changed files under DIR count as selected. Exit 3 when the changed files declare
  names but no test names any of them, or when the selection is more than --most (default a third)
  of the test files under DIR.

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
import re
import shlex
import subprocess
import sys
from pathlib import Path

EX_WHOLE = 3
EX_USAGE = 64


def changed_files(base: str) -> list[str]:
    def git(*args: str) -> list[str]:
        result = subprocess.run(["git", *args], capture_output=True, text=True)
        if result.returncode != 0:
            raise SystemExit(f"affected: git {' '.join(args)} failed: {result.stderr.strip()}")
        return [line for line in result.stdout.splitlines() if line]

    tracked = git("diff", "--name-only", "--no-renames", "--diff-filter=d", base)
    untracked = git("ls-files", "--others", "--exclude-standard")
    return sorted(set(tracked) | set(untracked))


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
    changed = changed_files(args.base)
    for path in changed:
        for pattern in args.shared:
            if matches(path, pattern):
                return EX_WHOLE, [], f"{path} is shared ({pattern})"
    sources = [path for path in changed if not args.sources or any(matches(path, glob) for glob in args.sources)]
    if not sources:
        return 0, [], ""
    if not args.tests:
        return 0, sources, ""

    tests_dir = args.tests.rstrip("/")
    every_test = sorted(str(path) for path in Path(tests_dir).rglob("*")
                        if path.is_file() and (not args.sources or any(matches(str(path), g) for g in args.sources)))
    picked = {path for path in sources if under(path, tests_dir)}
    names: set[str] = set()
    declares = re.compile(args.names)
    for path in sources:
        if under(path, tests_dir):
            continue
        try:
            text = Path(path).read_text(errors="replace")
        except OSError:
            continue
        names.update(match.group(1) for match in declares.finditer(text))
    if names:
        word = re.compile(r"\b(?:" + "|".join(sorted(map(re.escape, names))) + r")\b")
        found = {path for path in every_test if word.search(Path(path).read_text(errors="replace"))}
        if not found:
            return EX_WHOLE, [], f"no test under {tests_dir} names {', '.join(sorted(names)[:5])}"
        picked |= found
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
