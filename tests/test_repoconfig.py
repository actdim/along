#!/usr/bin/env python3
"""Hermetic unit tests for `alongkit.repoconfig` and `alongkit.yamlcfg`."""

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
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import envcfg, repoconfig, textio, yamlcfg


class TestRepoConfig(unittest.TestCase):
    @staticmethod
    def _init_repo(path: str) -> None:
        os.makedirs(os.path.join(path, ".along"), exist_ok=True)
        subprocess.run(["git", "init", "-q"], cwd=path, check=True)
        subprocess.run(["git", "config", "user.name", "Test"], cwd=path, check=True)
        subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)

    def setUp(self) -> None:
        self._tmp = tempfile.mkdtemp(prefix="along-repocfg-")
        self.repo_dir = os.path.join(self._tmp, "repo")
        self.along_home = os.path.join(self._tmp, "along-home")
        os.makedirs(self.repo_dir, exist_ok=True)
        os.makedirs(self.along_home, exist_ok=True)
        self._init_repo(self.repo_dir)
        self._env_patch = mock.patch.dict(os.environ, {"ALONG_HOME": self.along_home}, clear=False)
        self._env_patch.start()
        repoconfig.clear_cache()

    def tearDown(self) -> None:
        repoconfig.clear_cache()
        self._env_patch.stop()
        shutil.rmtree(self._tmp, ignore_errors=True)

    def test_absent_config_fast_path(self) -> None:
        with mock.patch.object(yamlcfg, "_yaml_imported", False):
            cfg = repoconfig.load_repo_config(self.repo_dir)
            self.assertEqual(cfg.source, "absent")
            self.assertEqual(cfg.warnings, ())
            self.assertEqual(cfg.security_violations, ())
            self.assertFalse(yamlcfg._yaml_imported)

    def test_reads_yaml_sections(self) -> None:
        cfg_path = os.path.join(self.repo_dir, ".along", "config.yaml")
        textio.write_text(
            cfg_path,
            "\n".join([
                "version: 1",
                "runtime: codex",
                "profile: light",
                "hooks:",
                "  mode: shadow",
                "verify:",
                "  tests: none",
                "subproject:",
                "  intentional: true",
                "commits:",
                "  allow_ai_coauthor: true",
            ]) + "\n",
            newline="\n",
        )
        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.operational["runtime"], "codex")
        self.assertEqual(cfg.profile, "light")
        self.assertEqual(cfg.hooks["mode"], "shadow")
        self.assertEqual(cfg.verify["tests"], "none")
        self.assertTrue(cfg.subproject["intentional"])
        self.assertTrue(cfg.commits["allow_ai_coauthor"])
        self.assertEqual(cfg.security_violations, ())

    def test_unmigrated_legacy_json_read_in_memory(self) -> None:
        legacy_path = os.path.join(self.repo_dir, ".along", "config.json")
        legacy_payload = {
            "hooks": {"mode": "shadow"},
            "verify": {"tests": "none"},
            "commits": {"allow_ai_coauthor": True},
        }
        textio.write_text(legacy_path, json.dumps(legacy_payload), newline="\n")
        before = sorted(os.listdir(os.path.join(self.repo_dir, ".along")))

        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.source, "legacy-unmigrated")
        self.assertEqual(cfg.hooks["mode"], "shadow")
        self.assertEqual(cfg.verify["tests"], "none")
        self.assertTrue(cfg.commits["allow_ai_coauthor"])
        self.assertTrue(cfg.warnings)
        self.assertTrue(cfg.warnings[0].startswith("Legacy repo config '.along/config.json' is deprecated"))
        self.assertEqual(sorted(os.listdir(os.path.join(self.repo_dir, ".along"))), before)
        self.assertFalse(os.path.exists(os.path.join(self.repo_dir, ".along", "config.yaml")))

    def test_stale_legacy_alongside_yaml_warns(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.yaml"),
            "version: 1\nhooks:\n  mode: enforce\n",
            newline="\n",
        )
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.json"),
            json.dumps({"hooks": {"mode": "shadow"}}),
            newline="\n",
        )
        cfg = repoconfig.load_repo_config(self.repo_dir)
        self.assertEqual(cfg.source, "yaml")
        self.assertEqual(cfg.hooks["mode"], "enforce")
        self.assertTrue(any(".along/config.json" in w for w in cfg.warnings))

    def test_forbidden_security_keys_refused(self) -> None:
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.yaml"),
            "\n".join([
                "version: 1",
                "bot_token: '${TG_TOK}'",
                "operators:",
                "  - name: Eve",
                "    telegram_id: 12345",
                "write_roots:",
                "  - /tmp/outside",
                "profile: autonomous",
            ]) + "\n",
            newline="\n",
        )
        cfg = repoconfig.load_repo_config(self.repo_dir)
        joined = "\n".join(cfg.security_violations)
        self.assertIn("bot_token", joined)
        self.assertIn("operators", joined)
        self.assertIn("write_roots", joined)
        self.assertIn("autonomous", joined)
        self.assertNotIn("bot_token", cfg.raw)
        self.assertNotIn("operators", cfg.raw)
        self.assertNotIn("write_roots", cfg.raw)
        self.assertIsNone(cfg.profile)

    def test_literal_secret_refused_reference_accepted(self) -> None:
        cfg_path = os.path.join(self.repo_dir, ".along", "config.yaml")
        textio.write_text(
            cfg_path,
            "version: 1\ntelemetry:\n  openobserve:\n    auth: abc\n",
            newline="\n",
        )
        cfg_bad = repoconfig.load_repo_config(self.repo_dir)
        self.assertTrue(any("telemetry.openobserve.auth" in v for v in cfg_bad.security_violations))
        self.assertNotIn("auth", cfg_bad.telemetry.get("openobserve") or {})

        textio.write_text(os.path.join(self.repo_dir, ".along", ".env"), "OO_AUTH=secret-from-env\n", newline="\n")
        textio.write_text(
            cfg_path,
            'version: 1\ntelemetry:\n  openobserve:\n    auth: "${OO_AUTH}"\n',
            newline="\n",
        )
        st = os.stat(cfg_path)
        os.utime(cfg_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000_000))
        cfg_ok = repoconfig.load_repo_config(self.repo_dir, environ={})
        self.assertEqual(cfg_ok.security_violations, ())
        self.assertEqual(cfg_ok.telemetry["openobserve"]["auth"], "secret-from-env")

    def test_variable_precedence(self) -> None:
        textio.write_text(os.path.join(self.repo_dir, ".env"), "SHARED=root\nROOT_ONLY=should-not-leak\n", newline="\n")
        textio.write_text(os.path.join(self.along_home, ".env"), "SHARED=host\nHOST_ONLY=from-host\n", newline="\n")
        textio.write_text(os.path.join(self.repo_dir, ".along", ".env"), "SHARED=repo\n", newline="\n")

        with mock.patch.dict(os.environ, {"SHARED": "process"}, clear=False):
            env_all = envcfg.load_env_vars(repo_root=self.repo_dir)
            self.assertEqual(env_all["SHARED"], "process")
            self.assertEqual(env_all["HOST_ONLY"], "from-host")
            self.assertNotIn("ROOT_ONLY", env_all)

        env_clean = {k: v for k, v in os.environ.items() if k != "SHARED"}
        with mock.patch.dict(os.environ, env_clean, clear=True):
            env_no_proc = envcfg.load_env_vars(repo_root=self.repo_dir)
            self.assertEqual(env_no_proc["SHARED"], "repo")
            self.assertNotIn("ROOT_ONLY", env_no_proc)

            os.unlink(os.path.join(self.repo_dir, ".along", ".env"))
            env_host_only = envcfg.load_env_vars(repo_root=self.repo_dir)
            self.assertEqual(env_host_only["SHARED"], "host")
            self.assertNotIn("ROOT_ONLY", env_host_only)

    def test_webdev_services_env_preserved(self) -> None:
        textio.write_text(os.path.join(self.repo_dir, ".along", ".env"), "Y=resolved-val\n", newline="\n")
        textio.write_text(
            os.path.join(self.repo_dir, ".along", "config.yaml"),
            "\n".join([
                "version: 1",
                "webdev:",
                "  services:",
                "    api:",
                "      port: 3000",
                '      cwd: "${Y}"',
                "      env:",
                '        X: "${Y}"',
            ]) + "\n",
            newline="\n",
        )
        cfg = repoconfig.load_repo_config(self.repo_dir, environ={})
        self.assertEqual(cfg.security_violations, ())
        self.assertEqual(cfg.webdev["services"]["api"]["cwd"], "resolved-val")
        self.assertEqual(cfg.webdev["services"]["api"]["env"]["X"], "${Y}")

    def test_validate_repo_config_schema(self) -> None:
        schema_path = os.path.join(REPO_ROOT, "config", "along-repo-config.schema.json")
        schema = json.loads(textio.read_text(schema_path, strict=True))
        self.assertEqual(set(schema["properties"].keys()), set(repoconfig.VALIDATED_TOP_LEVEL_KEYS))

        example_path = os.path.join(REPO_ROOT, "config", "along-repo-config.example.yaml")
        self.assertEqual(
            textio.read_text(example_path, strict=True).replace("\r\n", "\n"),
            repoconfig.EXAMPLE_TEMPLATE,
        )

        ruamel_yaml = yamlcfg._require_yaml()
        parsed_example = ruamel_yaml.YAML(typ="rt").load(repoconfig.EXAMPLE_TEMPLATE)
        self.assertEqual(repoconfig.validate_repo_config(yamlcfg.to_plain(parsed_example)), [])

        errs = repoconfig.validate_repo_config({"version": 1, "bogus_key": True})
        self.assertEqual(len(errs), 1)
        self.assertIn("bogus_key", errs[0])

    def test_edit_repo_config_preserves_comments(self) -> None:
        cfg_path = os.path.join(self.repo_dir, ".along", "config.yaml")
        textio.write_text(cfg_path, repoconfig.EXAMPLE_TEMPLATE, newline="\n")

        repoconfig.edit_repo_config(self.repo_dir, lambda doc: doc.__setitem__("runtime", "codex"))
        updated = textio.read_text(cfg_path, strict=True)
        self.assertIn("# .along/config.yaml - tracked repository settings for Along.", updated)
        self.assertIn("runtime: codex", updated)
        self.assertEqual(repoconfig.load_repo_config(self.repo_dir).operational["runtime"], "codex")


if __name__ == "__main__":
    unittest.main()
