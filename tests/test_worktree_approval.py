#!/usr/bin/env python3
"""
tests/test_worktree_approval.py - Plan-approval evidence survives `along worktree remove`.

Covers [bug--worktree-remove-revokes-approval]:
- Approve in a worktree, then remove the worktree in the same turn: the Stop check does not
  revoke the approval (REQ-1, REQ-2).
- A really forged approval (flag flipped, no approve event, ledger present) is still revoked.
- A binding whose ledger cannot be found is reported, not revoked as forged (REQ-2).
- After the remove, the parent checkout confirms the approval on this machine (REQ-3).
"""

from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stderr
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

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import proc, session, textio, worktree
from alongkit.hooks import config as hook_config
from alongkit.hooks.engine import HookEngine
from alongkit.hooks.models import HookEvent, HookEventType
import hermetic

SID = "sess-wt-approval"
SLUG = "wt-approval"
CLEAN_ENV = {
    k: v for k, v in os.environ.items()
    if k not in session.SESSION_ENV_VARS and k not in ("ALONG_PROFILE", "ALONG_AUTONOMOUS")
}

PLAN_TEXT = (
    "# Plan: fixture plan\n\n"
    "Execution Mode: Direct.\n\n"
    "## Change\n- Edit `src/app.py` to return 2.\n\n"
    "## Verification\n- Run the tests.\n"
)


class TestWorktreeRemoveKeepsApproval(unittest.TestCase):

    def setUp(self):
        self.env = mock.patch.dict(os.environ, dict(CLEAN_ENV, ALONG_SESSION_ID=SID), clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.cwd = os.getcwd()
        self.addCleanup(os.chdir, self.cwd)
        self.root = hermetic.make_repo_fixture(prefix="along-test-wt-appr-", with_docs=False, test=self)
        self.key = session.session_key("generic", SID)
        issues = os.path.join(self.root, ".along", "ISSUES")
        textio.write_text(
            os.path.join(issues, f"bug--{SLUG}.md"),
            f"---\nprotocol: along\nslug: {SLUG}\ntype: bug\npriority: medium\nstatus: in-progress\n"
            f"plan_status: needs-approval\n---\n\n# Fixture bug\n",
        )
        textio.write_text(os.path.join(issues, f"bug--{SLUG}", "plan.md"), PLAN_TEXT)
        proc.git(["init"], cwd=self.root)
        proc.git(["config", "user.name", "Test Committer"], cwd=self.root)
        proc.git(["config", "user.email", "test@example.com"], cwd=self.root)
        proc.git(["config", "commit.gpgSign", "false"], cwd=self.root)
        proc.git(["add", "."], cwd=self.root)
        proc.git(["commit", "-m", f"initial commit [bug--{SLUG}]"], cwd=self.root)
        self.engine = HookEngine(config=hook_config.HooksConfig(profile="standard"), repo_root=self.root)

    def _cleanup_worktree(self, path: str) -> None:
        os.chdir(self.cwd)
        if os.path.isdir(path):
            worktree.unlink_environment(path)

    def _make_worktree(self) -> str:
        info = worktree.create_worktree(self.root, SLUG)
        self.addCleanup(self._cleanup_worktree, info.path)
        session.init_session(info.path, SLUG)
        session.bind_session(info.path, SLUG, key=self.key, approved=False)
        return info.path

    def _event(self, kind: HookEventType) -> object:
        return self.engine.evaluate(HookEvent(event_type=kind, workspace_root=self.root, conversation_id=SID))

    def _approve_in(self, ctx: str) -> None:
        """Mirror `along plan approve <slug>` run inside `ctx` (commands/lifecycle.py)."""
        session.set_session_phase(ctx, "execution", slug=SLUG, plan_approved=True)
        session.mark_approval(ctx, self.key, "cli", session.read_plan(ctx, SLUG))
        session.approve_issue_plan(ctx, SLUG, "cli", key=self.key)
        session.append_event(ctx, SLUG, self.key, "approve")

    def test_approve_merge_remove_in_one_turn_is_not_revoked(self):
        wt = self._make_worktree()
        self._event(HookEventType.USER_PROMPT_SUBMIT)
        self._approve_in(wt)
        proc.git(["add", "."], cwd=wt)
        proc.git(["commit", "-m", f"approve plan [bug--{SLUG}]"], cwd=wt)
        self.assertTrue(worktree.merge_worktree(self.root, SLUG, strategy="ff").ok)
        err = io.StringIO()
        with redirect_stderr(err):
            worktree.remove_worktree(self.root, SLUG, force=True)
            res = self._event(HookEventType.STOP)
        self.assertTrue(res.is_allowed, f"Stop must not revoke a real approval: {res.reason}")
        self.assertNotIn("its session was purged", err.getvalue())
        binding = session.load_binding(self.root, self.key)
        self.assertTrue(binding.get("plan_approved"))
        self.assertEqual(session.binding_context(self.root, binding), os.path.realpath(self.root))
        denies = [e for e in session.load_events(self.root, SLUG) if e.get("kind") == "deny"]
        self.assertEqual(denies, [])
        # REQ-3: the parent checkout confirms the approval on this machine.
        self.assertEqual(session.issue_plan_state(self.root, SLUG), session.PLAN_READY)

    def test_forged_approval_with_ledger_present_is_still_revoked(self):
        wt = self._make_worktree()
        self._event(HookEventType.USER_PROMPT_SUBMIT)
        binding = session.load_binding(self.root, self.key)
        binding["plan_approved"] = True
        binding["approved_slug"] = SLUG
        session.save_binding(self.root, self.key, binding)
        self.assertTrue(os.path.isdir(session.get_session_dir(wt, SLUG)))
        res = self._event(HookEventType.STOP)
        self.assertFalse(res.is_allowed)
        self.assertIn("the approval was revoked", res.reason or "")
        self.assertFalse(session.load_binding(self.root, self.key).get("plan_approved"))

    def test_vanished_worktree_context_resolves_to_primary(self):
        gone = os.path.join(self.root, ".along", "worktrees", "never-there")
        self.assertEqual(session.live_context(gone), os.path.realpath(self.root))
        self.assertEqual(session.live_context(self.root), os.path.realpath(self.root))

    def test_missing_ledger_is_reported_not_revoked(self):
        self._event(HookEventType.USER_PROMPT_SUBMIT)
        # The baseline points at a context whose session dir is gone, the issue is still live.
        binding = session.load_binding(self.root, self.key) or {"created": "2026-01-01T00:00:00Z"}
        binding.update({"slug": SLUG, "context": ".", "plan_approved": True, "approved_slug": SLUG})
        session.save_binding(self.root, self.key, binding)
        trace_key = self.key
        from alongkit.hooks import predicates
        trace = predicates.load_activity_trace(self.root, trace_key)
        trace["approval_baseline"] = {
            "slug": SLUG, "ctx": ".", "turn_start": trace.get("approval_baseline", {}).get("turn_start")
            or session._utc_now_iso(), "binding_approved": False, "state_approved": False,
            "ledger_approves": 0,
        }
        predicates.save_activity_trace(self.root, trace, trace_key)
        sdir = session.get_session_dir(self.root, SLUG)
        self.assertFalse(os.path.isdir(sdir))
        err = io.StringIO()
        with redirect_stderr(err):
            res = self._event(HookEventType.STOP)
        self.assertTrue(res.is_allowed, f"A missing ledger is not a forgery: {res.reason}")
        self.assertIn("ledger", err.getvalue())
        self.assertIn(SLUG, err.getvalue())


if __name__ == "__main__":
    unittest.main()
