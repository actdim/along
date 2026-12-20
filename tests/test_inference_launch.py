#!/usr/bin/env python3
"""Hermetic unit tests for interactive harness inference launching."""

from __future__ import annotations

import io
import json
import os
import sys
import unittest
from contextlib import redirect_stderr, redirect_stdout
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
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import inference, runtime_home, service_config, textio
from alongkit.commands import inference as inference_cmd

_HEADLESS_TOKENS = frozenset({
    "-p",
    "--print",
    "--output-format",
    "exec",
    "--json",
    "run",
    "--format",
    "--dangerously-skip-permissions",
    "--no-session",
    "--mode",
    "headless",
})


def _inf_launch_endpoint() -> inference.Endpoint:
    return inference.Endpoint(
        name="ep-a",
        base_url="http://127.0.0.1:9",
        model="local-m",
        context=65536,
        apis=("openai-chat", "openai-responses", "anthropic-messages"),
        api_key_ref="${TEST_KEY}",
    )


def _inf_launch_for(runtime: str) -> inference.Launch:
    return inference.runtime_launch(runtime, _inf_launch_endpoint(), {"TEST_KEY": "sk-launch-secret-9"})


class TestInteractiveArgv(unittest.TestCase):
    """Verify verified interactive argv construction across all five routed harnesses."""

    def _assert_no_headless(self, argv: list[str]) -> None:
        for tok in argv:
            self.assertNotIn(tok, _HEADLESS_TOKENS, f"headless flag {tok!r} leaked into {argv!r}")

    def test_argv_claude_has_no_headless_flags(self) -> None:
        launch = _inf_launch_for("claude")
        argv = inference.interactive_argv("claude", launch, binary="claude-bin")
        self._assert_no_headless(argv)
        self.assertEqual(argv, ["claude-bin"])

        argv_override = inference.interactive_argv(
            "claude", launch, binary="claude-bin", model_override="override-m"
        )
        self._assert_no_headless(argv_override)
        self.assertEqual(argv_override, ["claude-bin", "--model", "override-m"])

    def test_argv_codex_has_no_headless_flags(self) -> None:
        launch = _inf_launch_for("codex")
        with mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True):
            argv = inference.interactive_argv("codex", launch, binary="codex-bin")
        self._assert_no_headless(argv)
        self.assertEqual(argv[:3], ["codex-bin", "-m", "local-m"])
        self.assertIn("--dangerously-bypass-hook-trust", argv)
        for flag in launch.args:
            self.assertIn(flag, argv)

    def test_argv_codex_refuses_without_hook_trust_flag(self) -> None:
        launch = _inf_launch_for("codex")
        with mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=False):
            with self.assertRaises(inference.InferenceUnsupported) as ctx:
                inference.interactive_argv("codex", launch, binary="codex-bin")
        self.assertIn("along run codex", str(ctx.exception))

    def test_argv_opencode_has_no_headless_flags(self) -> None:
        launch = _inf_launch_for("opencode")
        argv = inference.interactive_argv("opencode", launch, binary="opencode-bin")
        self._assert_no_headless(argv)
        # Verified opencode v2.4.2 rejects -m/--model at top level; model comes from OPENCODE_CONFIG_CONTENT.
        self.assertEqual(argv, ["opencode-bin", "--standalone"])
        self.assertNotIn("-m", argv)
        self.assertNotIn("--model", argv)

    def test_argv_pi_has_no_headless_flags(self) -> None:
        launch = _inf_launch_for("pi")
        argv = inference.interactive_argv("pi", launch, binary="pi-bin")
        self._assert_no_headless(argv)
        self.assertEqual(argv, ["pi-bin", "--provider", "along-local", "--model", "local-m"])

    def test_argv_dsh_has_no_headless_flags(self) -> None:
        launch = _inf_launch_for("dsh")
        argv = inference.interactive_argv("dsh", launch, binary="dsh-bin")
        self._assert_no_headless(argv)
        # Verified dsh 0.2.2-rc.5 requires --profile and rejects --model; web is the only shipped interactive profile.
        self.assertEqual(argv, ["dsh-bin", "--profile", "web"])
        self.assertNotIn("--model", argv)

        argv_patch = inference.interactive_argv(
            "dsh",
            launch,
            binary="dsh-bin",
            patch_path="/tmp/along-patch.yml",
            extra_args=["--port", "0"],
        )
        self._assert_no_headless(argv_patch)
        self.assertEqual(argv_patch, ["dsh-bin", "--profile", "web", "--patch", "/tmp/along-patch.yml", "--port", "0"])

    def test_argv_appends_extra_args_last(self) -> None:
        extra = ["--custom-flag", "val"]
        for rt in inference.ROUTED_RUNTIMES:
            launch = _inf_launch_for(rt)
            with mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True):
                argv = inference.interactive_argv(rt, launch, binary=f"{rt}-bin", extra_args=extra)
            self.assertEqual(argv[-len(extra):], extra)

    def test_argv_unknown_runtime_unsupported(self) -> None:
        launch = _inf_launch_for("claude")
        with self.assertRaises(inference.InferenceUnsupported):
            inference.interactive_argv("antigravity", launch, binary="agy")


class TestScrubHostAgentEnv(unittest.TestCase):
    """Verify parent session and host-agent env scrubbing shared with acp_probe."""

    def test_removes_session_vars(self) -> None:
        src = {
            "ALONG_SESSION_ID": "s1",
            "ALONG_SESSION_KEY": "claude--s1",
            "CLAUDECODE": "1",
            "CLAUDE_CODE_ENTRYPOINT": "cli",
            "CLAUDE_CODE_SSE_PORT": "1234",
            "CLAUDE_CODE_SESSION_ID": "cs1",
            "CLAUDE_AGENT_SDK_VERSION": "1",
            "CLAUDE_PID": "999",
            "PATH": "/bin",
        }
        cleaned = inference.scrub_host_agent_env(src)
        self.assertEqual(cleaned, {"PATH": "/bin"})

    def test_keeps_terminal_vars(self) -> None:
        src = {
            "PATH": "/usr/bin",
            "TERM": "xterm-256color",
            "CLAUDE_CODE_SUBAGENT_MODEL": "local",
            "CLAUDE_CODE_MAX_CONTEXT_TOKENS": "65536",
        }
        self.assertEqual(inference.scrub_host_agent_env(src), src)

    def test_anthropic_base_url_rule(self) -> None:
        without_key = {"ANTHROPIC_BASE_URL": "http://127.0.0.1:1", "PATH": "/bin"}
        self.assertEqual(inference.scrub_host_agent_env(without_key), {"PATH": "/bin"})

        with_auth = {
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
            "ANTHROPIC_AUTH_TOKEN": "tok",
        }
        self.assertEqual(inference.scrub_host_agent_env(with_auth), with_auth)

        with_api_key = {
            "ANTHROPIC_BASE_URL": "http://127.0.0.1:1",
            "ANTHROPIC_API_KEY": "key",
        }
        self.assertEqual(inference.scrub_host_agent_env(with_api_key), with_api_key)


class TestRuntimeHomeDispatch(unittest.TestCase):
    """Verify needs_home() and prepare_for() delegation."""

    def setUp(self) -> None:
        self.along_home = hermetic.along_home(self)
        textio.write_text(os.path.join(self.along_home, "bin", "along_hook.py"), "#!/usr/bin/env python3\n", newline="\n")
        self.repo = hermetic.make_repo_fixture(prefix="along-test-inf-home-", test=self)
        self.ep = _inf_launch_endpoint()

    def test_needs_home_matrix(self) -> None:
        self.assertTrue(runtime_home.needs_home("codex"))
        self.assertTrue(runtime_home.needs_home("pi"))
        self.assertTrue(runtime_home.needs_home("pi-coding-agent"))
        self.assertFalse(runtime_home.needs_home("claude"))
        self.assertFalse(runtime_home.needs_home("opencode"))
        self.assertTrue(runtime_home.needs_home("dsh"))

    def test_prepare_for_dispatches_and_rejects_other_runtimes(self) -> None:
        codex_dir = hermetic.temp_dir(self, "codex-dispatch")
        codex_launch = _inf_launch_for("codex")
        runtime_home.prepare_for("codex", codex_dir, codex_launch, self.ep, repo_root=self.repo)
        self.assertTrue(os.path.isfile(os.path.join(codex_dir, "config.toml")))
        self.assertTrue(os.path.isfile(os.path.join(codex_dir, "hooks.json")))

        pi_dir = hermetic.temp_dir(self, "pi-dispatch")
        pi_launch = _inf_launch_for("pi")
        runtime_home.prepare_for("pi", pi_dir, pi_launch, self.ep, repo_root=self.repo)
        self.assertTrue(os.path.isfile(os.path.join(pi_dir, "models.json")))
        self.assertTrue(os.path.isfile(os.path.join(pi_dir, "extensions", "along-gates.ts")))

        dsh_dir = hermetic.temp_dir(self, "dsh-dispatch")
        dsh_launch = _inf_launch_for("dsh")
        runtime_home.prepare_for("dsh", dsh_dir, dsh_launch, self.ep, repo_root=self.repo)
        self.assertTrue(os.path.isfile(os.path.join(dsh_dir, "along-patch.yml")))

        with self.assertRaises(ValueError):
            runtime_home.prepare_for("claude", hermetic.temp_dir(self, "bad-rt"), _inf_launch_for("claude"), self.ep, repo_root=self.repo)
        with self.assertRaises(ValueError):
            runtime_home.prepare_for("codex", hermetic.temp_dir(self, "no-root"), codex_launch, self.ep, repo_root=None)


class TestLaunchCommand(unittest.TestCase):
    """Verify `along inference launch` lifecycle, secret hygiene, temp homes, and dry run."""

    SECRET = "sk-launch-secret-9"

    def setUp(self) -> None:
        self.along_home = hermetic.along_home(self)
        textio.write_text(
            os.path.join(self.along_home, "bin", "along_hook.py"),
            "#!/usr/bin/env python3\n",
            newline="\n",
        )
        self.repo = hermetic.make_repo_fixture(prefix="along-test-launch-repo-", test=self)
        self.cwd = hermetic.temp_dir(self, "launch-cwd")
        self._orig_cwd = os.getcwd()
        os.chdir(self.cwd)
        self.addCleanup(os.chdir, self._orig_cwd)
        self._write_config(
            "\n".join([
                "version: 1",
                "inference:",
                "  default: ep-a",
                "  endpoints:",
                "    ep-a:",
                "      base_url: http://127.0.0.1:9",
                "      model: local-m",
                "      context: 65536",
                "      apis: [openai-chat, openai-responses, anthropic-messages]",
                '      api_key: "${TEST_KEY}"',
                "    chat-only:",
                "      base_url: http://127.0.0.1:9",
                "      model: local-m",
                "      context: 32768",
                "      apis: [anthropic-messages]",
            ]) + "\n",
            f"TEST_KEY={self.SECRET}\n",
        )

    def _write_config(self, yaml_text: str, env_text: str = "") -> None:
        textio.write_text(os.path.join(self.along_home, "config.yaml"), yaml_text, newline="\n")
        if env_text:
            textio.write_text(os.path.join(self.along_home, ".env"), env_text, newline="\n")
        hermetic._clear_hostconfig_cache()

    def _invoke(self, *args: str) -> tuple[int, str, str]:
        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            code = inference_cmd.handle_inference_command(self.repo, ["launch", *args])
        return code, out_buf.getvalue(), err_buf.getvalue()

    def _assert_secret_only_in_child_env(self, runtime: str, expected_secret_key: str) -> None:
        observed: dict[str, object] = {}

        def _fake_passthrough(cmd, cwd=None, env=None, shell=False):
            del shell
            observed["cmd"] = cmd
            observed["cwd"] = cwd
            observed["env"] = dict(env or {})
            return 0

        with (
            mock.patch("alongkit.inference.health", return_value=True),
            mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
            mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value=f"/bin/{runtime}"),
            mock.patch("alongkit.service_config.preflight_runtime", return_value=f"/bin/{runtime}"),
            mock.patch("alongkit.proc.run_passthrough", side_effect=_fake_passthrough) as run_mock,
        ):
            code, out, err = self._invoke(runtime)

        self.assertEqual(code, 0, err)
        self.assertEqual(run_mock.call_count, 1)
        self.assertEqual(os.path.normpath(str(observed["cwd"])), os.path.normpath(self.cwd))
        child_env = observed["env"]
        assert isinstance(child_env, dict)
        self.assertEqual(child_env.get(expected_secret_key), self.SECRET)
        self.assertNotIn(self.SECRET, out)
        self.assertNotIn(self.SECRET, err)

    def test_launch_claude_passes_secret_only_in_child_env(self) -> None:
        self._assert_secret_only_in_child_env("claude", "ANTHROPIC_AUTH_TOKEN")

    def test_launch_codex_passes_secret_only_in_child_env(self) -> None:
        self._assert_secret_only_in_child_env("codex", "TEST_KEY")

    def test_launch_opencode_passes_secret_only_in_child_env(self) -> None:
        self._assert_secret_only_in_child_env("opencode", "TEST_KEY")

    def test_launch_pi_passes_secret_only_in_child_env(self) -> None:
        self._assert_secret_only_in_child_env("pi", "TEST_KEY")

    def test_launch_dsh_passes_secret_only_in_child_env(self) -> None:
        self._assert_secret_only_in_child_env("dsh", "DEEPSEEK_API_KEY")

    def test_launch_scrubs_session_and_login_vars(self) -> None:
        dirty_env = {
            "ALONG_HOME": self.along_home,
            "ALONG_SESSION_ID": "sess-99",
            "CLAUDECODE": "1",
            "OPENAI_API_KEY": "sk-login-openai",
            "CLAUDE_CODE_OAUTH_TOKEN": "oauth-login-tok",
            "TERM": "xterm-256color",
            "PATH": os.environ.get("PATH", ""),
        }
        observed_env: dict[str, str] = {}

        def _fake_passthrough(cmd, cwd=None, env=None, shell=False):
            del cmd, cwd, shell
            observed_env.update(env or {})
            return 0

        with (
            mock.patch.dict(os.environ, dirty_env, clear=True),
            mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value="/bin/claude"),
            mock.patch("alongkit.service_config.preflight_runtime", return_value="/bin/claude"),
            mock.patch("alongkit.proc.run_passthrough", side_effect=_fake_passthrough),
        ):
            code, _out, err = self._invoke("claude")

        self.assertEqual(code, 0, err)
        for key in ("ALONG_SESSION_ID", "CLAUDECODE", "OPENAI_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN"):
            self.assertNotIn(key, observed_env)
        self.assertEqual(observed_env.get("TERM"), "xterm-256color")
        self.assertEqual(observed_env.get("ANTHROPIC_AUTH_TOKEN"), self.SECRET)

    def test_launch_wire_api_refusal_exit_2(self) -> None:
        with (
            mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
            mock.patch("alongkit.proc.run_passthrough") as run_mock,
        ):
            code, _out, err = self._invoke("opencode", "chat-only")
        self.assertEqual(code, 2)
        self.assertIn("openai-chat", err)
        run_mock.assert_not_called()

    def test_launch_unavailable_exit_1(self) -> None:
        with (
            mock.patch(
                "alongkit.inference.ensure",
                side_effect=inference.InferenceUnavailable("endpoint down"),
            ),
            mock.patch("alongkit.proc.run_passthrough") as run_mock,
        ):
            code, _out, err = self._invoke("claude")
        self.assertEqual(code, 1)
        self.assertIn("endpoint down", err)
        run_mock.assert_not_called()

    def test_launch_missing_binary_exit_1(self) -> None:
        with (
            mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value=None),
            mock.patch(
                "alongkit.service_config.preflight_runtime",
                side_effect=service_config.RuntimeNotConfiguredError("binary missing"),
            ),
            mock.patch("alongkit.proc.run_passthrough") as run_mock,
        ):
            code, _out, err = self._invoke("claude")
        self.assertEqual(code, 1)
        self.assertIn("binary missing", err)
        run_mock.assert_not_called()

    def test_launch_no_endpoint_exit_2(self) -> None:
        self._write_config(
            "\n".join([
                "version: 1",
                "inference:",
                "  endpoints:",
                "    ep-a:",
                "      base_url: http://127.0.0.1:9",
                "      model: local-m",
                "      context: 65536",
                "      apis: [anthropic-messages]",
            ]) + "\n"
        )
        with mock.patch("alongkit.proc.run_passthrough") as run_mock:
            code, _out, _err = self._invoke("claude")
        self.assertEqual(code, 2)
        run_mock.assert_not_called()

    def test_launch_dry_run_never_ensures(self) -> None:
        for rt, expect_home in (("claude", False), ("codex", True), ("pi", True), ("dsh", True)):
            with (
                mock.patch("alongkit.inference.ensure", side_effect=AssertionError("ensure must not run")),
                mock.patch("tempfile.mkdtemp", side_effect=AssertionError("mkdtemp must not run")),
                mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True),
                mock.patch("alongkit.service_config.resolve_runner_binary", return_value=f"/bin/{rt}"),
                mock.patch("alongkit.proc.run_passthrough") as run_mock,
            ):
                code, out, err = self._invoke(rt, "--dry-run")
            self.assertEqual(code, 0, err)
            run_mock.assert_not_called()
            self.assertNotIn(self.SECRET, out + err)
            payload = json.loads(out)
            self.assertEqual(payload["runtime"], rt)
            self.assertEqual(payload["endpoint"], "ep-a")
            self.assertIn("command", payload)
            self.assertIn("env", payload)
            self.assertIn("scrubbed", payload)
            self.assertIn("<redacted>", payload["env"].values())
            if expect_home:
                self.assertEqual(payload["runtime_home"]["path"], "<temp, created at launch>")
            else:
                self.assertIsNone(payload["runtime_home"])

    def test_launch_temp_home_removed(self) -> None:
        for rt, home_var in (("codex", "CODEX_HOME"), ("pi", "PI_CODING_AGENT_DIR"), ("dsh", "")):
            seen: dict[str, object] = {}

            def _check_home(cmd, cwd=None, env=None, shell=False, _hv=home_var, _rt=rt):
                del cwd, shell
                if _rt == "dsh":
                    idx = cmd.index("--patch")
                    patch_file = cmd[idx + 1]
                    h = os.path.dirname(patch_file)
                    seen["patch_text"] = textio.read_text(patch_file)
                    seen["env_keys"] = sorted(k for k in (env or {}) if k == "")
                else:
                    h = (env or {}).get(_hv, "")
                seen["path"] = h
                seen["existed"] = bool(h) and os.path.isdir(h)
                return 0

            with (
                mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
                mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True),
                mock.patch("alongkit.service_config.resolve_runner_binary", return_value=f"/bin/{rt}"),
                mock.patch("alongkit.service_config.preflight_runtime", return_value=f"/bin/{rt}"),
                mock.patch("alongkit.proc.run_passthrough", side_effect=_check_home),
            ):
                extra = ["--model", "override-dsh"] if rt == "dsh" else []
                code, _out, err = self._invoke(rt, *extra)
            self.assertEqual(code, 0, err)
            self.assertTrue(seen["existed"])
            self.assertFalse(os.path.exists(str(seen["path"])))
            if rt == "dsh":
                self.assertEqual(seen["env_keys"], [])
                self.assertIn('model: "override-dsh"', str(seen["patch_text"]))
                self.assertNotIn(self.SECRET, str(seen["patch_text"]))

    def test_launch_temp_home_removed_on_interrupt(self) -> None:
        for rt, home_var in (("codex", "CODEX_HOME"), ("pi", "PI_CODING_AGENT_DIR"), ("dsh", "")):
            seen_path: list[str] = []

            def _raise_int(cmd, cwd=None, env=None, shell=False, _hv=home_var, _rt=rt):
                del cwd, shell
                if _rt == "dsh":
                    seen_path.append(os.path.dirname(cmd[cmd.index("--patch") + 1]))
                else:
                    seen_path.append((env or {}).get(_hv, ""))
                raise KeyboardInterrupt()

            with (
                mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
                mock.patch("alongkit.inference.supports_codex_interactive_hook_trust", return_value=True),
                mock.patch("alongkit.service_config.resolve_runner_binary", return_value=f"/bin/{rt}"),
                mock.patch("alongkit.service_config.preflight_runtime", return_value=f"/bin/{rt}"),
                mock.patch("alongkit.proc.run_passthrough", side_effect=_raise_int),
            ):
                code, _out, _err = self._invoke(rt)
            self.assertEqual(code, 130)
            self.assertTrue(seen_path and seen_path[0])
            self.assertFalse(os.path.exists(seen_path[0]))

    def test_launch_returns_child_exit_code(self) -> None:
        with (
            mock.patch("alongkit.inference.ensure", side_effect=lambda ep, **_kw: ep),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value="/bin/claude"),
            mock.patch("alongkit.service_config.preflight_runtime", return_value="/bin/claude"),
            mock.patch("alongkit.proc.run_passthrough", return_value=7),
        ):
            code, _out, _err = self._invoke("claude")
        self.assertEqual(code, 7)

    def test_launch_model_override_updates_opencode_and_dsh_env(self) -> None:
        with (
            mock.patch("alongkit.inference.ensure", side_effect=AssertionError("ensure must not run")),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value="/bin/opencode"),
            mock.patch("alongkit.proc.run_passthrough") as run_mock,
        ):
            code, out, err = self._invoke("opencode", "--model", "custom-oc", "--dry-run")
        self.assertEqual(code, 0, err)
        run_mock.assert_not_called()
        oc_payload = json.loads(out)
        self.assertEqual(oc_payload["command"], ["/bin/opencode", "--standalone"])
        oc_cfg = json.loads(oc_payload["env"]["OPENCODE_CONFIG_CONTENT"])
        self.assertEqual(oc_cfg["model"], "along-local/custom-oc")
        self.assertIn("custom-oc", oc_cfg["provider"]["along-local"]["models"])

        with (
            mock.patch("alongkit.inference.ensure", side_effect=AssertionError("ensure must not run")),
            mock.patch("alongkit.service_config.resolve_runner_binary", return_value="/bin/dsh"),
            mock.patch("alongkit.proc.run_passthrough") as run_mock,
        ):
            code, out, err = self._invoke("dsh", "--model", "custom-dsh", "--dry-run")
        self.assertEqual(code, 0, err)
        run_mock.assert_not_called()
        dsh_payload = json.loads(out)
        self.assertEqual(
            dsh_payload["command"],
            ["/bin/dsh", "--profile", "web", "--patch", "<temp, created at launch>/along-patch.yml"],
        )
        self.assertEqual(dsh_payload["env"]["DEEPSEEK_MODEL"], "custom-dsh")
        self.assertEqual(dsh_payload["runtime_home"]["files"], ["along-patch.yml"])


if __name__ == "__main__":
    unittest.main()
