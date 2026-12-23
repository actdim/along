#!/usr/bin/env python3
"""
tests/test_head_switch_drift.py - branch drift of a bound issue.

head_switch_drift judges where HEAD is (the branch recorded at `along start` against the
checked-out one), never a command: Stop warns, the commit-msg layer refuses. The command gate
head_switch_protection was removed (ADR-2026-12-23--gates-never-read-command-text).
[feat--shared-checkout-branch-guard] REQ-7
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import gitgates, session
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks.predicates import check_head_switch_drift


def _hs_git(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


class TestBranchDrift(unittest.TestCase):
    SLUG = "drift-demo"

    def setUp(self):
        self.root = os.path.realpath(hermetic.temp_dir(self, "headdrift"))
        _hs_git(self.root, "init", "-q", "--initial-branch=main")
        with open(os.path.join(self.root, "notes.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("x\n")
        _hs_git(self.root, "add", "-A")
        _hs_git(self.root, "commit", "-q", "-m", "init")
        _hs_git(self.root, "branch", "feature")
        session.save_state(self.root, self.SLUG, {"phase": "execution"})

    def test_recorded_branch_and_drift(self):
        self.assertEqual(session.record_branch(self.root, self.SLUG), "main")
        self.assertIsNone(session.branch_drift(self.root, self.SLUG))
        _hs_git(self.root, "checkout", "-q", "feature")
        self.assertEqual(session.branch_drift(self.root, self.SLUG), ("main", "feature"))
        # Re-running `along start` accepts the new branch.
        session.record_branch(self.root, self.SLUG)
        self.assertIsNone(session.branch_drift(self.root, self.SLUG))

    def test_no_recorded_branch_or_detached_head_passes(self):
        self.assertIsNone(session.branch_drift(self.root, self.SLUG))
        session.record_branch(self.root, self.SLUG)
        _hs_git(self.root, "checkout", "-q", "--detach")
        self.assertIsNone(session.branch_drift(self.root, self.SLUG))

    def test_commit_msg_layer_refuses_drift(self):
        session.record_branch(self.root, self.SLUG)
        _hs_git(self.root, "checkout", "-q", "feature")
        for message in (f"fix: thing (refs #{self.SLUG})", f"fix: thing [feat--{self.SLUG}]"):
            with self.subTest(message=message):
                found = gitgates.check_branch_drift(message, self.root)
                self.assertEqual([v.gate for v in found], ["head_switch_drift"])
                self.assertIn("'main'", found[0].message)
        self.assertEqual(gitgates.check_branch_drift("fix: thing (refs #other-issue)", self.root), [])

    def test_stop_warns_for_the_bound_session(self):
        session.record_branch(self.root, self.SLUG)
        _hs_git(self.root, "checkout", "-q", "feature")
        key = session.session_key("claude", "conv-drift")
        session.save_binding(self.root, key, {"slug": self.SLUG})
        event = HookEvent(event_type=HookEventType.STOP, tool_name="", tool_args={}, workspace_root=self.root,
                          runtime="claude", conversation_id="conv-drift", raw_payload={})
        msg = check_head_switch_drift(event, self.root) or ""
        self.assertIn("[gate: head-switch-drift]", msg)
        self.assertIn(f"along start {self.SLUG}", msg)


if __name__ == "__main__":
    unittest.main()
