"""Exercise the CI entrypoint as authors and Actions invoke it; no model/network."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/ci.py"


class CIChecks(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "repo"
        (self.root / "scripts").mkdir(parents=True)
        (self.root / "tests").mkdir()
        shutil.copyfile(SCRIPT, self.root / "scripts/ci.py")
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        (self.root / "tests/test_example.py").write_text(
            "import unittest\nclass Example(unittest.TestCase):\n"
            "    def test_contract(self):\n        self.assertEqual(2 + 2, 4)\n", encoding="utf-8")
        self.report = Path(self.temp.name) / "report.json"

    def run_ci(self, mode="all", report=False):
        env = os.environ.copy()
        env.pop("GITHUB_STEP_SUMMARY", None)  # Fixture results must not pollute the real Actions summary.
        args = [sys.executable, str(self.root / "scripts/ci.py"), mode]
        if report:
            args += ["--report", str(self.report)]
        result = subprocess.run(args, cwd=self.root, env=env, capture_output=True, text=True)
        self.assertTrue(result.stdout.lstrip().startswith("{"), "stdout must begin with the CI JSON report")
        return result, json.loads(result.stdout)

    def test_cli_executes_tests_and_writes_measured_report(self):
        (self.root / "tests/test_example.py").write_text(
            "import unittest\nprint('discovery output')\nclass Example(unittest.TestCase):\n"
            "    def test_contract(self):\n        print('test output')\n        self.assertEqual(2 + 2, 4)\n", encoding="utf-8")
        process, result = self.run_ci(report=True)
        self.assertEqual(process.returncode, 0, process.stderr)
        saved = json.loads(self.report.read_text(encoding="utf-8"))
        self.assertEqual(saved, result)
        self.assertEqual(result["checks"]["tests"]["tests_run"], 1)
        self.assertGreater(result["checks"]["tests"]["seconds"], 0)
        self.assertIn("test_contract", result["checks"]["tests"]["slowest_tests"][0]["test"])
        self.assertFalse(result["network_called"])
        self.assertFalse(result["working_tree_clean"])  # Fixture files are uncommitted.
        self.assertEqual(result["source_binding"], "working_tree_candidate")

    def test_syntax_and_local_link_failures_stop_before_tests(self):
        (self.root / "broken.py").write_text("def broken(:\n", encoding="utf-8")
        (self.root / "README.md").write_text("[missing](missing.md)\n", encoding="utf-8")
        process, result = self.run_ci()
        self.assertEqual(process.returncode, 1)
        self.assertNotIn("tests", result["checks"])
        errors = result["checks"]["repository"]["errors"]
        self.assertEqual({e["error"] for e in errors}, {"SyntaxError", "invalid_local_link"})

    def test_local_links_resolve_from_document_with_percent_encoding_and_fragment(self):
        (self.root / "docs").mkdir()
        (self.root / "docs/file name.md").write_text("# Target\n", encoding="utf-8")
        (self.root / "README.md").write_text(
            "[target](docs/file%20name.md#target) [external](https://example.invalid/path)\n", encoding="utf-8")
        process, result = self.run_ci("check")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertEqual(result["checks"]["repository"]["markdown_files_checked"], 2)
        self.assertNotIn("tests", result["checks"])

    def test_failing_test_and_all_skipped_suite_never_report_green(self):
        source = self.root / "tests/test_example.py"
        cases = [
            ("import unittest\nclass Example(unittest.TestCase):\n    def test_contract(self): self.fail('fixture failure')\n", 1),
            ("import unittest\nclass Example(unittest.TestCase):\n    def test_contract(self): self.skipTest('fixture skip')\n", 1),
            ("import unittest\ndef setUpModule(): raise unittest.SkipTest('module skip')\n"
             "class Example(unittest.TestCase):\n    def test_contract(self): pass\n", 1),
            ("import unittest\nclass Example(unittest.TestCase):\n    @classmethod\n"
             "    def setUpClass(cls): raise unittest.SkipTest('class skip')\n    def test_contract(self): pass\n", 1),
            ("import unittest\nclass Passed(unittest.TestCase):\n    def test_contract(self): pass\n"
             "class Skipped(unittest.TestCase):\n    @classmethod\n"
             "    def setUpClass(cls): raise unittest.SkipTest('class skip')\n    def test_other(self): pass\n", 0),
        ]
        for body, expected in cases:
            source.write_text(body, encoding="utf-8")
            # Different source lengths avoid timestamp/size bytecode-cache reuse.
            process, result = self.run_ci("test")
            with self.subTest(body=body):
                self.assertEqual(process.returncode, expected)
                self.assertEqual(result["checks"]["tests"]["status"], "failed" if expected else "passed")

    def test_untracked_inputs_are_not_attributed_to_head_when_git_hides_them(self):
        subprocess.run(["git", "config", "status.showUntrackedFiles", "no"], cwd=self.root, check=True)
        process, result = self.run_ci("test")
        self.assertEqual(process.returncode, 0, process.stderr)
        self.assertFalse(result["working_tree_clean"])
        self.assertEqual(result["source_binding"], "working_tree_candidate")

    def test_empty_discovery_is_not_a_passing_test_run(self):
        (self.root / "tests/test_example.py").unlink()
        process, result = self.run_ci("test")
        self.assertEqual(process.returncode, 1)
        self.assertEqual(result["checks"]["tests"]["reason"], "no_tests_discovered")

    def test_requested_report_never_overwrites_an_existing_file(self):
        self.report.write_text("existing artifact", encoding="utf-8")
        process, result = self.run_ci("check", report=True)
        self.assertEqual(process.returncode, 1)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.report.read_text(encoding="utf-8"), "existing artifact")


if __name__ == "__main__":
    unittest.main()
