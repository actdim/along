#!/usr/bin/env python3
"""
tests/test_lifecycle_wrap.py - Hermetic tests for transactional along wrap engine.

Covers feat--executable-along-wrap-engine:
- REQ-1: lifecycle.execute_wrap() implementation
- REQ-2: Registration in TOOL_MAPPINGS and CLI router
- REQ-3: Byte-exact rollback on failure via alongkit.transaction.FileTransaction
- REQ-4: Documentation in skills/along-wrap/SKILL.md
- REQ-5: Behavioral test suite verifying issue relocation, front-matter updates,
  board syncing, session blackboard purge, and rollback on failure
"""

from __future__ import annotations

import os
import sys

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import glob
import io
import json
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import entities, frontmatter, gates, lifecycle, proc, repo, session, textio
import hermetic


class TestLifecycleWrap(unittest.TestCase):

    def setUp(self):
        self.root = hermetic.make_repo_fixture(test=self)
        # Initialize session blackboard for sample task
        session.init_session(
            self.root,
            "fixture-sample-task",
            title="Fixture Task",
            total_steps=2,
            step_titles=["Step 1", "Step 2"],
        )
        # Wrap refuses a scaffold-only plan [bug--session-records-not-captured] REQ-5.
        session.record_plan(self.root, "fixture-sample-task", "1. Fixture plan.", "test")
        session.update_state(self.root, "fixture-sample-task", plan_approved=True)
        self.assertTrue(
            os.path.isdir(session.get_session_dir(self.root, "fixture-sample-task"))
        )

    def test_01_wrap_success(self):
        """Standard wrap: updates frontmatter, moves to done/, recompiles board, purges scratch."""
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        board_file = os.path.join(self.root, ".along", "ISSUES.md")

        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="done",
            no_verify=True,
        )
        self.assertEqual(code, 0)

        # File moved to done/
        self.assertFalse(os.path.isfile(src_issue))
        self.assertTrue(os.path.isfile(dest_issue))

        # Front-matter updated
        content = textio.read_text(dest_issue)
        fm, _ = frontmatter.parse(content)
        self.assertEqual(fm["status"], "done")
        self.assertEqual(fm["completed"], entities.today_iso())
        self.assertEqual(fm["updated"], entities.today_iso())

        # Board updated
        board = textio.read_text(board_file)
        self.assertIn("ISSUES/done/task--fixture-sample-task.md", board)
        self.assertIn("- [x] `(task)` [fixture-sample-task]", board)

        # Session blackboard purged
        self.assertFalse(
            os.path.isdir(session.get_session_dir(self.root, "fixture-sample-task"))
        )

    def test_01b_wrap_preserves_edited_research_in_session_log(self):
        sdir = session.get_session_dir(self.root, "fixture-sample-task")
        research_file = os.path.join(sdir, "research.md")
        textio.write_text(research_file, "# Research & Findings: fixture-sample-task\n\n## Custom Research\n- discovered critical behavior\n")
        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="done",
            no_verify=True,
        )
        self.assertEqual(code, 0)
        today = entities.today_iso()
        year = today.split("-")[0]
        sess_file = os.path.join(self.root, ".along", "SESSIONS", year, f"{today}--fixture-sample-task.md")
        self.assertTrue(os.path.isfile(sess_file))
        log = textio.read_text(sess_file)
        self.assertIn("### Research", log)
        self.assertIn("discovered critical behavior", log)

    def test_01c_wrap_aborts_on_unknown_non_scaffold_file(self):
        sdir = session.get_session_dir(self.root, "fixture-sample-task")
        mystery_file = os.path.join(sdir, "mystery.txt")
        textio.write_text(mystery_file, "mystery data\n")
        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="done",
            no_verify=True,
        )
        self.assertEqual(code, 2)
        # Blackboard is not purged
        self.assertTrue(os.path.isdir(sdir))
        # Source issue is not moved
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        self.assertTrue(os.path.isfile(src_issue))

    def test_02_wrap_with_history_summary(self):
        """Providing --summary appends a formatted line to .along/HISTORY.md."""
        history_file = os.path.join(self.root, ".along", "HISTORY.md")
        textio.write_text(history_file, "# History\n\n_Log:_\n")

        # Create session file
        today = entities.today_iso()
        year = today.split("-")[0]
        sess_dir = os.path.join(self.root, ".along", "SESSIONS", year)
        os.makedirs(sess_dir, exist_ok=True)
        sess_file = os.path.join(sess_dir, f"{today}--fixture-sample-task.md")
        textio.write_text(sess_file, "# Session log\n")

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            summary="Completed fixture work cleanly",
            no_verify=True,
            agent="test-agent",
        )
        self.assertEqual(code, 0)

        hist = textio.read_text(history_file)
        expected_line = (
            f"{today} - fixture-sample-task - task - task--fixture-sample-task - test-agent - Completed fixture work cleanly - "
            f"[Session Log](./SESSIONS/{year}/{today}--fixture-sample-task.md)"
        )
        self.assertIn(expected_line, hist)

    def test_02b_wrap_without_summary_uses_issue_title_and_is_idempotent(self):
        """Wrap without --summary derives HISTORY entry from issue title and is idempotent."""
        history_file = os.path.join(self.root, ".along", "HISTORY.md")
        textio.write_text(history_file, "# History\n\n_Log:_\n")

        # First wrap without --summary
        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            summary=None,
            no_verify=True,
            agent="test-agent",
        )
        self.assertEqual(code, 0)

        hist = textio.read_text(history_file)
        lines = [l for l in hist.splitlines() if "fixture-sample-task" in l]
        self.assertEqual(len(lines), 1)
        self.assertIn("fixture-sample-task", lines[0])
        self.assertIn("test-agent", lines[0])

        # Second wrap/append attempt on same slug should be idempotent (no duplicate line)
        code2 = lifecycle.append_history_entry(
            self.root,
            "fixture-sample-task",
            summary=None,
            agent="test-agent",
            is_wrap=True,
        )
        self.assertEqual(code2, 0)
        hist2 = textio.read_text(history_file)
        lines2 = [l for l in hist2.splitlines() if "fixture-sample-task" in l]
        self.assertEqual(len(lines2), 1)

    def test_02c_along_history_append_cli_and_state_gate(self):
        """along history append updates existing entries."""
        history_file = os.path.join(self.root, ".along", "HISTORY.md")
        textio.write_text(history_file, "# History\n\n_Log:_\n")

        # Append new entry
        code = lifecycle.append_history_entry(
            self.root,
            "fixture-sample-task",
            summary="Initial summary",
            agent="test-agent",
        )
        self.assertEqual(code, 0)
        hist = textio.read_text(history_file)
        self.assertIn("Initial summary", hist)

        # 3. Explicit append updates the existing line
        code2 = lifecycle.append_history_entry(
            self.root,
            "fixture-sample-task",
            summary="Updated custom summary",
            agent="test-agent",
        )
        self.assertEqual(code2, 0)
        hist2 = textio.read_text(history_file)
        lines = [l for l in hist2.splitlines() if "fixture-sample-task" in l]
        self.assertEqual(len(lines), 1)
        self.assertIn("Updated custom summary", lines[0])
        self.assertNotIn("Initial summary", hist2)

    def test_03_test_failure_halts_without_mutations(self):
        """When pre-flight tests fail, wrap halts immediately and mutates nothing."""
        scripts_dir = os.path.join(self.root, ".along", "scripts")
        os.makedirs(scripts_dir, exist_ok=True)
        test_script = os.path.join(scripts_dir, "test.py")
        textio.write_text(test_script, "import sys\nsys.exit(1)\n")

        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        orig_content = textio.read_text(src_issue)

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            no_verify=False,
        )
        self.assertEqual(code, 1)

        # Issue untouched
        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))
        self.assertEqual(textio.read_text(src_issue), orig_content)

        # Session blackboard still intact
        self.assertTrue(
            os.path.isdir(session.get_session_dir(self.root, "fixture-sample-task"))
        )

    def _record_edit(self, rel):
        diag = os.path.join(self.root, ".along", "diagnostics", "activity")
        os.makedirs(diag, exist_ok=True)
        textio.write_text(os.path.join(diag, "fixture-session.json"),
                          '{"edited_files": ["%s"]}\n' % rel)

    def test_04_zero_byte_working_tree_audit_aborts(self):
        """An empty file an agent session edited causes wrap to abort."""
        corrupt_file = os.path.join(self.root, "corrupt.py")
        textio.write_text(corrupt_file, "")  # 0 bytes
        self._record_edit("corrupt.py")

        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            no_verify=True,
        )
        self.assertEqual(code, 1)
        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))

    def test_04b_unrelated_empty_file_only_warns(self):
        """[bug--wrap-zero-byte-audit-unscoped]: an empty file no session edited does not block."""
        placeholder = os.path.join(self.root, "packages", "other", "README.md")
        os.makedirs(os.path.dirname(placeholder), exist_ok=True)
        textio.write_text(placeholder, "")
        blocking, warnings = gates.zero_byte_working_tree_audit(self.root)
        self.assertEqual(blocking, [])
        self.assertIn("packages/other/README.md", warnings)
        code = lifecycle.execute_wrap(self.root, "fixture-sample-task", no_verify=True)
        self.assertEqual(code, 0)

    def test_04c_truncated_tracked_file_blocks(self):
        """A tracked file that was non-empty at HEAD and is now empty blocks."""
        git_root = tempfile.mkdtemp(prefix="along-zero-byte-")
        try:
            run = lambda *a: subprocess.run(["git", *a], cwd=git_root, check=True,
                                            capture_output=True, text=True)
            run("init", "-q")
            run("config", "user.email", "t@example.com")
            run("config", "user.name", "t")
            os.makedirs(os.path.join(git_root, ".along"))
            textio.write_text(os.path.join(git_root, "module.py"), "x = 1\n")
            textio.write_text(os.path.join(git_root, "untouched.py"), "y = 2\n")
            run("add", "-A")
            run("commit", "-q", "--no-verify", "-m", "fixture")
            textio.write_text(os.path.join(git_root, "module.py"), "")
            textio.write_text(os.path.join(git_root, "placeholder.md"), "")
            blocking, warnings = gates.zero_byte_working_tree_audit(git_root)
            self.assertEqual(blocking, ["module.py"])
            self.assertEqual(warnings, ["placeholder.md"])
        finally:
            shutil.rmtree(git_root, ignore_errors=True)

    def test_05_dry_run_mutates_nothing(self):
        """Dry-run reports plan without modifying files on disk."""
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        orig_content = textio.read_text(src_issue)

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            dry_run=True,
            no_verify=True,
        )
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))
        self.assertEqual(textio.read_text(src_issue), orig_content)
        self.assertTrue(
            os.path.isdir(session.get_session_dir(self.root, "fixture-sample-task"))
        )

    def test_06_custom_status_superseded(self):
        """--status superseded sets terminal superseded status and ~ box in ISSUES.md."""
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        board_file = os.path.join(self.root, ".along", "ISSUES.md")

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="superseded",
            no_verify=True,
        )
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(dest_issue))

        content = textio.read_text(dest_issue)
        fm, _ = frontmatter.parse(content)
        self.assertEqual(fm["status"], "superseded")

        board = textio.read_text(board_file)
        self.assertIn("- [~] `(task)` [fixture-sample-task]", board)

    def test_07_transactional_rollback_on_sync_failure(self):
        """If an error occurs midway through wrap, FileTransaction restores initial state."""
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        orig_content = textio.read_text(src_issue)

        # Mock compile_issues_board to fail midway
        with patch("alongkit.entities.compile_issues_board", side_effect=RuntimeError("simulated board crash")):
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                no_verify=True,
            )
            self.assertEqual(code, 1)

        # Everything must be restored byte-for-byte
        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))
        self.assertEqual(textio.read_text(src_issue), orig_content)

    def _tree_snapshot(self):
        snap = {}
        for base, _dirs, files in os.walk(self.root):
            for name in files:
                path = os.path.join(base, name)
                with open(path, "rb") as handle:
                    snap[os.path.relpath(path, self.root)] = handle.read()
        return snap

    def _add_dangling_issue(self):
        textio.write_text(os.path.join(self.root, ".along", "ISSUES", "bug--broken-ref.md"),
                          "---\nprotocol: along\nslug: broken-ref\ntype: bug\nstatus: open\npriority: low\n"
                          "created: 2026-10-11\nupdated: 2026-10-11\nparent: task--nowhere\n---\n\n# broken\n")

    def test_07b_graph_failure_changes_nothing_on_disk(self):
        """[bug--wrap-not-transactional]: checks run before any write."""
        self._add_dangling_issue()
        before = self._tree_snapshot()
        with patch.dict(os.environ, {"ALONG_HOOK_MODE": "enforce"}):
            code = lifecycle.execute_wrap(self.root, "fixture-sample-task", no_verify=True, decisions=[])
        self.assertEqual(code, 1)
        self.assertEqual(self._tree_snapshot(), before)

    def test_07c_force_reason_passes_the_graph_gate_and_is_logged(self):
        self._add_dangling_issue()
        with patch.dict(os.environ, {"ALONG_HOOK_MODE": "enforce"}):
            code = lifecycle.execute_wrap(self.root, "fixture-sample-task", no_verify=True, decisions=[],
                                          force_reason="umbrella lives in another repo")
        self.assertEqual(code, 0)
        today = entities.today_iso()
        log = textio.read_text(os.path.join(self.root, ".along", "SESSIONS", today[:4],
                                            f"{today}--fixture-sample-task.md"))
        self.assertIn("entity-reference-integrity", log)
        self.assertIn("umbrella lives in another repo", log)

    def test_08_cli_router_invocation(self):
        """along_exec.py wrap dispatches cleanly via TOOL_MAPPINGS to along_wrap.py."""
        along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")

        res = proc.run_python(
            [along_exec, "wrap", "fixture-sample-task", "-n", "--reason", "fixture", "--no-decisions"],
            cwd=self.root,
        )
        self.assertTrue(res.ok, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertTrue(os.path.isfile(dest_issue))

    def test_09_session_wrap_subcommand_invocation(self):
        """along_exec.py session wrap dispatches cleanly."""
        along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")

        res = proc.run_python(
            [along_exec, "session", "wrap", "fixture-sample-task", "-n", "--reason", "fixture", "--no-decisions"],
            cwd=self.root,
        )
        self.assertTrue(res.ok, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertTrue(os.path.isfile(dest_issue))

    def test_10_short_flag_status_and_summary_parity(self):
        """Verify that -s sets status and -m sets summary in along_wrap.py."""
        along_wrap = os.path.join(SCRIPTS_DIR, "along_wrap.py")
        history_file = os.path.join(self.root, ".along", "HISTORY.md")
        textio.write_text(history_file, "# History\n\n_Log:_\n")

        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        res = proc.run_python(
            [along_wrap, "fixture-sample-task", "-s", "superseded", "-m", "Direct wrap summary", "-n", "--reason", "fixture", "--no-decisions"],
            cwd=self.root,
        )
        self.assertTrue(res.ok, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertTrue(os.path.isfile(dest_issue))
        fm, _ = frontmatter.parse(textio.read_text(dest_issue))
        self.assertEqual(fm["status"], "superseded")
        history = textio.read_text(history_file)
        self.assertIn("Direct wrap summary", history)

    def test_11_session_wrap_short_flag_parity(self):
        """Verify that along session wrap uses -s for status and -m for summary."""
        along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")
        history_file = os.path.join(self.root, ".along", "HISTORY.md")
        textio.write_text(history_file, "# History\n\n_Log:_\n")

        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        res = proc.run_python(
            [along_exec, "session", "wrap", "fixture-sample-task", "-s", "cancelled", "-m", "Cancelled summary", "-n",
             "--reason", "fixture", "--no-decisions"],
            cwd=self.root,
        )
        self.assertTrue(res.ok, f"STDOUT: {res.stdout}\nSTDERR: {res.stderr}")
        self.assertTrue(os.path.isfile(dest_issue))
        fm, _ = frontmatter.parse(textio.read_text(dest_issue))
        self.assertEqual(fm["status"], "cancelled")
        history = textio.read_text(history_file)
        self.assertIn("Cancelled summary", history)

    def test_13_wrap_writes_session_log_from_blackboard(self):
        """[feat--wrap-session-log-from-blackboard] REQ-1, REQ-2."""
        sdir = session.get_session_dir(self.root, "fixture-sample-task")
        textio.write_text(os.path.join(sdir, "plan.md"), "# Living Plan\n\n- [x] Step 1: do it\n")
        session.append_trace(self.root, "fixture-sample-task", "Implementer finished step 1")
        code = lifecycle.execute_wrap(self.root, "fixture-sample-task", status="done", no_verify=True,
                                      summary="Wrapped fixture", decisions=[])
        self.assertEqual(code, 0)
        today = entities.today_iso()
        log = os.path.join(self.root, ".along", "SESSIONS", today[:4], f"{today}--fixture-sample-task.md")
        content = textio.read_text(log)
        fm, _ = frontmatter.parse(content)
        self.assertEqual(fm["issues_completed"], ["task--fixture-sample-task"])
        self.assertEqual(fm["decisions"], [])
        self.assertIn("## Blackboard Record", content)
        self.assertIn("Implementer finished step 1", content)
        # The plan is not copied into the log [debt--entity-model-slimming].
        self.assertNotIn("Living Plan", content)
        self.assertNotIn("### Plan", content)
        self.assertIn("no architectural decisions", content)
        self.assertFalse(os.path.isdir(sdir))

    def test_14_role_based_open_steps_block_wrap(self):
        """[feat--along-team-step-enforcement] REQ-2."""
        session.init_session(self.root, "fixture-sample-task", execution_mode="role-based")
        code = lifecycle.execute_wrap(self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[])
        self.assertEqual(code, 2)
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")))
        code = lifecycle.execute_wrap(self.root, "fixture-sample-task", status="done", no_verify=True,
                                      decisions=[], force_reason="user stopped the loop")
        self.assertEqual(code, 0)
        today = entities.today_iso()
        log = os.path.join(self.root, ".along", "SESSIONS", today[:4], f"{today}--fixture-sample-task.md")
        self.assertIn("user stopped the loop", textio.read_text(log))

    def test_15_cli_requires_decisions_answer(self):
        along_wrap = os.path.join(SCRIPTS_DIR, "along_wrap.py")
        res = proc.run_python([along_wrap, "fixture-sample-task", "-n"], cwd=self.root)
        self.assertFalse(res.ok)
        self.assertIn("--no-decisions", res.stderr)

    def test_12_invalid_status_flag_rejected(self):
        """Invalid status via -s must exit non-zero and reject wrap."""
        along_wrap = os.path.join(SCRIPTS_DIR, "along_wrap.py")
        res = proc.run_python(
            [along_wrap, "fixture-sample-task", "-s", "invalid_status", "-n"],
            cwd=self.root,
        )
        self.assertFalse(res.ok)
        self.assertIn("invalid choice", res.stderr.lower())

    def test_16_wrap_warns_on_uncommitted_attributed_files(self):
        """[bug--wrapped-work-left-uncommitted] REQ-1: wrap warns if attributed files remain uncommitted."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/module.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "module.py"), "print('hello')\n")

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
                no_commit=True,
            )
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("[Warning] Issue 'fixture-sample-task' wrapped with uncommitted attributed files:", out)
        self.assertIn("src/module.py", out)
        self.assertIn("along commit -i fixture-sample-task --paths", out)

    def test_16b_wrap_auto_commits_by_default(self):
        """[feat--atomic-wrap-commit-and-start-guard] REQ-1: wrap auto-commits by default."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/module.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "module.py"), "print('auto commit')\n")

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
            )
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Automatically committed", out)
        # Check that git status is clean for src/module.py
        status = proc.run_capture(["git", "status", "--porcelain", "src/module.py"], cwd=self.root)
        self.assertEqual(status.stdout.strip(), "")

    def _git_fixture_with_issue_plan(self):
        """Git fixture whose issue keeps a committed plan in its folder (ISSUES/<key>/plan.md)."""
        for cmd in (["git", "init", "-q"], ["git", "config", "user.email", "t@example.com"],
                    ["git", "config", "user.name", "T"], ["git", "add", "-A"],
                    ["git", "commit", "-q", "-m", "init"]):
            proc.run_capture(cmd, cwd=self.root)
        plan = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task", "plan.md")
        self.assertTrue(os.path.isfile(plan))
        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/module.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "module.py"), "print('plan')\n")

    def test_16c_wrap_auto_commit_includes_the_moved_issue_folder(self):
        """[bug--wrap-misses-moved-issue-folder] REQ-1: the plan moved to done/ is committed too."""
        self._git_fixture_with_issue_plan()
        with patch("sys.stdout", new_callable=io.StringIO):
            code = lifecycle.execute_wrap(self.root, "fixture-sample-task", status="done",
                                          no_verify=True, decisions=[])
        self.assertEqual(code, 0)
        status = proc.run_capture(["git", "status", "--porcelain", "-uall", ".along/ISSUES"], cwd=self.root)
        self.assertEqual(status.stdout.strip(), "", "the moved issue folder must not be left behind")
        tracked = proc.run_capture(["git", "ls-files", ".along/ISSUES/done/task--fixture-sample-task/plan.md"],
                                   cwd=self.root)
        self.assertEqual(tracked.stdout.strip(), ".along/ISSUES/done/task--fixture-sample-task/plan.md")

    def test_16d_wrap_warning_lists_the_moved_issue_folder(self):
        """[bug--wrap-misses-moved-issue-folder] REQ-2: the no-commit warning names the moved plan."""
        self._git_fixture_with_issue_plan()
        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(self.root, "fixture-sample-task", status="done",
                                          no_verify=True, decisions=[], no_commit=True)
            out = mock_stdout.getvalue()
        self.assertEqual(code, 0)
        self.assertIn(".along/ISSUES/done/task--fixture-sample-task/plan.md", out)

    def test_17_wrap_docs_only_with_session_ledger_skips_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-1: docs-only changes in session ledger skip wrap test gate."""
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "docs/topic--architecture.md")

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Only documentation / Along state changes: tests skipped.", out)

    def test_18_wrap_docs_only_with_working_tree_changes_skips_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-1: docs-only working tree changes skip wrap test gate when no ledger."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        textio.write_text(os.path.join(self.root, "docs", "topic--architecture.md"),
                          "Updated doc content.\n")

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("Only documentation / Along state changes: tests skipped.", out)

    def test_19_wrap_with_source_change_runs_and_fails_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-1: source changes still run and fail on test gate."""
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/index.ts")

        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            err = mock_stderr.getvalue()

        self.assertEqual(code, 1)
        self.assertIn("misconfigured", err.lower())

    def test_20_wrap_with_unknown_changes_keeps_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-3: unknown changes keep the test gate."""
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        # Not a git repo and no ledger events
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            err = mock_stderr.getvalue()

        self.assertEqual(code, 1)
        self.assertIn("misconfigured", err.lower())

    def test_21_wrap_nested_along_skips_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-2: nested .along skips test gate."""
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit",
                             "packages/webmold/.along/ISSUES.md")
        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            out = mock_stdout.getvalue()
        self.assertEqual(code, 0)
        self.assertIn("Only documentation / Along state changes: tests skipped.", out)

    def test_22_wrap_nested_along_scripts_runs_and_fails_test_gate(self):
        """[bug--wrap-docs-only-test-skip] REQ-2: nested .along/scripts/ is not state and runs test gate."""
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"),
                          "version: 1\nverify:\n  tests: required\n")
        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit",
                             "packages/webmold/.along/scripts/test.py")
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            err = mock_stderr.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("misconfigured", err.lower())

    def test_23_wrap_aborts_on_uncompleted_issue_checklist(self):
        """Wrap aborts if issue body contains uncompleted checklist items (- [ ])."""
        issue_path = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        content = textio.read_text(issue_path)
        content += "\n## Acceptance Criteria\n- [ ] Task requirement 1\n- [x] Task requirement 2\n"
        textio.write_text(issue_path, content)

        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
            )
            err = mock_stderr.getvalue()
        self.assertEqual(code, 2)
        self.assertIn("uncompleted checklist item", err)
        self.assertIn("- [ ] Task requirement 1", err)

        # Passes with --force-reason
        code_forced = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="done",
            no_verify=True,
            decisions=[],
            force_reason="Force past unfinished checklist items",
        )
        self.assertEqual(code_forced, 0)

    def test_24_wrap_aborts_on_uncompleted_plan_checklist(self):
        """Wrap aborts if session living plan contains uncompleted checklist items (- [ ])."""
        session.record_plan(
            self.root,
            "fixture-sample-task",
            "# Plan\n- [ ] Step A\n- [x] Step B\n",
            "test",
        )
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
            )
            err = mock_stderr.getvalue()
        self.assertEqual(code, 2)
        self.assertIn("living plan for 'fixture-sample-task' has 1 uncompleted checklist item", err)

        # Passes with --force-reason
        code_forced = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="done",
            no_verify=True,
            decisions=[],
            force_reason="Force past unfinished plan items",
        )
        self.assertEqual(code_forced, 0)

    def test_24b_wrap_keep_open_allows_uncompleted_plan_checklist(self):
        """Partial --keep-open wrap succeeds with unchecked plan items and preserves plan/status."""
        session.record_plan(
            self.root,
            "fixture-sample-task",
            "# Plan\n- [ ] Step A\n- [x] Step B\n",
            "test",
        )
        issue_path = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        done_path = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        plan_path = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task", "plan.md")

        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            keep_open=True,
            no_verify=True,
            decisions=[],
        )
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(issue_path))
        self.assertFalse(os.path.exists(done_path))
        fm, _ = frontmatter.parse(textio.read_text(issue_path))
        self.assertEqual(fm["status"], "in-progress")
        self.assertIn("- [ ] Step A", textio.read_text(plan_path))
        self.assertIn("- [ ] Step A", session.read_plan(self.root, "fixture-sample-task"))

    def test_24c_wrap_cancelled_allows_uncompleted_plan_checklist_while_done_aborts(self):
        """Non-delivered status succeeds without --force-reason while done still rejects unchecked plan items."""
        session.record_plan(
            self.root,
            "fixture-sample-task",
            "# Plan\n- [ ] Step A\n- [x] Step B\n",
            "test",
        )
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code_done = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
            )
            err_done = mock_stderr.getvalue()
        self.assertEqual(code_done, 2)
        self.assertIn("living plan for 'fixture-sample-task' has 1 uncompleted checklist item", err_done)

        code_cancelled = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            status="cancelled",
            no_verify=True,
            decisions=[],
        )
        self.assertEqual(code_cancelled, 0)
        done_path = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        self.assertTrue(os.path.isfile(done_path))
        fm, _ = frontmatter.parse(textio.read_text(done_path))
        self.assertEqual(fm["status"], "cancelled")

    def test_25_wrap_passes_prune_intent_for_docs_issues(self):
        """Wrap forwards --prune-intent when closing issue with type: docs or tag cleanup."""
        issue_path = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        content = textio.read_text(issue_path)
        fm, body = frontmatter.parse(content)
        fm["type"] = "docs"
        fm["tags"] = ["cleanup"]
        textio.write_text(issue_path, frontmatter.render(fm, body))

        with patch("alongkit.proc.run_python") as mock_run_python:
            mock_res = unittest.mock.MagicMock()
            mock_res.ok = True
            mock_res.stdout = ""
            mock_res.stderr = ""
            mock_run_python.return_value = mock_res
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=True,
                decisions=[],
            )
            self.assertEqual(code, 0)
            calls = mock_run_python.call_args_list
            prune_calls = [c for c in calls if any("--prune-intent" in str(arg) for arg in c[0][0])]
            self.assertTrue(len(prune_calls) > 0)

    def test_26_wrap_test_run_dirties_tree_warns_and_avoids_bypass(self):
        """[feat--issue-test-scoping-policy] REQ-1: dirty test run prints hermeticity warning, no bypass."""
        scripts_dir = os.path.join(self.root, ".along", "scripts")
        os.makedirs(scripts_dir, exist_ok=True)
        test_script = os.path.join(scripts_dir, "test.py")
        textio.write_text(
            test_script,
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_pass(self):\n"
            "        with open('out.log', 'w') as f:\n"
            "            f.write('dirty')\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n",
        )
        # Sync KB so topic front-matter is already normalized and stable.
        kb_script = repo.resolve_tool_script("along_kb_sync.py", self.root)
        if kb_script:
            proc.run_python([kb_script, self.root], cwd=self.root)

        for cmd in (
            ["git", "init", "-q"],
            ["git", "config", "user.email", "t@example.com"],
            ["git", "config", "user.name", "T"],
            ["git", "add", "-A"],
            ["git", "commit", "-q", "-m", "init"],
        ):
            proc.run_capture(cmd, cwd=self.root)

        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/module.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "module.py"), "print('code')\n")

        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout, \
             patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            err = mock_stderr.getvalue()
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        self.assertIn("[Warning] Wrap Quality Gate: the test run changed the working tree (out.log)", err)
        self.assertIn("add them to .gitignore or ignore_paths", err)
        last_msg = proc.run_capture(["git", "log", "-1", "--pretty=%B"], cwd=self.root).stdout
        self.assertNotIn("Bypass:", last_msg)
        self.assertNotIn("bypass", last_msg.lower())

    def test_27_wrap_clean_test_run_reuses_green_run_in_pre_commit(self):
        """[feat--issue-test-scoping-policy] REQ-1: clean test run is reused by pre-commit gate."""
        scripts_dir = os.path.join(self.root, ".along", "scripts")
        os.makedirs(scripts_dir, exist_ok=True)
        test_script = os.path.join(scripts_dir, "test.py")
        textio.write_text(
            test_script,
            "import unittest\n"
            "class T(unittest.TestCase):\n"
            "    def test_pass(self):\n"
            "        pass\n"
            "if __name__ == '__main__':\n"
            "    unittest.main()\n",
        )
        # Sync KB so topic front-matter is already normalized and stable.
        kb_script = repo.resolve_tool_script("along_kb_sync.py", self.root)
        if kb_script:
            proc.run_python([kb_script, self.root], cwd=self.root)

        for cmd in (
            ["git", "init", "-q"],
            ["git", "config", "user.email", "t@example.com"],
            ["git", "config", "user.name", "T"],
            ["git", "add", "-A"],
            ["git", "commit", "-q", "-m", "init"],
        ):
            proc.run_capture(cmd, cwd=self.root)

        session.append_event(self.root, "fixture-sample-task", "sess-1", "edit", "src/module.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "module.py"), "print('code')\n")

        from alongkit import testruns
        with patch("sys.stdout", new_callable=io.StringIO) as mock_stdout:
            code = lifecycle.execute_wrap(
                self.root,
                "fixture-sample-task",
                status="done",
                no_verify=False,
                decisions=[],
            )
            out = mock_stdout.getvalue()

        self.assertEqual(code, 0)
        runs = testruns.load_runs(self.root)
        self.assertEqual(len(runs), 1)
        self.assertIn("Tests passed on this tree", out)

    def test_28_wrap_aborts_preflight_on_blackboard_and_plan_typography(self):
        """Pre-flight typography check rejects banned Unicode in research/plan/reviews/notes/summary."""
        em_dash = chr(0x2014)
        sdir = session.get_session_dir(self.root, "fixture-sample-task")
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        dest_issue = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        board_file = os.path.join(self.root, ".along", "ISSUES.md")
        history_file = os.path.join(self.root, ".along", "HISTORY.md")

        board_before = textio.read_text(board_file)
        history_before = textio.read_text(history_file) if os.path.isfile(history_file) else ""

        research_file = os.path.join(sdir, "research.md")
        textio.write_text(research_file, f"# Research\n- item {em_dash} detail\n")
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[],
            )
            err = mock_stderr.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("research.md", err)
        self.assertTrue(os.path.isfile(src_issue))
        self.assertFalse(os.path.isfile(dest_issue))
        self.assertTrue(os.path.isdir(sdir))
        self.assertEqual(textio.read_text(board_file), board_before)
        self.assertEqual(textio.read_text(history_file) if os.path.isfile(history_file) else "", history_before)

        # Clean research, dirty review & plan & summary individually.
        textio.write_text(research_file, "# Research\n- clean\n")
        rev_dir = os.path.join(sdir, "reviews")
        os.makedirs(rev_dir, exist_ok=True)
        rev_file = os.path.join(rev_dir, "step-1.md")
        textio.write_text(rev_file, f"# Review\nVerdict {em_dash} FAIL\n")
        code_rev = lifecycle.execute_wrap(
            self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[],
        )
        self.assertEqual(code_rev, 1)
        self.assertTrue(os.path.isdir(sdir))

        os.remove(rev_file)
        plan_file = session.plan_path(self.root, "fixture-sample-task")
        old_plan = textio.read_text(plan_file)
        textio.write_text(plan_file, f"# Plan\n1. Step {em_dash} one\n")
        code_plan = lifecycle.execute_wrap(
            self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[],
        )
        self.assertEqual(code_plan, 1)
        self.assertTrue(os.path.isfile(src_issue))

        textio.write_text(plan_file, old_plan)
        code_sum = lifecycle.execute_wrap(
            self.root, "fixture-sample-task", status="done", summary=f"bad {em_dash} sum", no_verify=True, decisions=[],
        )
        self.assertEqual(code_sum, 1)
        self.assertTrue(os.path.isfile(src_issue))

    def test_29_wrap_aborts_preflight_on_repo_typography_and_hides_ok_on_commit_fail(self):
        """Repo deliverable banned typography fails pre-flight; failed auto-commit does not print [OK]."""
        em_dash = chr(0x2014)
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        textio.write_text(os.path.join(self.root, "README.md"), "# Fixture\n")
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        bad_src = os.path.join(self.root, "src", "bad.py")
        os.makedirs(os.path.dirname(bad_src), exist_ok=True)
        textio.write_text(bad_src, f"# comment {em_dash} bad\n")

        sdir = session.get_session_dir(self.root, "fixture-sample-task")
        src_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        with patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root, "fixture-sample-task", status="done", no_verify=False, decisions=[],
            )
            err = mock_stderr.getvalue()
        self.assertEqual(code, 1)
        self.assertIn("banned typography", err)
        self.assertTrue(os.path.isfile(src_issue))
        self.assertTrue(os.path.isdir(sdir))

        # Now clean bad.py and simulate post-tx auto-commit failure: [OK] must not be printed.
        textio.write_text(bad_src, "# comment - clean\n")
        with patch.object(lifecycle, "_auto_commit_wrapped_work", return_value=2), \
             patch("sys.stdout", new_callable=io.StringIO) as mock_stdout, \
             patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code2 = lifecycle.execute_wrap(
                self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[],
            )
            out2 = mock_stdout.getvalue()
            err2 = mock_stderr.getvalue()
        self.assertEqual(code2, 2)
        self.assertNotIn("Successfully wrapped up", out2)
        self.assertIn("auto-commit failed", err2)

    def test_30_wrap_commit_and_next_hint_include_deliverables_and_exclude_unrelated_decision_index(self):
        """Failed wrap next: hint and wrap commit include session deliverables & exclude unrelated ADR index."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        textio.write_text(os.path.join(self.root, "README.md"), "# Fixture\n")
        os.makedirs(os.path.join(self.root, "docs", "decisions"), exist_ok=True)
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "INDEX.md"),
            "---\nprotocol: along\ntype: index\n---\n\n# Decisions Index\n",
        )
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        # Session-attributed deliverables + unrelated dirty docs/decisions/INDEX.md & unrelated uncommitted ADR.
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "deliv_a.py"), "a = 1\n")
        textio.write_text(os.path.join(self.root, "src", "deliv_b.py"), "b = 2\n")
        session.append_event(self.root, "fixture-sample-task", "antigravity--s1", "edit", "src/deliv_a.py")
        session.append_event(self.root, "fixture-sample-task", "antigravity--s1", "edit", "src/deliv_b.py")

        os.makedirs(os.path.join(self.root, ".along", "DECISIONS"), exist_ok=True)
        textio.write_text(
            os.path.join(self.root, ".along", "DECISIONS", "ADR-2026-11-28--unrelated.md"),
            "---\nprotocol: along\nid: ADR-2026-11-28--unrelated\nslug: unrelated\nstatus: accepted\n"
            "date: 2026-11-28\n---\n\n# Unrelated ADR\n",
        )
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "INDEX.md"),
            "---\nprotocol: along\ntype: index\n---\n\n# Decisions Index\n\n- [Unrelated](ADR-2026-11-28--unrelated.md)\n",
        )
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "ADR-2026-11-28--unrelated.md"),
            "# Unrelated ADR\n",
        )

        # Force along_commit.py to fail on this run and inspect the emitted `next:` hint.
        real_run_capture = proc.run_capture

        def fail_along_commit(cmd, **kwargs):
            if any("along_commit.py" in str(arg) for arg in cmd):
                return proc.Result(cmd=cmd, returncode=1, stdout="", stderr="simulated commit gate failure")
            return real_run_capture(cmd, **kwargs)

        with patch.object(proc, "run_capture", side_effect=fail_along_commit), \
             patch("sys.stderr", new_callable=io.StringIO) as mock_stderr:
            code = lifecycle.execute_wrap(
                self.root, "fixture-sample-task", status="done", no_verify=True, decisions=[],
            )
            err = mock_stderr.getvalue()

        self.assertEqual(code, 1)
        next_lines = [ln for ln in err.splitlines() if "next: along commit -i fixture-sample-task --paths " in ln]
        self.assertEqual(len(next_lines), 1, err)
        hint = next_lines[0]
        self.assertIn("src/deliv_a.py", hint)
        self.assertIn("src/deliv_b.py", hint)
        self.assertNotIn("docs/decisions/INDEX.md", hint)
        self.assertNotIn("ADR-2026-11-28--unrelated.md", hint)

    def test_31_subproject_wrap_resolves_workspace_relative_deliverables(self):
        """Subproject wrap resolves attributed paths via session.binding_root(repo_root)."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        sub_root = os.path.join(self.root, "packages", "subpkg")
        os.makedirs(os.path.join(sub_root, ".along", "ISSUES"), exist_ok=True)
        textio.write_text(
            os.path.join(sub_root, ".along", "ISSUES", "task--sub-task.md"),
            "---\nprotocol: along\nslug: sub-task\ntype: task\nstatus: in-progress\n---\n\n# Sub Task\n",
        )
        textio.write_text(os.path.join(sub_root, "src.py"), "x = 0\n")
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init subpkg"], cwd=self.root)

        session.init_session(sub_root, "sub-task", title="Sub Task")
        session.record_plan(sub_root, "sub-task", "1. Sub plan.", "test")
        session.update_state(sub_root, "sub-task", plan_approved=True)
        # Record path relative to workspace root (`binding_root` == self.root), as hooks do.
        textio.write_text(os.path.join(sub_root, "src.py"), "x = 1\n")
        session.append_event(sub_root, "sub-task", "antigravity--sub", "edit", "packages/subpkg/src.py")

        buf = io.StringIO()
        import contextlib
        with contextlib.redirect_stdout(buf):
            code = lifecycle._auto_commit_wrapped_work(
                sub_root, "sub-task", session.attributed_files(sub_root, "sub-task"), dry_run=True,
            )
        self.assertEqual(code, 0)
        self.assertIn("packages/subpkg/src.py", buf.getvalue())

    def test_32_wrap_with_decisions_commits_owned_adr_and_index(self):
        """Passing --decisions commits owned ADR export & docs/decisions/INDEX.md when links are safe."""
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        os.makedirs(os.path.join(self.root, "docs", "decisions"), exist_ok=True)
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "INDEX.md"),
            "---\nprotocol: along\ntype: index\n---\n\n# Decisions Index\n",
        )
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

        os.makedirs(os.path.join(self.root, ".along", "DECISIONS"), exist_ok=True)
        textio.write_text(
            os.path.join(self.root, ".along", "DECISIONS", "ADR-2026-11-28--owned.md"),
            "---\nprotocol: along\nid: ADR-2026-11-28--owned\nslug: owned\ntitle: Owned ADR\nstatus: accepted\n"
            "date: 2026-11-28\n---\n\n# Owned ADR\n",
        )
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "ADR-2026-11-28--owned.md"),
            "---\nprotocol: along\nid: ADR-2026-11-28--owned\nslug: owned\ntitle: Owned ADR\nstatus: accepted\n"
            "date: 2026-11-28\n---\n\n# Owned ADR\n",
        )
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "INDEX.md"),
            "---\nprotocol: along\ntype: index\n---\n\n# Decisions Index\n\n- [Owned](ADR-2026-11-28--owned.md)\n",
        )

        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = lifecycle._auto_commit_wrapped_work(
                self.root, "fixture-sample-task", {}, dry_run=True, decisions=["owned"],
            )
        self.assertEqual(code, 0)
        out = buf.getvalue()
        self.assertIn(".along/DECISIONS/ADR-2026-11-28--owned.md", out)
        self.assertIn("docs/decisions/ADR-2026-11-28--owned.md", out)
        self.assertIn("docs/decisions/INDEX.md", out)

        # If INDEX.md also links to an unrelated untracked ADR outside this commit, exclude INDEX.md only.
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "ADR-2026-11-28--dangling.md"),
            "# Dangling\n",
        )
        textio.write_text(
            os.path.join(self.root, "docs", "decisions", "INDEX.md"),
            "---\nprotocol: along\ntype: index\n---\n\n# Decisions Index\n\n"
            "- [Owned](ADR-2026-11-28--owned.md)\n- [Dangling](ADR-2026-11-28--dangling.md)\n",
        )
        buf2 = io.StringIO()
        with contextlib.redirect_stdout(buf2):
            code2 = lifecycle._auto_commit_wrapped_work(
                self.root, "fixture-sample-task", {}, dry_run=True, decisions=["owned"],
            )
        self.assertEqual(code2, 0)
        out2 = buf2.getvalue()
        self.assertIn("docs/decisions/ADR-2026-11-28--owned.md", out2)
        self.assertNotIn("     docs/decisions/INDEX.md", out2)


class TestWrapRequiresApprovedPlan(unittest.TestCase):
    """A delivered issue closes only on an approved plan [bug--wrap-ignores-plan-approval]."""

    SLUG = "fixture-sample-task"

    def setUp(self):
        self.root = hermetic.make_repo_fixture(test=self)
        session.init_session(self.root, self.SLUG, title="Fixture Task")
        session.record_plan(self.root, self.SLUG, "1. Fixture plan.", "test")

    def _wrap(self, **kwargs):
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            code = lifecycle.execute_wrap(self.root, self.SLUG, no_verify=True, decisions=[], **kwargs)
        return code, err.getvalue()

    def _done_issue(self):
        return os.path.join(self.root, ".along", "ISSUES", "done", f"task--{self.SLUG}.md")

    def test_unapproved_plan_refuses_wrap(self):
        code, err = self._wrap(status="done")
        self.assertEqual(code, 2)
        self.assertIn("is not approved", err)
        self.assertIn(f"along plan approve {self.SLUG}", err)
        self.assertFalse(os.path.isfile(self._done_issue()))

    def test_front_matter_alone_does_not_approve(self):
        session.set_plan_status(self.root, self.SLUG, "approved")
        code, err = self._wrap(status="done")
        self.assertEqual(code, 2)
        self.assertIn("is not approved", err)

    def test_force_reason_wraps_and_records_the_reason(self):
        code, _ = self._wrap(status="done", force_reason="user accepted the unapproved plan")
        self.assertEqual(code, 0)
        self.assertTrue(os.path.isfile(self._done_issue()))
        logs = glob.glob(os.path.join(self.root, ".along", "SESSIONS", "*", f"*--{self.SLUG}.md"))
        self.assertTrue(logs)
        text = textio.read_text(logs[0])
        self.assertIn("Wrapped with an unapproved plan", text)
        self.assertIn("user accepted the unapproved plan", text)

    def test_approved_plan_wraps(self):
        session.update_state(self.root, self.SLUG, plan_approved=True)
        code, _ = self._wrap(status="done")
        self.assertEqual(code, 0)

    def test_cancelled_does_not_need_approval(self):
        code, _ = self._wrap(status="cancelled")
        self.assertEqual(code, 0)


class TestForcedWrapCommits(unittest.TestCase):
    """A wrap forced past unchecked criteria records the reason and its commit passes the stub gate
    [bug--wrap-force-commit-silent-fail]."""

    SLUG = "fixture-sample-task"
    REASON = "user accepts the CI check left out"

    def setUp(self):
        self.root = hermetic.make_repo_fixture(test=self)
        session.init_session(self.root, self.SLUG, title="Fixture Task")
        session.record_plan(self.root, self.SLUG, "1. Fixture plan.", "test")
        session.update_state(self.root, self.SLUG, plan_approved=True)
        self.issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        self.done = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")

    def _git_init(self) -> None:
        for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"]):
            proc.run_capture(["git", *args], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

    def _append_criterion(self, line: str) -> None:
        textio.write_text(self.issue, textio.read_text(self.issue) + line + "\n")

    def _head(self) -> str:
        return proc.run_capture(["git", "rev-parse", "HEAD"], cwd=self.root).stdout.strip()

    def test_forced_wrap_records_reason_and_commits_with_gates_on(self):
        self._append_criterion("- [ ] GitHub docker job green after push")
        self._git_init()
        before = self._head()
        with patch("sys.stdout", new_callable=io.StringIO) as out, \
             patch("sys.stderr", new_callable=io.StringIO) as err:
            code = lifecycle.execute_wrap(
                self.root, self.SLUG, status="done", no_verify=False, decisions=[],
                force_reason=self.REASON,
            )
        self.assertEqual(code, 0, out.getvalue() + err.getvalue())
        self.assertNotEqual(self._head(), before, "wrap made no closing commit")
        fm, _ = frontmatter.parse(textio.read_text(self.done))
        self.assertEqual(fm.get(entities.FORCED_CLOSE_FIELD), self.REASON)
        status = proc.run_capture(["git", "status", "--porcelain", "--", ".along/ISSUES"], cwd=self.root)
        self.assertEqual(status.stdout.strip(), "", "closing files left uncommitted")

    def test_completion_waives_only_unchecked_items_on_record(self):
        base = textio.read_text(self.issue).replace("status: open", "status: done")
        unchecked = base + "- [ ] Left out\n"
        ok, reasons = entities.validate_issue_completion(unchecked, "done")
        self.assertFalse(ok)
        self.assertTrue(entities.completion_waivable(reasons))

        recorded = unchecked.replace("status: done", f"status: done\nforced_close: \"{self.REASON}\"")
        self.assertEqual(entities.validate_issue_completion(recorded, "done"), (True, []))

        stub = recorded + "\nDescribe the problem, goals, and background context here.\n"
        ok, reasons = entities.validate_issue_completion(stub, "done")
        self.assertFalse(ok, "a scaffold stub must not pass on a forced_close record")
        self.assertFalse(entities.completion_waivable(reasons))

    def test_force_cannot_cover_a_stub_and_wrap_refuses_before_writing(self):
        self._append_criterion("- [ ] Left out\n\nDescribe the problem, goals, and background context here.")
        with patch("sys.stderr", new_callable=io.StringIO) as err:
            code = lifecycle.execute_wrap(
                self.root, self.SLUG, status="done", no_verify=True, decisions=[],
                force_reason=self.REASON,
            )
        self.assertEqual(code, 2)
        self.assertIn("--force-reason cannot cover", err.getvalue())
        self.assertTrue(os.path.isfile(self.issue))
        self.assertFalse(os.path.isfile(self.done))

    def test_refused_closing_commit_returns_non_zero_with_the_refusal(self):
        self._git_init()
        real_run_capture = proc.run_capture

        def refuse_commit(cmd, **kwargs):
            if any("along_commit.py" in str(arg) for arg in cmd):
                return proc.Result(cmd=cmd, returncode=1, stdout="",
                                   stderr="[Error] [Pre-Commit Quality Gate: Issue Stub Detected]")
            return real_run_capture(cmd, **kwargs)

        with patch.object(proc, "run_capture", side_effect=refuse_commit), \
             patch("sys.stdout", new_callable=io.StringIO), \
             patch("sys.stderr", new_callable=io.StringIO) as err:
            code = lifecycle.execute_wrap(self.root, self.SLUG, status="done", no_verify=False, decisions=[])
        self.assertNotEqual(code, 0)
        self.assertIn("Issue Stub Detected", err.getvalue())
        self.assertIn("auto-commit failed", err.getvalue())


if __name__ == "__main__":
    unittest.main()
