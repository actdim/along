#!/usr/bin/env python3
"""tests/test_test_runner.py - Unit and regression tests for Along test runner and Pytest bridge."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from unittest import mock

import hermetic
from alongkit import testenv

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEST_SCRIPT = os.path.join(REPO_ROOT, ".along", "scripts", "test.py")

# Dynamically import test.py helpers for direct unit testing
spec = importlib.util.spec_from_file_location("along_test_runner", TEST_SCRIPT)
test_runner = importlib.util.module_from_spec(spec)
sys.modules["along_test_runner"] = test_runner
spec.loader.exec_module(test_runner)


class TestTestRunnerHelpers(unittest.TestCase):
    class _DummyTestOne(unittest.TestCase):
        def test_alpha(self):
            pass

        def test_beta(self):
            pass

    class _DummyTestTwo(unittest.TestCase):
        def test_gamma(self):
            pass

    def test_normalize_target_pytest_double_colon(self):
        target = "tests/test_foo.py::TestClass::test_method"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.TestClass.test_method"
        )

    def test_normalize_target_windows_backslashes(self):
        target = "tests\\test_foo.py::TestClass::test_method"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.TestClass.test_method"
        )

    def test_normalize_target_colon_syntax(self):
        target = "test_foo.py:TestClass.test_method"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.TestClass.test_method"
        )

    def test_normalize_target_class_only(self):
        target = "tests/test_foo.py::TestClass"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.TestClass"
        )

    def test_normalize_target_raw_file(self):
        target = "tests/test_foo.py"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.py"
        )

    def test_normalize_target_already_dotted(self):
        target = "test_foo.TestClass.test_method"
        self.assertEqual(
            test_runner._normalize_test_target(target),
            "test_foo.TestClass.test_method"
        )

    def test_filter_suite_by_pattern_exact_and_case_insensitive(self):
        loader = unittest.TestLoader()
        suite = loader.loadTestsFromTestCase(self._DummyTestOne)
        self.assertEqual(suite.countTestCases(), 2)

        # Filter for alpha
        filtered_alpha = test_runner._filter_suite_by_pattern(suite, "alpha")
        self.assertEqual(filtered_alpha.countTestCases(), 1)

        # Filter case-insensitive
        filtered_beta = test_runner._filter_suite_by_pattern(suite, "BETA")
        self.assertEqual(filtered_beta.countTestCases(), 1)

        # Filter with no match
        filtered_none = test_runner._filter_suite_by_pattern(suite, "nonexistent")
        self.assertEqual(filtered_none.countTestCases(), 0)

    def test_filter_nested_suite(self):
        loader = unittest.TestLoader()
        suite = unittest.TestSuite([
            loader.loadTestsFromTestCase(self._DummyTestOne),
            loader.loadTestsFromTestCase(self._DummyTestTwo),
        ])
        self.assertEqual(suite.countTestCases(), 3)

        filtered = test_runner._filter_suite_by_pattern(suite, "gamma")
        self.assertEqual(filtered.countTestCases(), 1)

    def test_filter_suite_retains_failed_test_import_errors(self):
        failed_test = unittest.loader._FailedTest("test_bad", Exception("Module failed to import"))
        suite = unittest.TestSuite([failed_test])
        filtered = test_runner._filter_suite_by_pattern(suite, "nonexistent_pattern_xyz")
        self.assertEqual(filtered.countTestCases(), 1)
        self.assertIn(failed_test, list(filtered))


class TestTestRunnerSubprocessExecution(unittest.TestCase):
    def _run_test_runner(
        self,
        args: list[str],
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess:
        cmd = [sys.executable, TEST_SCRIPT] + args
        env = dict(os.environ, ALONG_TEST_RUNNER="1")
        for key in ("ALONG_TEST_MODE", "ALONG_TEST_SCOPE", "ALONG_ATTRIBUTED_FILES"):
            env.pop(key, None)
        if extra_env:
            env.update(extra_env)
        return subprocess.run(
            cmd,
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=env,
        )

    def test_pytest_node_selector_execution(self):
        res = self._run_test_runner(["tests/test_cli_chdir.py::TestCliChdir::test_chdir_chained"])
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Ran 1 test", res.stdout + res.stderr)

    def test_colon_selector_execution(self):
        res = self._run_test_runner(["test_cli_chdir.py:TestCliChdir.test_chdir_chained"])
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Ran 1 test", res.stdout + res.stderr)

    def test_pattern_filtering_with_k_flag(self):
        res = self._run_test_runner(["test_cli_chdir.py", "-k", "test_chdir_chained"])
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Ran 1 test", res.stdout + res.stderr)

    def test_zero_test_safeguard_nonexistent_file_exits_1(self):
        res = self._run_test_runner(["nonexistent_test_module_xyz.py"])
        self.assertNotEqual(res.returncode, 0, "test.py must exit non-zero when 0 tests are collected")
        self.assertIn("No tests collected", res.stdout + res.stderr)

    def test_zero_test_safeguard_unmatched_pattern_exits_1(self):
        res = self._run_test_runner(["test_cli_chdir.py", "-k", "nonexistent_pattern_12345"])
        self.assertNotEqual(res.returncode, 0, "test.py must exit non-zero when pattern matches 0 tests")
        self.assertIn("No tests collected", res.stdout + res.stderr)

    def test_explicit_cli_target_overrides_affected_mode(self):
        res = self._run_test_runner(
            ["tests/test_cli_chdir.py::TestCliChdir::test_chdir_chained"],
            extra_env={
                "ALONG_TEST_MODE": "affected",
                "ALONG_ATTRIBUTED_FILES": "",
            },
        )
        combined = res.stdout + res.stderr
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Ran 1 test", combined)
        self.assertNotIn("falling back to full suite", combined)

    def test_runner_points_along_home_into_run_root(self):
        tmp_dir = hermetic.temp_dir(self, "runner-env-probe")
        out_path = os.path.join(tmp_dir, "env.json")
        mod_name = "test_along_home_env_probe"
        mod_path = os.path.join(tmp_dir, f"{mod_name}.py")
        with open(mod_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(
                "import json, os, unittest\n"
                "class TestProbe(unittest.TestCase):\n"
                "    def test_record_env(self):\n"
                f"        with open({out_path!r}, 'w', encoding='utf-8') as f:\n"
                "            json.dump({\n"
                "                'along_home': os.environ['ALONG_HOME'],\n"
                "                'run_root': os.environ['ALONG_TEST_RUN_ROOT'],\n"
                "            }, f)\n"
            )

        child_env = hermetic.isolated_home_env()
        child_env.pop(testenv.RUN_ROOT_ENV, None)
        child_env.pop("ALONG_HOME", None)
        child_env["ALONG_NO_XDIST"] = "1"
        existing_py = child_env.get("PYTHONPATH", "")
        child_env["PYTHONPATH"] = (
            f"{tmp_dir}{os.pathsep}{existing_py}" if existing_py else tmp_dir
        )
        fake_home = child_env["HOME"]

        res = subprocess.run(
            [sys.executable, TEST_SCRIPT, mod_name, "-q"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=child_env,
        )
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        with open(out_path, "r", encoding="utf-8") as handle:
            observed = json.load(handle)
        self.assertTrue(observed["along_home"].startswith(observed["run_root"]))
        self.assertFalse(os.path.exists(observed["run_root"]))
        self.assertFalse(os.path.exists(os.path.join(fake_home, ".along")))

    def _run_synthetic_leak_module(self, dir_name: str, mod_name: str) -> subprocess.CompletedProcess:
        tmp_dir = hermetic.temp_dir(self, "leak-probe")
        mod_path = os.path.join(tmp_dir, f"{mod_name}.py")
        with open(mod_path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(
                "import os, tempfile, unittest\n"
                "class TestLeak(unittest.TestCase):\n"
                "    def test_leave_dir(self):\n"
                f"        os.makedirs(os.path.join(tempfile.gettempdir(), {dir_name!r}), exist_ok=True)\n"
            )
        child_env = hermetic.isolated_home_env()
        child_env.pop(testenv.RUN_ROOT_ENV, None)
        child_env.pop("ALONG_HOME", None)
        child_env["ALONG_NO_XDIST"] = "1"
        existing_py = child_env.get("PYTHONPATH", "")
        child_env["PYTHONPATH"] = (
            f"{tmp_dir}{os.pathsep}{existing_py}" if existing_py else tmp_dir
        )
        return subprocess.run(
            [sys.executable, TEST_SCRIPT, mod_name, "-q"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=child_env,
        )

    def test_leak_check_fails_on_hermetic_leftover(self):
        res = self._run_synthetic_leak_module("along-test-leak-x", "test_hermetic_leak_probe")
        self.assertEqual(res.returncode, 1, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("Leak check", res.stderr)
        self.assertIn("along-test-leak-x", res.stderr)

    def test_leak_check_notice_for_legacy_leftover(self):
        res = self._run_synthetic_leak_module("legacy-leak-x", "test_legacy_leak_probe")
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("[Notice]", res.stderr)

    def test_clean_temp_without_yes_deletes_nothing(self):
        temp_root = hermetic.temp_dir(self, "clean-probe")
        old_dir = os.path.join(temp_root, "along-tlu-old")
        os.makedirs(old_dir)
        old_ts = time.time() - (25 * 3600)
        os.utime(old_dir, (old_ts, old_ts))

        child_env = hermetic.isolated_home_env()
        child_env.pop(testenv.RUN_ROOT_ENV, None)
        child_env.pop("ALONG_HOME", None)
        for key in ("TMP", "TEMP", "TMPDIR"):
            child_env[key] = temp_root

        res = subprocess.run(
            [sys.executable, TEST_SCRIPT, "--clean-temp"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=child_env,
        )
        self.assertEqual(res.returncode, 0, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertIn("along-tlu-old", res.stdout)
        self.assertTrue(os.path.isdir(old_dir))


class TestAffectedModeResolution(unittest.TestCase):
    """Unit tests for affected-mode file-to-test mapping [debt--test-runner-affected-mode]."""

    def test_changed_test_files_include_self_and_guards(self):
        targets, reason = test_runner._resolve_affected_tests(
            REPO_ROOT,
            ["tests/test_cli_chdir.py", ".along/ISSUES/debt--sample.md", ".along/ISSUES.md"],
        )
        self.assertEqual(reason, "")
        self.assertIsNotNone(targets)
        self.assertEqual(
            targets,
            [
                "tests/test_alongkit.py",
                "tests/test_cli_chdir.py",
                "tests/test_zz_hermetic_suite.py",
            ],
        )

    def test_changed_probe_file_maps_to_probe_test_and_guards(self):
        targets, reason = test_runner._resolve_affected_tests(
            REPO_ROOT,
            ["tests/conformance/acp_probe.py"],
        )
        self.assertEqual(reason, "")
        self.assertIsNotNone(targets)
        self.assertIn("tests/test_acp_probe_logger.py", targets)
        self.assertIn("tests/test_alongkit.py", targets)
        self.assertIn("tests/test_zz_hermetic_suite.py", targets)
        self.assertNotIn("tests/test_test_runner.py", targets)

    def test_changed_test_runner_hook_maps_to_runner_test(self):
        targets, reason = test_runner._resolve_affected_tests(
            REPO_ROOT,
            [".along/scripts/test.py"],
        )
        self.assertEqual(reason, "")
        self.assertIsNotNone(targets)
        self.assertEqual(
            targets,
            [
                "tests/test_alongkit.py",
                "tests/test_test_runner.py",
                "tests/test_zz_hermetic_suite.py",
            ],
        )

    def test_changed_doc_file_maps_to_doc_tests(self):
        targets, reason = test_runner._resolve_affected_tests(
            REPO_ROOT,
            ["README.md"],
        )
        self.assertEqual(reason, "")
        self.assertIsNotNone(targets)
        self.assertIn("tests/test_sanitizer.py", targets)
        self.assertIn("tests/test_alongkit.py", targets)
        self.assertIn("tests/test_zz_hermetic_suite.py", targets)

    def test_changed_script_module_maps_transitively_in_synthetic_repo(self):
        tmp_repo = hermetic.temp_dir(self, "affected-graph")
        os.makedirs(os.path.join(tmp_repo, "scripts", "alongkit"), exist_ok=True)
        os.makedirs(os.path.join(tmp_repo, "tests"), exist_ok=True)
        with open(os.path.join(tmp_repo, "scripts", "alongkit", "__init__.py"), "w", encoding="utf-8") as h:
            h.write("")
        with open(os.path.join(tmp_repo, "scripts", "alongkit", "leaf.py"), "w", encoding="utf-8") as h:
            h.write("VALUE = 1\n")
        with open(os.path.join(tmp_repo, "scripts", "alongkit", "mid.py"), "w", encoding="utf-8") as h:
            h.write("from . import leaf\n")
        with open(os.path.join(tmp_repo, "scripts", "along_tool.py"), "w", encoding="utf-8") as h:
            h.write("from alongkit import mid\n")
        with open(os.path.join(tmp_repo, "tests", "test_mid.py"), "w", encoding="utf-8") as h:
            h.write("from alongkit import mid\n")
        with open(os.path.join(tmp_repo, "tests", "test_tool_cli.py"), "w", encoding="utf-8") as h:
            h.write('SCRIPT = "along_tool.py"\n')
        with open(os.path.join(tmp_repo, "tests", "test_unrelated.py"), "w", encoding="utf-8") as h:
            h.write("import os\n")
        with open(os.path.join(tmp_repo, "tests", "test_alongkit.py"), "w", encoding="utf-8") as h:
            h.write("import unittest\n")

        targets, reason = test_runner._resolve_affected_tests(
            tmp_repo,
            ["scripts/alongkit/leaf.py"],
        )
        self.assertEqual(reason, "")
        self.assertEqual(
            targets,
            [
                "tests/test_alongkit.py",
                "tests/test_mid.py",
                "tests/test_tool_cli.py",
            ],
        )

    def test_unmapped_files_trigger_fallback_with_file_names(self):
        for unmapped in ("pyproject.toml", "tests/conftest.py", ".along/rules/gates.yaml", "unknown/file.txt"):
            targets, reason = test_runner._resolve_affected_tests(
                REPO_ROOT,
                ["tests/test_cli_chdir.py", unmapped],
            )
            self.assertIsNone(targets, f"Expected fallback for {unmapped}")
            self.assertIn(unmapped, reason)

    def test_worktree_prefixed_attributed_paths_strip_active_worktree(self):
        tmp = hermetic.temp_dir(self, "wt-test")
        wt_root = os.path.join(tmp, ".along", "worktrees", "my-slug")
        os.makedirs(os.path.join(wt_root, "tests"), exist_ok=True)
        os.makedirs(os.path.join(wt_root, ".along", "scripts"), exist_ok=True)
        with open(os.path.join(wt_root, ".along", "scripts", "test.py"), "w", encoding="utf-8") as h:
            h.write("# test\n")
        with open(os.path.join(wt_root, "tests", "test_test_runner.py"), "w", encoding="utf-8") as h:
            h.write("import unittest\n")
        with open(os.path.join(wt_root, "tests", "test_alongkit.py"), "w", encoding="utf-8") as h:
            h.write("import unittest\n")

        targets, reason = test_runner._resolve_affected_tests(
            wt_root,
            [
                ".along/worktrees/my-slug/.along/scripts/test.py",
                ".along/worktrees/my-slug/tests/test_test_runner.py",
                ".along/ISSUES/debt--my-slug/plan.md",
            ],
        )
        self.assertEqual(reason, "")
        self.assertEqual(targets, ["tests/test_alongkit.py", "tests/test_test_runner.py"])

    def test_empty_or_inert_only_triggers_fallback(self):
        targets, reason = test_runner._resolve_affected_tests(REPO_ROOT, [])
        self.assertIsNone(targets)
        self.assertTrue(reason)

        targets2, reason2 = test_runner._resolve_affected_tests(
            REPO_ROOT,
            [".along/ISSUES/debt--test-runner-affected-mode.md", "docs/INDEX.md"],
        )
        self.assertIsNone(targets2)
        self.assertTrue(reason2)

    def test_main_fallback_prints_unmapped_file_and_records_full(self):
        fd, attr_path = tempfile.mkstemp(prefix="along-attr-fallback-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write("tests/test_cli_chdir.py\n")
                handle.write("pyproject.toml\n")

            fake_result = mock.Mock(testsRun=5, durations=[])
            fake_result.wasSuccessful.return_value = True
            fake_suite = mock.Mock()
            fake_suite.countTestCases.return_value = 5

            buf = io.StringIO()
            with mock.patch.dict(
                os.environ,
                {
                    "ALONG_TEST_MODE": "affected",
                    "ALONG_ATTRIBUTED_FILES": attr_path,
                    "ALONG_NO_XDIST": "1",
                },
                clear=False,
            ):
                with (
                    mock.patch.object(sys, "argv", [TEST_SCRIPT, "-q"]),
                    mock.patch.object(test_runner.gates, "syntax_gate", return_value=True),
                    mock.patch.object(unittest.TestLoader, "discover", return_value=fake_suite) as mock_discover,
                    mock.patch.object(test_runner.TimingTestRunner, "run", return_value=fake_result),
                    mock.patch.object(test_runner.testruns, "tree_hash", return_value="deadbeef"),
                    mock.patch.object(test_runner.testruns, "record_run") as mock_record,
                    redirect_stdout(buf),
                ):
                    with self.assertRaises(SystemExit) as cm:
                        test_runner.main()

            self.assertEqual(cm.exception.code, 0)
            out = buf.getvalue()
            self.assertIn("pyproject.toml", out)
            self.assertIn("falling back to full suite", out)
            mock_discover.assert_called_once()
            self.assertEqual(mock_discover.call_args.kwargs.get("pattern"), "test_*.py")
            mock_record.assert_called_once()
            self.assertEqual(mock_record.call_args.kwargs.get("mode"), "full")
        finally:
            if os.path.exists(attr_path):
                os.unlink(attr_path)

    def test_affected_mode_runs_subset_for_changed_test_and_probe(self):
        """main() wires affected mode end to end without running tests against the live tree.

        A nested run executed the real guard tests on the live checkout and failed whenever the
        tree changed meanwhile; the suite is mocked here, so nothing reads the working tree.
        [bug--affected-mode-test-live-tree]
        """
        fd, attr_path = tempfile.mkstemp(prefix="along-attr-test-", suffix=".txt")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(".along/ISSUES/debt--test-runner-affected-mode.md\n")
                handle.write("tests/conformance/acp_probe.py\n")
                handle.write("tests/test_cli_chdir.py\n")

            fake_result = mock.Mock(testsRun=7, durations=[])
            fake_result.wasSuccessful.return_value = True
            fake_suite = mock.Mock()
            fake_suite.countTestCases.return_value = 7

            buf = io.StringIO()
            with mock.patch.dict(
                os.environ,
                {
                    "ALONG_TEST_MODE": "affected",
                    "ALONG_ATTRIBUTED_FILES": attr_path,
                    "ALONG_NO_XDIST": "1",
                },
                clear=False,
            ):
                with (
                    mock.patch.object(sys, "argv", [TEST_SCRIPT, "-q"]),
                    mock.patch.object(test_runner.gates, "syntax_gate", return_value=True),
                    mock.patch.object(test_runner, "_load_targets_suite", return_value=fake_suite) as mock_load,
                    mock.patch.object(unittest.TestLoader, "discover") as mock_discover,
                    mock.patch.object(test_runner.TimingTestRunner, "run", return_value=fake_result),
                    mock.patch.object(test_runner.testruns, "tree_hash", return_value="deadbeef"),
                    mock.patch.object(test_runner.testruns, "record_run") as mock_record,
                    redirect_stdout(buf),
                ):
                    with self.assertRaises(SystemExit) as cm:
                        test_runner.main()

            self.assertEqual(cm.exception.code, 0)
            out = buf.getvalue()
            self.assertIn("-> [affected] Running ", out)
            self.assertNotIn("falling back to full suite", out)
            mock_load.assert_called_once()
            targets = mock_load.call_args.args[2]
            for expected in (
                "tests/test_acp_probe_logger.py",
                "tests/test_cli_chdir.py",
                "tests/test_alongkit.py",
                "tests/test_zz_hermetic_suite.py",
            ):
                self.assertIn(expected, targets)
            mock_discover.assert_not_called()
            mock_record.assert_called_once()
            self.assertEqual(mock_record.call_args.kwargs.get("mode"), "affected")
        finally:
            if os.path.exists(attr_path):
                os.unlink(attr_path)


if __name__ == "__main__":
    unittest.main()
