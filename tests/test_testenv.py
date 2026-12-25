#!/usr/bin/env python3
"""tests/test_testenv.py - Unit tests for alongkit.testenv run-scoped hermetic fixture."""

from __future__ import annotations

import io
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

import hermetic
from alongkit import testenv


class TestRunFixture(unittest.TestCase):
    def test_start_run_creates_owned_root(self):
        prev_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", prev_tempdir)
        env: dict[str, str] = {}
        run = testenv.start_run(environ=env)
        self.addCleanup(testenv.rmtree_robust, run.root)

        self.assertTrue(run.owner)
        self.assertTrue(os.path.isdir(run.root))
        self.assertTrue(os.path.basename(run.root).startswith(testenv.RUN_PREFIX))
        self.assertEqual(env[testenv.RUN_ROOT_ENV], run.root)
        expected_home = os.path.join(run.root, "along-home")
        self.assertEqual(env["ALONG_HOME"], expected_home)
        self.assertEqual(run.along_home, expected_home)
        self.assertTrue(os.path.isdir(expected_home))
        self.assertEqual(os.listdir(expected_home), [])

    def test_start_run_reuses_inherited_root(self):
        prev_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", prev_tempdir)
        existing = tempfile.mkdtemp(prefix="along-existing-root-")
        self.addCleanup(testenv.rmtree_robust, existing)
        tmp_parent = tempfile.gettempdir()
        before = {
            name for name in os.listdir(tmp_parent)
            if name.startswith(testenv.RUN_PREFIX)
        }

        env = {testenv.RUN_ROOT_ENV: existing}
        run = testenv.start_run(environ=env)

        after = {
            name for name in os.listdir(tmp_parent)
            if name.startswith(testenv.RUN_PREFIX)
        }
        self.assertFalse(run.owner)
        self.assertEqual(run.root, existing)
        self.assertEqual(env[testenv.RUN_ROOT_ENV], existing)
        self.assertEqual(env["ALONG_HOME"], os.path.join(existing, "along-home"))
        self.assertEqual(after - before, set())

    def test_finish_run_non_owner_keeps_root(self):
        prev_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", prev_tempdir)
        env: dict[str, str] = {}
        owned = testenv.start_run(environ=env)
        self.addCleanup(testenv.rmtree_robust, owned.root)

        borrowed = testenv.start_run(environ={testenv.RUN_ROOT_ENV: owned.root})
        self.assertFalse(borrowed.owner)
        self.assertEqual(
            testenv.finish_run(borrowed),
            testenv.RunReport(leftovers=[], removed=False),
        )
        self.assertTrue(os.path.isdir(owned.root))

        self.assertEqual(
            testenv.finish_run(owned),
            testenv.RunReport(leftovers=[], removed=True),
        )
        self.assertFalse(os.path.exists(owned.root))

    def test_seed_home_copies_listed_files_only(self):
        source = tempfile.mkdtemp(prefix="along-seed-src-")
        target = tempfile.mkdtemp(prefix="along-seed-dst-")
        self.addCleanup(testenv.rmtree_robust, source)
        self.addCleanup(testenv.rmtree_robust, target)

        contents = {
            "config.yaml": "version: 1\n",
            ".env": "EXAMPLE_KEY=value\n",
            "other.txt": "do not copy\n",
        }
        for name, body in contents.items():
            path = os.path.join(source, name)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(body)

        before_listing = sorted(os.listdir(source))
        before_mtimes = {
            name: os.stat(os.path.join(source, name)).st_mtime_ns
            for name in contents
        }

        copied = testenv.seed_home(target, source)
        self.assertEqual(len(copied), 2)
        self.assertEqual(sorted(os.listdir(target)), [".env", "config.yaml"])
        self.assertFalse(os.path.exists(os.path.join(target, "other.txt")))
        self.assertEqual(sorted(os.listdir(source)), before_listing)
        after_mtimes = {
            name: os.stat(os.path.join(source, name)).st_mtime_ns
            for name in contents
        }
        self.assertEqual(after_mtimes, before_mtimes)

    def test_rmtree_robust_removes_readonly_file(self):
        root = tempfile.mkdtemp(prefix="along-ro-test-")
        self.addCleanup(testenv.rmtree_robust, root)
        ro_file = os.path.join(root, "readonly.txt")
        with open(ro_file, "w", encoding="utf-8") as handle:
            handle.write("locked\n")
        os.chmod(ro_file, stat.S_IREAD)

        self.assertTrue(testenv.rmtree_robust(root))
        self.assertFalse(os.path.exists(root))

    def test_rmtree_robust_removes_git_fixture(self):
        root = tempfile.mkdtemp(prefix="along-git-test-")
        self.addCleanup(testenv.rmtree_robust, root)
        res_init = subprocess.run(
            ["git", "init"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_init.returncode, 0, res_init.stderr)
        with open(os.path.join(root, "sample.txt"), "w", encoding="utf-8") as handle:
            handle.write("hello\n")
        res_add = subprocess.run(
            ["git", "add", "sample.txt"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_add.returncode, 0, res_add.stderr)
        res_commit = subprocess.run(
            ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-m", "x"],
            cwd=root,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res_commit.returncode, 0, res_commit.stderr)

        self.assertTrue(testenv.rmtree_robust(root))
        self.assertFalse(os.path.exists(root))


class TestTempRedirection(unittest.TestCase):
    def setUp(self):
        prev_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", prev_tempdir)

    def test_child_process_inherits_redirected_temp(self):
        env = dict(os.environ)
        env.pop(testenv.RUN_ROOT_ENV, None)
        run = testenv.start_run(environ=env)
        self.addCleanup(testenv.finish_run, run)

        res = subprocess.run(
            [sys.executable, "-c", "import tempfile; print(tempfile.gettempdir())"],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(res.returncode, 0, res.stderr)
        expected_tmp = os.path.realpath(os.path.join(run.root, "tmp"))
        actual_tmp = os.path.realpath(res.stdout.strip())
        self.assertEqual(actual_tmp, expected_tmp)

    def test_finish_run_reports_and_removes_leftovers(self):
        env: dict[str, str] = {}
        run = testenv.start_run(environ=env)
        self.addCleanup(testenv.rmtree_robust, run.root)

        tmp_dir = os.path.join(run.root, "tmp")
        hermetic_leftover = os.path.join(tmp_dir, "along-test-x")
        legacy_leftover = os.path.join(tmp_dir, "legacy-y")
        os.makedirs(hermetic_leftover)
        os.makedirs(legacy_leftover)

        report = testenv.finish_run(run)
        self.assertTrue(report.removed)
        self.assertEqual(
            report.leftovers,
            [os.path.abspath(hermetic_leftover), os.path.abspath(legacy_leftover)],
        )
        self.assertFalse(os.path.exists(run.root))

    def test_finish_run_restores_temp_for_owner(self):
        pre_tempdir = tempfile.tempdir
        env: dict[str, str] = {"TMP": "orig-tmp", "TEMP": "orig-temp"}
        run = testenv.start_run(environ=env)
        expected_tmp = os.path.join(run.root, "tmp")
        self.assertEqual(tempfile.tempdir, expected_tmp)
        self.assertEqual(env["TMP"], expected_tmp)
        self.assertEqual(env["TEMP"], expected_tmp)
        self.assertEqual(env["TMPDIR"], expected_tmp)

        testenv.finish_run(run)
        self.assertEqual(tempfile.tempdir, pre_tempdir)
        self.assertEqual(env["TMP"], "orig-tmp")
        self.assertEqual(env["TEMP"], "orig-temp")
        self.assertNotIn("TMPDIR", env)

    def test_sweep_removes_only_aged_run_roots(self):
        temp_root = tempfile.mkdtemp(prefix="along-sweep-test-")
        self.addCleanup(testenv.rmtree_robust, temp_root)

        aged = os.path.join(temp_root, "along-test-run-old")
        fresh = os.path.join(temp_root, "along-test-run-new")
        os.makedirs(aged)
        os.makedirs(fresh)
        old_ts = time.time() - (25 * 3600)
        os.utime(aged, (old_ts, old_ts))

        removed = testenv.sweep_stale_runs(max_age_hours=24, temp_root=temp_root)
        self.assertEqual(removed, 1)
        self.assertFalse(os.path.exists(aged))
        self.assertTrue(os.path.isdir(fresh))

    def test_legacy_candidates_skip_links_and_bare_along(self):
        temp_root = tempfile.mkdtemp(prefix="along-legacy-test-")
        self.addCleanup(testenv.rmtree_robust, temp_root)

        bare = os.path.join(temp_root, "along")
        old_match = os.path.join(temp_root, "along-tlu-1")
        fresh_match = os.path.join(temp_root, "along-tlu-2")
        os.makedirs(bare)
        os.makedirs(old_match)
        os.makedirs(fresh_match)
        old_ts = time.time() - (25 * 3600)
        os.utime(bare, (old_ts, old_ts))
        os.utime(old_match, (old_ts, old_ts))

        # Best-effort symlink check (may require elevated rights on Windows).
        link_path = os.path.join(temp_root, "along-tlu-link")
        try:
            os.symlink(old_match, link_path, target_is_directory=True)
        except OSError:
            pass

        found = testenv.legacy_temp_candidates(
            prefixes=["along", "along-tlu-"],
            max_age_hours=24,
            temp_root=temp_root,
        )
        self.assertEqual(found, [os.path.abspath(old_match)])


class TestRunIsCutOffFromTheHost(unittest.TestCase):
    """[debt--linux-test-run-gaps] The suite gives the same answer on any machine."""

    def setUp(self):
        prev_tempdir = tempfile.tempdir
        self.addCleanup(setattr, tempfile, "tempdir", prev_tempdir)

    def _start(self, env):
        run = testenv.start_run(environ=env)
        self.addCleanup(testenv.rmtree_robust, run.root)
        return run

    def test_engine_variables_of_the_host_are_removed_and_restored(self):
        env = {
            "ALONG_ENGINE_DIR": "/opt/along",
            "ALONG_HOOK_SCRIPT": "/opt/along/bin/along_hook.py",
            "ALONG_CONTAINER": "1",
            "PATH": os.environ.get("PATH", ""),
        }
        before = dict(env)
        run = self._start(env)
        for key in testenv.HOST_ENGINE_ENV_VARS:
            self.assertNotIn(key, env)

        testenv.finish_run(run)
        self.assertEqual({key: env.get(key) for key in before}, before)

    def test_image_variables_are_all_covered(self):
        # Every ALONG_* variable the container image sets must be on the list.
        with open(os.path.join(REPO_ROOT, "docker", "Dockerfile"), encoding="utf-8") as handle:
            text = handle.read()
        import re

        env_block = text.split("ARG ", 1)[0]
        declared = set(re.findall(r"\b(ALONG_[A-Z_]+)=", env_block))
        self.assertTrue(declared)
        self.assertEqual(declared - set(testenv.HOST_ENGINE_ENV_VARS), set())

    def test_stand_in_is_first_on_path_and_runs(self):
        import shutil

        env = {"PATH": os.environ.get("PATH", "")}
        run = self._start(env)
        stub_dir = os.path.join(run.root, testenv.STUB_DIRNAME)
        self.assertEqual(env["PATH"].split(os.pathsep)[0], stub_dir)
        for name in testenv.HOST_STUBS:
            found = shutil.which(name, path=env["PATH"])
            self.assertIsNotNone(found)
            self.assertEqual(
                os.path.normcase(os.path.dirname(os.path.abspath(found))),
                os.path.normcase(os.path.abspath(stub_dir)),
            )
            res = subprocess.run(
                [found, "anything==1.0", "--help"],
                capture_output=True, text=True, check=False, env=env,
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertEqual(res.stdout.strip(), "")

    def test_reused_root_does_not_stack_path_entries(self):
        env = {"PATH": os.environ.get("PATH", "")}
        run = self._start(env)
        first = env["PATH"]
        testenv.start_run(environ=env)
        self.assertEqual(env["PATH"], first)
        stub_dir = os.path.join(run.root, testenv.STUB_DIRNAME)
        self.assertEqual(env["PATH"].split(os.pathsep).count(stub_dir), 1)

    def test_this_run_has_the_stand_in_and_no_host_engine(self):
        # The run the suite itself is in: both runners go through start_run.
        import shutil

        for key in testenv.HOST_ENGINE_ENV_VARS:
            self.assertNotIn(key, os.environ)
        root = os.environ[testenv.RUN_ROOT_ENV]
        found = shutil.which("uvx")
        self.assertIsNotNone(found)
        self.assertTrue(
            os.path.normcase(os.path.realpath(found)).startswith(
                os.path.normcase(os.path.realpath(root))
            ),
            found,
        )

    def test_graph_probe_of_doctor_answers_from_the_stand_in(self):
        import json

        fixture = hermetic.make_repo_fixture(test=self)
        res = subprocess.run(
            [sys.executable, os.path.join(SCRIPTS_DIR, "along_graph_check.py"),
             "--repo", fixture, "--json"],
            capture_output=True, text=True, check=False,
        )
        report = json.loads(res.stdout)
        self.assertTrue(report["probe_success"], res.stdout + res.stderr)
        self.assertIn(testenv.STUB_DIRNAME, report["uvx_path"])


class TestHermeticHelpers(unittest.TestCase):
    def test_temp_dir_removed_when_test_body_raises(self):
        recorded: list[str] = []

        class _InnerTest(unittest.TestCase):
            def test_boom(self):
                path = hermetic.temp_dir(self, "x")
                recorded.append(path)
                self.assertTrue(os.path.isdir(path))
                raise RuntimeError("boom")

        suite = unittest.defaultTestLoader.loadTestsFromTestCase(_InnerTest)
        result = unittest.TextTestRunner(stream=io.StringIO()).run(suite)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(len(recorded), 1)
        self.assertFalse(os.path.exists(recorded[0]))

    def test_temp_dir_uses_common_prefix(self):
        path = hermetic.temp_dir(self, "x")
        self.assertTrue(os.path.basename(path).startswith("along-test-x-"))
        self.assertTrue(os.path.isdir(path))

    def test_along_home_restores_env(self):
        before = os.environ.get("ALONG_HOME")
        recorded: list[str] = []

        class _InnerTest(unittest.TestCase):
            def test_home(self):
                home = hermetic.along_home(self)
                recorded.append(os.environ["ALONG_HOME"])
                self.assertEqual(os.environ["ALONG_HOME"], home)
                self.assertTrue(os.path.isdir(home))

        buf = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(_InnerTest)
        result = unittest.TextTestRunner(stream=buf).run(suite)
        self.assertTrue(result.wasSuccessful(), buf.getvalue())
        self.assertEqual(len(recorded), 1)
        self.assertFalse(os.path.exists(recorded[0]))
        self.assertEqual(os.environ.get("ALONG_HOME"), before)

    def test_make_repo_fixture_registers_cleanup_with_test(self):
        recorded: list[str] = []

        class _InnerTest(unittest.TestCase):
            def test_fixture(self):
                path = hermetic.make_repo_fixture(test=self)
                recorded.append(path)
                self.assertTrue(os.path.isdir(path))
                self.assertTrue(
                    os.path.basename(os.path.realpath(path)).startswith("along-test-fixture-")
                )

        buf = io.StringIO()
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(_InnerTest)
        result = unittest.TextTestRunner(stream=buf).run(suite)
        self.assertTrue(result.wasSuccessful(), buf.getvalue())
        self.assertEqual(len(recorded), 1)
        self.assertFalse(os.path.exists(recorded[0]))


if __name__ == "__main__":
    unittest.main()
