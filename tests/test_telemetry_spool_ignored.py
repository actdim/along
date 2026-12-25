#!/usr/bin/env python3
"""
tests/test_telemetry_spool_ignored.py - the telemetry spool stays out of git.

Covers [bug--telemetry-spool-not-gitignored]:
- `Spooler.append_span` makes `.along/telemetry/` ignore itself before it writes a WAL (REQ-1).
- `along init` (`scaffold_state_dir`) creates the self-ignoring directory in a fresh repo (REQ-1).
- The `untracked_exports` commit gate refuses paths under `.along/telemetry/` at any depth (REQ-2).
Every git case runs in a throwaway repository.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import unittest

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic  # noqa: E402  (enforces the official test runner)
from alongkit import bootstrap  # noqa: E402
bootstrap.ensure_deps()

from alongkit import gitgates, migration, repo, repochecks  # noqa: E402
from alongkit.telemetry.spool import Spooler  # noqa: E402

WAL = ".along/telemetry/spool/x.wal"


def _ts_git_init(path: str) -> None:
    subprocess.run(["git", "init", "-q"], cwd=path, check=True)


def _ts_ignored(root: str, rel: str) -> bool:
    return subprocess.run(["git", "check-ignore", "-q", rel], cwd=root).returncode == 0


class TestTelemetryDirIgnoresItself(unittest.TestCase):

    def test_spooler_makes_directory_ignore_itself(self):
        root = hermetic.temp_dir(self, "telemetry-spool")
        _ts_git_init(root)
        spooler = Spooler(root, "run-1")
        spooler.append_span({"name": "probe", "attributes": {"cmd": "echo hi"}})
        self.assertTrue(os.path.isfile(spooler.wal_path))
        marker = os.path.join(repo.telemetry_dir(root), ".gitignore")
        with open(marker, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "*\n")
        self.assertTrue(_ts_ignored(root, ".along/telemetry/spool/run-1.wal"))
        status = subprocess.run(["git", "status", "--porcelain", "-uall"], cwd=root,
                                capture_output=True, text=True, check=True).stdout
        self.assertNotIn(".along/telemetry", status)

    def test_init_scaffold_creates_self_ignoring_directory(self):
        spec = importlib.util.spec_from_file_location(
            "along_init_telemetry", os.path.join(SCRIPTS_DIR, "along_init.py"))
        assert spec is not None and spec.loader is not None
        along_init = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(along_init)

        fresh = hermetic.temp_dir(self, "telemetry-init")
        _ts_git_init(fresh)
        mig = migration.Migration(fresh, dry_run=False, state_dir=os.path.join(fresh, ".along"), backup=False)
        report = {"created": [], "updated": [], "untouched": [], "warnings": []}
        along_init.scaffold_state_dir(mig, fresh, report, nested=False)
        self.assertTrue(os.path.isfile(os.path.join(fresh, ".along", "telemetry", ".gitignore")))
        self.assertTrue(_ts_ignored(fresh, WAL))


class TestCommitGateRefusesTelemetry(unittest.TestCase):

    def test_telemetry_paths_are_rejected_at_any_depth(self):
        files = [WAL, "apps/web/.along/telemetry/spool/r.wal", ".along/telemetry/.gitignore",
                 "docs/telemetry/notes.md", ".along/telemetryx/a.wal", "scripts/alongkit/telemetry/spool.py"]
        found = [loc for loc, _ in repochecks.check_untracked_exports(files, lambda _p: "", {})]
        self.assertEqual(sorted(found), sorted([WAL, "apps/web/.along/telemetry/spool/r.wal",
                                                ".along/telemetry/.gitignore"]))

    def test_message_names_the_fix(self):
        (_, message), = repochecks.check_untracked_exports([WAL], lambda _p: "", {})
        self.assertIn("telemetry", message)
        self.assertIn("git rm --cached", message)

    def test_staging_a_spool_file_is_refused_at_pre_commit(self):
        root = hermetic.temp_dir(self, "telemetry-precommit")
        _ts_git_init(root)
        for key, value in (("user.email", "t@example.com"), ("user.name", "t"), ("core.autocrlf", "false")):
            subprocess.run(["git", "config", key, value], cwd=root, check=True)
        for rel, text in ((".along/ISSUES.md", "# Issues\n"), (WAL, "{}\n")):
            path = os.path.join(root, *rel.split("/"))
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(text)
        subprocess.run(["git", "add", "-f", "-A"], cwd=root, check=True)  # forced past any ignore rule
        gates = {v.gate for v in gitgates.check_pre_commit(root)}
        self.assertIn("untracked_exports", gates)


if __name__ == "__main__":
    unittest.main()
