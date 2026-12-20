#!/usr/bin/env python3
"""Hermetic CLI tests for `along inference [show|ensure|env]`."""

from __future__ import annotations

import http.server
import json
import os
import shutil
import socket
import sys
import tempfile
import threading
import unittest

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import proc, textio

ALONG_EXEC = os.path.join(SCRIPTS_DIR, "along_exec.py")
INFCLI_SENTINEL = "infcli-sentinel-key-55443"


def _infcli_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _infcli_start_health_server():
    class _InfCliHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            code = 200 if self.path == "/health" else 404
            self.send_response(code)
            self.end_headers()
            self.wfile.write(b'{"status":"ok"}' if code == 200 else b"{}")

        def log_message(self, format, *args):  # noqa: A002
            del format, args

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _InfCliHandler)
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    return srv, srv.server_address[1]


class TestInferenceCli(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-inf-cli-")
        self.along_home = tempfile.mkdtemp(prefix="along-inf-cli-home-")
        self.env = dict(os.environ)
        self.env.update(hermetic.isolated_home_env())
        self.env["ALONG_HOME"] = self.along_home
        self.env.pop("ALONG_SESSION_ID", None)
        self.env.pop("LLAMA_LOCAL_API_KEY", None)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.along_home, ignore_errors=True)

    def _run(self, *args: str, env_override: dict | None = None) -> proc.Result:
        run_env = dict(self.env)
        if env_override:
            run_env.update(env_override)
        return proc.run_capture([sys.executable, ALONG_EXEC, *args], cwd=self.repo, env=run_env, timeout=30)

    def _write_host(self, yaml_text: str, env_text: str = "") -> None:
        textio.write_text(os.path.join(self.along_home, "config.yaml"), yaml_text, newline="\n")
        if env_text:
            textio.write_text(os.path.join(self.along_home, ".env"), env_text, newline="\n")

    def test_show_unconfigured_and_configured_without_secret_leak(self) -> None:
        empty_res = self._run("inference", "show", "--json")
        self.assertEqual(empty_res.returncode, 0, empty_res.stderr)
        empty_data = json.loads(empty_res.stdout)
        self.assertEqual(empty_data["endpoints"], [])

        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 131072",
                "      apis: [openai-chat, openai-responses, anthropic-messages]",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
            ]) + "\n",
            f"LLAMA_LOCAL_API_KEY={INFCLI_SENTINEL}\n",
        )
        res = self._run("inference", "show", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn(INFCLI_SENTINEL, res.stdout + res.stderr)
        payload = json.loads(res.stdout)
        self.assertEqual(payload["default"], "local")
        ep = payload["endpoints"][0]
        self.assertTrue(ep["default"])
        self.assertEqual(ep["api_key"], "${LLAMA_LOCAL_API_KEY}")
        self.assertEqual(ep["api_key_status"], "set")
        self.assertNotIn("healthy", ep)

        txt_res = self._run("inference", "show")
        self.assertEqual(txt_res.returncode, 0)
        self.assertNotIn(INFCLI_SENTINEL, txt_res.stdout + txt_res.stderr)
        self.assertIn("api_key:        ${LLAMA_LOCAL_API_KEY} (set)", txt_res.stdout)

    def test_ensure_exit_codes_and_override(self) -> None:
        unconf = self._run("inference", "ensure")
        self.assertEqual(unconf.returncode, 2)

        fail_script = os.path.join(self.along_home, "fail_ensure.py")
        textio.write_text(
            fail_script,
            f"import sys\nsys.stderr.write('denied with {INFCLI_SENTINEL}\\n')\nsys.exit(1)\n",
            newline="\n",
        )
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 32768",
                "      apis: [openai-chat]",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
                f"      ensure: [{json.dumps(sys.executable)}, {json.dumps(fail_script)}]",
            ]) + "\n",
            f"LLAMA_LOCAL_API_KEY={INFCLI_SENTINEL}\n",
        )
        fail_res = self._run("inference", "ensure", "local")
        self.assertEqual(fail_res.returncode, 1)
        self.assertNotIn(INFCLI_SENTINEL, fail_res.stdout + fail_res.stderr)

        srv, port = _infcli_start_health_server()
        try:
            self._write_host(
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
                ]) + "\n"
            )
            ok_res = self._run("inference", "ensure", "--json")
            self.assertEqual(ok_res.returncode, 0, ok_res.stderr)
            self.assertTrue(json.loads(ok_res.stdout)["healthy"])
        finally:
            srv.shutdown()
            srv.server_close()

    def test_env_formats_exit_codes_and_no_secret_leak(self) -> None:
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 131072",
                "      apis: [openai-chat, openai-responses, anthropic-messages]",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
                "    chatonly:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 32768",
                "      apis: [openai-chat]",
            ]) + "\n",
            f"LLAMA_LOCAL_API_KEY={INFCLI_SENTINEL}\n",
        )

        # JSON format for claude (--no-ensure)
        c_json = self._run("inference", "env", "--runtime", "claude", "--no-ensure", "--format", "json")
        self.assertEqual(c_json.returncode, 0, c_json.stderr)
        self.assertNotIn(INFCLI_SENTINEL, c_json.stdout + c_json.stderr)
        cdata = json.loads(c_json.stdout)
        self.assertEqual(cdata["secret_refs"], {"ANTHROPIC_AUTH_TOKEN": "LLAMA_LOCAL_API_KEY"})
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", cdata["env"])
        self.assertEqual(cdata["model"], "local")

        # sh format for claude (.env-only stderr note expected)
        c_sh = self._run("inference", "env", "--runtime", "claude", "--no-ensure", "--format", "sh")
        self.assertEqual(c_sh.returncode, 0, c_sh.stderr)
        self.assertNotIn(INFCLI_SENTINEL, c_sh.stdout + c_sh.stderr)
        self.assertIn("export ANTHROPIC_BASE_URL='http://127.0.0.1:", c_sh.stdout)
        self.assertIn('export ANTHROPIC_AUTH_TOKEN="$LLAMA_LOCAL_API_KEY"', c_sh.stdout)
        self.assertIn("~/.along/.env", c_sh.stderr)

        # ps1 format for codex includes args comment and stderr note
        x_ps1 = self._run("inference", "env", "--runtime", "codex", "--no-ensure", "--format", "ps1")
        self.assertEqual(x_ps1.returncode, 0, x_ps1.stderr)
        self.assertNotIn(INFCLI_SENTINEL, x_ps1.stdout + x_ps1.stderr)
        self.assertIn("$env:LLAMA_LOCAL_API_KEY = $env:LLAMA_LOCAL_API_KEY", x_ps1.stdout)
        self.assertIn("# args: -c model_provider=along-local", x_ps1.stdout)
        self.assertIn("CLI args:", x_ps1.stderr)

        # Refused runtime and missing API -> exit 2
        self.assertEqual(self._run("inference", "env", "--runtime", "antigravity", "--no-ensure").returncode, 2)
        self.assertEqual(self._run("inference", "env", "--runtime", "claude", "chatonly", "--no-ensure").returncode, 2)
        self.assertEqual(self._run("inference", "env", "--runtime", "claude", "--bogus").returncode, 2)

    def test_env_pi_writes_stable_home_without_secret(self) -> None:
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat]",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
            ]) + "\n",
            f"LLAMA_LOCAL_API_KEY={INFCLI_SENTINEL}\n",
        )
        res = self._run("inference", "env", "--runtime", "pi", "--no-ensure", "--format", "json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn(INFCLI_SENTINEL, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        home_dir = data["home_dir"]
        expected_dir = os.path.join(self.along_home, "inference", "pi", "local")
        self.assertEqual(os.path.normpath(home_dir), os.path.normpath(expected_dir))
        self.assertEqual(data["env"]["PI_CODING_AGENT_DIR"], home_dir)
        self.assertEqual(data["secret_refs"], {"LLAMA_LOCAL_API_KEY": "LLAMA_LOCAL_API_KEY"})
        models_path = os.path.join(home_dir, "models.json")
        ext_path = os.path.join(home_dir, "extensions", "along-gates.ts")
        self.assertTrue(os.path.isfile(models_path))
        self.assertTrue(os.path.isfile(ext_path))
        models_txt = textio.read_text(models_path, strict=False)
        self.assertNotIn(INFCLI_SENTINEL, models_txt)
        parsed = json.loads(models_txt)
        self.assertEqual(parsed["providers"]["along-local"]["apiKey"], "$LLAMA_LOCAL_API_KEY")

    def test_env_pi_sh_format_exports_agent_dir(self) -> None:
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat]",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
            ]) + "\n",
            f"LLAMA_LOCAL_API_KEY={INFCLI_SENTINEL}\n",
        )
        res_sh = self._run("inference", "env", "--runtime", "pi", "--no-ensure", "--format", "sh")
        self.assertEqual(res_sh.returncode, 0, res_sh.stderr)
        self.assertNotIn(INFCLI_SENTINEL, res_sh.stdout + res_sh.stderr)
        expected_dir = os.path.join(self.along_home, "inference", "pi", "local")
        self.assertIn(f"export PI_CODING_AGENT_DIR='{expected_dir}'", res_sh.stdout)
        self.assertIn('export LLAMA_LOCAL_API_KEY="$LLAMA_LOCAL_API_KEY"', res_sh.stdout)
        self.assertIn("# args: --provider along-local --model local", res_sh.stdout)

        res_ps1 = self._run("inference", "env", "--runtime", "pi", "--no-ensure", "--format", "ps1")
        self.assertEqual(res_ps1.returncode, 0, res_ps1.stderr)
        self.assertNotIn(INFCLI_SENTINEL, res_ps1.stdout + res_ps1.stderr)
        self.assertIn(f"$env:PI_CODING_AGENT_DIR = '{expected_dir}'", res_ps1.stdout)
        self.assertIn("# args: --provider along-local --model local", res_ps1.stdout)

    def test_env_dsh_writes_patch_and_emits_patch_arg(self) -> None:
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat]",
                '      api_key: "${DSH_TEST_KEY}"',
            ]) + "\n",
            f"DSH_TEST_KEY={INFCLI_SENTINEL}\n",
        )
        res = self._run("inference", "env", "--runtime", "dsh", "--no-ensure", "--format", "json")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertNotIn(INFCLI_SENTINEL, res.stdout + res.stderr)
        data = json.loads(res.stdout)
        expected_dir = os.path.join(self.along_home, "inference", "dsh", "local")
        expected_patch = os.path.join(expected_dir, "along-patch.yml")
        self.assertEqual(os.path.normpath(data["home_dir"]), os.path.normpath(expected_dir))
        self.assertEqual(data["args"], ["--patch", expected_patch])
        self.assertEqual(data["secret_refs"], {"DEEPSEEK_API_KEY": "DSH_TEST_KEY"})
        self.assertTrue(os.path.isfile(expected_patch))
        self.assertFalse(os.path.exists(os.path.join(expected_dir, "extensions", "along-gates.ts")))
        patch_txt = textio.read_text(expected_patch, strict=False)
        self.assertNotIn(INFCLI_SENTINEL, patch_txt)
        self.assertIn("llm-pi-ai", patch_txt)
        self.assertIn("agent-default-model", patch_txt)

    def test_inference_show_prints_reference_not_value(self) -> None:
        secret = "infcli-show-secret-xyz-321"
        dead_port = _infcli_free_port()
        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local",
                "  endpoints:",
                "    local:",
                f"      base_url: http://127.0.0.1:{dead_port}",
                "      model: local",
                "      context: 8192",
                "      apis: [openai-chat]",
                '      api_key: "${K}"',
            ]) + "\n",
            f"K={secret}\n",
        )
        res = self._run("inference", "show")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("api_key:", res.stdout)
        self.assertIn("${K}", res.stdout)
        self.assertIn("(set)", res.stdout)
        self.assertNotIn(secret, res.stdout + res.stderr)

    def test_help_lists_launch(self) -> None:
        res = self._run("inference", "--help")
        self.assertEqual(res.returncode, 0, res.stderr)
        self.assertIn("launch", res.stdout)
        self.assertIn("Start a harness interactively on an endpoint", res.stdout)


if __name__ == "__main__":
    unittest.main()
