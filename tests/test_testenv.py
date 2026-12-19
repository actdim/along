#!/usr/bin/env python3
"""tests/test_testenv.py - Unit tests for alongkit.testenv run-scoped hermetic fixture."""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import tempfile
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

from alongkit import testenv


class TestRunFixture(unittest.TestCase):
    def test_start_run_creates_owned_root(self):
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
        env: dict[str, str] = {}
        owned = testenv.start_run(environ=env)
        self.addCleanup(testenv.rmtree_robust, owned.root)

        borrowed = testenv.start_run(environ={testenv.RUN_ROOT_ENV: owned.root})
        self.assertFalse(borrowed.owner)
        self.assertEqual(testenv.finish_run(borrowed), [])
        self.assertTrue(os.path.isdir(owned.root))

        self.assertEqual(testenv.finish_run(owned), [])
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


if __name__ == "__main__":
    unittest.main()
