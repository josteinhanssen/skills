#!/usr/bin/env python3
"""Tests for findings carrying their model (ADR 0011): python3 findings_test.py

Covers findings.py's tally of a batch's findings against the fixer's verdicts, save-report.py's
`Reviewed by:` line, and the cost row's Slug cell and two columns, each in a workspace of the test's own.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import cost  # noqa: E402
import findings  # noqa: E402

CODEX_FINDINGS = """# Correctness findings: b1

Reviewed by: gpt-6.2-astra; Codex CLI 0.175.0, reasoning high, 31 min; Codex weekly 21% to 23.5% used, resets 2026-12-12 15:00

## Blocking
1. api/a.py:3: The lock is taken after the read. Fix: Take it before.

## Should-fix
1. api/b.py:9: A missing check. Fix: Add it.
2. api/c.py:1: Another. Fix: Fix it.

## Nit
none

## Follow-up
1. api/d.py:4: Out of scope, because the ticket doesn't touch it.
"""

CLAUDE_FINDINGS = """# Quality findings: b1

Reviewed by: claude-opus-5-5

## Blocking
## Should-fix
1. web/x.ts:10: Duplicated helper (Reuse). Fix: use lib/y.
## Nit
1. web/x.ts:20: Dead code. Fix: delete it.
2. web/z.ts:2: A misleading name. Fix: rename.
"""

FIXER_REPORT = """findings-correctness.md Blocking 1: fixed in 1a2b3c4
findings-correctness.md Should-fix 1, 2: disputed: the check exists in the caller
quality Should-fix 1: too big: needs a shared module
findings-quality.md Nit 1: fixed in 5d6e7f8
Decisions replaced: none
Outside the batch: none
"""


class TallyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.batch = Path(self.tmp.name) / ".deliver" / "b1"
        self.batch.mkdir(parents=True)
        (self.batch / "findings-correctness.md").write_text(CODEX_FINDINGS)
        (self.batch / "findings-quality.md").write_text(CLAUDE_FINDINGS)
        (self.batch / "findings-checks.md").write_text("# Checks\n\n## Blocking\n1. unit tests fail\n")
        (self.batch / "findings-correctness-spot.md").write_text(CLAUDE_FINDINGS)

    def tearDown(self):
        self.tmp.cleanup()

    def test_model_line_and_findings_are_read(self):
        self.assertEqual(findings.model_of(CODEX_FINDINGS), "gpt-6.2-astra")
        self.assertEqual(findings.model_of(CLAUDE_FINDINGS), "claude-opus-5-5")
        self.assertEqual(findings.numbered_findings(CODEX_FINDINGS), {"Blocking": {1}, "Should-fix": {1, 2}, "Nit": set()})

    def test_verdicts_are_tallied_per_model(self):
        counts = findings.tally(self.batch, [FIXER_REPORT])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 3, "fixed": 1, "disputed": 2, "too big": 0})
        self.assertEqual(counts["claude-opus-5-5"], {"raised": 3, "fixed": 1, "disputed": 0, "too big": 1})
        self.assertEqual(set(counts), {"gpt-6.2-astra", "claude-opus-5-5"}, "a file naming no model holds no model's findings")

    def test_stand_in_lines_count_in_order_within_their_severity(self):
        (self.batch / "bot-review.md").write_text(
            "Reviewed head abc\n\nReviewed by: gpt-6.2-astra; Codex CLI 0.175.0\n\n"
            "Should-fix api/a.py:3: A missing check. Fix: Add it.\nBlocking api/b.py:9: A race. Fix: Lock.\n"
            "Should-fix api/c.py:1: Another. Fix: Fix it.\n\n## Follow-ups\nnone\n")
        self.assertEqual(findings.numbered_findings((self.batch / "bot-review.md").read_text()),
                         {"Blocking": {1}, "Should-fix": {1, 2}, "Nit": set()})
        counts = findings.tally(self.batch, [FIXER_REPORT, "bot-review.md Should-fix 2: fixed in 1234567"])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 6, "fixed": 2, "disputed": 2, "too big": 0})

    def test_verdict_lines_may_carry_markdown_and_ranges(self):
        report = ("`findings-correctness.md` Blocking 1: fixed in 1a2b3c4\n"
                  "**correctness Should-fix 1-2**: disputed: the caller checks it\n"
                  "- quality Nit 1 and 2: too big: a module of its own\n")
        self.assertEqual(findings.verdicts(report), {
            ("correctness", "Blocking", 1): "fixed", ("correctness", "Should-fix", 1): "disputed",
            ("correctness", "Should-fix", 2): "disputed", ("quality", "Nit", 1): "too big", ("quality", "Nit", 2): "too big"})

    def test_a_later_verdict_wins(self):
        counts = findings.tally(self.batch, [FIXER_REPORT, "findings-correctness.md Should-fix 2: fixed in 9999999"])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 3, "fixed": 2, "disputed": 1, "too big": 0})

    def test_the_cell_reads_back_and_sums_across_rows(self):
        counts = findings.tally(self.batch, [FIXER_REPORT])
        cell = findings.cell(counts)
        self.assertEqual(cell, "claude-opus-5-5 3 (1 fixed, 1 too big); gpt-6.2-astra 3 (1 fixed, 2 disputed)")
        self.assertEqual(findings.parse_cell(cell), counts)
        self.assertEqual(findings.cell({}), "none")
        costs = Path(self.tmp.name) / ".deliver" / "costs.md"
        costs.write_text(cost.summary_header() + "\n"
                         + f"| 2026-12-10 | b1 | 2 | 1 | 1 | 1 | n/a | n/a | n/a | {cell} |\n"
                         + "| 2026-12-11 | b2 | 1 | 1 | 1 | 1 | n/a | n/a | n/a | gpt-6.2-astra 2 (2 fixed) |\n")
        out = subprocess.run([sys.executable, str(HERE / "findings.py"), "sum", "--costs", str(costs)],
                             capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("2 rows", out.stdout)
        self.assertIn("gpt-6.2-astra: 5 raised, 3 fixed, 2 disputed, 0 too big, 0 without a verdict", out.stdout)


class ReviewedByTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.session = Path(self.tmp.name) / "session"
        (self.session / "subagents").mkdir(parents=True)

    def tearDown(self):
        self.tmp.cleanup()

    def transcript(self, agent: str, text: str, model: str) -> None:
        line = {"type": "assistant", "message": {"id": "m1", "model": model, "content": [{"type": "text", "text": text}]}}
        (self.session / "subagents" / f"agent-{agent}.jsonl").write_text(json.dumps(line) + "\n")

    def save(self, agent: str, *extra: str) -> tuple[subprocess.CompletedProcess, str]:
        out = Path(self.tmp.name) / f"{agent}.md"
        result = subprocess.run([sys.executable, str(HERE / "save-report.py"), "--agent", agent, "--session-dir",
                                 str(self.session), "--out", str(out), *extra], capture_output=True, text=True)
        return result, out.read_text() if out.exists() else ""

    def test_a_claude_report_gets_its_model_under_the_heading(self):
        self.transcript("a1", "# Correctness findings: b1\n\n## Blocking\n1. x.py:1: bug. Fix: fix.", "claude-opus-5-5")
        result, text = self.save("a1", "--reviewed-by")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(text, "# Correctness findings: b1\n\nReviewed by: claude-opus-5-5\n\n## Blocking\n1. x.py:1: bug. Fix: fix.\n")
        self.assertIn("Reviewed by: claude-opus-5-5", result.stdout)

    def test_the_second_models_line_is_kept_not_replaced_by_the_wrappers(self):
        self.transcript("a2", CODEX_FINDINGS.strip(), "claude-haiku-5-5")
        result, text = self.save("a2", "--reviewed-by")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(text, CODEX_FINDINGS)
        self.assertNotIn("haiku", text)

    def test_a_second_model_report_is_saved_from_the_file_codex_py_wrote(self):
        saved = Path(self.tmp.name) / "correctness.md"
        saved.write_text(CODEX_FINDINGS)
        out = Path(self.tmp.name) / "findings-correctness.md"
        result = subprocess.run([sys.executable, str(HERE / "save-report.py"), "--file", str(saved), "--heading",
                                 "# Correctness findings", "--reviewed-by", "--out", str(out)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(out.read_text(), CODEX_FINDINGS)
        self.assertIn("Reviewed by: gpt-6.2-astra;", result.stdout)
        section = subprocess.run([sys.executable, str(HERE / "save-report.py"), "--file", str(saved), "--section",
                                  "## Follow-up", "--out", str(out)], capture_output=True, text=True)
        self.assertEqual(section.returncode, 0, section.stderr)
        self.assertTrue(out.read_text().startswith("## Follow-up\n1. api/d.py:4"))
        bare = Path(self.tmp.name) / "bare.md"
        bare.write_text("# Correctness findings: b1\n\n## Blocking\nnone\n")
        refused = subprocess.run([sys.executable, str(HERE / "save-report.py"), "--file", str(bare), "--reviewed-by",
                                  "--out", str(out)], capture_output=True, text=True)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("no `Reviewed by:` line", refused.stderr)

    def test_without_the_flag_the_report_is_saved_as_it_stands(self):
        self.transcript("a3", "# Quality findings: b1\n## Nit", "claude-opus-5-5")
        _, text = self.save("a3")
        self.assertEqual(text, "# Quality findings: b1\n## Nit\n")


class CostRowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cwd = os.getcwd()
        os.chdir(self.tmp.name)
        batch = Path(".deliver") / "b1"
        batch.mkdir(parents=True)
        (batch / "findings-correctness.md").write_text(CODEX_FINDINGS)
        self.env = {k: os.environ.get(k) for k in ("DELIVER_SECOND_MODEL_SWITCH",)}
        os.environ["DELIVER_SECOND_MODEL_SWITCH"] = str(Path(self.tmp.name) / "switch.json")

    def tearDown(self):
        os.chdir(self.cwd)
        for key, value in self.env.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
        self.tmp.cleanup()

    def row(self, batch: dict) -> list[str]:
        state = {"batch": {"slug": "b1", "startedAt": "2026-12-10T08:00:00Z", **batch},
                 "tickets": {"T-1": {"phase": "merged"}, "T-2": {"phase": "merged"}}}
        Path(".deliver/state.json").write_text(json.dumps(state))
        line = cost.summary_row(state, "b1", {}, Path(".deliver/state.json"))
        return [c.strip() for c in line.strip().strip("|").split("|")]

    def test_a_batch_before_the_switch_keeps_its_slug_and_shows_the_new_columns(self):
        cells = self.row({})
        self.assertEqual(len(cells), len(cost.summary_header().splitlines()[0].strip("|").split("|")))
        self.assertEqual(cells[1], "b1")
        self.assertEqual(cells[8], "n/a")
        self.assertEqual(cells[9], "gpt-6.2-astra 3")

    def test_the_slug_names_each_review_and_codex_has_its_own_meter(self):
        cells = self.row({"reviewedBy": {"correctness": "gpt-6.2-astra", "quality": "claude-opus-5-5 (codex: usage limit)"},
                          "codexWeeklyAtStart": 21, "codexWeeklyAtEnd": 24})
        self.assertEqual(cells[1], "b1 (reviews: correctness gpt-6.2-astra, quality claude-opus-5-5 (codex: usage limit))")
        self.assertEqual(cells[8], "1.50%")


if __name__ == "__main__":
    unittest.main()
