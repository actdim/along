#!/usr/bin/env python3
"""Hermetic tests for repo-tracked tests/along-home/ configuration."""

from __future__ import annotations

import os
import re
import shutil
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
CONF_DIR = os.path.join(TESTS_DIR, "conformance")
for _p in (SCRIPTS_DIR, TESTS_DIR, CONF_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import acp_probe
import hermetic
from support import along_home, local_inference
from alongkit import bootstrap, envcfg, hostconfig, inference, proc, testenv, textio

SRC_TEST_HOME = os.path.join(REPO_ROOT, "tests", "along-home")


class TestRepoTestAlongHome(unittest.TestCase):
    """Validate tests/along-home/config.yaml and .env.example via temp copies."""

    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.addCleanup(hostconfig.clear_cache)
        self.tmp_home = hermetic.temp_dir(self, "along-home")
        self.cfg_src = os.path.join(SRC_TEST_HOME, "config.yaml")
        self.example_src = os.path.join(SRC_TEST_HOME, ".env.example")
        self.cfg_copy = os.path.join(self.tmp_home, "config.yaml")
        shutil.copy2(self.cfg_src, self.cfg_copy)

    def test_endpoints_load_with_defaults(self) -> None:
        eps = inference.load_endpoints(global_dir=self.tmp_home, environ={})
        self.assertEqual(
            set(eps.keys()),
            {"host-local", "docker-local", "container-local", "cloud-test"},
        )
        self.assertEqual(eps["host-local"].base_url, "http://127.0.0.1:8080")
        self.assertEqual(eps["docker-local"].base_url, "http://host.docker.internal:8080")
        self.assertEqual(eps["container-local"].base_url, "http://127.0.0.1:8080")
        self.assertEqual(eps["cloud-test"].base_url, "https://api.deepseek.com")
        for ep in eps.values():
            self.assertEqual(ep.context, 131072)
            self.assertIs(type(ep.context), int)

    def test_default_endpoint_switches_by_env(self) -> None:
        self.assertEqual(
            inference.resolve(global_dir=self.tmp_home, environ={}).name,
            "host-local",
        )
        self.assertEqual(
            inference.resolve(
                global_dir=self.tmp_home,
                environ={"ALONG_TEST_ENDPOINT": "docker-local"},
            ).name,
            "docker-local",
        )

    def test_url_override_by_env(self) -> None:
        eps = inference.load_endpoints(
            global_dir=self.tmp_home,
            environ={"ALONG_TEST_HOST_URL": "http://10.0.0.5:9000"},
        )
        self.assertEqual(eps["host-local"].base_url, "http://10.0.0.5:9000")

    def test_cloud_key_from_dotenv(self) -> None:
        dotenv_path = os.path.join(self.tmp_home, ".env")
        textio.write_text(dotenv_path, "ALONG_TEST_CLOUD_API_KEY=sk-test-123\n", newline="\n")
        env_map = envcfg.load_env_vars(repo_root=None, environ={}, global_dir=self.tmp_home)
        cloud = inference.resolve("cloud-test", global_dir=self.tmp_home, environ={})
        self.assertEqual(
            inference.resolve_endpoint_key(cloud, env_map),
            ("sk-test-123", "ALONG_TEST_CLOUD_API_KEY", True),
        )

    def test_final_syntax_no_migration(self) -> None:
        with open(self.cfg_copy, "rb") as fh:
            before = fh.read()
        raw_text = before.decode("utf-8")
        self.assertNotIn("${env:", raw_text)
        self.assertNotIn("api_key_env", raw_text)
        mig = hostconfig.migrate_legacy_json(global_dir=self.tmp_home, environ={})
        self.assertEqual(mig.status, "none")
        hostconfig.load_host_config(global_dir=self.tmp_home, environ={}, migrate=True)
        with open(self.cfg_copy, "rb") as fh:
            after = fh.read()
        self.assertEqual(after, before)

    def test_no_literal_secrets(self) -> None:
        ruamel = bootstrap.require("ruamel.yaml")
        yaml = ruamel.YAML(typ="safe")
        parsed = yaml.load(textio.read_text(self.cfg_copy, strict=True))
        self.assertEqual(hostconfig.check_secrets(parsed), [])

    def test_dotenv_ignored_example_tracked(self) -> None:
        res_env = proc.run_capture(
            ["git", "check-ignore", "-q", "tests/along-home/.env"],
            cwd=REPO_ROOT,
        )
        self.assertEqual(res_env.returncode, 0, "tests/along-home/.env must be ignored by git")
        res_example = proc.run_capture(
            ["git", "check-ignore", "-q", "tests/along-home/.env.example"],
            cwd=REPO_ROOT,
        )
        self.assertEqual(res_example.returncode, 1, "tests/along-home/.env.example must not be ignored")

    def test_example_lists_every_referenced_var(self) -> None:
        cfg_text = textio.read_text(self.cfg_src, strict=True)
        example_text = textio.read_text(self.example_src, strict=True)
        vars_in_cfg = sorted(set(re.findall(r"\$\{([A-Z0-9_]+)", cfg_text)))
        self.assertTrue(vars_in_cfg, "Expected Compose env references in config.yaml")
        for name in vars_in_cfg:
            self.assertRegex(
                example_text,
                rf"(?m)^{re.escape(name)}=",
                f".env.example missing variable '{name}'",
            )


class TestAlongHomeHelpers(unittest.TestCase):
    """Validate tests/support/along_home.py, local_inference, and acp_probe --along-home."""

    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.addCleanup(hostconfig.clear_cache)

    def test_use_test_along_home_copies_and_restores(self) -> None:
        fake_run_root = hermetic.temp_dir(self, "run-root")
        src_cfg = os.path.join(along_home.TEST_ALONG_HOME, "config.yaml")
        before_stat = os.stat(src_cfg)
        with open(src_cfg, "rb") as fh:
            before_bytes = fh.read()
        prev_home = os.environ.get("ALONG_HOME")

        with mock.patch.dict(os.environ, {testenv.RUN_ROOT_ENV: fake_run_root}, clear=False):
            with along_home.use_test_along_home() as active_home:
                self.assertEqual(os.environ["ALONG_HOME"], active_home)
                self.assertEqual(
                    os.path.commonpath([os.path.abspath(active_home), os.path.abspath(fake_run_root)]),
                    os.path.abspath(fake_run_root),
                )
                self.assertTrue(os.path.isfile(os.path.join(active_home, "config.yaml")))
            self.assertEqual(os.environ.get("ALONG_HOME"), prev_home)

        after_stat = os.stat(src_cfg)
        with open(src_cfg, "rb") as fh:
            after_bytes = fh.read()
        self.assertEqual(after_bytes, before_bytes)
        self.assertEqual(after_stat.st_mtime_ns, before_stat.st_mtime_ns)

    def test_source_dir_override(self) -> None:
        custom_src = hermetic.temp_dir(self, "custom-src")
        with mock.patch.dict(os.environ, {"ALONG_TEST_HOME_SRC": custom_src}, clear=False):
            self.assertEqual(along_home.source_dir(), custom_src)

    def test_docker_run_args_layout(self) -> None:
        src = hermetic.temp_dir(self, "docker-src")
        shutil.copy2(os.path.join(along_home.TEST_ALONG_HOME, "config.yaml"), os.path.join(src, "config.yaml"))
        ep = inference.Endpoint(
            name="docker-local",
            base_url="http://host.docker.internal:8080",
            model="local",
            context=131072,
            apis=("openai-chat", "openai-responses", "anthropic-messages"),
        )
        with mock.patch.dict(os.environ, {"ALONG_TEST_HOME_SRC": src}, clear=False):
            args_no_env = along_home.docker_run_args(ep)
            self.assertIn("--add-host=host.docker.internal:host-gateway", args_no_env)
            self.assertIn("ALONG_EXTRA_EGRESS=host.docker.internal:8080", args_no_env)
            self.assertIn("ALONG_TEST_ENDPOINT=docker-local", args_no_env)
            self.assertNotIn("--env-file", args_no_env)
            vol_vals = [args_no_env[i + 1] for i, a in enumerate(args_no_env) if a == "-v"]
            self.assertTrue(any(v.endswith(":/home/along/.along/config.yaml:ro") for v in vol_vals))
            self.assertFalse(any(".env" in v for v in vol_vals))

            dotenv_path = os.path.join(src, ".env")
            textio.write_text(dotenv_path, "ALONG_TEST_MODEL=smoke\n", newline="\n")
            args_with_env = along_home.docker_run_args(ep)
            self.assertIn("--env-file", args_with_env)
            env_idx = args_with_env.index("--env-file")
            self.assertEqual(os.path.abspath(args_with_env[env_idx + 1]), os.path.abspath(dotenv_path))
            vol_vals_with_env = [args_with_env[i + 1] for i, a in enumerate(args_with_env) if a == "-v"]
            self.assertFalse(any(".env" in v for v in vol_vals_with_env))

    def test_require_local_inference_skips_without_opt_in(self) -> None:
        env_patch = dict(os.environ)
        env_patch.pop("ALONG_LIVE_INFERENCE", None)
        with mock.patch.dict(os.environ, env_patch, clear=True), \
             mock.patch.object(along_home, "use_test_along_home") as mock_use:
            with self.assertRaises(unittest.SkipTest):
                local_inference.require_local_inference("claude")
            mock_use.assert_not_called()

    def test_acp_probe_along_home_flag(self) -> None:
        src = hermetic.temp_dir(self, "acp-src")
        ns = acp_probe._parse_args([
            "run", "--runtime", "claude", "--repo", ".", "--scenario", "handshake",
            "--along-home", src,
        ])
        self.assertEqual(str(ns.along_home), src)

    def test_acp_probe_run_probe_copies_along_home_and_cleans_up(self) -> None:
        src = hermetic.temp_dir(self, "acp-home-src")
        shutil.copy2(os.path.join(along_home.TEST_ALONG_HOME, "config.yaml"), os.path.join(src, "config.yaml"))
        probe_repo = hermetic.temp_dir(self, "acp-repo")
        os.makedirs(os.path.join(probe_repo, ".along", "ISSUES"), exist_ok=True)
        out_dir = hermetic.temp_dir(self, "acp-out")
        seen = {}

        class _FakeProbeClient:
            def __init__(self, cmd, cwd, logger, permission="allow", env=None):
                del cmd, cwd, logger, permission
                seen["env"] = dict(env or {})
                self.notifications = []
                self.permission_requests = []
                self.unhandled_requests = []

            def start(self):
                active = seen["env"].get("ALONG_HOME", "")
                seen["has_config"] = os.path.isfile(os.path.join(active, "config.yaml"))

            def close(self):
                return None

            def request(self, method, params=None, timeout=60):
                del method, params, timeout
                return {"agentInfo": {"name": "fake"}, "agentCapabilities": {}, "authMethods": []}

        with mock.patch.object(acp_probe, "AcpClient", _FakeProbeClient):
            summary = acp_probe.run_probe(
                "claude",
                acp_probe.Path(probe_repo),
                "handshake",
                out_dir=acp_probe.Path(out_dir),
                along_home=src,
            )
        self.assertEqual(summary["agent_info"]["name"], "fake")
        active_home = seen["env"]["ALONG_HOME"]
        self.assertNotEqual(os.path.abspath(active_home), os.path.abspath(src))
        self.assertTrue(seen["has_config"])
        self.assertFalse(os.path.exists(active_home))


if __name__ == "__main__":
    unittest.main()
