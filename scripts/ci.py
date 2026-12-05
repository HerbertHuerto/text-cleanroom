#!/usr/bin/env python3
"""Dependency-free local/CI checks and measured unittest feedback. No model calls."""

import argparse
from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
import time
import unittest
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
LINK = re.compile(r"\]\(([^\s)]+)\)")


def repository_checks(root):
    start = time.perf_counter()
    paths = subprocess.check_output(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"], cwd=root
    ).decode("utf-8").split("\0")
    errors, compiled, documents = [], 0, 0
    for name in sorted(set(filter(None, paths))):
        path = root / name
        if path.suffix not in {".py", ".md"}:
            continue
        if not path.resolve().is_relative_to(root):
            errors.append({"path": name, "error": "input_outside_repository"})
            continue
        if not path.is_file():
            continue  # Tracked deletions are not current compilation inputs.
        try:
            if path.suffix == ".py":
                compile(path.read_bytes(), name, "exec")
                compiled += 1
            else:
                documents += 1
                for link in LINK.findall(path.read_text(encoding="utf-8")):
                    parsed = urlsplit(link)
                    if parsed.scheme or parsed.netloc or not parsed.path:
                        continue
                    target = (path.parent / unquote(parsed.path)).resolve()
                    if not target.is_relative_to(root) or not target.exists():
                        errors.append({"path": name, "error": "invalid_local_link", "target": link})
        except (OSError, UnicodeError, SyntaxError, ValueError) as exc:
            errors.append({"path": name, "error": type(exc).__name__})
    return {"status": "passed" if not errors else "failed", "python_files_compiled": compiled,
            "markdown_files_checked": documents, "errors": errors,
            "seconds": time.perf_counter() - start,
            "link_scope": "local_file_targets_only_not_external_urls_or_anchors"}


class TimedResult(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.timings = []
        self.successful_tests = 0

    def addSuccess(self, test):
        self.successful_tests += 1
        super().addSuccess(test)

    def startTest(self, test):
        self.started = time.perf_counter()
        super().startTest(test)

    def stopTest(self, test):
        self.timings.append({"test": test.id(), "seconds": time.perf_counter() - self.started})
        super().stopTest(test)


def test_suite(root):
    start = time.perf_counter()
    # Python-level import/test prints are log output, not the stdout JSON protocol.
    with redirect_stdout(sys.stderr):
        suite = unittest.defaultTestLoader.discover(str(root / "tests"))
        if suite.countTestCases() == 0:
            return {"status": "failed", "tests_run": 0, "reason": "no_tests_discovered",
                    "seconds": time.perf_counter() - start}
        result = unittest.TextTestRunner(stream=sys.stderr, verbosity=2, resultclass=TimedResult).run(suite)
    completed = result.successful_tests + len(result.expectedFailures)
    all_skipped = bool(result.skipped) and not completed and result.wasSuccessful()
    return {"status": "passed" if result.wasSuccessful() and completed else "failed",
            "tests_run": result.testsRun, "successful_tests": result.successful_tests,
            "failures": len(result.failures), "errors": len(result.errors),
            "skipped": len(result.skipped), "all_skipped": all_skipped,
            "expected_failures": len(result.expectedFailures), "unexpected_successes": len(result.unexpectedSuccesses),
            "seconds": time.perf_counter() - start,
            "slowest_tests": sorted(result.timings, key=lambda row: row["seconds"], reverse=True)[:5]}


def source_revision(root):
    result = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True)
    return result.stdout.strip() if result.returncode == 0 else None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check", "test", "all"), nargs="?", default="all")
    parser.add_argument("--report", type=Path, help="New JSON report outside the public source tree")
    args = parser.parse_args(argv)
    clean = not subprocess.check_output(["git", "status", "--porcelain", "--untracked-files=normal"], cwd=ROOT).strip()
    report = {"mode": args.mode, "source_sha": source_revision(ROOT), "working_tree_clean": clean,
              "source_binding": "committed_checkout" if clean else "working_tree_candidate",
              "python": platform.python_version(), "platform": sys.platform,
              "network_called": False, "checks": {}}
    start = time.perf_counter()
    try:
        if args.mode in {"check", "all"}:
            report["checks"]["repository"] = repository_checks(ROOT)
        if args.mode in {"test", "all"} and all(c["status"] == "passed" for c in report["checks"].values()):
            report["checks"]["tests"] = test_suite(ROOT)
        report["status"] = "passed" if all(c["status"] == "passed" for c in report["checks"].values()) else "failed"
        report["seconds"] = time.perf_counter() - start
        if args.report:
            with args.report.open("x", encoding="utf-8") as handle:
                json.dump(report, handle, indent=2)
                handle.write("\n")
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as handle:
                handle.write(f"### {args.mode}: {report['status']}\n\n")
                handle.write(f"Python {report['python']} · {report['platform']} · {report['source_binding']} `{report['source_sha']}`\n\n")
                for name, result in report["checks"].items():
                    handle.write(f"- {name}: **{result['status']}**, {result['seconds']:.3f}s")
                    if "tests_run" in result:
                        handle.write(f", {result['tests_run']} run, {result.get('skipped', 0)} skipped")
                    handle.write("\n")
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        report.update(status="failed", error_type=type(exc).__name__)
    print(json.dumps(report, indent=2))
    return int(report["status"] != "passed")


if __name__ == "__main__":
    sys.exit(main())
