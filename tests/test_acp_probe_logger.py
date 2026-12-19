#!/usr/bin/env python3
"""
tests/test_acp_probe_logger.py - hermetic checks for the ACP conformance probe client.

`tests/conformance/acp_probe.py` drives real runtimes and is run by hand. What it records
must still be trustworthy without a model call: the client talks to a fake ACP agent (a
stdlib script started with this interpreter) and the test checks request/response
matching, permission replies per policy, and that the NDJSON traffic log and the summary
never contain the secrets, e-mail addresses or local paths the agent sends.
[spike--acp-runtime-hook-parity]
"""

from __future__ import annotations

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

_spec = importlib.util.spec_from_file_location(
    "acp_probe", REPO_ROOT / "tests" / "conformance" / "acp_probe.py")
acp_probe = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(acp_probe)

SECRET_KEY = "sk-" + "a1b2c3d4e5f6g7h8i9j0k1l2m3"
EMAIL = "someone" + "@" + "example.com"

FAKE_AGENT = r'''
import json, sys

SECRET_KEY = sys.argv[1]
EMAIL = sys.argv[2]
HOME_PATH = sys.argv[3]

def send(obj):
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()

pending_permission = None
for line in sys.stdin:
    msg = json.loads(line)
    method = msg.get("method")
    if method == "initialize":
        send({"jsonrpc": "2.0", "id": msg["id"], "result": {
            "protocolVersion": 1, "agentInfo": {"name": "fake-agent", "version": "0.0.1"},
            "agentCapabilities": {"loadSession": False}, "authMethods": []}})
        send({"jsonrpc": "2.0", "method": "_auth/status_update",
              "params": {"account": {"email": EMAIL}}})
    elif method == "session/new":
        send({"jsonrpc": "2.0", "id": msg["id"], "result": {"sessionId": "sess-1",
              "modes": {"currentModeId": "default", "availableModes": [{"id": "default"}]}}})
    elif method == "session/prompt":
        sys.stderr.write("debug key=" + SECRET_KEY + "\n")
        sys.stderr.flush()
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "sess-1",
              "update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text",
              "text": "mail " + EMAIL + " key " + SECRET_KEY + " at " + HOME_PATH
                      + " quoted " + HOME_PATH.replace("\\", "\\\\")}}}})
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "sess-1",
              "update": {"sessionUpdate": "tool_call", "toolCallId": "t1", "title": "Write probe.txt",
              "kind": "edit", "status": "pending"}}})
        pending_permission = msg["id"]
        send({"jsonrpc": "2.0", "id": 900, "method": "session/request_permission", "params": {
            "sessionId": "sess-1", "toolCall": {"toolCallId": "t1", "title": "Write probe.txt", "kind": "edit"},
            "options": [{"optionId": "yes", "name": "Allow", "kind": "allow_once"},
                        {"optionId": "always", "name": "Always", "kind": "allow_always"},
                        {"optionId": "no", "name": "Reject", "kind": "reject_once"}]}})
        send({"jsonrpc": "2.0", "id": 901, "method": "fs/read_text_file", "params": {"path": "x"}})
    elif msg.get("id") == 900 and pending_permission is not None:
        chosen = msg["result"]["outcome"].get("optionId")
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "sess-1",
              "update": {"sessionUpdate": "tool_call_update", "toolCallId": "t1",
              "status": "completed" if chosen == "yes" else "failed"}}})
        send({"jsonrpc": "2.0", "id": pending_permission, "result": {"stopReason": "end_turn",
              "usage": {"inputTokens": 12, "outputTokens": 3}}})
        pending_permission = None
'''


class TestAcpProbeClient(unittest.TestCase):

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="along-acp-probe-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.agent = os.path.join(self.tmp, "fake_agent.py")
        with open(self.agent, "w", encoding="utf-8") as fh:
            fh.write(FAKE_AGENT)
        self.repo = Path(self.tmp) / "probe-repo"
        (self.repo / ".along").mkdir(parents=True)
        (self.repo / ".along" / "ISSUES.md").write_text("# Active Issues\n", encoding="utf-8")
        self.home_path = os.path.join("C:\\", "Users", "someone", "secret-dir")

    def _cmd(self):
        return [sys.executable, "-I", self.agent, SECRET_KEY, EMAIL, self.home_path]

    def _run(self, permission: str) -> tuple[dict, str]:
        out = Path(self.tmp) / "out"
        orig_bind = acp_probe.bind_probe_session
        acp_probe.bind_probe_session = lambda repo, slug, key: {"key": key, "rc": 0, "tail": "stubbed"}
        self.addCleanup(setattr, acp_probe, "bind_probe_session", orig_bind)
        summary = acp_probe.run_probe("fake", self.repo, "create", permission=permission,
                                      out_dir=out, timeout=30, cmd=self._cmd())
        log_text = Path(summary["log"]).read_text(encoding="utf-8")
        summary_text = Path(summary["summary"]).read_text(encoding="utf-8")
        return summary, log_text + summary_text

    def test_allow_policy_answers_allow_once_and_completes(self):
        summary, _ = self._run("allow")
        self.assertIsNone(summary.get("error"))
        self.assertEqual(summary["stop_reason"], "end_turn")
        self.assertEqual(summary["permission_requests"][0]["answered"], "yes")
        self.assertEqual(summary["tool_calls"][0]["status"], "completed")
        self.assertEqual(summary["binding"]["key"], "fake--sess-1")
        self.assertEqual(summary["unhandled_agent_requests"], ["fs/read_text_file"])
        self.assertIn({"usage": {"inputTokens": 12, "outputTokens": 3}}, summary["prompt_result_usage"])

    def test_reject_policy_answers_reject_once(self):
        summary, _ = self._run("reject")
        self.assertEqual(summary["permission_requests"][0]["answered"], "no")
        self.assertEqual(summary["tool_calls"][0]["status"], "failed")

    def test_log_and_summary_are_redacted(self):
        _, text = self._run("allow")
        self.assertNotIn(SECRET_KEY, text)
        self.assertNotIn(EMAIL, text)
        # The home directory part of a path (user name) is masked; the rest may stay.
        self.assertNotIn("someone", text)
        self.assertNotIn(str(self.repo), text)
        self.assertIn("[REDACTED_EMAIL]", text)
        for line in text.split("\n"):
            if line.startswith("{\"t\""):
                json.loads(line)

    def test_account_name_masked_outside_paths(self):
        # Streamed chunks split a home path, and `ls -la` prints the owner: both leaked once.
        redactor = acp_probe.ProbeRedactor(user_names=["someone"])
        self.assertEqual(redactor.text("Someone\\AppData\\Local\\Temp"), "<user>\\AppData\\Local\\Temp")
        self.assertEqual(redactor.text("drwxr-xr-x 1 someone 197121 0 .git"),
                         "drwxr-xr-x 1 <user> 197121 0 .git")
        self.assertEqual(redactor.text("someones handsomeone"), "someones handsomeone")

    def test_redact_fixture_rewrites_recorded_log(self):
        path = Path(self.tmp) / "old.ndjson"
        path.write_text(json.dumps({"t": 0, "dir": "recv", "msg": {"text": "owner someone"}}) + "\n",
                        encoding="utf-8")
        redactor = acp_probe.ProbeRedactor(user_names=["someone"])
        self.assertTrue(acp_probe.redact_fixture(path, redactor))
        self.assertIn("<user>", path.read_text(encoding="utf-8"))
        self.assertFalse(acp_probe.redact_fixture(path, redactor))

    def test_compact_chunks_merges_runs_of_one_kind(self):
        def chunk(kind, text, mid="m1", t=0.0):
            return {"t": t, "dir": "recv", "msg": {"jsonrpc": "2.0", "method": "session/update", "params": {
                "sessionId": "s", "update": {"sessionUpdate": kind, "content": {"type": "text", "text": text},
                                             "messageId": mid}}}}
        other = {"t": 3.0, "dir": "recv", "msg": {"jsonrpc": "2.0", "id": 2, "result": {}}}
        records = [chunk("agent_thought_chunk", "Th", t=1.0), chunk("agent_thought_chunk", "ink"),
                   chunk("agent_message_chunk", "O"), chunk("agent_message_chunk", "K"),
                   chunk("agent_message_chunk", "!", mid="m2"), other]
        out = acp_probe.compact_chunks(records)
        texts = [r["msg"]["params"]["update"]["content"]["text"] for r in out[:3]]
        self.assertEqual(texts, ["Think", "OK", "!"])
        self.assertEqual([r.get("chunks") for r in out], [2, 2, None, None])
        self.assertEqual(out[0]["t"], 1.0)
        self.assertIs(out[3], other)
        self.assertEqual(records[0]["msg"]["params"]["update"]["content"]["text"], "Th")

    def test_child_env_drops_host_agent_session(self):
        from unittest import mock
        host = {"PATH": "x", "CLAUDE_CODE_SESSION_ID": "s", "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH": "1",
                "CLAUDE_AGENT_SDK_VERSION": "1", "CLAUDECODE": "1", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
                "ANTHROPIC_API_KEY": "kept"}
        with mock.patch.dict(os.environ, host, clear=True):
            self.assertEqual(acp_probe._child_env(),
                             {"PATH": "x", "ANTHROPIC_API_KEY": "kept", "ANTHROPIC_BASE_URL": "http://127.0.0.1:1"})
        # Host auth proxy: a base URL with no key of its own is dropped.
        with mock.patch.dict(os.environ, {"ANTHROPIC_BASE_URL": "http://127.0.0.1:1", "CLAUDECODE": "1"}, clear=True):
            self.assertEqual(acp_probe._child_env(), {})
        # User settings for a local provider pass through.
        own = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:8080", "ANTHROPIC_AUTH_TOKEN": "t",
               "CLAUDE_CODE_SUBAGENT_MODEL": "local", "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "73728"}
        with mock.patch.dict(os.environ, own, clear=True):
            self.assertEqual(acp_probe._child_env(), own)

    def test_choose_permission_option_prefers_once(self):
        options = [{"optionId": "a", "kind": "allow_always"}, {"optionId": "b", "kind": "allow_once"},
                   {"optionId": "c", "kind": "reject_always"}]
        self.assertEqual(acp_probe.choose_permission_option(options, "allow"), "b")
        self.assertEqual(acp_probe.choose_permission_option(options, "reject"), "c")
        self.assertIsNone(acp_probe.choose_permission_option([], "allow"))

    def test_codex_probe_mode_defaults_to_workspace_write(self):
        self.assertEqual(acp_probe._codex_probe_mode("codex", True, None, {}), "workspace-write")
        self.assertEqual(
            acp_probe._codex_probe_mode("codex", True, None, {"ALONG_CONTAINER": "1"}),
            "agent-full-access",
        )
        self.assertEqual(acp_probe._codex_probe_mode("codex", True, "x", {}), "x")
        self.assertIsNone(acp_probe._codex_probe_mode("codex", False, None, {}))
        self.assertIsNone(acp_probe._codex_probe_mode("claude", True, None, {}))

    def test_hook_gap_reported_when_tools_without_hooks(self):
        self.assertEqual(
            acp_probe._hook_gap("codex", 2, []),
            "codex-acp skips untrusted user hooks in an isolated CODEX_HOME",
        )
        self.assertIsNone(acp_probe._hook_gap("codex", 2, [{}]))
        self.assertIsNone(acp_probe._hook_gap("codex", 0, []))
        self.assertIsNone(acp_probe._hook_gap("claude", 2, []))


if __name__ == "__main__":
    unittest.main()
