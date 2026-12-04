#!/usr/bin/env python3
"""tests/test_root_hygiene.py - Hermetic tests for workspace root hygiene guards."""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import lifecycle, proc, session


def _init_git_repo(root: str) -> None:
    proc.git(["init", "-q"], cwd=root)
    proc.git(["config", "user.email", "test@example.com"], cwd=root)
    proc.git(["config", "user.name", "Test"], cwd=root)
    os.makedirs(os.path.join(root, "scripts"), exist_ok=True)
    with open(os.path.join(root, "scripts", "app.py"), "w", encoding="utf-8") as f:
        f.write("print('ok')\n")
    with open(os.path.join(root, ".gitignore"), "w", encoding="utf-8") as f:
        f.write("ignored-dir/\n")
    proc.git(["add", "."], cwd=root)
    proc.git(["commit", "-q", "-m", "init"], cwd=root)


class TestRootHygieneGuards(unittest.TestCase):
    """Verify hermetic temp guard, doctor empty-root check, and wrap new-root check."""

    def test_hermetic_mkdtemp_refuses_inside_repo_root(self):
        fake_inside = os.path.join(hermetic.REPO_ROOT, "_fake_tmp_guard_test")
        os.makedirs(fake_inside, exist_ok=True)
        try:
            with mock.patch("tempfile.mkdtemp", return_value=fake_inside):
                with self.assertRaises(RuntimeError) as ctx:
                    hermetic._mkdtemp_outside_repo("along-guard-")
            self.assertIn("REPO_ROOT", str(ctx.exception))
            self.assertFalse(os.path.isdir(fake_inside))
        finally:
            shutil.rmtree(fake_inside, ignore_errors=True)

    def test_empty_untracked_root_dirs_detects_only_empty_non_ignored(self):
        root = hermetic.make_repo_fixture(prefix="along-hygiene-empty-")
        try:
            _init_git_repo(root)
            os.makedirs(os.path.join(root, "along-test-leftover"), exist_ok=True)
            os.makedirs(os.path.join(root, "ignored-dir"), exist_ok=True)
            os.makedirs(os.path.join(root, ".hidden-empty"), exist_ok=True)
            non_empty = os.path.join(root, "non-empty-dir")
            os.makedirs(non_empty, exist_ok=True)
            with open(os.path.join(non_empty, "a.txt"), "w", encoding="utf-8") as f:
                f.write("hi\n")

            found = lifecycle.empty_untracked_root_dirs(root)
            self.assertEqual(found, ["along-test-leftover"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_new_root_entries_detects_brand_new_top_level_vs_head(self):
        root = hermetic.make_repo_fixture(prefix="along-hygiene-newroot-")
        try:
            _init_git_repo(root)
            entries = lifecycle.new_root_entries(
                root,
                [
                    "scripts/new_mod.py",
                    ".along/ISSUES/feat--demo.md",
                    "docs/topic--guide.md",
                    "examples/demo.yaml",
                    "scratch_root.txt",
                ],
            )
            self.assertEqual(entries, ["examples", "scratch_root.txt"])
        finally:
            shutil.rmtree(root, ignore_errors=True)

    def test_execute_wrap_blocks_new_root_unless_allowed(self):
        root = hermetic.make_repo_fixture(prefix="along-hygiene-wrap-")
        try:
            issue_path = os.path.join(root, ".along", "ISSUES", "feat--demo.md")
            with open(issue_path, "w", encoding="utf-8") as f:
                f.write(
                    "---\nprotocol: along\nslug: demo\ntype: feat\nstatus: in-progress\n---\n\n"
                    "# Demo\n\n## Acceptance Criteria\n- [x] Done\n"
                )
            _init_git_repo(root)

            session.init_session(root, "demo", title="Demo")
            plan_path = os.path.join(root, ".along", "ISSUES", "feat--demo", "plan.md")
            os.makedirs(os.path.dirname(plan_path), exist_ok=True)
            with open(plan_path, "w", encoding="utf-8") as f:
                f.write("# Plan\n\nExecution Mode: Direct\n")
            session.approve_plan(root, "demo")

            new_dir = os.path.join(root, "examples")
            os.makedirs(new_dir, exist_ok=True)
            new_file = os.path.join(new_dir, "demo.yaml")
            with open(new_file, "w", encoding="utf-8") as f:
                f.write("meta: {}\n")
            session.append_event(root, "demo", "test-session", "edit", path="examples/demo.yaml")

            # Blocked by default when guard_bypass=True (CLI wrap)
            code_blocked = lifecycle.execute_wrap(
                repo_root=root,
                slug="demo",
                decisions=[],
                no_verify=True,
                guard_bypass=True,
                bypass_reason="test",
                allow_new_root=False,
            )
            self.assertEqual(code_blocked, 2)

            # Dry-run notices without failing
            code_dry = lifecycle.execute_wrap(
                repo_root=root,
                slug="demo",
                decisions=[],
                no_verify=True,
                dry_run=True,
                guard_bypass=True,
                allow_new_root=False,
            )
            self.assertEqual(code_dry, 0)
        finally:
            shutil.rmtree(root, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
