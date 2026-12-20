#!/usr/bin/env python3
"""tests/test_hostconfig.py - Hermetic unit tests for alongkit.hostconfig and host schema."""

from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap, hostconfig, textio

bootstrap.ensure_deps()


class TestHostConfig(unittest.TestCase):
    """Verify host config loading, ALONG_HOME resolution, secret guards, validation, and atomic edits."""

    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.tmp_dir = tempfile.mkdtemp(prefix="along-hostconfig-test-")
        self.along_home = os.path.join(self.tmp_dir, ".along")
        os.makedirs(self.along_home, exist_ok=True)
        self.env = {
            "HOME": self.tmp_dir,
            "USERPROFILE": self.tmp_dir,
            "ALONG_HOME": self.along_home,
        }

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_absent_config_returns_defaults(self) -> None:
        cfg = hostconfig.load_host_config(environ=self.env)
        self.assertEqual(cfg.source, "absent")
        self.assertEqual(cfg.path, os.path.join(self.along_home, "config.yaml"))
        self.assertTrue(cfg.telemetry["enabled"])
        self.assertTrue(cfg.telemetry["auto_redact_secrets"])
        self.assertEqual(cfg.feedback["default_transport"], "file")
        self.assertEqual(cfg.service["host"], "127.0.0.1")
        self.assertEqual(cfg.service["port"], 8787)
        self.assertEqual(cfg.context_roots, [])
        self.assertEqual(cfg.defaults, {})
        self.assertEqual(cfg.repos, {})
        self.assertEqual(cfg.inference, {})

    def test_empty_environ_without_home_returns_none_path_and_absent_source(self) -> None:
        self.assertIsNone(hostconfig.host_config_path(environ={}))
        cfg = hostconfig.load_host_config(environ={})
        self.assertIsNone(cfg.path)
        self.assertEqual(cfg.source, "absent")

    def test_along_home_overrides_home(self) -> None:
        custom_home = os.path.join(self.tmp_dir, "custom-along")
        os.makedirs(custom_home, exist_ok=True)
        textio.write_text(
            os.path.join(custom_home, "config.yaml"),
            "version: 1\nservice:\n  port: 9091\n",
            newline="\n",
        )
        env = {"HOME": self.tmp_dir, "USERPROFILE": self.tmp_dir, "ALONG_HOME": custom_home}
        self.assertEqual(hostconfig.host_config_path(environ=env), os.path.join(custom_home, "config.yaml"))
        cfg = hostconfig.load_host_config(environ=env)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.service["port"], 9091)

    def test_env_interpolation_from_dotenv_and_process_env_precedence(self) -> None:
        textio.write_text(
            os.path.join(self.along_home, ".env"),
            "TELEGRAM_BOT_TOKEN=dotenv-token\nALONG_SESSION_SECRET=dotenv-secret\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.along_home, "config.yaml"),
            "\n".join([
                "version: 1",
                "feedback:",
                "  transports:",
                "    telegram:",
                '      bot_token: "${TELEGRAM_BOT_TOKEN:-}"',
                "service:",
                '  cookie_secret: "${ALONG_SESSION_SECRET:-}"',
            ]) + "\n",
            newline="\n",
        )
        env = dict(self.env, TELEGRAM_BOT_TOKEN="process-token")
        cfg = hostconfig.load_host_config(environ=env)
        self.assertEqual(cfg.feedback["transports"]["telegram"]["bot_token"], "process-token")
        self.assertEqual(cfg.service["cookie_secret"], "dotenv-secret")

    def test_literal_secret_refused_with_dotted_key_path(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "feedback:",
                "  transports:",
                "    telegram:",
                '      bot_token: "12345:literal-secret"',
            ]) + "\n",
            newline="\n",
        )
        with self.assertRaises(hostconfig.HostConfigError) as ctx:
            hostconfig.load_host_config(environ=self.env)
        msg = str(ctx.exception)
        self.assertIn("feedback.transports.telegram.bot_token", msg)
        self.assertIn("${NAME}", msg)

    def test_api_key_literal_refused(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "inference:",
                "  endpoints:",
                "    local:",
                '      api_key: "sk-literal"',
            ]) + "\n",
            newline="\n",
        )
        with self.assertRaises(hostconfig.HostConfigError) as ctx:
            hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertIn("inference.endpoints.local.api_key", str(ctx.exception))

    def test_api_key_reference_accepted(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "inference:",
                "  endpoints:",
                "    local:",
                '      api_key: "${LLAMA_LOCAL_API_KEY}"',
            ]) + "\n",
            newline="\n",
        )
        cfg = hostconfig.load_host_config(environ=dict(self.env, LLAMA_LOCAL_API_KEY="real-val"))
        self.assertEqual(
            cfg.inference_raw["endpoints"]["local"]["api_key"],
            "${LLAMA_LOCAL_API_KEY}",
        )

    def test_escaped_literal_secret_refused(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "service:",
                "  telegram:",
                '    bot_token: "$${FAKE}"',
            ]) + "\n",
            newline="\n",
        )
        with self.assertRaises(hostconfig.HostConfigError) as ctx:
            hostconfig.load_host_config(environ=self.env)
        self.assertIn("service.telegram.bot_token", str(ctx.exception))

    def test_secret_suffix_env_key_no_longer_exempt(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "version: 1\nfoo_api_key_env: \"sk-x\"\n",
            newline="\n",
        )
        with self.assertRaises(hostconfig.HostConfigError) as ctx:
            hostconfig.load_host_config(environ=self.env)
        self.assertIn("foo_api_key_env", str(ctx.exception))

    def test_legacy_api_key_env_in_validation_message(self) -> None:
        raw = {
            "version": 1,
            "inference": {
                "endpoints": {
                    "local": {
                        "base_url": "http://127.0.0.1:8080",
                        "model": "local",
                        "context": 4096,
                        "apis": ["openai-chat"],
                        "api_key_env": "K",
                    }
                }
            },
        }
        errs = hostconfig.validate_host_config(raw)
        self.assertIn(
            'inference.endpoints.local.api_key_env was replaced by \'api_key: "${K}"\'.',
            errs,
        )

    def test_unknown_top_level_key_warns_and_survives(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "version: 1\nexperimental_flag: true\n",
            newline="\n",
        )
        cfg = hostconfig.load_host_config(environ=self.env)
        self.assertTrue(any("experimental_flag" in w for w in cfg.warnings))
        self.assertTrue(cfg.raw["experimental_flag"])

    def test_environment_section_allowed(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "environment:",
                "  name: prod-box",
                "  repo: https://github.com/actdim/along.git",
                "  branch: main",
                "  runtimes: [claude-code, opencode]",
                "  egress_allowlist: [api.example.com]",
                "  extra_hosts: [host.docker.internal:host-gateway]",
                "  image: actdim/along-autonomous:latest",
                "  gvisor: false",
            ]) + "\n",
            newline="\n",
        )
        cfg = hostconfig.load_host_config(environ=self.env)
        self.assertEqual(
            [w for w in cfg.warnings if "Unknown top-level key" in w],
            [],
        )
        self.assertEqual(cfg.raw["environment"]["name"], "prod-box")
        self.assertEqual(hostconfig.validate_host_config(cfg.raw), [])

        bad_errs = hostconfig.validate_host_config({"version": 1, "environment": {"gvisor": "yes"}})
        self.assertTrue(any("environment.gvisor" in e for e in bad_errs))

    def test_invalid_yaml_raises_with_path_and_line(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "version: 1\nservice:\n  port: [unclosed\n",
            newline="\n",
        )
        with self.assertRaises(hostconfig.HostConfigError) as ctx:
            hostconfig.load_host_config(environ=self.env)
        self.assertEqual(ctx.exception.path, cfg_path)
        self.assertIsNotNone(ctx.exception.line)
        self.assertIn(cfg_path, str(ctx.exception))

    def test_edit_host_config_preserves_comments_order_and_is_atomic(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        initial = "\n".join([
            "# User header comment",
            "version: 1",
            "telemetry:",
            "  enabled: true",
            "defaults:",
            "  # Keep this comment",
            "  model: qwen",
            "service:",
            "  port: 8787",
        ]) + "\n"
        textio.write_text(cfg_path, initial, newline="\n")

        def _mutate(doc) -> None:
            doc["defaults"]["runtime"] = "codex"

        written = hostconfig.edit_host_config(_mutate, environ=self.env)
        self.assertEqual(written, cfg_path)
        after = textio.read_text(cfg_path, strict=True)
        self.assertIn("# User header comment", after)
        self.assertIn("# Keep this comment", after)
        self.assertLess(after.index("telemetry:"), after.index("defaults:"))
        self.assertLess(after.index("defaults:"), after.index("service:"))
        self.assertEqual([f for f in os.listdir(self.along_home) if f.startswith(".along-tmp-")], [])

        # Seeding from example when absent also succeeds
        os.unlink(cfg_path)
        hostconfig.edit_host_config(lambda d: d["defaults"].__setitem__("effort", "high"), environ=self.env)
        seeded = textio.read_text(cfg_path, strict=True)
        self.assertIn("# ~/.along/config.yaml - host settings for Along.", seeded)
        self.assertIn("effort: high", seeded)

        # Literal secret introduced in edit_host_config is rejected without overwriting
        before_bad = textio.read_text(cfg_path, strict=True)
        with self.assertRaises(hostconfig.HostConfigError):
            hostconfig.edit_host_config(
                lambda d: d["service"].__setitem__("cookie_secret", "plaintext"),
                environ=self.env,
            )
        self.assertEqual(textio.read_text(cfg_path, strict=True), before_bad)

    def test_cache_invalidates_on_mtime_change(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(cfg_path, "version: 1\nservice:\n  port: 8787\n", newline="\n")
        with mock.patch.object(hostconfig, "_parse_yaml_cached", wraps=hostconfig._parse_yaml_cached) as spy:
            cfg1 = hostconfig.load_host_config(environ=self.env)
            cfg2 = hostconfig.load_host_config(environ=self.env)
            self.assertEqual(cfg1.service["port"], 8787)
            self.assertEqual(cfg2.service["port"], 8787)
            self.assertEqual(spy.call_count, 2)
            info_before = hostconfig._parse_yaml_cached.cache_info()
            self.assertEqual(info_before.misses, 1)
            self.assertEqual(info_before.hits, 1)

            textio.write_text(cfg_path, "version: 1\nservice:\n  port: 8788\n", newline="\n")
            st = os.stat(cfg_path)
            os.utime(cfg_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
            cfg3 = hostconfig.load_host_config(environ=self.env)
            self.assertEqual(cfg3.service["port"], 8788)
            self.assertEqual(hostconfig._parse_yaml_cached.cache_info().misses, 2)

    def test_schema_and_validator_cover_same_top_level_keys(self) -> None:
        schema_path = os.path.join(REPO_ROOT, "config", "along-host-config.schema.json")
        schema = json.loads(textio.read_text(schema_path, strict=True))
        schema_keys = set(schema["properties"].keys())
        self.assertEqual(schema_keys, set(hostconfig.VALIDATED_TOP_LEVEL_KEYS))

        example_path = os.path.join(REPO_ROOT, "config", "along-host-config.example.yaml")
        self.assertEqual(
            textio.read_text(example_path, strict=True).replace("\r\n", "\n"),
            hostconfig.EXAMPLE_TEMPLATE,
        )

        # Valid default payload produces zero validation errors
        self.assertEqual(hostconfig.validate_host_config(hostconfig.DEFAULTS), [])
        # Invalid port and context_roots produce errors
        bad = {
            "version": 2,
            "service": {"port": 99999},
            "context_roots": [{"workspace": ""}],
            "repos": "not-a-dict",
        }
        errs = hostconfig.validate_host_config(bad)
        self.assertTrue(any("version" in e for e in errs))
        self.assertTrue(any("service.port" in e for e in errs))
        self.assertTrue(any("context_roots[0].workspace" in e for e in errs))
        self.assertTrue(any("repos" in e for e in errs))


class TestHostContainmentValidation(unittest.TestCase):
    def test_valid_containment_and_per_repo_containment(self):
        raw = {
            "version": 1,
            "containment": {"read_roots": ["~/shared", "/opt/specs"]},
            "repos": {
                "/work/repo_a": {
                    "containment": {
                        "read_roots": ["/opt/extra"],
                        "write_roots": ["/opt/tools"],
                        "inherit_host": False,
                    }
                }
            },
        }
        self.assertEqual(hostconfig.validate_host_config(raw), [])

    def test_rejects_global_write_roots_and_relative_paths(self):
        raw = {
            "version": 1,
            "containment": {
                "read_roots": ["../relative"],
                "write_roots": ["/opt/tools"],
            },
            "repos": {
                "/work/repo_a": {
                    "containment": {
                        "write_roots": ["relative/dir"],
                        "inherit_host": "no",
                    }
                }
            },
        }
        errs = hostconfig.validate_host_config(raw)
        joined = "\n".join(errs)
        self.assertIn("containment.read_roots[0]", joined)
        self.assertIn("containment.write_roots is not allowed globally", joined)
        self.assertIn("repos./work/repo_a.containment.write_roots[0]", joined)
        self.assertIn("repos./work/repo_a.containment.inherit_host", joined)


class TestHostInferenceValidation(unittest.TestCase):
    def test_valid_inference_config_accepted(self) -> None:
        raw = {
            "version": 1,
            "inference": {
                "default": "local",
                "endpoints": {
                    "local": {
                        "base_url": "http://127.0.0.1:8080",
                        "model": "local",
                        "context": 131072,
                        "apis": ["openai-chat", "openai-responses", "anthropic-messages"],
                        "api_key": "${LLAMA_LOCAL_API_KEY}",
                        "health_path": "/health",
                        "ensure": ["ensure-tool", "qwen35-9b"],
                        "ensure_timeout": 300,
                    }
                },
            },
        }
        self.assertEqual(hostconfig.validate_host_config(raw), [])

    def test_invalid_inference_fields_rejected(self) -> None:
        raw = {
            "version": 1,
            "inference": {
                "default": "missing-ep",
                "endpoints": {
                    "Bad Name": {"base_url": "ftp://localhost", "model": "", "context": 0, "apis": []},
                    "good-ep": {
                        "base_url": "http://127.0.0.1:8080",
                        "model": "m",
                        "context": -5,
                        "apis": ["bogus-api"],
                        "health_path": "health",
                        "ensure": "not-a-list.ps1",
                        "ensure_timeout": 0,
                    },
                },
            },
        }
        errs = "\n".join(hostconfig.validate_host_config(raw))
        self.assertIn("inference.endpoints key 'Bad Name'", errs)
        self.assertIn("inference.default 'missing-ep'", errs)
        self.assertIn("inference.endpoints.good-ep.context", errs)
        self.assertIn("inference.endpoints.good-ep.apis[0]", errs)
        self.assertIn("inference.endpoints.good-ep.health_path", errs)
        self.assertIn("inference.endpoints.good-ep.ensure", errs)
        self.assertIn("inference.endpoints.good-ep.ensure_timeout", errs)

    def test_health_check_must_be_bool(self) -> None:
        raw = {
            "version": 1,
            "inference": {
                "endpoints": {
                    "cloud": {
                        "base_url": "https://cloud.invalid",
                        "model": "m",
                        "context": 8192,
                        "apis": ["openai-chat"],
                        "health_check": "false",
                    }
                }
            },
        }
        errs = "\n".join(hostconfig.validate_host_config(raw))
        self.assertIn("inference.endpoints.cloud.health_check must be a boolean.", errs)

    def test_health_check_false_with_ensure_is_error(self) -> None:
        raw = {
            "version": 1,
            "inference": {
                "endpoints": {
                    "cloud": {
                        "base_url": "https://cloud.invalid",
                        "model": "m",
                        "context": 8192,
                        "apis": ["openai-chat"],
                        "health_check": False,
                        "ensure": ["start-server"],
                    }
                }
            },
        }
        errs = "\n".join(hostconfig.validate_host_config(raw))
        self.assertIn("inference.endpoints.cloud.health_check: false cannot be combined with ensure.", errs)


if __name__ == "__main__":
    unittest.main()
