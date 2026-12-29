#!/usr/bin/env python3
"""
tests/test_lifecycle_test_evidence.py - [bug--lifecycle-test-false-pass].

Covers: runner output that shows zero executed tests failing `along test` (distill and raw
mode) and never being recorded green, .NET test detection requiring a solution or a test
project, a nested context running the enclosing context's hook, and documentation edits not
re-arming test-before-stop unless the gate sets `count_docs`. Throwaway directories only.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import lifecycle, proc, repo, session, testruns, textio, worktree
import hermetic
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks import predicates

CLEAN_ENV = {k: v for k, v in os.environ.items() if k not in session.SESSION_ENV_VARS}


def _after_last_edit(root: str) -> str:
    """A run start just after the last recorded edit: the clock can give both one reading."""
    from datetime import timedelta
    edit_at = testruns.parse_time(predicates.load_activity_trace(root).get("last_edit_time"))
    return (edit_at + timedelta(milliseconds=1)).isoformat() if edit_at else testruns.now_iso()


class TestExecutedTests(unittest.TestCase):
    """REQ-1: the runner summary decides; silence is unknown, not zero."""

    def test_counts(self):
        cases = {
            "Ran 0 tests in 0.000s\n\nOK\n": 0,
            "....\nRan 12 tests in 0.4s\n\nOK\n": 12,
            "===== no tests ran in 0.01s =====\n": 0,
            "===== 5 passed in 0.20s =====\n": 5,
            "Total tests: 0\n": 0,
            "Passed!  - Failed:     0, Passed:    12, Skipped:     0, Total:    12\n": 12,
            "running 0 tests\ntest result: ok.\nrunning 3 tests\n": 3,
            "No test files found, exiting with code 0\n": 0,
            "Build succeeded.\n": None,
            "": None,
        }
        for output, expected in cases.items():
            with self.subTest(output=output):
                self.assertEqual(lifecycle.executed_tests(output), expected)


class TestNoTestsIsNotAPass(unittest.TestCase):

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.root = tempfile.mkdtemp(prefix="along_no_tests_")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        subprocess.run(["git", "init", "-q", self.root], check=True)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def _cmd(self, text: str):
        return [sys.executable, "-c", f"print({text!r})"]

    def test_zero_tests_fail_in_both_modes_and_are_not_green(self):
        for mode in ("distill", "raw"):
            with self.subTest(mode=mode):
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    code = lifecycle.run_lifecycle_command("test", self._cmd("Ran 0 tests in 0.000s"),
                                                           self.root, mode)
                self.assertEqual(code, lifecycle.NO_TESTS_EXIT_CODE)
                self.assertFalse(testruns.load_runs(self.root)[-1]["ok"])

    def test_real_run_stays_green(self):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            code = lifecycle.run_lifecycle_command("test", self._cmd("Ran 3 tests in 0.1s"), self.root, "distill")
        self.assertEqual(code, 0)
        self.assertTrue(testruns.load_runs(self.root)[-1]["ok"])


class TestDotnetDetection(unittest.TestCase):
    """REQ-2."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along_dotnet_")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_library_project_alone_detects_no_test_command(self):
        textio.write_text(os.path.join(self.root, "Lib.csproj"), "<Project Sdk=\"Microsoft.NET.Sdk\"/>\n")
        self.assertEqual(lifecycle.detect_lifecycle_action(self.root, "test"), (None, False))
        self.assertEqual(lifecycle.detect_lifecycle_action(self.root, "build"), ("dotnet build -v q", True))

    def test_test_project_or_solution_is_the_target(self):
        textio.write_text(os.path.join(self.root, "Lib.Tests.csproj"),
                          "<Project><ItemGroup><PackageReference Include=\"Microsoft.NET.Test.Sdk\"/>"
                          "</ItemGroup></Project>\n")
        self.assertEqual(lifecycle.detect_lifecycle_action(self.root, "test"),
                         ("dotnet test Lib.Tests.csproj -v q", True))
        textio.write_text(os.path.join(self.root, "App.sln"), "\n")
        self.assertEqual(lifecycle.detect_lifecycle_action(self.root, "test"), ("dotnet test App.sln -v q", True))


class TestEnclosingHook(unittest.TestCase):
    """REQ-3."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along_enclosing_")
        os.makedirs(os.path.join(self.root, ".git"))
        textio.write_text(os.path.join(self.root, ".along", "scripts", "test.py"), "print('ok')\n")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        self.sub = os.path.join(self.root, "Lib")
        os.makedirs(os.path.join(self.sub, ".along", "ISSUES"))

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_nested_context_uses_enclosing_hook(self):
        ctx, script = lifecycle.enclosing_hook(self.sub, "test")
        self.assertEqual(os.path.normcase(ctx), os.path.normcase(os.path.abspath(self.root)))
        self.assertTrue(script.endswith(os.path.join(".along", "scripts", "test.py")))
        self.assertIsNone(lifecycle.enclosing_hook(self.root, "test"))

    def test_nested_repository_does_not_climb(self):
        os.makedirs(os.path.join(self.sub, ".git"))
        self.assertIsNone(lifecycle.enclosing_hook(self.sub, "test"))


class TestResolveTestRunner(unittest.TestCase):
    """[bug--nested-subproject-test-run] candidate detection and workspace delegation."""

    def setUp(self):
        self.root = hermetic.temp_dir(self, "resolver")
        os.makedirs(os.path.join(self.root, ".git"))

    def test_pytest_configured_without_pytest_on_path(self):
        textio.write_text(os.path.join(self.root, "pyproject.toml"),
                          "[tool.pytest.ini_options]\ntestpaths = [\"tests\"]\n")
        textio.write_text(os.path.join(self.root, "tests", "test_a.py"), "def test_ok():\n    assert True\n")
        with mock.patch("shutil.which", return_value=None):
            runner = lifecycle.resolve_test_runner(self.root)
        self.assertEqual(runner.source, "detected")
        self.assertEqual(runner.commands[0][1:], ["-m", "pytest", "-q"])

    def test_unittest_only_when_pytest_absent(self):
        textio.write_text(os.path.join(self.root, "tests", "test_a.py"), "import unittest\n")
        # The project's interpreter answers, not the one running Along
        # [bug--test-runner-uses-engine-venv].
        with mock.patch.object(lifecycle, "project_python", return_value="project-python"), \
                mock.patch.object(lifecycle, "_can_import", return_value=False):
            runner = lifecycle.resolve_test_runner(self.root)
        self.assertEqual(
            runner.commands,
            [["project-python", "-m", "unittest", "discover", "-s", "tests", "-p", "test_*.py"]],
        )

    def test_hand_written_hook_wins_in_member(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        textio.write_text(os.path.join(self.root, ".along", "scripts", "test.py"), "print('root')\n")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        member = os.path.join(self.root, "packages", "a")
        textio.write_text(os.path.join(member, ".along", "scripts", "test.py"), "print('member')\n")
        runner = lifecycle.resolve_test_runner(member)
        self.assertEqual(runner.source, "hook")
        self.assertEqual(os.path.normcase(runner.root), os.path.normcase(os.path.abspath(member)))

    def test_generated_hook_in_member_uses_enclosing_hook(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        textio.write_text(os.path.join(self.root, ".along", "scripts", "test.py"), "print('root')\n")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        member = os.path.join(self.root, "packages", "a")
        textio.write_text(
            os.path.join(member, ".along", "scripts", "test.py"),
            "# Status: verified\n# Auto-generated by Along for test\nprint('child')\n",
        )
        runner = lifecycle.resolve_test_runner(member)
        self.assertEqual(runner.source, "enclosing-hook")
        self.assertEqual(os.path.normcase(runner.root), os.path.normcase(os.path.abspath(self.root)))
        self.assertIn("ignoring auto-generated", runner.note)

    def test_member_without_enclosing_hook_is_skipped(self):
        textio.write_text(os.path.join(self.root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        member = os.path.join(self.root, "packages", "a")
        textio.write_text(os.path.join(member, "package.json"), "{\"scripts\": {\"test\": \"vitest\"}}\n")
        runner = lifecycle.resolve_test_runner(member)
        self.assertEqual(runner.source, "workspace-skip")
        self.assertEqual(runner.commands, [])
        self.assertTrue(runner.note.startswith("-> packages/a is a member of the workspace at"))

    def test_member_test_run_writes_nothing_in_child(self):
        root = hermetic.temp_dir(self, "member-run")
        subprocess.run(["git", "init", "-q"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "config", "core.autocrlf", "false"], cwd=root, check=True, capture_output=True)
        textio.write_text(os.path.join(root, "pnpm-workspace.yaml"), "packages:\n  - packages/*\n")
        os.makedirs(os.path.join(root, ".along", "ISSUES"), exist_ok=True)
        textio.write_text(
            os.path.join(root, ".along", "scripts", "test.py"),
            "print('Ran 3 tests in 0.001s')\nprint('OK')\n",
        )
        member = os.path.join(root, "packages", "a")
        os.makedirs(os.path.join(member, ".along", "ISSUES"), exist_ok=True)
        textio.write_text(os.path.join(member, "package.json"), "{\"scripts\": {\"test\": \"x\"}}\n")
        subprocess.run(["git", "add", "."], cwd=root, check=True, capture_output=True)
        subprocess.run(["git", "commit", "-m", "init", "-q"], cwd=root, check=True, capture_output=True)

        along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")
        res = subprocess.run(
            [sys.executable, along_exec, "test"],
            cwd=member,
            env=hermetic.isolated_home_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn("is a member of the workspace at", res.stdout)
        status = subprocess.run(
            ["git", "status", "--porcelain", "--", "packages/a"],
            cwd=root,
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(status.stdout.strip(), "")
        self.assertFalse(os.path.exists(os.path.join(member, ".along", "scripts", "test.py")))
        self.assertFalse(os.path.exists(os.path.join(member, "pnpm-lock.yaml")))
        self.assertFalse(os.path.exists(os.path.join(member, "node_modules")))


class TestDocEditsAndTestBeforeStop(unittest.TestCase):
    """REQ-4."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.tmp = tempfile.mkdtemp(prefix="along-doc-edits-")
        os.makedirs(os.path.join(self.tmp, ".along", "scripts"))

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _edit(self, rel: str) -> None:
        predicates.record_tool_activity(HookEvent(
            event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(self.tmp, rel), "CodeContent": "x\n"},
            workspace_root=self.tmp), repo_root=self.tmp)

    def _stop(self, **options):
        return predicates.check_test_before_stop(
            HookEvent(event_type=HookEventType.STOP, workspace_root=self.tmp), repo_root=self.tmp,
            options={"enforce_unbound": True, **options})

    def _run_test(self, mode: str = "full") -> None:
        # A run is known from its record, never from a command line [debt--gates-drop-command-parsing].
        testruns.record_run(self.tmp, True, None, "test.py", mode=mode, started=_after_last_edit(self.tmp))

    def test_classification(self):
        for rel in ("README.md", "docs/topic--x.md", "pkg/docs/diagram.svg", "CHANGELOG.md"):
            self.assertTrue(predicates.is_doc_edit(rel), rel)
            self.assertFalse(predicates.is_source_edit(rel), rel)
        for rel in ("src/app.py", ".along/ISSUES/feat--x.md", ".along/scripts/test.py"):
            self.assertFalse(predicates.is_doc_edit(rel), rel)

    def test_doc_edit_needs_no_test_run_unless_count_docs(self):
        self._edit("docs/topic--x.md")
        self.assertIsNone(self._stop())
        self.assertIn("test-before-stop", self._stop(count_docs=True))
        self._edit("src/app.py")
        self.assertIn("test-before-stop", self._stop())

    def test_doc_only_edit_satisfied_by_doc_scoped_test(self):
        self._edit("docs/topic--x.md")
        self.assertIn("test-before-stop", self._stop(count_docs=True, doc_tests=["test_doc.py"]))
        self._run_test("doc")
        self.assertIsNone(self._stop(count_docs=True, doc_tests=["test_doc.py"]))

    def test_doc_scoped_test_does_not_satisfy_source_edit(self):
        self._edit("src/app.py")
        self._run_test("doc")
        err = self._stop(count_docs=True, doc_tests=["test_doc.py"])
        self.assertIsNotNone(err)
        self.assertIn("No test run is recorded after the last edit", err or "")
        self._run_test()
        self.assertIsNone(self._stop(count_docs=True, doc_tests=["test_doc.py"]))


class TestTreeHashReuse(unittest.TestCase):
    """[feat--test-gate-cost-reduction] REQ-1: tree-hash green run reuse in test_before_stop."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.tmp = tempfile.mkdtemp(prefix="along-tree-reuse-")
        subprocess.run(["git", "init", "-q"], cwd=self.tmp, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=self.tmp, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=self.tmp, check=True)
        os.makedirs(os.path.join(self.tmp, ".along", "scripts"))
        with open(os.path.join(self.tmp, ".along", "scripts", "test.py"), "w", encoding="utf-8") as f:
            f.write("# hook\n")
        os.makedirs(os.path.join(self.tmp, "src"))
        with open(os.path.join(self.tmp, "src", "app.py"), "w", encoding="utf-8") as f:
            f.write("v1\n")
        subprocess.run(["git", "add", "."], cwd=self.tmp, check=True)
        subprocess.run(["git", "commit", "-m", "init", "-q"], cwd=self.tmp, check=True)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _edit(self, rel: str, content: str = "x\n") -> None:
        full = os.path.join(self.tmp, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(content)
        predicates.record_tool_activity(HookEvent(
            event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
            tool_args={"TargetFile": full, "CodeContent": content},
            workspace_root=self.tmp), repo_root=self.tmp)

    def _stop(self, **options):
        return predicates.check_test_before_stop(
            HookEvent(event_type=HookEventType.STOP, workspace_root=self.tmp), repo_root=self.tmp,
            options={"enforce_unbound": True, **options})

    def test_tree_hash_green_run_reused_and_reverted_edit(self):
        tree = testruns.tree_hash(self.tmp)
        self.assertIsNotNone(tree)
        testruns.record_run(self.tmp, True, tree, "test")

        self._edit("src/app.py", "v2\n")
        self.assertIn("test-before-stop", self._stop())

        self._edit("src/app.py", "v1\n")
        self.assertIsNone(self._stop())

        self._edit("src/app.py", "v3\n")
        self.assertIn("test-before-stop", self._stop())

    def test_test_inert_edits_do_not_arm_test_before_stop(self):
        tree = testruns.tree_hash(self.tmp)
        testruns.record_run(self.tmp, True, tree, "test")

        self._edit(".vscode/settings.json", "{\"foo\": 1}\n")
        self.assertIsNone(self._stop())

        self._edit(".claude/settings.local.json", "{\"bar\": 2}\n")
        self.assertIsNone(self._stop())

        # package.json is NOT test-inert
        self._edit("package.json", "{\"name\": \"pkg\"}\n")
        msg = self._stop()
        self.assertIsNotNone(msg)
        self.assertIn("test-before-stop", msg)

    def test_ignore_paths_in_gates_yaml_does_not_arm_gate(self):
        tree = testruns.tree_hash(self.tmp)
        testruns.record_run(self.tmp, True, tree, "test")

        os.makedirs(os.path.join(self.tmp, ".along", "rules"), exist_ok=True)
        textio.write_text(
            os.path.join(self.tmp, ".along", "rules", "gates.yaml"),
            "gates:\n  - id: test_before_stop\n    ignore_paths:\n      - \"custom_inert/**\"\n"
        )
        self._edit("custom_inert/foo.txt", "hello\n")
        self.assertIsNone(self._stop())

    def test_stop_message_names_modified_files(self):
        tree = testruns.tree_hash(self.tmp)
        testruns.record_run(self.tmp, True, tree, "test")

        self._edit("src/app.py", "v2\n")
        msg = self._stop()
        self.assertIn("No test run is recorded after the last edit (src/app.py)", msg)

        # Edit 5 more files so total is 6 (>5)
        for i in range(1, 6):
            self._edit(f"src/mod_{i}.py", "code\n")
        msg = self._stop()
        self.assertIn("+1 more", msg)

    def test_test_run_clears_edited_files(self):
        self._edit("src/app.py", "v2\n")
        trace = predicates.load_activity_trace(self.tmp, None)
        self.assertIn("src/app.py", trace.get("edited_files", []))

        testruns.record_run(self.tmp, True, None, "test.py", mode="full", started=_after_last_edit(self.tmp))
        self.assertIsNone(self._stop())

        trace = predicates.load_activity_trace(self.tmp, None)
        self.assertEqual(trace.get("edited_files"), [])

    def test_run_lifecycle_command_prints_baseline_on_failure(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = lifecycle.run_lifecycle_command(
                "test",
                [sys.executable, "-c", "import sys; sys.exit(1)"],
                self.tmp,
                "raw"
            )
        self.assertEqual(code, 1)
        self.assertIn("[Baseline]", stderr.getvalue())

    def test_scoped_run_under_full_policy_leaves_stop_gate_armed(self):
        tree = testruns.tree_hash(self.tmp)
        testruns.record_run(self.tmp, True, tree, "test")

        self._edit("src/app.py", "v2\n")
        testruns.record_run(self.tmp, True, None, "along test", mode="scoped", scope="api",
                            started=_after_last_edit(self.tmp))

        msg = self._stop()
        self.assertIsNotNone(msg)
        self.assertIn("test-before-stop", msg)
        self.assertIn("last run after it was scoped (api)", msg.lower())
        self.assertIn("approved policy needs full", msg.lower())

    def test_tree_hash_reuse_respects_run_coverage(self):
        tree = testruns.tree_hash(self.tmp)
        testruns.record_run(self.tmp, True, tree, "test", mode="scoped", scope="api")

        self._edit("src/app.py", "v2\n")
        self._edit("src/app.py", "v1\n")
        self.assertEqual(testruns.tree_hash(self.tmp), tree)

        msg = self._stop()
        self.assertIsNotNone(msg)
        self.assertIn("test-before-stop", msg)

        testruns.record_run(self.tmp, True, tree, "test", mode="full")
        self.assertIsNone(self._stop())



class TestWorktreeAffectedFiles(unittest.TestCase):
    """[bug--worktree-lifecycle-context-gaps] REQ-1: worktree-relative affected files."""

    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.primary = hermetic.make_repo_fixture(prefix="along-wt-aff-", test=self)
        self.slug = "wt-affected"
        textio.write_text(os.path.join(self.primary, ".gitignore"), ".along-worktree.json\n.along/worktrees/\n")
        proc.git(["init", "-q"], cwd=self.primary)
        proc.git(["config", "user.name", "Test"], cwd=self.primary)
        proc.git(["config", "user.email", "test@example.com"], cwd=self.primary)
        proc.git(["config", "commit.gpgSign", "false"], cwd=self.primary)
        proc.git(["add", "."], cwd=self.primary)
        proc.git(["commit", "-m", "init", "-q"], cwd=self.primary)
        self.wt = worktree.create_worktree(self.primary, self.slug).path
        self.addCleanup(self._cleanup_worktree)

    def _cleanup_worktree(self):
        try:
            os.chdir(REPO_ROOT)
        except OSError:
            pass
        worktree.unlink_environment(self.wt)

    def _prepare_edits(self):
        textio.write_text(os.path.join(self.primary, "README.md"), "# dirty primary\n")
        textio.write_text(os.path.join(self.wt, "src", "a.py"), "a = 1\n")
        textio.write_text(os.path.join(self.wt, "src", "b.py"), "b = 2\n")

    def test_affected_files_uses_worktree_tree_and_relative_paths(self):
        self._prepare_edits()
        attr = {f".along/worktrees/{self.slug}/src/a.py": {}, "README.md": {}}
        with mock.patch.object(session, "attributed_files", return_value=attr):
            result = lifecycle.affected_files(self.wt, self.primary, self.slug)
        self.assertEqual(result, ["src/a.py", "src/b.py"])

    def test_affected_files_primary_session_unchanged(self):
        self._prepare_edits()
        attr = {f".along/worktrees/{self.slug}/src/a.py": {}}
        with mock.patch.object(session, "attributed_files", return_value=attr):
            result = lifecycle.affected_files(self.primary, self.primary, self.slug)
        expected = sorted(set(attr.keys()) | set(repo.working_tree_changes(self.primary) or []))
        self.assertEqual(result, expected)

    def test_run_lifecycle_command_writes_worktree_relative_list(self):
        self._prepare_edits()
        helper_dir = hermetic.temp_dir(self, "wt-hook")
        captured = os.path.join(helper_dir, "captured.txt")
        hook = os.path.join(helper_dir, "hook.py")
        textio.write_text(
            hook,
            "import os, shutil\n"
            f"shutil.copyfile(os.environ['ALONG_ATTRIBUTED_FILES'], {captured!r})\n"
            "print('Ran 1 test in 0.001s')\n"
            "print('OK')\n",
        )
        attr = {f".along/worktrees/{self.slug}/src/a.py": {}, "README.md": {}}
        with mock.patch.object(session, "current_session_key", return_value="test-key"), \
                mock.patch.object(session, "resolve_bound", return_value=(self.primary, self.slug)), \
                mock.patch.object(session, "attributed_files", return_value=attr), \
                contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = lifecycle.run_lifecycle_command(
                "test", [sys.executable, hook], self.wt, "passthrough", test_mode="affected"
            )
        self.assertEqual(code, 0)
        self.assertEqual(textio.read_text(captured).splitlines(), ["src/a.py", "src/b.py"])


if __name__ == "__main__":
    unittest.main()
