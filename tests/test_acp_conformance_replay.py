#!/usr/bin/env python3
"""
tests/test_acp_conformance_replay.py - Offline NDJSON conformance replay per bridged runtime (REQ-7).

Replays recorded fixtures under tests/fixtures/acp/<folder>/ through AcpRunner and
tests/support/fake_acp_agent.py with no network and no installed runtime binary.
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import daemon, proc, session, textio
from alongkit.acp import events as acp_events
from alongkit.runner import registry
from alongkit.runner.acp_runner import AcpRunner
import hermetic

FAKE_AGENT = os.path.join(REPO_ROOT, "tests", "support", "fake_acp_agent.py")
FIXTURES_ROOT = os.path.join(REPO_ROOT, "tests", "fixtures", "acp")


def _extract_fixture_session_id(ndjson_path: str) -> Optional[str]:
    with open(ndjson_path, "r", encoding="utf-8", errors="replace") as handle:
        for raw in handle:
            line = raw.strip()
            if not line:
                continue
            rec = json.loads(line)
            if rec.get("dir") == "recv":
                msg = rec.get("msg") or {}
                res = msg.get("result")
                if isinstance(res, dict) and res.get("sessionId"):
                    return str(res["sessionId"])
    return None


def _start_auto_approver(esc_dir: str, stop_ev: threading.Event) -> threading.Thread:
    def _loop() -> None:
        answered: set[str] = set()
        while not stop_ev.is_set():
            if os.path.isdir(esc_dir):
                for fname in os.listdir(esc_dir):
                    if not fname.endswith(".request.json") or fname in answered:
                        continue
                    req_path = os.path.join(esc_dir, fname)
                    try:
                        req = json.loads(textio.read_text(req_path, strict=True))
                    except (OSError, ValueError):
                        continue
                    req_id = req.get("req_id")
                    if not req_id:
                        continue
                    dec_path = os.path.join(esc_dir, f"{req_id}.decision.json")
                    if not os.path.exists(dec_path):
                        textio.write_text(
                            dec_path,
                            json.dumps({
                                "schema": 1,
                                "req_id": req_id,
                                "decision": "allow",
                            }),
                            newline="\n",
                        )
                    answered.add(fname)
            stop_ev.wait(0.05)

    thread = threading.Thread(target=_loop, daemon=True)
    thread.start()
    return thread


def _read_replay_events(events_path: str) -> List[Dict[str, Any]]:
    if not os.path.isfile(events_path):
        return []
    with open(events_path, "r", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


class _AcpReplayMixin:
    fixture_folder: str = ""
    registry_name: str = ""

    def _fixture_pair(self, name: str) -> tuple[str, str]:
        folder = os.path.join(FIXTURES_ROOT, self.fixture_folder)
        ndjson = os.path.join(folder, f"{name}.ndjson")
        summary = os.path.join(folder, f"{name}.summary.json")
        if not os.path.isfile(ndjson):
            self.skipTest(f"no {name} fixture")
        return ndjson, summary

    def _setup_replay_repo(self) -> tuple[str, str, Any]:
        repo_root = hermetic.make_repo_fixture(prefix=f"along-replay-{self.fixture_folder}-")
        self.addCleanup(hermetic.rmtree, repo_root)
        along_home = hermetic.along_home(self)
        issues_dir = os.path.join(repo_root, ".along", "ISSUES")
        os.makedirs(issues_dir, exist_ok=True)
        textio.write_text(
            os.path.join(issues_dir, "task--replay.md"),
            "---\nprotocol: along\nslug: replay\ntype: task\nstatus: in-progress\n---\n# Replay\n",
            newline="\n",
        )
        session.init_session(repo_root, "replay", title="Replay")
        spec = registry.get_spec(self.registry_name)
        self.assertIsNotNone(spec)
        return repo_root, along_home, spec

    def _assert_seq_and_schema(self, events: List[Dict[str, Any]]) -> None:
        self.assertTrue(events, "expected at least one run event")
        self.assertEqual([e["seq"] for e in events], list(range(1, len(events) + 1)))
        for ev in events:
            self.assertEqual(acp_events.validate_run_event(ev), [], f"invalid event: {ev}")

    def test_handshake_matches_pinned_version(self) -> None:
        ndjson, summary_path = self._fixture_pair("handshake")
        repo_root, along_home, spec = self._setup_replay_repo()
        with open(summary_path, "r", encoding="utf-8") as handle:
            summary = json.load(handle)
        events_path = os.path.join(repo_root, "handshake.events.jsonl")
        run_spec = {
            "canonical_name": spec.canonical_name,
            "hook_runtime": spec.hook_runtime,
            "acp_command": [sys.executable, FAKE_AGENT, ndjson, "--allow-missing-methods"],
            "role_modes": spec.role_modes,
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=(None, None)):
            runner = AcpRunner(
                repo_root=repo_root,
                issue_slug="replay",
                spec=run_spec,
                events_file=events_path,
            )
            rec = runner.execute_run("handshake check", role="implementer", run_id=f"{self.fixture_folder}-hs")
        caps = rec["acp_capabilities"]
        self.assertIsInstance(caps, dict)
        self.assertEqual(caps["agent_info"]["version"], spec.pinned_version)
        self.assertEqual(caps["agent_info"]["name"], summary["agent_info"]["name"])
        self._assert_seq_and_schema(_read_replay_events(events_path))

    def test_create_allow_replay(self) -> None:
        ndjson, summary_path = self._fixture_pair("create-allow")
        repo_root, along_home, spec = self._setup_replay_repo()
        with open(summary_path, "r", encoding="utf-8") as handle:
            summary = json.load(handle)
        events_path = os.path.join(repo_root, "create.events.jsonl")
        esc_dir = os.path.join(repo_root, "esc")
        stop_ev = threading.Event()
        approver = _start_auto_approver(esc_dir, stop_ev)
        run_spec = {
            "canonical_name": spec.canonical_name,
            "hook_runtime": spec.hook_runtime,
            "acp_command": [sys.executable, FAKE_AGENT, ndjson, "--allow-missing-methods"],
            "role_modes": spec.role_modes,
        }
        try:
            with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
                 mock.patch("alongkit.inference.prepare_launch", return_value=(None, None)):
                runner = AcpRunner(
                    repo_root=repo_root,
                    issue_slug="replay",
                    spec=run_spec,
                    events_file=events_path,
                    escalation_dir=esc_dir,
                    escalation_timeout=5.0,
                )
                rec = runner.execute_run("create probe", role="implementer", run_id=f"{self.fixture_folder}-cr")
        finally:
            stop_ev.set()
            approver.join(timeout=2.0)

        events = _read_replay_events(events_path)
        self._assert_seq_and_schema(events)
        self.assertEqual(rec["acp_capabilities"]["agent_info"]["version"], spec.pinned_version)
        sid = rec["acp_session_id"]
        binding = os.path.join(repo_root, ".along", ".session", "bindings", f"{spec.hook_runtime}--{sid}.json")
        self.assertTrue(os.path.isfile(binding), f"expected binding file {binding}")

        kinds = {e["kind"] for e in events}
        if summary.get("tool_calls"):
            self.assertTrue(
                "tool_call.started" in kinds or "tool_call.updated" in kinds or "tool_call.completed" in kinds,
                f"expected tool_call events for {self.fixture_folder}, got {sorted(kinds)}",
            )
        if summary.get("agent_text"):
            self.assertIn("message.delta", kinds)
        if summary.get("prompt_result_usage") or summary.get("update_usage"):
            self.assertIn("usage.updated", kinds)
        if summary.get("permission_requests"):
            req_files = [f for f in os.listdir(esc_dir) if f.endswith(".request.json")] if os.path.isdir(esc_dir) else []
            self.assertTrue(req_files, f"expected escalation file for {self.fixture_folder}")

    def test_cancel_replay(self) -> None:
        ndjson, _ = self._fixture_pair("cancel")
        repo_root, along_home, spec = self._setup_replay_repo()
        events_path = os.path.join(repo_root, "cancel.events.jsonl")
        cancel_ev = threading.Event()
        timer = threading.Timer(0.4, cancel_ev.set)
        run_spec = {
            "canonical_name": spec.canonical_name,
            "hook_runtime": spec.hook_runtime,
            "acp_command": [
                sys.executable, FAKE_AGENT, ndjson,
                "--allow-missing-methods", "--delay-method", "session/prompt:5.0",
            ],
            "role_modes": spec.role_modes,
        }
        timer.start()
        try:
            with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
                 mock.patch("alongkit.inference.prepare_launch", return_value=(None, None)):
                runner = AcpRunner(
                    repo_root=repo_root,
                    issue_slug="replay",
                    spec=run_spec,
                    events_file=events_path,
                    cancel_event=cancel_ev,
                )
                rec = runner.execute_run("count to 300", role="implementer", run_id=f"{self.fixture_folder}-cn")
        finally:
            timer.cancel()

        events = _read_replay_events(events_path)
        self._assert_seq_and_schema(events)
        self.assertIn("turn.cancelled", {e["kind"] for e in events})
        self.assertEqual(rec["outcome"], "cancelled")
        sidecar = daemon.get_run_agent_path(repo_root, f"{self.fixture_folder}-cn")
        self.assertFalse(os.path.exists(sidecar))

    def test_resume_replay(self) -> None:
        ndjson, _ = self._fixture_pair("resume")
        session_id = _extract_fixture_session_id(ndjson)
        if not session_id:
            self.skipTest("resume fixture has no recorded sessionId")
        repo_root, along_home, spec = self._setup_replay_repo()
        events_path = os.path.join(repo_root, "resume.events.jsonl")
        log_path = os.path.join(repo_root, "resume.log.jsonl")
        run_spec = {
            "canonical_name": spec.canonical_name,
            "hook_runtime": spec.hook_runtime,
            "acp_command": [sys.executable, FAKE_AGENT, ndjson, "--allow-missing-methods", "--log", log_path],
            "role_modes": spec.role_modes,
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=(None, None)):
            runner = AcpRunner(
                repo_root=repo_root,
                issue_slug="replay",
                spec=run_spec,
                events_file=events_path,
                resume_session_id=session_id,
            )
            rec = runner.execute_run("what word?", role="implementer", run_id=f"{self.fixture_folder}-rs")

        self._assert_seq_and_schema(_read_replay_events(events_path))
        self.assertEqual(rec["restored_via"], "session/resume")
        with open(log_path, "r", encoding="utf-8") as handle:
            methods = [json.loads(line)["msg"].get("method") for line in handle if line.strip()]
        self.assertIn("session/resume", methods)

    def test_deny_allow_replay(self) -> None:
        ndjson, _ = self._fixture_pair("deny-allow")
        repo_root, along_home, spec = self._setup_replay_repo()
        events_path = os.path.join(repo_root, "deny.events.jsonl")
        esc_dir = os.path.join(repo_root, "esc-deny")
        log_path = os.path.join(repo_root, "deny.log.jsonl")
        stop_ev = threading.Event()
        approver = _start_auto_approver(esc_dir, stop_ev)
        if self.fixture_folder == "opencode":
            ledger_path = os.path.join(session.get_session_dir(repo_root, "replay"), session.EVENTS_FILENAME)
            textio.write_text(
                ledger_path,
                json.dumps({
                    "ts": "2099-01-01T00:00:00Z",
                    "kind": "deny",
                    "gate": "unresolved-gate-denial",
                    "reason": "Turn Completion Rejected [gate: unresolved-gate-denial]",
                }) + "\n",
                newline="\n",
            )
        run_spec = {
            "canonical_name": spec.canonical_name,
            "hook_runtime": spec.hook_runtime,
            "acp_command": [
                sys.executable, FAKE_AGENT, ndjson,
                "--allow-missing-methods", "--repeat-prompt-error", "--log", log_path,
            ],
            "role_modes": spec.role_modes,
        }
        try:
            with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
                 mock.patch("alongkit.inference.prepare_launch", return_value=(None, None)):
                runner = AcpRunner(
                    repo_root=repo_root,
                    issue_slug="replay",
                    spec=run_spec,
                    events_file=events_path,
                    escalation_dir=esc_dir,
                    escalation_timeout=5.0,
                )
                rec = runner.execute_run("edit projection", role="implementer", run_id=f"{self.fixture_folder}-dn")
        finally:
            stop_ev.set()
            approver.join(timeout=2.0)

        events = _read_replay_events(events_path)
        self._assert_seq_and_schema(events)
        if self.fixture_folder == "opencode":
            self.assertEqual(rec["outcome"], "fail")
            self.assertIn("stage.failed", {e["kind"] for e in events})
            with open(log_path, "r", encoding="utf-8") as handle:
                methods = [json.loads(line)["msg"].get("method") for line in handle if line.strip()]
            self.assertEqual(methods.count("session/prompt"), 2)


class TestOpencodeReplay(_AcpReplayMixin, unittest.TestCase):
    fixture_folder = "opencode"
    registry_name = "opencode"


class TestClaudeReplay(_AcpReplayMixin, unittest.TestCase):
    fixture_folder = "claude"
    registry_name = "claude"


class TestAgyReplay(_AcpReplayMixin, unittest.TestCase):
    fixture_folder = "agy"
    registry_name = "antigravity"


class TestCodexReplay(_AcpReplayMixin, unittest.TestCase):
    fixture_folder = "codex"
    registry_name = "codex"


class TestCodexLocalReplay(_AcpReplayMixin, unittest.TestCase):
    fixture_folder = "codex-local"
    registry_name = "codex"


if __name__ == "__main__":
    unittest.main()
