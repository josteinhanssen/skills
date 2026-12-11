#!/usr/bin/env python3
"""Tally a batch's findings per model, with the fixer's verdict on each (ADR 0011).

Usage (from the directory that holds `.deliver/`, as cost.py runs):
  findings.py tally --batch <slug> [--state .deliver/state.json]
  findings.py sum [--costs .deliver/costs.md]

Every saved findings file names the model that reviewed in a `Reviewed by: <model>` line under its
heading: `save-report.py` writes it from the reviewer's transcript, and `codex.py` writes it into
the second model's report. A finding is a numbered item under `## Blocking`, `## Should-fix` or
`## Nit` in a file of `.deliver/<slug>/` that has such a line, or a line that starts with its
severity, as the stand-in reviewer writes them (`Should-fix <file>:<line>: ...`), numbered in order
within its severity. A file without such a line (the checks' failures, the bot's own review) holds
no model's findings, and a spot check's (`findings-<axis>-spot.md`) goes to no fixer, so it isn't
counted.

The fixer's template asks for one line per finding, `<file> <heading> <n>: fixed in <sha>`, `...
disputed: <reason>` or `... too big: <why>`, where <file> is the findings file, with or without its
`findings-` prefix and `.md`. Fixers write it more compactly, and `tally` reads those forms too:

- several findings with one verdict: `Blocking 3, Should-fix 4: fixed in 2917cd5`, with <n> a list or
  a range (`1, 3`, `2-4`, `1 to 8 and 12`);
- several files with one verdict, separated by `;` or `/`: `correctness Blocking 1, 2; quality Blocking 1:
  fixed in c595b02`;
- the file on a line of its own above its findings (`**Correctness**`), or named once and carried
  down to the lines after it, until another file is named;
- two verdicts on one line: `Nit 1: fixed in d176e36. Nit 2: fixed in 32d3c60`.

Backticks, bold and parentheses (`(carry 9)`) don't matter. A file may be named by a shorter name,
such as its axis, `Bot review` or `bot`: it is the findings file the fixer's brief gave it whose name
is that or starts with it, so a confirm round's fixer that writes `Correctness` answers
`findings-correctness-confirm.md`. Failing that, it is such a file in the batch's folder.

`tally` reads the final report of every agent labelled `fixer` in the batch's `fixer` runs, with
the brief it was given, and prints one line per model: the findings it raised, and how many the
fixer fixed, disputed or found too big. A finding the fixer gave no verdict on, or whose file it
named some other way, counts as raised only. When a later fixer answers a finding again, its line
wins.

`sum` adds up the `Findings by model` column of `.deliver/costs.md` across its rows, which shows how
often each model is wrong over many batches, though not what it misses.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import NamedTuple

from workflow import find_run_dir, run_agents

HEADINGS = ("Blocking", "Should-fix", "Nit")
VERDICTS = ("fixed", "disputed", "too big")
MODEL_LINE = re.compile(r"^Reviewed by:\s*(?P<model>[^;\n]+)", re.MULTILINE)
NUMBERED = re.compile(r"^\s*(\d+)\.\s")
PREFIXED = re.compile(r"^(Blocking|Should-fix|Nit)\s+\S+:")
VERDICT = re.compile(r":\s*(?P<verdict>fixed|disputed|too big)\b", re.IGNORECASE)
REF = re.compile(r"(?P<heading>Blocking|Should-fix|Nit)\s+(?P<numbers>\d+(?:\s*(?:,|and|-|–|to)\s*\d+)*)", re.IGNORECASE)
FIRST_REF = re.compile(r"\b(?:Blocking|Should-fix|Nit)\s+\d", re.IGNORECASE)
SENTENCE_END = re.compile(r"\.\s+")
PARENTHESES = re.compile(r"\([^)]*\)")
BRIEF_FILE = re.compile(r"Your brief is in (?P<path>.+?)\. Read that file first")
CELL_PART = re.compile(r"(?P<model>[^;]+?) (?P<raised>\d+)(?: \((?P<verdicts>[^)]*)\))?$")


class Report(NamedTuple):
    """A fixer's final report, and the brief it was given, which names the findings files it answers."""
    text: str
    brief: str = ""


def model_of(text: str) -> str | None:
    """The model a findings file's `Reviewed by:` line names, without the details after its first semicolon."""
    match = MODEL_LINE.search(text)
    return match.group("model").strip() if match else None


def numbered_findings(text: str) -> dict[str, set[int]]:
    """The numbers of the items under each of Blocking, Should-fix and Nit, and of the lines that start with one."""
    found: dict[str, set[int]] = {heading: set() for heading in HEADINGS}
    current = None
    for line in text.splitlines():
        prefixed = PREFIXED.match(line)
        if prefixed:
            found[prefixed.group(1)].add(len(found[prefixed.group(1)]) + 1)
            continue
        if line.startswith("## "):
            title = line[3:].strip()
            current = title if title in HEADINGS else None
            continue
        if line.startswith("# "):
            current = None
        elif current:
            match = NUMBERED.match(line)
            if match:
                found[current].add(int(match.group(1)))
    return found


def file_key(name: str) -> str:
    """A findings file's name as a fixer may write it: `correctness`, `quality-confirm`, `bot-review`."""
    name = Path(name).name.lower()
    name = name[:-3] if name.endswith(".md") else name
    return name.removeprefix("findings-")


def name_key(text: str) -> str:
    """`**Correctness**`, `Bot review:` or `findings-quality.md` as a file key: `correctness`, `bot-review`, `quality`."""
    words = re.sub(r"[`*#>:]", " ", text).strip(" -").lower().split()
    return file_key("-".join(words)) if words else ""


def resolve(name: str, given: list[str], known: list[str]) -> str | None:
    """The file key a fixer meant by `name`: a file of its brief's that is `name` or starts with it, else a
    batch file that is or does; None when that is none, or more than one."""
    if not name:
        return None
    for keys in (given, known):
        if name in keys:
            return name
        close = [key for key in keys if key.startswith(name + "-")]
        if len(close) == 1:
            return close[0]
    return None


def verdicts(report: str, given: list[str] = (), known: list[str] = ()) -> dict[tuple[str, str, int], str]:
    """(file key, heading, number) -> fixed, disputed or too big, from a fixer's report. A later line wins.

    given: the keys of the findings files the fixer's brief gave it; known: those in the batch's folder."""
    given, known = list(given), list(known)
    found: dict[tuple[str, str, int], str] = {}
    current = None  # the file the lines below answer, until another is named
    for line in report.splitlines():
        line = re.sub(r"[`*]", "", line)
        matches = list(VERDICT.finditer(line))
        if not matches:
            if len(line.split()) <= 4 and not FIRST_REF.search(line):
                current = resolve(name_key(line), given, known) or current
            continue
        start = 0
        for match in matches:
            refs = SENTENCE_END.split(line[start:match.start()])[-1]
            start = match.end()
            for part in re.split(r"[;/]", PARENTHESES.sub(" ", refs)):
                first = FIRST_REF.search(part)
                if not first:
                    continue
                current = resolve(name_key(part[:first.start()]), given, known) or current
                if not current:
                    continue
                for ref in REF.finditer(part[first.start():]):
                    heading = next(h for h in HEADINGS if h.lower() == ref.group("heading").lower())
                    for number in numbers_in(ref.group("numbers")):
                        found[(current, heading, number)] = match.group("verdict").lower()
    return found


def numbers_in(text: str) -> list[int]:
    """`1, 3 and 5` or `2-4`: the numbers it names, a range's included."""
    numbers: list[int] = []
    for part in re.split(r"\s*(?:,|and)\s*", text):
        bounds = [int(n) for n in re.findall(r"\d+", part)]
        numbers += list(range(bounds[0], bounds[-1] + 1)) if len(bounds) == 2 and bounds[0] <= bounds[1] else bounds
    return numbers


def tally(batch_dir: Path, fixer_reports: list[Report]) -> dict[str, dict[str, int]]:
    """Per model: `raised`, and a count per verdict, over the findings files in batch_dir that name a model."""
    paths = sorted(batch_dir.glob("*.md"))
    known = [file_key(path.name) for path in paths]
    answered: dict[tuple[str, str, int], str] = {}
    for report in fixer_reports:
        given = [file_key(path.name) for path in paths if path.name in report.brief]
        answered.update(verdicts(report.text, given, known))
    counts: dict[str, dict[str, int]] = defaultdict(lambda: {"raised": 0, **{v: 0 for v in VERDICTS}})
    for path in paths:
        text = path.read_text(encoding="utf-8")
        model = model_of(text)
        key = file_key(path.name)
        if not model or key.endswith("-spot"):
            continue
        for heading, numbers in numbered_findings(text).items():
            for number in numbers:
                counts[model]["raised"] += 1
                verdict = answered.get((key, heading, number))
                if verdict:
                    counts[model][verdict] += 1
    return dict(counts)


def cell(counts: dict[str, dict[str, int]]) -> str:
    """`gpt-5.5 12 (9 fixed, 2 disputed, 1 too big); claude-opus-5-5 3 (3 fixed)`, or `none` with no findings file."""
    if not counts:
        return "none"
    parts = []
    for model, c in sorted(counts.items()):
        detail = ", ".join(f"{c[v]} {v}" for v in VERDICTS if c[v])
        parts.append(f"{model} {c['raised']}" + (f" ({detail})" if detail else ""))
    return "; ".join(parts)


def parse_cell(text: str) -> dict[str, dict[str, int]]:
    """The counts a cell() string holds; `none`, `n/a` and blank hold none."""
    counts: dict[str, dict[str, int]] = {}
    for part in (p.strip() for p in text.split(";")):
        match = CELL_PART.match(part)
        if not match:
            continue
        entry = {"raised": int(match.group("raised")), **{v: 0 for v in VERDICTS}}
        for detail in (match.group("verdicts") or "").split(","):
            number, _, verdict = detail.strip().partition(" ")
            if number.isdigit() and verdict in VERDICTS:
                entry[verdict] = int(number)
        counts[match.group("model").strip()] = entry
    return counts


def brief_of(transcript: Path) -> str:
    """The text an agent was spawned with, and the file it was told to read as its brief, if that file is there."""
    texts = []
    with transcript.open(encoding="utf-8") as lines:
        for line in lines:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("type") != "user":
                continue
            content = entry.get("message", {}).get("content")
            if isinstance(content, list):
                content = " ".join(b.get("text", "") for b in content if isinstance(b, dict) and b.get("type") == "text")
            if isinstance(content, str) and content.strip():
                texts.append(content)
            if len(texts) == 3:  # the harness's notes and the brief come first; the rest is tool results
                break
    text = "\n".join(texts)
    named = BRIEF_FILE.search(text)
    if named and Path(named.group("path").strip()).is_file():
        text += "\n" + Path(named.group("path").strip()).read_text(encoding="utf-8", errors="replace")
    return text


def fixer_reports(state: dict) -> list[Report]:
    """The final report and the brief of every agent labelled `fixer` in the batch's fixer runs, oldest run first."""
    spec = importlib.util.spec_from_file_location("save_report", Path(__file__).with_name("save-report.py"))
    save_report = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(save_report)
    found = []
    runs = state.get("batch", {}).get("fixer") or []
    for run in [runs] if isinstance(runs, str) else runs:
        run_dir = find_run_dir(run)
        if not run_dir:
            continue
        for a in run_agents(run_dir):
            transcript = run_dir / f"agent-{a['agentId']}.jsonl"
            if a["label"] == "fixer" and a["status"] == "done" and transcript.is_file():
                handbacks, messages = save_report.reports(transcript)
                text = (handbacks or messages or [""])[-1]
                if text:
                    found.append(Report(text, brief_of(transcript)))
    return found


def batch_tally(state: dict, slug: str) -> dict[str, dict[str, int]]:
    """The tally for batch `slug`, from `.deliver/<slug>/` under the current directory and the state's fixer runs."""
    return tally(Path(".deliver") / slug, fixer_reports(state))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p_tally = sub.add_parser("tally")
    p_tally.add_argument("--batch", required=True)
    p_tally.add_argument("--state", default=".deliver/state.json")
    p_sum = sub.add_parser("sum")
    p_sum.add_argument("--costs", default=".deliver/costs.md")
    args = parser.parse_args()
    if args.command == "tally":
        state = json.loads(Path(args.state).read_text(encoding="utf-8")) if Path(args.state).is_file() else {}
        counts = batch_tally(state, args.batch)
        if not counts:
            print(f"no findings file in .deliver/{args.batch}/ names a model")
        for model, c in sorted(counts.items()):
            print(f"{model}: {c['raised']} raised, " + ", ".join(f"{c[v]} {v}" for v in VERDICTS)
                  + f", {c['raised'] - sum(c[v] for v in VERDICTS)} without a verdict")
        return
    path = Path(args.costs)
    if not path.is_file():
        sys.exit(f"no {path}")
    lines = path.read_text(encoding="utf-8").splitlines()
    header = next((line for line in lines if line.startswith("|") and "Findings by model" in line), None)
    if not header:
        sys.exit(f"{path} has no `Findings by model` column yet")
    column = [c.strip() for c in header.strip().strip("|").split("|")].index("Findings by model")
    totals: dict[str, dict[str, int]] = defaultdict(lambda: {"raised": 0, **{v: 0 for v in VERDICTS}})
    rows = 0
    for line in lines[lines.index(header) + 1:]:
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if not line.startswith("|") or len(cells) <= column or set(cells[0]) <= set("-: "):
            continue
        rows += 1
        for model, c in parse_cell(cells[column]).items():
            for key, value in c.items():
                totals[model][key] += value
    print(f"{rows} rows")
    for model, c in sorted(totals.items()):
        print(f"{model}: {c['raised']} raised, " + ", ".join(f"{c[v]} {v}" for v in VERDICTS)
              + f", {c['raised'] - sum(c[v] for v in VERDICTS)} without a verdict")


if __name__ == "__main__":
    main()
