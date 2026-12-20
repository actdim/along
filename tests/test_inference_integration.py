#!/usr/bin/env python3
"""Integration tests for Step 4 local inference consumers (runners, along run, orchestrator, acp_probe, skip helper)."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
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
CONF_DIR = os.path.join(TESTS_DIR, "conformance")
for _p in (SCRIPTS_DIR, TESTS_DIR, CONF_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
import acp_probe
from support import local_inference
from alongkit import hostconfig, inference, orchestrator, proc, textio
from alongkit.runner import ClaudeCodeRunner, CodexRunner, OpenCodeRunner

ALONG_EXEC = os.path.join(SCRIPTS_DIR, "along_exec.py")
INFINT_SENTINEL = "infint-secret-sentinel-88776"


def _infint_health_server():
    class _InfIntHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            code = 200 if self.path == "/health" else 404
            self.send_response(code)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}')

        def log_message(self, format, *args):  # noqa: A002
            del format, args

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _InfIntHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, srv.server_address[1]


def _infint_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class TestRunnerInferenceIntegration(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-inf-runner-")
        self.ep = inference.Endpoint(
            name="local",
            base_url="http://127.0.0.1:8080",
            model="local",
            context=131072,
            apis=("openai-chat", "openai-responses", "anthropic-messages"),
            api_key_ref="${LOCAL_KEY}",
        )

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_claude_codex_opencode_env_argv_model_and_dry_run_redaction(self) -> None:
        c_launch = inference.runtime_launch("claude", self.ep, {"LOCAL_KEY": INFINT_SENTINEL})
        c_runner = ClaudeCodeRunner(repo_root=self.repo, binary_path="claude", dry_run=True, inference=c_launch)
        c_env = c_runner.build_env()
        self.assertEqual(c_env["ANTHROPIC_BASE_URL"], "http://127.0.0.1:8080")
        self.assertEqual(c_env["ANTHROPIC_AUTH_TOKEN"], INFINT_SENTINEL)
        self.assertEqual(c_runner.build_command("hi"), [
            "claude", "-p", "--output-format", "json", "--no-session-persistence",
            "--model", "local", "--dangerously-skip-permissions",
        ])

        c_record = c_runner.execute_run(brief="check")
        dry_txt = c_runner.last_result.stdout
        self.assertNotIn(INFINT_SENTINEL, dry_txt)
        self.assertNotIn(INFINT_SENTINEL, json.dumps(c_record))
        self.assertEqual(c_record["env"]["ANTHROPIC_AUTH_TOKEN"], "<redacted>")
        # Persisted run record on disk must also contain zero sentinel occurrences
        runs_dir = os.path.join(self.repo, ".along", ".session")
        for root_d, _dirs, files in os.walk(runs_dir):
            for fname in files:
                fpath = os.path.join(root_d, fname)
                self.assertNotIn(INFINT_SENTINEL, textio.read_text(fpath, strict=False))

        # Codex: -c flags must survive merge_args against role/extra_args and precede '-'
        x_launch = inference.runtime_launch("codex", self.ep, {"LOCAL_KEY": INFINT_SENTINEL})
        x_runner = CodexRunner(
            repo_root=self.repo,
            binary_path="codex",
            extra_args=["-c", "model_reasoning_effort=low"],
            inference=x_launch,
        )
        x_cmd = x_runner.build_command("hi")
        self.assertEqual(x_cmd[-1], "-")
        self.assertIn("-m", x_cmd)
        self.assertIn("local", x_cmd)
        self.assertIn("model_reasoning_effort=low", x_cmd)
        self.assertIn("model_provider=along-local", x_cmd)
        self.assertIn("model_providers.along-local.wire_api=responses", x_cmd)

        # OpenCode: model defaults to along-local/<model>, OPENCODE_CONFIG_CONTENT applied
        o_launch = inference.runtime_launch("opencode", self.ep, {"LOCAL_KEY": INFINT_SENTINEL})
        o_runner = OpenCodeRunner(repo_root=self.repo, binary_path="nonexistent-oc-bin", allow_adhoc=True, inference=o_launch)
        self.assertEqual(o_runner.model, "along-local/local")
        o_env = o_runner.build_env()
        self.assertIn("OPENCODE_CONFIG_CONTENT", o_env)
        self.assertEqual(o_env["LOCAL_KEY"], INFINT_SENTINEL)
        o_cmd = o_runner.build_command("hello")
        self.assertEqual(o_cmd, ["nonexistent-oc-bin", "run", "--format", "json", "-m", "along-local/local", "--auto", "hello"])


class TestOpsAndOrchestratorInference(unittest.TestCase):
    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.repo = hermetic.make_repo_fixture(prefix="along-inf-ops-")
        self.along_home = tempfile.mkdtemp(prefix="along-inf-ops-home-")
        self.env = dict(os.environ)
        self.env.update(hermetic.isolated_home_env())
        self.env["ALONG_HOME"] = self.along_home
        self.env.pop("ALONG_SESSION_ID", None)
        self.srv, self.port = _infint_health_server()
        textio.write_text(
            os.path.join(self.along_home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{self.port}",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat, openai-responses, anthropic-messages]",
                '      api_key: "${LOCAL_KEY}"',
            ]) + "\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.along_home, ".env"),
            f"LOCAL_KEY={INFINT_SENTINEL}\n",
            newline="\n",
        )

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.along_home, ignore_errors=True)

    def test_along_run_inference_happy_refusal_and_mutual_exclusion(self) -> None:
        ok = proc.run_capture(
            [sys.executable, ALONG_EXEC, "run", "claude", "--inference", "--dry-run", "--adhoc", "--brief", "probe"],
            cwd=self.repo,
            env=self.env,
            timeout=30,
        )
        self.assertEqual(ok.returncode, 0, ok.stderr + ok.stdout)
        self.assertNotIn(INFINT_SENTINEL, ok.stdout + ok.stderr)
        data = json.loads(ok.stdout)
        self.assertEqual(data["model"], "local")
        self.assertEqual(data["env"]["ANTHROPIC_AUTH_TOKEN"], "<redacted>")

        pi_ok = proc.run_capture(
            [sys.executable, ALONG_EXEC, "run", "pi", "--inference", "--dry-run", "--adhoc", "--brief", "probe"],
            cwd=self.repo,
            env=self.env,
            timeout=30,
        )
        self.assertEqual(pi_ok.returncode, 0, pi_ok.stderr + pi_ok.stdout)
        self.assertNotIn(INFINT_SENTINEL, pi_ok.stdout + pi_ok.stderr)
        pi_data = json.loads(pi_ok.stdout)
        self.assertEqual(pi_data["env"]["PI_CODING_AGENT_DIR"], "<temp, created at run>")
        self.assertEqual(pi_data["env"]["LOCAL_KEY"], "<redacted>")
        self.assertIn("models.json", pi_data["home_files"])

        for refused in ("antigravity",):
            bad_rt = proc.run_capture(
                [sys.executable, ALONG_EXEC, "run", refused, "--inference", "--dry-run"],
                cwd=self.repo,
                env=self.env,
                timeout=30,
            )
            self.assertEqual(bad_rt.returncode, 2, f"expected 2 for {refused}: {bad_rt.stderr}")

        removed_flag = proc.run_capture(
            [sys.executable, ALONG_EXEC, "run", "opencode", "--inference", "--base-url", "http://127.0.0.1:9999", "--dry-run"],
            cwd=self.repo,
            env=self.env,
            timeout=30,
        )
        self.assertEqual(removed_flag.returncode, 2)
        self.assertIn("was removed", removed_flag.stderr.lower())

    def test_orchestrator_inference_once_per_endpoint_and_refusal(self) -> None:
        with mock.patch.dict(os.environ, self.env, clear=True):
            hostconfig.clear_cache()
            # Unsupported runtime rejected fast before stages execute
            bad_cfg = {
                "name": "bad-inf",
                "stages": [{"id": "s1", "kind": "agent", "runtime": "generic", "prompt": "hi", "inference": True}],
            }
            res_bad = orchestrator.PipelineOrchestrator(bad_cfg, repo_root=self.repo, dry_run=True).run()
            self.assertEqual(res_bad["status"], "failed")
            self.assertIn("inference", res_bad["reason"])

            # Removed stage base_url rejected fast
            rem_cfg = {
                "name": "rem-base-url",
                "stages": [{
                    "id": "s1",
                    "kind": "agent",
                    "runtime": "opencode",
                    "prompt": "hi",
                    "base_url": "http://127.0.0.1:11434/v1",
                    "inference": True,
                }],
            }
            res_rem = orchestrator.PipelineOrchestrator(rem_cfg, repo_root=self.repo, dry_run=True).run()
            self.assertEqual(res_rem["status"], "failed")
            self.assertIn("was removed", res_rem["reason"])

            # Dry-run stages never call inference.ensure() (REQ-6)
            ensure_calls = []

            def fake_ensure(ep, **_kw):
                ensure_calls.append(ep.name)
                return ep

            two_stage = {
                "name": "multi-stage-inf",
                "stages": [
                    {"id": "s1", "kind": "agent", "runtime": "claude", "prompt": "step 1", "inference": True},
                    {"id": "s2", "kind": "agent", "runtime": "codex", "prompt": "step 2", "inference": "local"},
                ],
            }
            with mock.patch.object(inference, "ensure", side_effect=fake_ensure):
                res_ok = orchestrator.PipelineOrchestrator(two_stage, repo_root=self.repo, dry_run=True).run()
            self.assertEqual(res_ok["status"], "dry-run")
            self.assertEqual(ensure_calls, [])

            # Non-dry-run multi-stage using the same endpoint calls inference.ensure() once
            with mock.patch.object(inference, "ensure", side_effect=fake_ensure):
                orch_live = orchestrator.PipelineOrchestrator(two_stage, repo_root=self.repo, dry_run=False)
                orch_live._resolve_stage_inference(two_stage["stages"][0], "claude")
                orch_live._resolve_stage_inference(two_stage["stages"][1], "codex")
            self.assertEqual(ensure_calls, ["local"])


class TestAcpProbeAndSkipHelper(unittest.TestCase):
    def test_acp_probe_parse_args_and_mutual_exclusion(self) -> None:
        ns_def = acp_probe._parse_args(["run", "--runtime", "claude", "--repo", ".", "--scenario", "create", "--inference"])
        self.assertEqual(ns_def.inference, "__default__")
        ns_named = acp_probe._parse_args(["run", "--runtime", "codex", "--repo", ".", "--scenario", "status", "--inference", "fast"])
        self.assertEqual(ns_named.inference, "fast")
        with mock.patch("sys.stderr"):
            rc = acp_probe.main(["run", "--runtime", "claude", "--repo", ".", "--scenario", "create", "--inference", "--cmd", "[\"echo\"]"])
        self.assertEqual(rc, 2)

    def test_acp_probe_run_with_inference_injects_env_and_redacts_secret(self) -> None:
        tmp = tempfile.mkdtemp(prefix="along-acp-inf-")
        along_home = os.path.join(tmp, "along_home")
        out_dir = os.path.join(tmp, "out")
        os.makedirs(along_home, exist_ok=True)
        repo_path = os.path.join(tmp, "probe_repo")
        os.makedirs(os.path.join(repo_path, ".along", "ISSUES"), exist_ok=True)
        srv, port = _infint_health_server()
        textio.write_text(
            os.path.join(along_home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{port}",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat, openai-responses, anthropic-messages]",
                '      api_key: "${LOCAL_KEY}"',
            ]) + "\n",
            newline="\n",
        )
        textio.write_text(os.path.join(along_home, ".env"), f"LOCAL_KEY={INFINT_SENTINEL}\n", newline="\n")
        captured = {}

        class _FakeAcpClient:
            def __init__(self, cmd, cwd, logger, permission="allow", env=None):
                captured["cmd"] = list(cmd)
                captured["env"] = dict(env or {})
                self.logger = logger
                self.notifications = []
                self.permission_requests = []
                self.unhandled_requests = []

            def start(self):
                # Capture config.toml before run_probe's finally cleans CODEX_HOME.
                codex_home = captured["env"].get("CODEX_HOME")
                if codex_home:
                    captured["codex_config_toml"] = textio.read_text(
                        os.path.join(codex_home, "config.toml"), strict=False
                    )
                return None

            def close(self):
                return None

            def request(self, method, params=None, timeout=60):
                del params, timeout
                if method == "initialize":
                    return {"agentInfo": {"name": "fake"}, "agentCapabilities": {}, "authMethods": []}
                if method == "session/new":
                    return {"sessionId": "sess-1", "modes": None, "models": None, "configOptions": []}
                if method == "session/prompt":
                    self.logger.write("in", {"method": "session/update", "token": INFINT_SENTINEL})
                    return {"stopReason": "end_turn"}
                return {}

        try:
            with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False), \
                 mock.patch.object(acp_probe, "AcpClient", _FakeAcpClient), \
                 mock.patch.object(acp_probe, "bind_probe_session", return_value="bound"):
                hostconfig.clear_cache()
                summary = acp_probe.run_probe(
                    "codex",
                    acp_probe.Path(repo_path),
                    "status",
                    out_dir=acp_probe.Path(out_dir),
                    inference="local",
                )
            self.assertEqual(summary["stop_reason"], "end_turn")
            self.assertEqual(captured["env"]["LOCAL_KEY"], INFINT_SENTINEL)
            self.assertNotIn("model_provider=along-local", captured["cmd"])
            toml_txt = captured.get("codex_config_toml", "")
            self.assertIn('model = "local"', toml_txt)
            self.assertIn('model_provider = "along-local"', toml_txt)
            self.assertIn(f'base_url = "http://127.0.0.1:{port}/v1"', toml_txt)
            self.assertIn('env_key = "LOCAL_KEY"', toml_txt)
            self.assertFalse(os.path.exists(captured["env"]["CODEX_HOME"]))
            ndjson_txt = textio.read_text(os.path.join(out_dir, "codex", "status-allow.ndjson"), strict=False)
            self.assertNotIn(INFINT_SENTINEL, ndjson_txt)
        finally:
            hostconfig.clear_cache()
            srv.shutdown()
            srv.server_close()
            shutil.rmtree(tmp, ignore_errors=True)

    def test_require_local_inference_skips_when_disabled_or_unconfigured(self) -> None:
        with mock.patch.dict(os.environ, {"ALONG_LIVE_INFERENCE": "0"}, clear=False):
            with self.assertRaises(unittest.SkipTest) as ctx:
                local_inference.require_local_inference("claude")
            self.assertIn("ALONG_LIVE_INFERENCE=1", str(ctx.exception))

        tmp_home = tempfile.mkdtemp(prefix="along-skip-test-")
        try:
            with mock.patch.dict(os.environ, {"ALONG_LIVE_INFERENCE": "1", "ALONG_TEST_HOME_SRC": tmp_home}, clear=False):
                hostconfig.clear_cache()
                with self.assertRaises(unittest.SkipTest) as ctx2:
                    local_inference.require_local_inference("claude")
                self.assertIn("not configured", str(ctx2.exception).lower())
        finally:
            hostconfig.clear_cache()
            shutil.rmtree(tmp_home, ignore_errors=True)

    def test_live_local_inference_smoke(self) -> None:
        ep = local_inference.require_local_inference("claude")
        self.assertTrue(inference.health(ep))
        launch = inference.runtime_launch("claude", ep)
        self.assertEqual(launch.model, ep.model)


if __name__ == "__main__":
    unittest.main()
