#!/usr/bin/env python3
"""
tests/test_doctor_git_budget.py - Bounded git subprocesses and diagnostics in along doctor.

Note: a real submodule with foreign ownership cannot be created hermetically without
administrator rights. The fake git shim reproduces git's exact dubious-ownership message,
which is what proc.GitBudget parses and doctor reports.
"""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import time
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(TESTS_DIR)
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
for _path in (TESTS_DIR, SCRIPTS_DIR):
    if _path not in sys.path:
        sys.path.insert(_path, _path)

import hermetic
from alongkit import proc
from alongkit.commands import doctor

FAKE_GIT_SCRIPT = """import os
import subprocess
import sys
import time

marker = os.environ.get("FAKE_GIT_MARKER")
if marker:
    with open(marker, "a", encoding="utf-8") as handle:
        handle.write(" ".join(sys.argv[1:]) + "\\n")

mode = os.environ.get("FAKE_GIT_MODE", "count")
if mode == "sleep":
    pids_file = os.environ.get("FAKE_GIT_PIDS")
    if pids_file:
        with open(pids_file, "a", encoding="utf-8") as handle:
            handle.write(f"{os.getpid()}\\n")
    child = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(30)"],
        stdin=subprocess.DEVNULL,
        stdout=None,
        stderr=None,
    )
    if pids_file:
        with open(pids_file, "a", encoding="utf-8") as handle:
            handle.write(f"{child.pid}\\n")
    time.sleep(30)
    sys.exit(0)
elif mode == "dubious":
    sub_path = os.environ.get("FAKE_GIT_DUBIOUS_PATH", "")
    sys.stderr.write(
        f"fatal: detected dubious ownership in repository at '{sub_path}'\\n"
    )
    sys.exit(128)
else:
    sys.exit(0)
"""


class DoctorGitBudgetTests(unittest.TestCase):
    def setUp(self):
        # Register temp_dir first so cleanup (LIFO) kills spawned processes before rmtree.
        self.tmp = hermetic.temp_dir(self, "doctor-git")
        self.addCleanup(self._cleanup_spawned_pids)

        self.repo = os.path.join(self.tmp, "repo")
        self.home = os.path.join(self.tmp, "home")
        self.bin_dir = os.path.join(self.tmp, "bin")
        self.sub_path = os.path.join(self.tmp, "sub")
        self.marker = os.path.join(self.tmp, "calls.txt")
        self.pids_file = os.path.join(self.tmp, "pids.txt")

        os.makedirs(os.path.join(self.repo, ".git"), exist_ok=True)
        os.makedirs(os.path.join(self.repo, ".along", "ISSUES"), exist_ok=True)
        os.makedirs(self.home, exist_ok=True)
        os.makedirs(self.bin_dir, exist_ok=True)

        fake_py = os.path.join(self.bin_dir, "fake_git.py")
        with open(fake_py, "w", encoding="utf-8") as handle:
            handle.write(FAKE_GIT_SCRIPT)

        if os.name == "nt":
            shim_path = os.path.join(self.bin_dir, "git.cmd")
            with open(shim_path, "w", encoding="utf-8") as handle:
                handle.write(f'@"{sys.executable}" "%~dp0fake_git.py" %*\r\n')
        else:
            shim_path = os.path.join(self.bin_dir, "git")
            with open(shim_path, "w", encoding="utf-8") as handle:
                handle.write(f"#!{sys.executable}\n{FAKE_GIT_SCRIPT}")
            os.chmod(shim_path, 0o755)

    def _cleanup_spawned_pids(self) -> None:
        if not os.path.isfile(self.pids_file):
            return
        try:
            with open(self.pids_file, "r", encoding="utf-8") as handle:
                raw_pids = [line.strip() for line in handle if line.strip()]
        except OSError:
            return
        seen: set[int] = set()
        for raw in raw_pids:
            try:
                pid = int(raw)
            except ValueError:
                continue
            if pid <= 0 or pid in seen or pid == os.getpid():
                continue
            seen.add(pid)
            if proc.is_pid_alive(pid):
                proc.kill_process_tree(pid, grace=0.2)

    def _fake_git_env(self, mode: str, extra: dict[str, str] | None = None) -> dict[str, str]:
        env = {
            "PATH": self.bin_dir + os.pathsep + os.environ.get("PATH", ""),
            "ALONG_HOME": self.home,
            "FAKE_GIT_MODE": mode,
            "FAKE_GIT_MARKER": self.marker,
            "FAKE_GIT_PIDS": self.pids_file,
            "FAKE_GIT_DUBIOUS_PATH": self.sub_path,
        }
        if extra:
            env.update(extra)
        return env

    def _marker_lines(self) -> list[str]:
        if not os.path.isfile(self.marker):
            return []
        with open(self.marker, "r", encoding="utf-8") as handle:
            return [line.strip() for line in handle if line.strip()]

    def test_budget_times_out_git_and_returns(self):
        with mock.patch.dict(os.environ, self._fake_git_env("sleep"), clear=False):
            with proc.git_budget(timeout=0.5) as budget:
                started = time.monotonic()
                res = proc.run_capture(["git", "status"], cwd=self.repo)
                elapsed = time.monotonic() - started

        self.assertEqual(res.returncode, 124)
        # Hang guard, not a speed check: the fake git sleeps 30 s, so a missing timeout still fails,
        # while process start-up and tree kill on a loaded CI machine fit well inside 20 s.
        self.assertLess(elapsed, 20.0)
        self.assertEqual(len(budget.failures), 1)
        self.assertEqual(budget.failures[0]["kind"], "timeout")

    def _fake_git_spawns(self, popen_mock: mock.MagicMock) -> int:
        """Count Popen calls that started the fake git shim (taskkill and other helpers are ignored)."""
        shim_dir = os.path.normcase(os.path.abspath(self.bin_dir))
        count = 0
        for call in popen_mock.call_args_list:
            argv = call.args[0] if call.args else call.kwargs.get("args")
            if isinstance(argv, (list, tuple)) and argv:
                program = str(argv[0])
                if not os.path.dirname(program):
                    # POSIX passes a bare `git` (only Windows resolves it first): look it up on the
                    # PATH the child got, as Popen does.
                    env = call.kwargs.get("env") or os.environ
                    program = shutil.which(program, path=env.get("PATH")) or program
                exe = os.path.normcase(os.path.abspath(program))
                if os.path.dirname(exe) == shim_dir:
                    count += 1
        return count

    def test_budget_circuit_breaker(self):
        # Asserts on the spawn calls and the budget's own record, not on lines the fake git writes
        # after interpreter start-up: under load the 0.2 s budget can kill it before it writes anything.
        with mock.patch.dict(os.environ, self._fake_git_env("sleep"), clear=False):
            with mock.patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen_mock:
                with proc.git_budget(timeout=0.2, max_timeouts=3) as budget:
                    for _ in range(3):
                        res = proc.run_capture(["git", "status"], cwd=self.repo)
                        self.assertEqual(res.returncode, 124)
                    spawns_before_fourth = self._fake_git_spawns(popen_mock)
                    fourth = proc.run_capture(["git", "status"], cwd=self.repo)
                    spawns_after_fourth = self._fake_git_spawns(popen_mock)

        self.assertEqual(spawns_before_fourth, 3)
        self.assertEqual(spawns_after_fourth, 3, "the fourth call must be skipped without spawning git")
        self.assertEqual([f["kind"] for f in budget.failures[:3]], ["timeout"] * 3)
        self.assertEqual(fourth.returncode, 124)
        self.assertEqual(fourth.stderr, "skipped: doctor git budget exhausted")
        self.assertEqual(budget.timeouts, 3)
        self.assertEqual(budget.failures[-1]["kind"], "skipped")

    def test_dubious_ownership_is_reported(self):
        warnings_in = 2
        buf = io.StringIO()
        with mock.patch.dict(os.environ, self._fake_git_env("dubious"), clear=False):
            with proc.git_budget(timeout=5.0):
                res = proc.run_capture(["git", "status"], cwd=self.repo)
                self.assertEqual(res.returncode, 128)
                with contextlib.redirect_stdout(buf):
                    warnings_out = doctor._doctor_git_budget_report(warnings_in)

        output = buf.getvalue()
        self.assertIn("safe.directory", output)
        self.assertIn(self.sub_path, output)
        self.assertEqual(warnings_out, warnings_in + 1)

    def test_no_budget_no_change(self):
        self.assertIsNone(proc.active_git_budget())
        env = self._fake_git_env("count")
        with mock.patch.dict(os.environ, env, clear=False):
            os.environ.pop("GIT_TERMINAL_PROMPT", None)
            os.environ.pop("GCM_INTERACTIVE", None)
            with mock.patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen_mock:
                res = proc.run_capture(["git", "status"], cwd=self.repo)

        self.assertEqual(res.returncode, 0)
        self.assertIsNone(proc.active_git_budget())
        popen_env = popen_mock.call_args.kwargs.get("env") or {}
        self.assertNotIn("GIT_TERMINAL_PROMPT", popen_env)
        self.assertNotIn("GCM_INTERACTIVE", popen_env)

    def test_doctor_finishes_with_hanging_git(self):
        buf = io.StringIO()
        env = self._fake_git_env("sleep", extra={"ALONG_DOCTOR_GIT_TIMEOUT": "0.3"})
        with (
            mock.patch.dict(os.environ, env, clear=False),
            mock.patch.object(doctor, "_doctor_runtime_checks", side_effect=lambda _r, e, w, **_k: (e, w)),
            mock.patch.object(doctor, "_doctor_webdev_checks", side_effect=lambda _r, w: w),
            mock.patch("along_graph_check.run_graph_check", return_value={"status": "healthy", "package": "mock"}),
        ):
            started = time.monotonic()
            with contextlib.redirect_stdout(buf):
                doctor.handle_doctor_command(self.repo, [])
            elapsed = time.monotonic() - started

        self.assertLess(elapsed, 30.0)
        self.assertIn("--- Git subprocesses ---", buf.getvalue())


if __name__ == "__main__":
    unittest.main()
