"""[bug--ci-python-docker-tests-red] The suite runs without agent runtime CLIs on PATH, as CI does.

A developer machine has `claude`, `agy` and others installed; CI has none. conftest strips their
directories from PATH so a test that silently needs one fails locally too.
"""

from __future__ import annotations

import os
import shutil
import sys
import unittest

import hermetic  # noqa: F401  (runner guard)
import conftest


class TestRuntimePathGuard(unittest.TestCase):
    def test_runtime_clis_are_not_on_the_suite_path(self) -> None:
        if os.environ.get(conftest.KEEP_RUNTIMES_ENV) or os.environ.get("ALONG_LIVE_LLM_TESTS"):
            self.skipTest("runtime CLIs kept on PATH on request")
        interpreter_dir = os.path.normcase(os.path.dirname(sys.executable))
        for name in conftest.HOST_ONLY_BINARIES:
            found = shutil.which(name)
            if found and os.path.normcase(os.path.dirname(found)) == interpreter_dir:
                continue  # an editable install's own entry point next to the interpreter
            self.assertIsNone(found, f"'{name}' is on the test PATH: {found}")

    def test_strip_drops_dirs_with_a_runtime_cli_and_keeps_the_rest(self) -> None:
        tmp = hermetic.temp_dir(self, "path-guard")
        with_cli = os.path.join(tmp, "with-cli")
        plain = os.path.join(tmp, "plain")
        kept = os.path.join(tmp, "kept")
        for d in (with_cli, plain, kept):
            os.makedirs(d)
        for d in (with_cli, kept):
            name = "claude.exe" if os.name == "nt" else "claude"
            path = os.path.join(d, name)
            with open(path, "w", encoding="utf-8") as fh:
                fh.write("")
            os.chmod(path, 0o755)
        value = os.pathsep.join([with_cli, plain, kept])
        self.assertEqual(
            conftest.strip_host_only_binaries(value, keep_dirs=(kept,)).split(os.pathsep),
            [plain, kept],
        )


if __name__ == "__main__":
    unittest.main()
