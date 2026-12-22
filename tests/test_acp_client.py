#!/usr/bin/env python3
"""
tests/test_acp_client.py - Unit tests for AcpStdioClient and optional SDK models.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import inference, proc, session, textio
from alongkit.acp import client as acp_client
from alongkit.acp import models as acp_models
from alongkit.runner.acp_runner import AcpRunner
import hermetic

FAKE_AGENT = os.path.join(REPO_ROOT, "tests", "support", "fake_acp_agent.py")
OPENCODE_HANDSHAKE = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "opencode", "handshake.ndjson")
OPENCODE_DENY = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "opencode", "deny-allow.ndjson")
OPENCODE_CREATE = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "opencode", "create-allow.ndjson")
OPENCODE_RESUME = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "opencode", "resume.ndjson")
CLAUDE_CREATE = os.path.join(REPO_ROOT, "tests", "fixtures", "acp", "claude", "create-allow.ndjson")


class TestAcpStdioClient(unittest.TestCase):
    def test_initialize_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            cli = acp_client.AcpStdioClient(
                [sys.executable, FAKE_AGENT, OPENCODE_HANDSHAKE],
                cwd=cwd,
                handshake_timeout=10.0,
            )
            try:
                cli.start()
                result = cli.request("initialize", {"protocolVersion": 1})
                self.assertIn("agentCapabilities", result)
                self.assertEqual(result["agentInfo"]["name"], "OpenCode")
            finally:
                cli.close()

    def test_rpc_error_raises_acp_rpc_error(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            cli = acp_client.AcpStdioClient(
                [sys.executable, FAKE_AGENT, OPENCODE_DENY],
                cwd=cwd,
                handshake_timeout=10.0,
            )
            try:
                cli.start()
                cli.request("initialize", {"protocolVersion": 1})
                cli.request("session/new", {"cwd": cwd, "mcpServers": []})
                with self.assertRaises(acp_client.AcpRpcError) as ctx:
                    cli.request("session/prompt", {"sessionId": "s1", "prompt": [{"type": "text", "text": "go"}]})
                self.assertEqual(ctx.exception.code, -32603)
                self.assertIn("Turn Completion Rejected", ctx.exception.message)
            finally:
                cli.close()

    def test_agent_request_dispatched_to_handler(self) -> None:
        perm_params = '{"sessionId":"s1","toolCall":{"toolCallId":"tc1","title":"write"},"options":[{"optionId":"allow_once","kind":"allow_once"}]}'
        with tempfile.TemporaryDirectory() as cwd:
            cli = acp_client.AcpStdioClient(
                [
                    sys.executable,
                    FAKE_AGENT,
                    OPENCODE_HANDSHAKE,
                    "--emit-permission-json",
                    perm_params,
                    "--permission-on-method",
                    "session/prompt",
                ],
                cwd=cwd,
                handshake_timeout=10.0,
            )
            seen = []

            def _handle_perm(params: dict) -> dict:
                seen.append(params)
                return {"outcome": {"outcome": "selected", "optionId": "allow_once"}}

            cli.on_request("session/request_permission", _handle_perm)
            try:
                cli.start()
                cli.request("initialize", {"protocolVersion": 1})
                cli.request("session/prompt", {"sessionId": "s1", "prompt": []})
                self.assertEqual(len(seen), 1)
                self.assertEqual(seen[0]["toolCall"]["toolCallId"], "tc1")
            finally:
                cli.close()

    def test_close_kills_child(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            cli = acp_client.AcpStdioClient(
                [sys.executable, FAKE_AGENT, "--sleep-forever"],
                cwd=cwd,
                handshake_timeout=5.0,
            )
            cli.start()
            child_pid = cli.pid
            self.assertIsNotNone(child_pid)
            self.assertTrue(proc.is_pid_alive(child_pid))
            cli.close(grace=1.0)
            deadline = time.monotonic() + 3.0
            while time.monotonic() < deadline and proc.is_pid_alive(child_pid):
                time.sleep(0.05)
            self.assertFalse(proc.is_pid_alive(child_pid))

    def test_handshake_timeout(self) -> None:
        with tempfile.TemporaryDirectory() as cwd:
            cli = acp_client.AcpStdioClient(
                [sys.executable, FAKE_AGENT, "--hang"],
                cwd=cwd,
                handshake_timeout=0.5,
            )
            t0 = time.monotonic()
            try:
                cli.start()
                with self.assertRaises(TimeoutError):
                    cli.request("initialize", {"protocolVersion": 1})
                # Hang guard: the fake agent never answers, so only a missing timeout gets anywhere near 15 s.
                self.assertLess(time.monotonic() - t0, 15.0)
            finally:
                cli.close()

    def test_core_does_not_import_sdk(self) -> None:
        for rel in ("scripts/alongkit/acp/client.py", "scripts/alongkit/acp/events.py"):
            path = os.path.join(REPO_ROOT, rel)
            with open(path, "r", encoding="utf-8") as handle:
                text = handle.read()
            self.assertNotIn("import acp", text, f"{rel} must not import the optional acp SDK")
        # models.validate_payload must be callable even without the SDK installed.
        acp_models.validate_payload("initialize", {})


class TestAcpRunner(unittest.TestCase):
    def _make_env(self) -> tuple[str, str]:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-acp-runner-")
        self.addCleanup(hermetic.rmtree, repo_root)
        along_home = hermetic.along_home(self)
        issues_dir = os.path.join(repo_root, ".along", "ISSUES")
        os.makedirs(issues_dir, exist_ok=True)
        textio.write_text(
            os.path.join(issues_dir, "task--acp-test.md"),
            "---\nprotocol: along\nslug: acp-test\ntype: task\nstatus: in-progress\n---\n# ACP Test\n",
            newline="\n",
        )
        session.init_session(repo_root, "acp-test", title="ACP Test")
        return repo_root, along_home

    def _fake_launch(self):
        ep = inference.Endpoint(
            name="local",
            base_url="http://127.0.0.1:18080",
            model="test-model",
            context=8192,
            apis=("openai-chat", "anthropic-messages", "openai-responses"),
        )
        launch = inference.Launch(
            env={"TEST_INF_ENV": "1"},
            secret_env={},
            secret_refs={},
            args=(),
            model="test-model",
            runtime="opencode",
            endpoint_name="local",
        )
        return ep, launch

    def test_runner_records_capabilities(self) -> None:
        repo_root, along_home = self._make_env()
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [sys.executable, FAKE_AGENT, OPENCODE_RESUME],
            "role_modes": {"implementer": ("build",)},
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(repo_root=repo_root, issue_slug="acp-test", spec=spec)
            rec = runner.execute_run("say ok", role="implementer", run_id="acp-r1")
        self.assertEqual(rec["outcome"], "done", f"unexpected record: {rec}")
        self.assertEqual(rec["acp_capabilities"]["agent_info"]["name"], "OpenCode")
        self.assertEqual(rec["acp_session_id"], "ses_d9814b059ffeOrRnSR65uJWwHU")

    def test_runner_binds_hook_session_key(self) -> None:
        repo_root, along_home = self._make_env()
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [sys.executable, FAKE_AGENT, OPENCODE_CREATE],
            "role_modes": {"implementer": ("build",)},
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(repo_root=repo_root, issue_slug="acp-test", spec=spec)
            rec = runner.execute_run("create probe", role="implementer", run_id="acp-r2")
        sid = rec["acp_session_id"]
        binding_path = os.path.join(repo_root, ".along", ".session", "bindings", f"opencode--{sid}.json")
        self.assertTrue(os.path.isfile(binding_path))
        binding = json.loads(textio.read_text(binding_path, strict=True))
        self.assertEqual(binding["slug"], "acp-test")

    def test_child_env_has_correlation_vars_and_no_host_agent_vars(self) -> None:
        repo_root, along_home = self._make_env()
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [sys.executable, FAKE_AGENT, OPENCODE_CREATE],
            "role_modes": {"implementer": ("build",)},
        }
        dirty_env = {
            "ALONG_HOME": along_home,
            "CLAUDE_PID": "99999",
            "CLAUDE_CODE_SESSION_ID": "host-sess-123",
            "CLAUDE_CODE_USER_EMAIL": "host@example.com",
        }
        with mock.patch.dict(os.environ, dirty_env, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(repo_root=repo_root, issue_slug="acp-test", spec=spec)
            runner.execute_run("create probe", role="implementer", run_id="acp-r3")
        child_env = runner.last_child_env
        self.assertEqual(child_env["ALONG_ISSUE_SLUG"], "acp-test")
        self.assertEqual(child_env["ALONG_DAEMON_RUN_ID"], "acp-r3")
        self.assertIn("ALONG_ESCALATION_DIR", child_env)
        for bad in ("CLAUDE_PID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_USER_EMAIL"):
            self.assertNotIn(bad, child_env)

    def test_role_mode_never_bypass(self) -> None:
        repo_root, along_home = self._make_env()
        log_path = os.path.join(repo_root, "agent-log.jsonl")
        spec = {
            "canonical_name": "claude",
            "hook_runtime": "claude",
            "acp_command": [sys.executable, FAKE_AGENT, CLAUDE_CREATE, "--log", log_path],
            "role_modes": None,
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(repo_root=repo_root, issue_slug="acp-test", spec=spec)
            rec = runner.execute_run("create probe", role="implementer", run_id="acp-r4")
        self.assertEqual(rec["outcome"], "done")
        self.assertEqual(rec["acp_mode"], "acceptEdits")
        self.assertNotEqual(rec["acp_mode"], "bypassPermissions")

    def test_resume_uses_session_resume(self) -> None:
        repo_root, along_home = self._make_env()
        log_path = os.path.join(repo_root, "resume-log.jsonl")
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [sys.executable, FAKE_AGENT, OPENCODE_RESUME, "--log", log_path],
            "role_modes": {"implementer": ("build",)},
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(
                repo_root=repo_root,
                issue_slug="acp-test",
                spec=spec,
                resume_session_id="ses_d9814b059ffeOrRnSR65uJWwHU",
            )
            rec = runner.execute_run("what word?", role="implementer", run_id="acp-r5")
        self.assertEqual(rec["outcome"], "done")
        self.assertEqual(rec["restored_via"], "session/resume")
        with open(log_path, "r", encoding="utf-8") as handle:
            methods = [json.loads(line)["msg"].get("method") for line in handle if line.strip()]
        self.assertIn("session/resume", methods)

    def test_stop_denial_gets_one_corrective_prompt(self) -> None:
        repo_root, along_home = self._make_env()
        log_path = os.path.join(repo_root, "deny-log.jsonl")
        ledger_path = os.path.join(session.get_session_dir(repo_root, "acp-test"), session.EVENTS_FILENAME)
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
        spec = {
            "canonical_name": "opencode",
            "hook_runtime": "opencode",
            "acp_command": [
                sys.executable, FAKE_AGENT, OPENCODE_DENY,
                "--repeat-prompt-error", "--log", log_path,
            ],
            "role_modes": {"implementer": ("build",)},
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=self._fake_launch()):
            runner = AcpRunner(repo_root=repo_root, issue_slug="acp-test", spec=spec)
            rec = runner.execute_run("edit projection", role="implementer", run_id="acp-r6")
        self.assertEqual(rec["outcome"], "fail")
        with open(log_path, "r", encoding="utf-8") as handle:
            methods = [json.loads(line)["msg"].get("method") for line in handle if line.strip()]
        self.assertEqual(methods.count("session/prompt"), 2)

    def test_dry_run_populates_redacted_env_and_command_without_spawning_or_ensuring(self) -> None:
        repo_root, along_home = self._make_env()
        secret = "sk-acp-dry-secret-999"
        ep = inference.Endpoint(
            name="cloud",
            base_url="https://cloud.invalid",
            model="m-cloud",
            context=8192,
            apis=("anthropic-messages", "openai-chat", "openai-responses"),
            health_check=False,
        )
        launch = inference.Launch(
            env={"ANTHROPIC_BASE_URL": "https://cloud.invalid"},
            secret_env={"ANTHROPIC_AUTH_TOKEN": secret},
            secret_refs={"ANTHROPIC_AUTH_TOKEN": "CLOUD_KEY"},
            args=("--extra-flag", f"tok={secret}"),
            model="m-cloud",
            runtime="claude",
            endpoint_name="cloud",
        )
        spec = {
            "canonical_name": "claude",
            "hook_runtime": "claude",
            "acp_command": [sys.executable, FAKE_AGENT, CLAUDE_CREATE],
            "role_modes": {"implementer": ("acceptEdits",)},
        }
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
             mock.patch("alongkit.inference.prepare_launch", return_value=(ep, launch)) as prep_mock, \
             mock.patch("alongkit.inference.ensure", side_effect=AssertionError("must not call ensure")), \
             mock.patch("alongkit.acp.client.AcpStdioClient", side_effect=AssertionError("must not spawn")):
            runner = AcpRunner(
                repo_root=repo_root,
                issue_slug="acp-test",
                spec=spec,
                env_overrides={"EXTRA_HDR": f"Bearer {secret}"},
            )
            rec = runner.execute_run("dry check", role="implementer", run_id="acp-dry-1", dry_run=True)

        prep_mock.assert_called_once_with("claude", None, ensure_endpoint=False)
        self.assertTrue(rec["dry_run"])
        self.assertEqual(rec["outcome"], "done")
        self.assertEqual(rec["exit_code"], 0)
        self.assertEqual(rec["model"], "m-cloud")
        self.assertEqual(rec["env"]["ANTHROPIC_BASE_URL"], "https://cloud.invalid")
        self.assertEqual(rec["env"]["ANTHROPIC_AUTH_TOKEN"], "<redacted>")
        self.assertIn("<redacted>", rec["env_overrides"]["EXTRA_HDR"])
        self.assertIn("--extra-flag", rec["command"])
        self.assertNotIn(secret, json.dumps(rec))
        self.assertNotIn(secret, runner.last_result.stdout)


if __name__ == "__main__":
    unittest.main()
