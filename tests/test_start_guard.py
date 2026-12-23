#!/usr/bin/env python3
"""
tests/test_start_guard.py - Hermetic tests for along start clean working tree guard.

Covers [feat--atomic-wrap-commit-and-start-guard] REQ-2:
- along start blocks if uncommitted changes from completed (wrapped) issues exist.
- along start blocks if active in-progress issues exist with uncommitted working tree changes.
- along start allows override via --allow-dirty or isolation via --worktree.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import closeout, lifecycle, proc, session, textio
from hermetic import make_repo_fixture


class TestStartGuard(unittest.TestCase):
    def setUp(self):
        self.root = make_repo_fixture(prefix="along-start-guard-", with_docs=False)
        proc.run_capture(["git", "init", "-q"], cwd=self.root)
        proc.run_capture(["git", "config", "user.email", "t@example.com"], cwd=self.root)
        proc.run_capture(["git", "config", "user.name", "T"], cwd=self.root)
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "init"], cwd=self.root)

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def test_start_succeeds_on_clean_tree(self):
        from along_exec import handle_start_command
        issue_path = os.path.join(self.root, ".along", "ISSUES", "feat--task-clean.md")
        textio.write_text(issue_path, "---\nslug: task-clean\ntype: feat\nstatus: open\n---\n# Clean\n")

        # Starting on clean tree should succeed
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            try:
                code = handle_start_command(self.root, ["task-clean"])
            except SystemExit as cm:
                code = cm.code
            self.assertEqual(code or 0, 0)

        st = session.load_state(self.root, "task-clean")
        self.assertIsNotNone(st)

    def test_start_blocks_on_wrapped_uncommitted_files(self):
        from along_exec import handle_start_command
        # Wrap an issue leaving uncommitted files via no_commit=True
        slug = "fixture-sample-task"
        session.init_session(self.root, slug)
        session.record_plan(self.root, slug, "1. Plan", "test")
        session.update_state(self.root, slug, plan_approved=True)
        session.append_event(self.root, slug, "sess-1", "edit", "src/work.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 1\n")

        code = lifecycle.execute_wrap(self.root, slug, status="done", no_verify=True, decisions=[], no_commit=True)
        self.assertEqual(code, 0)

        # Create new issue to start
        new_issue = os.path.join(self.root, ".along", "ISSUES", "feat--task-next.md")
        textio.write_text(new_issue, "---\nslug: task-next\ntype: feat\nstatus: open\n---\n# Next\n")

        with mock.patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            with self.assertRaises((SystemExit, Exception)) as cm:
                handle_start_command(self.root, ["task-next"])
            code = getattr(cm.exception, "code", getattr(cm.exception, "exit_code", None))
            self.assertEqual(code, 1)
            err = mock_err.getvalue() + str(cm.exception)
            self.assertIn("uncommitted changes from completed (wrapped) issue", err)
            self.assertIn("task--fixture-sample-task", err)

        # --allow-dirty bypasses the check
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            try:
                code = handle_start_command(self.root, ["task-next", "--allow-dirty"])
            except SystemExit as cm:
                code = cm.code
            self.assertEqual(code or 0, 0)

        st = session.load_state(self.root, "task-next")
        self.assertIsNotNone(st)

    def test_start_blocks_on_active_issue_with_dirty_changes(self):
        from along_exec import handle_start_command
        # Task 1 is in progress with dirty edits
        task1 = os.path.join(self.root, ".along", "ISSUES", "feat--task-one.md")
        textio.write_text(task1, "---\nslug: task-one\ntype: feat\nstatus: in-progress\n---\n# Task 1\n")
        session.init_session(self.root, "task-one")
        session.record_plan(self.root, "task-one", "1. Plan", "test")
        session.update_state(self.root, "task-one", plan_approved=True)
        session.append_event(self.root, "task-one", "sess-1", "edit", "src/active.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "active.py"), "active = 1\n")

        # Try to start Task 2
        task2 = os.path.join(self.root, ".along", "ISSUES", "feat--task-two.md")
        textio.write_text(task2, "---\nslug: task-two\ntype: feat\nstatus: open\n---\n# Task 2\n")

        with mock.patch("sys.stderr", new_callable=io.StringIO) as mock_err:
            with self.assertRaises((SystemExit, Exception)) as cm:
                handle_start_command(self.root, ["task-two"])
            code = getattr(cm.exception, "code", getattr(cm.exception, "exit_code", None))
            self.assertEqual(code, 1)
            err = mock_err.getvalue() + str(cm.exception)
            self.assertIn("Active in-progress issue(s) exist with uncommitted working tree changes", err)
            self.assertIn("task-one", err)
            self.assertIn("--worktree", err)

        # Resuming Task 1 itself is allowed
        with mock.patch("sys.stdout", new_callable=io.StringIO):
            try:
                code = handle_start_command(self.root, ["task-one"])
            except SystemExit as cm:
                code = cm.code
            self.assertEqual(code or 0, 0)

    def test_dirty_path_claimed_by_in_progress_issue_is_not_blamed_on_wrapped(self):
        from along_exec import handle_start_command
        slug = "fixture-sample-task"
        session.init_session(self.root, slug)
        session.record_plan(self.root, slug, "1. Plan", "test")
        session.update_state(self.root, slug, plan_approved=True)
        session.append_event(self.root, slug, "sess-1", "edit", "src/work.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 1\n")
        code = lifecycle.execute_wrap(self.root, slug, status="done", no_verify=True, decisions=[], no_commit=True)
        self.assertEqual(code, 0)
        proc.run_capture(["git", "add", ".along"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", "commit wrapped entity files"], cwd=self.root)

        task_x = os.path.join(self.root, ".along", "ISSUES", "feat--task-x.md")
        textio.write_text(task_x, "---\nslug: task-x\ntype: feat\nstatus: in-progress\n---\n# Task X\n")
        session.init_session(self.root, "task-x")
        session.record_plan(self.root, "task-x", "1. Plan", "test")
        session.update_state(self.root, "task-x", plan_approved=True)
        session.append_event(self.root, "task-x", "sess-x", "edit", "src/work.py")

        with mock.patch("sys.stdout", new_callable=io.StringIO):
            try:
                code = handle_start_command(self.root, ["task-x", "--write-scope", "sub/"])
            except SystemExit as cm:
                code = cm.code
            self.assertEqual(code or 0, 0)

    def test_restart_own_bound_issue_skips_dirty_checks(self):
        from along_exec import handle_start_command
        task1 = os.path.join(self.root, ".along", "ISSUES", "feat--task-one.md")
        textio.write_text(task1, "---\nslug: task-one\ntype: feat\nstatus: in-progress\n---\n# Task 1\n")
        session.init_session(self.root, "task-one")
        session.append_event(self.root, "task-one", "sess-1", "edit", "src/active.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "active.py"), "active = 1\n")

        task2 = os.path.join(self.root, ".along", "ISSUES", "feat--task-two.md")
        textio.write_text(task2, "---\nslug: task-two\ntype: feat\nstatus: in-progress\n---\n# Task 2\n")
        session.init_session(self.root, "task-two")
        key = session.session_key("claude", "sess-2")
        session.bind_session(self.root, "task-two", key=key)

        with mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": key}):
            with mock.patch("sys.stdout", new_callable=io.StringIO):
                try:
                    code = handle_start_command(self.root, ["task-two"])
                except SystemExit as cm:
                    code = cm.code
                self.assertEqual(code or 0, 0)


class TestStartGuardClosingCommit(unittest.TestCase):
    """[bug--start-stale-done-leftovers]: the start guard uses `closeout.done_leftovers`."""

    SLUG = "fixture-sample-task"

    def setUp(self):
        self.root = make_repo_fixture(prefix="along-start-closing-", with_docs=False)
        for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"]):
            proc.run_capture(["git", *args], cwd=self.root)
        self.git_commit("init")
        # A closed issue whose ledger names src/work.py; the wrap itself commits nothing.
        session.init_session(self.root, self.SLUG)
        session.record_plan(self.root, self.SLUG, "1. Plan", "test")
        session.update_state(self.root, self.SLUG, plan_approved=True)
        session.append_event(self.root, self.SLUG, "sess-1", "edit", "src/work.py")
        os.makedirs(os.path.join(self.root, "src"), exist_ok=True)
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 1\n")
        code = lifecycle.execute_wrap(self.root, self.SLUG, status="done", no_verify=True, decisions=[], no_commit=True)
        self.assertEqual(code, 0)
        textio.write_text(os.path.join(self.root, ".along", "ISSUES", "feat--task-next.md"),
                          "---\nslug: task-next\ntype: feat\nstatus: open\n---\n# Next\n")

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def git_commit(self, message, *paths):
        proc.run_capture(["git", "add", "-A", *paths], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=self.root)

    def start(self, *extra):
        from along_exec import handle_start_command
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            try:
                code = handle_start_command(self.root, ["task-next", *extra])
            except SystemExit as exc:
                code, err_text = exc.code, str(exc)
            except Exception as exc:  # CommandError carries exit_code
                code, err_text = getattr(exc, "exit_code", 1), str(exc)
            else:
                err_text = ""
        return code or 0, err.getvalue() + err_text

    def test_path_committed_after_closing_does_not_block(self):
        """REQ-1, REQ-3"""
        self.git_commit(f"fix: close {self.SLUG} (refs #{self.SLUG})")
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 2\n")
        self.git_commit("feat: later work (refs #other-work)")
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 3\n")  # someone else, now

        self.assertEqual(closeout.closeout_status(self.root)["repository"]["wrapped"], {})
        code, err = self.start()
        self.assertEqual(code, 0, err)
        self.assertIsNotNone(session.load_state(self.root, "task-next"))

    def test_path_not_committed_since_closing_still_blocks(self):
        """REQ-2, REQ-3: the closing commit left src/work.py out, so it is still the issue's work."""
        proc.run_capture(["git", "add", "-A", "--", ".", ":(exclude)src/work.py"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", f"fix: close {self.SLUG} (refs #{self.SLUG})"], cwd=self.root)

        wrapped = closeout.closeout_status(self.root)["repository"]["wrapped"]
        self.assertEqual(sorted(wrapped), [f"task--{self.SLUG}"])
        code, err = self.start()
        self.assertEqual(code, 1)
        self.assertIn("uncommitted changes from completed (wrapped) issue", err)
        for dkey in wrapped:
            self.assertIn(dkey, err)

        code, err = self.start("--allow-dirty")
        self.assertEqual(code, 0, err)


if __name__ == "__main__":
    unittest.main()
