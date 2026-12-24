#!/usr/bin/env python3
"""
tests/test_release_ci_check.py - hermetic tests for release CI precondition checks.

REQ-1: Lookup CI status of HEAD commit via `gh run list --commit <sha>`.
REQ-2: Green -> proceed; failed -> abort with run URL; pending/missing -> abort with hint,
       unless --skip-ci with a reason is given.
REQ-3: No gh, no remote, or no workflow files -> warning, not a block.
REQ-4: Repository opt-out / workflow name in .along/config.json.
"""

from __future__ import annotations

import io
import json
import os
import shutil
import sys
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS_DIR = os.path.join(REPO_ROOT, "scripts")
TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
for _path in (SCRIPTS_DIR, TESTS_DIR):
    if _path not in sys.path:
        sys.path.insert(0, _path)

import hermetic
from alongkit import gates, proc, textio
from along_version_bump import check_ci_precondition, release_preflight, ReleaseAborted


class ReleaseCiCheckFixtureCase(unittest.TestCase):
    """Hermetic test fixture for release CI precondition checks."""

    def setUp(self):
        self.root = hermetic.make_repo_fixture(prefix="along-ci-check-")
        self.workflows_dir = os.path.join(self.root, ".github", "workflows")
        os.makedirs(self.workflows_dir, exist_ok=True)
        self.workflow_file = os.path.join(self.workflows_dir, "tests.yml")
        textio.write_text(self.workflow_file, "name: Tests\non: [push]\njobs: {}\n")
        self.head_sha = "1234567890abcdef1234567890abcdef12345678"

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def write_config(self, release_cfg: dict):
        config_path = os.path.join(self.root, ".along", "config.yaml")
        lines = ["version: 1", "release:"]
        for k, v in release_cfg.items():
            lines.append(f"  {k}: {json.dumps(v)}")
        textio.write_text(config_path, "\n".join(lines) + "\n")


class TestReleaseCiCheck(ReleaseCiCheckFixtureCase):

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_green_proceeds(self, mock_run_capture, mock_git, mock_which):
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        runs = [
            {
                "workflowName": "Tests",
                "name": "Tests",
                "status": "completed",
                "conclusion": "success",
                "url": "https://github.com/actdim/along/actions/runs/100",
            }
        ]
        mock_run_capture.return_value = proc.Result(
            ["gh"], 0, json.dumps(runs), ""
        )

        # Must not raise
        check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertTrue(mock_run_capture.called)

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_failed_aborts_with_url(self, mock_run_capture, mock_git, mock_which):
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        runs = [
            {
                "workflowName": "Tests",
                "name": "Tests",
                "status": "completed",
                "conclusion": "failure",
                "url": "https://github.com/actdim/along/actions/runs/101",
            }
        ]
        mock_run_capture.return_value = proc.Result(
            ["gh"], 0, json.dumps(runs), ""
        )

        with self.assertRaises(ReleaseAborted) as ctx:
            check_ci_precondition(self.root, head_sha=self.head_sha)
        err = str(ctx.exception)
        self.assertIn("failure", err)
        self.assertIn("Tests", err)
        self.assertIn("https://github.com/actdim/along/actions/runs/101", err)

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_cancelled_and_timed_out_abort(self, mock_run_capture, mock_git, mock_which):
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        for conclusion in ("cancelled", "timed_out"):
            runs = [
                {
                    "workflowName": "Tests",
                    "status": "completed",
                    "conclusion": conclusion,
                    "url": f"https://github.com/actdim/along/actions/runs/{conclusion}",
                }
            ]
            mock_run_capture.return_value = proc.Result(["gh"], 0, json.dumps(runs), "")
            with self.assertRaises(ReleaseAborted) as ctx:
                check_ci_precondition(self.root, head_sha=self.head_sha)
            self.assertIn(conclusion, str(ctx.exception))

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_pending_aborts_with_hint(self, mock_run_capture, mock_git, mock_which):
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        for status in ("in_progress", "queued", "pending"):
            runs = [
                {
                    "workflowName": "Tests",
                    "status": status,
                    "conclusion": "",
                    "url": "https://github.com/actdim/along/actions/runs/200",
                }
            ]
            mock_run_capture.return_value = proc.Result(["gh"], 0, json.dumps(runs), "")
            with self.assertRaises(ReleaseAborted) as ctx:
                check_ci_precondition(self.root, head_sha=self.head_sha)
            err = str(ctx.exception)
            self.assertIn(status, err)
            self.assertIn("--skip-ci", err)

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_missing_runs_aborts_with_hint(self, mock_run_capture, mock_git, mock_which):
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        mock_run_capture.return_value = proc.Result(["gh"], 0, "[]", "")

        with self.assertRaises(ReleaseAborted) as ctx:
            check_ci_precondition(self.root, head_sha=self.head_sha)
        err = str(ctx.exception)
        self.assertIn("no CI runs recorded", err)
        self.assertIn("--skip-ci", err)

    @patch("shutil.which", return_value=None)
    def test_ci_no_gh_warns_and_proceeds(self, mock_which):
        buf = io.StringIO()
        with patch("sys.stderr", buf):
            check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertIn("'gh' CLI not found; skipping CI check", buf.getvalue())

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    def test_ci_no_remote_warns_and_proceeds(self, mock_git, mock_which):
        mock_git.return_value = proc.Result(["git", "remote"], 0, "", "")
        buf = io.StringIO()
        with patch("sys.stderr", buf):
            check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertIn("no git remote; skipping CI check", buf.getvalue())

    def test_ci_no_workflow_files_warns_and_proceeds(self):
        os.remove(self.workflow_file)
        buf = io.StringIO()
        with patch("sys.stderr", buf):
            check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertIn("no workflow files in .github/workflows/; skipping CI check", buf.getvalue())

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.run_capture")
    def test_ci_opt_out_in_config(self, mock_run_capture, mock_which):
        self.write_config({"require_ci": False})
        # When require_ci is false, it returns early without querying runs
        check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertFalse(mock_run_capture.called)

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_specific_workflow_filtering_success(self, mock_run_capture, mock_git, mock_which):
        self.write_config({"ci_workflow": "Tests"})
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        runs = [
            {
                "workflowName": "Docs",
                "status": "completed",
                "conclusion": "failure",
                "url": "http://docs",
            },
            {
                "workflowName": "Tests",
                "status": "completed",
                "conclusion": "success",
                "url": "http://tests",
            },
        ]
        mock_run_capture.return_value = proc.Result(["gh"], 0, json.dumps(runs), "")

        # Tests workflow is green, Docs failure is filtered out
        check_ci_precondition(self.root, head_sha=self.head_sha)

    @patch("shutil.which", return_value="/usr/bin/gh")
    @patch("alongkit.proc.git")
    @patch("alongkit.proc.run_capture")
    def test_ci_specific_workflow_missing_aborts(self, mock_run_capture, mock_git, mock_which):
        self.write_config({"ci_workflow": "Tests"})
        mock_git.side_effect = lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, self.head_sha, "")
        )
        runs = [
            {
                "workflowName": "Docs",
                "status": "completed",
                "conclusion": "success",
                "url": "http://docs",
            }
        ]
        mock_run_capture.return_value = proc.Result(["gh"], 0, json.dumps(runs), "")

        with self.assertRaises(ReleaseAborted) as ctx:
            check_ci_precondition(self.root, head_sha=self.head_sha)
        self.assertIn("no CI runs for workflow 'Tests'", str(ctx.exception))

    def test_ci_skip_ci_with_reason_proceeds(self):
        buf = io.StringIO()
        with patch("sys.stderr", buf):
            check_ci_precondition(self.root, head_sha=self.head_sha, skip_ci=True, skip_reason="emergency hotfix")
        self.assertIn("Release CI precondition skipped: emergency hotfix", buf.getvalue())

    def test_ci_skip_ci_without_reason_aborts(self):
        for invalid_reason in (None, "", "   "):
            with self.assertRaises(ReleaseAborted) as ctx:
                check_ci_precondition(self.root, head_sha=self.head_sha, skip_ci=True, skip_reason=invalid_reason)
            self.assertIn("--skip-ci requires --reason", str(ctx.exception))

    @patch("along_version_bump.check_ci_precondition")
    @patch("alongkit.gates.run_test_gate", return_value=gates.TESTS_PASSED)
    @patch("alongkit.gates.run_sanitizer")
    @patch("alongkit.gates.link_integrity_gate", return_value=True)
    def test_release_preflight_passes_skip_ci_to_precondition(
        self, mock_link, mock_sanitizer, mock_test_gate, mock_check_ci
    ):
        mock_report = MagicMock()
        mock_report.clean = True
        mock_report.skipped = []
        mock_report.files_scanned = 1
        mock_sanitizer.return_value = mock_report

        release_preflight(self.root, skip_ci=True, skip_reason="hotfix")
        mock_check_ci.assert_called_once_with(
            self.root, head_sha=None, skip_ci=True, skip_reason="hotfix"
        )

    @patch("along_version_bump.check_ci_precondition")
    @patch("alongkit.gates.run_test_gate", return_value=gates.TESTS_FAILED)
    def test_release_preflight_aborts_on_test_failure(self, mock_test_gate, mock_check_ci):
        with self.assertRaises(ReleaseAborted):
            release_preflight(self.root)

    @patch("along_version_bump.check_ci_precondition")
    @patch("alongkit.gates.run_test_gate", return_value=gates.TESTS_PASSED)
    @patch("alongkit.gates.run_sanitizer")
    @patch("alongkit.gates.link_integrity_gate", return_value=False)
    def test_release_preflight_aborts_on_broken_links(
        self, mock_link, mock_sanitizer, mock_test_gate, mock_check_ci
    ):
        mock_report = MagicMock()
        mock_report.clean = True
        mock_report.skipped = []
        mock_report.files_scanned = 1
        mock_sanitizer.return_value = mock_report

        with self.assertRaises(ReleaseAborted) as ctx:
            release_preflight(self.root)
        self.assertIn("broken relative Markdown links", str(ctx.exception))


_RELEASE_WORKFLOW = """name: Tests
on:
  push:
  workflow_dispatch:
    inputs:
      jobs:
        type: string
        default: all
jobs:
  select:
    name: Select jobs
    runs-on: ubuntu-latest
  python:
    name: Python ${{ matrix.python }} / ${{ matrix.os }}
    needs: select
    runs-on: ubuntu-latest
  gates:
    name: Typography and links
    needs: [select]
    runs-on: ubuntu-latest
  dashboard-ui:
    name: Dashboard UI type check
    needs: select
    runs-on: ubuntu-latest
  docker:
    name: Docker image & firewall integration
    needs: select
    runs-on: ubuntu-latest
"""

_PY_CELLS = ("Python 3.11 / ubuntu-latest", "Python 3.13 / windows-latest")


def _job(name, conclusion="success", status="completed"):
    return {"name": name, "status": status, "conclusion": conclusion, "url": f"https://ci/{name}"}


def _jobs(python="success", gates="success", ui="success", docker="success"):
    """Jobs of one Tests run; a `skipped` matrix job keeps its unexpanded name, as on GitHub."""
    jobs = [_job("Select jobs")]
    if python == "skipped":
        jobs.append(_job("Python ${{ matrix.python }} / ${{ matrix.os }}", "skipped"))
    else:
        jobs += [_job(n, python) for n in _PY_CELLS]
    jobs += [_job("Typography and links", gates), _job("Dashboard UI type check", ui),
             _job("Docker image & firewall integration", docker)]
    return jobs


class TestReleaseCiJobs(ReleaseCiCheckFixtureCase):
    """[debt--release-ci-precondition-skipped-jobs]: listed release jobs must have run and passed."""

    def setUp(self):
        super().setUp()
        textio.write_text(self.workflow_file, _RELEASE_WORKFLOW)
        self.write_config({"ci_workflow": "Tests", "ci_jobs": ["python", "dashboard-ui"]})
        self.which = patch("shutil.which", return_value="/usr/bin/gh")
        self.which.start()
        self.addCleanup(self.which.stop)
        self.git = patch("alongkit.proc.git", side_effect=lambda args, cwd=None: (
            proc.Result(args, 0, "origin\n", "") if "remote" in args
            else proc.Result(args, 0, "main\n", "") if "--abbrev-ref" in args
            else proc.Result(args, 0, self.head_sha, "")))
        self.git.start()
        self.addCleanup(self.git.stop)

    def run_check(self, runs):
        """runs: [(created_at, event, jobs)]; gh run list / gh run view are answered from it."""
        listed = [{"databaseId": 100 + i, "workflowName": "Tests", "name": "Tests", "status": "completed",
                   "conclusion": "success", "url": f"https://ci/run/{100 + i}", "createdAt": created,
                   "event": event} for i, (created, event, _) in enumerate(runs)]
        by_id = {str(100 + i): jobs for i, (_, _, jobs) in enumerate(runs)}

        def fake(cmd, cwd=None, **_):
            if cmd[:3] == ["gh", "run", "list"]:
                return proc.Result(cmd, 0, json.dumps(listed), "")
            if cmd[:3] == ["gh", "run", "view"]:
                return proc.Result(cmd, 0, json.dumps({"jobs": by_id[cmd[3]]}), "")
            raise AssertionError(f"unexpected command {cmd}")

        with patch("alongkit.proc.run_capture", side_effect=fake), \
                patch("sys.stdout", new_callable=io.StringIO) as out:
            check_ci_precondition(self.root, head_sha=self.head_sha)
        return out.getvalue()

    def assert_aborts(self, runs, *fragments):
        with self.assertRaises(ReleaseAborted) as ctx:
            self.run_check(runs)
        for fragment in fragments:
            self.assertIn(fragment, str(ctx.exception))
        return str(ctx.exception)

    def test_all_skipped_run_is_rejected(self):
        msg = self.assert_aborts(
            [("2026-12-23T10:00:00Z", "push", _jobs("skipped", "skipped", "skipped", "skipped"))],
            "Not run (skipped or absent): python, dashboard-ui",
            'gh workflow run tests.yml --ref main -f jobs="python gates dashboard-ui"')
        self.assertNotIn("docker", msg)

    def test_gates_and_python_only_names_dashboard_ui(self):
        msg = self.assert_aborts(
            [("2026-12-23T10:00:00Z", "push", _jobs("success", "success", "skipped", "skipped"))],
            "Not run (skipped or absent): dashboard-ui")
        self.assertNotIn("python,", msg)

    def test_release_list_with_skipped_docker_passes(self):
        out = self.run_check([("2026-12-23T10:00:00Z", "push", _jobs(docker="skipped"))])
        self.assertIn("python, dashboard-ui passed", out)

    def test_failed_docker_does_not_block(self):
        self.run_check([("2026-12-23T10:00:00Z", "push", _jobs(docker="failure"))])

    def test_gates_is_not_required(self):
        """REQ-3"""
        self.run_check([("2026-12-23T10:00:00Z", "push", _jobs(gates="skipped", docker="skipped"))])

    def test_skipped_push_run_plus_green_dispatch_passes(self):
        """REQ-2"""
        self.run_check([
            ("2026-12-23T10:00:00Z", "push", _jobs("skipped", "skipped", "skipped", "skipped")),
            ("2026-12-23T11:00:00Z", "workflow_dispatch", _jobs(docker="skipped")),
        ])

    def test_newest_run_that_ran_a_job_decides(self):
        self.run_check([
            ("2026-12-23T10:00:00Z", "push", _jobs(python="failure")),
            ("2026-12-23T11:00:00Z", "workflow_dispatch", _jobs(docker="skipped")),
        ])
        self.assert_aborts([
            ("2026-12-23T10:00:00Z", "workflow_dispatch", _jobs(docker="skipped")),
            ("2026-12-23T11:00:00Z", "push", _jobs(python="failure")),
        ], "Failed: Python 3.11 / ubuntu-latest")

    def test_failed_python_cell_is_named(self):
        jobs = _jobs(docker="skipped")
        jobs[2]["conclusion"] = "failure"  # Python 3.13 / windows-latest
        msg = self.assert_aborts([("2026-12-23T10:00:00Z", "push", jobs)],
                                 "Failed: Python 3.13 / windows-latest: https://ci/Python 3.13 / windows-latest")
        self.assertNotIn("Python 3.11", msg)

    def test_running_job_is_not_finished(self):
        jobs = _jobs(docker="skipped")
        jobs[-2] = _job("Dashboard UI type check", conclusion="", status="in_progress")
        self.assert_aborts([("2026-12-23T10:00:00Z", "push", jobs)],
                           "Not finished: Dashboard UI type check")

    def test_unknown_job_id_is_a_config_error(self):
        self.write_config({"ci_workflow": "Tests", "ci_jobs": ["python", "web"]})
        self.assert_aborts([("2026-12-23T10:00:00Z", "push", _jobs())],
                           "release.ci_jobs names job(s) not in tests.yml: web")

    def test_ci_jobs_without_workflow_is_a_config_error(self):
        self.write_config({"ci_jobs": ["python"]})
        self.assert_aborts([("2026-12-23T10:00:00Z", "push", _jobs())], "needs release.ci_workflow")

    def test_without_ci_jobs_an_all_skipped_run_is_rejected(self):
        self.write_config({"ci_workflow": "Tests"})
        self.assert_aborts([("2026-12-23T10:00:00Z", "push", _jobs("skipped", "skipped", "skipped", "skipped"))],
                           "CI ran no jobs on commit 12345678")
        self.run_check([("2026-12-23T10:00:00Z", "push", _jobs(docker="skipped"))])


if __name__ == "__main__":
    unittest.main()
