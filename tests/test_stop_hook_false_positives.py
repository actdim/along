#!/usr/bin/env python3
"""
tests/test_stop_hook_false_positives.py - Regression suite for
[bug--stop-hook-uncommitted-false-positives].

- REQ-1: a closed issue whose session log names a shared file is not reported once that file
  was committed at or after the issue's closing commit and changed again by someone else;
- REQ-2: projections never count toward a closed issue's uncommitted attribution;
- REQ-3: the Stop-time plan gate does not charge the turn with a path whose content did not
  change (only its staged state did), nor with a path attributed to another live session;
- REQ-4: the "other session issue(s)" count equals the leftovers `along session list` reports.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import closeout, session, textio
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks import predicates

OTHER_KEY = "claude--sess-other"


def _fp_write(root: str, rel: str, text: str) -> str:
    path = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    textio.write_text(path, text, newline="\n")
    return path


def _fp_issue(slug: str, status: str) -> str:
    return (f"---\nprotocol: along\nslug: {slug}\ntype: feat\nstatus: {status}\npriority: medium\n"
            f"created: 2026-12-01\nupdated: 2026-12-01\n---\n\n# {slug}\n\n## Acceptance Criteria\n"
            "- [x] Done and verified.\n")


def _fp_log(slug: str, files) -> str:
    listed = "".join(f"  - {f}\n" for f in files)
    return (f"---\nprotocol: along\nissues_completed: [feat--{slug}]\nfiles:\n{listed}---\n\n"
            f"# Session {slug}\n\n## Summary\nWork on {slug}.\n")


class _StopFpRepo(unittest.TestCase):
    def setUp(self):
        self.root = hermetic.temp_dir(self, "stop-fp")
        self.git("init", "-q")
        self.git("config", "user.name", "T")
        self.git("config", "user.email", "t@example.com")
        _fp_write(self.root, ".along/ISSUES.md", "# Active Issues\n")
        _fp_write(self.root, "src/a.py", "a = 1\n")
        _fp_write(self.root, "docs/shared.md", "# Shared\n")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES", "done"), exist_ok=True)
        self.commit("init")

    def git(self, *args: str) -> str:
        res = subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True, text=True)
        return res.stdout

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", message)

    def close_issue(self, slug: str, files, commit: bool = True) -> None:
        _fp_write(self.root, f".along/ISSUES/done/feat--{slug}.md", _fp_issue(slug, "done"))
        _fp_write(self.root, f".along/SESSIONS/2026/2026-12-01--{slug}.md", _fp_log(slug, files))
        if commit:
            self.commit(f"feat: {slug} done (refs #{slug})")

    def stop(self, conversation: str = "sess-other") -> HookEvent:
        return HookEvent(event_type=HookEventType.STOP, tool_name="", tool_args={},
                         workspace_root=self.root, runtime="claude", conversation_id=conversation)

    def uncommitted_warning(self):
        return predicates.check_uncommitted_wrap_before_stop(self.stop(), self.root)


class TestClosedIssueLeftovers(_StopFpRepo):
    def test_path_committed_after_closing_and_changed_by_someone_else_is_not_reported(self):
        """REQ-1"""
        self.close_issue("old", ["docs/shared.md"])
        _fp_write(self.root, "docs/shared.md", "# Shared\n\nLater work.\n")
        self.commit("docs: later work (refs #other)")
        _fp_write(self.root, "docs/shared.md", "# Shared\n\nLater work.\n\nUncommitted, someone else.\n")

        self.assertEqual(closeout.done_leftovers(self.root, closeout.done_issues_attribution(self.root),
                                                 ["docs/shared.md"]), {})
        self.assertIsNone(self.uncommitted_warning())

    def test_path_committed_in_the_closing_commit_is_not_reported(self):
        """REQ-1: the closing commit itself counts as 'at or after'."""
        _fp_write(self.root, "docs/shared.md", "# Shared\n\nIssue work.\n")
        self.close_issue("old", ["docs/shared.md"])
        _fp_write(self.root, "docs/shared.md", "# Shared\n\nIssue work.\n\nNew edit.\n")
        self.assertIsNone(self.uncommitted_warning())

    def test_change_not_committed_since_closing_is_still_a_leftover(self):
        """Control: a path last committed before the issue closed stays the issue's leftover."""
        self.close_issue("old", ["src/a.py"])
        _fp_write(self.root, "src/a.py", "a = 2\n")
        warn = self.uncommitted_warning() or ""
        self.assertIn("1 other session issue(s)", warn)

    def test_issue_without_closing_commit_keeps_warning(self):
        """Control: no binding commit and no commit adding the done file -> today's behaviour."""
        self.close_issue("old", ["src/a.py"], commit=False)
        warn = self.uncommitted_warning() or ""
        self.assertIn("1 other session issue(s)", warn)


class TestProjectionsExcluded(_StopFpRepo):
    def test_dirty_issues_board_alone_reports_nothing(self):
        """REQ-2"""
        self.close_issue("old", [".along/ISSUES.md", ".along/HISTORY.md"], commit=False)
        self.commit("chore: unrelated, no binding")
        attr = closeout.done_issues_attribution(self.root)
        self.assertEqual(attr["feat--old"]["files"], {})
        _fp_write(self.root, ".along/ISSUES.md", "# Active Issues\n\n- something else\n")
        # Even with no closing commit, the projection never makes the issue dirty.
        self.assertIsNone(self.uncommitted_warning())


class TestOtherSessionsCount(_StopFpRepo):
    def test_count_matches_session_list(self):
        """REQ-4: same set as `along session list` 'wrapped', live attribution excluded."""
        self.close_issue("one", ["src/one.py"], commit=False)
        self.close_issue("two", ["src/two.py"], commit=False)
        self.close_issue("three", ["src/live.py"], commit=False)
        self.commit("chore: tickets only, no binding")
        for name in ("one", "two", "live"):
            _fp_write(self.root, f"src/{name}.py", f"{name} = 2\n")
        # src/live.py now belongs to a live issue of another session.
        _fp_write(self.root, ".along/ISSUES/feat--live.md", _fp_issue("live", "in-progress"))
        session.init_session(self.root, "live")
        session.bind_session(self.root, "live", key="claude--sess-live")
        session.append_event(self.root, "live", "claude--sess-live", "edit", "src/live.py")

        wrapped = closeout.closeout_status(self.root)["repository"]["wrapped"]
        self.assertEqual(sorted(wrapped), ["feat--one", "feat--two"])
        warn = self.uncommitted_warning() or ""
        self.assertIn(f"{len(wrapped)} other session issue(s)", warn)


class TestStopPlanGateForeignPaths(_StopFpRepo):
    """REQ-3: the Stop branch of check_mutation_authorization."""

    KEY = "claude--sess-a"

    def setUp(self):
        super().setUp()
        _fp_write(self.root, ".along/ISSUES/feat--work.md", _fp_issue("work", "in-progress"))
        session.init_session(self.root, "work")
        session.bind_session(self.root, "work", key=self.KEY)  # plan not approved
        self.env = mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": self.KEY})
        self.env.start()
        self.addCleanup(self.env.stop)
        # Dirty before the turn starts (another session's earlier edit).
        _fp_write(self.root, "src/a.py", "a = 2\n")
        predicates.record_tool_activity(
            HookEvent(event_type=HookEventType.USER_PROMPT_SUBMIT, workspace_root=self.root,
                      runtime="claude", conversation_id="sess-a"), self.root)

    def check(self):
        return predicates.check_mutation_authorization(self.stop("sess-a"), self.root)

    def test_staging_an_already_dirty_file_is_not_a_change(self):
        self.git("add", "src/a.py")
        self.assertIsNone(self.check())

    def test_path_attributed_to_another_live_session_is_not_charged(self):
        _fp_write(self.root, ".along/ISSUES/feat--other.md", _fp_issue("other", "in-progress"))
        session.init_session(self.root, "other")
        session.bind_session(self.root, "other", key=OTHER_KEY)
        session.append_event(self.root, "other", OTHER_KEY, "edit", "src/b.py")
        _fp_write(self.root, "src/b.py", "b = 1\n")  # written during this turn, no trace names it
        self.assertIsNone(self.check())

    def test_unattributed_change_during_the_turn_is_still_held(self):
        """Control: the gate still holds a change no other session owns."""
        _fp_write(self.root, "src/c.py", "c = 1\n")
        result = self.check()
        self.assertIsNotNone(result)
        self.assertIn("src/c.py", str(getattr(result, "reason", result)))


if __name__ == "__main__":
    unittest.main()
