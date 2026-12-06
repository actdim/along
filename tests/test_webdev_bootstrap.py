#!/usr/bin/env python3
"""tests/test_webdev_bootstrap.py - Hermetic tests for CfT resolution, unpack, and process teardown."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "scripts")))

from alongkit import bootstrap
from alongkit.webdev import browser, cft
import along_webdev


class TestCftResolution(unittest.TestCase):
    """Hermetic unit tests for CfT version, platform, and path resolution."""

    def test_detect_platform_mapping(self):
        with mock.patch("sys.platform", "win32"):
            self.assertEqual(cft.detect_platform(), "win64")
        with mock.patch("sys.platform", "linux"):
            self.assertEqual(cft.detect_platform(), "linux64")
        with mock.patch("sys.platform", "darwin"), mock.patch("platform.machine", return_value="arm64"):
            self.assertEqual(cft.detect_platform(), "mac-arm64")
        with mock.patch("sys.platform", "darwin"), mock.patch("platform.machine", return_value="x86_64"):
            self.assertEqual(cft.detect_platform(), "mac-x64")

    def test_binary_relative_paths(self):
        self.assertIn("chrome.exe", cft.binary_relative_path("win64"))
        self.assertEqual(cft.binary_relative_path("linux64"), os.path.join("chrome-linux64", "chrome"))
        self.assertIn("Google Chrome for Testing", cft.binary_relative_path("mac-arm64"))

    def test_cache_dir_env_override(self):
        with tempfile.TemporaryDirectory() as tmp_dir:
            with mock.patch.dict(os.environ, {"ALONG_CFT_CACHE_DIR": tmp_dir}):
                self.assertEqual(cft.cft_cache_dir("131.0"), os.path.abspath(tmp_dir))


class TestCftDownloadAndUnpack(unittest.TestCase):
    """Hermetic download and unpacking via file:// URL."""

    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.cache_dir = os.path.join(self.temp_dir, "cache")
        self.archive_dir = os.path.join(self.temp_dir, "archive")
        os.makedirs(self.archive_dir, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_unpack_synthetic_cft_archive(self):
        plat = "win64" if sys.platform == "win32" else "linux64"
        rel_bin = cft.binary_relative_path(plat)
        zip_path = os.path.join(self.archive_dir, "fake_cft.zip")

        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr(rel_bin, b"#!/bin/sh\necho fake chrome\n")

        file_url = f"file:///{os.path.abspath(zip_path).replace(os.sep, '/')}"

        with mock.patch.dict(os.environ, {"ALONG_CFT_CACHE_DIR": self.cache_dir}):
            binary = cft.download_cft(
                version="999.0",
                platform_name=plat,
                destination_dir=self.cache_dir,
                quiet=True,
                url_override=file_url,
            )

            self.assertTrue(os.path.isfile(binary))
            st = cft.status(version="999.0", platform_name=plat)
            self.assertTrue(st["cached"])
            self.assertTrue(st["available"])
            self.assertEqual(os.path.abspath(st["path"]), os.path.abspath(binary))


class TestBrowserProcessTeardown(unittest.TestCase):
    """Hermetic test verifying browser launcher teardown and profile purge."""

    def test_browser_process_close_purges_temp_profile(self):
        temp_profile = tempfile.mkdtemp(prefix="along-test-profile-")
        port_file = os.path.join(temp_profile, "DevToolsActivePort")
        with open(port_file, "w", encoding="utf-8") as handle:
            handle.write("9222\n/devtools/browser/fake-id\n")

        state = {"rc": None}
        fake_popen = mock.MagicMock()
        fake_popen.pid = 54321
        fake_popen.poll.side_effect = lambda: state["rc"]

        def _fake_kill(p, grace=5.0):
            state["rc"] = -15

        with mock.patch("alongkit.proc.kill_process_tree", side_effect=_fake_kill) as m_kill:
            bp = browser.BrowserProcess(
                popen=fake_popen,
                port=9222,
                ws_path="/devtools/browser/fake-id",
                user_data_dir=temp_profile,
                is_temp_profile=True,
            )

            self.assertTrue(bp.is_alive())
            self.assertEqual(bp.http_endpoint, "http://127.0.0.1:9222")
            self.assertEqual(bp.ws_endpoint, "ws://127.0.0.1:9222/devtools/browser/fake-id")

            bp.close(grace=0.5)

            m_kill.assert_called_once_with(fake_popen, grace=0.5)
            self.assertFalse(bp.is_alive())
            self.assertFalse(os.path.isdir(temp_profile))

    def test_posix_reap_zombie_stat_and_permission_error(self):
        from alongkit import proc as along_proc

        # 1. reap_child returning True means process just exited and was reaped -> dead
        with mock.patch("os.name", "posix"), \
             mock.patch("os.waitpid", return_value=(9999, 0), create=True):
            self.assertTrue(along_proc.reap_child(9999))
            self.assertFalse(along_proc.is_pid_alive(9999))

        # 2. PermissionError on live non-zombie process -> alive
        with mock.patch("os.name", "posix"), \
             mock.patch("os.waitpid", side_effect=ChildProcessError(), create=True), \
             mock.patch("os.kill", side_effect=PermissionError(), create=True), \
             mock.patch.object(along_proc, "_is_linux_zombie_or_dead", return_value=False):
            self.assertTrue(along_proc.is_pid_alive(9999))

        # 3. /proc/<pid>/stat with spaces and parens in comm and 'Z' state -> dead
        with tempfile.TemporaryDirectory() as tmp_dir:
            stat_file = os.path.join(tmp_dir, "stat")
            with open(stat_file, "w", encoding="utf-8") as f:
                f.write("1234 (my worker (v2)) Z 1 1234 1234 0 -1\n")
            orig_isfile = os.path.isfile
            orig_open = open

            def _mock_isfile(p):
                if p == "/proc/1234/stat":
                    return True
                return orig_isfile(p)

            def _mock_open(p, *a, **kw):
                if p == "/proc/1234/stat":
                    return orig_open(stat_file, *a, **kw)
                return orig_open(p, *a, **kw)

            with mock.patch("os.path.isfile", side_effect=_mock_isfile), \
                 mock.patch("builtins.open", side_effect=_mock_open):
                self.assertTrue(along_proc._is_linux_zombie_or_dead(1234))

    def test_kill_process_tree_posix_reaps_after_sigkill(self):
        import signal
        from alongkit import proc as along_proc

        calls = []

        def _fake_alive(pid):
            calls.append(pid)
            return len(calls) < 3

        with mock.patch("os.name", "posix"), \
             mock.patch("os.getpgid", side_effect=[2000, 1000], create=True), \
             mock.patch("os.killpg", create=True) as m_killpg, \
             mock.patch.object(along_proc, "is_pid_alive", side_effect=_fake_alive):
            along_proc.kill_process_tree(7777, grace=0.01)
            sigs = [c[0][1] for c in m_killpg.call_args_list]
            self.assertIn(signal.SIGTERM, sigs)
            self.assertIn(getattr(signal, "SIGKILL", 9), sigs)
            self.assertGreaterEqual(len(calls), 2)

    def test_kill_process_tree_posix_never_kills_own_process_group(self):
        from alongkit import proc as along_proc

        fake_popen = mock.MagicMock()
        fake_popen.pid = 42424
        fake_popen.poll.return_value = 0

        with mock.patch("os.name", "posix"), \
             mock.patch("os.getpgid", side_effect=[1000, 1000], create=True), \
             mock.patch("os.killpg", create=True) as m_killpg, \
             mock.patch("os.kill", create=True) as m_kill:
            along_proc.kill_process_tree(fake_popen, grace=0.1)
            m_killpg.assert_not_called()
            m_kill.assert_called_once()
            self.assertEqual(m_kill.call_args[0][0], 42424)


class TestWebdevCliBootstrap(unittest.TestCase):
    """CLI routing and subcommands in Phase 1."""

    def test_cli_bootstrap_status_json(self):
        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            code = along_webdev.main(["bootstrap", "--status", "--json"])
        self.assertIn(code, (0, 1))
        payload = json.loads(stdout.getvalue())
        self.assertIn("platform", payload)
        self.assertIn("version", payload)
        self.assertIn("cache_dir", payload)

    def test_cli_limits_json(self):
        stdout = io.StringIO()
        with mock.patch("sys.stdout", stdout):
            code = along_webdev.main(["limits", "--json"])
        self.assertEqual(code, 0)
        limits = json.loads(stdout.getvalue())
        self.assertIsInstance(limits, list)
        ids = [item["id"] for item in limits]
        self.assertIn("platform-limit:mobile-virtual-keyboard", ids)
        self.assertIn("platform-limit:os-media-flyout", ids)
        self.assertIn("platform-limit:native-file-dialog", ids)

    def test_ensure_runtime_helper_signature(self):
        self.assertTrue(callable(bootstrap.ensure_runtime))
        dir_path = bootstrap.named_runtime_venv_dir("webdev")
        self.assertIn("webdev-venv", dir_path)

    def test_webdev_runtime_auto_bootstrap_gating(self):
        import argparse
        self.assertTrue(along_webdev._requires_playwright(argparse.Namespace(subcommand="run")))
        self.assertTrue(along_webdev._requires_playwright(argparse.Namespace(subcommand="shot")))
        self.assertTrue(along_webdev._requires_playwright(argparse.Namespace(subcommand="session", action="start")))
        self.assertFalse(along_webdev._requires_playwright(argparse.Namespace(subcommand="session", action="status")))
        self.assertFalse(along_webdev._requires_playwright(argparse.Namespace(subcommand="bootstrap")))

        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ALONG_WEBDEV_HERMETIC", None)
            with mock.patch.object(bootstrap, "ensure_runtime") as m_ensure:
                along_webdev._ensure_webdev_runtime(argparse.Namespace(subcommand="shot"))
                m_ensure.assert_called_once_with(
                    "webdev",
                    dependencies=along_webdev.WEBDEV_RUNTIME_DEPS,
                    modules=along_webdev.WEBDEV_RUNTIME_MODULES,
                )

    def test_shot_cli_writes_exact_output_file_hermetic(self):
        import argparse
        from alongkit.webdev import runner

        with tempfile.TemporaryDirectory() as tmp_dir:
            out_png = os.path.join(tmp_dir, "nested", "capture.png")
            args = argparse.Namespace(
                url="http://127.0.0.1:8765/",
                out=out_png,
                issue="shot-test",
                viewport="desktop-1440x900",
                theme="light",
            )
            with mock.patch.dict(os.environ, {"ALONG_WEBDEV_HERMETIC": "1"}), \
                 mock.patch("alongkit.repo.find_repo_root", return_value=tmp_dir):
                code = runner.handle_shot_cli(args)
            self.assertEqual(code, 0)
            self.assertTrue(os.path.isfile(out_png))


if __name__ == "__main__":
    unittest.main()
