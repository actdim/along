#!/usr/bin/env python3
"""
tests/test_history_entries.py - Tests for typed HISTORY.md entries, CHANGELOG journal block,
closeout legacy preservation, and along-history-sync --gaps report.
[feat--history-typed-entries]
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import unittest

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import hermetic
from alongkit import closeout, entities, history, lifecycle, proc, textio
from alongkit.version import CURRENT_PROTOCOL_VERSION

REPO_ROOT = os.path.dirname(TESTS_DIR)
ALONG_EXEC = os.path.join(REPO_ROOT, "scripts", "along_exec.py")
HISTORY_SYNC = os.path.join(REPO_ROOT, "scripts", "along_history_sync.py")


def _he_snapshot(root: str, *, skip_git: bool = False) -> dict:
    snap = {}
    for dirpath, dirnames, filenames in os.walk(root):
        if skip_git and ".git" in dirnames:
            dirnames.remove(".git")
        dirnames.sort()
        for name in sorted(filenames):
            fpath = os.path.join(dirpath, name)
            rel = os.path.relpath(fpath, root).replace("\\", "/")
            with open(fpath, "rb") as handle:
                snap[rel] = hashlib.sha256(handle.read()).hexdigest()
    return snap


def _he_git(cwd: str, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    )


def _he_write_issue(root: str, issue_type: str, slug: str, *, done: bool = False,
                 milestone: str | None = None, title: str = "Extra issue") -> str:
    issues_dir = os.path.join(root, ".along", "ISSUES")
    target_dir = os.path.join(issues_dir, "done") if done else issues_dir
    os.makedirs(target_dir, exist_ok=True)
    status = "done" if done else "open"
    ms_line = f"milestone: {milestone}\n" if milestone else ""
    completed_line = "completed: 2026-12-18\n" if done else ""
    content = (
        "---\n"
        "protocol: along\n"
        f'protocol_version: "{CURRENT_PROTOCOL_VERSION}"\n'
        f"slug: {slug}\n"
        f"type: {issue_type}\n"
        f"status: {status}\n"
        f"{completed_line}"
        "priority: medium\n"
        f"{ms_line}"
        "created: 2026-12-01\n"
        "updated: 2026-12-18\n"
        "agent: test-suite\n"
        "tags: [fixture]\n"
        "---\n\n"
        f"# {title}\n\n"
        "## Acceptance Criteria\n"
        "- [x] Done\n"
    )
    path = os.path.join(target_dir, f"{issue_type}--{slug}.md")
    textio.write_text(path, content, newline="\n")
    return path


class TestHistoryEntries(unittest.TestCase):

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-history-test-", test=self)
        self.env = hermetic.isolated_home_env()
        self.history_file = os.path.join(self.root, ".along", "HISTORY.md")

    def test_parse_typed_line(self):
        line = (
            "2026-12-20 - history-typed-entries - feat - feat--history-typed-entries - "
            "claude-code - Typed HISTORY lines and CHANGELOG journal - "
            "[Session Log](./SESSIONS/2026/2026-12-20--history-typed-entries.md)"
        )
        entry = history.parse_line(line)
        self.assertIsNotNone(entry)
        self.assertTrue(entry.typed)
        self.assertEqual(entry.date, "2026-12-20")
        self.assertEqual(entry.slug, "history-typed-entries")
        self.assertEqual(entry.type, "feat")
        self.assertEqual(entry.issue, "feat--history-typed-entries")
        self.assertEqual(entry.runtime, "claude-code")
        self.assertEqual(entry.summary, "Typed HISTORY lines and CHANGELOG journal")
        self.assertEqual(
            entry.link,
            "[Session Log](./SESSIONS/2026/2026-12-20--history-typed-entries.md)",
        )

    def test_parse_legacy_lines_as_unknown(self):
        lines = [
            ("2026-08-10 - old-commit - git-reconstructed - Initial setup - [./SESSIONS/2026/2026-08-10--old-commit.md](./SESSIONS/2026/2026-08-10--old-commit.md)", "old-commit"),
            ("2026-09-01 - long-desc - antigravity - First part - second part of summary - [task](./ISSUES/done/task--long-desc.md)", "long-desc"),
            ("2026-09-15 - sess-slug - claude-code - Completed work - [Session Log](./SESSIONS/2026/2026-09-15--sess-slug.md)", "sess-slug"),
        ]
        for line, expected_slug in lines:
            entry = history.parse_line(line)
            self.assertIsNotNone(entry)
            self.assertFalse(entry.typed)
            self.assertEqual(entry.type, "unknown")
            self.assertIsNone(entry.issue)
            self.assertEqual(entry.slug, expected_slug)

    def test_parse_ignores_non_entries(self):
        for line in ("# History", "", "_Index of completed work_"):
            self.assertIsNone(history.parse_line(line))

    def test_render_rejects_missing_and_unknown_type(self):
        for bad_type in (None, "chore"):
            with self.assertRaises(history.HistoryEntryError) as ctx:
                history.render_line(
                    "2026-12-20", "fixture-sample-task", bad_type,
                    "task--fixture-sample-task", "agent", "Summary", "[link](./x.md)",
                )
            msg = str(ctx.exception)
            for valid_type in history.HISTORY_TYPES:
                self.assertIn(valid_type, msg)

    def test_render_rejects_bad_issue_key_and_empty_summary(self):
        with self.assertRaises(history.HistoryEntryError):
            history.render_line(
                "2026-12-20", "fixture-sample-task", "task",
                "nope", "agent", "Summary", "[link](./x.md)",
            )
        with self.assertRaises(history.HistoryEntryError):
            history.render_line(
                "2026-12-20", "fixture-sample-task", "task",
                "task--fixture-sample-task", "agent", "  ", "[link](./x.md)",
            )

    def test_resolve_entry_type_defaults(self):
        self.assertEqual(history.resolve_entry_type("bug", None), "fix")
        self.assertEqual(history.resolve_entry_type("spike", None), "task")
        self.assertEqual(history.resolve_entry_type("feat", None), "feat")
        self.assertEqual(history.resolve_entry_type("task", "Protocol"), "protocol")
        with self.assertRaises(history.HistoryEntryError):
            history.resolve_entry_type("epic", None)

    def test_append_rejects_unknown_issue(self):
        before = textio.read_text(self.history_file)
        code = lifecycle.append_history_entry(self.root, "no-such-issue", summary="x")
        self.assertEqual(code, 2)
        self.assertEqual(textio.read_text(self.history_file), before)

    def test_append_rejects_unknown_type(self):
        before = textio.read_text(self.history_file)
        code = lifecycle.append_history_entry(
            self.root, "fixture-sample-task", summary="x", entry_type="chore",
        )
        self.assertEqual(code, 2)
        self.assertEqual(textio.read_text(self.history_file), before)

    def test_append_writes_typed_line(self):
        today = entities.today_iso()
        code = lifecycle.append_history_entry(
            self.root, "fixture-sample-task", summary="x", agent="test-agent",
        )
        self.assertEqual(code, 0)
        lines = textio.read_text(self.history_file).splitlines()
        expected_link = "[task](./ISSUES/task--fixture-sample-task.md)"
        self.assertEqual(
            lines[-1],
            history.render_line(
                today, "fixture-sample-task", "task", "task--fixture-sample-task",
                "test-agent", "x", expected_link,
            ),
        )

    def test_append_keeps_legacy_line_and_appends(self):
        legacy = (
            "2026-09-01 - fixture-sample-task - old-agent - Legacy summary - "
            "[Session Log](./SESSIONS/2026/2026-09-01--fixture-sample-task.md)"
        )
        textio.write_text(self.history_file, f"# History\n\n{legacy}\n", newline="\n")
        code = lifecycle.append_history_entry(
            self.root, "fixture-sample-task", summary="New typed summary", agent="new-agent",
        )
        self.assertEqual(code, 0)
        lines = textio.read_text(self.history_file).splitlines()
        self.assertIn(legacy, lines)
        typed_matches = [
            e for e in (history.parse_line(l) for l in lines)
            if e and e.slug == "fixture-sample-task" and e.typed
        ]
        self.assertEqual(len(typed_matches), 1)
        self.assertEqual(typed_matches[0].summary, "New typed summary")

    def test_append_updates_typed_line_in_place(self):
        code1 = lifecycle.append_history_entry(
            self.root, "fixture-sample-task", summary="First summary", agent="test-agent",
        )
        self.assertEqual(code1, 0)
        lines_after_first = textio.read_text(self.history_file).splitlines()
        code2 = lifecycle.append_history_entry(
            self.root, "fixture-sample-task", summary="Updated summary", agent="test-agent",
        )
        self.assertEqual(code2, 0)
        lines_after_second = textio.read_text(self.history_file).splitlines()
        self.assertEqual(len(lines_after_second), len(lines_after_first))
        entry = history.parse_line(lines_after_second[-1])
        self.assertIsNotNone(entry)
        self.assertTrue(entry.typed)
        self.assertEqual(entry.summary, "Updated summary")

    def test_wrap_unknown_history_type_is_rejected_before_writes(self):
        before = _he_snapshot(self.root)
        code = lifecycle.execute_wrap(
            self.root,
            "fixture-sample-task",
            no_verify=True,
            decisions=[],
            history_type="chore",
        )
        self.assertEqual(code, 2)
        self.assertEqual(_he_snapshot(self.root), before)

    def test_changelog_block_inserted_and_outside_text_preserved(self):
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        original = "# Changelog\r\n\r\nIntro.\r\n"
        textio.write_text(changelog_path, original, newline=None)
        line = history.render_line(
            "2026-12-20", "fixture-sample-task", "task", "task--fixture-sample-task",
            "test-agent", "Did fixture work", "[task](./ISSUES/task--fixture-sample-task.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{line}\n", newline="\n")

        code = history.write_changelog(self.root)
        self.assertEqual(code, 0)
        updated = textio.read_text(changelog_path)
        self.assertTrue(updated.startswith(original))
        self.assertEqual(updated.count(history.BLOCK_BEGIN), 1)
        self.assertEqual(updated.count(history.BLOCK_END), 1)
        block_part = updated[len(original):]
        self.assertIn("\r\n", block_part)
        self.assertEqual(block_part.replace("\r\n", "").count("\n"), 0)

    def test_changelog_block_replaced_and_outside_text_preserved(self):
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        prefix = "# Changelog\n\nHeader text.\n\n"
        old_block = f"{history.BLOCK_BEGIN}\n## Change journal\n\n- 2020-01-01 `task--old` Old entry\n\n{history.BLOCK_END}"
        suffix = "\n\n## Footer\n\nTrailing text.\n"
        textio.write_text(changelog_path, prefix + old_block + suffix, newline=None)
        line = history.render_line(
            "2026-12-20", "fixture-sample-task", "task", "task--fixture-sample-task",
            "test-agent", "Fresh entry", "[task](./ISSUES/task--fixture-sample-task.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{line}\n", newline="\n")

        code = history.write_changelog(self.root)
        self.assertEqual(code, 0)
        updated = textio.read_text(changelog_path)
        self.assertTrue(updated.startswith(prefix))
        self.assertTrue(updated.endswith(suffix))
        self.assertIn("Fresh entry", updated)
        self.assertNotIn("Old entry", updated)

    def test_changelog_groups_by_milestone_and_type(self):
        first_issue = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        raw = textio.read_text(first_issue)
        raw = raw.replace("priority: medium\n", "priority: medium\nmilestone: m1\n", 1)
        textio.write_text(first_issue, raw, newline="\n")
        _he_write_issue(self.root, "feat", "second-sample-feat", milestone=None, title="Second feat")

        legacy = "2026-08-01 - old-item - old-agent - Old untyped line - [task](./ISSUES/done/task--old-item.md)"
        line1 = history.render_line(
            "2026-12-19", "fixture-sample-task", "task", "task--fixture-sample-task",
            "test-agent", "Milestone task", "[task](./ISSUES/task--fixture-sample-task.md)",
        )
        line2 = history.render_line(
            "2026-12-20", "second-sample-feat", "feat", "feat--second-sample-feat",
            "test-agent", "Unassigned feature", "[feat](./ISSUES/feat--second-sample-feat.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{legacy}\n{line1}\n{line2}\n", newline="\n")
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        textio.write_text(changelog_path, "# Changelog\n", newline="\n")

        self.assertEqual(history.write_changelog(self.root), 0)
        content = textio.read_text(changelog_path)
        self.assertLess(content.index("### m1"), content.index("### No milestone"))
        self.assertIn("#### Tasks", content)
        self.assertIn("#### Features", content)
        self.assertIn("1 earlier lines without a type are listed only there.", content)

    def test_changelog_check_reports_stale_and_writes_nothing(self):
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        original = "# Changelog\n\nIntro.\n"
        textio.write_text(changelog_path, original, newline="\n")
        line = history.render_line(
            "2026-12-20", "fixture-sample-task", "task", "task--fixture-sample-task",
            "test-agent", "Tracked work", "[task](./ISSUES/task--fixture-sample-task.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{line}\n", newline="\n")

        self.assertEqual(history.write_changelog(self.root, check=True), 1)
        self.assertEqual(textio.read_text(changelog_path), original)
        self.assertEqual(history.write_changelog(self.root), 0)
        self.assertEqual(history.write_changelog(self.root, check=True), 0)

    def test_changelog_broken_markers_raise(self):
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        textio.write_text(changelog_path, f"# Changelog\n\n{history.BLOCK_BEGIN}\n", newline="\n")
        with self.assertRaises(history.HistoryEntryError):
            history.write_changelog(self.root)

    def test_changelog_missing_file_returns_1(self):
        changelog_path = os.path.join(self.root, "CHANGELOG.md")
        self.assertFalse(os.path.exists(changelog_path))
        self.assertEqual(history.write_changelog(self.root), 1)
        self.assertFalse(os.path.exists(changelog_path))

    def test_gaps_classify_commits(self):
        src = os.path.join(self.root, ".along", "ISSUES", "task--fixture-sample-task.md")
        done_path = os.path.join(self.root, ".along", "ISSUES", "done", "task--fixture-sample-task.md")
        os.replace(src, done_path)
        _he_write_issue(self.root, "feat", "active-work-item", done=False, title="Active work")
        _he_write_issue(self.root, "task", "recorded-done-item", done=True, title="Recorded item")

        recorded_line = history.render_line(
            "2026-12-19", "recorded-done-item", "task", "task--recorded-done-item",
            "test-agent", "Recorded", "[task](./ISSUES/done/task--recorded-done-item.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{recorded_line}\n", newline="\n")

        commits = [
            {"short_hash": "aaa1111", "date": "2026-12-19", "subject": "fix: x", "slug": "x"},
            {"short_hash": "bbb2222", "date": "2026-12-19", "subject": "feat: y (refs #fixture-sample-task)", "slug": "y"},
            {"short_hash": "ccc3333", "date": "2026-12-19", "subject": "feat: z (refs #recorded-done-item)", "slug": "z"},
            {"short_hash": "ddd4444", "date": "2026-12-19", "subject": "release: v1", "slug": "v1"},
            {"short_hash": "eee5555", "date": "2026-12-19", "subject": "feat: w (refs #active-work-item)", "slug": "w"},
        ]
        gaps = history.find_history_gaps(self.root, commits)
        self.assertEqual([c["short_hash"] for c in gaps["no_issue"]], ["aaa1111"])
        self.assertEqual(len(gaps["issue_not_in_history"]), 1)
        self.assertEqual(gaps["issue_not_in_history"][0]["short_hash"], "bbb2222")
        self.assertEqual(gaps["issue_not_in_history"][0]["issue"], "fixture-sample-task")
        self.assertTrue(gaps["issue_not_in_history"][0]["issue_known"])

    def test_history_sync_gaps_cli_writes_nothing(self):
        _he_git(self.root, "init")
        _he_git(self.root, "add", ".")
        _he_git(self.root, "commit", "-m", "fix: stray change")

        before = _he_snapshot(self.root, skip_git=True)
        res = proc.run_capture(
            [sys.executable, HISTORY_SYNC, self.root, "--gaps", "--json"],
            cwd=self.root,
            env=self.env,
            check=False,
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        data = json.loads(res.stdout)
        self.assertEqual(len(data["gaps"]["no_issue"]), 1)
        self.assertEqual(data["gaps"]["no_issue"][0]["subject"], "fix: stray change")
        self.assertEqual(_he_snapshot(self.root, skip_git=True), before)

        bad = proc.run_capture(
            [sys.executable, HISTORY_SYNC, self.root, "--gaps", "--synthesize"],
            cwd=self.root,
            env=self.env,
            check=False,
        )
        self.assertEqual(bad.returncode, 2)

    def test_stage_own_history_keeps_legacy_head_line(self):
        _he_git(self.root, "init")
        legacy = "2026-09-01 - mine - old-agent - Legacy entry - [task](./ISSUES/done/task--mine.md)"
        typed = history.render_line(
            "2026-12-20", "mine", "task", "task--mine",
            "new-agent", "Typed entry", "[task](./ISSUES/done/task--mine.md)",
        )
        foreign = history.render_line(
            "2026-12-20", "other", "feat", "feat--other",
            "other-agent", "Foreign entry", "[feat](./ISSUES/done/feat--other.md)",
        )
        textio.write_text(self.history_file, f"# History\n\n{legacy}\n", newline="\n")
        _he_git(self.root, "add", ".")
        _he_git(self.root, "commit", "-m", "init history")

        textio.write_text(
            self.history_file,
            f"# History\n\n{legacy}\n{typed}\n{foreign}\n",
            newline="\n",
        )
        result = closeout.stage_own_history(self.root, ".along/HISTORY.md", ["mine"])
        self.assertIsNone(result)
        staged = _he_git(self.root, "show", ":.along/HISTORY.md").stdout
        staged_lines = staged.splitlines()
        self.assertIn(legacy, staged_lines)
        self.assertIn(typed, staged_lines)
        self.assertNotIn(foreign, staged_lines)

    def test_history_cli_append_and_changelog(self):
        res_ok = proc.run_capture(
            [sys.executable, ALONG_EXEC, "history", "append", "fixture-sample-task", "Some", "summary", "--type", "docs"],
            cwd=self.root,
            env=self.env,
            check=False,
        )
        self.assertEqual(res_ok.returncode, 0, msg=res_ok.stderr)
        last_line = textio.read_text(self.history_file).splitlines()[-1]
        parsed = history.parse_line(last_line)
        self.assertIsNotNone(parsed)
        self.assertTrue(parsed.typed)
        self.assertEqual(parsed.type, "docs")
        self.assertEqual(parsed.summary, "Some summary")

        res_bad = proc.run_capture(
            [sys.executable, ALONG_EXEC, "history", "append", "fixture-sample-task", "x", "--type", "chore"],
            cwd=self.root,
            env=self.env,
            check=False,
        )
        self.assertEqual(res_bad.returncode, 2)

        textio.write_text(os.path.join(self.root, "CHANGELOG.md"), "# Changelog\n", newline="\n")
        res_chk = proc.run_capture(
            [sys.executable, ALONG_EXEC, "history", "changelog", "--check"],
            cwd=self.root,
            env=self.env,
            check=False,
        )
        self.assertEqual(res_chk.returncode, 1)


if __name__ == "__main__":
    unittest.main()
