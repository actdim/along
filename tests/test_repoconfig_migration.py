#!/usr/bin/env python3
"""Hermetic unit tests for repository config migration and CLI integration."""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import hostconfig, repoconfig, textio
from alongkit.commands import config as config_cmd


class TestRepoConfigMigration(unittest.TestCase):
    @staticmethod
    def _init_repo(path: str) -> None:
        os.makedirs(os.path.join(path, ".along"), exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.mkdtemp(prefix="along-repomig-")
        self.repo_dir = os.path.join(self._tmp, "repo")
        self.along_home = os.path.join(self._tmp, "along-home")
        os.makedirs(self.repo_dir, exist_ok=True)
        os.makedirs(self.along_home, exist_ok=True)
        self._init_repo(self.repo_dir)
        self._env_patch = mock.patch.dict(os.environ, {"ALONG_HOME": self.along_home}, clear=False)
        self._env_patch.start()
        self.fixed_now = datetime(2026, 12, 18, 12, 0, 0, tzinfo=timezone.utc)
        repoconfig.clear_cache()
        hostconfig.clear_cache()

    def tearDown(self) -> None:
        repoconfig.clear_cache()
        hostconfig.clear_cache()
        self._env_patch.stop()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_migrate_fresh_repo_noop(self) -> None:
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "noop")
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_migrate_released_json(self) -> None:
        legacy_json = os.path.join(self.repo_dir, ".along", "config.json")
        payload = {
            "commits": {"allow_ai_coauthor": True},
            "hooks": {"mode": "shadow", "record_transcript": True},
            "verify": {"tests": "affected", "scopes": {"docs": ["docs/**"]}},
            "budget": {"issues_md_bytes": 16384},
            "release": {"require_ci": True, "ci_workflow": "ci.yml"},
            "subproject": {"intentional": True},
        }
        textio.write_text(legacy_json, json.dumps(payload, indent=2), newline="\n")

        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertIsNone(res.backup_path)
        self.assertFalse(os.path.exists(legacy_json))
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", ".migration-backup")))

        yaml_text = textio.read_text(res.yaml_path or "", strict=True)
        self.assertIn("# .along/config.yaml - tracked repository settings for Along.", yaml_text)

        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.source, "yaml")
        self.assertTrue(cfg.commits["allow_ai_coauthor"])
        self.assertEqual(cfg.hooks["mode"], "shadow")
        self.assertTrue(cfg.hooks["record_transcript"])
        self.assertEqual(cfg.verify["tests"], "affected")
        self.assertEqual(cfg.verify["scopes"], {"docs": ["docs/**"]})
        self.assertEqual(cfg.budget["issues_md_bytes"], 16384)
        self.assertTrue(cfg.release["require_ci"])
        self.assertEqual(cfg.release["ci_workflow"], "ci.yml")
        self.assertTrue(cfg.subproject["intentional"])

    def test_migrate_flat_feedback_keys(self) -> None:
        legacy_json = os.path.join(self.repo_dir, ".along", "config.json")
        payload = {
            "telemetry_enabled": False,
            "auto_redact_secrets": True,
            "default_transport": "webhook",
            "transports": {
                "file": {"enabled": False},
                "webhook": {"enabled": True, "url": "https://example.com/hook"},
            },
        }
        textio.write_text(legacy_json, json.dumps(payload), newline="\n")
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertFalse(cfg.telemetry["enabled"])
        self.assertTrue(cfg.telemetry["auto_redact_secrets"])
        self.assertEqual(cfg.feedback["default_transport"], "webhook")
        self.assertEqual(cfg.feedback["transports"]["webhook"]["url"], "https://example.com/hook")

    def test_migrate_merge_order(self) -> None:
        textio.write_text(os.path.join(self.repo_dir, "along.json"), json.dumps({"runtime": "claude-code"}), newline="\n")
        textio.write_text(os.path.join(self.repo_dir, "along.yaml"), "runtime: opencode\nmodel: m1\n", newline="\n")
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"runtime": "codex", "effort": "high"}),
            newline="\n",
        )
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        for rel in ("along.json", "along.yaml", ".along/config.json"):
            self.assertFalse(os.path.exists(os.path.join(self.repo_dir, *rel.split("/"))))
        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.operational["runtime"], "codex")
        self.assertEqual(cfg.operational["model"], "m1")
        self.assertEqual(cfg.operational["effort"], "high")

    def test_migrate_both_present_stale_legacy(self) -> None:
        yaml_path = os.path.join(self.repo_dir, ".along", "config.yaml")
        original = "version: 1\nruntime: codex\n"
        textio.write_text(yaml_path, original, newline="\n")
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"runtime": "claude-code"}),
            newline="\n",
        )
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "stale-legacy")
        self.assertEqual(textio.read_text(yaml_path, strict=True), original)
        self.assertTrue(any(".along/config.json" in w for w in res.warnings))

    def test_migrate_rerun_noop(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"commits": {"allow_ai_coauthor": False}}),
            newline="\n",
        )
        res1 = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res1.status, "migrated")
        res2 = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res2.status, "noop")

    def test_migrate_literal_secret_to_along_env(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"transports": {"webhook": {"url": "https://example.com", "token": "lit"}}}),
            newline="\n",
        )
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertTrue(res.moved_env_vars)
        env_var = res.moved_env_vars[0]
        env_text = textio.read_text(os.path.join(self.repo_dir, ".along", ".env"), strict=True)
        self.assertIn(f"{env_var}=lit", env_text)

        yaml_text = textio.read_text(res.yaml_path or "", strict=True)
        self.assertIn(f"${{{env_var}}}", yaml_text)
        self.assertNotIn(": lit", yaml_text)

        chk = subprocess.run(["git", "check-ignore", ".along/.env"], cwd=self.repo_dir, capture_output=True)
        self.assertEqual(chk.returncode, 0)
        self.assertTrue(any(env_var in w and "Other clones" in w for w in res.warnings))

    def test_migrate_refuses_when_env_not_ignorable(self) -> None:
        textio.write_text(os.path.join(self.repo_dir, ".along", ".gitignore"), "!.env\n", newline="\n")
        legacy_json = os.path.join(self.repo_dir, ".along", "config.json")
        textio.write_text(
            legacy_json,
            json.dumps({"transports": {"webhook": {"token": "lit"}}}),
            newline="\n",
        )
        with self.assertRaises(repoconfig.RepoConfigError):
            repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertTrue(os.path.exists(legacy_json))
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", ".env")))
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_migrate_strips_forbidden_keys_with_warning(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({
                "runtime": "codex",
                "bot_token": "tok-123",
                "operators": [{"name": "Eve", "telegram_id": 1}],
                "write_roots": ["/tmp/bad"],
                "profile": "autonomous",
            }),
            newline="\n",
        )
        res = repoconfig.migrate_repo_config(self.repo_dir, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        warn_text = "\n".join(res.warnings)
        self.assertIn("bot_token", warn_text)
        self.assertIn("operators", warn_text)
        self.assertIn("write_roots", warn_text)
        self.assertIn("autonomous", warn_text)
        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.operational["runtime"], "codex")
        self.assertNotIn("bot_token", cfg.raw)
        self.assertNotIn("operators", cfg.raw)
        self.assertNotIn("write_roots", cfg.raw)
        self.assertIsNone(cfg.profile)

    def test_dry_run_writes_nothing(self) -> None:
        legacy_json = os.path.join(self.repo_dir, ".along", "config.json")
        textio.write_text(legacy_json, json.dumps({"runtime": "codex"}), newline="\n")
        res = repoconfig.migrate_repo_config(self.repo_dir, dry_run=True, now=self.fixed_now)
        self.assertEqual(res.status, "migrated")
        self.assertTrue(os.path.exists(legacy_json))
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_config_migrate_cli_scope_repo(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"runtime": "codex"}),
            newline="\n",
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = config_cmd.handle_config_command(self.repo_dir, ["migrate", "--scope", "repo", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["status"], "migrated")
        self.assertTrue(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_config_migrate_cli_default_scope_host_json_unchanged(self) -> None:
        host_json = os.path.join(self.along_home, "config.json")
        textio.write_text(host_json, json.dumps({"telemetry_enabled": False}), newline="\n")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = config_cmd.handle_config_command(self.repo_dir, ["migrate", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertEqual(
            set(payload.keys()),
            {"ok", "status", "yaml_path", "backup_path", "moved_env_vars", "legacy_keys", "warnings"},
        )
        self.assertEqual(payload["status"], "migrated")
        self.assertTrue(os.path.exists(os.path.join(self.along_home, "config.yaml")))

    def test_doctor_warns_root_dotenv_only_var(self) -> None:
        from alongkit.commands.doctor import _doctor_repo_config_checks

        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.yaml"),
            'version: 1\ntelemetry:\n  endpoint: "${ROOT_ONLY_ENDPOINT}"\n',
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.repo_dir, ".env"),
            "ROOT_ONLY_ENDPOINT=http://localhost:4318\n",
            newline="\n",
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            errs, warns = _doctor_repo_config_checks(self.repo_dir, 0, 0, fix=False)
        self.assertEqual(errs, 0)
        self.assertGreaterEqual(warns, 1)
        self.assertIn("ROOT_ONLY_ENDPOINT is defined only in", buf.getvalue())
        self.assertIn("move it to .along/.env", buf.getvalue())

    def test_doctor_fails_tracked_along_env(self) -> None:
        from alongkit.commands.doctor import _doctor_repo_config_checks

        env_path = os.path.join(self.repo_dir, ".along", ".env")
        textio.write_text(env_path, "SECRET_KEY=value\n", newline="\n")
        subprocess.run(["git", "add", "-f", ".along/.env"], cwd=self.repo_dir, check=True)
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            errs, _warns = _doctor_repo_config_checks(self.repo_dir, 0, 0, fix=False)
        self.assertGreaterEqual(errs, 1)
        self.assertIn(".along/.env", buf.getvalue())
        self.assertIn("tracked", buf.getvalue())

    def test_doctor_fix_migrates_legacy_repo_config(self) -> None:
        from alongkit.commands.doctor import _doctor_repo_config_checks

        legacy_json = os.path.join(self.repo_dir, ".along", "config.json")
        textio.write_text(legacy_json, json.dumps({"runtime": "codex"}), newline="\n")

        buf_plain = io.StringIO()
        with contextlib.redirect_stdout(buf_plain):
            errs_p, warns_p = _doctor_repo_config_checks(self.repo_dir, 0, 0, fix=False)
        self.assertEqual(errs_p, 0)
        self.assertGreaterEqual(warns_p, 1)
        self.assertTrue(os.path.exists(legacy_json))

        buf_fix = io.StringIO()
        with contextlib.redirect_stdout(buf_fix):
            errs_f, _warns_f = _doctor_repo_config_checks(self.repo_dir, 0, 0, fix=True)
        self.assertEqual(errs_f, 0)
        self.assertFalse(os.path.exists(legacy_json))
        self.assertTrue(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_along_init_scaffolds_config_yaml_and_ignores_env(self) -> None:
        import importlib.util
        from alongkit import migration

        init_path = os.path.join(SCRIPTS_DIR, "along_init.py")
        spec = importlib.util.spec_from_file_location("along_init_checkout", init_path)
        assert spec is not None and spec.loader is not None
        along_init = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(along_init)

        fresh = os.path.join(self._tmp, "fresh-repo")
        os.makedirs(fresh, exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=fresh, check=True)
        mig = migration.Migration(fresh, dry_run=False, state_dir=os.path.join(fresh, ".along"), backup=False)
        report = {"created": [], "updated": [], "untouched": [], "warnings": []}
        along_init.scaffold_state_dir(mig, fresh, report, nested=False)
        along_dir = os.path.join(fresh, ".along")
        self.assertTrue(
            os.path.isfile(os.path.join(along_dir, "config.yaml")),
            f"report={report} entries={os.listdir(along_dir) if os.path.isdir(along_dir) else None}",
        )
        self.assertFalse(os.path.exists(os.path.join(along_dir, "config.json")))
        chk = subprocess.run(["git", "check-ignore", "-q", ".along/.env"], cwd=fresh)
        self.assertEqual(chk.returncode, 0)


if __name__ == "__main__":
    unittest.main()
