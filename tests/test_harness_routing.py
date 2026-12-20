#!/usr/bin/env python3
"""Hermetic tests for config-only harness routing (feat--harness-config-only-routing Phase A)."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import os
import sys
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
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import hermetic
from alongkit import bootstrap

bootstrap.ensure_deps()

from alongkit import handoff, hostconfig, inference, orchestrator, textio
from alongkit.commands.ops import handle_run_command
from alongkit.runner import ClaudeCodeRunner, CodexRunner, DeepSeekHarnessRunner, OpenCodeRunner, PiRunner

_HR_CLOUD_KEY = "sk-cloud-test-123"


def _hr_write_host_config(home: str, *, include_default: bool = True) -> None:
    lines = [
        "version: 1",
        "inference:",
    ]
    if include_default:
        lines.append("  default: local-a")
    lines.extend([
        "  endpoints:",
        "    local-a:",
        "      base_url: http://127.0.0.1:9",
        "      model: m-local",
        "      context: 8192",
        "      apis: [anthropic-messages, openai-responses, openai-chat]",
        "    cloud-b:",
        "      base_url: https://cloud.invalid",
        "      model: m-cloud",
        "      context: 65536",
        "      apis: [openai-chat, anthropic-messages]",
        '      api_key: "${CLOUD_KEY}"',
        "      health_check: false",
    ])
    textio.write_text(os.path.join(home, "config.yaml"), "\n".join(lines) + "\n", newline="\n")
    textio.write_text(os.path.join(home, ".env"), f"CLOUD_KEY={_HR_CLOUD_KEY}\n", newline="\n")
    hostconfig.clear_cache()


def _hr_setup_home(test: unittest.TestCase, *, include_default: bool = True) -> str:
    home = hermetic.along_home(test)
    _hr_write_host_config(home, include_default=include_default)
    return home


def _hr_make_repo(test: unittest.TestCase) -> str:
    return hermetic.make_repo_fixture(prefix="along-hr-", test=test)


class TestPrepareLaunch(unittest.TestCase):
    def setUp(self) -> None:
        self.home = _hr_setup_home(self)
        self.health_patcher = mock.patch.object(inference, "health", return_value=True)
        self.health_patcher.start()
        self.addCleanup(self.health_patcher.stop)

    def test_prepare_launch_uses_default_endpoint(self) -> None:
        cfg = hostconfig.load_host_config()
        ep, launch = inference.prepare_launch("claude", None, ensure_endpoint=False, host=cfg)
        self.assertEqual(ep.name, "local-a")
        self.assertEqual(launch.env["ANTHROPIC_BASE_URL"], ep.base_url)

    def test_prepare_launch_without_default_raises(self) -> None:
        _hr_write_host_config(self.home, include_default=False)
        cfg = hostconfig.load_host_config()
        with self.assertRaises(inference.InferenceNotConfigured) as ctx:
            inference.prepare_launch("claude", None, ensure_endpoint=False, host=cfg)
        self.assertIn("set inference.default or pass --inference", str(ctx.exception))

    def test_prepare_launch_no_ensure_when_disabled(self) -> None:
        cfg = hostconfig.load_host_config()
        with mock.patch.object(inference, "ensure", side_effect=AssertionError("must not call ensure")):
            ep, launch = inference.prepare_launch("claude", None, ensure_endpoint=False, host=cfg)
        self.assertEqual(ep.name, "local-a")
        self.assertEqual(launch.runtime, "claude")

    def test_is_routed_aliases(self) -> None:
        for rt in ("claude", "codex", "opencode", "pi", "dsh", "claude-code", "deepseek", "deepseek-harness"):
            self.assertTrue(inference.is_routed(rt), f"expected {rt} to be routed")
        self.assertFalse(inference.is_routed("agy"))
        self.assertFalse(inference.is_routed("antigravity"))
        self.assertFalse(inference.is_routed("generic"))


class TestRunEntryRouting(unittest.TestCase):
    def setUp(self) -> None:
        self.home = _hr_setup_home(self)
        self.repo = _hr_make_repo(self)
        self.health_patcher = mock.patch.object(inference, "health", return_value=True)
        self.health_patcher.start()
        self.addCleanup(self.health_patcher.stop)

    def test_run_claude_dry_run_uses_default_without_flag(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(self.repo, ["claude", "--dry-run", "--adhoc", "--binary", "fake-claude"])
        self.assertEqual(rc, 0, err.getvalue())
        payload = json.loads(out.getvalue())
        self.assertEqual(payload["env"]["ANTHROPIC_BASE_URL"], "http://127.0.0.1:9")

    def test_run_claude_without_endpoint_exits_2(self) -> None:
        empty_home = hermetic.along_home(self)
        del empty_home
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch("alongkit.runner.base.subprocess.Popen", side_effect=AssertionError("must not spawn")), \
             mock.patch("alongkit.proc.run_capture", side_effect=AssertionError("must not run_capture")), \
             redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(self.repo, ["claude", "--dry-run", "--adhoc", "--binary", "fake-claude"])
        self.assertEqual(rc, 2)
        self.assertIn("set inference.default", err.getvalue())

    def test_run_dry_run_never_ensures(self) -> None:
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch.object(inference, "ensure", side_effect=AssertionError("must not call ensure")), \
             redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(self.repo, ["claude", "--dry-run", "--adhoc", "--binary", "fake-claude"])
        self.assertEqual(rc, 0, err.getvalue())

    def test_run_dsh_dry_run_redacts_key(self) -> None:
        textio.write_text(
            os.path.join(self.home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: dsh-sec",
                "  endpoints:",
                "    dsh-sec:",
                "      base_url: https://dsh.invalid",
                "      model: m-dsh",
                "      context: 32768",
                "      apis: [openai-chat]",
                '      api_key: "${DSH_KEY}"',
                "      health_check: false",
            ]) + "\n",
            newline="\n",
        )
        textio.write_text(os.path.join(self.home, ".env"), "DSH_KEY=sk-dsh-1\n", newline="\n")
        hostconfig.clear_cache()
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(self.repo, ["dsh", "--dry-run", "--adhoc", "--binary", "fake-dsh"])
        self.assertEqual(rc, 0, err.getvalue())
        raw = out.getvalue()
        self.assertIn("<redacted>", raw)
        self.assertNotIn("sk-dsh-1", raw)
        payload = json.loads(raw)
        self.assertEqual(payload["env"]["DEEPSEEK_BASE_URL"], "https://dsh.invalid/v1")
        self.assertEqual(payload["env"]["DEEPSEEK_MODEL"], "m-dsh")
        self.assertEqual(payload["env"]["DEEPSEEK_API_KEY"], "<redacted>")
        self.assertNotIn("--model", payload["command"])
        self.assertIn("--patch", payload["command"])
        self.assertLess(payload["command"].index("--patch"), payload["command"].index("--json"))
        self.assertIn("along-patch.yml", payload["home_files"])
        self.assertNotIn("sk-dsh-1", payload["home_files"]["along-patch.yml"])

    def test_run_dsh_refusal_exit_2(self) -> None:
        textio.write_text(
            os.path.join(self.home, "config.yaml"),
            "\n".join([
                "version: 1",
                "inference:",
                "  default: anth-only",
                "  endpoints:",
                "    anth-only:",
                "      base_url: http://127.0.0.1:9",
                "      model: m-anth",
                "      context: 8192",
                "      apis: [anthropic-messages]",
            ]) + "\n",
            newline="\n",
        )
        hostconfig.clear_cache()
        err = io.StringIO()
        with redirect_stderr(err):
            rc = handle_run_command(self.repo, ["dsh", "--dry-run", "--adhoc", "--binary", "fake-dsh"])
        self.assertEqual(rc, 2)
        self.assertIn("openai-chat", err.getvalue())

    def test_non_adhoc_dry_run_record_redacts_secrets(self) -> None:
        slug = "fixture-sample-task"
        run_id = "dry-sec-01"
        out = io.StringIO()
        err = io.StringIO()
        with mock.patch.object(inference, "ensure", side_effect=AssertionError("must not call ensure")), \
             redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(
                self.repo,
                [
                    "claude",
                    "--dry-run",
                    "--issue",
                    slug,
                    "--run-id",
                    run_id,
                    "--inference",
                    "cloud-b",
                    "--binary",
                    "fake-claude",
                ],
            )
        self.assertEqual(rc, 0, err.getvalue())
        raw_out = out.getvalue()
        self.assertNotIn(_HR_CLOUD_KEY, raw_out)
        self.assertIn("<redacted>", raw_out)
        payload = json.loads(raw_out)
        self.assertEqual(payload["env"]["ANTHROPIC_AUTH_TOKEN"], "<redacted>")

        disk_record = handoff.load_run_record(self.repo, slug, run_id)
        self.assertIsNotNone(disk_record)
        disk_text = json.dumps(disk_record)
        self.assertNotIn(_HR_CLOUD_KEY, disk_text)
        # Note: BaseRunner persists metadata only (no env dict) to the run record file on disk;
        # the secret-bearing env preview lives solely in dry_payload stdout and is masked there.
        self.assertNotIn("ANTHROPIC_AUTH_TOKEN", disk_text)


class TestPipelineRouting(unittest.TestCase):
    def setUp(self) -> None:
        self.home = _hr_setup_home(self)
        self.repo = _hr_make_repo(self)
        self.health_patcher = mock.patch.object(inference, "health", return_value=True)
        self.health_patcher.start()
        self.addCleanup(self.health_patcher.stop)

    def test_dry_run_stage_without_inference_resolves_default_and_never_ensures(self) -> None:
        spec = {
            "name": "routed-dry",
            "stages": [{"id": "s1", "kind": "agent", "runtime": "claude", "prompt": "hi"}],
        }
        with mock.patch.object(inference, "ensure", side_effect=AssertionError("must not call ensure")):
            orch = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo, dry_run=True)
            res = orch.run()
        self.assertEqual(res["status"], "dry-run")
        self.assertEqual(orch.execution_log[0]["record"]["env"]["ANTHROPIC_BASE_URL"], "http://127.0.0.1:9")

    def test_stage_without_endpoint_reported_before_side_effects(self) -> None:
        empty_home = hermetic.along_home(self)
        del empty_home
        spec = {
            "name": "missing-ep",
            "stages": [{"id": "s1", "kind": "agent", "runtime": "claude", "prompt": "hi"}],
        }
        orch = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo, dry_run=True)
        msg = orch._unsupported_stage_option()
        self.assertIsNotNone(msg)
        self.assertIn("set inference.default or set 'inference: <name>' on the stage", msg or "")

    def test_cloud_endpoint_launch_built_without_health_request(self) -> None:
        cfg = hostconfig.load_host_config()
        with mock.patch.object(inference, "health", side_effect=AssertionError("must not probe health")):
            ep, launch = inference.prepare_launch("claude", "cloud-b", ensure_endpoint=True, host=cfg)
        self.assertEqual(ep.name, "cloud-b")
        self.assertFalse(ep.health_check)
        self.assertEqual(launch.env["ANTHROPIC_BASE_URL"], "https://cloud.invalid")
        self.assertEqual(launch.secret_env["ANTHROPIC_AUTH_TOKEN"], _HR_CLOUD_KEY)
        self.assertNotIn(_HR_CLOUD_KEY, repr(launch))

    def test_agy_not_routed(self) -> None:
        empty_home = hermetic.along_home(self)
        del empty_home
        out = io.StringIO()
        err = io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            rc = handle_run_command(self.repo, ["agy", "--dry-run", "--issue", "fixture-sample-task", "--binary", "fake-agy"])
        self.assertEqual(rc, 0, err.getvalue())
        self.assertNotIn("inference.default", err.getvalue())
        payload = json.loads(out.getvalue())
        env = payload.get("env") or {}
        for var in ("ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "DEEPSEEK_BASE_URL", "OPENCODE_CONFIG_CONTENT"):
            self.assertNotIn(var, env)


class TestLoginScrub(unittest.TestCase):
    _HOST_POISON_ENV = {
        "ANTHROPIC_API_KEY": "sk-host-anthropic",
        "ANTHROPIC_AUTH_TOKEN": "tok-host-anthropic",
        "ANTHROPIC_BASE_URL": "https://host-anthropic.invalid",
        "CLAUDE_CODE_OAUTH_TOKEN": "oauth-host-claude",
        "CLAUDE_CONFIG_DIR": "/fake/claude-dir",
        "OPENAI_API_KEY": "sk-host-openai",
        "OPENAI_BASE_URL": "https://host-openai.invalid",
        "CODEX_HOME": "/fake/codex-home",
        "GEMINI_API_KEY": "sk-host-gemini",
        "GOOGLE_API_KEY": "sk-host-google",
        "OPENROUTER_API_KEY": "sk-host-openrouter",
        "DEEPSEEK_API_KEY": "sk-host-deepseek",
        "DEEPSEEK_BASE_URL": "https://host-deepseek.invalid",
        "DEEPSEEK_MODEL": "host-deepseek-model",
    }

    def setUp(self) -> None:
        self.home = _hr_setup_home(self)
        self.repo = _hr_make_repo(self)

    def _build_routed_env(self, runner_cls, launch: inference.Launch, *, env_overrides=None, runtime_home_env=None):
        runner = runner_cls(
            repo_root=self.repo,
            allow_adhoc=True,
            env_overrides=env_overrides,
            inference=launch,
        )
        if runtime_home_env:
            runner._runtime_home_env = dict(runtime_home_env)
        with mock.patch("alongkit.runner.base.envcfg.load_env_vars", return_value=dict(self._HOST_POISON_ENV)):
            return runner.build_env()

    def test_routed_env_drops_host_login_vars(self) -> None:
        launch = inference.Launch(
            env={"ANTHROPIC_BASE_URL": "http://127.0.0.1:9", "ANTHROPIC_API_KEY": ""},
            runtime="claude",
            endpoint_name="local-a",
        )
        env = self._build_routed_env(ClaudeCodeRunner, launch, env_overrides={"CLAUDE_CODE_OAUTH_TOKEN": "override-oauth"})
        self.assertEqual(env["ANTHROPIC_API_KEY"], "")
        self.assertEqual(env["ANTHROPIC_BASE_URL"], "http://127.0.0.1:9")
        for key in ("CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CONFIG_DIR", "OPENAI_API_KEY", "CODEX_HOME", "ANTHROPIC_AUTH_TOKEN"):
            self.assertNotIn(key, env)

    def test_scrub_codex(self) -> None:
        launch = inference.Launch(env={}, runtime="codex", endpoint_name="local-a")
        env = self._build_routed_env(CodexRunner, launch, env_overrides={"OPENAI_API_KEY": "override-openai", "CODEX_HOME": "/bad"})
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "CODEX_HOME"):
            self.assertNotIn(key, env)

    def test_scrub_opencode(self) -> None:
        launch = inference.Launch(env={"OPENCODE_CONFIG_CONTENT": "{}"}, runtime="opencode", endpoint_name="local-a")
        env = self._build_routed_env(OpenCodeRunner, launch, env_overrides={"OPENAI_BASE_URL": "https://bad.invalid"})
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL"):
            self.assertNotIn(key, env)

    def test_scrub_dsh(self) -> None:
        launch = inference.Launch(
            env={"DEEPSEEK_BASE_URL": "http://127.0.0.1:9/v1", "DEEPSEEK_MODEL": "m-local"},
            runtime="dsh",
            endpoint_name="local-a",
        )
        env = self._build_routed_env(DeepSeekHarnessRunner, launch, env_overrides={"DEEPSEEK_API_KEY": "override-dsh"})
        self.assertEqual(env["DEEPSEEK_BASE_URL"], "http://127.0.0.1:9/v1")
        self.assertEqual(env["DEEPSEEK_MODEL"], "m-local")
        self.assertNotIn("DEEPSEEK_API_KEY", env)

    def test_scrub_pi(self) -> None:
        isolated = hermetic.temp_dir(self, "pi-isolated")
        launch = inference.Launch(
            env={"ALONG_LOCAL_INFERENCE_KEY": "local-no-key"},
            args=("--provider", "along-local"),
            model="m-local",
            runtime="pi",
            endpoint_name="local-a",
            home_files={"models.json": "{}"},
            home_env="PI_CODING_AGENT_DIR",
        )
        env = self._build_routed_env(
            PiRunner,
            launch,
            env_overrides={
                "OPENAI_API_KEY": "override-openai",
                "GEMINI_API_KEY": "override-gemini",
                "OPENROUTER_API_KEY": "override-openrouter",
            },
            runtime_home_env={"PI_CODING_AGENT_DIR": isolated},
        )
        for key in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "GEMINI_API_KEY", "OPENROUTER_API_KEY"):
            self.assertNotIn(key, env)
        self.assertEqual(env["PI_CODING_AGENT_DIR"], isolated)

    def test_unrouted_runner_env_unchanged(self) -> None:
        runner = CodexRunner(repo_root=self.repo, allow_adhoc=True)
        with mock.patch("alongkit.runner.base.envcfg.load_env_vars", return_value=dict(self._HOST_POISON_ENV)):
            env = runner.build_env()
        self.assertEqual(env["OPENAI_API_KEY"], "sk-host-openai")
        self.assertEqual(env["CODEX_HOME"], "/fake/codex-home")

    def test_runtime_home_env_survives_scrub(self) -> None:
        isolated = hermetic.temp_dir(self, "codex-isolated")
        launch = inference.Launch(env={}, runtime="codex", endpoint_name="local-a")
        env = self._build_routed_env(
            CodexRunner,
            launch,
            env_overrides={"CODEX_HOME": "/caller-must-be-scrubbed"},
            runtime_home_env={"CODEX_HOME": isolated},
        )
        self.assertEqual(env["CODEX_HOME"], isolated)

    def test_base_url_flag_removed(self) -> None:
        err = io.StringIO()
        with redirect_stderr(err):
            rc = handle_run_command(self.repo, ["opencode", "--dry-run", "--base-url", "http://x"])
        self.assertEqual(rc, 2)
        self.assertIn("inference.endpoints", err.getvalue())

    def test_stage_base_url_removed(self) -> None:
        spec = {
            "name": "legacy-base-url",
            "stages": [{"id": "s1", "kind": "agent", "runtime": "opencode", "prompt": "hi", "base_url": "http://x"}],
        }
        orch = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=self.repo, dry_run=True)
        msg = orch._unsupported_stage_option()
        self.assertIsNotNone(msg)
        self.assertIn("was removed", msg or "")
        self.assertIn("inference: <name>", msg or "")


if __name__ == "__main__":
    unittest.main()
