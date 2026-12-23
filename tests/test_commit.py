#!/usr/bin/env python3
"""
tests/test_commit.py - Comprehensive tests for along-commit and issue binding.

Covers REQ-1 through REQ-6 of bug--commit-binds-arbitrary-active-issue:
- REQ-1: Explicit --issue / -i flag.
- REQ-2: Deterministic resolution priority (explicit -> branch -> single in-progress -> refuse).
- REQ-3: Read from SSOT entity files (.along/ISSUES/*.md), not derived ISSUES.md.
- REQ-4: No accidental alphabetical binding when multiple in-progress issues exist.
- REQ-5: Shared format_board_entry and parse_board_entry round-trip.
- REQ-6: Zero, one, multiple in-progress issues, and strict mode.
"""

import io
import os
import sys
import unittest
from contextlib import redirect_stderr

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import along_commit
from alongkit import entities, proc, textio
from tests.hermetic import repo_fixture

SAMPLE_ISSUE_TEMPLATE = """---
protocol: along
protocol_version: "2.2.8"
slug: {slug}
type: {itype}
status: {status}
priority: {priority}
created: 2026-09-01
updated: 2026-09-01
agent: test-suite
tags: [fixture]
---

# {title}

Description for {slug}.
"""


class TestAlongCommitResolution(unittest.TestCase):
    """Hermetic tests for deterministic issue resolution from SSOT."""

    def _write_issue(self, root: str, slug: str, itype: str = "feat",
                     status: str = "open", priority: str = "medium") -> str:
        sdir = os.path.join(root, ".along", "ISSUES")
        os.makedirs(sdir, exist_ok=True)
        fname = f"{itype}--{slug}.md"
        fpath = os.path.join(sdir, fname)
        textio.write_text(
            fpath,
            SAMPLE_ISSUE_TEMPLATE.format(
                slug=slug,
                itype=itype,
                status=status,
                priority=priority,
                title=slug.replace("-", " ").title(),
            )
        )
        return fpath

    def test_01_board_entry_roundtrip(self):
        """REQ-5: format_board_entry and parse_board_entry produce and consume the same format."""
        entry = entities.format_board_entry("feat", "new-feature", done=False)
        self.assertEqual(entry, "- [ ] `(feat)` [new-feature](ISSUES/feat--new-feature.md)")
        parsed = entities.parse_board_entry(entry)
        self.assertIsNotNone(parsed)
        self.assertEqual(parsed["type"], "feat")
        self.assertEqual(parsed["slug"], "new-feature")
        self.assertFalse(parsed["done"])
        self.assertEqual(parsed["link"], "ISSUES/feat--new-feature.md")

        done_entry = entities.format_board_entry("bug", "fix-leak", done=True)
        self.assertEqual(done_entry, "- [x] `(bug)` [fix-leak](ISSUES/done/bug--fix-leak.md)")
        parsed_done = entities.parse_board_entry(done_entry)
        self.assertIsNotNone(parsed_done)
        self.assertEqual(parsed_done["type"], "bug")
        self.assertEqual(parsed_done["slug"], "fix-leak")
        self.assertTrue(parsed_done["done"])

    def test_02_explicit_issue_valid(self):
        """REQ-1: Explicit --issue / -i binds directly to the named issue."""
        with repo_fixture(prefix="commit-explicit-") as root:
            self._write_issue(root, "first-issue", itype="bug", status="open")
            self._write_issue(root, "second-issue", itype="feat", status="in-progress")

            iss, warnings = entities.resolve_active_issue(root, explicit_slug="first-issue")
            self.assertIsNotNone(iss)
            self.assertEqual(iss["slug"], "first-issue")
            self.assertEqual(iss["type"], "bug")
            self.assertEqual(len(warnings), 0)

            iss_canon, _ = entities.resolve_active_issue(root, explicit_slug="feat--second-issue")
            self.assertIsNotNone(iss_canon)
            self.assertEqual(iss_canon["slug"], "second-issue")

    def test_03_explicit_issue_unknown_rejected(self):
        """REQ-6: Unknown explicit slug is rejected and raises in strict mode."""
        with repo_fixture(prefix="commit-unknown-") as root:
            iss, warnings = entities.resolve_active_issue(root, explicit_slug="nonexistent-slug", strict=False)
            self.assertIsNone(iss)
            self.assertTrue(any("Unknown issue slug" in w for w in warnings))

            with self.assertRaises(ValueError) as ctx:
                entities.resolve_active_issue(root, explicit_slug="nonexistent-slug", strict=True)
            self.assertIn("nonexistent-slug", str(ctx.exception))

    def test_04_single_in_progress_auto_binds(self):
        """REQ-2, REQ-6: Exactly one in-progress issue binds automatically."""
        with repo_fixture(prefix="commit-single-") as root:
            task_path = os.path.join(root, ".along", "ISSUES", "task--fixture-sample-task.md")
            if os.path.exists(task_path):
                os.remove(task_path)

            self._write_issue(root, "aaa-open-task", itype="task", status="open")
            self._write_issue(root, "zzz-in-progress-fix", itype="bug", status="in-progress")

            iss, warnings = entities.resolve_active_issue(root, branch_name="main")
            self.assertIsNotNone(iss)
            self.assertEqual(iss["slug"], "zzz-in-progress-fix")
            self.assertEqual(iss["type"], "bug")

    def test_05_multiple_in_progress_does_not_guess(self):
        """REQ-4, REQ-6: Multiple in-progress issues do NOT pick alphabetically first."""
        with repo_fixture(prefix="commit-multi-") as root:
            task_path = os.path.join(root, ".along", "ISSUES", "task--fixture-sample-task.md")
            if os.path.exists(task_path):
                os.remove(task_path)

            self._write_issue(root, "alpha-task", itype="feat", status="in-progress")
            self._write_issue(root, "beta-task", itype="bug", status="in-progress")

            iss, warnings = entities.resolve_active_issue(root, branch_name="main", strict=False)
            self.assertIsNone(iss)
            self.assertTrue(any("Multiple in-progress issues found" in w for w in warnings))
            self.assertTrue(any("alpha-task" in w and "beta-task" in w for w in warnings))

            with self.assertRaises(ValueError) as ctx:
                entities.resolve_active_issue(root, branch_name="main", strict=True)
            self.assertIn("multiple in-progress issues", str(ctx.exception).lower())

    def test_06_zero_in_progress_does_not_guess(self):
        """REQ-2: Zero in-progress issues do NOT guess from open issues."""
        with repo_fixture(prefix="commit-zero-") as root:
            task_path = os.path.join(root, ".along", "ISSUES", "task--fixture-sample-task.md")
            if os.path.exists(task_path):
                os.remove(task_path)

            self._write_issue(root, "open-task-one", itype="task", status="open")
            self._write_issue(root, "open-task-two", itype="feat", status="open")

            iss, warnings = entities.resolve_active_issue(root, branch_name="main", strict=False)
            self.assertIsNone(iss)
            self.assertTrue(any("No in-progress issue found" in w for w in warnings))

            with self.assertRaises(ValueError):
                entities.resolve_active_issue(root, branch_name="main", strict=True)

    def test_07_branch_name_matches_in_progress(self):
        """REQ-2: Git branch encoding a slug resolves to that issue even with multiple in-progress."""
        with repo_fixture(prefix="commit-branch-") as root:
            task_path = os.path.join(root, ".along", "ISSUES", "task--fixture-sample-task.md")
            if os.path.exists(task_path):
                os.remove(task_path)

            self._write_issue(root, "alpha-feature", itype="feat", status="in-progress")
            self._write_issue(root, "beta-bugfix", itype="bug", status="in-progress")

            iss, warnings = entities.resolve_active_issue(root, branch_name="feat/alpha-feature")
            self.assertIsNotNone(iss)
            self.assertEqual(iss["slug"], "alpha-feature")

            iss_b, warnings_b = entities.resolve_active_issue(root, branch_name="bug--beta-bugfix")
            self.assertIsNotNone(iss_b)
            self.assertEqual(iss_b["slug"], "beta-bugfix")

    def test_08_format_commit_message(self):
        """Format commit message preserves conventional commits or prefixes correctly."""
        iss = {"type": "bug", "slug": "leak-fix"}
        msg = along_commit.format_commit_message("close file handles", iss)
        self.assertEqual(msg, "fix: close file handles (refs #leak-fix)")

        iss_feat = {"type": "feat", "slug": "new-ui"}
        msg_conv = along_commit.format_commit_message("feat(ui): add button", iss_feat)
        self.assertEqual(msg_conv, "feat(ui): add button (refs #new-ui)")

        msg_no_issue = along_commit.format_commit_message("clean up whitespace", None)
        self.assertEqual(msg_no_issue, "clean up whitespace")

        msg_conv_no_issue = along_commit.format_commit_message("docs: update readme", None)
        self.assertEqual(msg_conv_no_issue, "docs: update readme")

    def test_09_slug_in_prose_still_gets_binding(self):
        """A slug named in prose is not a binding [bug--along-commit-drops-issue-binding]."""
        iss = {"type": "feat", "slug": "rule-packs"}
        msg = along_commit.format_commit_message("feat: finish feat--rule-packs and rule-packs docs", iss)
        self.assertTrue(msg.endswith("(refs #rule-packs)"))

        bound = along_commit.format_commit_message("feat: finish it (refs #rule-packs)", iss)
        self.assertEqual(bound, "feat: finish it (refs #rule-packs)")

        bracket = along_commit.format_commit_message("feat: finish it [feat--rule-packs]", iss)
        self.assertEqual(bracket, "feat: finish it [feat--rule-packs]")


class TestAlongCommitStaging(unittest.TestCase):
    """Tests for selective staging, --all, --paths, and push failure."""

    def _init_git_repo(self, root: str):
        proc.git(["init"], cwd=root)
        proc.git(["config", "user.name", "Test Agent"], cwd=root)
        proc.git(["config", "user.email", "test@example.com"], cwd=root)
        init_file = os.path.join(root, "init.txt")
        textio.write_text(init_file, "init")
        proc.git(["add", "init.txt"], cwd=root)
        proc.git(["commit", "-m", "initial commit"], cwd=root)

    def test_09_staged_only_commit_leaves_untracked_alone(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            a_path = os.path.join(root, "file_a.txt")
            b_path = os.path.join(root, "file_b.txt")
            textio.write_text(a_path, "content a")
            textio.write_text(b_path, "content b")
            proc.git(["add", "file_a.txt"], cwd=root)

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                along_commit.main(["test commit a", "-n", "--reason", "fixture"])
            finally:
                os.chdir(orig_cwd)

            status = proc.git(["status", "--porcelain", "-u"], cwd=root)
            self.assertNotIn("file_a.txt", status.stdout)
            self.assertIn("?? file_b.txt", status.stdout)

    def test_10_all_flag_stages_entire_tree(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            c_path = os.path.join(root, "file_c.txt")
            d_path = os.path.join(root, "file_d.txt")
            textio.write_text(c_path, "content c")
            textio.write_text(d_path, "content d")

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                along_commit.main(["test commit all", "-a", "-n", "--reason", "fixture"])
            finally:
                os.chdir(orig_cwd)

            status = proc.git(["status", "--porcelain", "-u"], cwd=root)
            self.assertNotIn("file_c.txt", status.stdout)
            self.assertNotIn("file_d.txt", status.stdout)

    def test_11_paths_stages_designated_files(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            e_path = os.path.join(root, "file_e.txt")
            f_path = os.path.join(root, "file_f.txt")
            textio.write_text(e_path, "content e")
            textio.write_text(f_path, "content f")

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                along_commit.main(["test commit e", "--paths", "file_e.txt", "-n", "--reason", "fixture"])
            finally:
                os.chdir(orig_cwd)

            status = proc.git(["status", "--porcelain", "-u"], cwd=root)
            self.assertNotIn("file_e.txt", status.stdout)
            self.assertIn("?? file_f.txt", status.stdout)

    def _commit_paths(self, root: str, *paths: str):
        orig_cwd = os.getcwd()
        try:
            os.chdir(root)
            along_commit.main(["chore: drop init", "--paths", *paths, "-n", "--reason", "fixture"])
        finally:
            os.chdir(orig_cwd)

    def test_12a_paths_commit_a_staged_deletion(self):
        # [debt--commit-deletions-dead-escalation] REQ-1: `git rm` first, then --paths names it.
        with repo_fixture() as root:
            self._init_git_repo(root)
            proc.git(["rm", "-q", "init.txt"], cwd=root)
            self._commit_paths(root, "init.txt")
            self.assertEqual(proc.git(["ls-tree", "--name-only", "HEAD"], cwd=root).stdout.strip(), "")
            self.assertEqual(proc.git(["diff", "--cached", "--name-only"], cwd=root).stdout.strip(), "")

    def test_12b_paths_commit_a_deletion_from_disk(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            os.remove(os.path.join(root, "init.txt"))
            self._commit_paths(root, "init.txt")
            self.assertEqual(proc.git(["ls-tree", "--name-only", "HEAD"], cwd=root).stdout.strip(), "")

    def test_12c_paths_misspelled_still_fails_in_git(self):
        # REQ-2
        with repo_fixture() as root:
            self._init_git_repo(root)
            err = io.StringIO()
            with redirect_stderr(err), self.assertRaises(SystemExit) as ctx:
                self._commit_paths(root, "inti.txt")
            self.assertNotEqual(ctx.exception.code, 0)
            self.assertIn("did not match any files", err.getvalue())
            self.assertIn("init.txt", proc.git(["ls-tree", "--name-only", "HEAD"], cwd=root).stdout)

    def test_12_nothing_staged_aborts_with_error(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            g_path = os.path.join(root, "file_g.txt")
            textio.write_text(g_path, "content g")

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                with self.assertRaises(SystemExit) as ctx:
                    along_commit.main(["test commit nothing staged", "-n", "--reason", "fixture"])
                self.assertEqual(ctx.exception.code, 1)
            finally:
                os.chdir(orig_cwd)

    def test_14_commit_consumes_completion_token(self):
        """[bug--commit-blocked-after-wrap] REQ-6: the commit uses up the wrap's token."""
        from unittest import mock
        from alongkit import session
        with repo_fixture() as root:
            self._init_git_repo(root)
            issue = os.path.join(root, ".along", "ISSUES", "done", "bug--work.md")
            os.makedirs(os.path.dirname(issue), exist_ok=True)
            textio.write_text(issue, SAMPLE_ISSUE_TEMPLATE.format(
                slug="work", itype="bug", status="done", priority="high", title="Work"))
            textio.write_text(os.path.join(root, "file_t.txt"), "content t")
            key = session.session_key("generic", "sess-t")
            session.save_binding(root, key, {"slug": None, "completed": [
                {"slug": "work", "approved_at": None, "wrapped_at": session._utc_now_iso()}]})
            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                with mock.patch.dict(os.environ, {"ALONG_SESSION_ID": "sess-t"}):
                    along_commit.main(["fix: t", "-i", "bug--work", "--paths", "file_t.txt", "-n", "--reason", "fixture"])
            finally:
                os.chdir(orig_cwd)
            self.assertEqual(session.completion_tokens(root, key), [])
            self.assertIn("refs #work", proc.git(["log", "-1", "--format=%s"], cwd=root).stdout)

    def test_13_push_failure_exits_nonzero(self):
        with repo_fixture() as root:
            self._init_git_repo(root)
            h_path = os.path.join(root, "file_h.txt")
            textio.write_text(h_path, "content h")
            proc.git(["add", "file_h.txt"], cwd=root)

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                with self.assertRaises(SystemExit) as ctx:
                    along_commit.main(["test commit with push", "-p", "-n", "--reason", "fixture"])
                self.assertNotEqual(ctx.exception.code, 0)
            finally:
                os.chdir(orig_cwd)

    def test_15_index_scoped_projection_sync_ignores_dirty_worktree_issues(self):
        """REQ-4, REQ-5: along_commit compiles ISSUES.md from Git index, ignoring untracked/unstaged issues."""
        import shutil
        import tempfile
        from alongkit import gitgates

        valid_done_issue = (
            "---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: clean-done\n"
            "type: bug\nstatus: done\ncompleted: 2026-12-06\npriority: high\n"
            "created: 2026-12-06\nupdated: 2026-12-06\nagent: test\ntags: [ci]\n"
            "verify:\n  tests: none\n  reason: fixture\n  tracked_by: feat--tracked-open\n---\n\n"
            "# Clean Done Issue\n\nFixed bug.\n\n## Requirements\n- REQ-1: System MUST pass.\n\n"
            "## Acceptance Criteria\n- [x] Verified clean.\n"
        )
        valid_open_issue = (
            "---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: tracked-open\n"
            "type: feat\nstatus: open\npriority: medium\n"
            "created: 2026-12-06\nupdated: 2026-12-06\nagent: test\ntags: [ci]\n---\n\n"
            "# Tracked Open Issue\n\nContext.\n\n## Requirements\n- REQ-1: System MUST work.\n\n"
            "## Acceptance Criteria\n- [ ] Pending work.\n"
        )

        with tempfile.TemporaryDirectory(prefix="commit-idx-proj-") as root:
            self._init_git_repo(root)
            issues_dir = os.path.join(root, ".along", "ISSUES")
            done_dir = os.path.join(issues_dir, "done")
            os.makedirs(done_dir, exist_ok=True)
            textio.write_text(os.path.join(issues_dir, "feat--tracked-open.md"), valid_open_issue)
            entities.sync_issues_board(root)
            proc.git(["add", ".along"], cwd=root)
            proc.git(["commit", "-m", "chore(along): baseline issues"], cwd=root)

            # Stage a completed issue while ALSO polluting working tree ISSUES.md with an untracked issue
            done_path = os.path.join(done_dir, "bug--clean-done.md")
            untracked_path = os.path.join(issues_dir, "feat--untracked-wip.md")
            textio.write_text(done_path, valid_done_issue)
            textio.write_text(
                untracked_path,
                valid_open_issue.replace("slug: tracked-open", "slug: untracked-wip"),
            )
            entities.sync_issues_board(root)
            self.assertIn("untracked-wip", textio.read_text(os.path.join(root, ".along", "ISSUES.md")))

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                along_commit.main([
                    "fix: complete clean-done",
                    "-i", "bug--clean-done",
                    "--paths", ".along/ISSUES/done/bug--clean-done.md",
                ])
            finally:
                os.chdir(orig_cwd)

            # Untracked file on disk must remain untouched
            self.assertTrue(os.path.isfile(untracked_path))
            # Committed HEAD:.along/ISSUES.md must include clean-done and NOT untracked-wip
            committed_board = proc.git(["show", "HEAD:.along/ISSUES.md"], cwd=root).stdout
            self.assertIn("clean-done", committed_board)
            self.assertNotIn("untracked-wip", committed_board)

            # Export HEAD into a clean checkout and verify check_ci passes with 0 violations
            clean_dir = tempfile.mkdtemp(prefix="commit-clean-ci-")
            try:
                proc.git(["clone", root, clean_dir], cwd=root, check=True)
                ci_violations = gitgates.check_ci(clean_dir, "HEAD^..HEAD", links=False)
                self.assertEqual(ci_violations, [])
            finally:
                shutil.rmtree(clean_dir, ignore_errors=True)

    def test_16_unified_pre_commit_blocks_conflict_markers(self):
        """REQ-5: along_commit without -n blocks conflict markers via gitgates.check_pre_commit()."""
        import tempfile

        valid_issue = (
            "---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: active-work\n"
            "type: bug\nstatus: in-progress\npriority: high\n"
            "created: 2026-12-06\nupdated: 2026-12-06\nagent: test\ntags: [ci]\n"
            "verify:\n  tests: none\n  reason: fixture\n  tracked_by: debt--later\n---\n\n"
            "# Active Work\n\nContext.\n\n## Requirements\n- REQ-1: System MUST work.\n\n"
            "## Acceptance Criteria\n- [ ] Work.\n"
        )
        debt_issue = (
            "---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: later\n"
            "type: debt\nstatus: open\npriority: low\n"
            "created: 2026-12-06\nupdated: 2026-12-06\nagent: test\ntags: [ci]\n---\n\n"
            "# Later Debt\n\nContext.\n\n## Requirements\n- REQ-1: Add tests.\n\n"
            "## Acceptance Criteria\n- [ ] Add tests.\n"
        )

        with tempfile.TemporaryDirectory(prefix="commit-conflict-") as root:
            self._init_git_repo(root)
            issues_dir = os.path.join(root, ".along", "ISSUES")
            os.makedirs(issues_dir, exist_ok=True)
            textio.write_text(os.path.join(issues_dir, "bug--active-work.md"), valid_issue)
            textio.write_text(os.path.join(issues_dir, "debt--later.md"), debt_issue)
            entities.sync_issues_board(root)
            proc.git(["add", ".along"], cwd=root)
            proc.git(["commit", "-m", "chore(along): setup"], cwd=root)

            bad_doc = os.path.join(root, "NOTES.md")
            textio.write_text(bad_doc, "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> branch\n")

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                with self.assertRaises(SystemExit) as ctx:
                    along_commit.main(["docs: bad merge", "-i", "bug--active-work", "--paths", "NOTES.md"])
                self.assertNotEqual(ctx.exception.code, 0)
            finally:
                os.chdir(orig_cwd)

    def _bad_ref_issue(self) -> str:
        return (
            "---\nprotocol: along\nprotocol_version: \"4.9.1\"\nslug: bad-ref\n"
            "type: bug\nstatus: in-progress\npriority: high\n"
            "created: 2026-12-18\nupdated: 2026-12-18\nagent: test\ntags: [gates]\n"
            "blocked_by: [feat--missing]\n---\n\n"
            "# Bad Ref\n\nReproduces a missing blocked_by entity reference.\n\n"
            "## Requirements\n- REQ-1: Gate rejects missing reference.\n\n"
            "## Acceptance Criteria\n- [ ] Rejected by pre-commit gate.\n"
        )

    def test_15_abort_report_is_last_block_when_piped(self):
        import subprocess
        import tempfile

        with repo_fixture() as root, tempfile.TemporaryDirectory(prefix="along-home-") as along_home:
            self._init_git_repo(root)
            entities.sync_issues_board(root)
            proc.git(["add", ".along"], cwd=root)
            proc.git(["commit", "-m", "chore(along): baseline"], cwd=root)

            issue_rel = ".along/ISSUES/bug--bad-ref.md"
            textio.write_text(os.path.join(root, issue_rel), self._bad_ref_issue())

            env = dict(os.environ, ALONG_HOME=along_home)
            env.pop("PYTHONUNBUFFERED", None)
            res = subprocess.run(
                [sys.executable, os.path.join(SCRIPTS_DIR, "along_commit.py"),
                 "fix: x", "-i", "bug--bad-ref", "--paths", issue_rel],
                cwd=root,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                env=env,
                check=False,
            )

            self.assertEqual(res.returncode, 1, res.stdout)
            lines = [ln for ln in res.stdout.splitlines() if ln.strip()]
            self.assertEqual(lines[-1], "Commit aborted due to pre-commit quality gate violations.", res.stdout)
            report_idx = next(
                (i for i, ln in enumerate(lines) if ln.startswith("[Along gates] Pre-Commit Quality Gate:")),
                None,
            )
            self.assertIsNotNone(report_idx, res.stdout)
            arrow_indices = [i for i, ln in enumerate(lines) if ln.startswith("->")]
            self.assertTrue(arrow_indices, res.stdout)
            self.assertTrue(all(i < report_idx for i in arrow_indices), res.stdout)

    def test_16_abort_restores_index(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        with repo_fixture() as root, tempfile.TemporaryDirectory(prefix="along-home-") as along_home:
            self._init_git_repo(root)
            entities.sync_issues_board(root)
            proc.git(["add", ".along"], cwd=root)
            proc.git(["commit", "-m", "chore(along): baseline"], cwd=root)

            textio.write_text(os.path.join(root, "pre.txt"), "pre-staged\n")
            proc.git(["add", "pre.txt"], cwd=root)
            before_staged = proc.git(["diff", "--cached", "--name-only"], cwd=root).stdout.splitlines()
            before_subject = proc.git(["log", "-1", "--format=%s"], cwd=root).stdout.strip()
            self.assertEqual(before_staged, ["pre.txt"])

            issue_rel = ".along/ISSUES/bug--bad-ref.md"
            textio.write_text(os.path.join(root, issue_rel), self._bad_ref_issue())

            orig_cwd = os.getcwd()
            err = io.StringIO()
            try:
                os.chdir(root)
                with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                        with self.assertRaises(SystemExit) as ctx:
                            along_commit.main(["fix: x", "-i", "bug--bad-ref", "--paths", "pre.txt", issue_rel])
                self.assertEqual(ctx.exception.code, 1)
            finally:
                os.chdir(orig_cwd)

            self.assertIn("Commit aborted due to pre-commit quality gate violations.", err.getvalue())
            after_staged = proc.git(["diff", "--cached", "--name-only"], cwd=root).stdout.splitlines()
            after_subject = proc.git(["log", "-1", "--format=%s"], cwd=root).stdout.strip()
            self.assertEqual(after_staged, before_staged)
            self.assertEqual(after_subject, before_subject)

    def test_17_paths_refuses_foreign_staged_file(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        with repo_fixture() as root, tempfile.TemporaryDirectory(prefix="along-home-") as along_home:
            self._init_git_repo(root)
            textio.write_text(os.path.join(root, "a.txt"), "alpha\n")
            textio.write_text(os.path.join(root, "b.txt"), "beta\n")
            proc.git(["add", "a.txt"], cwd=root)
            before_head = proc.git(["rev-parse", "HEAD"], cwd=root).stdout.strip()

            orig_cwd = os.getcwd()
            err = io.StringIO()
            try:
                os.chdir(root)
                with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}):
                    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
                        with self.assertRaises(SystemExit) as ctx:
                            along_commit.main(["test b", "--paths", "b.txt", "-n", "--reason", "fixture"])
                self.assertEqual(ctx.exception.code, 1)
            finally:
                os.chdir(orig_cwd)

            self.assertIn("a.txt", err.getvalue())
            self.assertIn("--paths", err.getvalue())
            self.assertEqual(proc.git(["rev-parse", "HEAD"], cwd=root).stdout.strip(), before_head)
            self.assertEqual(proc.git(["diff", "--cached", "--name-only"], cwd=root).stdout.splitlines(), ["a.txt"])

    def test_18_paths_commit_contains_only_named_and_projection(self):
        import contextlib
        import io
        import tempfile
        from unittest import mock

        with repo_fixture() as root, tempfile.TemporaryDirectory(prefix="along-home-") as along_home:
            self._init_git_repo(root)
            textio.write_text(os.path.join(root, "b.txt"), "beta\n")

            orig_cwd = os.getcwd()
            try:
                os.chdir(root)
                with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}):
                    with contextlib.redirect_stdout(io.StringIO()):
                        along_commit.main(["test b", "--paths", "b.txt", "-n", "--reason", "fixture"])
            finally:
                os.chdir(orig_cwd)

            committed = [ln.strip() for ln in proc.git(["show", "--name-only", "--format=", "HEAD"], cwd=root).stdout.splitlines() if ln.strip()]
            self.assertEqual(committed, ["b.txt"])


if __name__ == "__main__":
    unittest.main()

