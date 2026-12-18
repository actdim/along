#!/usr/bin/env python3
"""
tests/test_inquiry_gate.py - Hermetic tests for Inquiry Read-Only Mode and Plan Approval Gate.

Verifies:
1. Safe read tools and inspection commands are permitted in all session phases.
2. Brain artifacts, session blackboards, and planning documents are writable in inquiry phase.
3. Repository file mutations prompt interactive ASK in Antigravity and DENY (code 2) in other runtimes.
4. Approved plans transition session phase and unlock mutating operations.
5. Hardened issue anchor prevents stale issue hijacking in inquiry mode.

All tests operate in hermetic temporary directories (tempfile.mkdtemp) without modifying repository state.
"""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import session

from alongkit.hooks import (
    GateDecision,
    GateResult,
    HookEngine,
    HookEvent,
    HookEventType,
    HooksConfig,
)
from alongkit.hooks.adapters.claude import ClaudeCodeAdapter
from alongkit.hooks.predicates import (
    check_active_issue,
    check_mutation_authorization,
    load_activity_trace,
)

#: These fixtures exercise the inquiry lock on sessions not bound to an issue, which the gate
#: holds only when a repository opts in (`enforce_unbound: true`).
ENFORCE_UNBOUND = {"enforce_unbound": True}

GATES_OPT_IN = (
    "version: 1\ngates:\n"
    "  - id: require_plan_approval\n    enforce_unbound: true\n"
    "  - id: test_before_stop\n    enforce_unbound: true\n"
)


def write_gates_opt_in(root):
    """Opt the fixture repository into holding unbound sessions."""
    rules = os.path.join(root, ".along", "rules")
    os.makedirs(rules, exist_ok=True)
    with open(os.path.join(rules, "gates.yaml"), "w", encoding="utf-8") as handle:
        handle.write(GATES_OPT_IN)


class TestInquiryGatePredicate(unittest.TestCase):
    """Hermetic unit tests for check_mutation_authorization predicate."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="along-inquiry-test-")
        os.makedirs(os.path.join(self.temp_dir, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.temp_dir, ".along", ".session"), exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_safe_read_tools_allowed_in_inquiry_phase(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        for tool in ("view_file", "grep_search", "find_by_name", "list_dir", "read_url_content"):
            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name=tool,
                tool_args={"path": "src/main.py"},
                workspace_root=self.temp_dir,
                runtime="generic",
            )
            result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
            self.assertIsNone(result, f"Expected {tool} to be allowed in inquiry phase")

    def test_safe_read_commands_allowed_in_inquiry_phase(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        for cmd in ("git status", "git diff HEAD~1", "git log -n 5", "along test", "pytest -q", "python -m unittest"):
            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="run_command",
                tool_args={"CommandLine": cmd},
                workspace_root=self.temp_dir,
                runtime="generic",
            )
            result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
            self.assertIsNone(result, f"Expected '{cmd}' to be allowed in inquiry phase")

    def test_brain_and_planning_artifacts_allowed_in_inquiry_phase(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        allowed_targets = [
            os.path.join(self.temp_dir, ".along", ".session", "my-task", "plan.md"),
            os.path.join(self.temp_dir, ".along", ".session", "state.json"),
            os.path.join(self.temp_dir, "implementation_plan.md"),
            os.path.join(self.temp_dir, "walkthrough.md"),
            # Target outside repository root (e.g. brain artifacts)
            os.path.join(tempfile.gettempdir(), "brain", "artifact.md"),
        ]
        for target in allowed_targets:
            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": target, "CodeContent": "# Plan\n"},
                workspace_root=self.temp_dir,
                runtime="generic",
            )
            result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
            self.assertIsNone(result, f"Expected '{target}' to be writable in inquiry phase")

    def test_repository_source_mutation_prompts_ask_in_antigravity(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        target = os.path.join(self.temp_dir, "src", "engine.py")
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
            workspace_root=self.temp_dir,
            runtime="antigravity",
        )
        result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
        self.assertIsInstance(result, GateResult)
        self.assertEqual(result.decision, GateDecision.ASK)
        self.assertIn("require-plan-approval", result.reason or "")

    def test_repository_source_mutation_denied_in_claude_and_codex(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        target = os.path.join(self.temp_dir, "src", "engine.py")
        for r_name in ("codex", "generic"):
            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
                workspace_root=self.temp_dir,
                runtime=r_name,
            )
            result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
            self.assertIsInstance(result, str)
            self.assertIn("require-plan-approval", result)
        for r_name in ("claude", "antigravity", "dsh"):
            event = HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
                workspace_root=self.temp_dir,
                runtime=r_name,
            )
            result = check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND)
            self.assertEqual(result.decision, GateDecision.ASK)
            self.assertIn("require-plan-approval", result.reason)

    def test_shell_command_is_not_held_before_it_runs(self):
        # [debt--gate-simplification]: shell results are judged at Stop (turnstate).
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="run_command",
            tool_args={"CommandLine": "rm -rf build"},
            workspace_root=self.temp_dir,
            runtime="claude",
        )
        self.assertIsNone(check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND))

    def test_plan_approval_unlocks_mutations(self):
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        target = os.path.join(self.temp_dir, "src", "engine.py")
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
            workspace_root=self.temp_dir,
            runtime="claude",
        )
        # Blocked before approval
        self.assertIsNotNone(check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND))

        # Approve plan
        session.approve_plan(self.temp_dir)

        # Allowed after approval
        self.assertIsNone(check_mutation_authorization(event, self.temp_dir, options=ENFORCE_UNBOUND))


class TestHookEngineInquiryIntegration(unittest.TestCase):
    """End-to-end integration tests through HookEngine evaluation pipeline."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="along-engine-inquiry-")
        os.makedirs(os.path.join(self.temp_dir, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.temp_dir, ".along", ".session"), exist_ok=True)
        write_gates_opt_in(self.temp_dir)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_engine_routes_ask_for_antigravity_and_deny_for_claude(self):
        # Create an in-progress issue so require_active_issue passes
        slug = "feature-in-progress"
        with open(os.path.join(self.temp_dir, ".along", "ISSUES", f"feat--{slug}.md"), "w", encoding="utf-8") as f:
            f.write("---\nstatus: in-progress\n---\n# Feature\n")

        session.init_session(self.temp_dir, slug, title="Feature")
        session.set_session_phase(self.temp_dir, "inquiry", slug=slug, plan_approved=False)

        config = HooksConfig(mode="enforce")
        engine = HookEngine(config=config, repo_root=self.temp_dir)

        target = os.path.join(self.temp_dir, "src", "core.py")

        # Antigravity receives ASK
        ag_event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "val = 42\n"},
            workspace_root=self.temp_dir,
            runtime="antigravity",
        )
        ag_res = engine.evaluate(ag_event, repo_root=self.temp_dir)
        self.assertEqual(ag_res.decision, GateDecision.ASK)

        # ASK-capable runtimes receive ASK; non-ASK runtimes receive DENY with exit code 2
        for r_name in ("antigravity", "claude", "dsh"):
            res = engine.evaluate(HookEvent(
                event_type=HookEventType.PRE_TOOL_USE,
                tool_name="write_to_file",
                tool_args={"TargetFile": target, "CodeContent": "val = 42\n"},
                workspace_root=self.temp_dir,
                runtime=r_name,
            ), repo_root=self.temp_dir)
            self.assertEqual(res.decision, GateDecision.ASK)

        codex_res = engine.evaluate(HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "val = 42\n"},
            workspace_root=self.temp_dir,
            runtime="codex",
        ), repo_root=self.temp_dir)
        self.assertEqual(codex_res.decision, GateDecision.DENY)
        self.assertEqual(codex_res.exit_code, 2)


class TestPlanGateNextStep(unittest.TestCase):
    """Tests for repeated-hold next-step hints and end-to-end read-only tool allowance."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="along-engine-inquiry-")
        os.makedirs(os.path.join(self.temp_dir, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(os.path.join(self.temp_dir, ".along", ".session"), exist_ok=True)
        write_gates_opt_in(self.temp_dir)
        self.slug = "plan-gate-next-step"
        issue_path = os.path.join(self.temp_dir, ".along", "ISSUES", f"feat--{self.slug}.md")
        with open(issue_path, "w", encoding="utf-8") as f:
            f.write("---\nstatus: in-progress\n---\n# Plan Gate Next Step\n")
        self.key = session.session_key("claude", "sess-plan")
        self._env_patch = mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": self.key})
        self._env_patch.start()
        session.init_session(self.temp_dir, self.slug, title="Plan Gate Next Step")
        session.bind_session(self.temp_dir, self.slug, key=self.key)

    def tearDown(self):
        self._env_patch.stop()
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def _edit_event(self, rel_path="src/a.py"):
        return HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="edit_file",
            tool_args={"TargetFile": os.path.join(self.temp_dir, rel_path)},
            workspace_root=self.temp_dir,
            runtime="claude",
            conversation_id="sess-plan",
        )

    def test_third_hold_names_next_step_draft(self):
        ev = self._edit_event()
        r1 = check_mutation_authorization(ev, self.temp_dir)
        r2 = check_mutation_authorization(ev, self.temp_dir)
        r3 = check_mutation_authorization(ev, self.temp_dir)
        self.assertNotIn("Next step:", str(r1))
        self.assertNotIn("Next step:", str(r2))
        text3 = str(r3)
        self.assertIn("Next step:", text3)
        self.assertIn(f"along plan draft {self.slug}", text3)
        self.assertIn("hold 3", text3)

    def test_hint_follows_plan_state(self):
        session.write_issue_plan(self.temp_dir, self.slug, "## Steps\n- Implement change\n", "test")
        session.set_plan_status(self.temp_dir, self.slug, "needs-approval")
        ev = self._edit_event()
        check_mutation_authorization(ev, self.temp_dir)
        check_mutation_authorization(ev, self.temp_dir)
        r3 = check_mutation_authorization(ev, self.temp_dir)
        text3 = str(r3)
        self.assertIn(f"along plan approve {self.slug}", text3)
        self.assertNotIn("along plan draft", text3)

        session.set_plan_status(self.temp_dir, self.slug, "needs-rework")
        r_reset = check_mutation_authorization(ev, self.temp_dir)
        self.assertNotIn("Next step:", str(r_reset))

    def test_read_only_calls_free_end_to_end(self):
        engine = HookEngine(config=HooksConfig(), repo_root=self.temp_dir)
        adapter = ClaudeCodeAdapter()
        payloads = [
            {"tool_name": "Read", "tool_input": {"file_path": os.path.join(self.temp_dir, "src", "a.py")}},
            {"tool_name": "Grep", "tool_input": {"pattern": "foo", "path": self.temp_dir}},
            {"tool_name": "Glob", "tool_input": {"pattern": "**/*.py", "path": self.temp_dir}},
            {"tool_name": "Bash", "tool_input": {"command": "along plan status"}},
            {"tool_name": "Bash", "tool_input": {"command": "along issue find x"}},
            {"tool_name": "Bash", "tool_input": {"command": "git log -n 3"}},
        ]
        for body in payloads:
            payload = dict(body, session_id="sess-plan", cwd=self.temp_dir)
            event = adapter.parse(json.dumps(payload), HookEventType.PRE_TOOL_USE)
            result = engine.evaluate(event, repo_root=self.temp_dir)
            self.assertTrue(result.is_allowed, f"Expected allowed for {body}, got {result}")

        audit_log = os.path.join(self.temp_dir, ".along", "diagnostics", "hooks_audit.jsonl")
        if os.path.isfile(audit_log):
            with open(audit_log, "r", encoding="utf-8") as f:
                for line in f:
                    self.assertNotIn("require_plan_approval", line)

        trace = load_activity_trace(self.temp_dir, self.key)
        self.assertNotIn("plan_gate_streak", trace)



class TestHardenedIssueAnchor(unittest.TestCase):
    """Hermetic tests for session-bound check_active_issue."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp(prefix="along-anchor-test-")
        self.issues_dir = os.path.join(self.temp_dir, ".along", "ISSUES")
        os.makedirs(self.issues_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_inquiry_phase_without_bound_session_blocks_stale_issue_reuse(self):
        # Create an in-progress issue from earlier
        stale_issue = os.path.join(self.issues_dir, "feat--stale-task.md")
        with open(stale_issue, "w", encoding="utf-8") as f:
            f.write("---\nstatus: in-progress\n---\n# Stale Task\n")

        # In inquiry mode with no bound session, mutating source files must be blocked
        session.set_session_phase(self.temp_dir, "inquiry", plan_approved=False)
        target = os.path.join(self.temp_dir, "src", "app.py")
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "print(1)\n"},
            workspace_root=self.temp_dir,
            runtime="generic",
        )
        violation = check_active_issue(event, self.temp_dir)
        self.assertIsNotNone(violation)
        self.assertIn("require-active-issue", violation)

    def test_session_bound_issue_allows_modifications(self):
        # Create active session bound to active issue
        slug = "my-active-feature"
        issue_file = os.path.join(self.issues_dir, f"feat--{slug}.md")
        with open(issue_file, "w", encoding="utf-8") as f:
            f.write("---\nstatus: in-progress\n---\n# Active Feature\n")

        session.init_session(self.temp_dir, slug, title="Active Feature")
        session.approve_plan(self.temp_dir, slug)

        target = os.path.join(self.temp_dir, "src", "app.py")
        event = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": target, "CodeContent": "print(1)\n"},
            workspace_root=self.temp_dir,
            runtime="generic",
        )
        violation = check_active_issue(event, self.temp_dir)
        self.assertIsNone(violation)


if __name__ == "__main__":
    unittest.main()
