#!/usr/bin/env python3
"""tests/test_hostconfig_migration.py - Hermetic tests for ~/.along/config.json -> config.yaml migration."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timezone
import io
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

from alongkit import bootstrap, envcfg, hostconfig, textio
from alongkit.commands.config import handle_config_command

bootstrap.ensure_deps()


class TestHostConfigMigration(unittest.TestCase):
    """Verify legacy ~/.along/config.json -> config.yaml migration, backup, and CLI."""

    def setUp(self) -> None:
        hostconfig.clear_cache()
        self.tmp_dir = tempfile.mkdtemp(prefix="along-hostmig-test-")
        self.along_home = os.path.join(self.tmp_dir, ".along")
        os.makedirs(self.along_home, exist_ok=True)
        self.env = {
            "HOME": self.tmp_dir,
            "USERPROFILE": self.tmp_dir,
            "ALONG_HOME": self.along_home,
        }
        self.fixed_now = datetime(2026, 12, 14, 21, 30, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        hostconfig.clear_cache()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_fresh_host_migration_is_none(self) -> None:
        res = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res.status, "none")
        self.assertIsNone(res.backup_path)
        self.assertFalse(os.path.exists(os.path.join(self.along_home, "config.yaml")))

    def test_released_default_json_migrates_with_exact_backup_and_is_idempotent(self) -> None:
        orig_bytes = (
            json.dumps(
                {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "version": "1.0",
                    "telemetry_enabled": True,
                    "auto_redact_secrets": True,
                    "default_transport": "file",
                    "transports": {
                        "file": {"enabled": True, "export_dir": "~/.along/diagnostics/export"},
                        "telegram": {"enabled": False, "bot_token": "", "chat_id": ""},
                        "webhook": {"enabled": False, "url": "", "headers": {"Content-Type": "application/json"}},
                    },
                },
                indent=2,
            )
            + "\n"
        ).encode("utf-8")
        json_path = os.path.join(self.along_home, "config.json")
        with open(json_path, "wb") as handle:
            handle.write(orig_bytes)

        res = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertEqual(res.moved_env_vars, ())
        self.assertEqual(res.legacy_keys, ())
        self.assertFalse(os.path.exists(json_path))
        self.assertTrue(os.path.isfile(res.yaml_path))
        self.assertTrue(os.path.isfile(res.backup_path))
        self.assertIn(".migration-backup", res.backup_path)
        self.assertIn("20261214T213000Z", res.backup_path)
        self.assertEqual(open(res.backup_path, "rb").read(), orig_bytes)

        cfg = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.raw["version"], 1)
        self.assertTrue(cfg.telemetry["enabled"])
        self.assertTrue(cfg.telemetry["auto_redact_secrets"])
        self.assertEqual(cfg.feedback["default_transport"], "file")
        self.assertIn("file", cfg.feedback["transports"])

        # Rerun is a no-op
        res2 = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res2.status, "none")

    def test_telegram_token_moved_to_dotenv_without_printing_secret(self) -> None:
        secret_tok = "987654321:TEST_SECRET_VALUE_XYZ"
        json_path = os.path.join(self.along_home, "config.json")
        textio.write_text(
            json_path,
            json.dumps({
                "telemetry_enabled": True,
                "default_transport": "telegram",
                "transports": {
                    "telegram": {
                        "enabled": True,
                        "bot_token": secret_tok,
                        "chat_id": "123456",
                    }
                },
            }) + "\n",
            newline="\n",
        )

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True):
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = handle_config_command(self.tmp_dir, ["migrate"])

        self.assertEqual(rc, 0)
        combined = out_buf.getvalue() + err_buf.getvalue()
        self.assertIn("TELEGRAM_BOT_TOKEN", combined)
        self.assertNotIn(secret_tok, combined)

        env_path = os.path.join(self.along_home, ".env")
        self.assertTrue(os.path.isfile(env_path))
        parsed_env = envcfg.parse_env_file(env_path)
        self.assertEqual(parsed_env.get("TELEGRAM_BOT_TOKEN"), secret_tok)

        yaml_text = textio.read_text(os.path.join(self.along_home, "config.yaml"), strict=True)
        self.assertIn('"${TELEGRAM_BOT_TOKEN}"', yaml_text)
        self.assertNotIn("${env:", yaml_text)
        self.assertNotIn(secret_tok, yaml_text)

        cfg = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertEqual(cfg.feedback["transports"]["telegram"]["bot_token"], secret_tok)
        self.assertEqual(cfg.feedback["transports"]["telegram"]["chat_id"], "123456")

    def test_existing_dotenv_variable_is_not_overwritten_and_warns(self) -> None:
        env_path = os.path.join(self.along_home, ".env")
        textio.write_text(env_path, "TELEGRAM_BOT_TOKEN=keep-existing-token\n", newline="\n")
        json_path = os.path.join(self.along_home, "config.json")
        textio.write_text(
            json_path,
            json.dumps({
                "transports": {
                    "telegram": {
                        "enabled": True,
                        "bot_token": "new-json-token-ignored",
                        "chat_id": "99",
                    }
                }
            }) + "\n",
            newline="\n",
        )

        res = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertEqual(res.moved_env_vars, ())
        self.assertTrue(any("already defined" in w for w in res.warnings))
        self.assertEqual(envcfg.parse_env_file(env_path)["TELEGRAM_BOT_TOKEN"], "keep-existing-token")
        self.assertNotIn("new-json-token-ignored", textio.read_text(env_path, strict=True))

    def test_runtime_roles_and_unknown_legacy_keys_mapped(self) -> None:
        json_path = os.path.join(self.along_home, "config.json")
        textio.write_text(
            json_path,
            json.dumps({
                "runtime": "codex",
                "model": "gpt-5",
                "roles": {"reviewer": {"runtime": "claude-code"}},
                "custom_plugin_flag": {"alpha": 1},
            }) + "\n",
            newline="\n",
        )

        res = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertEqual(res.legacy_keys, ("custom_plugin_flag",))
        self.assertTrue(any("custom_plugin_flag" in w for w in res.warnings))

        cfg = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertEqual(cfg.defaults["runtime"], "codex")
        self.assertEqual(cfg.defaults["model"], "gpt-5")
        self.assertEqual(cfg.defaults["roles"]["reviewer"]["runtime"], "claude-code")
        self.assertEqual(cfg.raw["legacy"]["custom_plugin_flag"], {"alpha": 1})

    def test_both_files_present_returns_stale_json_without_writing(self) -> None:
        yaml_path = os.path.join(self.along_home, "config.yaml")
        json_path = os.path.join(self.along_home, "config.json")
        yaml_orig = "version: 1\ndefaults:\n  runtime: opencode\n"
        json_orig = '{"runtime": "codex"}\n'
        textio.write_text(yaml_path, yaml_orig, newline="\n")
        textio.write_text(json_path, json_orig, newline="\n")

        res = hostconfig.migrate_legacy_json(environ=self.env, now=self.fixed_now)
        self.assertEqual(res.status, "stale-json")
        self.assertIsNone(res.backup_path)
        self.assertTrue(any("config.json" in w for w in res.warnings))
        self.assertEqual(textio.read_text(yaml_path, strict=True), yaml_orig)
        self.assertEqual(textio.read_text(json_path, strict=True), json_orig)

        cfg = hostconfig.load_host_config(environ=self.env, migrate=True)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.defaults["runtime"], "opencode")
        self.assertTrue(any("config.json" in w for w in cfg.warnings))

    def test_lazy_migration_on_load_host_config_and_cli_error_exit(self) -> None:
        json_path = os.path.join(self.along_home, "config.json")
        textio.write_text(json_path, "{broken json", newline="\n")
        with mock.patch.dict(os.environ, self.env, clear=True):
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = handle_config_command(self.tmp_dir, ["migrate"])
        self.assertEqual(rc, 1)

        textio.write_text(json_path, json.dumps({"runtime": "pi"}) + "\n", newline="\n")
        cfg = hostconfig.load_host_config(environ=self.env, migrate=True)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.defaults["runtime"], "pi")
        self.assertFalse(os.path.exists(json_path))

    def test_migration_rewrites_legacy_env_refs(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        original = "\n".join([
            "# Header comment stays",
            "version: 1",
            "service:",
            "  telegram:",
            '    # Token comment stays',
            '    bot_token: "${env:TELEGRAM_BOT_TOKEN:-}"',
            "inference:",
            "  default: local",
            "  endpoints:",
            "    local:",
            "      base_url: http://127.0.0.1:8080",
            "      model: local",
            "      context: 4096",
            "      apis: [openai-chat]",
            "      api_key_env: LLAMA_LOCAL_API_KEY",
        ]) + "\n"
        textio.write_text(cfg_path, original, newline="\n")

        hostconfig.load_host_config(global_dir=self.along_home, environ=self.env, migrate=True)
        after = textio.read_text(cfg_path, strict=True)
        self.assertIn("${TELEGRAM_BOT_TOKEN:-}", after)
        self.assertIn('api_key: "${LLAMA_LOCAL_API_KEY}"', after)
        self.assertNotIn("${env:", after)
        self.assertNotIn("api_key_env", after)
        self.assertIn("# Header comment stays", after)
        self.assertIn("# Token comment stays", after)

        backup_root = os.path.join(self.along_home, ".migration-backup")
        self.assertTrue(os.path.isdir(backup_root))
        found_backups = [
            os.path.join(root, name)
            for root, _dirs, files in os.walk(backup_root)
            for name in files
            if name == "config.yaml"
        ]
        self.assertEqual(len(found_backups), 1)
        self.assertEqual(textio.read_text(found_backups[0], strict=True), original)

    def test_migration_env_rewrite_idempotent(self) -> None:
        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "service:",
                "  telegram:",
                '    bot_token: "${env:TELEGRAM_BOT_TOKEN:-}"',
                "inference:",
                "  endpoints:",
                "    local:",
                "      base_url: http://127.0.0.1:8080",
                "      model: local",
                "      context: 4096",
                "      apis: [openai-chat]",
                "      api_key_env: LLAMA_LOCAL_API_KEY",
            ]) + "\n",
            newline="\n",
        )
        hostconfig.load_host_config(global_dir=self.along_home, environ=self.env, migrate=True)
        first_bytes = open(cfg_path, "rb").read()
        backup_root = os.path.join(self.along_home, ".migration-backup")
        backups_after_first = sorted(os.listdir(backup_root))

        hostconfig.load_host_config(global_dir=self.along_home, environ=self.env, migrate=True)
        second_bytes = open(cfg_path, "rb").read()
        backups_after_second = sorted(os.listdir(backup_root))
        self.assertEqual(first_bytes, second_bytes)
        self.assertEqual(backups_after_first, backups_after_second)

    def test_json_migration_writes_compose_refs(self) -> None:
        json_path = os.path.join(self.along_home, "config.json")
        secret_tok = "json-compose-secret-999"
        textio.write_text(
            json_path,
            json.dumps({
                "transports": {
                    "telegram": {
                        "enabled": True,
                        "bot_token": secret_tok,
                        "chat_id": "42",
                    }
                }
            }) + "\n",
            newline="\n",
        )
        hostconfig.migrate_legacy_json(global_dir=self.along_home, environ=self.env, now=self.fixed_now)
        yaml_text = textio.read_text(os.path.join(self.along_home, "config.yaml"), strict=True)
        env_text = textio.read_text(os.path.join(self.along_home, ".env"), strict=True)
        self.assertIn('"${TELEGRAM_BOT_TOKEN}"', yaml_text)
        self.assertNotIn("${env:", yaml_text)
        self.assertNotIn(secret_tok, yaml_text)
        self.assertIn(secret_tok, env_text)

    def test_doctor_reports_host_env_rewrite(self) -> None:
        from alongkit.commands.doctor import _doctor_host_config_checks

        cfg_path = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "service:",
                "  telegram:",
                '    bot_token: "${env:TELEGRAM_BOT_TOKEN:-}"',
                "inference:",
                "  endpoints:",
                "    local:",
                "      base_url: http://127.0.0.1:8080",
                "      model: local",
                "      context: 4096",
                "      apis: [openai-chat]",
                "      api_key_env: LLAMA_LOCAL_API_KEY",
            ]) + "\n",
            newline="\n",
        )
        out_buf = io.StringIO()
        with mock.patch.dict(os.environ, self.env, clear=True):
            with redirect_stdout(out_buf):
                errors, warnings = _doctor_host_config_checks(0, 0)
        output = out_buf.getvalue()
        self.assertEqual(errors, 0, output)
        self.assertEqual(warnings, 0, output)
        self.assertIn("[INFO]", output)
        self.assertIn("service.telegram.bot_token", output)
        self.assertIn("inference.endpoints.local.api_key_env", output)
        self.assertNotIn("[FAIL]", output)


if __name__ == "__main__":
    unittest.main()
