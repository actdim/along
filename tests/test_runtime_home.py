#!/usr/bin/env python3
"""tests/test_runtime_home.py - Hermetic unit tests for alongkit.runtime_home."""

from __future__ import annotations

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
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import inference, runtime_home, textio


def _rh_seed_fake_hook(along_home: str) -> str:
    hook_path = os.path.join(along_home, "bin", "along_hook.py")
    textio.write_text(hook_path, "#!/usr/bin/env python3\n", newline="\n")
    return hook_path


class TestRuntimeHome(unittest.TestCase):
    """Verify isolated CODEX_HOME helpers, lifecycle cleanup, and sandbox mode rules."""

    def setUp(self) -> None:
        self.along_home = hermetic.along_home(self)
        _rh_seed_fake_hook(self.along_home)
        self.repo = hermetic.make_repo_fixture(prefix="along-test-rh-", test=self)
        self.endpoint = inference.Endpoint(
            name="t",
            base_url="http://127.0.0.1:8080",
            model="m",
            context=4096,
            apis=("openai-responses",),
        )
        self.launch = inference.Launch(
            env={},
            secret_env={"T_KEY": "sk-secret"},
            secret_refs={"T_KEY": "T_KEY"},
        )

    def test_config_toml_uses_env_key_not_value(self) -> None:
        text = runtime_home.codex_config_toml(self.endpoint, self.launch)
        self.assertIn('model_provider = "along-local"', text)
        self.assertIn('env_key = "T_KEY"', text)
        self.assertIn('wire_api = "responses"', text)
        self.assertIn('base_url = "http://127.0.0.1:8080/v1"', text)
        self.assertNotIn("sk-secret", text)

        env_only_launch = inference.Launch(env={"LOCAL_PLACEHOLDER": "local-no-key"})
        env_only_text = runtime_home.codex_config_toml(self.endpoint, env_only_launch)
        self.assertIn('env_key = "LOCAL_PLACEHOLDER"', env_only_text)

        empty_launch = inference.Launch(env={})
        fallback_text = runtime_home.codex_config_toml(self.endpoint, empty_launch)
        self.assertIn(f'env_key = "{inference.DEFAULT_CODEX_KEY_ENV}"', fallback_text)

    def test_prepare_codex_home_writes_config_and_hooks(self) -> None:
        codex_home = hermetic.temp_dir(self, "codex-home")
        clean_env = dict(os.environ)
        clean_env.pop("ALONG_ENGINE_DIR", None)
        clean_env["ALONG_HOME"] = self.along_home
        with mock.patch.dict(os.environ, clean_env, clear=True):
            runtime_home.prepare_codex_home(
                codex_home,
                self.endpoint,
                self.launch,
                repo_root=self.repo,
            )

        config_path = os.path.join(codex_home, "config.toml")
        hooks_path = os.path.join(codex_home, "hooks.json")
        self.assertTrue(os.path.isfile(config_path))
        self.assertTrue(os.path.isfile(hooks_path))

        config_text = textio.read_text(config_path, strict=False)
        self.assertIn('env_key = "T_KEY"', config_text)
        self.assertNotIn("sk-secret", config_text)

        hooks_data = json.loads(textio.read_text(hooks_path, strict=False))
        hooks_block = hooks_data["hooks"]
        for event in ("PreToolUse", "Stop"):
            self.assertIn(event, hooks_block)
            entries = hooks_block[event]
            self.assertTrue(entries)
            commands = [
                h.get("command", "")
                for entry in entries
                for h in entry.get("hooks", [])
                if isinstance(h, dict)
            ]
            self.assertTrue(
                any("along_hook.py" in cmd for cmd in commands),
                f"{event} entries missing along_hook.py command: {commands}",
            )

    def test_temp_home_removed_on_exit_and_on_error(self) -> None:
        with runtime_home.temp_runtime_home("along-rh-ok-") as path_ok:
            self.assertTrue(os.path.isdir(path_ok))
            textio.write_text(os.path.join(path_ok, "marker.txt"), "ok\n", newline="\n")
        self.assertFalse(os.path.exists(path_ok))

        captured_err = ""
        with self.assertRaises(ValueError):
            with runtime_home.temp_runtime_home("along-rh-err-") as path_err:
                captured_err = path_err
                self.assertTrue(os.path.isdir(path_err))
                raise ValueError("boom")
        self.assertTrue(captured_err)
        self.assertFalse(os.path.exists(captured_err))

    def test_sandbox_mode_matrix(self) -> None:
        self.assertFalse(runtime_home.CODEX_ACP_HOOKS_TRUSTED)
        self.assertEqual(runtime_home.codex_sandbox_mode({}, transport="oneshot"), "workspace-write")
        self.assertEqual(runtime_home.codex_sandbox_mode({}, transport="acp"), "workspace-write")
        self.assertEqual(
            runtime_home.codex_sandbox_mode({"ALONG_CONTAINER": "1"}, transport="oneshot"),
            "danger-full-access",
        )
        self.assertEqual(
            runtime_home.codex_sandbox_mode({"ALONG_CONTAINER": "1"}, transport="acp"),
            "agent-full-access",
        )
        with self.assertRaises(ValueError):
            runtime_home.codex_sandbox_mode({}, transport="x")

    def test_hook_install_failure_raises(self) -> None:
        codex_home = hermetic.temp_dir(self, "codex-home-fail")
        with mock.patch(
            "alongkit.hooks.config.install_codex_hooks",
            return_value=("failed", "boom"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                runtime_home.prepare_codex_home(
                    codex_home,
                    self.endpoint,
                    self.launch,
                    repo_root=self.repo,
                )
        self.assertIn("boom", str(ctx.exception))

    def test_prepare_pi_home_writes_models_and_extension(self) -> None:
        pi_ep = inference.Endpoint(
            name="pi-local",
            base_url="http://127.0.0.1:8080",
            model="m-pi",
            context=8192,
            apis=("openai-chat",),
            api_key_ref="${PI_RH_KEY}",
        )
        pi_launch = inference.runtime_launch("pi", pi_ep, {"PI_RH_KEY": "sk-rh-pi-secret"})
        pi_home = hermetic.temp_dir(self, "pi-home")
        runtime_home.prepare_pi_home(pi_home, pi_launch, repo_root=self.repo)

        models_path = os.path.join(pi_home, "models.json")
        ext_path = os.path.join(pi_home, "extensions", "along-gates.ts")
        self.assertTrue(os.path.isfile(models_path))
        self.assertTrue(os.path.isfile(ext_path))
        models_txt = textio.read_text(models_path, strict=False)
        self.assertNotIn("sk-rh-pi-secret", models_txt)
        parsed = json.loads(models_txt)
        self.assertEqual(parsed["providers"]["along-local"]["apiKey"], "$PI_RH_KEY")
        self.assertEqual(parsed["providers"]["along-local"]["api"], "openai-completions")

    def test_prepare_pi_home_fails_closed(self) -> None:
        pi_ep = inference.Endpoint(
            name="pi-local",
            base_url="http://127.0.0.1:8080",
            model="m-pi",
            context=8192,
            apis=("openai-chat",),
        )
        pi_launch = inference.runtime_launch("pi", pi_ep, {})
        pi_home = hermetic.temp_dir(self, "pi-home-fail")
        with mock.patch(
            "alongkit.hooks.config.install_pi_hooks",
            return_value=("failed", "x"),
        ):
            with self.assertRaises(RuntimeError) as ctx:
                runtime_home.prepare_pi_home(pi_home, pi_launch, repo_root=self.repo)
        self.assertIn("Pi gate extension could not be installed", str(ctx.exception))
        self.assertIn("x", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
