#!/usr/bin/env python3
"""tests/test_runtime_adapters.py - Unit tests for multi-runtime agent CLI adapters."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import handoff, hostconfig, proc, session, textio
from alongkit.runner import (
    BaseRunner,
    ClaudeCodeRunner,
    CodexRunner,
    DeepSeekHarnessRunner,
    GenericCliRunner,
    OpenCodeRunner,
    PiRunner,
    RunResult,
    format_usage_summary,
    get_runner,
)


class TestCommandLineAndFlagMapping(unittest.TestCase):
    """Verify command line construction and argument mapping across runtime adapters."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-cmd-")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_claude_command_line_and_flags(self) -> None:
        runner = ClaudeCodeRunner(
            repo_root=self.repo,
            binary_path="custom-claude",
            model="claude-3-7-sonnet",
            extra_args=["--max-thinking-tokens", "2048"],
        )
        cmd = runner.build_command("Implement authentication module")
        expected = [
            "custom-claude",
            "-p",
            "--output-format",
            "json",
            "--no-session-persistence",
            "--model",
            "claude-3-7-sonnet",
            "--dangerously-skip-permissions",
            "--max-thinking-tokens",
            "2048",
        ]
        self.assertEqual(cmd, expected)

    def test_codex_command_line_and_flags(self) -> None:
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex",
            model="o3-mini",
            extra_args=["--max-turns", "10"],
        )
        cmd = runner.build_command("Refactor cache layout")
        expected = [
            "custom-codex",
            "exec",
            "--json",
            "--color",
            "never",
            "-C",
            self.repo,
            "-m",
            "o3-mini",
            "--sandbox",
            "workspace-write",
            "--max-turns",
            "10",
            "-",
        ]
        self.assertEqual(cmd, expected)

    def _codex_test_endpoint_and_launch(self):
        from alongkit import inference
        ep = inference.Endpoint(
            name="local",
            base_url="http://127.0.0.1:8080",
            model="local-model",
            context=8192,
            apis=("openai-responses",),
        )
        launch = inference.Launch(
            env={},
            secret_env={"LOCAL_KEY": "sk-codex-test-secret"},
            secret_refs={"LOCAL_KEY": "LOCAL_KEY"},
            args=(
                "-c", "model_provider=along-local",
                "-c", "model_providers.along-local.wire_api=responses",
            ),
            model="local-model",
            runtime="codex",
            endpoint_name="local",
        )
        return ep, launch

    def test_codex_container_sandbox_and_trust_flag(self) -> None:
        _ep, launch = self._codex_test_endpoint_and_launch()
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex",
            allow_adhoc=True,
            inference=launch,
        )
        with mock.patch.dict(os.environ, {"ALONG_CONTAINER": "1"}, clear=False):
            cmd_container = runner.build_command("Run inside container")
        self.assertIn("--dangerously-bypass-hook-trust", cmd_container)
        self.assertEqual(cmd_container[cmd_container.index("exec") + 1], "--dangerously-bypass-hook-trust")
        self.assertEqual(cmd_container[cmd_container.index("--sandbox") + 1], "danger-full-access")

        host_env = dict(os.environ)
        host_env.pop("ALONG_CONTAINER", None)
        with mock.patch.dict(os.environ, host_env, clear=True):
            cmd_host = runner.build_command("Run on host")
        self.assertIn("--dangerously-bypass-hook-trust", cmd_host)
        self.assertEqual(cmd_host[cmd_host.index("--sandbox") + 1], "workspace-write")

    def test_codex_isolated_home_lifecycle(self) -> None:
        from alongkit import textio
        from alongkit.runner import codex as codex_mod

        along_home = hermetic.along_home(self)
        textio.write_text(
            os.path.join(along_home, "bin", "along_hook.py"),
            "#!/usr/bin/env python3\n",
            newline="\n",
        )
        host_codex_home = hermetic.temp_dir(self, "host-codex-home")
        ep, launch = self._codex_test_endpoint_and_launch()
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex",
            allow_adhoc=True,
            inference=launch,
        )
        observed = {"homes": []}

        def _fake_popen(cmd, **kwargs):
            env = kwargs["env"]
            home = env.get("CODEX_HOME")
            observed["cmd"] = list(cmd)
            observed["home"] = home
            observed["homes"].append(home)
            observed["exists_during_run"] = bool(home and os.path.isdir(home))
            observed["has_config"] = bool(home and os.path.isfile(os.path.join(home, "config.toml")))
            observed["has_hooks"] = bool(home and os.path.isfile(os.path.join(home, "hooks.json")))
            observed["override_had_codex_home"] = "CODEX_HOME" in runner.env_overrides
            fake_proc = mock.MagicMock()
            fake_proc.pid = 4242
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("", "")
            return fake_proc

        help_res = proc.Result(["custom-codex", "exec", "--help"], 0, "--dangerously-bypass-hook-trust", "")
        run_env = dict(os.environ)
        run_env.pop("ALONG_ENGINE_DIR", None)
        run_env["ALONG_HOME"] = along_home
        run_env["CODEX_HOME"] = host_codex_home
        with mock.patch.dict(os.environ, run_env, clear=True):
            with mock.patch.dict(codex_mod._HOOK_TRUST_BYPASS_CACHE, {}, clear=True):
                with mock.patch("alongkit.runner.codex.proc.run_capture", return_value=help_res) as mock_help:
                    with mock.patch("alongkit.runner.codex.inference.resolve", return_value=ep):
                        with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_fake_popen):
                            record = runner.execute_run("check isolated home")
                            record_cached = runner.execute_run("check cache hit")

        self.assertEqual(record["outcome"], "done")
        self.assertEqual(record_cached["outcome"], "done")
        help_calls = [
            call for call in mock_help.call_args_list
            if call.args and call.args[0] == ["custom-codex", "exec", "--help"]
        ]
        self.assertEqual(len(help_calls), 1)
        self.assertEqual(len(observed["homes"]), 2)
        self.assertTrue(observed["exists_during_run"])
        self.assertTrue(observed["has_config"])
        self.assertTrue(observed["has_hooks"])
        self.assertNotEqual(observed["home"], host_codex_home)
        for temp_home in observed["homes"]:
            self.assertFalse(os.path.exists(temp_home))
        self.assertFalse(observed["override_had_codex_home"])
        self.assertNotIn("CODEX_HOME", runner.env_overrides)
        self.assertEqual(runner._runtime_home_env, {})

    def test_codex_refuses_without_trust_bypass_flag(self) -> None:
        from alongkit.runner import codex as codex_mod

        _ep, launch = self._codex_test_endpoint_and_launch()
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex-old",
            allow_adhoc=True,
            inference=launch,
        )
        help_res = proc.Result(["custom-codex-old", "exec", "--help"], 0, "usage: codex exec", "")
        with mock.patch.dict(codex_mod._HOOK_TRUST_BYPASS_CACHE, {}, clear=True):
            with mock.patch("alongkit.runner.codex.proc.run_capture", return_value=help_res):
                with mock.patch("alongkit.runner.base.subprocess.Popen") as mock_popen:
                    with self.assertRaises(RuntimeError) as ctx:
                        runner.execute_run("should refuse")
        self.assertIn("refusing to run without Along hooks", str(ctx.exception))
        mock_popen.assert_not_called()
        self.assertEqual(runner._runtime_home_env, {})

    def test_codex_dry_run_creates_no_home(self) -> None:
        _ep, launch = self._codex_test_endpoint_and_launch()
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex",
            allow_adhoc=True,
            dry_run=True,
            inference=launch,
        )
        tmp_root = tempfile.gettempdir()
        before_dirs = {name for name in os.listdir(tmp_root) if name.startswith("along-codex-")}
        with mock.patch("alongkit.runner.codex.proc.run_capture") as mock_help:
            record = runner.execute_run("preview only")
        after_dirs = {name for name in os.listdir(tmp_root) if name.startswith("along-codex-")}
        mock_help.assert_not_called()
        self.assertEqual(record["env"]["CODEX_HOME"], "<temp, created at run>")
        self.assertNotIn("CODEX_HOME", record["env_overrides"])
        self.assertNotIn("CODEX_HOME", runner.env_overrides)
        self.assertEqual(runner._runtime_home_env, {})
        self.assertEqual(after_dirs - before_dirs, set())

    def test_codex_without_inference_unchanged(self) -> None:
        host_codex_home = hermetic.temp_dir(self, "host-codex-direct")
        runner = CodexRunner(
            repo_root=self.repo,
            binary_path="custom-codex",
            allow_adhoc=True,
        )
        observed = {}

        def _fake_popen(cmd, **kwargs):
            observed["cmd"] = list(cmd)
            observed["codex_home"] = kwargs["env"].get("CODEX_HOME")
            fake_proc = mock.MagicMock()
            fake_proc.pid = 4343
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("", "")
            return fake_proc

        with mock.patch.dict(os.environ, {"CODEX_HOME": host_codex_home}, clear=False):
            with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_fake_popen):
                record = runner.execute_run("run without inference")
        self.assertEqual(record["outcome"], "done")
        self.assertNotIn("--dangerously-bypass-hook-trust", observed["cmd"])
        self.assertEqual(observed["codex_home"], host_codex_home)
        self.assertEqual(runner._runtime_home_env, {})

    def test_opencode_command_line_and_flags(self) -> None:
        runner = OpenCodeRunner(
            repo_root=self.repo,
            binary_path="custom-opencode",
            model="ollama/qwen2.5-coder:32b",
            extra_args=["--title", "Audit"],
        )
        self.assertFalse(runner.brief_via_stdin)
        cmd = runner.build_command("Review security policy")
        expected = [
            "custom-opencode",
            "run",
            "--format",
            "json",
            "-m",
            "ollama/qwen2.5-coder:32b",
            "--auto",
            "--title",
            "Audit",
            "Review security policy",
        ]
        self.assertEqual(cmd, expected)
        self.assertNotIn("--dir", cmd)

    def test_pi_command_line_and_flags(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            model="anthropic/claude-sonnet-4-6",
            effort="high",
            extra_args=["--tools", "read,write,edit,bash"],
        )
        self.assertTrue(runner.brief_via_stdin)
        cmd = runner.build_command("Implement Pi adapter")
        expected = [
            "custom-pi",
            "-p",
            "--mode",
            "json",
            "--no-session",
            "--model",
            "anthropic/claude-sonnet-4-6",
            "--thinking",
            "high",
            "--tools",
            "read,write,edit,bash",
        ]
        self.assertEqual(cmd, expected)

        runner_override = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            model="openai/gpt-5",
            effort="high",
            extra_args=["--thinking", "low"],
        )
        cmd_override = runner_override.build_command("Check thinking flag")
        self.assertEqual(cmd_override.count("--thinking"), 1)
        self.assertEqual(cmd_override[cmd_override.index("--thinking") + 1], "low")

        runner_arg = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            model="openai/gpt-5",
        )
        runner_arg.brief_via_stdin = False
        self.assertEqual(
            runner_arg.build_command("Inline prompt")[-1],
            "Inline prompt",
        )

    def test_opencode_flags_match_recorded_2_3_2_help_and_contract(self) -> None:
        from alongkit import runtime as along_runtime
        contract = along_runtime.load_opencode_contract(REPO_ROOT)
        help_path = os.path.join(REPO_ROOT, "tests", "fixtures", "runtimes", "opencode", "2.3.2", "help.txt")
        with open(help_path, "r", encoding="utf-8") as handle:
            help_text = handle.read()
        runner = OpenCodeRunner(
            repo_root=self.repo,
            binary_path="custom-opencode",
            model="ollama/qwen2.5-coder:32b",
        )
        cmd = runner.build_command("Check flags")
        used_flags = [tok for tok in cmd[2:-1] if tok.startswith("-")]
        for flag in used_flags:
            self.assertIn(flag, contract["run_flags"], f"Flag {flag} missing from 2.3.2 contract.json")
            self.assertIn(flag, help_text, f"Flag {flag} missing from recorded 2.3.2 help.txt")

    def test_opencode_version_validation_rejects_1_x(self) -> None:
        runner = OpenCodeRunner(repo_root=self.repo, binary_path="custom-opencode")
        fake_res = mock.MagicMock(returncode=0, stdout="1.18.32\n", stderr="")
        with mock.patch("alongkit.runner.opencode.shutil.which", return_value="C:/fake/opencode.exe"):
            with mock.patch("alongkit.runner.opencode.subprocess.run", return_value=fake_res):
                with self.assertRaises(RuntimeError) as ctx:
                    runner.build_command("hello")
                self.assertIn("2.3.2", str(ctx.exception))

    def test_cli_run_reachability_for_all_runner_map_keys(self) -> None:
        from alongkit.commands.ops import handle_run_command
        from alongkit.runner import RUNNER_MAP
        import io
        from contextlib import redirect_stdout, redirect_stderr

        home = hermetic.along_home(self)
        textio.write_text(
            os.path.join(home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: local-a",
                "  endpoints:",
                "    local-a:",
                "      base_url: http://127.0.0.1:9",
                "      model: m-local",
                "      context: 8192",
                "      apis: [anthropic-messages, openai-responses, openai-chat]",
            ]) + "\n",
            newline="\n",
        )
        hostconfig.clear_cache()

        for key in sorted(RUNNER_MAP.keys()):
            buf = io.StringIO()
            err = io.StringIO()
            with redirect_stdout(buf), redirect_stderr(err):
                code = handle_run_command(self.repo, [key, "--dry-run", "--binary", f"fake-{key}"])
            self.assertEqual(code, 0, f"along run {key} --dry-run failed: {err.getvalue()}")
            payload = json.loads(buf.getvalue())
            self.assertTrue(payload.get("dry_run"), f"Expected dry_run payload for {key}")

        # --base-url was removed in favor of inference.endpoints
        err_buf = io.StringIO()
        with redirect_stderr(err_buf):
            code = handle_run_command(self.repo, ["opencode", "--dry-run", "--base-url", "http://localhost:11434"])
        self.assertEqual(code, 2)
        self.assertIn("--base-url was removed", err_buf.getvalue())
        self.assertIn("inference.endpoints", err_buf.getvalue())

    def test_deepseek_command_line_and_flags(self) -> None:
        runner = DeepSeekHarnessRunner(
            repo_root=self.repo,
            binary_path="custom-dsh",
            model="deepseek-reasoner",
            extra_args=["--session-id", "session-xyz"],
        )
        self.assertTrue(runner.brief_via_stdin)
        cmd = runner.build_command("Execute refactoring")
        expected = [
            "custom-dsh",
            "--profile",
            "headless",
            "--json",
            "--model",
            "deepseek-reasoner",
            "--session-id",
            "session-xyz",
            "-",
        ]
        self.assertEqual(cmd, expected)

    def test_deepseek_command_line_prompt_arg_when_stdin_disabled(self) -> None:
        runner = DeepSeekHarnessRunner(
            repo_root=self.repo,
            binary_path="custom-dsh",
            model="deepseek-chat",
            brief_via_stdin=False,
        )
        self.assertFalse(runner.brief_via_stdin)
        cmd = runner.build_command("Run audit task")
        expected = [
            "custom-dsh",
            "--profile",
            "headless",
            "--json",
            "--model",
            "deepseek-chat",
            "Run audit task",
        ]
        self.assertEqual(cmd, expected)

    def test_generic_command_line_default(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            binary_path="worker-bin",
            extra_args=["--verbose", "--mode=batch"],
        )
        cmd = runner.build_command("Run tests")
        expected = ["worker-bin", "--verbose", "--mode=batch"]
        self.assertEqual(cmd, expected)

    def test_generic_command_line_template(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            command_template=["python", "-m", "worker", "--brief={prompt}", "--timeout=30"],
        )
        cmd = runner.build_command("Run audit")
        expected = ["python", "-m", "worker", "--brief=Run audit", "--timeout=30"]
        self.assertEqual(cmd, expected)

    def test_brief_is_sent_on_stdin(self) -> None:
        session.init_session(self.repo, "test-slug", title="Test")
        script = os.path.join(self.repo, "echo_stdin.py")
        py_code = "import sys\ndata = sys.stdin.read()\nsys.stdout.write(f'read:{len(data)}')\n"
        with open(script, "w", encoding="utf-8") as f:
            f.write(py_code)

        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug="test-slug",
            binary_path=sys.executable,
            extra_args=[script],
        )
        brief = "Hello stdin test brief"
        record = runner.execute_run(brief=brief)
        self.assertEqual(record["outcome"], "done")
        self.assertIn(f"read:{len(brief)}", runner.last_result.stdout)

    def test_stdin_closed_when_unused(self) -> None:
        session.init_session(self.repo, "test-slug", title="Test")
        script = os.path.join(self.repo, "read_stdin.py")
        py_code = "import sys\ndata = sys.stdin.read()\nsys.stdout.write(repr(data))\n"
        with open(script, "w", encoding="utf-8") as f:
            f.write(py_code)

        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug="test-slug",
            command_template=[sys.executable, script, "--prompt={prompt}"],
        )
        record = runner.execute_run(brief="Arg prompt")
        self.assertEqual(record["outcome"], "done")
        self.assertIn("''", runner.last_result.stdout)

    @unittest.skipUnless(os.name == "nt", "Windows-specific .cmd shim test")
    def test_20kb_brief_through_cmd_shim(self) -> None:
        session.init_session(self.repo, "test-slug", title="Test")
        receiver_py = os.path.join(self.repo, "receiver.py")
        with open(receiver_py, "w", encoding="utf-8") as f:
            f.write("import sys\ndata = sys.stdin.read()\nsys.exit(0 if len(data) == 20480 else 1)\n")

        fake_cmd = os.path.join(self.repo, "fake.cmd")
        with open(fake_cmd, "w", encoding="utf-8") as f:
            f.write(f'@echo off\r\n"{sys.executable}" "{receiver_py}" %*\r\n')

        runner = CodexRunner(
            repo_root=self.repo,
            issue_slug="test-slug",
            binary_path=fake_cmd,
        )
        brief = "X" * 20480
        cmd = runner.build_command(brief)
        argv_str = " ".join(cmd)
        self.assertLess(len(argv_str), 1024)

        record = runner.execute_run(brief=brief)
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(record["outcome"], "done")

    @unittest.skipUnless(os.name != "nt", "POSIX-specific .sh shim test")
    def test_20kb_brief_through_sh_shim(self) -> None:
        session.init_session(self.repo, "test-slug", title="Test")
        receiver_py = os.path.join(self.repo, "receiver.py")
        with open(receiver_py, "w", encoding="utf-8") as f:
            f.write("import sys\ndata = sys.stdin.read()\nsys.exit(0 if len(data) == 20480 else 1)\n")

        fake_sh = os.path.join(self.repo, "fake.sh")
        with open(fake_sh, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\nexec "{sys.executable}" "{receiver_py}" "$@"\n')
        os.chmod(fake_sh, 0o755)

        runner = CodexRunner(
            repo_root=self.repo,
            issue_slug="test-slug",
            binary_path=fake_sh,
        )
        brief = "X" * 20480
        cmd = runner.build_command(brief)
        argv_str = " ".join(cmd)
        self.assertLess(len(argv_str), 1024)

        record = runner.execute_run(brief=brief)
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(record["outcome"], "done")

    def test_runner_factory_get_runner(self) -> None:
        claude = get_runner("claude", repo_root=self.repo)
        self.assertIsInstance(claude, ClaudeCodeRunner)

        claude_alias = get_runner("claude-code", repo_root=self.repo)
        self.assertIsInstance(claude_alias, ClaudeCodeRunner)

        codex = get_runner("codex", repo_root=self.repo)
        self.assertIsInstance(codex, CodexRunner)

        opencode = get_runner("opencode", repo_root=self.repo)
        self.assertIsInstance(opencode, OpenCodeRunner)

        pi_runner = get_runner("pi", repo_root=self.repo)
        self.assertIsInstance(pi_runner, PiRunner)

        generic = get_runner("generic", repo_root=self.repo)
        self.assertIsInstance(generic, GenericCliRunner)

        deepseek = get_runner("deepseek", repo_root=self.repo)
        self.assertIsInstance(deepseek, DeepSeekHarnessRunner)

        dsh = get_runner("dsh", repo_root=self.repo)
        self.assertIsInstance(dsh, DeepSeekHarnessRunner)

        dsh_alias = get_runner("deepseek-harness", repo_root=self.repo)
        self.assertIsInstance(dsh_alias, DeepSeekHarnessRunner)

        with self.assertRaises(ValueError):
            get_runner("unsupported-runtime")

        with self.assertRaises(ValueError):
            get_runner("antigravity")

        with self.assertRaises(ValueError):
            get_runner("agy")


class TestOpenCodeEnvironmentAndLocalEndpoint(unittest.TestCase):
    """Verify local Ollama/vLLM OPENAI_BASE_URL endpoint configuration and containment."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-opencode-")
        self.slug = "air-gapped-task"
        session.init_session(self.repo, self.slug, title="Air Gapped Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_opencode_base_url_constructor_parameter(self) -> None:
        with self.assertRaises(TypeError):
            OpenCodeRunner(
                repo_root=self.repo,
                issue_slug=self.slug,
                base_url="http://localhost:11434/v1",  # type: ignore[call-arg]
            )

    def test_opencode_base_url_from_environment(self) -> None:
        from alongkit import inference
        launch = inference.Launch(
            env={"OPENCODE_CONFIG_CONTENT": "{}"},
            runtime="opencode",
            endpoint_name="local-a",
        )
        with mock.patch.dict(os.environ, {"OPENAI_BASE_URL": "http://10.0.0.5:8000/v1"}):
            runner = OpenCodeRunner(repo_root=self.repo, issue_slug=self.slug, inference=launch)
            env = runner.build_env()
        self.assertNotIn("OPENAI_BASE_URL", env)
        self.assertEqual(env.get("ALONG_ISSUE_SLUG"), self.slug)
        self.assertEqual(env.get("ALONG_REPO_ROOT"), self.repo)


class TestDeepSeekEnvironmentAndBinaryFallback(unittest.TestCase):
    """Verify DeepSeek Harness environment isolation and binary resolution."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-deepseek-")
        self.slug = "deepseek-task"
        session.init_session(self.repo, self.slug, title="DeepSeek Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_deepseek_environment_isolation(self) -> None:
        orig_env = os.environ.copy()
        try:
            os.environ["DEEPSEEK_API_KEY"] = "sk-deepseek-test"
            os.environ["DEEPSEEK_BASE_URL"] = "https://api.deepseek.com"
            os.environ["DEEPSEEK_MODEL"] = "deepseek-chat"
            os.environ["ANTHROPIC_API_KEY"] = "sk-ant-secret"
            os.environ["OPENAI_API_KEY"] = "sk-oai-secret"
            os.environ["TELEGRAM_BOT_TOKEN"] = "123456:secret"

            runner = DeepSeekHarnessRunner(
                repo_root=self.repo,
                issue_slug=self.slug,
            )
            child_env = runner.build_env()

            self.assertEqual(child_env.get("DEEPSEEK_API_KEY"), "sk-deepseek-test")
            self.assertEqual(child_env.get("DEEPSEEK_BASE_URL"), "https://api.deepseek.com")
            self.assertEqual(child_env.get("DEEPSEEK_MODEL"), "deepseek-chat")
            self.assertEqual(child_env.get("DSH_PERMISSION_MODE"), "danger-full-access")

            # Unrelated keys must be scrubbed
            self.assertNotIn("ANTHROPIC_API_KEY", child_env)
            self.assertNotIn("OPENAI_API_KEY", child_env)
            self.assertNotIn("TELEGRAM_BOT_TOKEN", child_env)
        finally:
            os.environ.clear()
            os.environ.update(orig_env)

    def test_deepseek_binary_resolution(self) -> None:
        runner_explicit = DeepSeekHarnessRunner(
            repo_root=self.repo,
            binary_path="/custom/path/to/dsh",
        )
        self.assertEqual(runner_explicit.resolve_binary(), "/custom/path/to/dsh")

        runner_default = DeepSeekHarnessRunner(
            repo_root=self.repo,
        )
        resolved = runner_default.resolve_binary()
        base_lower = os.path.basename(resolved).lower()
        self.assertIn(base_lower, ("dsh", "dsh.cmd", "dsh.exe"))

        with self.subTest("windows_uppercase_cmd_from_path"):
            with mock.patch("shutil.which", return_value=r"C:\bin\dsh.CMD"):
                cmd_resolved = runner_default.resolve_binary()
            self.assertTrue(cmd_resolved.lower().endswith("dsh.cmd"))

        with self.subTest("fallback_when_not_on_path_or_localappdata"):
            with tempfile.TemporaryDirectory() as empty_appdata, \
                    mock.patch("shutil.which", return_value=None), \
                    mock.patch.dict(os.environ, {"LOCALAPPDATA": empty_appdata}):
                self.assertEqual(runner_default.resolve_binary(), "dsh")

        with self.subTest("localappdata_fallback_when_not_on_path"):
            with tempfile.TemporaryDirectory() as fake_appdata:
                fallback_bin = os.path.join(
                    fake_appdata,
                    "Programs",
                    "DeepSeek Harness",
                    "resources",
                    "runtime",
                    "cli",
                    "bin",
                    "dsh.cmd",
                )
                os.makedirs(os.path.dirname(fallback_bin), exist_ok=True)
                with open(fallback_bin, "w", encoding="utf-8") as handle:
                    handle.write("@echo off\n")
                with mock.patch("shutil.which", return_value=None), \
                        mock.patch.dict(os.environ, {"LOCALAPPDATA": fake_appdata}):
                    self.assertEqual(runner_default.resolve_binary(), fallback_bin)


class TestPiEnvironmentIsolation(unittest.TestCase):
    """Verify Pi environment allowlist and PI_ prefix passthrough."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-pi-env-")
        self.slug = "pi-env-task"
        session.init_session(self.repo, self.slug, title="Pi Env Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_pi_environment_allowlist_and_prefix(self) -> None:
        orig_env = os.environ.copy()
        try:
            os.environ["ANTHROPIC_API_KEY"] = "sk-ant-pi"
            os.environ["ANTHROPIC_BASE_URL"] = "https://ant.proxy.local"
            os.environ["OPENAI_API_KEY"] = "sk-oai-pi"
            os.environ["OPENAI_BASE_URL"] = "http://localhost:11434/v1"
            os.environ["GEMINI_API_KEY"] = "gm-key-pi"
            os.environ["OPENROUTER_API_KEY"] = "or-key-pi"
            os.environ["PI_CODING_AGENT_DIR"] = "/tmp/pi-agent"
            os.environ["PI_OFFLINE"] = "1"
            os.environ["DEEPSEEK_API_KEY"] = "sk-ds-secret"
            os.environ["ALONG_TELEGRAM_BOT_TOKEN"] = "123456:secret"

            runner = PiRunner(repo_root=self.repo, issue_slug=self.slug)
            child_env = runner.build_env()

            for allowed in (
                "ANTHROPIC_API_KEY",
                "ANTHROPIC_BASE_URL",
                "OPENAI_API_KEY",
                "OPENAI_BASE_URL",
                "GEMINI_API_KEY",
                "OPENROUTER_API_KEY",
                "PI_CODING_AGENT_DIR",
                "PI_OFFLINE",
            ):
                self.assertIn(allowed, child_env)
            self.assertNotIn("DEEPSEEK_API_KEY", child_env)
            self.assertNotIn("ALONG_TELEGRAM_BOT_TOKEN", child_env)
        finally:
            os.environ.clear()
            os.environ.update(orig_env)


class TestPiIsolatedAgentHome(unittest.TestCase):
    """Verify PiRunner isolates PI_CODING_AGENT_DIR, cleans temp homes, and never touches ~/.pi/agent."""

    def setUp(self) -> None:
        from alongkit import inference
        self.along_home = hermetic.along_home(self)
        textio.write_text(
            os.path.join(self.along_home, "bin", "along_hook.py"),
            "#!/usr/bin/env python3\n",
            newline="\n",
        )
        self.fake_home = hermetic.temp_dir(self, "pi-fake-user-home")
        self.repo = hermetic.make_repo_fixture(prefix="along-test-pi-home-", test=self)
        self.secret = "sk-pi-adapter-secret-42"
        self.ep = inference.Endpoint(
            name="pi-local",
            base_url="http://127.0.0.1:8080",
            model="pi-model-local",
            context=16384,
            apis=("openai-chat",),
            api_key_ref="${PI_ADAPTER_KEY}",
        )
        self.launch = inference.runtime_launch("pi", self.ep, {"PI_ADAPTER_KEY": self.secret})
        self.global_models = os.path.join(self.fake_home, ".pi", "agent", "models.json")
        self.sentinel_bytes = b'{"providers":{"user-sentinel":{"baseUrl":"http://keep.invalid"}}}\n'
        os.makedirs(os.path.dirname(self.global_models), exist_ok=True)
        with open(self.global_models, "wb") as handle:
            handle.write(self.sentinel_bytes)

    def _run_env(self) -> dict:
        env = dict(os.environ)
        env.pop("ALONG_ENGINE_DIR", None)
        env["ALONG_HOME"] = self.along_home
        env["HOME"] = self.fake_home
        env["USERPROFILE"] = self.fake_home
        return env

    def test_pi_run_uses_temp_agent_dir(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            allow_adhoc=True,
            inference=self.launch,
        )
        observed = {}

        def _fake_popen(cmd, **kwargs):
            env = kwargs["env"]
            home = env.get("PI_CODING_AGENT_DIR")
            observed["cmd"] = list(cmd)
            observed["home"] = home
            observed["key_val"] = env.get("PI_ADAPTER_KEY")
            observed["has_models"] = bool(home and os.path.isfile(os.path.join(home, "models.json")))
            observed["has_ext"] = bool(
                home and os.path.isfile(os.path.join(home, "extensions", "along-gates.ts"))
            )
            if observed["has_models"]:
                observed["models_txt"] = textio.read_text(os.path.join(home, "models.json"), strict=False)
            fake_proc = mock.MagicMock()
            fake_proc.pid = 5151
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("", "")
            return fake_proc

        with mock.patch.dict(os.environ, self._run_env(), clear=True):
            with mock.patch.object(PiRunner, "_snapshot_git_status", return_value={}):
                with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_fake_popen):
                    record = runner.execute_run("check pi isolated home")

        self.assertEqual(record["outcome"], "done")
        self.assertTrue(observed["has_models"])
        self.assertTrue(observed["has_ext"])
        self.assertNotIn(self.secret, observed["models_txt"])
        self.assertEqual(observed["key_val"], self.secret)
        self.assertNotEqual(observed["home"], os.path.join(self.fake_home, ".pi", "agent"))
        self.assertIn("--provider", observed["cmd"])
        self.assertEqual(observed["cmd"][observed["cmd"].index("--provider") + 1], "along-local")
        self.assertIn("--model", observed["cmd"])
        self.assertEqual(observed["cmd"][observed["cmd"].index("--model") + 1], "pi-model-local")
        self.assertEqual(runner._runtime_home_env, {})

    def test_pi_temp_home_removed_after_run(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            allow_adhoc=True,
            inference=self.launch,
        )
        seen_homes = []

        def _fake_popen(cmd, **kwargs):
            del cmd
            seen_homes.append(kwargs["env"].get("PI_CODING_AGENT_DIR"))
            fake_proc = mock.MagicMock()
            fake_proc.pid = 5152
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("", "")
            return fake_proc

        with mock.patch.dict(os.environ, self._run_env(), clear=True):
            with mock.patch.object(PiRunner, "_snapshot_git_status", return_value={}):
                with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_fake_popen):
                    runner.execute_run("cleanup ok")

        self.assertEqual(len(seen_homes), 1)
        self.assertTrue(seen_homes[0])
        self.assertFalse(os.path.exists(seen_homes[0]))
        self.assertEqual(runner._runtime_home_env, {})

    def test_pi_temp_home_removed_on_error(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            allow_adhoc=True,
            inference=self.launch,
        )
        seen_homes = []

        def _boom_popen(cmd, **kwargs):
            del cmd
            seen_homes.append(kwargs["env"].get("PI_CODING_AGENT_DIR"))
            raise RuntimeError("spawn exploded")

        with mock.patch.dict(os.environ, self._run_env(), clear=True):
            with mock.patch.object(PiRunner, "_snapshot_git_status", return_value={}):
                with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_boom_popen):
                    with self.assertRaises(RuntimeError) as ctx:
                        runner.execute_run("cleanup error")

        self.assertIn("spawn exploded", str(ctx.exception))
        self.assertEqual(len(seen_homes), 1)
        self.assertFalse(os.path.exists(seen_homes[0]))
        self.assertEqual(runner._runtime_home_env, {})

    def test_pi_global_models_json_untouched(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            allow_adhoc=True,
            inference=self.launch,
        )

        def _fake_popen(cmd, **kwargs):
            del cmd, kwargs
            fake_proc = mock.MagicMock()
            fake_proc.pid = 5153
            fake_proc.returncode = 0
            fake_proc.communicate.return_value = ("", "")
            return fake_proc

        with mock.patch.dict(os.environ, self._run_env(), clear=True):
            with mock.patch.object(PiRunner, "_snapshot_git_status", return_value={}):
                with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=_fake_popen):
                    runner.execute_run("global sentinel")

        with open(self.global_models, "rb") as handle:
            after_bytes = handle.read()
        self.assertEqual(after_bytes, self.sentinel_bytes)

    def test_pi_dry_run_creates_no_dir(self) -> None:
        runner = PiRunner(
            repo_root=self.repo,
            binary_path="custom-pi",
            allow_adhoc=True,
            dry_run=True,
            inference=self.launch,
        )
        with mock.patch.dict(os.environ, self._run_env(), clear=True):
            with mock.patch("tempfile.mkdtemp", side_effect=AssertionError("dry run must not create temp dir")):
                record = runner.execute_run("preview pi")

        self.assertEqual(record["env"]["PI_CODING_AGENT_DIR"], "<temp, created at run>")
        self.assertEqual(record["env"]["PI_ADAPTER_KEY"], "<redacted>")
        self.assertIn("models.json", record["home_files"])
        self.assertNotIn(self.secret, record["home_files"]["models.json"])
        stdout_payload = json.loads(runner.last_result.stdout)
        self.assertIn("models.json", stdout_payload["home_files"])
        self.assertEqual(stdout_payload["env"]["PI_CODING_AGENT_DIR"], "<temp, created at run>")
        self.assertEqual(runner._runtime_home_env, {})


class TestOutputParsing(unittest.TestCase):
    """Verify structured output parsing across Claude Code, Codex, OpenCode, and Generic CLI."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-parse-")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_claude_json_output_parsing(self) -> None:
        runner = ClaudeCodeRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-ok.json")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertEqual(parsed["usage"]["input_tokens"], 1200)
        self.assertEqual(parsed["usage"]["output_tokens"], 5)
        self.assertEqual(parsed["usage"]["cost_usd"], 0.0035)
        self.assertEqual(parsed["text"], "OK")

    def test_claude_is_error_parsing(self) -> None:
        runner = ClaudeCodeRunner(repo_root=self.repo)
        stdout_payload = json.dumps({
            "is_error": True,
            "result": "Failed to authenticate",
            "total_cost_usd": 0,
        })
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "fail")
        self.assertEqual(parsed["text"], "Failed to authenticate")

    def test_codex_jsonl_events_parsing(self) -> None:
        runner = CodexRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-ok.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertEqual(parsed["usage"]["input_tokens"], 17920)
        self.assertEqual(parsed["usage"]["output_tokens"], 5)
        self.assertIn("OK", parsed["text"])

    def test_codex_file_change_parsing(self) -> None:
        runner = CodexRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-write.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertIn("hello.txt", parsed["changed_files"])
        self.assertIn("Created hello.txt", parsed["text"])

    def test_opencode_json_output_parsing(self) -> None:
        runner = OpenCodeRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-ok.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertIn("OK", parsed["text"])
        self.assertIsNotNone(parsed["usage"])
        self.assertEqual(parsed["usage"]["input_tokens"], 9507)

    def test_opencode_tool_use_changed_files_parsing(self) -> None:
        runner = OpenCodeRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-write.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertIn("hello.txt", parsed["changed_files"])

    def test_pi_jsonl_output_parsing(self) -> None:
        runner = PiRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-ok.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertEqual(parsed["text"], "OK")
        self.assertIsNotNone(parsed["usage"])
        self.assertEqual(parsed["usage"]["input_tokens"], 1000)
        self.assertEqual(parsed["usage"]["output_tokens"], 5)
        self.assertEqual(parsed["usage"]["cache_read_tokens"], 200)
        self.assertEqual(parsed["usage"]["cost"], 0.003135)

    def test_pi_tool_execution_and_toolcall_parsing(self) -> None:
        runner = PiRunner(repo_root=self.repo)
        sample_path = os.path.join(runner.fixture_dir(), "sample-write.jsonl")
        with open(sample_path, "r", encoding="utf-8") as f:
            stdout_payload = f.read()
        parsed = runner.parse_output(stdout_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertEqual(parsed["changed_files"], ["hello.txt", "src/app.py"])
        self.assertEqual(parsed["text"], "Updated hello.txt and src/app.py.")
        self.assertEqual(parsed["usage"]["input_tokens"], 1200)
        self.assertEqual(parsed["usage"]["output_tokens"], 50)
        self.assertEqual(parsed["usage"]["cache_read_tokens"], 400)
        self.assertEqual(parsed["usage"]["cache_write_tokens"], 50)
        self.assertAlmostEqual(parsed["usage"]["cost"], 0.004, places=6)

    def test_pi_delta_fallback_failed_tool_exclusion_and_error(self) -> None:
        runner = PiRunner(repo_root=self.repo)
        jsonl_ok = "\n".join([
            json.dumps({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": "Part 1 "}}),
            json.dumps({"type": "message_update", "assistantMessageEvent": {"type": "text_delta", "delta": "Part 2"}, "usage": {"input": 40, "output": 10}}),
            json.dumps({"type": "tool_execution_start", "toolCallId": "tc-blocked", "toolName": "write", "args": {"path": "blocked.py"}}),
            json.dumps({"type": "tool_execution_end", "toolCallId": "tc-blocked", "toolName": "write", "isError": True}),
            json.dumps({"type": "tool_execution_start", "toolCallId": "tc-read", "toolName": "read", "args": {"path": "README.md"}}),
            json.dumps({"type": "tool_execution_end", "toolCallId": "tc-read", "toolName": "read", "isError": False}),
            json.dumps({"handoff_note": "Pi completed task."}),
        ])
        parsed_ok = runner.parse_output(jsonl_ok, "", exit_code=0)
        self.assertEqual(parsed_ok["outcome"], "done")
        self.assertEqual(parsed_ok["text"], "Part 1 Part 2")
        self.assertEqual(parsed_ok["changed_files"], [])
        self.assertEqual(parsed_ok["usage"]["input_tokens"], 40)
        self.assertEqual(parsed_ok["usage"]["output_tokens"], 10)
        self.assertEqual(parsed_ok["handoff_note"], "Pi completed task.")

        jsonl_err = json.dumps({
            "type": "message_end",
            "message": {"role": "assistant", "content": [{"type": "text", "text": "API error"}], "stopReason": "error"},
        })
        parsed_err = runner.parse_output(jsonl_err, "", exit_code=0)
        self.assertEqual(parsed_err["outcome"], "fail")
        self.assertEqual(parsed_err["text"], "API error")

    def test_deepseek_ndjson_output_parsing(self) -> None:
        runner = DeepSeekHarnessRunner(repo_root=self.repo)
        ndjson_payload = "\n".join([
            json.dumps({"type": "session", "id": "sess-1"}),
            json.dumps({"type": "text", "part": {"type": "text", "text": "Analyzing repo structure..."}}),
            json.dumps({"type": "tool_call", "part": {"type": "tool", "input": {"path": "src/module.py"}}}),
            json.dumps({"type": "step_finish", "part": {"tokens": {"input": 1500, "output": 250, "cache_read": 12000, "reasoning": 400}}}),
            json.dumps({"type": "text", "part": {"type": "text", "text": " Done."}}),
            json.dumps({"handoff_note": "Refactored module."}),
        ])
        parsed = runner.parse_output(ndjson_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertIn("Analyzing repo structure... Done.", parsed["text"])
        self.assertIn("src/module.py", parsed["changed_files"])
        self.assertEqual(parsed["usage"]["input_tokens"], 1500)
        self.assertEqual(parsed["usage"]["output_tokens"], 250)
        self.assertEqual(parsed["usage"]["cache_read_tokens"], 12000)
        self.assertEqual(parsed["usage"]["reasoning_tokens"], 400)
        self.assertEqual(parsed["usage"]["cache_hit_ratio_pct"], 88.9)
        summary = format_usage_summary(parsed["usage"])
        self.assertIn("cache hit: 88.9%", summary)
        self.assertIn("reasoning: 400", summary)
        self.assertEqual(parsed["handoff_note"], "Refactored module.")

    def test_deepseek_is_error_parsing(self) -> None:
        runner = DeepSeekHarnessRunner(repo_root=self.repo)
        ndjson_payload = "\n".join([
            json.dumps({"type": "session", "id": "sess-err"}),
            json.dumps({"type": "error", "message": "Context window exceeded"}),
        ])
        parsed = runner.parse_output(ndjson_payload, "", exit_code=0)
        self.assertEqual(parsed["outcome"], "fail")

    def test_deepseek_022_final_dedup_and_camel_usage(self) -> None:
        runner = DeepSeekHarnessRunner(repo_root=self.repo)
        ok_payload = "\n".join([
            json.dumps({"type": "session", "sessionId": "session-1"}),
            json.dumps({"type": "text", "text": "OK"}),
            json.dumps({"type": "status", "phase": "step_end", "usage": {"inputTokens": 9897, "outputTokens": 2, "totalTokens": 9899}}),
            json.dumps({"type": "final", "sessionId": "session-1", "reason": {"kind": "completed"}, "text": "OK"}),
        ])
        parsed_ok = runner.parse_output(ok_payload, "", exit_code=0)
        self.assertEqual(parsed_ok["outcome"], "done")
        self.assertEqual(parsed_ok["text"], "OK")
        self.assertEqual(parsed_ok["usage"]["input_tokens"], 9897)
        self.assertEqual(parsed_ok["usage"]["output_tokens"], 2)

        err_payload = "\n".join([
            json.dumps({"type": "final", "sessionId": "session-2", "reason": {"kind": "error", "error": {"message": "Connection error."}}, "text": ""}),
        ])
        parsed_err = runner.parse_output(err_payload, "", exit_code=0)
        self.assertEqual(parsed_err["outcome"], "fail")

    def test_generic_line_buffered_capture(self) -> None:
        runner = GenericCliRunner(repo_root=self.repo)
        stdout_text = "line 1: start\nline 2: executing step\nline 3: done\n"
        stderr_text = "warning: deprecated option\n"
        parsed = runner.parse_output(stdout_text, stderr_text, exit_code=0)
        self.assertEqual(parsed["outcome"], "done")
        self.assertEqual(parsed["stdout_lines"], ["line 1: start", "line 2: executing step", "line 3: done"])
        self.assertEqual(parsed["stderr_lines"], ["warning: deprecated option"])


class TestProcessExecutionAndExitCodes(unittest.TestCase):
    """Verify live process execution, exit codes, and timeout handling."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-exec-")
        self.slug = "exec-task"
        session.init_session(self.repo, self.slug, title="Exec Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_process_exit_code_zero(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=sys.executable,
            command_template=[sys.executable, "-c", "import sys; print('worker ok'); sys.exit(0)"],
        )
        record = runner.execute_run(brief="execute task")
        self.assertEqual(record["outcome"], "done")
        self.assertEqual(record["exit_code"], 0)
        self.assertIsNotNone(runner.last_result)
        self.assertIn("worker ok", runner.last_result.stdout)

    def test_process_exit_code_nonzero(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=sys.executable,
            command_template=[sys.executable, "-c", "import sys; sys.stderr.write('fatal error\\n'); sys.exit(42)"],
        )
        record = runner.execute_run(brief="execute failing task")
        self.assertEqual(record["outcome"], "fail")
        self.assertEqual(record["exit_code"], 42)
        self.assertIsNotNone(runner.last_result)
        self.assertIn("fatal error", runner.last_result.stderr)

    def test_timeout_handling_terminates_child_process(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=sys.executable,
            command_template=[sys.executable, "-c", "import time; time.sleep(10)"],
        )
        record = runner.execute_run(brief="sleep task", timeout=1)
        self.assertEqual(record["outcome"], "timeout")
        self.assertEqual(record["exit_code"], 124)

    def test_timeout_kills_grandchild(self) -> None:
        import time
        from alongkit.daemon import is_pid_alive
        pid_file = os.path.join(self.repo, "grandchild.pid")
        py_grandchild = (
            f"import os, time, sys; "
            f"open({repr(pid_file)}, 'w').write(str(os.getpid())); "
            f"sys.stdout.flush(); "
            f"time.sleep(30)"
        )
        py_child = (
            f"import subprocess, sys, time; "
            f"p = subprocess.Popen([{repr(sys.executable)}, '-c', {repr(py_grandchild)}]); "
            f"p.wait()"
        )
        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=sys.executable,
            command_template=[sys.executable, "-c", py_child],
        )
        start = time.monotonic()
        record = runner.execute_run(brief="timeout task", timeout=2)
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 15.0)
        self.assertEqual(record["outcome"], "timeout")
        self.assertEqual(record["exit_code"], 124)

        self.assertTrue(os.path.isfile(pid_file))
        with open(pid_file, "r", encoding="utf-8") as f:
            grandchild_pid = int(f.read().strip())

        self.assertFalse(is_pid_alive(grandchild_pid))

    def test_missing_binary_fails_gracefully_without_exception(self) -> None:
        runner = GenericCliRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path="/nonexistent/binary/path/which/does/not/exist",
        )
        record = runner.execute_run(brief="task")
        self.assertEqual(record["outcome"], "fail")
        self.assertEqual(record["exit_code"], 127)


class TestPorcelainParsing(unittest.TestCase):
    """Verify porcelain status parsing without path corruption."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-porcelain-", test=self)
        self.slug = "porcelain-task"
        session.init_session(self.repo, self.slug, title="Porcelain Task")

    def test_porcelain_parsing_with_leading_space(self) -> None:
        runner = GenericCliRunner(repo_root=self.repo)
        fake_result = proc.Result(
            cmd=["git", "status"],
            returncode=0,
            stdout=" M foo.py\0?? bar.txt\0R  new.py\0old.py\0",
            stderr="",
        )
        orig_git = proc.git
        try:
            proc.git = lambda *args, **kwargs: fake_result
            snapshot = runner._snapshot_git_status()
            self.assertEqual(set(snapshot.keys()), {"foo.py", "bar.txt", "new.py"})
            self.assertEqual(snapshot["foo.py"], " M")
            self.assertEqual(snapshot["bar.txt"], "??")
            self.assertEqual(snapshot["new.py"], "R ")
        finally:
            proc.git = orig_git

    def test_hermetic_git_status_snapshot(self) -> None:
        runner = GenericCliRunner(repo_root=self.repo)
        proc.git(["init"], cwd=self.repo)
        proc.git(["config", "user.name", "Test Agent"], cwd=self.repo)
        proc.git(["config", "user.email", "agent@actdim.org"], cwd=self.repo)
        foo_path = os.path.join(self.repo, "foo.py")
        with open(foo_path, "w", encoding="utf-8") as f:
            f.write("# initial\n")
        proc.git(["add", "foo.py"], cwd=self.repo)
        proc.git(["commit", "-m", "init"], cwd=self.repo)

        with open(foo_path, "a", encoding="utf-8") as f:
            f.write("# modified\n")

        snapshot = runner._snapshot_git_status()
        self.assertIn("foo.py", snapshot)
        self.assertNotIn("oo.py", snapshot)


class TestAllowlistedEnvironment(unittest.TestCase):
    """Verify that runtimes receive allowlisted environment only."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-env-")
        self.slug = "env-task"
        session.init_session(self.repo, self.slug, title="Env Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_runtime_env_is_allowlisted(self) -> None:
        orig = dict(os.environ)
        try:
            os.environ["ALONG_TELEGRAM_BOT_TOKEN"] = "secret-bot-token"
            os.environ["ANTHROPIC_API_KEY"] = "secret-anthropic-key"
            os.environ["OPENAI_API_KEY"] = "secret-openai-key"

            codex = CodexRunner(repo_root=self.repo, issue_slug=self.slug)
            c_env = codex.build_env()
            self.assertNotIn("ALONG_TELEGRAM_BOT_TOKEN", c_env)
            self.assertNotIn("ANTHROPIC_API_KEY", c_env)
            self.assertIn("OPENAI_API_KEY", c_env)
            self.assertIn("PATH", c_env)

            claude = ClaudeCodeRunner(repo_root=self.repo, issue_slug=self.slug)
            cl_env = claude.build_env()
            self.assertNotIn("ALONG_TELEGRAM_BOT_TOKEN", cl_env)
            self.assertNotIn("OPENAI_API_KEY", cl_env)
            self.assertIn("ANTHROPIC_API_KEY", cl_env)
            self.assertIn("PATH", cl_env)

            generic = GenericCliRunner(repo_root=self.repo, issue_slug=self.slug)
            g_env = generic.build_env()
            self.assertNotIn("ALONG_TELEGRAM_BOT_TOKEN", g_env)
            self.assertNotIn("ANTHROPIC_API_KEY", g_env)
            self.assertNotIn("OPENAI_API_KEY", g_env)
            self.assertIn("PATH", g_env)
        finally:
            os.environ.clear()
            os.environ.update(orig)


class TestRunRecordSynthesis(unittest.TestCase):
    """Verify run record persistence in .along/.session/<slug>/runs/<run-id>.json."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-synthesis-")
        self.slug = "record-task"
        session.init_session(self.repo, self.slug, title="Record Synthesis Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_run_record_synthesis_on_disk(self) -> None:
        run_id = "test-run-record-456"
        runner = ClaudeCodeRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            run_id=run_id,
            binary_path=sys.executable,
        )
        json_output = json.dumps({
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": "Created new test records.",
            "total_cost_usd": 0.015,
            "usage": {"input_tokens": 400, "output_tokens": 150},
        })
        py_code = f"import sys; print({repr(json_output)}); sys.exit(0)"
        runner.build_command = lambda prompt=None: [sys.executable, "-c", py_code]

        record = runner.execute_run(brief="Execute synthesis test", role="implementer", model="claude-3-7-sonnet")
        self.assertEqual(record["run_id"], run_id)
        self.assertEqual(record["outcome"], "done")
        self.assertEqual(record["exit_code"], 0)
        self.assertEqual(record["role"], "implementer")
        self.assertEqual(record["runtime"], "claude")
        self.assertEqual(record["model"], "claude-3-7-sonnet")

        # Verify disk persistence
        runs_dir = handoff.get_runs_dir(self.repo, self.slug)
        target_file = os.path.join(runs_dir, f"{run_id}.json")
        self.assertTrue(os.path.isfile(target_file))

        with open(target_file, "r", encoding="utf-8") as f:
            disk_data = json.load(f)

        self.assertEqual(disk_data["run_id"], run_id)
        self.assertEqual(disk_data["outcome"], "done")
        self.assertEqual(disk_data["exit_code"], 0)
        self.assertEqual(disk_data["runtime"], "claude")
        self.assertEqual(disk_data["usage"]["input_tokens"], 400)
        self.assertEqual(disk_data["usage"]["output_tokens"], 150)
        self.assertIsNotNone(disk_data["start"])
        self.assertIsNotNone(disk_data["end"])

    def test_dry_run_record_synthesis(self) -> None:
        run_id = "dry-run-rec-789"
        runner = OpenCodeRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            run_id=run_id,
            dry_run=True,
            model="ollama/qwen2.5-coder:32b",
        )
        record = runner.execute_run(brief="Dry run test", role="architect")
        self.assertEqual(record["outcome"], "done")
        self.assertEqual(record["exit_code"], 0)

        runs_dir = handoff.get_runs_dir(self.repo, self.slug)
        target_file = os.path.join(runs_dir, f"{run_id}.json")
        self.assertTrue(os.path.isfile(target_file))

        with open(target_file, "r", encoding="utf-8") as f:
            disk_data = json.load(f)
        self.assertEqual(disk_data["run_id"], run_id)
        self.assertEqual(disk_data["role"], "architect")
        self.assertEqual(disk_data["runtime"], "opencode")
        self.assertIsNotNone(runner.last_result)
        dry_payload = json.loads(runner.last_result.stdout)
        self.assertIn("stdin_bytes", dry_payload)
        self.assertEqual(dry_payload["stdin_bytes"], 0)
        self.assertIn("Dry run test", dry_payload["command"])
        self.assertIn("env", dry_payload)
        self.assertIn("env_overrides", dry_payload)


class TestDeepSeekTimeoutAndTelemetryIntegration(unittest.TestCase):
    """Verify DeepSeek timeout safety net, headless execution, and wrap/doctor telemetry."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-ds-telemetry-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="DeepSeek Telemetry Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def _make_shim(self, name: str, py_code: str) -> str:
        script_path = os.path.join(self.repo, f"{name}.py")
        with open(script_path, "w", encoding="utf-8") as f:
            f.write(py_code)
        if os.name == "nt":
            shim_path = os.path.join(self.repo, f"{name}.cmd")
            with open(shim_path, "w", encoding="utf-8") as f:
                f.write(f'@echo off\r\n"{sys.executable}" "{script_path}" %*\r\n')
        else:
            shim_path = os.path.join(self.repo, f"{name}.sh")
            with open(shim_path, "w", encoding="utf-8") as f:
                f.write(f'#!/bin/sh\nexec "{sys.executable}" "{script_path}" "$@"\n')
            os.chmod(shim_path, 0o755)
        return shim_path

    def test_deepseek_timeout_safety_net_defaults_and_validation(self) -> None:
        runner_default = DeepSeekHarnessRunner(repo_root=self.repo, issue_slug=self.slug)
        self.assertEqual(runner_default.timeout_seconds, DeepSeekHarnessRunner.DEFAULT_TIMEOUT_SECONDS)
        self.assertEqual(runner_default.timeout, DeepSeekHarnessRunner.DEFAULT_TIMEOUT_SECONDS)

        runner_custom = DeepSeekHarnessRunner(repo_root=self.repo, issue_slug=self.slug, timeout_seconds=15)
        self.assertEqual(runner_custom.timeout_seconds, 15)
        self.assertEqual(runner_custom.timeout, 15)

        with self.assertRaises(ValueError):
            DeepSeekHarnessRunner(repo_root=self.repo, issue_slug=self.slug, timeout_seconds=0)
        with self.assertRaises(ValueError):
            DeepSeekHarnessRunner(repo_root=self.repo, issue_slug=self.slug, timeout=-5)
        with self.assertRaises(ValueError):
            runner_default.execute_run(brief="invalid timeout", timeout_seconds=0)

    def test_deepseek_headless_execution_stdin_and_cli_arg(self) -> None:
        py_code = (
            "import json, sys\n"
            "arg = sys.argv[-1]\n"
            "payload = sys.stdin.read() if arg == '-' else arg\n"
            "mode = 'stdin' if arg == '-' else 'arg'\n"
            "print(json.dumps({'type': 'text', 'part': {'type': 'text', 'text': f'{mode}:{payload}'}}))\n"
            "print(json.dumps({'type': 'step_finish', 'part': {'tokens': {'input': 1000, 'output': 100, 'cache_read': 9000, 'cache_write': 200, 'reasoning': 50}}}))\n"
            "sys.exit(0)\n"
        )
        shim = self._make_shim("fake_dsh_ok", py_code)

        runner_stdin = DeepSeekHarnessRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=shim,
            brief_via_stdin=True,
        )
        rec_stdin = runner_stdin.execute_run(brief="Run stdin brief")
        self.assertEqual(rec_stdin["outcome"], "done")
        self.assertEqual(rec_stdin["exit_code"], 0)
        self.assertIsNotNone(rec_stdin["usage"])
        self.assertEqual(rec_stdin["usage"]["cache_hit_ratio_pct"], 90.0)
        self.assertIn("stdin:Run stdin brief", runner_stdin.last_result.stdout)

        runner_arg = DeepSeekHarnessRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=shim,
            brief_via_stdin=False,
        )
        rec_arg = runner_arg.execute_run(brief="Run arg brief")
        self.assertEqual(rec_arg["outcome"], "done")
        self.assertEqual(rec_arg["exit_code"], 0)
        self.assertEqual(rec_arg["usage"]["cache_hit_ratio_pct"], 90.0)
        self.assertIn("arg:Run arg brief", runner_arg.last_result.stdout)

    def test_deepseek_headless_timeout_safety_net_terminates_hang(self) -> None:
        import time
        shim = self._make_shim("fake_dsh_hang", "import time\ntime.sleep(20)\n")
        runner = DeepSeekHarnessRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            binary_path=shim,
            timeout_seconds=1,
        )
        start = time.monotonic()
        record = runner.execute_run(brief="Hanging headless invocation")
        elapsed = time.monotonic() - start
        self.assertLess(elapsed, 10.0)
        self.assertEqual(record["outcome"], "timeout")
        self.assertEqual(record["exit_code"], 124)

    def test_format_usage_summary_computes_missing_cache_hit_ratio(self) -> None:
        summary = format_usage_summary({"input_tokens": 200, "output_tokens": 50, "cache_read_tokens": 800})
        self.assertIn("input: 200", summary)
        self.assertIn("output: 50", summary)
        self.assertIn("cache read: 800", summary)
        self.assertIn("cache hit: 80.0%", summary)

    def test_wrap_and_doctor_surface_usage_telemetry_and_noop_when_absent(self) -> None:
        import io
        from contextlib import redirect_stdout
        from alongkit import entities, lifecycle
        from alongkit.commands.doctor import handle_doctor_command

        session.record_plan(self.repo, self.slug, "1. Plan telemetry verification.", "test")
        session.update_state(self.repo, self.slug, plan_approved=True)
        iso_env = hermetic.isolated_home_env()

        # Graceful no-op in doctor when no usage records exist
        buf_empty_doc = io.StringIO()
        with mock.patch.dict(os.environ, iso_env, clear=True):
            with redirect_stdout(buf_empty_doc):
                doc_code_empty = handle_doctor_command(self.repo, [])
        self.assertEqual(doc_code_empty, 0)
        self.assertNotIn("Runner token usage", buf_empty_doc.getvalue())

        # Graceful no-op in wrap when no usage records exist
        buf_empty_wrap = io.StringIO()
        with redirect_stdout(buf_empty_wrap):
            wrap_code_empty = lifecycle.execute_wrap(
                self.repo,
                self.slug,
                status="done",
                no_verify=True,
                no_commit=True,
                decisions=[],
            )
        self.assertEqual(wrap_code_empty, 0)
        self.assertNotIn("Token usage:", buf_empty_wrap.getvalue())
        today = entities.today_iso()
        year = today.split("-")[0]
        empty_log = os.path.join(self.repo, ".along", "SESSIONS", year, f"{today}--{self.slug}.md")
        with open(empty_log, "r", encoding="utf-8") as f:
            self.assertNotIn("### Token Usage", f.read())

        # Populate a fresh fixture with usage records across 2 runs
        repo2 = hermetic.make_repo_fixture(prefix="along-test-ds-telemetry-pop-")
        self.addCleanup(shutil.rmtree, repo2, ignore_errors=True)
        session.init_session(repo2, self.slug, title="Populated Telemetry Task")
        session.record_plan(repo2, self.slug, "1. Plan populated telemetry.", "test")
        session.update_state(repo2, self.slug, plan_approved=True)

        handoff.create_run_record(repo2, self.slug, "run-ds-1", "implementer", "deepseek")
        handoff.finish_run_record(
            repo2,
            self.slug,
            "run-ds-1",
            outcome="done",
            usage={
                "input_tokens": 1000,
                "output_tokens": 200,
                "cache_read_tokens": 3000,
                "cache_write_tokens": 100,
                "reasoning_tokens": 50,
                "cache_hit_ratio_pct": 75.0,
            },
        )
        handoff.create_run_record(repo2, self.slug, "run-oc-2", "reviewer", "opencode")
        handoff.finish_run_record(
            repo2,
            self.slug,
            "run-oc-2",
            outcome="done",
            usage={
                "input_tokens": 1000,
                "output_tokens": 100,
                "cache_read_tokens": 5000,
                "cache_write_tokens": 0,
                "cache_hit_ratio_pct": 83.3,
            },
        )

        # doctor reports aggregated token usage and cache hit ratio
        buf_doc = io.StringIO()
        with mock.patch.dict(os.environ, iso_env, clear=True):
            with redirect_stdout(buf_doc):
                doc_code = handle_doctor_command(repo2, [])
        self.assertEqual(doc_code, 0)
        doc_out = buf_doc.getvalue()
        self.assertIn("Runner token usage (2 run(s) across 1 session(s))", doc_out)
        self.assertIn("input: 2000, output: 300, cache read: 8000, cache write: 100, cache hit: 80.0%, reasoning: 50", doc_out)

        # wrap surfaces token usage in stdout and session log
        buf_wrap = io.StringIO()
        with redirect_stdout(buf_wrap):
            wrap_code = lifecycle.execute_wrap(
                repo2,
                self.slug,
                status="done",
                no_verify=True,
                no_commit=True,
                decisions=[],
            )
        self.assertEqual(wrap_code, 0)
        wrap_out = buf_wrap.getvalue()
        self.assertIn("Token usage: input: 2000, output: 300, cache read: 8000, cache write: 100, cache hit: 80.0%, reasoning: 50 (2 run(s))", wrap_out)

        log_path = os.path.join(repo2, ".along", "SESSIONS", year, f"{today}--{self.slug}.md")
        with open(log_path, "r", encoding="utf-8") as f:
            log_text = f.read()
        self.assertIn("### Token Usage", log_text)
        self.assertIn("Total (2 runs)", log_text)
        self.assertIn("cache hit: 80.0%", log_text)
        self.assertIn("run-ds-1", log_text)
        self.assertIn("run-oc-2", log_text)


if __name__ == "__main__":
    unittest.main()
