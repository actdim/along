#!/usr/bin/env python3
"""
tests/test_test_gate_records.py - test_before_stop reads test runs from their records.

[debt--gates-drop-command-parsing] step 7: a command line is never a test run. The Stop gate
passes when a run recorded in `testruns` started after the last edit and covers the approved
policy, or is a `targeted` run (D2); its result does not matter (D1). `doc` and `targeted`
records never stand for a run of the tree, so commit, wrap and bump still run the suite.
"""

from __future__ import annotations

import os
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
SCRIPTS_DIR = os.path.join(os.path.dirname(TESTS_DIR), "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

from alongkit import bootstrap  # noqa: F401  (ruamel.yaml before the engines)
from alongkit import lifecycle, session, testruns, textio
import hermetic
from alongkit.hooks import HookEvent, HookEventType
from alongkit.hooks import predicates

CLEAN_ENV = {k: v for k, v in os.environ.items() if k not in session.SESSION_ENV_VARS}


def _records_git(cwd: str, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


class _RecordsFixture(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, CLEAN_ENV, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.root = hermetic.temp_dir(self, "gate-records")
        os.makedirs(os.path.join(self.root, ".along", "ISSUES"))
        os.makedirs(os.path.join(self.root, "src"))
        textio.write_text(os.path.join(self.root, "src", "app.py"), "v1\n")
        _records_git(self.root, "init", "-q")
        _records_git(self.root, "config", "user.name", "Test")
        _records_git(self.root, "config", "user.email", "test@example.com")
        _records_git(self.root, "add", ".")
        _records_git(self.root, "commit", "-q", "-m", "init")

    def edit(self, rel: str = "src/app.py", content: str = "v2\n", root: str = "") -> None:
        root = root or self.root
        full = os.path.join(root, rel)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        textio.write_text(full, content)
        predicates.record_tool_activity(HookEvent(
            event_type=HookEventType.POST_TOOL_USE, tool_name="write_to_file",
            tool_args={"TargetFile": full, "CodeContent": content},
            workspace_root=root), repo_root=root)

    def stop(self, root: str = "", **options):
        root = root or self.root
        return predicates.check_test_before_stop(
            HookEvent(event_type=HookEventType.STOP, workspace_root=root), repo_root=root,
            options={"enforce_unbound": True, **options})

    def run_recorded(self, ok: bool = True, mode: str = "full", scope: str = "", root: str = "",
                     started: str = "") -> None:
        root = root or self.root
        if not started:
            # The clock can give an edit and a run one reading (about 15 ms on Windows).
            edit_at = testruns.parse_time(predicates.load_activity_trace(root).get("last_edit_time"))
            now = datetime.now(timezone.utc)
            started = max(now, edit_at + timedelta(milliseconds=1)).isoformat() if edit_at else now.isoformat()
        testruns.record_run(root, ok, testruns.tree_hash(root), "test.py", mode=mode, scope=scope,
                            started=started)


class TestStopGateByRecords(_RecordsFixture):
    def test_edit_without_a_run_is_held(self):
        self.edit()
        msg = self.stop()
        self.assertIn("test-before-stop", msg or "")
        self.assertIn("No test run is recorded after the last edit (src/app.py)", msg or "")

    def test_green_run_after_the_edit_passes(self):
        self.edit()
        self.run_recorded(ok=True)
        self.assertIsNone(self.stop())

    def test_red_run_after_the_edit_passes_and_stays_red_in_the_record(self):
        self.edit()
        self.run_recorded(ok=False)
        self.assertIsNone(self.stop())
        self.assertFalse(testruns.load_runs(self.root)[-1]["ok"])

    def test_edit_after_the_run_is_held_again(self):
        self.edit()
        self.run_recorded()
        self.edit(content="v3\n")
        self.assertIn("test-before-stop", self.stop() or "")

    def test_run_and_edit_in_the_same_second_are_ordered_by_started(self):
        self.edit()
        trace = predicates.load_activity_trace(self.root)
        edit_at = testruns.parse_time(trace["last_edit_time"])
        before = (edit_at - timedelta(microseconds=300)).isoformat()
        testruns.record_run(self.root, True, None, "test.py", started=before)
        self.assertIn("test-before-stop", self.stop() or "")
        after = (edit_at + timedelta(microseconds=300)).isoformat()
        testruns.record_run(self.root, True, None, "test.py", started=after)
        self.assertIsNone(self.stop())

    def test_old_records_without_started_use_ts(self):
        self.edit()
        later = (datetime.now(timezone.utc) + timedelta(seconds=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        textio.write_text(os.path.join(self.root, ".along", "diagnostics", testruns.TEST_RUNS_FILENAME),
                          f'[{{"tree_hash": null, "ok": true, "source": "old", "mode": "full", "scope": "", '
                          f'"ts": "{later}"}}]\n')
        self.assertIsNone(self.stop())

    def test_scoped_run_against_a_full_requirement_is_held_with_the_modes_named(self):
        self.edit()
        self.run_recorded(mode="scoped", scope="api")
        msg = (self.stop() or "").lower()
        self.assertIn("last run after it was scoped (api)", msg)
        self.assertIn("approved policy needs full", msg)

    def test_targeted_run_satisfies_stop_but_is_never_a_run_of_the_tree(self):
        self.edit()
        tree = testruns.tree_hash(self.root)
        self.run_recorded(mode=testruns.MODE_TARGETED)
        self.assertIsNone(self.stop())
        self.assertIsNone(testruns.green_run_for(self.root, tree))
        self.run_recorded(mode=testruns.MODE_DOC)
        self.assertIsNone(testruns.green_run_for(self.root, tree))

    def test_covers_run_never_takes_doc_or_targeted(self):
        for run_mode in (testruns.MODE_DOC, testruns.MODE_TARGETED):
            for req in (("full", ""), ("affected", ""), ("scoped", "api")):
                with self.subTest(run_mode=run_mode, req=req):
                    self.assertFalse(testruns.covers_run(run_mode, "api", *req))

    def test_doc_only_edit_with_count_docs(self):
        self.edit("docs/topic--x.md", "# x\n")
        self.assertIn("test-before-stop", self.stop(count_docs=True) or "")
        self.run_recorded(mode=testruns.MODE_DOC)
        self.assertIsNone(self.stop(count_docs=True))

    def test_doc_edit_after_a_green_run_passes_without_count_docs(self):
        self.run_recorded()
        self.edit("docs/topic--x.md", "# x\n")
        self.assertIsNone(self.stop())

    def test_doc_run_does_not_satisfy_a_source_edit(self):
        self.edit()
        self.run_recorded(mode=testruns.MODE_DOC)
        self.assertIn("test-before-stop", self.stop() or "")

    def test_a_test_command_line_alone_is_not_a_run(self):
        self.edit()
        for cmd in ("pytest -q", "python .along/scripts/test.py", "along test", "npm test"):
            predicates.record_tool_activity(HookEvent(
                event_type=HookEventType.PRE_TOOL_USE, tool_name="run_command",
                tool_args={"CommandLine": cmd}, workspace_root=self.root), repo_root=self.root)
        self.assertIn("test-before-stop", self.stop() or "")

    def test_unbound_session_passes(self):
        self.edit()
        msg = predicates.check_test_before_stop(
            HookEvent(event_type=HookEventType.STOP, workspace_root=self.root), repo_root=self.root)
        self.assertIsNone(msg)

    def test_tests_none_policy_passes(self):
        textio.write_text(os.path.join(self.root, ".along", "config.yaml"), "verify:\n  tests: none\n")
        self.edit()
        self.assertIsNone(self.stop())

    def test_run_recorded_in_the_enclosing_context_is_found(self):
        sub = os.path.join(self.root, "pkg")
        os.makedirs(os.path.join(sub, ".along", "ISSUES"))
        self.edit("src/mod.py", "x = 1\n", root=sub)
        self.assertIn("test-before-stop", self.stop(root=sub) or "")
        self.run_recorded(root=self.root)
        self.assertIsNone(self.stop(root=sub))


class TestRecordedModes(_RecordsFixture):
    def test_recorded_test_mode_from_along_test_arguments(self):
        cases = {
            (): "full",
            ("-q",): "full",
            ("-n", "8"): "full",
            ("--doc",): testruns.MODE_DOC,
            ("tests/test_x.py",): testruns.MODE_TARGETED,
            ("-k", "foo"): testruns.MODE_TARGETED,
            ("-kfoo",): testruns.MODE_TARGETED,
            ("--unit",): testruns.MODE_TARGETED,
        }
        for args, expected in cases.items():
            with self.subTest(args=args):
                self.assertEqual(lifecycle.recorded_test_mode(args, "full"), expected)

    def test_lifecycle_records_a_targeted_run_as_targeted(self):
        code = lifecycle.run_lifecycle_command(
            "test", [sys.executable, "-c", "print('1 passed')"], self.root, "raw",
            test_mode="full", run_args=["tests/test_x.py"])
        self.assertEqual(code, 0)
        last = testruns.load_runs(self.root)[-1]
        self.assertEqual(last["mode"], testruns.MODE_TARGETED)
        self.assertTrue(last.get("started"))

    def test_scaffolded_test_hook_records_its_run(self):
        hook = os.path.join(self.root, ".along", "scripts", "test.py")
        textio.write_text(hook, lifecycle.render_lifecycle_script(
            "test", base_cmd=[sys.executable, "-c", "pass"], status_tag="verified"))
        env = dict(os.environ, PYTHONPATH=SCRIPTS_DIR)
        res = subprocess.run([sys.executable, hook, "tests/test_x.py"], cwd=self.root, env=env,
                             capture_output=True, text=True)
        self.assertEqual(res.returncode, 0, res.stderr)
        last = testruns.load_runs(self.root)[-1]
        self.assertEqual(last["mode"], testruns.MODE_TARGETED)
        self.assertTrue(last["ok"])
        self.assertTrue(last.get("started"))


if __name__ == "__main__":
    unittest.main()
