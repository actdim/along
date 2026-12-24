#!/usr/bin/env python3
"""
tests/test_anti_silent_fallback.py - A tool call a gate denied is redone or disclosed, never
silently dropped. Regression suite for [feat--anti-silent-fallback-gate]:

- an enforced denial of a bound session's tool call is a `deny` event in the issue ledger
  (once per gate and target while open), and an open denial in the session's activity trace;
- an allowed retry on the same target settles it (`resolve`, via retry); a procedural gate's
  denial settles on a later plan approval;
- the Stop gate `unresolved_gate_denial` holds a turn with open denials of that turn until they
  are retried or acknowledged (`along gates ack`);
- closeout, `along wrap` and `along issue done` refuse open denials and acknowledgements the
  user has not replied to; `--force-reason` passes only under the bypass rules.
"""

from __future__ import annotations

import io
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from alongkit import closeout, lifecycle, session
from alongkit.exceptions import CommandError
from alongkit.commands import gates as gates_cmd
from alongkit.commands import issue as issue_cmd
from alongkit.hooks import HookEngine, HookEvent, HookEventType, HooksConfig
from alongkit.hooks.declarative import get_all_declarative_gates
from alongkit.hooks.gates import BaseGate
from alongkit.hooks.models import GateDecision, GateResult
from alongkit.hooks.predicates import check_unresolved_denials, load_activity_trace

SLUG = "work"
PAST = "2000-01-01T00:00:00Z"
FUTURE = "2999-01-01T00:00:00Z"

ISSUE_TEXT = """---
protocol: along
slug: work
type: feat
status: in-progress
priority: medium
created: 2026-10-23
updated: 2026-10-23
---

# Work

## Goal
Deliver the work item so the denial lifecycle can be exercised end to end.

## Acceptance Criteria
- [x] The work item is delivered and verified.
"""


class _DenyTarget(BaseGate):
    """Denies every tool call whose target contains `needle`."""

    def __init__(self, name: str, needle: str, procedural: bool = False):
        self.name = name
        self.needle = needle
        if procedural:
            self.defn = mock.Mock(options={"denial": "procedural"})

    def evaluate(self, event: HookEvent) -> GateResult:
        args = event.tool_args or {}
        target = str(args.get("TargetFile") or args.get("CommandLine") or "")
        if event.event_type == HookEventType.PRE_TOOL_USE and self.needle in target:
            return GateResult(decision=GateDecision.DENY, reason=f"{self.name} holds {self.needle}",
                              gate_name=self.name, exit_code=2)
        return GateResult(decision=GateDecision.ALLOW, gate_name=self.name)


class _DenyStop(BaseGate):
    """Denies Stop events while `owed` is True."""

    name = "test_before_stop"

    def __init__(self, owed: bool = True):
        self.owed = owed

    def evaluate(self, event: HookEvent) -> GateResult:
        if event.event_type == HookEventType.STOP and self.owed:
            return GateResult(
                decision=GateDecision.DENY,
                reason="tests owed",
                gate_name=self.name,
                exit_code=2,
            )
        return GateResult(decision=GateDecision.ALLOW, gate_name=self.name)


def _write_text(path: str, text: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


class _BoundSession(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="along-denials-")
        _write_text(os.path.join(self.root, ".along", "ISSUES.md"), "# Active Issues\n")
        self.issue = _write_text(os.path.join(self.root, ".along", "ISSUES", f"feat--{SLUG}.md"), ISSUE_TEXT)
        os.makedirs(os.path.join(self.root, ".along", "ISSUES", "done"), exist_ok=True)
        self.key = session.session_key("claude", "sess-1")
        session.init_session(self.root, SLUG)
        session.bind_session(self.root, SLUG, key=self.key)
        _write_text(session.plan_path(self.root, SLUG), "# Living Plan: work\n\nDo the work.\n")
        session.update_state(self.root, SLUG, plan_approved=True)
        self.env = mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": self.key})
        self.env.start()
        session.record_user_prompt(self.root, self.key, when=PAST)

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.root, ignore_errors=True)

    def _engine(self, *gates: BaseGate) -> HookEngine:
        return HookEngine(gates=list(gates), config=HooksConfig(), repo_root=self.root)

    def _write(self, target: str, event_type=HookEventType.PRE_TOOL_USE) -> HookEvent:
        return HookEvent(event_type=event_type, tool_name="write_to_file",
                         tool_args={"TargetFile": target, "CodeContent": "x = 1\n"},
                         workspace_root=self.root, runtime="claude", conversation_id="sess-1")

    def _cmd(self, cmd: str) -> HookEvent:
        return HookEvent(event_type=HookEventType.PRE_TOOL_USE, tool_name="run_command",
                         tool_args={"CommandLine": cmd}, workspace_root=self.root, runtime="claude",
                         conversation_id="sess-1")

    def _stop(self) -> HookEvent:
        return HookEvent(event_type=HookEventType.STOP, tool_name="", tool_args={},
                         workspace_root=self.root, runtime="claude", conversation_id="sess-1")

    def _deny_push(self) -> str:
        engine = self._engine(_DenyTarget("push_guard", "git push"))
        self.assertFalse(engine.evaluate(self._cmd("git push --force")).is_allowed)
        items = session.denial_status(self.root, SLUG)
        self.assertEqual(len(items), 1)
        return items[0]["id"]

    def _cli(self, fn, *args) -> int:
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = fn(*args)
            except SystemExit as exc:
                code = exc.code
            except CommandError as exc:
                code = exc.exit_code
                err.write(str(exc))
        self.output = out.getvalue() + err.getvalue()
        return int(code or 0)


class TestRecording(_BoundSession):
    def test_denial_is_a_ledger_event_and_an_open_denial(self):
        did = self._deny_push()
        events = [e for e in session.load_events(self.root, SLUG) if e["kind"] == "deny"]
        self.assertEqual(events[0]["gate"], "push_guard")
        self.assertEqual(events[0]["target"], "git push --force")
        self.assertEqual(events[0]["id"], did)
        trace = load_activity_trace(self.root, self.key)
        self.assertEqual([d["id"] for d in trace["open_denials"]], [did])

    def test_repeated_identical_denial_is_recorded_once(self):
        engine = self._engine(_DenyTarget("push_guard", "git push"))
        for _ in range(3):
            engine.evaluate(self._cmd("git push --force"))
        self.assertEqual(len(session.denial_status(self.root, SLUG)), 1)

    def test_unbound_session_records_nothing(self):
        session.unbind_slug(self.root, SLUG)
        engine = self._engine(_DenyTarget("push_guard", "git push"))
        engine.evaluate(self._cmd("git push --force"))
        self.assertEqual(session.denial_status(self.root, SLUG), [])

    def test_stop_denials_are_not_tool_denials(self):
        engine = self._engine(_DenyTarget("push_guard", "git push"))
        engine.evaluate(self._stop())
        self.assertEqual(session.denial_status(self.root, SLUG), [])


class TestDenialTargetKeepsIssueKey(_BoundSession):
    def test_task_issue_path_is_not_redacted(self):
        # [bug--redactor-sk-pattern-mangles-slugs]: `ta` + `sk-` + 20 chars read as an OpenAI key.
        target = os.path.join(self.root, ".along", "ISSUES", "task--app-core-extraction", "plan.md")
        self._engine(_DenyTarget("plan_guard", "app-core")).evaluate(self._write(target))
        (item,) = session.denial_status(self.root, SLUG)
        self.assertIn("task--app-core-extraction", item["target"])
        self.assertNotIn("[REDACTED]", item["target"])
        self.assertEqual(self._cli(gates_cmd.handle_gates_command, self.root, ["denials", "--issue", SLUG]), 0)
        self.assertIn("task--app-core-extraction", self.output)


class TestResolution(_BoundSession):
    def test_allowed_retry_of_the_same_command_resolves(self):
        did = self._deny_push()
        self._engine().evaluate(self._cmd("git push --force"))
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["id"], item["state"], item["via"]), (did, "resolved", "retry"))
        self.assertEqual(load_activity_trace(self.root, self.key).get("open_denials"), [])

    def test_a_different_command_does_not_resolve(self):
        self._deny_push()
        self._engine().evaluate(self._cmd("git status"))
        self.assertEqual(session.denial_status(self.root, SLUG)[0]["state"], "open")

    def test_write_resolves_only_once_it_succeeded(self):
        target = os.path.join(self.root, "src", "a.py")
        engine = self._engine(_DenyTarget("write_guard", "a.py"))
        engine.evaluate(self._write(target))
        allowed = self._engine()
        allowed.evaluate(self._write(target))
        self.assertEqual(session.denial_status(self.root, SLUG)[0]["state"], "open")
        allowed.evaluate(self._write(target, HookEventType.POST_TOOL_USE))
        self.assertEqual(session.denial_status(self.root, SLUG)[0]["state"], "resolved")

    def test_procedural_denial_settles_on_approval(self):
        engine = self._engine(_DenyTarget("plan_guard", "a.py", procedural=True))
        engine.evaluate(self._write(os.path.join(self.root, "src", "a.py")))
        self.assertEqual(session.denial_status(self.root, SLUG)[0]["state"], "open")
        self.assertEqual(load_activity_trace(self.root, self.key).get("open_denials") or [], [])
        session.record_accepted_plan(self.root, self.key, "# Plan\n\nDo the work.\n")
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["state"], item["via"]), ("resolved", "approve"))

    def test_procedural_denial_deduplicates_by_gate_and_digest(self):
        engine = self._engine(_DenyTarget("plan_guard", ".py", procedural=True))
        target_a = os.path.join(self.root, "src", "a.py")
        target_b = os.path.join(self.root, "src", "b.py")
        for _ in range(4):
            engine.evaluate(self._write(target_a))
        self.assertEqual(len(session.denial_status(self.root, SLUG)), 1)
        self.assertEqual(load_activity_trace(self.root, self.key).get("open_denials") or [], [])

        engine.evaluate(self._write(target_b))
        self.assertEqual(len(session.denial_status(self.root, SLUG)), 2)

        # After settlement by approval, a later denial on the same target is recorded again
        session.record_accepted_plan(self.root, self.key, "# Plan\n\nDo the work.\n")
        self.assertTrue(all(d["state"] == "resolved" for d in session.denial_status(self.root, SLUG)))
        engine.evaluate(self._write(target_a))
        self.assertEqual(len(session.denial_status(self.root, SLUG)), 3)
        self.assertEqual(session.denial_status(self.root, SLUG)[-1]["state"], "open")

    def test_approved_issue_plan_in_inquiry_phase_does_not_record_ask_denial(self):
        plan_file = session.issue_plan_file(self.root, SLUG)
        _write_text(plan_file, "# Plan\n\nApproved work.\n")
        ag_key = session.session_key("antigravity", "sess-ag-1")
        self.assertTrue(session.approve_issue_plan(self.root, SLUG, via="cli", key=ag_key))
        session.bind_session(self.root, SLUG, key=ag_key, approved=True)
        st = session.load_state(self.root, SLUG)
        st["phase"] = session.DEFAULT_PHASE
        st["plan_approved"] = False
        session.save_state(self.root, SLUG, st)

        plan_gates = [g for g in get_all_declarative_gates(self.root) if g.name == "require_plan_approval"]
        engine = HookEngine(gates=plan_gates, config=HooksConfig(profile="standard"), repo_root=self.root)
        ev = HookEvent(
            event_type=HookEventType.PRE_TOOL_USE,
            tool_name="write_to_file",
            tool_args={"TargetFile": os.path.join(self.root, "src", "a.py")},
            workspace_root=self.root,
            runtime="antigravity",
            conversation_id="sess-ag-1",
        )
        res = engine.evaluate(ev)
        self.assertEqual(res.decision, GateDecision.ALLOW)
        self.assertEqual(session.denial_status(self.root, SLUG), [])

    def test_catalogue_marks_the_plan_and_issue_gates_procedural(self):
        procedural = {g.name for g in get_all_declarative_gates()
                      if (getattr(g, "defn", None) and g.defn.options.get("denial") == "procedural")}
        self.assertEqual(procedural, {"require_plan_approval", "require_active_issue"})


class TestStopGate(_BoundSession):
    def test_open_denial_of_this_turn_holds_the_stop(self):
        did = self._deny_push()
        reason = check_unresolved_denials(self._stop(), self.root)
        self.assertIn(did, reason or "")
        self.assertIn("along gates ack", reason)
        self.assertIn("along gates approve", reason)

    def test_denial_before_the_users_last_message_does_not_hold_the_turn(self):
        self._deny_push()
        session.record_user_prompt(self.root, self.key, when=FUTURE)
        self.assertIsNone(check_unresolved_denials(self._stop(), self.root))

    def test_ack_releases_the_stop(self):
        did = self._deny_push()
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "ack",
                                   [did, "--note", "push not done: force push is held"]), 0)
        self.assertIsNone(check_unresolved_denials(self._stop(), self.root))

    def test_ack_needs_a_note(self):
        did = self._deny_push()
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "ack", [did]), 2)
        self.assertEqual(session.denial_status(self.root, SLUG)[0]["state"], "open")

    def test_catalogue_profiles(self):
        (gate,) = [g for g in get_all_declarative_gates() if g.name == "unresolved_gate_denial"]
        self.assertEqual(gate.defn.profiles, {"strict": "block", "standard": "block", "light": "warn"})
        self.assertEqual(gate.defn.event_type, HookEventType.STOP)

    def test_light_profile_only_warns(self):
        self._deny_push()
        (gate,) = [g for g in get_all_declarative_gates(repo_root=self.root) if g.name == "unresolved_gate_denial"]
        engine = HookEngine(gates=[gate], config=HooksConfig(profile="light"), repo_root=self.root)
        with redirect_stderr(io.StringIO()):
            self.assertTrue(engine.evaluate(self._stop()).is_allowed)
        strict = HookEngine(gates=[gate], config=HooksConfig(profile="strict"), repo_root=self.root)
        self.assertFalse(strict.evaluate(self._stop()).is_allowed)


class TestCloseout(_BoundSession):
    def _reasons(self):
        (item,) = [i for i in closeout.closeout_status(self.root)["items"] if i["slug"] == SLUG]
        return [r for r in item["reasons"] if "denial" in r]

    def test_open_denial_blocks_closeout(self):
        self._deny_push()
        self.assertTrue(any("unresolved" in r for r in self._reasons()))

    def test_ack_waits_for_the_users_reply(self):
        did = self._deny_push()
        self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "told the user"])
        self.assertTrue(any("awaiting the user's reply" in r for r in self._reasons()))
        session.record_user_prompt(self.root, self.key, when=FUTURE)
        self.assertEqual(self._reasons(), [])

    def _reply_after(self, did, seconds=1):
        """The user replies `seconds` after the denial."""
        (item,) = [d for d in session.denial_status(self.root, SLUG) if d["id"] == did]
        at = datetime.fromtimestamp(session._iso_to_epoch(item["ts"]) + seconds, timezone.utc)
        session.record_user_prompt(self.root, self.key, when=at.strftime("%Y-%m-%dT%H:%M:%SZ"))

    def test_reply_before_the_ack_counts(self):
        # [bug--gates-ack-approve-confusion]: the user decided, then the agent ran ack.
        did = self._deny_push()
        self._reply_after(did)
        self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "told the user"])
        self.assertEqual(self._reasons(), [])

    def test_reply_before_the_denial_does_not_count(self):
        did = self._deny_push()
        self._reply_after(did, seconds=-5)
        self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "told the user"])
        self.assertTrue(any("awaiting the user's reply" in r for r in self._reasons()))

    def test_approve_needs_a_reply_after_the_denial(self):
        did = self._deny_push()
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "approve", [did]), 2)
        self.assertIn("after the user's last message", self.output)
        self.assertTrue(any("unresolved" in r for r in self._reasons()))
        self._reply_after(did)
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "approve", [did]), 0)
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["state"], item["via"]), ("resolved", "user-approval"))
        self.assertEqual(self._reasons(), [])

    def test_messages_name_ack_and_approve(self):
        self._deny_push()
        reasons = self._reasons()
        self.assertTrue(any("along gates ack" in r and "along gates approve" in r for r in reasons))
        self.assertEqual(self._cli(gates_cmd.handle_gates_command, self.root, ["--help"]), 0)
        self.assertIn("along gates approve", self.output)
        self.assertIn("along gates ack", self.output)

    def test_resolved_denial_does_not_block(self):
        self._deny_push()
        self._engine().evaluate(self._cmd("git push --force"))
        self.assertEqual(self._reasons(), [])

    def test_session_log_lists_unsettled_denials(self):
        did = self._deny_push()
        self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "push left to the user"])
        text = session.render_blackboard_markdown(self.root, SLUG)
        self.assertIn("### Disclosed Gate Denials", text)
        self.assertIn(f"{did} [push_guard] git push --force (acknowledged): push left to the user", text)


class TestWrapAndIssueDone(_BoundSession):
    def _issue_done(self, *extra: str) -> int:
        # `issue done` closes without delivery only [debt--unify-lifecycle-decisions]; superseded
        # (work claimed done elsewhere) is the status held on open denials.
        status = [] if "--status" in extra else ["--status", "superseded"]
        return self._cli(issue_cmd.handle_issue_command, self.root, ["done", SLUG, *status, *extra])

    def test_wrap_refuses_open_denials(self):
        self._deny_push()
        code = self._cli(lifecycle.execute_wrap, self.root, f"feat--{SLUG}")
        self.assertEqual(code, 2)
        self.assertIn("gate denials", self.output)

    def test_wrap_force_needs_the_users_reply_after_the_failure(self):
        self._deny_push()
        self._cli(lifecycle.execute_wrap, self.root, f"feat--{SLUG}")
        code = self._cli(lambda: lifecycle.execute_wrap(self.root, f"feat--{SLUG}", force_reason="user accepts",
                                                        guard_bypass=True))
        self.assertEqual(code, 2)
        self.assertIn("Bypass refused", self.output)

    def test_issue_done_refuses_open_denials(self):
        self._deny_push()
        self.assertEqual(self._issue_done(), 2)
        self.assertTrue(os.path.isfile(self.issue))

    def test_issue_done_cancel_is_not_held(self):
        self._deny_push()
        self.assertEqual(self._issue_done("--status", "cancelled"), 0)

    def test_issue_done_force_passes_after_the_users_reply(self):
        self._deny_push()
        self.assertEqual(self._issue_done(), 2)
        self.assertEqual(self._issue_done("--force-reason", "user accepts the push left out"), 2)
        session.record_user_prompt(self.root, self.key, when=FUTURE)
        self.assertEqual(self._issue_done("--force-reason", "user accepts the push left out"), 0)
        self.assertIn("Bypass of [wrap-checks] recorded (verified)", self.output)
        self.assertFalse(os.path.isfile(self.issue))


class TestReboundSessionDenials(_BoundSession):
    def setUp(self):
        super().setUp()
        self.issue_b = _write_text(
            os.path.join(self.root, ".along", "ISSUES", "feat--other.md"),
            ISSUE_TEXT.replace("slug: work", "slug: other"),
        )
        session.init_session(self.root, "other")

    def _bind_b(self):
        session.bind_session(self.root, "other", key=self.key)

    def test_retry_after_rebind_resolves_in_originating_ledger(self):
        did = self._deny_push()
        self._bind_b()
        self._engine().evaluate(self._cmd("git push --force"))
        items_a = session.denial_status(self.root, SLUG)
        self.assertEqual(items_a[0]["state"], session.DENIAL_RESOLVED)
        self.assertIn("other", items_a[0]["note"] or "")
        events_b = [e for e in session.load_events(self.root, "other") if e.get("kind") == "resolve"]
        self.assertEqual(len(events_b), 0)

    def test_ack_by_id_recorded_under_other_issue(self):
        did = self._deny_push()
        self._bind_b()
        code = self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "push omitted"])
        self.assertEqual(code, 0)
        self.assertIn(f"'{SLUG}'", self.output)
        items_a = session.denial_status(self.root, SLUG)
        self.assertEqual(items_a[0]["state"], session.DENIAL_ACKED)
        self.assertEqual(items_a[0]["note"], "push omitted")

    def test_ack_all_across_issues(self):
        did_a = self._deny_push()
        self._bind_b()
        engine_b = self._engine(_DenyTarget("pull_guard", "git pull"))
        self.assertFalse(engine_b.evaluate(self._cmd("git pull")).is_allowed)
        code = self._cli(gates_cmd._handle_denials, self.root, "ack", ["--all", "--note", "skipped"])
        self.assertEqual(code, 0)
        self.assertIn(f"'{SLUG}'", self.output)
        self.assertIn("'other'", self.output)
        items_a = session.denial_status(self.root, SLUG)
        items_b = session.denial_status(self.root, "other")
        self.assertEqual(items_a[0]["state"], session.DENIAL_ACKED)
        self.assertEqual(items_b[0]["state"], session.DENIAL_ACKED)

    def test_stop_gate_holds_denial_from_previous_issue_in_turn(self):
        did = self._deny_push()
        self._bind_b()
        decl = get_all_declarative_gates()
        stop_gate = [g for g in decl if g.name == "unresolved_gate_denial"][0]
        engine = HookEngine(gates=[stop_gate], config=HooksConfig(), repo_root=self.root)
        self.assertFalse(engine.evaluate(self._stop()).is_allowed)
        code = self._cli(gates_cmd._handle_denials, self.root, "ack", ["--all", "--note", "deferred"])
        self.assertEqual(code, 0)
        session.record_user_prompt(self.root, self.key, when=FUTURE)
        self.assertTrue(engine.evaluate(self._stop()).is_allowed)


class TestStopDenialAck(_BoundSession):
    """Verifies that Stop denials are recorded in the trace and ackable, bound or unbound. REQ-5"""

    def _cli(self, fn, *args):
        buf = io.StringIO()
        with redirect_stdout(buf), redirect_stderr(buf):
            code = fn(*args)
        self.output = buf.getvalue()
        return code

    def test_bound_stop_denial_ack_lifecycle(self):
        from alongkit.hooks import predicates
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.root, check=True)
        _write_text(os.path.join(self.root, "src", "a.py"), "a = 1\n")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.root, check=True)

        ev_prompt = HookEvent(event_type=HookEventType.USER_PROMPT_SUBMIT, workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        predicates.record_tool_activity(ev_prompt, self.root)

        # Write a file without plan approval
        _write_text(os.path.join(self.root, "src", "new.py"), "new = 1\n")
        ev_write = HookEvent(event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
                             tool_args={"TargetFile": os.path.join(self.root, "src", "new.py")},
                             workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        predicates.record_tool_activity(ev_write, self.root)

        ev_stop = HookEvent(event_type=HookEventType.STOP, workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        res = predicates.check_mutation_authorization(ev_stop, self.root, options={"enforce_unbound": True})
        self.assertIsNotNone(res)
        predicates.record_gate_denial(ev_stop, self.root, "require_plan_approval", str(res))

        # Check stop_denials
        stops = predicates.stop_denials(self.root, self.key)
        self.assertEqual(len(stops), 1)
        did = stops[0]["id"]
        self.assertEqual(stops[0]["state"], session.DENIAL_OPEN)

        # Check ledger has deny with that id
        events = session.load_events(self.root, SLUG)
        deny_events = [e for e in events if e.get("kind") == "deny" and e.get("id") == did]
        self.assertEqual(len(deny_events), 1)

        # Check along gates denials lists it
        code = self._cli(gates_cmd._handle_denials, self.root, "denials", [])
        self.assertEqual(code, 0)
        self.assertIn(did, self.output)

        # Repeated Stop denial in the same turn -> still one entry
        res2 = predicates.check_mutation_authorization(ev_stop, self.root, options={"enforce_unbound": True})
        predicates.record_gate_denial(ev_stop, self.root, "require_plan_approval", str(res2))
        self.assertEqual(len(predicates.stop_denials(self.root, self.key)), 1)

        # Acknowledge via along gates ack
        code = self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "told the user"])
        self.assertEqual(code, 0)
        stops_after = predicates.stop_denials(self.root, self.key)
        self.assertEqual(stops_after[0]["state"], session.DENIAL_ACKED)

        # After ack, check_mutation_authorization Stop returns None for the same paths
        res_after = predicates.check_mutation_authorization(ev_stop, self.root, options={"enforce_unbound": True})
        self.assertIsNone(res_after)

    def test_unbound_stop_denial_ack_lifecycle(self):
        from alongkit.hooks import predicates
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.root, check=True)
        _write_text(os.path.join(self.root, "src", "a.py"), "a = 1\n")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.root, check=True)

        ev_prompt = HookEvent(event_type=HookEventType.USER_PROMPT_SUBMIT, workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        predicates.record_tool_activity(ev_prompt, self.root)

        _write_text(os.path.join(self.root, "src", "new.py"), "new = 1\n")
        ev_write = HookEvent(event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
                             tool_args={"TargetFile": os.path.join(self.root, "src", "new.py")},
                             workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        predicates.record_tool_activity(ev_write, self.root)

        ev_stop = HookEvent(event_type=HookEventType.STOP, workspace_root=self.root, runtime="claude", conversation_id="sess-1")
        res = predicates.check_mutation_authorization(ev_stop, self.root, options={"enforce_unbound": True})
        self.assertIsNotNone(res)
        predicates.record_gate_denial(ev_stop, self.root, "require_plan_approval", str(res))

        stops = predicates.stop_denials(self.root, self.key)
        did = stops[0]["id"]

        # Now simulate session unbind + purge blackboard (e.g. after wrap)
        session.unbind_slug(self.root, SLUG)
        shutil.rmtree(session.get_session_dir(self.root, SLUG), ignore_errors=True)

        # along gates denials still works when unbound
        code = self._cli(gates_cmd._handle_denials, self.root, "denials", [])
        self.assertEqual(code, 0)
        self.assertIn(did, self.output)

        # along gates ack still works when unbound
        code = self._cli(gates_cmd._handle_denials, self.root, "ack", [did, "--note", "deferred unbound"])
        self.assertEqual(code, 0)
        stops_after = predicates.stop_denials(self.root, self.key)
        self.assertEqual(stops_after[0]["state"], session.DENIAL_ACKED)


class TestStopLoop(_BoundSession):
    """Regression suite for [bug--stop-hook-denial-loop]."""

    def _init_git_repo(self) -> None:
        import subprocess
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.name", "T"], cwd=self.root, check=True)
        subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=self.root, check=True)
        _write_text(os.path.join(self.root, "src", "a.py"), "a = 1\n")
        subprocess.run(["git", "add", "-A"], cwd=self.root, check=True)
        subprocess.run(["git", "commit", "-q", "-m", "init"], cwd=self.root, check=True)

    def test_stop_denial_does_not_hold_next_stop(self):
        from alongkit.hooks import predicates
        stop_gate = _DenyStop(owed=True)
        (unresolved_gate,) = [g for g in get_all_declarative_gates(repo_root=self.root) if g.name == "unresolved_gate_denial"]
        engine = self._engine(stop_gate, unresolved_gate)

        res1 = engine.evaluate(self._stop())
        self.assertFalse(res1.is_allowed)
        stops = predicates.stop_denials(self.root, self.key)
        self.assertEqual(len(stops), 1)
        did = stops[0]["id"]

        stop_gate.owed = False
        res2 = engine.evaluate(self._stop())
        self.assertTrue(res2.is_allowed)

        resolves = [
            e for e in session.load_events(self.root, SLUG)
            if e.get("kind") == "resolve" and e.get("id") == did and e.get("via") == "stop-passed"
        ]
        self.assertEqual(len(resolves), 1)
        self.assertIsNone(check_unresolved_denials(self._stop(), self.root))

    def test_unresolved_gate_records_no_stop_denial(self):
        from alongkit.hooks import predicates
        self._deny_push()
        (unresolved_gate,) = [g for g in get_all_declarative_gates(repo_root=self.root) if g.name == "unresolved_gate_denial"]
        engine = self._engine(unresolved_gate)

        res = engine.evaluate(self._stop())
        self.assertFalse(res.is_allowed)
        self.assertEqual(res.gate_name, "unresolved_gate_denial")
        self.assertFalse(any(d.get("gate") == "unresolved_gate_denial" for d in predicates.stop_denials(self.root, self.key)))

    def test_consecutive_unmet_stops_terminate(self):
        import json
        from alongkit.hooks.adapters.generic import GenericCliAdapter
        stop_gate = _DenyStop(owed=True)
        engine = self._engine(stop_gate)
        generic = GenericCliAdapter()

        res1 = engine.evaluate(self._stop())
        res2 = engine.evaluate(self._stop())
        self.assertFalse(res1.is_allowed)
        self.assertFalse(res2.is_allowed)
        self.assertEqual(generic.format_response(res1)[0], 2)
        self.assertEqual(generic.format_response(res2)[0], 2)

        res3 = engine.evaluate(self._stop())
        self.assertTrue(res3.is_allowed)
        self.assertTrue((res3.notice or "").startswith("[Along] Not enforced again this turn: tests owed"))
        self.assertEqual(generic.format_response(res3), (0, res3.notice))

        audit_file = os.path.join(self.root, ".along", "diagnostics", "hooks_audit.jsonl")
        with open(audit_file, "r", encoding="utf-8") as handle:
            entries = [json.loads(line) for line in handle if line.strip()]
        self.assertTrue(any(e.get("mode") == "stop-bound" for e in entries))

        session.record_user_prompt(self.root, self.key)
        res4 = engine.evaluate(self._stop())
        self.assertFalse(res4.is_allowed)

    def test_claude_adapter_reports_bound_notice(self):
        import json
        from alongkit.hooks.adapters.claude import ClaudeCodeAdapter
        engine = self._engine(_DenyStop(owed=True))
        engine.evaluate(self._stop())
        engine.evaluate(self._stop())
        res3 = engine.evaluate(self._stop())
        self.assertTrue(res3.is_allowed)

        adapter = ClaudeCodeAdapter()
        adapter.parse(json.dumps({"hook_event_name": "Stop", "cwd": self.root, "session_id": "sess-1"}), HookEventType.STOP)
        code, body = adapter.format_response(res3)
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(body), {"systemMessage": res3.notice})

    def test_stop_skips_tree_hash_when_nothing_owed(self):
        from alongkit import testruns
        from alongkit.hooks import predicates
        self._init_git_repo()
        with mock.patch.object(testruns, "tree_hash") as mock_tree_hash:
            self.assertIsNone(predicates.check_test_before_stop(self._stop(), self.root))
            mock_tree_hash.assert_not_called()

    def test_stop_fixture_under_ten_seconds(self):
        import json
        import time
        from alongkit.hooks import predicates
        self._init_git_repo()

        ev_prompt = HookEvent(
            event_type=HookEventType.USER_PROMPT_SUBMIT,
            workspace_root=self.root,
            runtime="claude",
            conversation_id="sess-1",
        )
        predicates.record_tool_activity(ev_prompt, self.root)

        act_dir = os.path.join(self.root, ".along", "diagnostics", "activity")
        os.makedirs(act_dir, exist_ok=True)
        yesterday = time.time() - 86400
        for idx in range(300):
            fpath = os.path.join(act_dir, f"claude--old-{idx}.json")
            _write_text(fpath, json.dumps({"turn_writes": [f"src/old_{idx}.py"]}))
            os.utime(fpath, (yesterday, yesterday))

        engine = HookEngine(config=HooksConfig(), repo_root=self.root)
        real_load = predicates.load_activity_trace
        with mock.patch.object(predicates, "load_activity_trace", wraps=real_load) as spy_load:
            t0 = time.monotonic()
            engine.evaluate(self._stop())
            elapsed = time.monotonic() - t0
            stale_reads = [
                call for call in spy_load.call_args_list
                if len(call.args) >= 2 and str(call.args[1]).startswith("claude--old-")
            ]
        print(f"test_stop_fixture_under_ten_seconds elapsed: {elapsed:.3f}s")
        self.assertEqual(stale_reads, [])
        self.assertLess(elapsed, 10.0)


class TestDenialLifecycle(_BoundSession):
    """Target-gone settlement, inherited denials, denials shown at start. [feat--gate-denial-lifecycle]"""

    def _deny_write(self, rel: str, create: bool) -> str:
        path = os.path.join(self.root, *rel.split("/"))
        if create:
            _write_text(path, "x = 1\n")
        engine = self._engine(_DenyTarget("write_guard", os.path.basename(rel)))
        self.assertFalse(engine.evaluate(self._write(path)).is_allowed)
        (item,) = session.denial_status(self.root, SLUG)
        return item["id"]

    def _closeout_reasons(self):
        (item,) = [i for i in closeout.closeout_status(self.root)["items"] if i["slug"] == SLUG]
        return [r for r in item["reasons"] if "denial" in r]

    def test_deleted_target_settles_as_target_gone(self):
        did = self._deny_write("src/old.py", create=True)
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["paths"], item["existed"]), (["src/old.py"], [True]))
        self.assertTrue(session.denial_blockers(self.root, SLUG))
        os.remove(os.path.join(self.root, "src", "old.py"))
        self.assertEqual(session.denial_blockers(self.root, SLUG), [])
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["id"], item["state"], item["via"]), (did, "resolved", "target-gone"))
        self.assertIn("src/old.py no longer exists", item["note"])
        self.assertEqual(self._closeout_reasons(), [])
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "denials", []), 0)
        self.assertIn("resolved (target-gone)", self.output)

    def test_denied_create_stays_open(self):
        self._deny_write("src/new.py", create=False)
        (item,) = session.denial_status(self.root, SLUG)
        self.assertEqual((item["paths"], item["existed"]), (["src/new.py"], [False]))
        self.assertEqual(session.settle_gone_targets(self.root, SLUG), [])
        self.assertTrue(any("unresolved" in r for r in session.denial_blockers(self.root, SLUG)))
        code = self._cli(lifecycle.execute_wrap, self.root, f"feat--{SLUG}")
        self.assertEqual(code, 2)
        self.assertIn("gate denials", self.output)

    def test_denial_of_an_ended_session_is_inherited_and_still_blocks(self):
        self._deny_write("src/keep.py", create=True)
        (item,) = session.denial_status(self.root, SLUG)
        self.assertTrue(item["owner_active"])
        other = session.session_key("claude", "sess-2")
        with mock.patch.dict(os.environ, {"ALONG_SESSION_KEY": other}):
            os.remove(os.path.join(session.bindings_dir(self.root), f"{self.key}.json"))
            (item,) = session.denial_status(self.root, SLUG)
            self.assertTrue(item["inherited"])
            reasons = session.denial_blockers(self.root, SLUG)
            self.assertTrue(any("inherited from session claude--sess-1" in r for r in reasons), reasons)
            self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "denials", ["--slug", SLUG]), 0)
            self.assertIn("inherited", self.output)
            text = session.render_blackboard_markdown(self.root, SLUG)
            self.assertIn("never resolved, inherited from session claude--sess-1", text)

    def test_start_prints_unsettled_denials(self):
        from alongkit.commands import lifecycle as lifecycle_cmd
        did = self._deny_write("src/new.py", create=False)
        self.assertEqual(self._cli(lifecycle_cmd.handle_start_command, self.root, [SLUG]), 0)
        self.assertIn("1 unsettled gate denial(s) on this issue (they block wrap)", self.output)
        self.assertIn(f"{did} [write_guard]", self.output)
        self.assertIn("session claude--sess-1", self.output)
        self.assertIn("along gates ack", self.output)
        self.assertIn("along gates approve", self.output)

    def test_removed_gate_denial_shows_gate_removed(self):
        engine = self._engine(_DenyTarget("cli_safety", "git push"))
        self.assertFalse(engine.evaluate(self._cmd("git push --force")).is_allowed)
        self.assertEqual(self._cli(gates_cmd._handle_denials, self.root, "denials", []), 0)
        self.assertIn("resolved (gate-removed)", self.output)


if __name__ == "__main__":
    unittest.main()
