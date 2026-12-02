#!/usr/bin/env python3
"""Tests for rung.py, affected.py and run-quiet.sh --rung: python3 rung_test.py

Each test builds a small git repository with a profile of its own, and runs the scripts in it as an
agent would. Slots come from a slot directory of the test's own.
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent

PROFILE = """# Profile

## Test rungs

| Rung | Repository | Command | Duration | Slots |
|---|---|---|---|---|
| setup, once per worktree | backend | `echo setup` | 9 s | 1 |
| targeted | backend | `echo targeted {filter}` | seconds | 1 |
| affected | backend | `echo affected {selection}` | seconds | 1 |
| unit | backend | `echo unit \\| tr a-z A-Z`, then more text | 60 s | 2 |
| full | backend | `echo full {tmp}` and `other` | 2 min | 3 |
| affected | frontend | `echo related {selection}` | seconds | 1 |
| targeted | frontend | `echo vitest {file}`; in a browser `echo browser {port} {spec}` | seconds | 1 |

- Affected selection, backend: `--sources '*.cs' --shared Tests/Support/ '*.csproj' --tests Tests --names '(?:class|record)\\s+([A-Z]\\w*)' --item 'Name~{stem}' --join '|'`
- Affected selection, frontend: `--sources '*.ts' --shared vitest.config.mts`

## Other
"""


class RungTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self.tmp.name) / "repo"
        self.repo.mkdir()
        profile = Path(self.tmp.name) / "profile.md"
        profile.write_text(PROFILE)
        self.env = dict(os.environ, DELIVER_PROFILE=str(profile), DELIVER_SLOT_DIR=str(Path(self.tmp.name) / "slots"),
                        DELIVER_SLOTS="3", DELIVER_LOAD_LIMIT="1000")
        self.env.pop("DELIVER_SLOT_HELD", None)
        self.git("init", "-q")
        self.write("README.md", "base")
        self.write("src/Bar.cs", "public class Bar {}")
        self.write("Tests/BarTests.cs", "class BarTests { Bar bar; }")
        self.write("Tests/OtherTests.cs", "class OtherTests {}")
        self.write("Tests/ThirdTests.cs", "class ThirdTests {}")
        for n in range(1, 7):
            self.write(f"Tests/Filler{n}Tests.cs", f"class Filler{n}Tests {{}}")
        self.commit("base")
        self.base = self.git("rev-parse", "HEAD").strip()

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
                              check=True, capture_output=True, text=True).stdout

    def write(self, path: str, text: str) -> None:
        target = self.repo / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-qm", message)

    def run_script(self, name: str, *args: str) -> subprocess.CompletedProcess:
        command = ["bash", str(HERE / name)] if name.endswith(".sh") else [sys.executable, str(HERE / name)]
        return subprocess.run([*command, *args], cwd=self.repo, env=self.env, capture_output=True, text=True, timeout=60)

    def rung(self, *args: str) -> tuple[int, str, str]:
        result = self.run_script("rung.py", *args)
        return result.returncode, result.stdout.strip(), result.stderr

    def test_reads_command_and_slots_from_the_table(self):
        self.assertEqual(self.rung("backend", "unit")[1], "2\tunit backend\techo unit | tr a-z A-Z")
        self.assertEqual(self.rung("backend", "setup")[1], "1\tsetup backend\techo setup")

    def test_fills_placeholders_and_refuses_a_missing_one(self):
        self.assertEqual(self.rung("backend", "targeted", "--set", "filter=Name~Bar")[1],
                         "1\ttargeted backend\techo targeted Name~Bar")
        status, _, err = self.rung("backend", "full")
        self.assertEqual(status, 65)
        self.assertIn("needs --set for tmp", err)

    def test_a_file_takes_files_and_folders_that_exist(self):
        status, out, err = self.rung("frontend", "targeted", "--set", "file=src/Bar.cs Tests --reporter=dot")
        self.assertEqual((status, out), (0, "1\ttargeted frontend\techo vitest src/Bar.cs Tests --reporter=dot"))
        self.assertEqual(err, "")

    def test_a_file_that_names_nothing_is_refused(self):
        status, out, err = self.rung("frontend", "targeted", "--set", "file=src/Bar.cs x")
        self.assertEqual((status, out), (65, ""))
        self.assertIn("names no file or folder here (x)", err)
        self.assertIn("can match the whole suite", err)

    def test_a_set_the_command_has_no_placeholder_for_is_named(self):
        status, out, err = self.rung("frontend", "targeted", "--set", "file=x", "--set", "port=3223",
                                     "--set", "spec=symbol")
        self.assertEqual(status, 65)
        self.assertIn("targeted frontend runs `echo vitest {file}`, the first code span in its Command cell, "
                      "so it ignores --set port, spec", err)
        self.assertIn("run-quiet.sh --slots <n> <label> <command>", err)

    def test_the_affected_rung_takes_base_for_itself(self):
        self.write("Tests/Support/Fixture.cs", "class Fixture {}")
        self.assertNotIn("ignores", self.rung("backend", "affected", "--set", f"base={self.base}")[2])
        self.write("src/Bar.cs", "public class Bar { int changed; }")
        self.assertNotIn("ignores", self.rung("backend", "affected", "--set", f"base={self.base}")[2])

    def test_an_unknown_rung_names_the_ones_there_are(self):
        status, _, err = self.rung("backend", "nightly")
        self.assertEqual(status, 65)
        self.assertIn("unit backend", err)

    def test_affected_picks_the_tests_that_name_a_changed_type(self):
        self.write("src/Bar.cs", "public class Bar { int changed; }")
        self.assertEqual(self.rung("backend", "affected", "--set", f"base={self.base}")[1],
                         "1\taffected backend\techo affected Name~BarTests")

    def test_affected_adds_changed_and_new_test_files(self):
        self.write("Tests/OtherTests.cs", "class OtherTests { int changed; }")
        self.write("Tests/NewTests.cs", "class NewTests {}")
        self.assertEqual(self.rung("backend", "affected", "--set", f"base={self.base}")[1],
                         "1\taffected backend\techo affected Name~NewTests|Name~OtherTests")

    def test_affected_falls_back_to_the_unit_rung_for_shared_code(self):
        self.write("Tests/Support/Fixture.cs", "class Fixture {}")
        status, out, err = self.rung("backend", "affected", "--set", f"base={self.base}")
        self.assertEqual(out, "2\tunit backend\techo unit | tr a-z A-Z")
        self.assertIn("Tests/Support/Fixture.cs is shared", err)

    def test_affected_falls_back_when_no_test_names_the_change(self):
        self.write("src/Lonely.cs", "public record Lonely();")
        out, err = self.rung("backend", "affected", "--set", f"base={self.base}")[1:]
        self.assertTrue(out.startswith("2\tunit backend"))
        self.assertIn("no test under Tests names Lonely", err)

    def test_affected_falls_back_when_it_picks_too_many(self):
        for name in ("OtherTests", "ThirdTests", "Filler1Tests", "Filler2Tests"):
            self.write(f"Tests/{name}.cs", f"class {name} {{ Bar bar; }}")
        self.commit("more tests name Bar")
        base = self.git("rev-parse", "HEAD").strip()
        self.write("src/Bar.cs", "public class Bar { int changed; }")
        out, err = self.rung("backend", "affected", "--set", f"base={base}")[1:]
        self.assertTrue(out.startswith("2\tunit backend"))
        self.assertIn("5 of 9 test files are affected", err)

    def test_affected_picks_the_tests_that_name_a_changed_helper(self):
        self.write("Tests/Builders.cs", "class NoticeBuilder {}")
        self.write("Tests/Filler3Tests.cs", "class Filler3Tests { NoticeBuilder b; }")
        self.commit("a helper")
        base = self.git("rev-parse", "HEAD").strip()
        self.write("Tests/Builders.cs", "class NoticeBuilder { int changed; }")
        self.assertEqual(self.rung("backend", "affected", "--set", f"base={base}")[1],
                         "1\taffected backend\techo affected Name~Builders|Name~Filler3Tests")

    def test_affected_falls_back_when_a_shared_or_source_file_is_deleted(self):
        (self.repo / "src" / "Bar.cs").unlink()
        out, err = self.rung("backend", "affected", "--set", f"base={self.base}")[1:]
        self.assertTrue(out.startswith("2\tunit backend"))
        self.assertIn("src/Bar.cs was deleted", err)

    def test_affected_falls_back_when_a_changed_file_declares_nothing(self):
        self.write("src/Program.cs", "System.Console.WriteLine(1);")
        out, err = self.rung("backend", "affected", "--set", f"base={self.base}")[1:]
        self.assertTrue(out.startswith("2\tunit backend"))
        self.assertIn("src/Program.cs declares no name", err)

    def test_affected_works_from_a_subdirectory(self):
        self.write("src/Bar.cs", "public class Bar { int changed; }")
        result = subprocess.run([sys.executable, str(HERE / "rung.py"), "backend", "affected", "--set", f"base={self.base}"],
                                cwd=self.repo / "src", env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(result.stdout.strip(), "1\taffected backend\techo affected Name~BarTests")

    def test_run_quiet_rung_without_arguments_says_why(self):
        result = self.run_script("run-quiet.sh", "--rung", "backend")
        self.assertEqual(result.returncode, 64)
        self.assertIn("rung.py <repository> <rung>", result.stderr)

    def test_affected_runs_nothing_when_no_source_changed(self):
        self.write("README.md", "only docs")
        status, out, err = self.rung("backend", "affected", "--set", f"base={self.base}")
        self.assertEqual((status, out), (0, "0\taffected backend\ttrue"))
        self.assertIn("nothing to run", err)

    def test_affected_without_tests_passes_the_changed_files(self):
        self.write("src/a.ts", "export const a = 1")
        self.write("src/b c.ts", "export const b = 1")
        self.assertEqual(self.rung("frontend", "affected", "--set", f"base={self.base}")[1],
                         "1\taffected frontend\techo related src/a.ts 'src/b c.ts'")

    def test_run_quiet_runs_a_rung_under_its_label(self):
        result = self.run_script("run-quiet.sh", "--rung", "backend", "unit")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("PASS unit backend"))
        log = (Path(self.tmp.name) / "slots" / "runs.log").read_text().splitlines()[-1].split("\t")
        self.assertEqual((log[1], log[2]), ("unit backend", "2"))

    def test_run_quiet_passes_on_the_profile_error(self):
        result = self.run_script("run-quiet.sh", "--rung", "backend", "full")
        self.assertEqual(result.returncode, 65)
        self.assertIn("needs --set for tmp", result.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
