#!/usr/bin/env python3
"""
tests/test_hooks_transcript.py - opt-in hook transcript and `along transcript view|stats`.
[feat--hook-transcript-stream]
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

import hermetic
from alongkit.commands.transcript import handle_transcript_command
from alongkit.hooks import GateDecision, GateResult, HookEvent, HookEventType, HooksConfig
from alongkit.hooks import transcript

HOOK = os.path.join(SCRIPTS_DIR, "along_hook.py")
SECRET = "ghp_" + "a1B2c3D4e5F6g7H8i9J0k1L2m3N4o5P6q7R8"  # along: allow-no-tracked-secrets


def _tx_put(path: str, text: str = "") -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    return path


def _event(tool: str = "Bash", command: str = "echo hi",
           kind: HookEventType = HookEventType.PRE_TOOL_USE) -> HookEvent:
    return HookEvent(event_type=kind, tool_name=tool, tool_args={"command": command},
                     runtime="claude", conversation_id="conv-1")


def _tx_lines(path: str) -> list:
    with open(path, "r", encoding="utf-8") as handle:
        return [json.loads(ln) for ln in handle if ln.strip()]


class _Root(unittest.TestCase):
    def setUp(self):
        self.root = hermetic.temp_dir(self, "transcript")
        _tx_put(os.path.join(self.root, ".along", "ISSUES.md"), "# Active Issues\n")


class TestEnabled(unittest.TestCase):
    def test_off_by_default(self):
        with mock.patch.dict(os.environ, {transcript.TRANSCRIPT_ENV: ""}):
            self.assertFalse(transcript.enabled(HooksConfig()))
            self.assertFalse(transcript.enabled(None))

    def test_flag_config_and_env_turn_it_on(self):
        with mock.patch.dict(os.environ, {transcript.TRANSCRIPT_ENV: ""}):
            self.assertTrue(transcript.enabled(HooksConfig(), flag=True))
            self.assertTrue(transcript.enabled(HooksConfig(record_transcript=True)))
        with mock.patch.dict(os.environ, {transcript.TRANSCRIPT_ENV: "1"}):
            self.assertTrue(transcript.enabled(HooksConfig()))

    def test_stream_names(self):
        self.assertEqual(transcript.stream_name(None), "_unbound")
        self.assertEqual(transcript.stream_name("hook-transcript-stream"), "hook-transcript-stream")
        self.assertEqual(transcript.stream_name("../../etc"), "etc")


class TestRecord(_Root):
    def test_line_per_call_redacted_and_gitignored(self):
        allow = GateResult(decision=GateDecision.ALLOW)
        deny = GateResult(decision=GateDecision.DENY, gate_name="require-plan-approval",
                          reason="plan not approved " + "x" * 600, exit_code=2)
        transcript.record(self.root, _event(command=f"curl -H 'token {SECRET}' x"), allow,
                          "enforce", 3.25, "my-issue")
        path = transcript.record(self.root, _event("Write"), deny, "enforce", 1.0, "my-issue")
        self.assertTrue(path.endswith(os.path.join("transcripts", "my-issue.jsonl")))
        lines = _tx_lines(path)
        self.assertEqual(len(lines), 2)
        first, second = lines
        self.assertEqual(first["schema"], transcript.TRANSCRIPT_SCHEMA)
        self.assertEqual((first["event"], first["tool"], first["decision"]), ("PreToolUse", "Bash", "allow"))
        self.assertEqual(first["duration_ms"], 3.2)
        self.assertNotIn(SECRET, json.dumps(first))
        self.assertEqual((second["decision"], second["gate"]), ("deny", "require-plan-approval"))
        self.assertLessEqual(len(second["reason"]), transcript.REASON_MAX)
        ignore = os.path.join(self.root, ".along", "diagnostics", ".gitignore")
        self.assertTrue(os.path.isfile(ignore))

    def test_unbound_calls_go_to_unbound_stream(self):
        path = transcript.record(self.root, _event(), GateResult(), "shadow", None, None)
        self.assertEqual(os.path.basename(path), "_unbound.jsonl")
        self.assertEqual(_tx_lines(path)[0]["mode"], "shadow")

    def test_write_failure_never_raises(self):
        with mock.patch("alongkit.hooks.transcript.os.makedirs", side_effect=OSError("disk full")):
            self.assertIsNone(transcript.record(self.root, _event(), GateResult(), "enforce", 1.0, "x"))

    def test_rotation_keeps_one_generation(self):
        with mock.patch.object(transcript, "ROTATE_BYTES", 200):
            for _ in range(6):
                transcript.record(self.root, _event(), GateResult(), "enforce", 1.0, "rot")
        tdir = transcript.transcripts_dir(self.root)
        self.assertTrue(os.path.isfile(os.path.join(tdir, "rot.1.jsonl")))
        # Every line is over 200 B, so each write rotates: one line here, one in .1.
        self.assertEqual(len(transcript.load_entries(self.root, "rot")), 2)
        self.assertEqual([s["name"] for s in transcript.list_streams(self.root)], ["rot"])


class TestStatsAndCli(_Root):
    def setUp(self):
        super().setUp()
        deny = GateResult(decision=GateDecision.DENY, gate_name="workspace-containment", exit_code=2)
        for ms, tool, result in ((2.0, "Bash", GateResult()), (4.0, "Read", GateResult()),
                                 (6.0, "Write", deny), (8.0, "Bash", GateResult())):
            transcript.record(self.root, _event(tool), result, "enforce", ms, "demo")

    def _cli(self, *args: str) -> tuple:
        out = io.StringIO()
        with redirect_stdout(out):
            code = handle_transcript_command(self.root, list(args))
        return code, out.getvalue()

    def test_compute_stats(self):
        stats = transcript.compute_stats(transcript.load_entries(self.root, "demo"))
        self.assertEqual(stats["calls"], 4)
        self.assertEqual(stats["by_tool"], {"Bash": 2, "Read": 1, "Write": 1})
        self.assertEqual(stats["by_decision"], {"allow": 3, "deny": 1})
        self.assertEqual(stats["by_gate"], {"workspace-containment": 1})
        self.assertEqual(stats["deny_rate"], 0.25)
        self.assertEqual(stats["hook_ms_p95"], 8.0)

    def test_stats_text_and_json(self):
        code, text = self._cli("stats", "feat--demo")
        self.assertEqual(code, 0)
        self.assertIn("Transcript 'demo': 4 call(s)", text)
        self.assertIn("workspace-containment", text)
        code, raw = self._cli("stats", "demo", "--json")
        self.assertEqual(json.loads(raw)["calls"], 4)

    def test_view_limit_and_list(self):
        code, text = self._cli("view", "demo", "--limit", "2")
        self.assertEqual(code, 0)
        self.assertIn("last 2 of 4", text)
        self.assertIn("deny [workspace-containment]", text)
        code, raw = self._cli("view", "demo", "--json")
        self.assertEqual(len(json.loads(raw)), 4)
        code, text = self._cli("list")
        self.assertIn("demo", text)

    def test_bad_input(self):
        self.assertEqual(self._cli("view", "demo", "--limit", "x")[0], 2)
        self.assertEqual(self._cli("nope")[0], 2)
        self.assertEqual(self._cli("--help")[0], 0)


class TestTranscriptHookProcess(_Root):
    """The hook as a runtime runs it: recording follows hooks.record_transcript."""

    def _run(self, *extra: str):
        env = hermetic.isolated_home_env()
        env.pop("CLAUDE_PROJECT_DIR", None)
        env.pop(transcript.TRANSCRIPT_ENV, None)
        payload = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": self.root,
                   "session_id": "s-1", "tool_input": {"command": f"echo {SECRET}"}}
        return subprocess.run([sys.executable, HOOK, "--runtime", "claude", "--event", "PreToolUse",
                               *extra], input=json.dumps(payload).encode("utf-8"),
                              capture_output=True, env=env, cwd=self.root, timeout=120)

    def _stream(self) -> str:
        return os.path.join(self.root, ".along", "diagnostics", "transcripts", "_unbound.jsonl")

    def test_off_by_default(self):
        done = self._run()
        self.assertIn(done.returncode, (0, 2), done.stderr)
        self.assertFalse(os.path.exists(self._stream()))

    def test_config_turns_it_on(self):
        _tx_put(os.path.join(self.root, ".along", "config.yaml"),
             "version: 1\nhooks:\n  record_transcript: true\n")
        done = self._run()
        self.assertIn(done.returncode, (0, 2), done.stderr)
        lines = _tx_lines(self._stream())
        self.assertEqual(len(lines), 1)
        # The tool name is the adapter's normalized one (Bash -> run_command).
        self.assertEqual((lines[0]["runtime"], lines[0]["tool"]), ("claude", "run_command"))
        self.assertNotIn(SECRET, json.dumps(lines[0]))
        self.assertIsInstance(lines[0]["duration_ms"], float)

    def test_flag_turns_it_on(self):
        self._run("--transcript")
        self.assertEqual(len(_tx_lines(self._stream())), 1)


if __name__ == "__main__":
    unittest.main()
