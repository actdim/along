#!/usr/bin/env python3
"""
tests/test_acp_escalation.py - Tests for the shared file-based escalation channel (REQ-4).
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import daemon, handoff, inference, session, textio
from alongkit.hooks import escalation as hook_escalation
from alongkit.runner.acp_runner import AcpRunner
import hermetic

FAKE_AGENT = os.path.join(REPO_ROOT, "tests", "support", "fake_acp_agent.py")
OPENCODE_CREATE = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "opencode", "create-allow.ndjson")
ALONG_HOOK = os.path.join(REPO_ROOT, "scripts", "along_hook.py")


def _wait_for_request_file(esc_dir: str, timeout: float = 5.0) -> str:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if os.path.isdir(esc_dir):
            matches = [f for f in os.listdir(esc_dir) if f.endswith(".request.json")]
            if matches:
                return os.path.join(esc_dir, sorted(matches)[0])
        time.sleep(0.05)
    raise AssertionError(f"no *.request.json appeared in {esc_dir}")


class TestAcpEscalation(unittest.TestCase):
    def _setup_repo(self) -> tuple[str, str]:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-acp-esc-")
        self.addCleanup(hermetic.rmtree, repo_root)
        along_home = hermetic.along_home(self)
        issues_dir = os.path.join(repo_root, ".along", "ISSUES")
        os.makedirs(issues_dir, exist_ok=True)
        textio.write_text(
            os.path.join(issues_dir, "task--esc-test.md"),
            "---\nprotocol: along\nslug: esc-test\ntype: task\nstatus: in-progress\n---\n# Esc Test\n",
            newline="\n",
        )
        session.init_session(repo_root, "esc-test", title="Esc Test")
        return repo_root, along_home

    def _mock_launch_pair(self):
        ep = inference.Endpoint(
            name="local",
            base_url="http://127.0.0.1:18080",
            model="test-model",
            context=8192,
            apis=("openai-chat",),
        )
        launch = inference.Launch(
            env={}, secret_env={}, secret_refs={}, args=(),
            model="test-model", runtime="opencode", endpoint_name="local",
        )
        return ep, launch

    def test_permission_request_writes_escalation_file(self) -> None:
        repo_root, along_home = self._setup_repo()
        esc_dir = os.path.join(repo_root, "escalations")
        perm = json.dumps({
            "sessionId": "s1",
            "toolCall": {"toolCallId": "tc1", "title": "write probe.txt", "kind": "edit", "name": "write"},
            "options": [
                {"optionId": "allow_once", "kind": "allow_once"},
                {"optionId": "reject_once", "kind": "reject_once"},
            ],
        })
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [sys.executable, FAKE_AGENT, OPENCODE_CREATE, "--emit-permission-json", perm],
            "role_modes": {"implementer": ("build",)},
        }

        def _answer_soon() -> None:
            req_path = _wait_for_request_file(esc_dir)
            req = json.loads(textio.read_text(req_path, strict=True))
            dec_path = os.path.join(esc_dir, f"{req['req_id']}.decision.json")
            textio.write_text(
                dec_path,
                json.dumps({"schema": 1, "req_id": req["req_id"], "decision": "allow", "option_id": "allow_once"}),
                newline="\n",
            )

        t = threading.Thread(target=_answer_soon, daemon=True)
        t.start()
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._mock_launch_pair()):
            runner = AcpRunner(
                repo_root=repo_root, issue_slug="esc-test", spec=spec,
                escalation_dir=esc_dir, escalation_timeout=5.0,
            )
            runner.execute_run("create", role="implementer", run_id="esc-r1")
        t.join(timeout=5.0)
        req_files = [f for f in os.listdir(esc_dir) if f.endswith(".request.json")]
        self.assertEqual(len(req_files), 1)
        data = json.loads(textio.read_text(os.path.join(esc_dir, req_files[0]), strict=True))
        self.assertEqual(data["source"], "acp")
        self.assertEqual(data["kind"], "tool")

    def test_approve_answers_allow_once(self) -> None:
        repo_root, _ = self._setup_repo()
        esc_dir = os.path.join(repo_root, "esc-approve")
        spec = {"canonical_name": "opencode", "hook_runtime": "opencode", "acp_command": []}
        runner = AcpRunner(
            repo_root=repo_root, issue_slug="esc-test", spec=spec,
            escalation_dir=esc_dir, escalation_timeout=5.0,
        )
        runner._active_escalation_dir = esc_dir
        runner._active_run_id = "esc-r2"
        runner._active_slug = "esc-test"

        def _approve() -> None:
            req_path = _wait_for_request_file(esc_dir)
            req = json.loads(textio.read_text(req_path, strict=True))
            textio.write_text(
                os.path.join(esc_dir, f"{req['req_id']}.decision.json"),
                json.dumps({"schema": 1, "req_id": req["req_id"], "decision": "allow"}),
                newline="\n",
            )

        t = threading.Thread(target=_approve, daemon=True)
        t.start()
        resp = runner._handle_permission_request({
            "toolCall": {"toolCallId": "tc2", "title": "echo hi", "kind": "execute"},
            "options": [
                {"optionId": "always", "kind": "allow_always"},
                {"optionId": "once", "kind": "allow_once"},
                {"optionId": "no", "kind": "reject_once"},
            ],
        })
        t.join(timeout=5.0)
        self.assertEqual(resp["outcome"], {"outcome": "selected", "optionId": "once"})

    def test_timeout_rejects_once(self) -> None:
        repo_root, _ = self._setup_repo()
        esc_dir = os.path.join(repo_root, "esc-timeout")
        spec = {"canonical_name": "opencode", "hook_runtime": "opencode", "acp_command": []}
        runner = AcpRunner(
            repo_root=repo_root, issue_slug="esc-test", spec=spec,
            escalation_dir=esc_dir, escalation_timeout=0.2,
        )
        runner._active_escalation_dir = esc_dir
        runner._active_run_id = "esc-r3"
        resp = runner._handle_permission_request({
            "toolCall": {"toolCallId": "tc3", "title": "rm foo", "kind": "execute"},
            "options": [
                {"optionId": "allow_once", "kind": "allow_once"},
                {"optionId": "reject_once", "kind": "reject_once"},
            ],
        })
        self.assertEqual(resp["outcome"], {"outcome": "selected", "optionId": "reject_once"})

    def test_allow_always_never_auto_selected(self) -> None:
        options = [
            {"optionId": "always_opt", "kind": "allow_always"},
            {"optionId": "reject_opt", "kind": "reject_once"},
        ]
        # Even when approved with no option_id or with allow_always requested, refuse allow_always.
        self.assertEqual(
            AcpRunner._choose_permission_option(options, {"decision": "allow"}),
            "reject_opt",
        )
        self.assertEqual(
            AcpRunner._choose_permission_option(options, {"decision": "allow", "option_id": "always_opt"}),
            "reject_opt",
        )

    def test_cancel_withdraws_request(self) -> None:
        repo_root, _ = self._setup_repo()
        esc_dir = os.path.join(repo_root, "esc-cancel")
        cancel_ev = threading.Event()
        spec = {"canonical_name": "opencode", "hook_runtime": "opencode", "acp_command": []}
        runner = AcpRunner(
            repo_root=repo_root, issue_slug="esc-test", spec=spec,
            escalation_dir=esc_dir, escalation_timeout=10.0, cancel_event=cancel_ev,
        )
        runner._active_escalation_dir = esc_dir
        runner._active_run_id = "esc-r4"

        def _cancel_soon() -> None:
            _wait_for_request_file(esc_dir)
            runner._withdraw_active_escalations("cancelled")
            cancel_ev.set()

        t = threading.Thread(target=_cancel_soon, daemon=True)
        t.start()
        resp = runner._handle_permission_request({
            "toolCall": {"toolCallId": "tc4", "title": "write", "kind": "edit"},
            "options": [
                {"optionId": "allow_once", "kind": "allow_once"},
                {"optionId": "reject_once", "kind": "reject_once"},
            ],
        })
        t.join(timeout=5.0)
        self.assertEqual(resp["outcome"], {"outcome": "selected", "optionId": "reject_once"})
        withdrawn = [f for f in os.listdir(esc_dir) if f.endswith(".withdrawn.json")]
        self.assertEqual(len(withdrawn), 1)

    def test_hook_uses_file_handler_when_dir_set(self) -> None:
        repo_root, along_home = self._setup_repo()
        esc_dir = os.path.join(repo_root, "esc-hook")
        payload = json.dumps({
            "hook_event_name": "PreToolUse",
            "session_id": "s-hook-1",
            "cwd": repo_root,
            "tool_name": "Bash",
            "tool_input": {"command": "git push origin main"},
        })
        env = dict(os.environ)
        env.update({
            "ALONG_HOME": along_home,
            "ALONG_PROFILE": "autonomous",
            "ALONG_ESCALATION_DIR": esc_dir,
            "ALONG_ESCALATION_TIMEOUT": "0.3",
            "ALONG_DAEMON_RUN_ID": "hook-run-1",
        })
        proc_res = subprocess.run(
            [sys.executable, ALONG_HOOK, "--runtime", "claude", "--event", "PreToolUse"],
            input=payload,
            text=True,
            capture_output=True,
            cwd=repo_root,
            env=env,
            timeout=20,
            check=False,
        )
        self.assertEqual(proc_res.returncode, 2, f"expected fail-closed deny, got {proc_res.returncode}: {proc_res.stderr}")
        req_files = [f for f in os.listdir(esc_dir) if f.endswith(".request.json")]
        self.assertEqual(len(req_files), 1)
        data = json.loads(textio.read_text(os.path.join(esc_dir, req_files[0]), strict=True))
        self.assertEqual(data["source"], "hook")
        self.assertEqual(data["kind"], "tool")
        self.assertEqual(data["run_id"], "hook-run-1")

    def test_question_moves_run_to_needs_input(self) -> None:
        repo_root, _ = self._setup_repo()
        esc_dir = os.path.join(repo_root, "esc-question")
        daemon.save_run_record(repo_root, {
            "schema": 1, "run_id": "q-run-1", "kind": "issue", "target": "esc-test",
            "slug": "esc-test", "status": "running", "created_at": "2026-12-20T00:00:00Z",
        })
        spec = {"canonical_name": "opencode", "hook_runtime": "opencode", "acp_command": []}
        runner = AcpRunner(
            repo_root=repo_root, issue_slug="esc-test", spec=spec,
            escalation_dir=esc_dir, escalation_timeout=0.2,
        )
        runner._active_escalation_dir = esc_dir
        runner._active_run_id = "q-run-1"
        runner._active_slug = "esc-test"
        res = runner._handle_agent_question({"question": "Which branch?", "options": ["main", "dev"]})
        self.assertEqual(res["status"], "timeout")
        d_rec = daemon.load_run_record(repo_root, "q-run-1")
        self.assertEqual(d_rec["status"], "needs-input")
        q_dir = os.path.join(session.get_session_dir(repo_root, "esc-test"), "questions")
        self.assertTrue(any(f.endswith(".md") for f in os.listdir(q_dir)))
        req_files = [f for f in os.listdir(esc_dir) if f.endswith(".request.json")]
        self.assertEqual(len(req_files), 1)
        data = json.loads(textio.read_text(os.path.join(esc_dir, req_files[0]), strict=True))
        self.assertEqual(data["kind"], "question")
        self.assertEqual(data["source"], "acp")
        # Question files must remain accepted by unrecorded_files
        self.assertEqual(session.unrecorded_files(repo_root, "esc-test"), [])
        # Sanity: handoff record exists
        h_rec = handoff.load_run_record(repo_root, "esc-test", "q-run-1")
        self.assertEqual(h_rec["status"], "needs-input")


if __name__ == "__main__":
    unittest.main()
