#!/usr/bin/env python3
"""
tests/test_lifecycle_decisions_contract.py - Every lifecycle entry point gives one answer.

[debt--unify-lifecycle-decisions] REQ-4: per decision (close route, issue completion, plan
approval, uncommitted leftovers, bypass), the entry points run on the same fixture and must
agree: `along wrap`, `along issue done`, the commit stub gate and doctor (which read
`validate_issue_completion`), `along start`, `along session list` / `closeout_status`,
`along session close` and the Stop hook.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import closeout, decisions, entities, frontmatter, lifecycle, proc, repo, session, textio
from alongkit.hooks import predicates
from alongkit.hooks.models import HookEvent, HookEventType
import hermetic

EXEC = os.path.join(REPO_ROOT, "scripts", "along_exec.py")

_HEAD = """---
protocol: along
protocol_version: "4.9.1"
slug: {slug}
type: feat
status: in-progress
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: test-agent
tags: [test]
---

# Contract fixture {slug}

## Problem
A genuine problem statement for the contract fixture.

## Requirements
- REQ-1: The fixture MUST exercise one lifecycle decision.

## Acceptance Criteria
"""

COMPLETE = "- [x] Wire the first concrete behaviour\n- [x] Cover it with a test\n"
UNCHECKED = "- [x] Wire the first concrete behaviour\n- [ ] Cover it with a test\n"
SCAFFOLD = "- [x] Task requirement 1\n- [ ] Automated tests passing\n"


def _quiet(fn, *args, **kwargs):
    out, err = io.StringIO(), io.StringIO()
    with mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
        try:
            code = fn(*args, **kwargs)
        except SystemExit as exc:
            code = exc.code
        except Exception as exc:  # CommandError / ValidationError carry exit_code
            if not hasattr(exc, "exit_code"):
                raise
            code = exc.exit_code
            err.write(str(exc))
    return (code or 0), out.getvalue() + err.getvalue()


class _ContractFixture(unittest.TestCase):
    GIT = False

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-contract-", with_docs=False, test=self)
        self.issues = os.path.join(self.root, ".along", "ISSUES")
        self.done = os.path.join(self.issues, "done")
        if self.GIT:
            for args in (["init", "-q"], ["config", "user.email", "t@example.com"], ["config", "user.name", "T"]):
                proc.run_capture(["git", *args], cwd=self.root)
            self.git_commit("init")

    def git_commit(self, message):
        proc.run_capture(["git", "add", "-A"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "--allow-empty", "-m", message], cwd=self.root)

    def issue(self, slug, criteria=COMPLETE):
        path = os.path.join(self.issues, f"feat--{slug}.md")
        textio.write_text(path, _HEAD.format(slug=slug) + criteria, newline="\n")
        return path

    def approve_ahead(self, slug):
        session.write_issue_plan(self.root, slug, "1. Implement the fixture behaviour.", "test")
        self.assertTrue(session.approve_issue_plan(self.root, slug, via="test"))

    def wrap(self, slug, **kwargs):
        kwargs.setdefault("status", "done")
        return _quiet(lifecycle.execute_wrap, self.root, slug, no_verify=True, decisions=[],
                      no_commit=True, **kwargs)

    def issue_done(self, *args):
        res = proc.run_capture([sys.executable, EXEC, "issue", "done", *args], cwd=self.root)
        return res.returncode, (res.stdout or "") + (res.stderr or "")

    def done_file(self, slug):
        return hermetic.closed_issue_path(self.root, f"feat--{slug}")


class TestCloseRoute(_ContractFixture):
    """`done` is a delivery: `along wrap` only. `along issue done` closes without delivery."""

    def test_issue_done_requires_explicit_status(self):
        self.issue("route-a")
        code, out = self.issue_done("route-a")
        self.assertNotEqual(code, 0, out)
        self.assertIn("--status", out)
        self.assertTrue(os.path.isfile(os.path.join(self.issues, "feat--route-a.md")))

    def test_issue_done_refuses_done_and_names_wrap(self):
        self.issue("route-b")
        self.approve_ahead("route-b")
        code, out = self.issue_done("route-b", "--status", "done")
        self.assertEqual(code, 2, out)
        self.assertIn("along wrap route-b", out)
        self.assertFalse(os.path.isfile(self.done_file("route-b")))
        self.assertEqual(decisions.close_route("done"), decisions.ROUTE_WRAP)

    def test_non_delivery_statuses_close_without_checks(self):
        self.issue("route-c", UNCHECKED)
        code, out = self.issue_done("route-c", "--status", "superseded", "--superseded-by", "task--fixture-sample-task")
        self.assertEqual(code, 0, out)
        fm, _ = frontmatter.parse(textio.read_text(self.done_file("route-c")))
        self.assertEqual(fm["status"], "superseded")
        for status in ("superseded", "duplicate", "cancelled"):
            self.assertEqual(decisions.close_route(status), decisions.ROUTE_ANY)
            self.assertTrue(decisions.issue_completion(_HEAD.format(slug="x") + SCAFFOLD, status).ok)


class TestCompletionAgreement(_ContractFixture):
    """wrap, the commit stub gate and doctor judge completion by one function."""

    def _gate_and_doctor(self, slug):
        content = textio.read_text(self.done_file(slug))
        verdict = decisions.issue_completion(content, "done")
        findings = [f for f in entities.audit_stub_issues(self.root) if f["slug"] == slug]
        return verdict, findings

    def test_complete_issue(self):
        self.issue("comp-a")
        self.approve_ahead("comp-a")
        self.assertTrue(decisions.issue_completion(textio.read_text(os.path.join(self.issues, "feat--comp-a.md"))).ok)
        code, out = self.wrap("comp-a")
        self.assertEqual(code, 0, out)
        verdict, findings = self._gate_and_doctor("comp-a")
        self.assertTrue(verdict.ok, verdict.reasons)
        self.assertEqual(findings, [])

    def test_unchecked_items_forced_once_agree_everywhere(self):
        path = self.issue("comp-b", UNCHECKED)
        self.approve_ahead("comp-b")
        before = decisions.issue_completion(textio.read_text(path))
        self.assertFalse(before.ok)
        self.assertTrue(before.waivable)
        code, out = self.wrap("comp-b")
        self.assertEqual(code, 2, out)
        code, out = self.wrap("comp-b", force_reason="user accepted the open item")
        self.assertEqual(code, 0, out)
        verdict, findings = self._gate_and_doctor("comp-b")
        self.assertTrue(verdict.ok, verdict.reasons)
        self.assertEqual(verdict.waived_by, "user accepted the open item")
        self.assertEqual(findings, [])

    def test_scaffold_cannot_be_forced(self):
        path = self.issue("comp-c", SCAFFOLD)
        self.approve_ahead("comp-c")
        verdict = decisions.issue_completion(textio.read_text(path))
        self.assertFalse(verdict.ok)
        self.assertFalse(verdict.waivable)
        code, out = self.wrap("comp-c", force_reason="try anyway")
        self.assertEqual(code, 2, out)
        self.assertFalse(os.path.isfile(self.done_file("comp-c")))


class TestPlanApprovalAgreement(_ContractFixture):
    """Closing as done needs a recorded, approved plan, with or without a blackboard."""

    def test_no_plan_refuses_done(self):
        self.issue("plan-a")
        self.assertFalse(decisions.plan_approval(self.root, "plan-a", decisions.PURPOSE_CLOSE).ok)
        code, out = self.wrap("plan-a")
        self.assertEqual(code, 2, out)
        self.assertIn("plan", out.lower())
        self.assertFalse(os.path.isfile(self.done_file("plan-a")))

    def test_unapproved_plan_refuses_done(self):
        self.issue("plan-b")
        session.write_issue_plan(self.root, "plan-b", "1. Implement it.", "test")
        session.set_plan_status(self.root, "plan-b", "needs-approval")
        self.assertFalse(decisions.plan_approval(self.root, "plan-b", decisions.PURPOSE_CLOSE).ok)
        code, out = self.wrap("plan-b")
        self.assertEqual(code, 2, out)
        self.assertFalse(os.path.isfile(self.done_file("plan-b")))

    def test_plan_approved_ahead_closes(self):
        self.issue("plan-c")
        self.approve_ahead("plan-c")
        self.assertTrue(decisions.plan_approval(self.root, "plan-c", decisions.PURPOSE_CLOSE).ok)
        code, out = self.wrap("plan-c")
        self.assertEqual(code, 0, out)

    def test_non_delivery_close_needs_no_plan(self):
        self.issue("plan-d", UNCHECKED)
        code, out = self.wrap("plan-d", status="cancelled")
        self.assertEqual(code, 0, out)

    def test_start_and_edit_gate_agree_after_approval(self):
        from along_exec import handle_start_command
        self.issue("plan-e")
        self.approve_ahead("plan-e")
        key = session.session_key("claude", "contract-e")
        with mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": key}):
            code, out = _quiet(handle_start_command, self.root, ["plan-e"])
            self.assertEqual(code, 0, out)
            self.assertTrue(decisions.plan_approval(self.root, "plan-e", decisions.PURPOSE_SESSION, key=key).ok)
            self.assertTrue(decisions.plan_approval(self.root, "plan-e", decisions.PURPOSE_EDIT, key=key).ok)
            self.assertTrue(decisions.plan_approval(self.root, "plan-e", decisions.PURPOSE_CLOSE).ok)


class TestLeftoverAgreement(_ContractFixture):
    """`along start`, `closeout_status` (session list, doctor) and the Stop hook agree."""

    GIT = True
    DONE = "fixture-sample-task"

    def close_with_leftover(self, rel):
        session.init_session(self.root, self.DONE)
        session.record_plan(self.root, self.DONE, "1. Plan", "test")
        session.update_state(self.root, self.DONE, plan_approved=True)
        session.append_event(self.root, self.DONE, "sess-1", "edit", rel)
        os.makedirs(os.path.dirname(os.path.join(self.root, rel)), exist_ok=True)
        textio.write_text(os.path.join(self.root, rel), "code = 1\n")
        code, out = self.wrap(self.DONE)
        self.assertEqual(code, 0, out)
        proc.run_capture(["git", "add", "-A", "--", ".", f":(exclude){rel}"], cwd=self.root)
        proc.run_capture(["git", "commit", "-q", "-m", f"fix: close {self.DONE} (refs #{self.DONE})"], cwd=self.root)

    def start(self, slug):
        from along_exec import handle_start_command
        return _quiet(handle_start_command, self.root, [slug])

    def test_plain_leftover_blocks_start_and_is_reported(self):
        self.close_with_leftover("src/work.py")
        self.issue("next-a")
        report = decisions.uncommitted_leftovers(self.root)
        self.assertEqual(sorted(report.wrapped), [f"task--{self.DONE}"])
        code, out = self.start("next-a")
        self.assertEqual(code, 1, out)
        self.assertIn(f"task--{self.DONE}", out)

    def test_slug_in_path_is_not_the_starting_issue_s_work(self):
        """D3: a leftover whose path merely contains the slug still blocks."""
        self.close_with_leftover("lib/next-b/work.py")
        self.issue("next-b")
        report = decisions.uncommitted_leftovers(self.root, target="next-b")
        self.assertEqual(sorted(report.wrapped), [f"task--{self.DONE}"])
        code, out = self.start("next-b")
        self.assertEqual(code, 1, out)

    def test_session_close_of_done_issue_uses_the_same_leftovers(self):
        """D7: committed-after-closing paths are not the done issue's work."""
        self.close_with_leftover("src/work.py")
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 2\n")
        self.git_commit("feat: later work (refs #other-work)")
        textio.write_text(os.path.join(self.root, "src", "work.py"), "code = 3\n")
        self.assertEqual(decisions.uncommitted_leftovers(self.root).wrapped, {})
        status = closeout.closeout_status(self.root)
        item = closeout.done_issue_item(self.root, f"task--{self.DONE}", status)
        self.assertIsNotNone(item)
        self.assertEqual(item["changed_files"], [])

    def test_stop_hook_ignores_tokens_without_dirty_work(self):
        """D5: a completion token alone is not uncommitted work."""
        self.issue("tok-a")
        self.git_commit("add tok-a")
        key = session.session_key("claude", "contract-tok")
        session.bind_session(self.root, "tok-a", key=key, approved=True)
        self.assertTrue(session.record_completion_token(self.root, key, "tok-a"))
        textio.write_text(os.path.join(self.root, "unrelated.txt"), "x\n")
        event = HookEvent(event_type=HookEventType.STOP, runtime="claude", conversation_id="contract-tok")
        self.assertEqual(predicates.event_session_key(event), key)
        with mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": key}):
            msg = predicates.check_uncommitted_wrap_before_stop(event, self.root)
        self.assertIsNone(msg)


class TestBypassOnce(_ContractFixture):
    """REQ-3: one wrap forces several checks; the bypass is authorised and recorded once."""

    def test_force_recorded_once_and_honoured_by_commit_gate(self):
        self.issue("byp-a", UNCHECKED)
        session.write_issue_plan(self.root, "byp-a", "1. Implement it.", "test")
        session.set_plan_status(self.root, "byp-a", "needs-approval")
        code, out = self.wrap("byp-a", force_reason="user closes it anyway", guard_bypass=True)
        self.assertEqual(code, 0, out)
        audit = os.path.join(repo.diagnostics_dir(self.root), "hooks_audit.jsonl")
        rows = [json.loads(line) for line in textio.read_text(audit).splitlines() if line.strip()] \
            if os.path.isfile(audit) else []
        # no_verify is its own decision (bypass "tests"); the forced wrap checks are one bypass.
        self.assertEqual(len([r for r in rows if r.get("decision") == "bypass" and r.get("gate") == "wrap-checks"]), 1)
        self.assertTrue(decisions.issue_completion(textio.read_text(self.done_file("byp-a"))).ok)


if __name__ == "__main__":
    unittest.main()
