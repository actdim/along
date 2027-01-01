#!/usr/bin/env python3
"""
tests/test_worktree.py - Hermetic tests for Git worktree workspace isolation.

Verifies feat--runtime-worktree-isolation:
- REQ-1: Architectural rules and fail-fast contract
- REQ-2: Worktree isolation engine (alongkit.worktree)
- REQ-3: CLI integration (along worktree) and declarative gates
- REQ-4: Dependency linking, config propagation, and blackboard preservation
- REQ-5: Safe teardown without parent dependency destruction and Windows lock resilience
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.join(REPO_ROOT, "tests")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from alongkit import proc, repo, textio, worktree
from alongkit.hooks import models, predicates
from alongkit.install import is_link
import hermetic


class TestWorktreeIsolation(unittest.TestCase):

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-test-wt-test-", test=self)
        # Initialize throwaway Git repository
        proc.git(["init"], cwd=self.root)
        proc.git(["config", "user.name", "Test Committer"], cwd=self.root)
        proc.git(["config", "user.email", "test@example.com"], cwd=self.root)
        proc.git(["config", "commit.gpgSign", "false"], cwd=self.root)
        # Create initial commit so HEAD resolves
        proc.git(["add", "."], cwd=self.root)
        proc.git(["commit", "-m", "initial commit [feat--base-setup]"], cwd=self.root)

    def tearDown(self):
        # Reset CWD to REPO_ROOT before teardown to avoid Windows handle locks
        try:
            os.chdir(REPO_ROOT)
        except OSError:
            pass
        # Unlink all worktrees if present
        wt_dir = os.path.join(self.root, ".along", "worktrees")
        if os.path.isdir(wt_dir):
            for item in os.listdir(wt_dir):
                sub = os.path.join(wt_dir, item)
                worktree.unlink_environment(sub)

    def test_01_is_supported_in_git_repo(self):
        supported, reason = worktree.is_worktree_supported(self.root)
        self.assertTrue(supported, f"Expected worktree supported in clean Git repo, got: {reason}")

        # In a bare non-git directory:
        non_git = hermetic.make_repo_fixture(prefix="along-test-nongit-", test=self)
        n_sup, n_reason = worktree.is_worktree_supported(non_git)
        self.assertFalse(n_sup)
        self.assertIn("Git", n_reason)

    def test_02_create_worktree_and_environment_links(self):
        # Create primary repository dependencies and configs
        nm_dir = os.path.join(self.root, "node_modules", "sample-pkg")
        os.makedirs(nm_dir, exist_ok=True)
        textio.write_text(os.path.join(nm_dir, "index.js"), "module.exports = 'sample';\n")

        venv_dir = os.path.join(self.root, ".venv", "lib")
        os.makedirs(venv_dir, exist_ok=True)

        env_file = os.path.join(self.root, ".env")
        textio.write_text(env_file, "API_KEY=secret-token-123\n")

        # Create worktree
        info = worktree.create_worktree(self.root, "feat-test-worker")
        self.assertEqual(info.slug, "feat-test-worker")
        self.assertEqual(info.branch, "along/feat-test-worker")
        self.assertTrue(os.path.isdir(info.path))
        self.assertTrue(worktree.is_worktree(info.path))

        # Verify dependency directory is linked
        wt_nm = os.path.join(info.path, "node_modules")
        self.assertTrue(os.path.exists(wt_nm))
        self.assertTrue(is_link(wt_nm) or os.path.islink(wt_nm))
        self.assertTrue(os.path.isfile(os.path.join(wt_nm, "sample-pkg", "index.js")))

        # Verify .env was propagated (copied)
        wt_env = os.path.join(info.path, ".env")
        self.assertTrue(os.path.isfile(wt_env))
        self.assertEqual(textio.read_text(wt_env).strip(), "API_KEY=secret-token-123")

        # Verify manifest
        manifest_path = os.path.join(info.path, ".along-worktree.json")
        self.assertTrue(os.path.isfile(manifest_path))
        data = json.loads(textio.read_text(manifest_path))
        self.assertEqual(data["slug"], "feat-test-worker")
        self.assertIn("node_modules", data["linked_dirs"])
        self.assertIn(".env", data["copied_files"])

    def test_03_worktree_isolation_protects_primary_tree(self):
        info = worktree.create_worktree(self.root, "feat-isolated-run")

        # Mutate a file strictly inside the worktree
        wt_file = os.path.join(info.path, "isolated_change.py")
        textio.write_text(wt_file, "print('isolated')\n")

        # Verify primary repository working tree remains clean
        status_res = proc.git(["status", "--porcelain"], cwd=self.root)
        self.assertEqual(status_res.stdout.strip(), "", "Primary working tree was contaminated by worktree edit")

    def test_04_session_blackboard_real_time_sharing_and_preservation(self):
        info = worktree.create_worktree(self.root, "feat-blackboard-test")

        # Write review report inside worktree blackboard
        wt_review_dir = os.path.join(info.path, ".along", ".session", "feat-blackboard-test", "reviews")
        os.makedirs(wt_review_dir, exist_ok=True)
        wt_review_file = os.path.join(wt_review_dir, "step-1.md")
        textio.write_text(wt_review_file, "# Review Step 1\nVERDICT: PASS\n")

        # Verify review file is immediately visible in primary repository blackboard
        primary_review_file = os.path.join(self.root, ".along", ".session", "feat-blackboard-test", "reviews", "step-1.md")
        self.assertTrue(os.path.isfile(primary_review_file))
        self.assertEqual(textio.read_text(primary_review_file), "# Review Step 1\nVERDICT: PASS\n")

        # Tear down worktree
        removed = worktree.remove_worktree(self.root, "feat-blackboard-test", force=True)
        self.assertTrue(removed)
        self.assertFalse(os.path.exists(info.path))

        # Verify session blackboard in primary repo survives teardown!
        self.assertTrue(os.path.isfile(primary_review_file))
        self.assertEqual(textio.read_text(primary_review_file), "# Review Step 1\nVERDICT: PASS\n")

    def test_05_teardown_does_not_delete_parent_dependencies(self):
        # Create primary dependency folder
        nm_dir = os.path.join(self.root, "node_modules", "critical-pkg")
        os.makedirs(nm_dir, exist_ok=True)
        pkg_file = os.path.join(nm_dir, "lib.js")
        textio.write_text(pkg_file, "module.exports = 42;\n")

        # Create worktree, then tear it down
        info = worktree.create_worktree(self.root, "feat-teardown-safe")
        self.assertTrue(os.path.exists(os.path.join(info.path, "node_modules", "critical-pkg", "lib.js")))

        removed = worktree.remove_worktree(self.root, "feat-teardown-safe", force=True)
        self.assertTrue(removed)

        # Primary repository dependency file MUST still exist!
        self.assertTrue(os.path.isfile(pkg_file), "Primary repository node_modules was destroyed by worktree removal!")
        self.assertEqual(textio.read_text(pkg_file), "module.exports = 42;\n")

    def test_06_merge_worktree_squash(self):
        info = worktree.create_worktree(self.root, "feat-feature-branch")

        # Create commit in worktree
        feature_file = os.path.join(info.path, "feature.txt")
        textio.write_text(feature_file, "implemented feature\n")
        proc.git(["add", "feature.txt"], cwd=info.path)
        proc.git(["commit", "-m", "add feature [feat--feature-branch]"], cwd=info.path)

        # Merge squash into primary repo
        res = worktree.merge_worktree(self.root, "feat-feature-branch", strategy="squash")
        self.assertTrue(res.ok, f"Merge failed: {res.stderr}")

        # Verify feature.txt is now present and staged in primary working tree
        primary_feature = os.path.join(self.root, "feature.txt")
        self.assertTrue(os.path.isfile(primary_feature))
        status_res = proc.git(["status", "--porcelain"], cwd=self.root)
        self.assertIn("feature.txt", status_res.stdout)

    def test_07_cli_worktree_lifecycle(self):
        along_exec = os.path.join(SCRIPTS_DIR, "along_exec.py")

        # 1. status empty
        res = proc.run_capture([sys.executable, along_exec, "worktree", "status"], cwd=self.root)
        self.assertTrue(res.ok)
        self.assertIn("No active Along worktrees", res.stdout)

        # 2. create
        res = proc.run_capture([sys.executable, along_exec, "worktree", "create", "cli-test-wt"], cwd=self.root)
        self.assertTrue(res.ok, f"Create failed: {res.stderr}")
        self.assertIn("Created isolated worktree", res.stdout)

        # 3. list --json
        res = proc.run_capture([sys.executable, along_exec, "worktree", "list", "--json"], cwd=self.root)
        self.assertTrue(res.ok)
        data = json.loads(res.stdout)
        self.assertEqual(len(data), 1)
        self.assertEqual(data[0]["slug"], "cli-test-wt")

        # 4. gc
        res = proc.run_capture([sys.executable, along_exec, "worktree", "gc"], cwd=self.root)
        self.assertTrue(res.ok)
        self.assertIn("Pruned worktrees", res.stdout)

        # 5. remove
        res = proc.run_capture([sys.executable, along_exec, "worktree", "remove", "cli-test-wt", "--force"], cwd=self.root)
        self.assertTrue(res.ok, f"Remove failed: {res.stderr}")
        self.assertIn("Successfully removed worktree", res.stdout)

    def test_08_fail_fast_on_repo_without_head(self):
        # Create fresh git repo without commits
        empty_git = hermetic.make_repo_fixture(prefix="along-test-nohead-", test=self)
        proc.git(["init"], cwd=empty_git)
        with self.assertRaises(RuntimeError) as ctx:
            worktree.create_worktree(empty_git, "no-head-test")
        self.assertIn("fail-fast", str(ctx.exception))

    def test_09_predicate_worktree_env_readiness(self):
        # Primary repo has node_modules
        os.makedirs(os.path.join(self.root, "node_modules"), exist_ok=True)

        # Create worktree
        info = worktree.create_worktree(self.root, "feat-pred-test")

        # Event targeting worktree with linked environment
        event_ok = models.HookEvent(
            event_type=models.HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(info.path, "test.py"), "CodeContent": "pass\n"},
        )
        violation = predicates.check_worktree_env_readiness(event_ok, repo_root=self.root)
        self.assertIsNone(violation, f"Expected no violation for ready worktree, got: {violation}")

        # Simulate unlinked dependency directory in worktree
        worktree.unlink_directory(os.path.join(info.path, "node_modules"))
        violation_bad = predicates.check_worktree_env_readiness(event_ok, repo_root=self.root)
        self.assertIsNotNone(violation_bad, "Expected violation when node_modules is missing from worktree")
        self.assertIn("Worktree Environment Readiness Violation", violation_bad)
        self.assertIn("[gate: worktree-env-readiness]", violation_bad)

    def test_10_cross_os_mount_rejection_and_force_flag(self):
        # 1. Simulate POSIX host with core.symlinks=false
        proc.git(["config", "core.symlinks", "false"], cwd=self.root)
        with mock.patch("sys.platform", "linux"):
            supported, reason = worktree.is_worktree_supported(self.root)
            self.assertFalse(supported)
            self.assertIn("Cross-OS mounted repository detected", reason)
            self.assertIn("--force-cross-os", reason)

            # create_worktree must refuse without touching .git/worktrees
            with self.assertRaises(RuntimeError) as ctx:
                worktree.create_worktree(self.root, "cross-os-refused")
            self.assertIn("fail-fast check", str(ctx.exception))
            self.assertIn("Cross-OS", str(ctx.exception))
            git_wt_dir = os.path.join(self.root, ".git", "worktrees")
            self.assertFalse(os.path.exists(git_wt_dir), ".git/worktrees must not be modified or created on refusal")

            # --force-cross-os bypasses the refusal
            supported_forced, _ = worktree.is_worktree_supported(self.root, force_cross_os=True)
            self.assertTrue(supported_forced)
            info = worktree.create_worktree(self.root, "cross-os-forced", force_cross_os=True)
            self.assertEqual(info.slug, "cross-os-forced")
            self.assertTrue(os.path.isdir(info.path))
            self.assertTrue(worktree.is_worktree(info.path))

    def test_11_cross_os_mount_simulated_inputs(self):
        # Reset core.symlinks
        proc.git(["config", "--unset", "core.symlinks"], cwd=self.root)

        with mock.patch("sys.platform", "linux"):
            # a) 9p, drvfs, fuse filesystem types
            with mock.patch("alongkit.runtime.mount_fs_type", return_value="9p"):
                self.assertTrue(worktree.is_cross_os_mount(self.root))
                sup, _ = worktree.is_worktree_supported(self.root)
                self.assertFalse(sup)

            with mock.patch("alongkit.runtime.mount_fs_type", return_value="drvfs"):
                self.assertTrue(worktree.is_cross_os_mount(self.root))
                sup, _ = worktree.is_worktree_supported(self.root)
                self.assertFalse(sup)

            with mock.patch("alongkit.runtime.mount_fs_type", return_value="fuse.sshfs"):
                self.assertTrue(worktree.is_cross_os_mount(self.root))
                sup, _ = worktree.is_worktree_supported(self.root)
                self.assertFalse(sup)

            # Clean ext4 fs with no cross-os markers should be supported
            with mock.patch("alongkit.runtime.mount_fs_type", return_value="ext4"):
                self.assertFalse(worktree.is_cross_os_mount(self.root))

            # b) Windows-style gitdir entries in .git/worktrees/*/gitdir
            wt_gitdir = os.path.join(self.root, ".git", "worktrees", "simulated-win", "gitdir")
            os.makedirs(os.path.dirname(wt_gitdir), exist_ok=True)
            textio.write_text(wt_gitdir, "C:\\Users\\tester\\repo\\.along\\worktrees\\simulated-win\n")
            with mock.patch("alongkit.runtime.mount_fs_type", return_value="ext4"):
                self.assertTrue(worktree.is_cross_os_mount(self.root))
                sup, _ = worktree.is_worktree_supported(self.root)
                self.assertFalse(sup)

            # Clean up gitdir entry
            shutil.rmtree(os.path.join(self.root, ".git", "worktrees"))

            # c) Windows-style core.worktree config
            proc.git(["config", "core.worktree", "D:/projects/along"], cwd=self.root)
            with mock.patch("alongkit.runtime.mount_fs_type", return_value="ext4"):
                self.assertTrue(worktree.is_cross_os_mount(self.root))
                sup, _ = worktree.is_worktree_supported(self.root)
                self.assertFalse(sup)

    def test_12_cli_worktree_create_and_force_flag(self):
        # Configure cross-os indicator
        proc.git(["config", "core.symlinks", "false"], cwd=self.root)
        import along_exec

        # 1. without --force-cross-os -> exit code 1, stderr contains failure message
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with mock.patch("sys.platform", "linux"):
                from alongkit.exceptions import CommandError
                with self.assertRaises((SystemExit, CommandError)) as ctx:
                    along_exec.handle_worktree_command(self.root, ["create", "cli-cross-test"])
                code = ctx.exception.exit_code if hasattr(ctx.exception, "exit_code") else ctx.exception.code
                self.assertEqual(code, 1)
        err_text = err.getvalue() or getattr(ctx.exception, "message", "")
        self.assertIn("Cross-OS", err_text)
        self.assertFalse(os.path.exists(os.path.join(self.root, ".git", "worktrees")))

        # 2. with --force-cross-os -> exit code 0, success
        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with mock.patch("sys.platform", "linux"):
                try:
                    res_code = along_exec.handle_worktree_command(self.root, ["create", "cli-cross-test", "--force-cross-os"])
                except SystemExit as ctx:
                    res_code = ctx.code
                self.assertEqual(res_code or 0, 0)
        self.assertIn("Created isolated worktree", out.getvalue())

    def test_13_along_start_worktree_degrades_gracefully(self):
        # Create a mock issue in .along/ISSUES
        issue_file = os.path.join(self.root, ".along", "ISSUES", "task--degrade-test.md")
        os.makedirs(os.path.dirname(issue_file), exist_ok=True)
        content = (
            "---\n"
            "protocol: along\n"
            "protocol_version: '4.2.0'\n"
            "slug: degrade-test\n"
            "type: task\n"
            "status: open\n"
            "priority: medium\n"
            "---\n"
            "# Degrade Test\n"
        )
        textio.write_text(issue_file, content)

        # Configure cross-os indicator
        proc.git(["config", "core.symlinks", "false"], cwd=self.root)
        import along_exec

        err = io.StringIO()
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with mock.patch("sys.platform", "linux"):
                try:
                    code = along_exec.handle_start_command(self.root, ["degrade-test", "--approved", "--worktree"])
                except SystemExit as ctx:
                    code = ctx.code
                self.assertEqual(code or 0, 0)

        err_output = err.getvalue()
        out_output = out.getvalue()
        # Warning should be issued
        self.assertIn("Worktree unavailable on cross-OS mount", err_output)
        self.assertIn("degrading to in-place mode", err_output)
        # Session bound in-place
        self.assertIn("Ready to work on issue 'degrade-test'", out_output)
        # Worktree path should NOT have been created
        wt_path = os.path.join(self.root, ".along", "worktrees", "degrade-test")
        self.assertFalse(os.path.exists(wt_path), "Worktree directory must not be created when degraded")

    def test_13b_start_worktree_carries_uncommitted_ticket_and_names_branch(self):
        # [bug--worktree-start-remove-gaps] REQ-1, REQ-2
        from alongkit import entities, session
        slug = "carry-ticket"
        issue_file = os.path.join(self.root, ".along", "ISSUES", f"task--{slug}.md")
        textio.write_text(issue_file, (
            "---\nprotocol: along\nprotocol_version: '4.2.0'\n"
            f"slug: {slug}\ntype: task\nstatus: open\npriority: medium\n---\n# Carry Ticket\n"
        ))
        textio.write_text(os.path.join(self.root, ".along", "ISSUES", f"task--{slug}", "notes.md"), "# Notes\n")
        import along_exec

        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            try:
                code = along_exec.handle_start_command(self.root, [slug, "--worktree"])
            except SystemExit as ctx:
                code = ctx.code
        self.assertEqual(code or 0, 0, out.getvalue())
        wt_path = worktree.get_worktree_path(self.root, slug)
        self.addCleanup(worktree.unlink_environment, wt_path)
        found = entities.find_issue_by_slug(wt_path, slug)
        self.assertIsNotNone(found, "the uncommitted ticket must resolve inside the worktree")
        self.assertEqual(found.get("status"), "in-progress")
        self.assertTrue(os.path.isfile(os.path.join(wt_path, ".along", "ISSUES", f"task--{slug}", "notes.md")))
        text = out.getvalue()
        self.assertIn("Copied the ticket files not in HEAD into the worktree", text)
        self.assertIn(f"Work happens on branch 'along/{slug}'", text)
        self.assertNotIn("Work starts on branch", text)
        # The guard accepts the worktree branch and the start branch, nothing else.
        self.assertIsNone(session.branch_drift(wt_path, slug))
        self.assertIsNone(session.branch_drift(self.root, slug))
        proc.git(["checkout", "-q", "-b", "elsewhere"], cwd=wt_path)
        self.assertIsNotNone(session.branch_drift(wt_path, slug))

    def test_14_submodule_not_classified_as_worktree(self):
        # 1. Set up a submodule directory with gitdir pointing to modules/
        sub_dir = os.path.join(self.root, "packages", "app-submodule")
        os.makedirs(sub_dir, exist_ok=True)
        sub_git_dir = os.path.join(self.root, ".git", "modules", "packages", "app-submodule")
        os.makedirs(sub_git_dir, exist_ok=True)
        textio.write_text(os.path.join(sub_git_dir, "config"), "[core]\n\trepositoryformatversion = 0\n")

        rel_gitdir = os.path.relpath(sub_git_dir, sub_dir)
        textio.write_text(os.path.join(sub_dir, ".git"), f"gitdir: {rel_gitdir}\n")

        # 2. Check metadata detection
        self.assertFalse(worktree.is_worktree(sub_dir), "Submodule must not be detected as worktree")
        self.assertTrue(worktree.is_submodule(sub_dir), "Submodule must be detected as submodule")

        # 3. Worktree readiness gate must NEVER fire for a submodule
        event = models.HookEvent(
            event_type=models.HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(sub_dir, "index.ts"), "CodeContent": "export const x = 1;\n"},
        )
        violation = predicates.check_worktree_env_readiness(event, repo_root=self.root)
        self.assertIsNone(violation, f"Expected no violation for submodule, got: {violation}")

    def test_15_target_path_evaluation_outside_worktree(self):
        # Create unlinked worktree
        os.makedirs(os.path.join(self.root, "node_modules"), exist_ok=True)
        info = worktree.create_worktree(self.root, "feat-outer-eval")
        worktree.unlink_directory(os.path.join(info.path, "node_modules"))

        # Target file is in primary repo outside the worktree
        primary_file = os.path.join(self.root, ".along", "ISSUES", "task--sample.md")
        textio.write_text(primary_file, "# Sample\n")

        old_cwd = os.getcwd()
        try:
            # Change cwd to the unlinked worktree
            os.chdir(info.path)

            event = models.HookEvent(
                event_type=models.HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": primary_file, "CodeContent": "# Modified\n"},
            )
            # Evaluating target file in primary repo must succeed even if session cwd is in unlinked worktree
            violation = predicates.check_worktree_env_readiness(event, repo_root=self.root)
            self.assertIsNone(violation, f"Target file in primary repo must not be blocked: {violation}")
        finally:
            os.chdir(old_cwd)

    def test_16_shell_commands_pass_and_file_writes_are_held(self):
        # [debt--gates-drop-command-parsing]: shell tools are not in the gate's tools; the
        # command is never read, so repair commands always run.
        from alongkit.hooks.declarative import get_all_declarative_gates
        os.makedirs(os.path.join(self.root, "node_modules"), exist_ok=True)
        info = worktree.create_worktree(self.root, "feat-recovery-cmds")
        worktree.unlink_directory(os.path.join(info.path, "node_modules"))
        (gate,) = [g for g in get_all_declarative_gates(repo_root=self.root) if g.name == "worktree_env_readiness"]
        self.assertFalse(set(gate.defn.tools) & {"run_command", "execute_command", "bash", "shell"})

        old_cwd = os.getcwd()
        try:
            os.chdir(info.path)
            for cmd in ("along worktree status", "pnpm install", "cd ..", "npm test"):
                event = models.HookEvent(
                    event_type=models.HookEventType.PRE_TOOL_USE,
                    tool_name="run_command",
                    tool_args={"CommandLine": cmd},
                    workspace_root=self.root,
                )
                with self.subTest(cmd=cmd):
                    self.assertTrue(gate.evaluate(event).is_allowed, cmd)

            write = models.HookEvent(
                event_type=models.HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": os.path.join(info.path, "file.py"), "CodeContent": "pass\n"},
                workspace_root=self.root,
            )
            held = gate.evaluate(write)
            self.assertFalse(held.is_allowed)
            self.assertIn("mklink /J", held.reason or "")
        finally:
            os.chdir(old_cwd)

    def test_17_workspace_root_node_modules_satisfies_nested_worktree(self):
        ws_root = hermetic.make_repo_fixture(prefix="along-test-ws-test-", test=self)
        # 1. Initialize Git in primary subproject
        proc.git(["init"], cwd=ws_root)
        pkg_dir = os.path.join(ws_root, "packages", "core")
        os.makedirs(pkg_dir, exist_ok=True)
        proc.git(["init"], cwd=pkg_dir)
        proc.git(["config", "user.name", "Test Committer"], cwd=pkg_dir)
        proc.git(["config", "user.email", "test@example.com"], cwd=pkg_dir)
        proc.git(["config", "commit.gpgSign", "false"], cwd=pkg_dir)
        initial_file = os.path.join(pkg_dir, "README.md")
        textio.write_text(initial_file, "# Core\n")
        proc.git(["add", "README.md"], cwd=pkg_dir)
        proc.git(["commit", "-m", "init core"], cwd=pkg_dir)

        # 2. Workspace root has pnpm-workspace.yaml and node_modules
        textio.write_text(os.path.join(ws_root, "pnpm-workspace.yaml"), "packages:\n  - 'packages/*'\n")
        os.makedirs(os.path.join(ws_root, "node_modules"), exist_ok=True)

        # 3. Create worktree of subproject without its own node_modules
        info = worktree.create_worktree(pkg_dir, "wt-core")

        event = models.HookEvent(
            event_type=models.HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(info.path, "index.ts"), "CodeContent": "pass\n"},
        )
        violation = predicates.check_worktree_env_readiness(event, repo_root=pkg_dir)
        self.assertIsNone(violation, f"Ancestor workspace node_modules must satisfy readiness: {violation}")

        # 4. A pnpm-workspace.yaml that only holds settings is no workspace root
        textio.write_text(os.path.join(ws_root, "pnpm-workspace.yaml"), "allowBuilds:\n  esbuild: false\n")
        self.assertFalse(predicates._has_workspace_node_modules(info.path, pkg_dir))

    def test_18_violation_message_diagnostics(self):
        os.makedirs(os.path.join(self.root, "node_modules"), exist_ok=True)
        info = worktree.create_worktree(self.root, "feat-diag-msg")
        worktree.unlink_directory(os.path.join(info.path, "node_modules"))

        event = models.HookEvent(
            event_type=models.HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(info.path, "file.py"), "CodeContent": "pass\n"},
        )
        violation = predicates.check_worktree_env_readiness(event, repo_root=self.root)
        self.assertIsNotNone(violation)
        self.assertIn("Detected Git worktree at", violation)
        self.assertIn("gitdir:", violation)
        self.assertIn("primary repo:", violation)
        self.assertIn("mklink /J", violation)

    def test_19_posix_path_preservation_in_inspect_git_dir(self):
        # Verify POSIX gitdir string preserves leading slash in primary_repo
        fake_wt = os.path.join(self.root, "fake-wt")
        os.makedirs(fake_wt, exist_ok=True)
        textio.write_text(os.path.join(fake_wt, ".git"), "gitdir: /var/repos/main/.git/worktrees/fake-wt\n")

        meta = worktree.inspect_git_dir(fake_wt)
        self.assertEqual(meta.get("kind"), "worktree")
        self.assertEqual(meta.get("primary_repo"), "/var/repos/main")

    def test_21_immediate_child_workspace_detection(self):
        ws_root = hermetic.make_repo_fixture(prefix="along-test-ws-child-", test=self)
        # Workspace root with pnpm-workspace.yaml and node_modules
        textio.write_text(os.path.join(ws_root, "pnpm-workspace.yaml"), "packages:\n  - '*'\n")
        os.makedirs(os.path.join(ws_root, "node_modules"), exist_ok=True)

        # Subproject directly inside ws_root (immediate child, e.g. ws_root/app)
        pkg_dir = os.path.join(ws_root, "app")
        os.makedirs(pkg_dir, exist_ok=True)
        proc.git(["init"], cwd=pkg_dir)
        proc.git(["config", "user.name", "Test Committer"], cwd=pkg_dir)
        proc.git(["config", "user.email", "test@example.com"], cwd=pkg_dir)
        proc.git(["config", "commit.gpgSign", "false"], cwd=pkg_dir)
        textio.write_text(os.path.join(pkg_dir, "README.md"), "# App\n")
        proc.git(["add", "README.md"], cwd=pkg_dir)
        proc.git(["commit", "-m", "init app"], cwd=pkg_dir)

        # Worktree of immediate child subproject
        info = worktree.create_worktree(pkg_dir, "wt-app")

        event = models.HookEvent(
            event_type=models.HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(info.path, "main.ts"), "CodeContent": "console.log(1);\n"},
        )
        violation = predicates.check_worktree_env_readiness(event, repo_root=pkg_dir)
        self.assertIsNone(violation, f"Immediate child workspace node_modules must satisfy readiness: {violation}")


class _WorktreeIssueCase(unittest.TestCase):
    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-test-wt-harden-", test=self)
        proc.git(["init"], cwd=self.root)
        proc.git(["config", "user.name", "Test Committer"], cwd=self.root)
        proc.git(["config", "user.email", "test@example.com"], cwd=self.root)
        proc.git(["config", "commit.gpgSign", "false"], cwd=self.root)
        proc.git(["add", "."], cwd=self.root)
        proc.git(["commit", "-m", "init"], cwd=self.root)

    def tearDown(self):
        try:
            os.chdir(REPO_ROOT)
        except OSError:
            pass
        wt_dir = os.path.join(self.root, ".along", "worktrees")
        if os.path.isdir(wt_dir):
            for item in os.listdir(wt_dir):
                sub = os.path.join(wt_dir, item)
                worktree.unlink_environment(sub)

    def _setup_issue(self, slug: str = "feature-wt"):
        ipath = os.path.join(self.root, ".along", "ISSUES", f"feat--{slug}.md")
        textio.write_text(
            ipath,
            f"---\nprotocol: along\nprotocol_version: \"4.8.0\"\nslug: {slug}\ntype: feat\nstatus: in-progress\npriority: medium\n---\n# {slug}\n\n## Acceptance Criteria\n- [x] Done\n",
        )
        from alongkit import session
        session.init_session(self.root, slug)
        session.record_plan(self.root, slug, "# Living Plan\n1. Do work\n", "test")
        session.update_state(self.root, slug, plan_approved=True)
        return slug


class TestWorktreeLifecycleHardening(_WorktreeIssueCase):
    def test_close_blockers_empty_when_no_worktree(self):
        self.assertEqual(worktree.close_blockers(self.root, "no-such-issue"), [])

    def test_dirty_worktree_blocks_wrap(self):
        from alongkit import lifecycle
        slug = self._setup_issue("dirty-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "dirty.txt"), "dirty\n")
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lifecycle.execute_wrap(self.root, slug, no_verify=True, no_commit=True)
        self.assertEqual(code, 2)
        self.assertIn("worktree holds work not in this branch", err.getvalue() + out.getvalue())

    def test_unmerged_branch_blocks_wrap(self):
        from alongkit import lifecycle
        slug = self._setup_issue("unmerged-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "file.txt"), "committed on branch\n")
        proc.git(["add", "file.txt"], cwd=info.path)
        proc.git(["commit", "-m", "work on branch"], cwd=info.path)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lifecycle.execute_wrap(self.root, slug, no_verify=True, no_commit=True)
        self.assertEqual(code, 2)
        self.assertIn("has changes not in HEAD", err.getvalue() + out.getvalue())

    def test_squash_merged_branch_wrap_succeeds_and_removes_worktree(self):
        from alongkit import lifecycle
        slug = self._setup_issue("merged-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "merged.txt"), "merged content\n")
        proc.git(["add", "merged.txt"], cwd=info.path)
        proc.git(["commit", "-m", "merged commit"], cwd=info.path)
        res = worktree.merge_worktree(self.root, slug)
        self.assertTrue(res.ok)
        proc.git(["commit", "-m", "squash merge worktree"], cwd=self.root)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lifecycle.execute_wrap(self.root, slug, no_verify=True, no_commit=True)
        self.assertEqual(code, 0, f"STDOUT:\n{out.getvalue()}\nSTDERR:\n{err.getvalue()}")
        self.assertFalse(os.path.isdir(info.path))
        branches = proc.git(["branch", "--list", f"along/{slug}"], cwd=self.root).lines()
        self.assertEqual(branches, [])

    def test_force_reason_with_unmerged_branch_succeeds_and_keeps_worktree(self):
        from alongkit import lifecycle
        slug = self._setup_issue("forced-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "unmerged.txt"), "unmerged\n")
        proc.git(["add", "unmerged.txt"], cwd=info.path)
        proc.git(["commit", "-m", "unmerged"], cwd=info.path)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lifecycle.execute_wrap(self.root, slug, no_verify=True, no_commit=True,
                                          force_reason="user accepts abandoning worktree")
        self.assertEqual(code, 0, f"STDOUT:\n{out.getvalue()}\nSTDERR:\n{err.getvalue()}")
        self.assertTrue(os.path.isdir(info.path))
        self.assertIn("Preserved worktree", out.getvalue())

    def test_doctor_reports_dangling_worktree_for_closed_issue(self):
        from alongkit.commands import doctor as doctor_cmd
        slug = self._setup_issue("zombie-wt")
        info = worktree.create_worktree(self.root, slug)
        ipath = os.path.join(self.root, ".along", "ISSUES", f"feat--{slug}.md")
        done_path = os.path.join(self.root, ".along", "ISSUES", "done", f"feat--{slug}.md")
        shutil.move(ipath, done_path)
        out = io.StringIO()
        with redirect_stdout(out):
            warnings = doctor_cmd._doctor_worktree_checks(self.root, 0)
        self.assertEqual(warnings, 1)
        self.assertIn("dangling worktree(s): zombie-wt", out.getvalue())

    def test_merge_prints_next_step(self):
        from alongkit.commands import worktree as wt_cmd
        slug = self._setup_issue("merge-msg-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "added.txt"), "hello\n")
        proc.git(["add", "added.txt"], cwd=info.path)
        proc.git(["commit", "-m", "add file"], cwd=info.path)
        out = io.StringIO()
        with redirect_stdout(out):
            rc = wt_cmd.handle_worktree_command(self.root, ["merge", slug])
        self.assertEqual(rc, 0)
        self.assertIn("are staged, not committed. Next: /along-commit", out.getvalue())

    def test_merge_ff_fast_forwards(self):
        from alongkit.commands import worktree as wt_cmd
        slug = self._setup_issue("merge-ff-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "ff.txt"), "fast-forward\n")
        proc.git(["add", "ff.txt"], cwd=info.path)
        proc.git(["commit", "-m", "ff commit"], cwd=info.path)
        tip = proc.git(["rev-parse", f"along/{slug}"], cwd=self.root).stdout.strip()
        out = io.StringIO()
        with redirect_stdout(out):
            rc = wt_cmd.handle_worktree_command(self.root, ["merge", slug, "--ff"])
        self.assertEqual(rc, 0)
        head = proc.git(["rev-parse", "HEAD"], cwd=self.root).stdout.strip()
        self.assertEqual(head, tip)
        self.assertTrue(proc.git(["diff", "--cached", "--quiet"], cwd=self.root).ok)
        self.assertNotIn("are staged, not committed", out.getvalue())

    def _registered(self, path: str) -> bool:
        listing = proc.git(["worktree", "list", "--porcelain"], cwd=self.root).stdout
        want = os.path.normcase(os.path.realpath(path))
        for line in listing.splitlines():
            if line.startswith("worktree ") and \
                    os.path.normcase(os.path.realpath(line.split(" ", 1)[1].strip())) == want:
                return True
        return False

    def _branch_exists(self, branch: str) -> bool:
        return proc.git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=self.root).ok

    def test_remove_after_merge_leaves_no_registration_or_branch(self):
        # [bug--worktree-start-remove-gaps] REQ-3
        from alongkit.commands import worktree as wt_cmd
        slug = self._setup_issue("rm-merged-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "m.txt"), "merged\n")
        proc.git(["add", "m.txt"], cwd=info.path)
        proc.git(["commit", "-m", "m"], cwd=info.path)
        with redirect_stdout(io.StringIO()):
            self.assertEqual(wt_cmd.handle_worktree_command(self.root, ["merge", slug, "--ff"]), 0)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(wt_cmd.handle_worktree_command(self.root, ["remove", slug]), 0)
        self.assertFalse(os.path.exists(info.path))
        self.assertFalse(self._registered(info.path))
        self.assertFalse(self._branch_exists(f"along/{slug}"))
        self.assertIn(f"Deleted merged branch 'along/{slug}'", out.getvalue())

    def test_remove_keeps_unmerged_branch_without_force(self):
        # [bug--worktree-start-remove-gaps] REQ-3
        slug = self._setup_issue("rm-unmerged-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "u.txt"), "unmerged\n")
        proc.git(["add", "u.txt"], cwd=info.path)
        proc.git(["commit", "-m", "u"], cwd=info.path)
        err = io.StringIO()
        with redirect_stdout(io.StringIO()), redirect_stderr(err):
            self.assertTrue(worktree.remove_worktree(self.root, slug, force=False))
        self.assertFalse(self._registered(info.path))
        self.assertTrue(self._branch_exists(f"along/{slug}"))
        self.assertIn(f"Kept branch 'along/{slug}'", err.getvalue())

    def test_remove_refuses_dirty_worktree_and_lists_paths(self):
        # [bug--worktree-start-remove-gaps] REQ-4
        from alongkit.commands import worktree as wt_cmd
        from alongkit.exceptions import CommandError
        slug = self._setup_issue("rm-dirty-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "work.txt"), "unsaved work\n")
        with self.assertRaises(CommandError) as ctx:
            wt_cmd.handle_worktree_command(self.root, ["remove", slug])
        self.assertIn("work.txt", str(ctx.exception))
        self.assertIn("--force", str(ctx.exception))
        self.assertTrue(os.path.isfile(os.path.join(info.path, "work.txt")))
        self.assertTrue(self._registered(info.path))
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertEqual(wt_cmd.handle_worktree_command(self.root, ["remove", slug, "--force"]), 0)
        self.assertFalse(os.path.exists(info.path))
        self.assertFalse(self._registered(info.path))

    def test_remove_ignores_dirty_projection(self):
        # [bug--worktree-start-remove-gaps] REQ-4: a compiled projection is not work of its own
        slug = self._setup_issue("rm-proj-wt")
        info = worktree.create_worktree(self.root, slug)
        board = os.path.join(info.path, ".along", "ISSUES.md")
        textio.write_text(board, textio.read_text(board) + "\n<!-- recompiled -->\n")
        self.assertEqual(worktree.uncommitted_paths(info.path), [])
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            self.assertTrue(worktree.remove_worktree(self.root, slug, force=False))
        self.assertFalse(os.path.exists(info.path))

    def test_merge_ff_and_squash_mutually_exclusive(self):
        from alongkit.commands import worktree as wt_cmd
        from alongkit.exceptions import CommandError
        with self.assertRaises(CommandError) as ctx:
            wt_cmd.handle_worktree_command(self.root, ["merge", "some-wt", "--ff", "--squash"])
        self.assertIn("mutually exclusive", str(ctx.exception))

    def test_close_blockers_staged_squash_message(self):
        slug = self._setup_issue("staged-wt")
        info = worktree.create_worktree(self.root, slug)
        textio.write_text(os.path.join(info.path, "staged.txt"), "staged content\n")
        proc.git(["add", "staged.txt"], cwd=info.path)
        proc.git(["commit", "-m", "staged commit"], cwd=info.path)
        self.assertTrue(worktree.merge_worktree(self.root, slug, strategy="squash").ok)
        blockers = worktree.close_blockers(self.root, slug)
        self.assertEqual(len(blockers), 1)
        self.assertIn("are staged but not committed", blockers[0])
        self.assertFalse(any("run 'along worktree merge" in b for b in blockers))

    def test_close_blockers_staged_squash_with_deletion(self):
        textio.write_text(os.path.join(self.root, "remove_me.txt"), "bye\n")
        proc.git(["add", "remove_me.txt"], cwd=self.root)
        proc.git(["commit", "-m", "add removable file"], cwd=self.root)
        slug = self._setup_issue("staged-del-wt")
        info = worktree.create_worktree(self.root, slug)
        proc.git(["rm", "remove_me.txt"], cwd=info.path)
        proc.git(["commit", "-m", "delete file"], cwd=info.path)
        self.assertTrue(worktree.merge_worktree(self.root, slug, strategy="squash").ok)
        blockers = worktree.close_blockers(self.root, slug)
        self.assertEqual(len(blockers), 1)
        self.assertIn("are staged but not committed", blockers[0])
        self.assertFalse(any("run 'along worktree merge" in b for b in blockers))


class TestDependencyLinksAreNotWork(_WorktreeIssueCase):
    """[bug--worktree-links-not-ignored-posix]: `node_modules/` in `.gitignore` matches a directory
    only, so git lists a symlink of that name as untracked."""

    LINKS = ("node_modules", ".venv", "packages/a/node_modules")

    def setUp(self):
        super().setUp()
        textio.write_text(os.path.join(self.root, ".gitignore"), "node_modules/\n.venv/\n.along/.session/\n")
        textio.write_text(os.path.join(self.root, "packages", "a", "index.js"), "1;\n")
        proc.git(["add", "."], cwd=self.root)
        proc.git(["commit", "-m", "ignore dependencies"], cwd=self.root)
        for rel in self.LINKS:
            textio.write_text(os.path.join(self.root, *rel.split("/"), "installed.txt"), "package\n")

    def create(self, slug: str):
        self._setup_issue(slug)
        info = worktree.create_worktree(self.root, slug)
        for rel in self.LINKS:
            self.assertTrue(is_link(os.path.join(info.path, *rel.split("/"))), rel)
        return info

    def status(self, path: str) -> list:
        return [line for line in proc.git(["status", "--porcelain"], cwd=path).lines() if line.strip()]

    def exclude_file(self) -> str:
        return os.path.join(self.root, ".git", "info", "exclude")

    def without_link_entries(self) -> None:
        """The state of a worktree created before the links were excluded."""
        kept = [line for line in textio.read_text(self.exclude_file()).splitlines() if not line.startswith("/")]
        textio.write_text(self.exclude_file(), "\n".join(kept) + "\n")

    def need_symlinks(self, path: str) -> None:
        if not os.path.islink(path):
            self.skipTest("this account creates junctions, which git ignores like directories")

    def test_new_worktree_lists_and_stages_no_link(self):
        info = self.create("clean-links")
        self.assertEqual(self.status(info.path), [])
        proc.git(["add", "-A"], cwd=info.path)
        self.assertEqual(self.status(info.path), [])
        lines = textio.read_text(self.exclude_file()).splitlines()
        self.assertLessEqual({"/node_modules", "/.venv", "/packages/a/node_modules"}, set(lines))

        # A second worktree adds nothing twice.
        self.create("clean-links-2")
        self.assertEqual(textio.read_text(self.exclude_file()).splitlines(), lines)

    def test_entries_are_compared_as_whole_lines(self):
        textio.write_text(self.exclude_file(), "/packages/a/node_modules\n# .along-worktree.json is ours")
        self.create("whole-lines")
        lines = textio.read_text(self.exclude_file()).splitlines()
        self.assertEqual(lines[:2], ["/packages/a/node_modules", "# .along-worktree.json is ours"])
        self.assertEqual([lines.count(e) for e in ("/node_modules", ".along-worktree.json", "/packages/a/node_modules")],
                         [1, 1, 1])

    def test_pattern_matches_only_the_named_folder(self):
        names = ["a [b]", "ab"] if os.name == "nt" else ["a [b]*?", "ab", "end "]
        patterns = [worktree._link_exclude_pattern(f"packages/{name}") for name in names]
        textio.write_text(self.exclude_file(), "\n".join(p for p, n in zip(patterns, names) if n != "ab") + "\n")
        for name in names:
            path = os.path.join(self.root, "packages", name)
            ignored = proc.git(["check-ignore", "-q", "--", path], cwd=self.root).ok
            self.assertEqual(ignored, name != "ab", name)

    def test_links_of_an_older_worktree_are_not_uncommitted_work(self):
        info = self.create("old-links")
        self.without_link_entries()
        self.assertEqual(worktree.uncommitted_paths(info.path), [])
        self.assertEqual(worktree.close_blockers(self.root, "old-links"), [])

        self.need_symlinks(os.path.join(info.path, "node_modules"))
        self.assertEqual(len(self.status(info.path)), len(self.LINKS))
        textio.write_text(os.path.join(info.path, "work.txt"), "work\n")
        self.assertEqual(worktree.uncommitted_paths(info.path), ["work.txt"])
        self.assertIn("1 uncommitted change(s)", worktree.close_blockers(self.root, "old-links")[0])

    def test_staged_link_is_reported(self):
        info = self.create("staged-link")
        self.need_symlinks(os.path.join(info.path, "node_modules"))
        self.without_link_entries()
        proc.git(["add", "node_modules"], cwd=info.path)
        self.assertEqual(worktree.uncommitted_paths(info.path), ["node_modules"])
        self.assertIn("1 uncommitted change(s)", worktree.close_blockers(self.root, "staged-link")[0])

    def test_unreadable_worktree_is_not_clean(self):
        info = self.create("broken")
        os.remove(os.path.join(info.path, ".git"))
        textio.write_text(os.path.join(info.path, ".git"), "gitdir: nowhere\n")
        self.assertIn("cannot read the state of", worktree.close_blockers(self.root, "broken")[0])
        self.assertIn("git status failed", worktree.uncommitted_paths(info.path)[0])

    def test_own_file_in_place_of_a_link_is_reported(self):
        info = self.create("own-file")
        self.without_link_entries()
        worktree.unlink_directory(os.path.join(info.path, ".venv"))
        textio.write_text(os.path.join(info.path, ".venv"), "not a link\n")
        self.assertEqual(worktree.uncommitted_paths(info.path), [".venv"])
        self.assertIn("1 uncommitted change(s)", worktree.close_blockers(self.root, "own-file")[0])

    def test_changed_file_with_a_one_letter_name_is_reported(self):
        textio.write_text(os.path.join(self.root, "a"), "1\n")
        proc.git(["add", "a"], cwd=self.root)
        proc.git(["commit", "-m", "a"], cwd=self.root)
        info = self.create("short-name")
        textio.write_text(os.path.join(info.path, "a"), "2\n")
        self.assertEqual(worktree.uncommitted_paths(info.path), ["a"])
        self.assertIn("1 uncommitted change(s)", worktree.close_blockers(self.root, "short-name")[0])

    def test_merge_commit_and_wrap_need_no_force(self):
        from alongkit import lifecycle
        for slug, old in (("wrap-links", False), ("wrap-old-links", True)):
            with self.subTest(slug=slug):
                info = self.create(slug)
                textio.write_text(os.path.join(info.path, slug + ".txt"), "feature\n")
                proc.git(["add", "-A"], cwd=info.path)
                proc.git(["commit", "-m", "work"], cwd=info.path)
                self.assertTrue(worktree.merge_worktree(self.root, slug, strategy="squash").ok)
                proc.git(["commit", "-m", "merge"], cwd=self.root)
                self.assertNotIn("node_modules", proc.git(["ls-files"], cwd=self.root).stdout)
                if old:
                    self.without_link_entries()
                out = io.StringIO()
                with redirect_stdout(out), redirect_stderr(out):
                    code = lifecycle.execute_wrap(self.root, slug, no_verify=True, no_commit=True)
                self.assertEqual(code, 0, out.getvalue())
                self.assertFalse(os.path.exists(info.path))
                for rel in self.LINKS:
                    self.assertTrue(os.path.isfile(os.path.join(self.root, *rel.split("/"), "installed.txt")), rel)

    def test_remove_needs_no_force(self):
        info = self.create("remove-links")
        self.without_link_entries()
        with redirect_stdout(io.StringIO()):
            self.assertTrue(worktree.remove_worktree(self.root, "remove-links", force=False))
        self.assertFalse(os.path.exists(info.path))
        self.assertTrue(os.path.isfile(os.path.join(self.root, ".venv", "installed.txt")))

    def test_source_folder_named_env_is_neither_linked_nor_hidden(self):
        textio.write_text(os.path.join(self.root, "env", "settings.py"), "DEBUG = 1\n")
        textio.write_text(os.path.join(self.root, "venv", "pyvenv.cfg"), "home = x\n")
        err = io.StringIO()
        with redirect_stderr(err):
            info = self.create("env-sources")
        self.assertFalse(os.path.lexists(os.path.join(info.path, "env")))
        self.assertIn("env/ is not linked", err.getvalue())
        self.assertIn("?? env/", self.status(self.root))
        self.assertTrue(is_link(os.path.join(info.path, "venv")))  # a real virtual environment

        with open(os.path.join(self.root, ".gitignore"), "a", encoding="utf-8") as handle:
            handle.write("env/\n")
        self.assertTrue(is_link(os.path.join(self.create("env-ignored").path, "env")))

    @unittest.skipUnless(os.name == "nt", "directory junctions exist on Windows only")
    def test_junctions(self):
        with mock.patch.object(worktree.os, "symlink", side_effect=OSError("no privilege")):
            info = self.create("junctions")
        self.without_link_entries()
        self.assertFalse(os.path.islink(os.path.join(info.path, "node_modules")))
        self.assertEqual(worktree.uncommitted_paths(info.path), [])
        self.assertEqual(worktree.close_blockers(self.root, "junctions"), [])


class TestWrapInsideWorktree(unittest.TestCase):
    """[bug--worktree-lifecycle-context-gaps] REQ-2: wrap redirect inside an Along worktree."""

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-test-wt-wrap-", test=self)
        proc.git(["init"], cwd=self.root)
        proc.git(["config", "user.name", "Test Committer"], cwd=self.root)
        proc.git(["config", "user.email", "test@example.com"], cwd=self.root)
        proc.git(["config", "commit.gpgSign", "false"], cwd=self.root)
        proc.git(["add", "."], cwd=self.root)
        proc.git(["commit", "-m", "init"], cwd=self.root)

    def tearDown(self):
        try:
            os.chdir(REPO_ROOT)
        except OSError:
            pass
        wt_dir = os.path.join(self.root, ".along", "worktrees")
        if os.path.isdir(wt_dir):
            for item in os.listdir(wt_dir):
                worktree.unlink_environment(os.path.join(wt_dir, item))

    def test_wrap_inside_worktree_redirects(self):
        from alongkit import lifecycle
        slug = "redirect-wt"
        info = worktree.create_worktree(self.root, slug)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = lifecycle.execute_wrap(info.path, slug, dry_run=True)
        self.assertEqual(code, 2)
        stderr = err.getvalue()
        self.assertIn("Wrap must run in the primary repository", stderr)
        self.assertIn(repo.canonical_path(self.root), stderr)
        self.assertIn(f"along worktree merge {slug}", stderr)
        self.assertNotIn("no plan recorded", stderr)

    def test_primary_of_none_for_primary_plain_and_submodule(self):
        self.assertIsNone(worktree.primary_of(self.root))

        plain = hermetic.make_repo_fixture(prefix="along-test-plain-git-", test=self)
        proc.git(["init"], cwd=plain)
        self.assertIsNone(worktree.primary_of(plain))

        sub_dir = os.path.join(self.root, "packages", "app-submodule")
        os.makedirs(sub_dir, exist_ok=True)
        sub_git_dir = os.path.join(self.root, ".git", "modules", "packages", "app-submodule")
        os.makedirs(sub_git_dir, exist_ok=True)
        textio.write_text(os.path.join(sub_git_dir, "config"), "[core]\n\trepositoryformatversion = 0\n")
        rel_gitdir = os.path.relpath(sub_git_dir, sub_dir)
        textio.write_text(os.path.join(sub_dir, ".git"), f"gitdir: {rel_gitdir}\n")
        self.assertIsNone(worktree.primary_of(sub_dir))

    def test_primary_of_returns_primary_for_along_worktree(self):
        info = worktree.create_worktree(self.root, "nested-src-wt")
        nested = os.path.join(info.path, "src")
        os.makedirs(nested, exist_ok=True)
        self.assertEqual(
            os.path.normcase(repo.canonical_path(worktree.primary_of(nested))),
            os.path.normcase(repo.canonical_path(self.root)),
        )


if __name__ == "__main__":
    unittest.main()
