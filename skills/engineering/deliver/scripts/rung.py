#!/usr/bin/env python3
"""Read a rung's command and slots from the delivery profile (ADR 0007).

Usage:
  rung.py <repository> <rung> [--set NAME=VALUE]...

Prints one line, `<slots>\t<label>\t<command>`, for run-quiet.sh --rung. The command is the first
`code` span in the Command cell of the profile's `## Test rungs` table, on the row whose Rung cell
starts with <rung> (`setup, once per worktree` is the setup rung) and whose Repository is
<repository>; the slots are its Slots cell (1 when it has none). Each `{name}` in the command takes
a --set value, and a placeholder left without one is an error. The label is `<rung> <repository>`,
so slot.py's history of a rung's runs, and with it backfill, follows the rung, not the agent.

The **affected** rung (`--set base=<sha>`, run at the worktree's root) runs `affected.py` first,
with the arguments in the profile's `Affected selection, <repository>:` line plus `--base`:

- a selection: the affected row's command, with `{selection}` replaced by it;
- nothing changed that a test could cover: slots 0 and `true`, and a note on stderr;
- exit 3: the unit row instead, under the label `unit <repository>`, and the reason on stderr.

The profile is DELIVER_PROFILE, or `docs/agents/delivery-profile.md` in the nearest directory above
the current one that has it. Exit 64 on a usage error, 65 when the profile has no such rung or a
placeholder has no value.
"""
from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
EX_USAGE = 64
EX_DATA = 65
PLACEHOLDER = re.compile(r"(?<!\$)\{([a-z][a-z -]*)\}")


class ProfileError(Exception):
    pass


def find_profile() -> Path:
    configured = os.environ.get("DELIVER_PROFILE")
    if configured:
        return Path(configured)
    for directory in [Path.cwd(), *Path.cwd().parents]:
        candidate = directory / "docs" / "agents" / "delivery-profile.md"
        if candidate.is_file():
            return candidate
    raise ProfileError("no docs/agents/delivery-profile.md above this directory; set DELIVER_PROFILE")


def cells(row: str) -> list[str]:
    """A markdown table row's cells, where a `|` inside a code span or escaped as `\\|` is text."""
    result, cell, code, index = [], "", False, 0
    row = row.strip()
    row = row[1:] if row.startswith("|") else row
    row = row[:-1] if row.endswith("|") and not row.endswith("\\|") else row
    while index < len(row):
        char = row[index]
        if char == "\\" and row[index + 1:index + 2] == "|":
            cell += "|"
            index += 2
            continue
        if char == "`":
            code = not code
        if char == "|" and not code:
            result.append(cell.strip())
            cell = ""
        else:
            cell += char
        index += 1
    result.append(cell.strip())
    return result


def first_code(text: str) -> str | None:
    match = re.search(r"`([^`]+)`", text)
    return match.group(1) if match else None


def rungs(profile: str) -> dict[tuple[str, str], tuple[str, int]]:
    """(rung, repository) -> (command, slots), from the `## Test rungs` table."""
    section = re.search(r"^## Test rungs\s*$(.*?)(?=^## |\Z)", profile, re.MULTILINE | re.DOTALL)
    if not section:
        raise ProfileError("the profile has no `## Test rungs` section")
    rows = [line for line in section.group(1).splitlines() if line.lstrip().startswith("|")]
    if len(rows) < 2:
        raise ProfileError("the `## Test rungs` section has no table")
    header = [cell.lower() for cell in cells(rows[0])]
    try:
        at = {name: header.index(name) for name in ("rung", "repository", "command")}
    except ValueError as error:
        raise ProfileError(f"the rung table lacks a column: {error}") from None
    slots_at = header.index("slots") if "slots" in header else None
    found = {}
    for row in rows[2:]:
        row_cells = cells(row)
        if len(row_cells) <= max(at.values()):
            continue
        command = first_code(row_cells[at["command"]])
        if not command:
            continue
        slots_cell = row_cells[slots_at] if slots_at is not None and slots_at < len(row_cells) else ""
        slots = int(re.match(r"\s*(\d+)", slots_cell).group(1)) if re.match(r"\s*\d", slots_cell) else 1
        rung = row_cells[at["rung"]].split(",")[0].strip().lower()
        found[(rung, row_cells[at["repository"]].strip().lower())] = (command, slots)
    return found


def fill(command: str, values: dict[str, str], where: str) -> str:
    missing = sorted({name for name in PLACEHOLDER.findall(command) if name not in values})
    if missing:
        raise ProfileError(f"{where} needs --set for {', '.join(missing)}")
    return PLACEHOLDER.sub(lambda match: values[match.group(1)], command)


def selection_arguments(profile: str, repository: str) -> list[str]:
    pattern = re.compile(rf"^\s*-\s*Affected selection, {re.escape(repository)}:(.*)$", re.MULTILINE | re.IGNORECASE)
    match = pattern.search(profile)
    code = first_code(match.group(1)) if match else None
    if not code:
        raise ProfileError(f"the profile has no `Affected selection, {repository}:` line")
    return shlex.split(code)


def resolve(repository: str, rung: str, values: dict[str, str]) -> tuple[int, str, str]:
    text = find_profile().read_text()
    table = rungs(text)
    repository, rung = repository.lower(), rung.lower()
    if (rung, repository) not in table:
        known = ", ".join(f"{r} {repo}" for r, repo in sorted(table))
        raise ProfileError(f"the profile has no {rung} rung for {repository} (it has: {known})")
    command, slots = table[(rung, repository)]
    label = f"{rung} {repository}"
    if rung != "affected":
        return slots, label, fill(command, values, label)
    if "base" not in values:
        raise ProfileError("the affected rung needs --set base=<sha>")
    picked = subprocess.run([sys.executable, str(HERE / "affected.py"), "--base", values["base"],
                             *selection_arguments(text, repository)], capture_output=True, text=True)
    if picked.returncode == 3:
        print(f"rung: {label} runs the unit rung instead. {picked.stderr.strip()}", file=sys.stderr)
        if ("unit", repository) not in table:
            raise ProfileError(f"the profile has no unit rung for {repository} to fall back to")
        unit_command, unit_slots = table[("unit", repository)]
        return unit_slots, f"unit {repository}", fill(unit_command, values, f"unit {repository}")
    if picked.returncode != 0:
        raise ProfileError(f"affected.py failed: {picked.stderr.strip()}")
    selection = picked.stdout.strip()
    if not selection:
        print(f"rung: {label}: nothing changed that a test could cover; nothing to run", file=sys.stderr)
        return 0, label, "true"
    return slots, label, fill(command, dict(values, selection=selection), label)


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print(__doc__)
        return 0
    if len(argv) < 2:
        print(f"rung: usage: {__doc__.splitlines()[3].strip()}", file=sys.stderr)
        return EX_USAGE
    repository, rung, rest = argv[0], argv[1], argv[2:]
    values: dict[str, str] = {}
    while rest:
        option = rest.pop(0)
        if option != "--set" or not rest or "=" not in rest[0]:
            print(f"rung: expected --set NAME=VALUE, not {option!r}\n{__doc__.splitlines()[3]}", file=sys.stderr)
            return EX_USAGE
        name, value = rest.pop(0).split("=", 1)
        values[name] = value
    try:
        slots, label, command = resolve(repository, rung, values)
    except ProfileError as error:
        print(f"rung: {error}", file=sys.stderr)
        return EX_DATA
    print(f"{slots}\t{label}\t{command}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
