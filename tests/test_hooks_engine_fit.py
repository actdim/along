#!/usr/bin/env python3
"""
tests/test_hooks_engine_fit.py - The hooks stop work on a repository the engine does not fit.

[debt--installed-engine-drift] REQ-4: a write, a delete, a command and a prompt are refused,
a read is allowed, a turn may end. The stop is a precondition of the pipeline, not a gate:
no profile or mode switches it off and its denial is not an unresolved gate denial.
"""

from __future__ import annotations

import json
import os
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
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import migration, proc, semver, textio
from alongkit import version as along_version
from alongkit.hooks import GateDecision, HookEngine, HookEvent, HookEventType, HooksConfig, get_adapter
from alongkit.hooks import engine as hook_engine
from alongkit.hooks import predicates
from alongkit.hooks.config import HookMode

NEWER = semver.calculate_next(along_version.CURRENT_PROTOCOL_VERSION, "patch")
HOOK = os.path.join(SCRIPTS_DIR, "along_hook.py")


def _record_version(root: str, version: str) -> None:
    textio.write_text(os.path.join(root, ".along", migration.STATE_FILENAME), f"{version}\n")


class TestEngineStop(unittest.TestCase):
    def setUp(self) -> None:
        self.root = hermetic.make_repo_fixture(test=self)
        _record_version(self.root, NEWER)
        home = mock.patch.dict(os.environ, {"ALONG_HOME": hermetic.temp_dir(self, "home")})
        home.start()
        self.addCleanup(home.stop)

    def _event(self, kind: HookEventType, tool: str = "", **args: object) -> HookEvent:
        return HookEvent(event_type=kind, tool_name=tool, tool_args=dict(args),
                         workspace_root=self.root, runtime="claude", conversation_id="s-1")

    def _evaluate(self, event: HookEvent, config: HooksConfig | None = None):
        return HookEngine(repo_root=self.root, config=config).evaluate(event, repo_root=self.root)

    def test_a_write_is_denied_with_the_remedy(self) -> None:
        result = self._evaluate(self._event(
            HookEventType.PRE_TOOL_USE, "write_to_file",
            TargetFile=os.path.join(self.root, "notes.txt"), CodeContent="x\n"))
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertEqual(result.gate_name, hook_engine.ENGINE_STOP_NAME)
        self.assertIn(NEWER, result.reason)
        self.assertIn(along_version.CURRENT_PROTOCOL_VERSION, result.reason)
        self.assertIn("user", result.reason.lower())

    def test_a_delete_a_command_a_subagent_and_an_unknown_tool_are_denied(self) -> None:
        for tool, args in (("delete_file", {"TargetFile": os.path.join(self.root, "README.md")}),
                           ("run_command", {"CommandLine": "along update"}),
                           ("run_command", {"CommandLine": "git status"}),
                           ("Task", {"prompt": "do it"}),
                           ("SomeToolNoAdapterMaps", {})):
            with self.subTest(tool=tool, args=args):
                result = self._evaluate(self._event(HookEventType.PRE_TOOL_USE, tool, **args))
                self.assertEqual(result.decision, GateDecision.DENY)

    def test_a_read_and_a_search_are_allowed(self) -> None:
        for tool in ("view_file", "list_dir", "grep_search"):
            with self.subTest(tool=tool):
                result = self._evaluate(self._event(
                    HookEventType.PRE_TOOL_USE, tool,
                    AbsolutePath=os.path.join(self.root, "README.md")))
                self.assertEqual(result.decision, GateDecision.ALLOW)

    def test_a_prompt_is_refused(self) -> None:
        result = self._evaluate(self._event(HookEventType.USER_PROMPT_SUBMIT))
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn(NEWER, result.reason)

    def test_a_turn_may_end_and_is_told_why(self) -> None:
        result = self._evaluate(self._event(HookEventType.STOP))
        self.assertEqual(result.decision, GateDecision.ALLOW)
        self.assertIn(NEWER, result.notice)

    def test_no_mode_or_profile_switches_it_off(self) -> None:
        event = self._event(HookEventType.PRE_TOOL_USE, "write_to_file",
                            TargetFile=os.path.join(self.root, "notes.txt"), CodeContent="x\n")
        for config in (HooksConfig(mode=HookMode.SHADOW), HooksConfig(mode=HookMode.OFF)):
            with self.subTest(mode=config.mode):
                self.assertEqual(self._evaluate(event, config).decision, GateDecision.DENY)

    def test_the_denial_is_not_an_unresolved_gate_denial(self) -> None:
        from alongkit import session
        event = self._event(HookEventType.PRE_TOOL_USE, "write_to_file",
                            TargetFile=os.path.join(self.root, "notes.txt"), CodeContent="x\n")
        with mock.patch.object(hook_engine, "record_gate_denial") as recorded:
            self._evaluate(event)
        recorded.assert_not_called()
        key = predicates.event_session_key(event)
        self.assertFalse(predicates.load_activity_trace(self.root, key).get("stop_denials"))
        self.assertIsNone(session.last_user_prompt_at(self.root, key))

    def test_the_catalogue_gates_are_not_run(self) -> None:
        gate = mock.Mock()
        gate.name = "probe"
        engine = HookEngine(gates=[gate], config=HooksConfig(), repo_root=self.root)
        engine.evaluate(self._event(HookEventType.PRE_TOOL_USE, "view_file",
                                    AbsolutePath=os.path.join(self.root, "README.md")),
                        repo_root=self.root)
        gate.evaluate.assert_not_called()

    def test_a_repository_below_the_range_is_stopped_too(self) -> None:
        _record_version(self.root, "1.0.0")
        result = self._evaluate(self._event(HookEventType.PRE_TOOL_USE, "run_command",
                                            CommandLine="along update"))
        self.assertEqual(result.decision, GateDecision.DENY)
        self.assertIn("along update", result.reason)

    def test_a_fitting_repository_is_not_stopped(self) -> None:
        _record_version(self.root, along_version.CURRENT_PROTOCOL_VERSION)
        result = self._evaluate(self._event(HookEventType.STOP))
        self.assertNotEqual(result.gate_name, hook_engine.ENGINE_STOP_NAME)
        self.assertFalse(result.notice and NEWER in result.notice)

    def test_a_newer_layout_revision_is_stopped(self) -> None:
        _record_version(self.root, along_version.CURRENT_PROTOCOL_VERSION)
        textio.write_text(os.path.join(self.root, ".along", migration.LAYOUT_FILENAME),
                          f"{migration.MIGRATION_REVISION + 1}\n")
        result = self._evaluate(self._event(HookEventType.PRE_TOOL_USE, "run_command",
                                            CommandLine="git status"))
        self.assertEqual(result.decision, GateDecision.DENY)


class TestEngineStopThroughTheHookCommand(unittest.TestCase):
    """The same stop as the runtimes see it: the hook process, its exit code and output."""

    def setUp(self) -> None:
        self.root = hermetic.make_repo_fixture(test=self)
        _record_version(self.root, NEWER)
        self.env = hermetic.isolated_home_env()
        self.env["ALONG_HOME"] = hermetic.temp_dir(self, "home")

    def _run(self, runtime: str, event: str, payload: dict):
        payload = dict(payload, cwd=self.root, session_id="s-1", hook_event_name=event)
        return proc.run_capture(
            [sys.executable, HOOK, "--runtime", runtime, "--event", event],
            cwd=self.root, env=self.env, stdin_text=json.dumps(payload), timeout=120)

    def test_claude_write_is_blocked(self) -> None:
        res = self._run("claude", "PreToolUse", {
            "tool_name": "Write",
            "tool_input": {"file_path": os.path.join(self.root, "notes.txt"), "content": "x\n"}})
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(NEWER, res.stderr)

    def test_claude_command_is_blocked_whatever_it_is(self) -> None:
        res = self._run("claude", "PreToolUse", {
            "tool_name": "Bash", "tool_input": {"command": "along update --global"}})
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)

    def test_claude_read_is_allowed(self) -> None:
        res = self._run("claude", "PreToolUse", {
            "tool_name": "Read", "tool_input": {"file_path": os.path.join(self.root, "README.md")}})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def test_claude_prompt_is_blocked(self) -> None:
        res = self._run("claude", "UserPromptSubmit", {"prompt": "continue"})
        self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
        self.assertIn(NEWER, res.stderr)

    def test_claude_stop_is_allowed_with_the_message(self) -> None:
        res = self._run("claude", "Stop", {})
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertIn(NEWER, json.loads(res.stdout)["systemMessage"])

    def test_codex_prompt_is_blocked(self) -> None:
        res = self._run("codex", "UserPromptSubmit", {"prompt": "continue"})
        self.assertEqual(json.loads(res.stdout).get("decision"), "block", res.stdout + res.stderr)


class TestPromptNotice(unittest.TestCase):
    """A notice on an allowed prompt reaches the agent as added context."""

    def test_claude_renders_a_prompt_notice_as_additional_context(self) -> None:
        from alongkit.hooks import GateResult
        adapter = get_adapter("claude")
        adapter.parse(json.dumps({"prompt": "hi"}), event_type=HookEventType.USER_PROMPT_SUBMIT)
        code, body = adapter.format_response(GateResult(notice="read this"))
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(body)["hookSpecificOutput"],
                         {"hookEventName": "UserPromptSubmit", "additionalContext": "read this"})


if __name__ == "__main__":
    unittest.main()
