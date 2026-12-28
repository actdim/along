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
        self.repo = hermetic.make_repo_fixture(prefix="along-test-subproc-pool-", test=self)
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
        # Every run names an issue that exists. [feat--daemon-run-and-follow] REQ-8
        for name in ("alpha", "beta"):
            textio.write_text(
                os.path.join(self.repo, ".along", "ISSUES", f"feat--{name}.md"),
                hermetic.FIXTURE_ISSUE.format(version="4.9.1").replace("fixture-sample-task", name)
                .replace("type: task", "type: feat"),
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


class _AgentScriptRunner(BaseRunner):
    """Runs `python -c <code>` as a real agent process so execute_run supervision is exercised."""

    runtime = "generic"
    default_binary = "python"
    code = "pass"

    def build_command(self, prompt=None):
        return [sys.executable, "-c", self.code]


def _spawn_sleeper() -> subprocess.Popen:
    return subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(120)"],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **proc.spawn_group_kwargs(),
    )


def _is_gone(popen_or_pid) -> bool:
    if hasattr(popen_or_pid, "poll"):
        popen_or_pid.poll()
        return not proc.is_pid_alive(popen_or_pid.pid)
    return not proc.is_pid_alive(popen_or_pid)


class TestCancelKillsWholeTree(unittest.TestCase):
    """Cancel must end the agent tree and leave consistent run state (bug--orchestration-runner-reliability REQ-1)."""

    SLUG = "task--cancel-fixture"

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-cancel-tree-")
        iso_home = hermetic.isolated_home()
        self._env_patch = patch.dict(
            os.environ,
            {"HOME": iso_home, "USERPROFILE": iso_home, "ALONG_HOME": os.path.join(iso_home, ".along")},
            clear=False,
        )
        self._env_patch.start()
        self._procs: list = []

    def tearDown(self) -> None:
        for p in self._procs:
            if p.poll() is None:
                proc.kill_process_tree(p, grace=1.0)
        self._env_patch.stop()
        shutil.rmtree(self.repo, ignore_errors=True)

    def _sleeper(self) -> subprocess.Popen:
        p = _spawn_sleeper()
        self._procs.append(p)
        return p

    def _agent_code(self, pid_file: str) -> str:
        return "; ".join([
            "import os, subprocess, sys, time",
            "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(120)'])",
            f"open({pid_file!r}, 'w').write(f'{{os.getpid()}} {{kid.pid}}')",
            "time.sleep(120)",
        ])

    def test_runner_kills_agent_tree_on_interrupt(self) -> None:
        session.init_session(self.repo, self.SLUG, title="Cancel fixture")
        pid_file = os.path.join(self.repo, "agent.pids")
        runner = _AgentScriptRunner(repo_root=self.repo, issue_slug=self.SLUG)
        runner.code = self._agent_code(pid_file)
        real_communicate = subprocess.Popen.communicate

        def interrupting(self_popen, *args, **kwargs):
            if runner.code not in [str(a) for a in (self_popen.args or [])]:
                return real_communicate(self_popen, *args, **kwargs)  # git snapshots etc.
            self.assertTrue(_wait_until(
                lambda: os.path.isfile(pid_file) and len(textio.read_text(pid_file).split()) == 2))
            raise KeyboardInterrupt()

        with patch.object(subprocess.Popen, "communicate", interrupting):
            with self.assertRaises(KeyboardInterrupt):
                runner.execute_run("brief", run_id="run-int-1")
        agent_pid, kid_pid = (int(x) for x in textio.read_text(pid_file).split())
        self.assertTrue(_wait_until(lambda: _is_gone(agent_pid) and _is_gone(kid_pid), timeout=15.0))

    def test_sidecar_written_and_kills_agent_tree_without_worker(self) -> None:
        import threading

        session.init_session(self.repo, self.SLUG, title="Cancel fixture")
        pid_file = os.path.join(self.repo, "agent.pids")
        runs_dir = daemon.get_runs_dir(self.repo)
        os.makedirs(runs_dir, exist_ok=True)
        runner = _AgentScriptRunner(repo_root=self.repo, issue_slug=self.SLUG)
        runner.code = self._agent_code(pid_file)
        result: dict = {}

        def work() -> None:
            with patch.dict(os.environ, {"ALONG_DAEMON_RUN_ID": "run-side-1", "ALONG_DAEMON_RUNS_DIR": runs_dir}):
                result["record"] = runner.execute_run("brief", run_id="run-side-1")

        thread = threading.Thread(target=work, daemon=True)
        thread.start()
        sidecar = daemon.get_run_agent_path(self.repo, "run-side-1")
        self.assertTrue(_wait_until(lambda: os.path.isfile(sidecar) and os.path.isfile(pid_file), timeout=20.0))
        self.assertTrue(_wait_until(lambda: len(textio.read_text(pid_file).split()) == 2))
        data = json.loads(textio.read_text(sidecar))
        agent_pid, kid_pid = (int(x) for x in textio.read_text(pid_file).split())
        # On Windows a venv python is a launcher stub, so the sidecar pid may be the launcher's.
        self.assertTrue(proc.is_pid_alive(int(data["pid"])))

        self.assertTrue(daemon.kill_agent_from_sidecar(self.repo, "run-side-1"))
        self.assertTrue(_wait_until(lambda: _is_gone(agent_pid) and _is_gone(kid_pid), timeout=15.0))
        thread.join(timeout=20.0)
        self.assertFalse(thread.is_alive())
        self.assertFalse(os.path.exists(sidecar))
        self.assertEqual(result["record"]["outcome"], "fail")

    def test_stop_run_kills_worker_and_agent_finalizes_event_and_claim(self) -> None:
        session.init_session(self.repo, self.SLUG, title="Cancel fixture")
        run_id = "run-cancel-fin1"
        worker = self._sleeper()
        agent = self._sleeper()
        events_file = daemon.get_run_events_path(self.repo, run_id)
        os.makedirs(os.path.dirname(events_file), exist_ok=True)
        textio.write_text(
            events_file,
            json.dumps({"schema": 1, "run_id": run_id, "pipeline": "p", "event": "run_started", "status": "running"}) + "\n",
            newline="\n",
        )
        self.assertTrue(handoff.acquire_claim(self.repo, self.SLUG, run_id=run_id, runtime="generic", ttl_seconds=3600))
        daemon.save_run_record(self.repo, {
            "schema": 1,
            "run_id": run_id,
            "kind": "issue",
            "target": self.SLUG,
            "slug": self.SLUG,
            "status": "running",
            "pid": worker.pid,
            "pid_token": daemon.process_identity(worker.pid),
            "events_file": events_file,
            "created_at": "2026-12-08T00:00:00Z",
        })
        textio.write_text(
            daemon.get_run_agent_path(self.repo, run_id),
            json.dumps({"pid": agent.pid, "pid_token": daemon.process_identity(agent.pid)}) + "\n",
            newline="\n",
        )

        d = daemon.RunnerDaemon(repo_root=self.repo, log_to_stdout=False)
        stopped = d.stop_run(run_id)
        self.assertEqual(stopped["status"], "cancelled")
        self.assertTrue(_wait_until(lambda: _is_gone(worker) and _is_gone(agent), timeout=15.0))
        events = [json.loads(line) for line in textio.read_text(events_file).splitlines() if line.strip()]
        self.assertEqual(events[-1]["event"], "run_finished")
        self.assertEqual(events[-1]["status"], "cancelled")
        self.assertIsNone(handoff.get_claim(self.repo, self.SLUG))
        self.assertTrue(handoff.acquire_claim(self.repo, self.SLUG, run_id="run-next", runtime="generic"))
        self.assertFalse(os.path.exists(daemon.get_run_agent_path(self.repo, run_id)))

        # Idempotent: a second finalize adds no second terminal event
        daemon.finalize_cancelled_run(self.repo, stopped)
        events2 = [json.loads(line) for line in textio.read_text(events_file).splitlines() if line.strip()]
        self.assertEqual(sum(1 for e in events2 if e["event"] == "run_finished"), 1)

    def test_orphan_reconciliation_kills_agent_from_sidecar(self) -> None:
        run_id = "run-orphan-agent"
        agent = self._sleeper()
        daemon.save_run_record(self.repo, {
            "schema": 1,
            "run_id": run_id,
            "kind": "pipeline",
            "target": "p",
            "status": "running",
            "pid": None,
            "pid_token": None,
            "events_file": daemon.get_run_events_path(self.repo, run_id),
            "created_at": "2026-12-08T00:00:00Z",
        })
        textio.write_text(
            daemon.get_run_agent_path(self.repo, run_id),
            json.dumps({"pid": agent.pid, "pid_token": daemon.process_identity(agent.pid)}) + "\n",
            newline="\n",
        )
        reconciled = daemon.reconcile_orphaned_runs(self.repo)
        self.assertEqual(len(reconciled), 1)
        self.assertEqual(reconciled[0]["status"], "interrupted")
        self.assertTrue(_wait_until(lambda: _is_gone(agent), timeout=15.0))

    def test_sidecar_with_wrong_token_is_never_signalled(self) -> None:
        run_id = "run-sidecar-wrong"
        agent = self._sleeper()
        textio.write_text(
            daemon.get_run_agent_path(self.repo, run_id),
            json.dumps({"pid": agent.pid, "pid_token": "not-the-token"}) + "\n",
            newline="\n",
        )
        self.assertFalse(daemon.kill_agent_from_sidecar(self.repo, run_id))
        self.assertIsNone(agent.poll())


class TestDaemonHousekeeping(unittest.TestCase):
    """[bug--orchestration-runner-reliability] REQ-7."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-housekeeping-")
        self._procs: list = []

    def tearDown(self) -> None:
        for p in self._procs:
            if p.poll() is None:
                proc.kill_process_tree(p, grace=1.0)
        shutil.rmtree(self.repo, ignore_errors=True)

    def _popen(self, seconds: int) -> subprocess.Popen:
        p = subprocess.Popen(
            [sys.executable, "-c", f"import time; time.sleep({seconds})"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            **proc.spawn_group_kwargs(),
        )
        self._procs.append(p)
        return p

    def _event(self, run_id: str, event: str, **extra) -> str:
        return json.dumps({"schema": 1, "run_id": run_id, "pipeline": "p", "event": event, **extra}) + "\n"

    def test_incremental_fold_equals_full_summary(self) -> None:
        events = [
            {"event": "run_started", "status": "running"},
            {"event": "stage_started", "stage_id": "a", "attempt": 1, "status": "running"},
            {"event": "stage_finished", "stage_id": "a", "status": "passed"},
            {"event": "stage_started", "stage_id": "b", "attempt": 1, "status": "running"},
            {"event": "run_finished", "status": "completed"},
        ]
        path = os.path.join(self.repo, "ev.jsonl")
        textio.write_text(path, "".join(json.dumps(e) + "\n" for e in events), newline="\n")
        fold = daemon._new_fold()
        daemon._fold_events(fold, events[:2])
        daemon._fold_events(fold, events[2:])
        full = daemon._summarize_events(path)
        inc = daemon._fold_summary(fold)
        for key in ("stages", "current_stage", "terminal_event", "needs_input_event"):
            self.assertEqual(inc[key], full[key], key)

    def test_poll_reads_only_new_events_and_does_not_reparse(self) -> None:
        run_id = "run-poll-inc"
        events_file = daemon.get_run_events_path(self.repo, run_id)
        os.makedirs(os.path.dirname(events_file), exist_ok=True)
        textio.write_text(events_file, self._event(run_id, "run_started", status="running"), newline="\n")
        daemon.save_run_record(self.repo, {
            "schema": 1, "run_id": run_id, "kind": "pipeline", "target": "p", "status": "running",
            "events_file": events_file, "created_at": "2026-12-08T00:00:00Z",
        })
        d = daemon.RunnerDaemon(repo_root=self.repo, log_to_stdout=False)
        handle = daemon._WorkerHandle(run_id=run_id, popen=None, pid=None, pid_token=None)
        with patch.object(daemon, "_summarize_events", side_effect=AssertionError("full re-parse")):
            with d._queue_lock:
                d._poll_worker_events_locked(run_id, handle)
            first_offset = handle.events_offset
            self.assertGreater(first_offset, 0)
            with open(events_file, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(self._event(run_id, "stage_started", stage_id="s1", attempt=1, status="running"))
            with d._queue_lock:
                d._poll_worker_events_locked(run_id, handle)
        self.assertGreater(handle.events_offset, first_offset)
        rec = daemon.load_run_record(self.repo, run_id)
        self.assertEqual([s["id"] for s in rec["stages"]], ["s1"])
        self.assertEqual(rec["current_stage"], "s1")

    def test_stopping_worker_still_counts_toward_concurrency(self) -> None:
        sleeper = self._popen(120)
        d = daemon.RunnerDaemon(repo_root=self.repo, concurrency=1, log_to_stdout=False)
        daemon.save_run_record(self.repo, {
            "schema": 1, "run_id": "run-stopping", "kind": "pipeline", "target": "p", "status": "cancelled",
            "created_at": "2026-12-08T00:00:00Z",
        })
        daemon.save_run_record(self.repo, {
            "schema": 1, "run_id": "run-waiting", "kind": "pipeline", "target": "p", "pipeline": "p",
            "status": "queued", "created_at": "2026-12-08T00:00:01Z",
        })
        d._workers["run-stopping"] = daemon._WorkerHandle(
            run_id="run-stopping", popen=sleeper, pid=sleeper.pid, pid_token=None, cancel_requested=True,
        )
        self.assertEqual(d._dispatch_queued_runs(), [])
        self.assertEqual(daemon.load_run_record(self.repo, "run-waiting")["status"], "queued")

    def test_shutdown_honours_stop_grace_seconds(self) -> None:
        worker = self._popen(7)
        d = daemon.RunnerDaemon(repo_root=self.repo, stop_grace_seconds=20.0, log_to_stdout=False)
        daemon.save_run_record(self.repo, {
            "schema": 1, "run_id": "run-grace", "kind": "pipeline", "target": "p", "status": "running",
            "pid": worker.pid, "created_at": "2026-12-08T00:00:00Z",
        })
        d._workers["run-grace"] = daemon._WorkerHandle(
            run_id="run-grace", popen=worker, pid=worker.pid, pid_token=None,
        )
        d.stop_supervisor()
        # A worker finishing inside the grace window (7 s > the old 5 s cap) is not killed.
        self.assertEqual(worker.returncode, 0)
        self.assertEqual(daemon.load_run_record(self.repo, "run-grace")["status"], "completed")


if __name__ == "__main__":
    unittest.main()
