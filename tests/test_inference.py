#!/usr/bin/env python3
"""Hermetic tests for `alongkit.inference` config loading, health, ensure, and runtime mapping."""

from __future__ import annotations

import http.server
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap
bootstrap.ensure_deps()

from unittest import mock

from alongkit import hostconfig, inference, textio


def _inf_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _inf_make_server(status_sequence=None):
    statuses = list(status_sequence or [200])
    state = {"calls": 0, "statuses": statuses}

    class _InfHealthHandler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            idx = min(state["calls"], len(state["statuses"]) - 1)
            code = state["statuses"][idx]
            state["calls"] += 1
            if self.path == "/health":
                body = b'{"status":"ok"}' if code == 200 else b'{"status":"loading"}'
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(404)
            self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            del format, args

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _InfHealthHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, server.server_address[1], state


class TestInferenceConfigAndHealth(unittest.TestCase):
    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.tmp = tempfile.mkdtemp(prefix="along_inf_")
        self.along_home = os.path.join(self.tmp, "along_home")
        os.makedirs(self.along_home, exist_ok=True)
        self.env = {"ALONG_HOME": self.along_home, "HOME": self.tmp, "USERPROFILE": self.tmp}

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_host(self, yaml_text: str, env_text: str = "") -> None:
        textio.write_text(os.path.join(self.along_home, "config.yaml"), yaml_text, newline="\n")
        if env_text:
            textio.write_text(os.path.join(self.along_home, ".env"), env_text, newline="\n")

    def test_resolve_missing_config_and_default_and_named(self) -> None:
        with self.assertRaises(inference.InferenceNotConfigured) as ctx:
            inference.resolve(environ=self.env)
        self.assertIn("~/.along/config.yaml", str(ctx.exception))

        self._write_host(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: fast",
                "  endpoints:",
                "    fast:",
                "      base_url: http://127.0.0.1:8080/",
                "      model: local",
                "      context: 65536",
                "      apis: [openai-chat, anthropic-messages]",
                "    cpu:",
                "      base_url: http://127.0.0.1:8081",
                "      model: local-cpu",
                "      context: 32768",
                "      apis: [openai-chat]",
            ]) + "\n"
        )
        ep_def = inference.resolve(environ=self.env)
        self.assertEqual(ep_def.name, "fast")
        self.assertEqual(ep_def.base_url, "http://127.0.0.1:8080")
        self.assertEqual(ep_def.context, 65536)
        self.assertEqual(inference.resolve("cpu", environ=self.env).model, "local-cpu")

        with self.assertRaises(inference.InferenceNotConfigured):
            inference.resolve("unknown-ep", environ=self.env)

    def test_health_200_503_and_refused(self) -> None:
        srv, port, _ = _inf_make_server([200, 503])
        try:
            ep = inference.Endpoint(
                name="t",
                base_url=f"http://127.0.0.1:{port}",
                model="local",
                context=4096,
                apis=("openai-chat",),
            )
            # The local server answers at once; 15 s only covers a loaded machine scheduling its thread late.
            self.assertTrue(inference.health(ep, timeout=15.0))
            self.assertFalse(inference.health(ep, timeout=15.0))
        finally:
            srv.shutdown()
            srv.server_close()

        closed_port = _inf_free_port()
        closed_ep = inference.Endpoint(
            name="closed",
            base_url=f"http://127.0.0.1:{closed_port}",
            model="local",
            context=4096,
            apis=("openai-chat",),
        )
        self.assertFalse(inference.health(closed_ep, timeout=0.5))


class TestInferenceEnsure(unittest.TestCase):
    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.tmp = tempfile.mkdtemp(prefix="along_inf_ens_")
        self.along_home = os.path.join(self.tmp, "along_home")
        os.makedirs(self.along_home, exist_ok=True)
        self.env = dict(os.environ)
        self.env.update({"ALONG_HOME": self.along_home, "HOME": self.tmp, "USERPROFILE": self.tmp})

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_ensure_starts_server_applies_json_override_and_skips_when_healthy(self) -> None:
        port_file = os.path.join(self.tmp, "server_port.txt")
        pid_file = os.path.join(self.tmp, "server_pid.txt")
        server_script = os.path.join(self.tmp, "fake_server.py")
        ensure_script = os.path.join(self.tmp, "fake_ensure.py")

        textio.write_text(
            server_script,
            "\n".join([
                "import http.server, os, sys",
                "port_file = sys.argv[1]",
                "class H(http.server.BaseHTTPRequestHandler):",
                "    def do_GET(self):",
                "        self.send_response(200 if self.path == '/health' else 404)",
                "        self.end_headers()",
                "        self.wfile.write(b'{\"status\":\"ok\"}')",
                "    def log_message(self, *a): pass",
                "srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), H)",
                "with open(port_file + '.tmp', 'w', encoding='utf-8') as f: f.write(str(srv.server_address[1]))",
                "os.replace(port_file + '.tmp', port_file)",
                "srv.serve_forever()",
            ]) + "\n",
            newline="\n",
        )
        textio.write_text(
            ensure_script,
            "\n".join([
                "import json, os, subprocess, sys, time",
                f"server_script = {server_script!r}",
                f"port_file = {port_file!r}",
                f"pid_file = {pid_file!r}",
                "print('noise line before json')",
                "p = subprocess.Popen([sys.executable, server_script, port_file], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)",
                "with open(pid_file, 'w', encoding='utf-8') as f: f.write(str(p.pid))",
                "for _ in range(100):",
                "    if os.path.isfile(port_file):",
                "        break",
                "    time.sleep(0.1)",
                "port = int(open(port_file).read().strip())",
                "print(json.dumps({'base_url': f'http://127.0.0.1:{port}', 'model': 'override-m', 'context': 98304, 'apis': ['openai-chat', 'anthropic-messages'], 'profile': 'test-prof'}))",
            ]) + "\n",
            newline="\n",
        )

        dead_port = _inf_free_port()
        ep = inference.Endpoint(
            name="local",
            base_url=f"http://127.0.0.1:{dead_port}",
            model="local",
            context=16384,
            apis=("openai-chat",),
            ensure=(sys.executable, ensure_script),
            ensure_timeout=15.0,
        )
        try:
            resolved = inference.ensure(ep, environ=self.env, poll_interval=0.1)
            self.assertEqual(resolved.model, "override-m")
            self.assertEqual(resolved.context, 98304)
            self.assertEqual(resolved.apis, ("openai-chat", "anthropic-messages"))
            self.assertEqual(resolved.profile, "test-prof")
            self.assertTrue(inference.health(resolved))
            # Already healthy endpoint returns directly without spawning ensure again
            reused = inference.ensure(resolved._replace() if hasattr(resolved, "_replace") else inference.Endpoint(
                name="local",
                base_url=resolved.base_url,
                model=resolved.model,
                context=resolved.context,
                apis=resolved.apis,
                ensure=(sys.executable, "-c", "import sys; sys.exit(9)"),
                ensure_timeout=5.0,
            ), environ=self.env)
            self.assertEqual(reused.base_url, resolved.base_url)
        finally:
            if os.path.isfile(pid_file):
                pid = int(textio.read_text(pid_file, strict=False).strip() or "0")
                if pid > 0:
                    try:
                        if os.name == "nt":
                            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True)
                        else:
                            os.kill(pid, 15)
                    except OSError:
                        pass

    def test_ensure_failures_and_secret_redaction(self) -> None:
        sentinel = "inf-sentinel-secret-9911"
        textio.write_text(os.path.join(self.along_home, ".env"), f"LOCAL_KEY={sentinel}\n", newline="\n")
        fail_script = os.path.join(self.tmp, "fail_ensure.py")
        sleep_script = os.path.join(self.tmp, "sleep_ensure.py")
        textio.write_text(
            fail_script,
            f"import sys\nsys.stderr.write('boom with {sentinel}\\n')\nsys.exit(3)\n",
            newline="\n",
        )
        textio.write_text(sleep_script, "import time\ntime.sleep(5)\n", newline="\n")

        dead = f"http://127.0.0.1:{_inf_free_port()}"
        with self.assertRaises(inference.InferenceUnavailable):
            inference.ensure(
                inference.Endpoint(name="no-cmd", base_url=dead, model="m", context=1024, apis=("openai-chat",)),
                environ=self.env,
            )

        with self.assertRaises(inference.InferenceUnavailable) as ctx:
            inference.ensure(
                inference.Endpoint(
                    name="fail",
                    base_url=dead,
                    model="m",
                    context=1024,
                    apis=("openai-chat",),
                    api_key_ref="${LOCAL_KEY}",
                    ensure=(sys.executable, fail_script),
                    ensure_timeout=10.0,
                ),
                environ=self.env,
            )
        msg = str(ctx.exception)
        self.assertIn("exit 3", msg)
        self.assertNotIn(sentinel, msg)
        self.assertIn("<redacted>", msg)

        with self.assertRaises(inference.InferenceUnavailable) as tctx:
            inference.ensure(
                inference.Endpoint(
                    name="slow",
                    base_url=dead,
                    model="m",
                    context=1024,
                    apis=("openai-chat",),
                    ensure=(sys.executable, sleep_script),
                    ensure_timeout=0.3,
                ),
                environ=self.env,
            )
        self.assertIn("timed out", str(tctx.exception))

    def test_ensure_skips_probe_when_health_check_false(self) -> None:
        ep = inference.Endpoint(
            name="cloud",
            base_url="https://cloud.invalid",
            model="m-cloud",
            context=65536,
            apis=("openai-chat",),
            health_check=False,
        )
        with mock.patch.object(inference, "health", side_effect=AssertionError("must not probe health")):
            self.assertIs(inference.ensure(ep, environ=self.env), ep)


class TestInferenceRuntimeLaunch(unittest.TestCase):
    def _ep(
        self,
        apis=("openai-chat", "openai-responses", "anthropic-messages"),
        api_key_ref="${LOCAL_KEY}",
        name="local",
    ):
        return inference.Endpoint(
            name=name,
            base_url="http://127.0.0.1:8080",
            model="local",
            context=131072,
            apis=apis,
            api_key_ref=api_key_ref,
            profile="qwen35-9b",
        )

    def test_claude_launch_and_secret_safety(self) -> None:
        sentinel = "secret-claude-sentinel-7788"
        launch = inference.runtime_launch("claude", self._ep(), {"LOCAL_KEY": sentinel})
        self.assertEqual(launch.model, "local")
        self.assertEqual(launch.env["ANTHROPIC_BASE_URL"], "http://127.0.0.1:8080")
        self.assertEqual(launch.env["ANTHROPIC_API_KEY"], "")
        self.assertEqual(launch.env["ANTHROPIC_MODEL"], "local")
        self.assertEqual(launch.env["CLAUDE_CODE_MAX_CONTEXT_TOKENS"], "131072")
        self.assertEqual(launch.secret_env, {"ANTHROPIC_AUTH_TOKEN": sentinel})
        self.assertEqual(launch.secret_refs, {"ANTHROPIC_AUTH_TOKEN": "LOCAL_KEY"})
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", launch.env)
        self.assertNotIn(sentinel, repr(launch))
        self.assertNotIn(sentinel, str(launch))
        self.assertEqual(launch.redacted_env()["ANTHROPIC_AUTH_TOKEN"], "<redacted>")

    def test_codex_launch_with_and_without_key(self) -> None:
        sentinel = "secret-codex-sentinel-5544"
        ep = self._ep()
        launch = inference.runtime_launch("codex", ep, {"LOCAL_KEY": sentinel})
        self.assertEqual(launch.secret_env, {"LOCAL_KEY": sentinel})
        self.assertEqual(launch.secret_refs, {"LOCAL_KEY": "LOCAL_KEY"})
        self.assertIn("model_provider=along-local", launch.args)
        self.assertIn("model_providers.along-local.base_url=http://127.0.0.1:8080/v1", launch.args)
        self.assertIn("model_providers.along-local.wire_api=responses", launch.args)
        self.assertIn("model_providers.along-local.env_key=LOCAL_KEY", launch.args)
        self.assertIn("model_context_window=131072", launch.args)
        self.assertNotIn(sentinel, repr(launch))

        ep_nokey = self._ep(api_key_ref=None)
        launch_nokey = inference.runtime_launch("codex", ep_nokey, {})
        self.assertEqual(launch_nokey.secret_env, {})
        self.assertEqual(launch_nokey.env[inference.DEFAULT_CODEX_KEY_ENV], inference.NON_SECRET_PLACEHOLDER_KEY)
        self.assertIn(f"model_providers.along-local.env_key={inference.DEFAULT_CODEX_KEY_ENV}", launch_nokey.args)

    def test_opencode_launch_uses_env_ref_and_json_config(self) -> None:
        sentinel = "secret-opencode-sentinel-3322"
        launch = inference.runtime_launch("opencode", self._ep(), {"LOCAL_KEY": sentinel})
        self.assertEqual(launch.model, "along-local/local")
        self.assertEqual(launch.secret_env, {"LOCAL_KEY": sentinel})
        self.assertEqual(launch.secret_refs, {"LOCAL_KEY": "LOCAL_KEY"})
        cfg = json.loads(launch.env["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(cfg["model"], "along-local/local")
        opts = cfg["provider"]["along-local"]["options"]
        self.assertEqual(opts["baseURL"], "http://127.0.0.1:8080/v1")
        self.assertEqual(opts["apiKey"], "{env:LOCAL_KEY}")
        self.assertEqual(cfg["provider"]["along-local"]["models"]["local"]["limit"]["context"], 131072)
        self.assertNotIn(sentinel, launch.env["OPENCODE_CONFIG_CONTENT"])
        self.assertNotIn(sentinel, repr(launch))

    def test_refuses_unsupported_runtimes_and_missing_apis(self) -> None:
        full_ep = self._ep()
        for unsupported in ("antigravity", "generic", "unknown"):
            with self.assertRaises(inference.InferenceUnsupported):
                inference.runtime_launch(unsupported, full_ep, {})

        chat_only = self._ep(apis=("openai-chat",))
        with self.assertRaises(inference.InferenceUnsupported) as c_ctx:
            inference.runtime_launch("claude", chat_only, {})
        self.assertIn("anthropic-messages", str(c_ctx.exception))

        with self.assertRaises(inference.InferenceUnsupported) as x_ctx:
            inference.runtime_launch("codex", chat_only, {})
        self.assertIn("openai-responses", str(x_ctx.exception))

    def test_resolve_key_single_ref(self) -> None:
        ep = self._ep(api_key_ref="${K}")
        self.assertEqual(inference.resolve_endpoint_key(ep, {"K": "v"}), ("v", "K", True))

    def test_resolve_key_composite_uses_generated_var(self) -> None:
        ep = self._ep(api_key_ref="${A:-${B}}", name="local-gpu")
        self.assertEqual(
            inference.resolve_endpoint_key(ep, {"B": "v"}),
            ("v", "ALONG_INFERENCE_KEY_LOCAL_GPU", True),
        )

    def test_resolve_key_empty_is_placeholder(self) -> None:
        ep = self._ep(api_key_ref="${MISSING}")
        self.assertEqual(
            inference.resolve_endpoint_key(ep, {}),
            (inference.NON_SECRET_PLACEHOLDER_KEY, inference.DEFAULT_CODEX_KEY_ENV, False),
        )

    def test_codex_and_opencode_never_get_value(self) -> None:
        sentinel = "super-secret-value-never-inline-987"
        ep_single = self._ep(api_key_ref="${K}")
        ep_comp = self._ep(api_key_ref="${A:-${B}}", name="local-gpu")
        for ep, env_map, expected_var in (
            (ep_single, {"K": sentinel}, "K"),
            (ep_comp, {"B": sentinel}, "ALONG_INFERENCE_KEY_LOCAL_GPU"),
        ):
            codex_launch = inference.runtime_launch("codex", ep, env_map)
            self.assertNotIn(sentinel, " ".join(codex_launch.args))
            self.assertIn(f"model_providers.along-local.env_key={expected_var}", codex_launch.args)
            self.assertEqual(codex_launch.secret_env, {expected_var: sentinel})

            oc_launch = inference.runtime_launch("opencode", ep, env_map)
            oc_content = oc_launch.env["OPENCODE_CONFIG_CONTENT"]
            self.assertNotIn(sentinel, oc_content)
            self.assertIn(f"{{env:{expected_var}}}", oc_content)
            self.assertEqual(oc_launch.secret_env, {expected_var: sentinel})

    def test_runtime_launch_dsh_secret_key(self) -> None:
        ep = self._ep(api_key_ref="${DSH_KEY}")
        launch = inference.runtime_launch("dsh", ep, {"DSH_KEY": "sk-dsh-1"})
        self.assertEqual(launch.runtime, "dsh")
        self.assertEqual(launch.secret_env, {"DEEPSEEK_API_KEY": "sk-dsh-1"})
        self.assertEqual(launch.secret_refs, {"DEEPSEEK_API_KEY": "DSH_KEY"})
        self.assertNotIn("DEEPSEEK_API_KEY", launch.env)
        self.assertNotIn("sk-dsh-1", repr(launch))
        self.assertEqual(launch.env["DEEPSEEK_BASE_URL"], "http://127.0.0.1:8080/v1")
        self.assertEqual(launch.env["DEEPSEEK_MODEL"], ep.model)
        self.assertIn("along-patch.yml", launch.home_files)
        patch = launch.home_files["along-patch.yml"]
        self.assertNotIn("sk-dsh-1", patch)
        self.assertIn("llm-deepseek-account", patch)
        self.assertIn("disabled: true", patch)
        self.assertIn("llm-pi-ai", patch)
        self.assertIn("api: openai-completions", patch)
        self.assertIn('baseURL: "http://127.0.0.1:8080/v1"', patch)
        self.assertIn('apiKeyEnv: "DEEPSEEK_API_KEY"', patch)
        self.assertIn("agent-default-model", patch)
        self.assertIn(f'model: "{ep.model}"', patch)

    def test_runtime_launch_dsh_keyless_placeholder(self) -> None:
        ep = self._ep(api_key_ref=None)
        launch = inference.runtime_launch("deepseek", ep, {})
        self.assertEqual(launch.runtime, "dsh")
        self.assertEqual(launch.secret_env, {})
        self.assertEqual(launch.env["DEEPSEEK_API_KEY"], inference.NON_SECRET_PLACEHOLDER_KEY)
        self.assertEqual(launch.env["DEEPSEEK_BASE_URL"], "http://127.0.0.1:8080/v1")
        self.assertEqual(launch.env["DEEPSEEK_MODEL"], ep.model)
        self.assertIn("along-patch.yml", launch.home_files)
        patch = launch.home_files["along-patch.yml"]
        self.assertNotIn("sk-dsh-1", patch)
        self.assertIn("llm-deepseek-account", patch)
        self.assertIn("disabled: true", patch)
        self.assertIn("llm-pi-ai", patch)
        self.assertIn("api: openai-completions", patch)
        self.assertIn('baseURL: "http://127.0.0.1:8080/v1"', patch)
        self.assertIn('apiKeyEnv: "DEEPSEEK_API_KEY"', patch)
        self.assertIn("agent-default-model", patch)
        self.assertIn(f'model: "{ep.model}"', patch)

    def test_runtime_launch_dsh_refuses_without_openai_chat(self) -> None:
        ep = self._ep(apis=("anthropic-messages",))
        with self.assertRaises(inference.InferenceUnsupported) as ctx:
            inference.runtime_launch("dsh", ep, {})
        self.assertIn("openai-chat", str(ctx.exception))


class TestPiLaunch(unittest.TestCase):
    def _pi_ep(
        self,
        apis=("openai-chat",),
        api_key_ref=None,
        name="local",
        profile="qwen35-9b",
    ):
        return inference.Endpoint(
            name=name,
            base_url="http://127.0.0.1:8080",
            model="local",
            context=65536,
            apis=apis,
            api_key_ref=api_key_ref,
            profile=profile,
        )

    def test_pi_models_json_keyless(self) -> None:
        launch = inference.runtime_launch("pi", self._pi_ep(), {})
        self.assertEqual(launch.runtime, "pi")
        self.assertEqual(launch.home_env, "PI_CODING_AGENT_DIR")
        self.assertEqual(launch.args, ("--provider", "along-local"))
        self.assertEqual(launch.secret_env, {})
        self.assertEqual(launch.env[inference.DEFAULT_CODEX_KEY_ENV], inference.NON_SECRET_PLACEHOLDER_KEY)
        data = json.loads(launch.home_files["models.json"])
        prov = data["providers"]["along-local"]
        self.assertEqual(prov["baseUrl"], "http://127.0.0.1:8080/v1")
        self.assertEqual(prov["api"], "openai-completions")
        self.assertEqual(prov["apiKey"], f"${inference.DEFAULT_CODEX_KEY_ENV}")
        self.assertEqual(prov["models"][0]["id"], "local")
        self.assertEqual(prov["models"][0]["name"], "along: qwen35-9b")
        self.assertEqual(prov["models"][0]["contextWindow"], 65536)
        self.assertEqual(prov["models"][0]["maxTokens"], 16384)
        self.assertTrue(prov["models"][0]["reasoning"])

    def test_pi_models_json_secret_key_not_written(self) -> None:
        sentinel = "sk-pi-secret-1"
        ep = self._pi_ep(api_key_ref="${PI_TEST_KEY}")
        launch = inference.runtime_launch("pi", ep, {"PI_TEST_KEY": sentinel})
        raw_models = launch.home_files["models.json"]
        self.assertNotIn(sentinel, raw_models)
        self.assertNotIn(sentinel, repr(launch))
        self.assertNotIn("baseUrl", repr(launch))
        self.assertIn("home_files=['models.json']", repr(launch))
        self.assertEqual(launch.secret_env, {"PI_TEST_KEY": sentinel})
        self.assertEqual(launch.secret_refs, {"PI_TEST_KEY": "PI_TEST_KEY"})
        self.assertEqual(json.loads(raw_models)["providers"]["along-local"]["apiKey"], "$PI_TEST_KEY")

    def test_pi_models_json_composite_key_uses_generated_var(self) -> None:
        sentinel = "sk-pi-comp-2"
        ep = self._pi_ep(api_key_ref="${A:-${B}}", name="local-gpu")
        launch = inference.runtime_launch("pi", ep, {"B": sentinel})
        self.assertNotIn(sentinel, launch.home_files["models.json"])
        self.assertNotIn(sentinel, repr(launch))
        self.assertEqual(launch.secret_env, {"ALONG_INFERENCE_KEY_LOCAL_GPU": sentinel})
        self.assertEqual(
            json.loads(launch.home_files["models.json"])["providers"]["along-local"]["apiKey"],
            "$ALONG_INFERENCE_KEY_LOCAL_GPU",
        )

    def test_pi_refuses_without_openai_chat(self) -> None:
        with self.assertRaises(inference.InferenceUnsupported) as ctx:
            inference.runtime_launch("pi", self._pi_ep(apis=("anthropic-messages",)), {})
        self.assertIn("openai-chat", str(ctx.exception))

    def test_other_runtimes_have_no_home_files(self) -> None:
        ep = inference.Endpoint(
            name="all",
            base_url="http://127.0.0.1:8080",
            model="local",
            context=8192,
            apis=("openai-chat", "openai-responses", "anthropic-messages"),
        )
        for rt in ("claude", "codex", "opencode"):
            launch = inference.runtime_launch(rt, ep, {})
            self.assertEqual(launch.home_files, {}, f"unexpected home_files for {rt}")
            self.assertEqual(launch.home_env, "", f"unexpected home_env for {rt}")


if __name__ == "__main__":
    unittest.main()
