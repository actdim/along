#!/usr/bin/env python3
"""
tests/test_head_switch_gate.py - Shared-checkout HEAD switch gate and branch drift check.
[feat--shared-checkout-branch-guard]

Commands that move HEAD of a checkout inside the workspace are held (ASK interactive, DENY
autonomous); file restores, read-only forms, linked worktrees and checkouts outside the
workspace pass. An issue started on one branch refuses commits once the checkout sits on
another. All fixtures are throwaway git repositories.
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
from alongkit.hooks import GateDecision, HookEvent, HookEventType
from alongkit.hooks.headswitch import find_problem
from alongkit.hooks.predicates import check_head_switch, check_head_switch_drift


def _hs_git(root, *args):
    subprocess.run(["git", "-c", "user.email=t@example.com", "-c", "user.name=t", *args],
                   cwd=root, check=True, capture_output=True)


def _make_head_switch_repo(test, name):
    root = os.path.realpath(hermetic.temp_dir(test, name))
    _hs_git(root, "init", "-q", "--initial-branch=main")
    os.makedirs(os.path.join(root, "sub"), exist_ok=True)
    for rel in ("notes.txt", "sub/keep.txt"):
        with open(os.path.join(root, rel), "w", encoding="utf-8", newline="\n") as f:
            f.write("x\n")
    _hs_git(root, "add", "-A")
    _hs_git(root, "commit", "-q", "-m", "init")
    _hs_git(root, "branch", "feature")
    _hs_git(root, "tag", "v1")
    return root


class _HeadSwitchRepo(unittest.TestCase):
    def setUp(self):
        self.root = _make_head_switch_repo(self, "headswitch")

    def held(self, cmd, cwd=None):
        return find_problem(cmd, cwd or self.root, self.root)


class TestHeldForms(_HeadSwitchRepo):
    def test_branch_switches_are_held(self):
        for cmd in ("git checkout -b fix", "git checkout -B fix", "git checkout --orphan fresh",
                    "git checkout -qb fix", "git checkout feature", "git checkout v1",
                    "git checkout -", "git checkout --detach", "git switch feature",
                    "git switch -c fix", "git switch --create fix", "git switch -",
                    "git switch --detach main", "git branch -m renamed", "git branch -M main renamed",
                    "git bisect start", "gh pr checkout 12"):
            with self.subTest(cmd=cmd):
                self.assertIn("[gate: head-switch-protection]", self.held(cmd) or "")

    def test_chains_wrappers_and_cwd_changes_are_followed(self):
        for cmd in ("git status && git checkout feature", "git fetch; git switch feature",
                    "cd sub && git checkout feature", "Set-Location sub; git switch feature",
                    f'git -C "{self.root}" switch feature', 'bash -c "git checkout -b fix"',
                    'pwsh -Command "git switch feature"', 'cmd /c "git checkout feature"',
                    "GIT_TRACE=0 git checkout feature", "git checkout $(echo feature)"):
            with self.subTest(cmd=cmd):
                self.assertIn("[gate: head-switch-protection]", self.held(cmd) or "")

    def test_message_names_current_branch_target_and_worktree_alternative(self):
        msg = self.held("git checkout -b feat/release-planning") or ""
        self.assertIn("from 'main'", msg)
        self.assertIn("new branch 'feat/release-planning'", msg)
        self.assertIn("along worktree create <slug>", msg)


class TestAllowedForms(_HeadSwitchRepo):
    def test_file_restores_and_read_only_forms_pass(self):
        for cmd in ("git checkout -- notes.txt", "git checkout HEAD -- notes.txt",
                    "git checkout feature -- notes.txt", "git checkout feature notes.txt",
                    "git checkout notes.txt", "git checkout -p", "git checkout main",
                    "git checkout HEAD", "git switch main", "git switch --help",
                    "git restore notes.txt", "git branch", "git branch -vv", "git branch --show-current",
                    "git branch newbranch", "git branch -d feature", "git branch -m feature other",
                    "git log feature", "git show v1", "git bisect reset", "git status",
                    "git worktree add ../wt -b wtb", "echo git checkout feature"):
            with self.subTest(cmd=cmd):
                self.assertIsNone(self.held(cmd))

    def test_linked_worktree_is_its_own_checkout(self):
        wt = os.path.join(self.root, ".wt")
        _hs_git(self.root, "worktree", "add", "-q", "-b", "wtb", wt)
        self.assertIsNone(self.held("git switch feature", cwd=wt))
        self.assertIsNone(self.held("git checkout -b other", cwd=wt))

    def test_checkout_outside_the_workspace_passes(self):
        other = _make_head_switch_repo(self, "headswitch-other")
        self.assertIsNone(find_problem("git checkout feature", other, self.root))

    def test_not_a_git_directory_passes(self):
        plain = os.path.realpath(hermetic.temp_dir(self, "headswitch-plain"))
        self.assertIsNone(find_problem("git checkout -b x", plain, plain))


class TestPredicate(_HeadSwitchRepo):
    def _event(self, cmd, payload=None):
        return HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="run_command",
                         tool_args={"CommandLine": cmd}, workspace_root=self.root, runtime="claude",
                         raw_payload=payload or {})

    def test_interactive_asks_autonomous_denies(self):
        res = check_head_switch(self._event("git checkout -b fix"), self.root)
        self.assertEqual(res.decision, GateDecision.ASK)
        res = check_head_switch(self._event("git checkout -b fix", {"permission_mode": "bypassPermissions"}),
                                self.root)
        self.assertEqual(res.decision, GateDecision.DENY)

    def test_allowed_command_returns_none(self):
        self.assertIsNone(check_head_switch(self._event("git checkout -- notes.txt"), self.root))


class TestBranchDrift(_HeadSwitchRepo):
    SLUG = "drift-demo"

    def setUp(self):
        super().setUp()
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
