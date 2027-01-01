#!/usr/bin/env python3
"""
tests/test_doctor_runtimes.py - Hermetic tests for runtime CLI inventory and doctor sub-mode.

Covers [debt--external-runtime-inspection-gaps] REQ-1 and REQ-3 without reading the real
home directory, real npm/pnpm caches, or real PATH runtime binaries.
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import stat
import sys
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _p in (SCRIPTS_DIR, TESTS_DIR):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from alongkit import bootstrap
bootstrap.ensure_deps()

import hermetic
from alongkit import runtime, runtime_inventory, textio
from alongkit.commands.doctor import handle_doctor_command


def _dr_write_json(path: str, payload: dict) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    textio.write_text(path, json.dumps(payload, indent=2) + "\n")


def _dr_write_fake_cli(directory: str, name: str, output_text: str) -> str:
    os.makedirs(directory, exist_ok=True)
    if os.name == "nt":
        path = os.path.join(directory, f"{name}.cmd")
        textio.write_text(path, f"@echo off\r\necho {output_text}\r\n")
        return path
    path = os.path.join(directory, name)
    textio.write_text(path, f"#!/bin/sh\necho \"{output_text}\"\n")
    mode = os.stat(path).st_mode
    os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


class DoctorRuntimesTests(unittest.TestCase):
    def setUp(self):
        self.base = hermetic.temp_dir(self, "doctor-runtimes")
        self.repo = os.path.join(self.base, "repo")
        self.home = os.path.join(self.base, "home")
        self.bin_dir = os.path.join(self.base, "bin")
        self.pnpm_home = os.path.join(self.base, "pnpm")
        self.local_appdata = os.path.join(self.home, "AppData", "Local")
        self.appdata = os.path.join(self.home, "AppData", "Roaming")
        self.along_home = hermetic.along_home(self)
        for d in (self.repo, self.home, self.bin_dir, self.pnpm_home, self.local_appdata, self.appdata):
            os.makedirs(d, exist_ok=True)
        os.makedirs(os.path.join(self.repo, ".along"), exist_ok=True)
        env_patch = mock.patch.dict(
            os.environ,
            {
                "ALONG_HOME": self.along_home,
                "HOME": self.home,
                "USERPROFILE": self.home,
                "LOCALAPPDATA": self.local_appdata,
                "APPDATA": self.appdata,
                "PNPM_HOME": self.pnpm_home,
                "PATH": os.pathsep.join([self.bin_dir, self.pnpm_home]),
                "npm_config_cache": "",
                "npm_config_store_dir": "",
            },
        )
        env_patch.start()
        self.addCleanup(env_patch.stop)

    def test_probe_cli_reports_version(self):
        _dr_write_fake_cli(self.bin_dir, "claude", "1.2.3 (Claude Code)")
        info = runtime_inventory.probe_cli("claude")
        self.assertTrue(info["found"])
        self.assertEqual(info["version"], "1.2.3")
        self.assertIn("1.2.3", info["raw"])

    def test_opencode_deprecated_variant_hint(self):
        _dr_write_fake_cli(self.pnpm_home, "opencode", f"opencode {runtime.OPENCODE_MIN_VERSION}")
        _dr_write_json(
            os.path.join(self.pnpm_home, "global", "5", "node_modules", "opencode-ai", "package.json"),
            {"name": "opencode-ai", "version": runtime.OPENCODE_MIN_VERSION},
        )
        info = runtime_inventory.probe_cli("opencode")
        self.assertTrue(info["found"])
        self.assertEqual(info["package"], "opencode-ai")
        self.assertTrue(
            any("deprecated package 'opencode-ai'" in hint for hint in info["hints"]),
            info["hints"],
        )

    def test_opencode_deprecated_variant_hint_pnpm_12_layout(self):
        """[task--pnpm-12-support] shims in PNPM_HOME/bin, one folder per global install."""
        pnpm_bin = os.path.join(self.pnpm_home, "bin")
        _dr_write_fake_cli(pnpm_bin, "opencode", f"opencode {runtime.OPENCODE_MIN_VERSION}")
        _dr_write_json(
            os.path.join(self.pnpm_home, "global", "v11", "8aa0-18f6552337155338-0",
                         "node_modules", "opencode-ai", "package.json"),
            {"name": "opencode-ai", "version": runtime.OPENCODE_MIN_VERSION},
        )
        with mock.patch.dict(os.environ, {"PATH": pnpm_bin}):
            info = runtime_inventory.probe_cli("opencode")
        self.assertTrue(info["found"])
        self.assertEqual(info["package"], "opencode-ai")
        self.assertTrue(
            any("deprecated package 'opencode-ai'" in hint for hint in info["hints"]),
            info["hints"],
        )

    def test_opencode_below_min_version_warns(self):
        _dr_write_fake_cli(self.bin_dir, "opencode", "2.0.0")
        info = runtime_inventory.probe_cli("opencode")
        self.assertTrue(info["found"])
        self.assertEqual(info["version"], "2.0.0")
        self.assertTrue(
            any("below the supported minimum" in hint for hint in info["hints"]),
            info["hints"],
        )

    def test_cached_codex_acp_reported(self):
        pkg_dir = os.path.join(
            self.local_appdata,
            "npm-cache",
            "_npx",
            "abc",
            "node_modules",
            "@agentclientprotocol",
            "codex-acp",
        )
        _dr_write_json(
            os.path.join(pkg_dir, "package.json"),
            {"name": "@agentclientprotocol/codex-acp", "version": "0.9.1"},
        )
        info = runtime_inventory.cached_codex_acp(os.environ, self.home)
        self.assertIsNotNone(info)
        self.assertEqual(info["version"], "0.9.1")
        self.assertTrue(os.path.isdir(info["dir"]))

    def test_missing_cli_is_info_not_error(self):
        info = runtime_inventory.probe_cli("pi")
        self.assertFalse(info["found"])
        self.assertIsNone(info["version"])
        self.assertEqual(info["hints"], [])

    def test_doctor_runtimes_json(self):
        _dr_write_fake_cli(self.bin_dir, "claude", "1.2.3 (Claude Code)")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = handle_doctor_command(self.repo, ["runtimes", "--json"])
        self.assertEqual(rc, 0)
        payload = json.loads(buf.getvalue())
        self.assertIn("runtimes", payload)
        self.assertIn("codex_acp", payload)
        for entry in payload["runtimes"]:
            self.assertIn("runtime", entry)
            self.assertIn("found", entry)
            self.assertIn("version", entry)

    def test_doctor_runtimes_text(self):
        _dr_write_fake_cli(self.bin_dir, "claude", "1.2.3 (Claude Code)")
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = handle_doctor_command(self.repo, ["runtimes"])
        self.assertEqual(rc, 0)
        out = buf.getvalue()
        self.assertIn("--- Runtime CLIs ---", out)
        lines = [ln for ln in out.splitlines() if ln.strip()]
        for rt in runtime_inventory.RUNTIME_CLIS:
            matching = [ln for ln in lines if f" {rt}:" in ln]
            self.assertEqual(len(matching), 1, f"expected one line for {rt} in:\n{out}")

    def test_opencode_runner_still_parses_semver(self):
        from alongkit.runner.opencode import _parse_semver

        self.assertEqual(_parse_semver("opencode 2.3.2"), (2, 3, 2))


if __name__ == "__main__":
    unittest.main()
