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
        counts = findings.tally(self.batch, [findings.Report(FIXER_REPORT)])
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
        counts = findings.tally(self.batch, [findings.Report(FIXER_REPORT), findings.Report("bot-review.md Should-fix 2: fixed in 1234567")])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 6, "fixed": 2, "disputed": 2, "too big": 0})

    def test_verdict_lines_may_carry_markdown_and_ranges(self):
        report = ("`findings-correctness.md` Blocking 1: fixed in 1a2b3c4\n"
                  "**correctness Should-fix 1-2**: disputed: the caller checks it\n"
                  "- quality Nit 1 and 2: too big: a module of its own\n")
        self.assertEqual(findings.verdicts(report, batch_files=["findings-correctness", "findings-quality"]), {
            ("findings-correctness", "Blocking", 1): "fixed", ("findings-correctness", "Should-fix", 1): "disputed",
            ("findings-correctness", "Should-fix", 2): "disputed", ("findings-quality", "Nit", 1): "too big", ("findings-quality", "Nit", 2): "too big"})

    def test_a_later_verdict_wins(self):
        counts = findings.tally(self.batch, [findings.Report(FIXER_REPORT), findings.Report("findings-correctness.md Should-fix 2: fixed in 9999999")])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 3, "fixed": 2, "disputed": 1, "too big": 0})

    def test_findings_grouped_under_their_file_on_a_line_of_its_own(self):
        report = ("All findings are fixed.\n\n**Correctness**\n- Blocking 1, Should-fix 2: fixed in 2917cd5 (20); in place.\n"
                  "- Should-fix 1: disputed: the caller checks it\n\n**Quality**\n"
                  "- Should-fix 1 to 1 and Nit 1, 2: fixed in the same commits as their correctness pairs.\n"
                  "**Decisions replaced:**\n- none\n")
        counts = findings.tally(self.batch, [findings.Report(report)])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 3, "fixed": 2, "disputed": 1, "too big": 0})
        self.assertEqual(counts["claude-opus-5-5"], {"raised": 3, "fixed": 3, "disputed": 0, "too big": 0})

    def test_several_files_share_a_verdict_and_parentheses_are_skipped(self):
        report = ("- correctness Blocking 1 (carry 9); quality Nit 2 (carry 8) / Should-fix 1 / checks Blocking 1: fixed in c595b02\n"
                  "- correctness Should-fix 1, 2: too big: a module of its own\n")
        self.assertEqual(findings.verdicts(report, batch_files=["findings-correctness", "findings-quality", "findings-checks"]), {
            ("findings-correctness", "Blocking", 1): "fixed", ("findings-quality", "Nit", 2): "fixed", ("findings-quality", "Should-fix", 1): "fixed",
            ("findings-checks", "Blocking", 1): "fixed", ("findings-correctness", "Should-fix", 1): "too big",
            ("findings-correctness", "Should-fix", 2): "too big"})

    def test_a_file_named_once_carries_down_and_two_verdicts_share_a_line(self):
        report = ("- findings-quality.md Should-fix 1: fixed in 803f043 and 1e7a31a. CI works as before.\n"
                  "- Nit 1: fixed in d176e36 (10). Nit 2: disputed: the name is the glossary's\n")
        self.assertEqual(findings.verdicts(report, batch_files=["findings-correctness", "findings-quality"]), {
            ("findings-quality", "Should-fix", 1): "fixed", ("findings-quality", "Nit", 1): "fixed", ("findings-quality", "Nit", 2): "disputed"})

    def test_a_short_name_means_the_file_the_fixers_brief_gave_it(self):
        (self.batch / "findings-correctness-confirm.md").write_text(CODEX_FINDINGS.replace("Should-fix\n1.", "Should-fix\n9."))
        (self.batch / "findings-bot.md").write_text("# Bot\n\nReviewed by: coderabbit 0.9.7\n\n## Should-fix\n1. a.py:1: x\n")
        first = findings.Report("**Correctness**\n- Blocking 1: fixed in 1111111\n- bot Should-fix 1: fixed in 1111111\n",
                                "Findings: /x/.deliver/b1/findings-correctness.md and /x/.deliver/b1/findings-bot.md")
        confirm = findings.Report("**Correctness**\n- Blocking 1: disputed: it was fixed in the first round\n",
                                  "Findings: /x/.deliver/b1/findings-correctness-confirm.md")
        counts = findings.tally(self.batch, [first, confirm])
        self.assertEqual(counts["gpt-6.2-astra"], {"raised": 6, "fixed": 1, "disputed": 1, "too big": 0},
                         "the confirm pass's Blocking 1 is the confirm file's, and the first round's stays fixed")
        self.assertEqual(counts["coderabbit 0.9.7"]["fixed"], 1)

    def test_a_name_the_tally_cant_place_takes_its_findings_and_those_after_it(self):
        report = ("**Correctness**\n- Blocking 1: fixed in 1111111\n- lint Blocking 1: disputed: not ours\n"
                  "- Blocking 2: fixed in 2222222\n**Quality**\n- Nit 1: fixed in 3333333\n- Unit 3: fixed in 5555555\n"
                  "- Nit 2: fixed in 4444444\n**Something else**\n- Nit 3: fixed in 6666666\n")
        self.assertEqual(findings.verdicts(report, batch_files=["findings-correctness", "findings-quality"]), {
            ("findings-correctness", "Blocking", 1): "fixed", ("findings-quality", "Nit", 1): "fixed", ("findings-quality", "Nit", 2): "fixed"})

    def test_files_apart_by_a_comma_or_and_each_get_their_own(self):
        report = ("- correctness Blocking 1, 2, quality Nit 2: fixed in 1111111\n"
                  "- correctness Nit 1 and quality Nit 1: fixed in 2222222\n"
                  "- correctness Should-fix 1 = quality Should-fix 1: disputed: the caller checks it\n"
                  "- bot 2 + quality Blocking 1: too big: a module of its own\n"
                  "**Quality findings**\n- Nits 3, 4: fixed in 3333333\n"
                  "- correctness Should-fix 2, which covers quality Nit 5: fixed in 4444444\n")
        self.assertEqual(findings.verdicts(report, batch_files=["findings-correctness", "findings-quality"]), {
            ("findings-correctness", "Blocking", 1): "fixed", ("findings-correctness", "Blocking", 2): "fixed", ("findings-quality", "Nit", 2): "fixed",
            ("findings-correctness", "Nit", 1): "fixed", ("findings-quality", "Nit", 1): "fixed", ("findings-correctness", "Should-fix", 1): "disputed",
            ("findings-quality", "Should-fix", 1): "disputed", ("findings-quality", "Blocking", 1): "too big", ("findings-quality", "Nit", 3): "fixed",
            ("findings-quality", "Nit", 4): "fixed", ("findings-correctness", "Should-fix", 2): "fixed", ("findings-quality", "Nit", 5): "fixed"})

    def test_a_heading_naming_a_file_is_that_file_or_one_the_tally_doesnt_know(self):
        (self.batch / "findings-quality-confirm2.md").write_text(CLAUDE_FINDINGS)
        report = findings.Report("**Correctness (`findings-correctness.md`)**\n- Blocking 1: fixed in 1111111\n"
                                 "**Quality (`findings-quality-confirm2.md`)**\n- Should-fix 1: fixed in 2222222\n"
                                 "**findings-lint.md**\n- Nit 1: disputed: not ours\nfindings-lint.md\n- Nit 2: disputed: not ours\n",
                                 "Fix every finding in /x/.deliver/b1/findings-quality-confirm2.md")
        counts = findings.tally(self.batch, [report])
        self.assertEqual(counts["gpt-6.2-astra"]["fixed"], 1)
        self.assertEqual(counts["claude-opus-5-5"], {"raised": 6, "fixed": 1, "disputed": 0, "too big": 0},
                         "a heading naming an unknown file doesn't fall back to the brief's own file")

    def test_a_file_without_countable_findings_still_takes_its_name(self):
        (self.batch / "bot-findings.md").write_text("# CodeRabbit\n\n## Bot 1: minor · a.py:1\n")
        (self.batch / "bot-review-c5f3528.md").write_text("Reviewed by: gpt-6.2-astra\n\nShould-fix a.py:1: x. Fix: y.\n")
        report = findings.Report("- bot Should-fix 1: fixed in 1111111\n", "")
        self.assertEqual(findings.tally(self.batch, [report])["gpt-6.2-astra"]["fixed"], 0,
                         "`bot` fits bot-findings.md and bot-review-c5f3528.md, so it is neither")

    def test_a_file_name_counts_alone_or_in_a_heading_and_an_ambiguous_heading_is_no_file(self):
        keys = ["findings-correctness", "findings-correctness-confirm", "findings-quality"]
        report = ("**Quality**\n- Nit 1: fixed in 1111111\nSee findings-correctness.md for context.\n"
                  "- Nit 2: fixed in 2222222\n**Correctness**\n- Nit 3: disputed: not ours\n")
        self.assertEqual(findings.verdicts(report, ["findings-quality"], keys, own="findings-quality"), {
            ("findings-quality", "Nit", 1): "fixed", ("findings-quality", "Nit", 2): "fixed"},
            "a sentence naming a file doesn't switch to it, and `Correctness` fits two files")

    def test_two_files_that_differ_by_the_findings_prefix_stay_apart(self):
        (self.batch / "quality.md").write_text(CLAUDE_FINDINGS)
        counts = findings.tally(self.batch, [findings.Report("- findings-quality.md Nit 1: fixed in 1111111\n"
                                                             "- quality.md Nit 2: disputed: not ours\n")])
        self.assertEqual(counts["claude-opus-5-5"], {"raised": 6, "fixed": 1, "disputed": 1, "too big": 0})

    def test_a_bot_file_with_numbered_headings_counts_as_one_the_brief_gave(self):
        (self.batch / "bot-findings.md").write_text("# CodeRabbit\n\n## Bot 1: minor · a.py:1\n")
        report = findings.Report("- Should-fix 1: fixed in 1111111\n",
                                 "Fix /x/.deliver/b1/findings-quality.md and /x/.deliver/b1/bot-findings.md")
        self.assertEqual(findings.tally(self.batch, [report])["claude-opus-5-5"]["fixed"], 0)

    def test_a_full_name_is_that_file_and_a_short_one_must_fit_only_one(self):
        keys = ["findings-correctness", "findings-correctness-confirm", "findings-quality"]
        self.assertEqual(findings.verdicts("- findings-correctness.md Blocking 1: fixed in 1111111\n",
                                           ["findings-correctness-confirm"], keys), {("findings-correctness", "Blocking", 1): "fixed"})
        self.assertEqual(findings.verdicts("- correctness Blocking 1: fixed in 1111111\n", [], keys), {},
                         "without a brief, `correctness` fits the first round's file and the confirm pass's")
        self.assertEqual(findings.verdicts("- quality Blocking 1: fixed in 1111111\n", [], keys), {("findings-quality", "Blocking", 1): "fixed"})

    def test_a_fixer_given_one_file_answers_it_when_it_names_none(self):
        (self.batch / "stand-in-be.md").write_text("Reviewed by: gpt-6.2-astra; Codex CLI 0.175.0\n\n"
                                                   "Should-fix api/a.py:3: x. Fix: y.\nNit api/b.py:9: x. Fix: y.\n")
        report = findings.Report("All findings in `stand-in-be.md` are fixed.\n\n**Findings**\n- Should-fix 1: fixed in 1111111\n"
                                 "- Nit 1: fixed in 2222222\n", "Fix every finding in /x/.deliver/b1/stand-in-be.md. Tickets: tickets.md")
        self.assertEqual(findings.tally(self.batch, [report])["gpt-6.2-astra"], {"raised": 5, "fixed": 2, "disputed": 0, "too big": 0})
        two = findings.Report(report.text, report.brief + " and /x/.deliver/b1/findings-quality.md")
        self.assertEqual(findings.tally(self.batch, [two])["gpt-6.2-astra"]["fixed"], 0, "given two files, naming none answers neither")

    def test_the_brief_comes_from_the_file_the_agent_was_told_to_read(self):
        brief = Path(self.tmp.name) / "my brief.md"
        brief.write_text("Fix the findings in /x/.deliver/b1/findings-quality.md.\n")
        transcript = Path(self.tmp.name) / "agent.jsonl"
        transcript.write_text("\n".join(json.dumps(e) for e in [
            {"type": "user", "message": {"role": "user", "content": f"Your brief is in {brief}. Read that file first: it is your whole brief."}},
            {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}]) + "\n")
        self.assertIn("findings-quality.md", findings.brief_of(transcript))

    def test_the_cell_reads_back_and_sums_across_rows(self):
        counts = findings.tally(self.batch, [findings.Report(FIXER_REPORT)])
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
