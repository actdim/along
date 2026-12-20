#!/usr/bin/env python3
"""
tests/test_runtime_registry.py - Tests for the single data-driven runtime registry (REQ-8).
"""

from __future__ import annotations

import io
import os
import sys
import unittest
from contextlib import redirect_stderr
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import inference, orchestration_profiles, orchestrator, runtime_home, service_config
from alongkit.commands.config import handle_config_command
from alongkit.runner import RUNNER_MAP, OpenCodeRunner, registry
import hermetic


EXPECTED_ONESHOT_NAMES = (
    "claude",
    "claude-code",
    "codex",
    "deepseek",
    "deepseek-harness",
    "dsh",
    "opencode",
    "pi",
    "generic",
)


class TestRuntimeRegistry(unittest.TestCase):
    def test_derived_lists_match_previous_values(self) -> None:
        self.assertEqual(tuple(RUNNER_MAP.keys()), EXPECTED_ONESHOT_NAMES)
        self.assertEqual(orchestrator.ORCHESTRATOR_RUNTIMES, EXPECTED_ONESHOT_NAMES)
        self.assertEqual(orchestration_profiles.VALID_RUNTIMES, EXPECTED_ONESHOT_NAMES)
        self.assertEqual(
            service_config._get_runner_class("agy"),
            service_config._get_runner_class("antigravity"),
        )

    def test_aliases_resolve_to_one_spec(self) -> None:
        self.assertIs(registry.get_spec("claude"), registry.get_spec("claude-code"))
        self.assertIs(registry.get_spec("deepseek"), registry.get_spec("dsh"))
        self.assertIs(registry.get_spec("deepseek-harness"), registry.get_spec("dsh"))
        self.assertIs(registry.get_spec("antigravity"), registry.get_spec("agy"))
        self.assertIsNone(registry.get_spec("no-such-runtime"))

    def test_inference_api_not_copied(self) -> None:
        spec = registry.get_spec("opencode")
        self.assertIsNotNone(spec)
        with mock.patch.dict(inference.RUNTIME_API_MAP, {"opencode": "custom-test-wire"}):
            self.assertEqual(spec.inference_api, "custom-test-wire")

    def test_config_set_runtime_validates_against_registry(self) -> None:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-reg-cfg-")
        self.addCleanup(hermetic.rmtree, repo_root)
        along_home = hermetic.along_home(self)
        with mock.patch.dict(os.environ, {"ALONG_HOME": along_home}, clear=False):
            rc_bad = handle_config_command(repo_root, ["set", "--runtime", "not-real"])
            self.assertEqual(rc_bad, 2)
            rc_ok = handle_config_command(repo_root, ["set", "--runtime", "opencode"])
            self.assertEqual(rc_ok, 0)

    def test_transport_precedence(self) -> None:
        # default -> repo -> stage/role -> cli
        self.assertEqual(registry.select_transport("opencode"), "acp")
        self.assertEqual(
            registry.select_transport("opencode", repo_cfg={"runtimes": {"opencode": {"transport": "oneshot"}}}),
            "oneshot",
        )
        self.assertEqual(
            registry.select_transport(
                "opencode",
                repo_cfg={"runtimes": {"opencode": {"transport": "oneshot"}}},
                stage={"transport": "acp"},
            ),
            "acp",
        )
        self.assertEqual(
            registry.select_transport(
                "opencode",
                repo_cfg={"runtimes": {"opencode": {"transport": "acp"}}},
                role_cfg={"transport": "acp"},
                cli="oneshot",
            ),
            "oneshot",
        )

    def test_bad_transport_value_rejected(self) -> None:
        with self.assertRaises(ValueError) as ctx:
            registry.select_transport("opencode", cli="invalid")
        self.assertEqual(str(ctx.exception), "transport must be acp or oneshot")

    def test_acp_preflight_failure_falls_back_with_warning(self) -> None:
        repo_root = hermetic.make_repo_fixture(prefix="along-test-acp-fb-")
        self.addCleanup(hermetic.rmtree, repo_root)
        spec = {
            "name": "fb-test",
            "stages": [{"id": "s1", "runtime": "opencode", "prompt": "hi"}],
        }
        fake_ep = inference.Endpoint(
            name="local", base_url="http://127.0.0.1:18080", model="m", context=4096, apis=("openai-chat",),
        )
        fake_launch = inference.Launch(
            env={}, secret_env={}, secret_refs={}, args=(), model="m", runtime="opencode", endpoint_name="local",
        )
        err_buf = io.StringIO()
        with mock.patch("alongkit.inference.resolve", return_value=fake_ep), \
             mock.patch("alongkit.inference.prepare_launch", return_value=(fake_ep, fake_launch)), \
             mock.patch("alongkit.runner.registry.shutil.which", return_value="opencode"), \
             mock.patch("alongkit.runner.registry._probe_binary_version", return_value="2.3.1"), \
             redirect_stderr(err_buf):
            orch = orchestrator.PipelineOrchestrator(pipeline=spec, repo_root=repo_root, dry_run=True)
            runner = orch._instantiate_stage_runner(orch.config["stages"][0], repo_root)
            self.assertIsInstance(runner, OpenCodeRunner)
            self.assertIn("2.3.1", getattr(runner, "transport_fallback", ""))
            res = orch.run()
        self.assertIn("ACP unavailable for opencode", err_buf.getvalue())
        self.assertEqual(res["stages"][0]["transport_fallback"], getattr(runner, "transport_fallback"))

    def test_agy_on_linux_is_blocked(self) -> None:
        spec = registry.get_spec("agy")
        self.assertIsNotNone(spec)
        with mock.patch("alongkit.runner.registry.sys.platform", "linux"):
            reason = registry.preflight_acp(spec)
        self.assertEqual(reason, "agy acp is BLOCKED on this OS (Windows host only)")

    def test_codex_defaults_to_oneshot_without_trusted_hooks(self) -> None:
        with mock.patch.object(runtime_home, "CODEX_ACP_HOOKS_TRUSTED", False):
            self.assertEqual(registry.select_transport("codex"), "oneshot")
            reason = registry.preflight_acp(registry.get_spec("codex"))
            self.assertIsNotNone(reason)
        with mock.patch.object(runtime_home, "CODEX_ACP_HOOKS_TRUSTED", True):
            self.assertEqual(registry.select_transport("codex"), "acp")

    def test_oneshot_still_selectable_per_runtime(self) -> None:
        for rt in ("opencode", "claude", "codex", "antigravity", "pi", "dsh", "generic"):
            self.assertEqual(registry.select_transport(rt, cli="oneshot"), "oneshot")


if __name__ == "__main__":
    unittest.main()
