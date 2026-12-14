#!/usr/bin/env python3
"""tests/test_config_cli.py - Hermetic unit tests for along config CLI and doctor runtime checks."""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import hostconfig, proc, textio
from alongkit.commands.config import handle_config_command
from alongkit.commands.doctor import _doctor_runtime_checks

ALONG_EXEC = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "scripts",
    "along_exec.py",
)


class TestAlongConfigCli(unittest.TestCase):
    """Verify along config show|set|unset, scopes, validation, shadowing, and doctor checks."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-config-cli-")
        self.host_dir = tempfile.mkdtemp(prefix="along-test-config-host-")
        self.along_home = os.path.join(self.host_dir, ".along")
        os.makedirs(self.along_home, exist_ok=True)
        self.env = {
            **os.environ,
            "HOME": self.host_dir,
            "USERPROFILE": self.host_dir,
            "ALONG_HOME": self.along_home,
        }
        self.env.pop("ALONG_PIPELINE_RUNTIME", None)
        self.env.pop("ALONG_PIPELINE_MODEL", None)
        self.env.pop("ALONG_PIPELINE_EFFORT", None)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)
        shutil.rmtree(self.host_dir, ignore_errors=True)

    def _run_cli(self, *args: str) -> proc.Result:
        return proc.run_capture(
            [sys.executable, ALONG_EXEC, *args],
            cwd=self.repo,
            env=self.env,
            timeout=30,
        )

    def test_show_json_unset_when_unconfigured(self) -> None:
        res = self._run_cli("config", "show", "--json")
        self.assertEqual(res.returncode, 0, res.stderr)
        payload = json.loads(res.stdout)
        self.assertIsNone(payload["runtime"])
        self.assertIsNone(payload["model"])
        self.assertIsNone(payload["effort"])
        self.assertEqual(payload["provenance"]["runtime"], "unset")
        self.assertEqual(payload["provenance"]["model"], "unset")
        self.assertEqual(payload["provenance"]["effort"], "unset")

    def test_set_and_unset_repo_preserves_comments_and_unknown_keys(self) -> None:
        cfg_yaml = os.path.join(self.repo, ".along", "config.yaml")
        textio.write_text(
            cfg_yaml,
            "\n".join([
                "# Top comment must survive",
                "custom_section:",
                "  keep_me: true",
                "concurrency: 2  # inline comment",
            ]) + "\n",
            newline="\n",
        )

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value="/usr/bin/claude"):
            out_buf = io.StringIO()
            err_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = handle_config_command(
                    self.repo,
                    ["set", "--runtime", "claude-code", "--model", "claude-sonnet-4", "--effort", "high", "--json"],
                )
            self.assertEqual(rc, 0, err_buf.getvalue())
            data = json.loads(out_buf.getvalue())
            self.assertEqual(data["scope"], "repo")
            self.assertEqual(data["effective"]["runtime"], "claude-code")
            self.assertEqual(data["effective"]["provenance"]["runtime"], "repo:.along/config.yaml")

        written = textio.read_text(cfg_yaml, strict=False)
        self.assertIn("# Top comment must survive", written)
        self.assertIn("keep_me: true", written)
        self.assertIn("# inline comment", written)

        # Role-specific set & unset
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value="/usr/bin/opencode"):
            rc_role = handle_config_command(
                self.repo,
                ["set", "--role", "implementer", "--runtime", "opencode", "--model", "deepseek-v3"],
            )
            self.assertEqual(rc_role, 0)

            show_out = io.StringIO()
            with redirect_stdout(show_out):
                rc_show = handle_config_command(self.repo, ["show", "--role", "implementer", "--json"])
            self.assertEqual(rc_show, 0)
            show_payload = json.loads(show_out.getvalue())
            self.assertEqual(show_payload["runtime"], "opencode")
            self.assertEqual(show_payload["model"], "deepseek-v3")
            self.assertEqual(show_payload["effort"], "high")

            rc_unset = handle_config_command(
                self.repo,
                ["unset", "--role", "implementer", "--runtime", "--model"],
            )
            self.assertEqual(rc_unset, 0)

        written_after = textio.read_text(cfg_yaml, strict=False)
        self.assertIn("# Top comment must survive", written_after)
        self.assertIn("keep_me: true", written_after)

    def test_set_and_unset_host_scope_writes_config_yaml_only(self) -> None:
        svc_yaml = os.path.join(self.along_home, "service.yaml")
        svc_original = "cookie_secret: keep-untouched\n"
        textio.write_text(svc_yaml, svc_original, newline="\n")

        host_yaml = os.path.join(self.along_home, "config.yaml")
        textio.write_text(
            host_yaml,
            "# Host header comment\nversion: 1\ndefaults: {}\n",
            newline="\n",
        )

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            err_buf = io.StringIO()
            out_buf = io.StringIO()
            with redirect_stdout(out_buf), redirect_stderr(err_buf):
                rc = handle_config_command(
                    self.repo,
                    ["set", "--scope", "host", "--runtime", "codex", "--effort", "medium"],
                )
            self.assertEqual(rc, 0)
            # Missing binary warns, does not error
            self.assertIn("was not found on PATH", err_buf.getvalue())

        self.assertTrue(os.path.isfile(host_yaml))
        written = textio.read_text(host_yaml, strict=True)
        self.assertIn("# Host header comment", written)
        loaded = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertEqual(loaded.defaults["runtime"], "codex")
        self.assertEqual(loaded.defaults["effort"], "medium")
        self.assertEqual(textio.read_text(svc_yaml, strict=False), svc_original)

        with mock.patch.dict(os.environ, self.env, clear=True):
            rc_unset = handle_config_command(self.repo, ["unset", "--scope", "host", "--runtime"])
        self.assertEqual(rc_unset, 0)
        loaded2 = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertNotIn("runtime", loaded2.defaults)
        self.assertEqual(loaded2.defaults["effort"], "medium")

        with mock.patch.dict(os.environ, self.env, clear=True):
            rc_role = handle_config_command(
                self.repo,
                ["set", "--scope", "host", "--role", "reviewer", "--runtime", "claude-code"],
            )
        self.assertEqual(rc_role, 0)
        loaded3 = hostconfig.load_host_config(environ=self.env, migrate=False)
        self.assertEqual(loaded3.defaults["roles"]["reviewer"]["runtime"], "claude-code")

    def test_refuses_security_keys_profile_and_invalid_values(self) -> None:
        cases = [
            ["config", "set", "--scope", "repo", "cookie_secret"],
            ["config", "set", "--scope", "repo", "--cookie_secret", "abc"],
            ["config", "set", "--scope", "repo", "operators"],
            ["config", "set", "--scope", "repo", "profile"],
            ["config", "set", "--scope", "repo", "--profile", "autonomous"],
            ["config", "set", "--runtime", "unknown-runner"],
            ["config", "set", "--effort", "turbo"],
            ["config", "set", "--role", "hacker", "--runtime", "codex"],
            ["config", "set"],
        ]
        for argv in cases:
            with self.subTest(argv=argv):
                res = self._run_cli(*argv)
                self.assertEqual(res.returncode, 2, f"argv={argv} stdout={res.stdout} stderr={res.stderr}")

    def test_shadowing_warnings_on_set_and_show(self) -> None:
        # Higher-ranked .along/config.yml shadows .along/config.yaml
        yml_path = os.path.join(self.repo, ".along", "config.yml")
        textio.write_text(yml_path, "runtime: pi\n", newline="\n")

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value="/usr/bin/bin"):
            err_set = io.StringIO()
            out_set = io.StringIO()
            with redirect_stdout(out_set), redirect_stderr(err_set):
                rc = handle_config_command(self.repo, ["set", "--runtime", "codex"])
            self.assertEqual(rc, 0)
            self.assertIn("shadowed by repo:.along/config.yml", err_set.getvalue())

            err_show = io.StringIO()
            out_show = io.StringIO()
            with redirect_stdout(out_show), redirect_stderr(err_show):
                rc2 = handle_config_command(self.repo, ["show", "--json"])
            self.assertEqual(rc2, 0)
            self.assertIn("Multiple repository config files set 'runtime'", err_show.getvalue())
            payload = json.loads(out_show.getvalue())
            self.assertEqual(payload["runtime"], "pi")
            self.assertEqual(payload["provenance"]["runtime"], "repo:.along/config.yml")

    def test_doctor_execution_runtime_block(self) -> None:
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            buf = io.StringIO()
            with redirect_stdout(buf):
                errs, warns = _doctor_runtime_checks(self.repo, 0, 0)
            out = buf.getvalue()
            self.assertEqual(errs, 0)
            self.assertGreaterEqual(warns, 1)
            self.assertIn("Execution runtime", out)
            self.assertIn("along config set --runtime", out)

        textio.write_text(os.path.join(self.repo, ".along", "config.yaml"), "runtime: codex\nmodel: o3\n")
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value="/usr/bin/codex"):
            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                errs2, _warns2 = _doctor_runtime_checks(self.repo, 0, 0)
            out2 = buf2.getvalue()
            self.assertEqual(errs2, 0)
            self.assertIn("[OK] Execution runtime: codex (source: repo:.along/config.yaml", out2)
            self.assertIn("o3 (source: repo:.along/config.yaml)", out2)

    def test_doctor_host_config_diagnostics(self) -> None:
        hostconfig.clear_cache()
        host_yaml = os.path.join(self.along_home, "config.yaml")
        stale_json = os.path.join(self.along_home, "config.json")
        leftover_svc = os.path.join(self.along_home, "service.yaml")

        # 1. Valid config.yaml + stale config.json + leftover service.yaml + unknown key + legacy block
        textio.write_text(
            host_yaml,
            "\n".join([
                "version: 1",
                "mystery_top_key: 1",
                "legacy:",
                "  old_flag: true",
            ]) + "\n",
            newline="\n",
        )
        textio.write_text(stale_json, '{"runtime": "codex"}\n', newline="\n")
        textio.write_text(leftover_svc, "port: 9999\n", newline="\n")

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            buf = io.StringIO()
            with redirect_stdout(buf):
                errs, warns = _doctor_runtime_checks(self.repo, 0, 0)
        out = buf.getvalue()
        self.assertEqual(errs, 0)
        self.assertGreaterEqual(warns, 4)
        self.assertIn("[OK] Host config:", out)
        self.assertIn("service.yaml", out)
        self.assertIn("config.json", out)
        self.assertIn("mystery_top_key", out)
        self.assertIn("old_flag", out)

        # 2. Literal secret and schema error -> [FAIL] without leaking secret value
        os.unlink(stale_json)
        os.unlink(leftover_svc)
        secret_val = "sk-doctor-literal-secret-never-print"
        textio.write_text(
            host_yaml,
            f"version: 1\nservice:\n  cookie_secret: '{secret_val}'\n",
            newline="\n",
        )
        hostconfig.clear_cache()
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            buf_bad = io.StringIO()
            with redirect_stdout(buf_bad):
                errs_bad, _warns_bad = _doctor_runtime_checks(self.repo, 0, 0)
        out_bad = buf_bad.getvalue()
        self.assertGreaterEqual(errs_bad, 1)
        self.assertIn("[FAIL]", out_bad)
        self.assertIn("service.cookie_secret", out_bad)
        self.assertNotIn(secret_val, out_bad)

        # 3. Schema validation error (port out of range) -> [FAIL]
        textio.write_text(host_yaml, "version: 1\nservice:\n  port: 70000\n", newline="\n")
        hostconfig.clear_cache()
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            buf_port = io.StringIO()
            with redirect_stdout(buf_port):
                errs_port, _warns_port = _doctor_runtime_checks(self.repo, 0, 0)
        self.assertGreaterEqual(errs_port, 1)
        self.assertIn("service.port", buf_port.getvalue())


if __name__ == "__main__":
    unittest.main()
