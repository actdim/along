#!/usr/bin/env python3
"""tests/test_dashboard_dev_mode.py - Dev mode starts the pnpm found on PATH [task--pnpm-12-support]."""

from __future__ import annotations

import contextlib
import io
import os
import unittest
from pathlib import Path
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic


@hermetic.requires_dashboard_deps
class ViteDevServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.bin_dir = hermetic.temp_dir(self, "pnpm-bin")
        self.ui_dir = Path(hermetic.temp_dir(self, "ui"))
        env = mock.patch.dict(os.environ, {"PATH": self.bin_dir, "PATHEXT": ".COM;.EXE;.BAT;.CMD"})
        env.start()
        self.addCleanup(env.stop)

    def _start(self):
        """(result, Popen mock, printed text); no process is started."""
        from dashboard import app

        out = io.StringIO()
        with mock.patch.object(app.subprocess, "Popen") as popen, contextlib.redirect_stdout(out):
            result = app.start_vite_dev_server(self.ui_dir)
        return result, popen, out.getvalue()

    def test_starts_the_executable_found_on_path(self) -> None:
        for name in ("pnpm.exe", "pnpm.cmd") if os.name == "nt" else ("pnpm",):
            with self.subTest(name=name):
                exe = os.path.join(self.bin_dir, name)
                with open(exe, "wb"):
                    pass
                os.chmod(exe, 0o755)
                result, popen, _ = self._start()
                os.remove(exe)
                self.assertIs(result, popen.return_value)
                command = popen.call_args.args[0]
                self.assertEqual(os.path.normcase(command[0]), os.path.normcase(exe))
                self.assertEqual(command[1:], ["run", "dev"])
                self.assertEqual(popen.call_args.kwargs["cwd"], str(self.ui_dir))

    def test_warns_when_pnpm_is_missing(self) -> None:
        result, popen, printed = self._start()
        self.assertIsNone(result)
        popen.assert_not_called()
        self.assertIn("pnpm was not found in PATH", printed)


if __name__ == "__main__":
    unittest.main()
