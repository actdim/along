#!/usr/bin/env python3
"""tests/test_daemon_subprocess_pool.py - Hermetic tests for subprocess worker pool, worktrees, and resume."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import daemon, handoff, orchestrator, proc, session, textio, worktree
from alongkit.runner.base import BaseRunner, RunResult


def _wait_until(predicate, timeout: float = 20.0, interval: float = 0.1) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(interval)
    return False


class _ScriptedRunner(BaseRunner):
    """In-memory runner for testing CrossRuntimeOrchestrator resume behavior."""

    runtime = "claude-code"

    def __init__(self, *, handler, **kwargs) -> None:
        kwargs.pop("runtime", None)
        super().__init__(**kwargs)
        self._handler = handler

    def _build_command(self, **kwargs):
        return ["scripted"]

    def execute_run(self, **kwargs) -> dict:
        out = self._handler(self, kwargs)
        res = RunResult(
            run_id=f"scripted-{int(time.time() * 1000)}",
            outcome=out.get("outcome", "done"),
            exit_code=0 if out.get("outcome", "done") == "done" else 1,
            stdout=out.get("stdout", ""),
            stderr="",
            text=out.get("text", ""),
        )
        self.last_result = res
        return {"outcome": res.outcome, "exit_code": res.exit_code, "text": res.text}


class TestDaemonSubprocessPool(unittest.TestCase):
    """Exercise real child subprocess pool, worktree concurrency, orphan safety, and resume."""

    def _init_repo(self) -> None:
        proc.git(["init"], cwd=self.repo, check=True)
        proc.git(["config", "user.name", "Along Test"], cwd=self.repo, check=True)
        proc.git(["config", "user.email", "test@along.local"], cwd=self.repo, check=True)
        textio.write_text(os.path.join(self.repo, "README.md"), "# Test Repo\n", newline="\n")
        proc.git(["add", "."], cwd=self.repo, check=True)
        proc.git(["commit", "-m", "initial commit"], cwd=self.repo, check=True)

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-subproc-pool-")
        self._init_repo()
        iso_home = hermetic.isolated_home()
        self._env_patch = patch.dict(
            os.environ,
            {"HOME": iso_home, "USERPROFILE": iso_home, "ALONG_HOME": os.path.join(iso_home, ".along")},
            clear=False,
        )
        self._env_patch.start()

    def tearDown(self) -> None:
        self._env_patch.stop()
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_headless_alongkit_daemon_requires_zero_fastapi(self) -> None:
        """ADR-2026-10-29: Core alongkit daemon must import and run without FastAPI/Uvicorn."""
        probe = os.path.join(self.repo, "headless_probe.py")
        textio.write_text(
            probe,
            "\n".join([
                "import builtins, sys",
                f"sys.path.insert(0, {hermetic.SCRIPTS_DIR!r})",
                "real_imp = builtins.__import__",
                "def block_dash(name, *a, **kw):",
                "    if name.split('.')[0] in ('fastapi', 'uvicorn', 'pydantic', 'dashboard'):",
                "        raise ImportError(f'blocked {name}')",
                "    return real_imp(name, *a, **kw)",
                "builtins.__import__ = block_dash",
                "from alongkit import daemon, service_config, auth",
                "from alongkit.commands import daemon as daemon_cmd",
                "assert callable(daemon.RunnerDaemon)",
                "assert callable(daemon_cmd.handle_daemon_command)",
                "print('OK')",
            ]) + "\n",
        )
        res = proc.run_python([probe], cwd=self.repo, env=hermetic.isolated_home_env())
        self.assertTrue(res.ok, f"Headless import failed: {res.stderr}\n{res.stdout}")
        self.assertIn("OK", res.stdout)

    def test_concurrent_pipeline_runs_use_unique_worktrees_and_cleanup(self) -> None:
        pipe_file = os.path.join(self.repo, "concurrent_pipe.yaml")
        helper_py = os.path.join(self.repo, "worker_check.py")
        marker_dir = tempfile.mkdtemp(prefix="along-conc-markers-")
        self.addCleanup(lambda: shutil.rmtree(marker_dir, ignore_errors=True))

        textio.write_text(
            helper_py,
            "\n".join([
                "import os, sys, time",
                "tag = sys.argv[1]",
                "mdir = sys.argv[2]",
                "with open(os.path.join(mdir, f'{tag}.cwd'), 'w', encoding='utf-8') as f:",
                "    f.write(os.getcwd())",
                "with open(os.path.join(mdir, f'{tag}.start'), 'w', encoding='utf-8') as f:",
                "    f.write(str(time.time()))",
                "time.sleep(0.6)",
                "with open(os.path.join(mdir, f'{tag}.done'), 'w', encoding='utf-8') as f:",
                "    f.write('ok')",
            ]) + "\n",
        )
        textio.write_text(
            pipe_file,
            "\n".join([
                "name: concurrent-test",
                "vars:",
                "  tag: run1",
                f"  mdir: {marker_dir}",
                "stages:",
                "  - id: step_one",
                f"    run: '\"{sys.executable}\" \"{helper_py}\" {{tag}} \"{{mdir}}\"'",
            ]) + "\n",
        )
        proc.git(["add", "."], cwd=self.repo, check=True)
        proc.git(["commit", "-m", "add concurrent test pipeline"], cwd=self.repo, check=True)

        d = daemon.RunnerDaemon(
            repo_root=self.repo,
            concurrency=2,
            log_to_stdout=False,
        )
        self.assertTrue(d.use_worktree, "concurrency > 1 must force worktree=True")
        d.start_supervisor()
        try:
            r1 = d.enqueue_run(kind="pipeline", pipeline=pipe_file, set_vars={"tag": "one"}, dispatch_now=False)
            r2 = d.enqueue_run(kind="pipeline", pipeline=pipe_file, set_vars={"tag": "two"}, dispatch_now=False)
            d.step_supervisor()

            done = _wait_until(
                lambda: (
                    (d.get_run(r1["run_id"]) or {}).get("status") == "completed"
                    and (d.get_run(r2["run_id"]) or {}).get("status") == "completed"
                ),
                timeout=25.0,
            )
            self.assertTrue(done, f"Runs did not complete in time: {d.get_run(r1['run_id'])}, {d.get_run(r2['run_id'])}")

            cwd1 = textio.read_text(os.path.join(marker_dir, "one.cwd")).strip()
            cwd2 = textio.read_text(os.path.join(marker_dir, "two.cwd")).strip()
            self.assertNotEqual(os.path.normcase(cwd1), os.path.normcase(cwd2))
            self.assertIn(f"run-{r1['run_id']}", cwd1)
            self.assertIn(f"run-{r2['run_id']}", cwd2)

            # Ephemeral ad-hoc pipeline worktrees should be cleaned up on completion
            self.assertFalse(os.path.exists(cwd1))
            self.assertFalse(os.path.exists(cwd2))
        finally:
            d.stop_supervisor()

    def test_exclusive_issue_lock_rejects_duplicate_and_allows_distinct(self) -> None:
        pipe_file = os.path.join(self.repo, "sleep_pipe.yaml")
        textio.write_text(
            pipe_file,
            "\n".join([
                "name: sleep-pipe",
                "stages:",
                "  - id: wait",
                f"    run: '\"{sys.executable}\" -c \"import time; time.sleep(10)\"'",
            ]) + "\n",
        )
        proc.git(["add", "."], cwd=self.repo, check=True)
        proc.git(["commit", "-m", "add sleep pipe"], cwd=self.repo, check=True)

        d = daemon.RunnerDaemon(repo_root=self.repo, concurrency=2, log_to_stdout=False)
        d.start_supervisor()
        try:
            r1 = d.enqueue_run(kind="pipeline", pipeline=pipe_file, slug="feat--alpha", dispatch_now=True)
            self.assertEqual(r1["status"], "running")

            # Same slug must be rejected while active
            with self.assertRaises(daemon.RunConflictError):
                d.enqueue_run(kind="pipeline", pipeline=pipe_file, slug="feat--alpha", dispatch_now=False)

            # Distinct slug succeeds in its own worktree
            r2 = d.enqueue_run(kind="pipeline", pipeline=pipe_file, slug="feat--beta", dispatch_now=True)
            self.assertIn(r2["status"], ("queued", "running"))

            # Stop both subprocesses cleanly via kill_process_tree
            s1 = d.stop_run(r1["run_id"])
            s2 = d.stop_run(r2["run_id"])
            self.assertEqual(s1["status"], "cancelled")
            self.assertEqual(s2["status"], "cancelled")
        finally:
            d.stop_supervisor()

    def test_orphan_reconciliation_checks_pid_identity_before_signalling(self) -> None:
        # Record a fake running run pointing to OUR OWN live PID with a MISMATCHED pid_token
        run_id = "run-reused-pid-test"
        daemon.save_run_record(self.repo, {
            "schema": 1,
            "run_id": run_id,
            "kind": "issue",
            "target": "task--fixture-sample-task",
            "slug": "task--fixture-sample-task",
            "status": "running",
            "pid": os.getpid(),
            "pid_token": "stale-wrong-start-time-token",
            "events_file": daemon.get_run_events_path(self.repo, run_id),
            "created_at": "2026-12-08T00:00:00Z",
        })

        with patch("alongkit.proc.kill_process_tree") as mock_kill:
            reconciled = daemon.reconcile_orphaned_runs(self.repo)
        mock_kill.assert_not_called()
        self.assertEqual(len(reconciled), 1)
        rec = daemon.load_run_record(self.repo, run_id)
        self.assertEqual(rec["status"], "interrupted")
        self.assertIsNone(rec["pid"])

        # Also test stop_run on unverified PID never calls kill_process_tree
        run_id2 = "run-stop-reused-pid"
        daemon.save_run_record(self.repo, {
            "schema": 1,
            "run_id": run_id2,
            "kind": "issue",
            "target": "task--fixture-sample-task",
            "slug": "task--fixture-sample-task",
            "status": "running",
            "pid": os.getpid(),
            "pid_token": "wrong-token",
            "events_file": daemon.get_run_events_path(self.repo, run_id2),
            "created_at": "2026-12-08T00:00:00Z",
        })
        d = daemon.RunnerDaemon(repo_root=self.repo, log_to_stdout=False)
        with patch("alongkit.proc.kill_process_tree") as mock_kill:
            stopped = d.stop_run(run_id2)
        mock_kill.assert_not_called()
        self.assertEqual(stopped["status"], "interrupted")

    def test_pipeline_needs_input_checkpoint_and_resume_skips_completed_stages(self) -> None:
        state_dir = tempfile.mkdtemp(prefix="along-resume-state-")
        self.addCleanup(lambda: shutil.rmtree(state_dir, ignore_errors=True))
        stage1_count = os.path.join(state_dir, "stage1.count")
        allow_stage2 = os.path.join(state_dir, "allow.flag")
        stage2_script = os.path.join(self.repo, "stage2_gate.py")
        stage1_script = os.path.join(self.repo, "stage1_work.py")
        stage3_script = os.path.join(self.repo, "stage3_done.py")

        textio.write_text(
            stage1_script,
            "\n".join([
                "import os, sys",
                "cpath = sys.argv[1]",
                "cur = int(open(cpath).read().strip()) if os.path.isfile(cpath) else 0",
                "with open(cpath, 'w') as f: f.write(str(cur + 1))",
                "with open('intermediate.txt', 'w') as f: f.write('from-stage1\\n')",
            ]) + "\n",
        )
        textio.write_text(
            stage2_script,
            "\n".join([
                "import os, sys",
                "flag = sys.argv[1]",
                "if not os.path.isfile(flag):",
                "    print('Need operator approval', file=sys.stderr)",
                "    sys.exit(3)",
                "assert os.path.isfile('intermediate.txt'), 'Worktree intermediate output missing!'",
            ]) + "\n",
        )
        textio.write_text(
            stage3_script,
            "\n".join([
                "import sys",
                "with open(sys.argv[1], 'w') as f: f.write('completed')",
            ]) + "\n",
        )
        pipe_file = os.path.join(self.repo, "resumable_pipe.yaml")
        final_marker = os.path.join(state_dir, "final.txt")
        textio.write_text(
            pipe_file,
            "\n".join([
                "name: resumable-pipe",
                "stages:",
                "  - id: prepare",
                f"    run: '\"{sys.executable}\" \"{stage1_script}\" \"{stage1_count}\"'",
                "  - id: gate",
                "    interactive: true",
                f"    run: '\"{sys.executable}\" \"{stage2_script}\" \"{allow_stage2}\"'",
                "  - id: finalize",
                f"    run: '\"{sys.executable}\" \"{stage3_script}\" \"{final_marker}\"'",
            ]) + "\n",
        )
        proc.git(["add", "."], cwd=self.repo, check=True)
        proc.git(["commit", "-m", "add resumable pipeline"], cwd=self.repo, check=True)

        d = daemon.RunnerDaemon(repo_root=self.repo, use_worktree=True, concurrency=1, log_to_stdout=False)
        d.start_supervisor()
        try:
            rec = d.enqueue_run(kind="pipeline", pipeline=pipe_file, dispatch_now=True)
            rid = rec["run_id"]
            paused = _wait_until(lambda: (d.get_run(rid) or {}).get("status") == "needs-input", timeout=20.0)
            self.assertTrue(paused, f"Expected needs-input, got: {d.get_run(rid)}")
            self.assertEqual(textio.read_text(stage1_count).strip(), "1")

            paused_rec = d.get_run(rid)
            self.assertTrue(os.path.isdir(paused_rec["worktree_path"]), "Paused worktree must stay on disk")
            self.assertTrue(os.path.isfile(paused_rec["checkpoint_file"]))

            # Satisfy gate and resume
            textio.write_text(allow_stage2, "approved\n")
            resumed = d.resume_run(rid, dispatch_now=True)
            self.assertIn(resumed["status"], ("queued", "running", "completed"))

            finished = _wait_until(lambda: (d.get_run(rid) or {}).get("status") == "completed", timeout=20.0)
            self.assertTrue(finished, f"Resumed run failed to complete: {d.get_run(rid)}")
            self.assertEqual(textio.read_text(stage1_count).strip(), "1", "Stage 1 MUST NOT re-run on resume")
            self.assertEqual(textio.read_text(final_marker).strip(), "completed")
        finally:
            d.stop_supervisor()

    def test_cross_runtime_orchestrator_resume_skips_passed_steps(self) -> None:
        slug = "fixture-sample-task"
        session.init_session(self.repo, slug)
        plan_path = session.plan_path(self.repo, slug)
        textio.write_text(
            plan_path,
            "# Plan\n\n## Steps\n- Step 1: First\n- Step 2: Second\n",
        )
        session.approve_plan(self.repo, slug)
        st_data = session.load_state(self.repo, slug) or {}
        st_data["current_step"] = 1
        st_data["total_steps"] = 2
        st_data["steps"] = [
            {"step": 1, "title": "First", "status": "pending", "retries": 0, "started": None, "completed": None},
            {"step": 2, "title": "Second", "status": "pending", "retries": 0, "started": None, "completed": None},
        ]
        session.save_state(self.repo, slug, st_data)
        textio.write_text(
            os.path.join(session.get_session_dir(self.repo, slug), "research.md"),
            "# Research\n\nPopulated research notes.\n",
        )

        executed = []
        pause_step2 = {"pause": True}

        def handler(runner, kw):
            role = kw["role"]
            step = kw.get("step")
            executed.append((role, step))
            if role == "reviewer":
                handoff.write_review_verdict(self.repo, slug, step, "pass", [])
                return {"outcome": "done"}
            if role == "implementer" and step == 2 and pause_step2["pause"]:
                return {"outcome": "needs-input", "text": "Need confirmation for step 2"}
            return {"outcome": "done"}

        events_file = os.path.join(self.repo, ".along", ".daemon", "orch_resume.events.jsonl")
        orch1 = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=slug,
            events_file=events_file,
            resume=True,
            runner_factory=lambda **kw: _ScriptedRunner(handler=handler, **kw),
        )
        res1 = orch1.orchestrate()
        self.assertEqual(res1["status"], "needs-input")
        self.assertEqual(executed, [("implementer", 1), ("reviewer", 1), ("implementer", 2)])

        # Resume after operator clears pause condition
        executed.clear()
        pause_step2["pause"] = False
        orch2 = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=slug,
            events_file=events_file,
            resume=True,
            runner_factory=lambda **kw: _ScriptedRunner(handler=handler, **kw),
        )
        res2 = orch2.orchestrate()
        self.assertEqual(res2["status"], "completed")
        self.assertEqual(executed, [("implementer", 2), ("reviewer", 2)], "Step 1 must not re-run after resume")


if __name__ == "__main__":
    unittest.main()
