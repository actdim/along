#!/usr/bin/env python3
"""tests/test_daemon_runs_cli.py - `along daemon run` / `runs`, failure causes, and an honest `daemon stop`.

The daemon is a separate process, as it is on a server; the commands are called in this one. The
agent is a scripted `claude` binary on PATH: no model, no network, no Telegram.
[feat--daemon-run-and-follow]
"""

from __future__ import annotations

import contextlib
import io
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import unittest
from typing import Any, Callable, Dict, List, Optional, Tuple
from unittest.mock import Mock, patch

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import bootstrap, daemon, daemon_runs, handoff, orchestrator, proc, service_config, session, textio
from alongkit.commands.daemon import format_status_text, handle_daemon_command
from alongkit.exceptions import CommandError, ValidationError

SLUG = "fixture-sample-task"
SECRET = "sk-ant-abcdef1234567890abcdef"

FAKE_AGENT = '''\
"""Scripted agent: does what each role is there for, or what mode.json says instead."""
import json, os, re, sys, time

if "--version" in sys.argv:
    print("0.0.0 (scripted agent)")
    sys.exit(0)
brief = sys.stdin.read()
found = re.search(r"# Handoff Brief: (\\w+) \\(([^)]+)\\)", brief)
role, slug = (found.group(1).lower(), found.group(2)) if found else ("agent", None)
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mode.json"), encoding="utf-8") as fh:
    modes = json.load(fh)
mode = modes.get(role, modes.get("default", "ok"))


def answer(text, code=0):
    print(json.dumps({"type": "result", "subtype": "success", "is_error": bool(code), "result": text}))
    sys.exit(code)


def write(path, text):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


if mode == "auth":
    answer("Not signed in, token " + "SECRET_VALUE", 1)
if mode == "crash":
    print("first line\\nagent crashed", file=sys.stderr)
    sys.exit(7)
if mode == "hang":
    time.sleep(300)
session = f".along/.session/{slug}"
if role == "scout":
    write(f"{session}/research.md", "# Research\\n\\nThe repository holds one page and no HELLO.txt.\\n")
elif role == "architect":
    write(f".along/ISSUES/task--{slug}/plan.md",
          "# Plan\\n\\nExecution Mode: Direct\\n\\n## Steps\\n- [ ] Step 1: Create HELLO.txt (REQ-1)\\n")
elif role == "implementer":
    write("HELLO.txt", "Hello from Along\\n")
elif role == "reviewer":
    verdict = "fail" if mode == "reject" else "pass"
    defects = "\\n  - severity: blocking\\n    description: The greeting is wrong" if mode == "reject" else " []"
    with open(f"{session}/state.json", encoding="utf-8") as fh:
        step = json.load(fh).get("current_step", 1)
    write(f"{session}/reviews/step-{step}.md",
          f"---\\nstep: {step}\\nverdict: {verdict}\\ndefects:{defects}\\n---\\n\\nChecked.\\n")
answer(f"{role} done")
'''.replace("SECRET_VALUE", SECRET)

#: Runs the daemon (or `along serve`) with a short grace period, so that a stop takes a second.
DAEMON_DRIVER = """\
import functools, sys
sys.path[:0] = [{scripts!r}, {root!r}]
from alongkit import daemon
from alongkit.commands import daemon as daemon_cmd
daemon.RunnerDaemon = functools.partial(daemon.RunnerDaemon, stop_grace_seconds=1.0, poll_interval=0.2)
if sys.argv[2] == "serve":
    sys.exit(daemon_cmd.run_web_service(sys.argv[1], port=int(sys.argv[3])))
sys.exit(daemon.RunnerDaemon(repo_root=sys.argv[1], dry_run=sys.argv[2] == "dry-run").run())
"""


class _DaemonRepo(unittest.TestCase):
    """A fixture repository, an isolated home, and a scripted agent first on PATH."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-daemon-runs-", test=self)
        home = hermetic.temp_dir(self, "home")
        self.bin = hermetic.temp_dir(self, "bin")
        self._write_agent()
        env = patch.dict(os.environ, {
            "HOME": home, "USERPROFILE": home, "ALONG_HOME": os.path.join(home, ".along"),
            "PATH": self.bin + os.pathsep + os.environ.get("PATH", ""),
        }, clear=False)
        env.start()
        self.addCleanup(env.stop)
        textio.write_text(
            os.path.join(self.repo, ".along", "config.yaml"),
            "runtime: claude-code\nruntimes:\n  claude: { transport: oneshot }\n",
        )
        self.agent_mode(default="ok")
        self.daemon_proc: Optional[subprocess.Popen] = None
        self.addCleanup(self._kill_everything)

    @staticmethod
    def wait_until(predicate: Callable[[], Any], timeout: float = 25.0) -> bool:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if predicate():
                return True
            time.sleep(0.05)
        return False

    def _write_agent(self) -> None:
        script = os.path.join(self.bin, "fake_agent.py")
        if os.name == "nt":
            textio.write_text(script, FAKE_AGENT)
            textio.write_text(os.path.join(self.bin, "claude.cmd"), f'@"{sys.executable}" "{script}" %*\n')
            return
        binary = os.path.join(self.bin, "claude")
        textio.write_text(binary, f"#!{sys.executable}\n{FAKE_AGENT}")
        os.chmod(binary, 0o755)

    def _kill_everything(self) -> None:
        if self.daemon_proc is not None:
            if self.daemon_proc.poll() is None:
                proc.kill_process_tree(self.daemon_proc, grace=1.0)
            self.daemon_proc.wait(timeout=10)
        daemon.settle_running_runs(self.repo)

    def agent_mode(self, **modes: str) -> None:
        textio.write_text(os.path.join(self.bin, "mode.json"), json.dumps(modes))

    def start_daemon(self, *args: str) -> None:
        driver = os.path.join(self.bin, "driver.py")
        textio.write_text(driver, DAEMON_DRIVER.format(scripts=hermetic.SCRIPTS_DIR, root=hermetic.REPO_ROOT))
        log = open(os.path.join(self.bin, "daemon.out"), "w", encoding="utf-8")
        self.addCleanup(log.close)
        self.daemon_proc = subprocess.Popen(
            [sys.executable, driver, self.repo, *(args or ("headless",))],
            cwd=self.repo, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            env=proc.child_env(), **proc.spawn_group_kwargs(),
        )
        up = self.wait_until(lambda: daemon.get_daemon_status(self.repo)["running"]
                         and daemon.load_daemon_state(self.repo).get("status") == "idle")
        self.assertTrue(up, textio.read_text(os.path.join(self.bin, "daemon.out"), strict=False))

    def along(self, *args: str) -> Tuple[int, str, str]:
        """`along daemon <args>`: exit code, stdout, stderr."""
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = handle_daemon_command(self.repo, list(args))
            except CommandError as exc:
                code = exc.exit_code
                err.write(exc.message)
            except SystemExit as exc:
                code = int(exc.code or 0)
        return code, out.getvalue(), err.getvalue()

    def approve_plan(self) -> None:
        res = proc.run_python(
            [os.path.join(hermetic.SCRIPTS_DIR, "along_exec.py"), "plan", "approve", SLUG], cwd=self.repo)
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)

    def write_plan(self) -> None:
        textio.write_text(
            os.path.join(self.repo, ".along", "ISSUES", f"task--{SLUG}", "plan.md"),
            "# Plan\n\nExecution Mode: Direct\n\n## Steps\n- [ ] Step 1: Create HELLO.txt (REQ-1)\n",
        )
        self.approve_plan()

    def write_pipeline(self, name: str, *stages: str) -> None:
        body = "".join(f"  - id: {stage}\n" for stage in stages)
        textio.write_text(
            os.path.join(self.repo, ".along", "orchestration", f"{name}.yaml"), f"name: {name}\nstages:\n{body}")

    def records(self) -> List[Dict[str, Any]]:
        return daemon.list_run_records(self.repo)

    def last_view(self) -> Dict[str, Any]:
        return daemon_runs.run_view(self.repo, self.records()[0])

    def save_record(self, run_id: str, **fields: Any) -> Dict[str, Any]:
        rec = {
            "schema": 1, "run_id": run_id, "kind": "issue", "target": SLUG, "slug": SLUG, "status": "running",
            "created_at": "2026-12-01T00:00:00Z", "events_file": daemon.get_run_events_path(self.repo, run_id),
            **fields,
        }
        daemon.save_run_record(self.repo, rec)
        return rec


def _stage_lines(text: str) -> List[Tuple[str, str]]:
    """(stage, status) of every `MM:SS  stage  status ...` line."""
    rows = [line.split() for line in text.splitlines() if line[:2].isdigit()]
    return [(row[1], row[2]) for row in rows]


class TestRunThroughTheDaemon(_DaemonRepo):
    """From another process: submit, follow, pause, resume, fail."""

    def test_issue_pauses_for_the_plan_and_resumes_without_repeating_stages(self) -> None:
        self.start_daemon()
        code, out, err = self.along("run", SLUG, "--model", "sonnet", "--follow")
        self.assertEqual(code, 3, out + err)
        self.assertEqual(_stage_lines(out), [
            ("scout", "running"), ("scout", "passed"), ("architect", "running"), ("architect", "needs-input"),
        ])
        self.assertIn("claude/sonnet", out)
        run_id = str(self.records()[0]["run_id"])
        self.assertIn(f"next: along plan approve {SLUG}", out)
        self.assertIn(f"along daemon run --resume {run_id}", out)
        self.assertNotIn("(along plan approve", out)

        code, out, _ = self.along("status")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"Active Runs:\s+0")
        self.assertRegex(out, r"Waiting for you:\s+1 \(see: along daemon runs\)")

        self.approve_plan()
        code, out, err = self.along("run", "--resume", run_id, "--follow")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(_stage_lines(out), [
            ("scout", "skipped"), ("architect", "skipped"), ("step-1", "running"), ("step-1", "passed"),
        ])
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "HELLO.txt")))
        self.assertIsNone(handoff.get_claim(self.repo, SLUG))

        # The whole story of the run is still there for a later look.
        code, out, _ = self.along("runs", run_id, "--follow")
        self.assertEqual(code, 0)
        self.assertIn(("run", "resumed"), _stage_lines(out))
        code, _, err = self.along("run", "--resume", run_id)
        self.assertEqual(code, 1)
        self.assertIn("completed", err)

    def test_pipeline_file_and_json_lines(self) -> None:
        self.write_pipeline(
            "greet", "hello\n    run: 'echo {word}'", f"bad\n    run: 'echo token {SECRET} && exit 4'")
        self.start_daemon()
        code, out, err = self.along("run", "--pipeline", "greet", "--set", "word=hi", "--follow", "--json")
        self.assertEqual(code, 1, out + err)
        views = [json.loads(line) for line in out.splitlines()]
        self.assertEqual({v["run_id"] for v in views}, {self.records()[0]["run_id"]})
        last = views[-1]
        self.assertEqual((last["status"], last["stage"], last["kind"]), ("failed", "bad", "pipeline"))
        self.assertEqual([st["status"] for st in last["stages"]], ["passed", "failed"])
        self.assertNotIn(SECRET, out)
        self.assertIn("[REDACTED]", last["reason"])
        self.assertEqual(self.records()[0]["set_vars"], {"word": "hi"})

        code, out, _ = self.along("runs", "--json")
        self.assertEqual(code, 0)
        listed = json.loads(out)
        self.assertEqual((listed["schema"], listed["daemon"]["running"]), (1, True))
        self.assertEqual(listed["runs"][0]["run_id"], last["run_id"])

    def test_failure_names_its_cause_and_leaves_no_stage_running(self) -> None:
        self.start_daemon()
        cases = (
            ({"default": "auth"}, (), "failed", r"^scout: claude exited with code 1: Not signed in, token sk-ant-\[RED"),
            ({"architect": "crash"}, (), "failed", r"^architect: claude exited with code 7: agent crashed$"),
            ({"default": "hang"}, ("--timeout", "1"), "timeout", r"^scout: claude timed out after 1s$"),
        )
        for modes, args, status, reason in cases:
            with self.subTest(modes=modes):
                self.agent_mode(**modes)
                code, out, err = self.along("run", SLUG, *args, "--follow")
                self.assertEqual(code, 1, out + err)
                view = self.last_view()
                self.assertEqual(view["status"], status)
                self.assertRegex(view["reason"], reason)
                self.assertIn(view["reason"], out)
                self.assertNotIn("running", {st["status"] for st in view["stages"]})
                self.assertNotIn(SECRET, out + json.dumps(self.records()))
                self.assertTrue(view["next"])

    def test_exhausted_retries_name_the_last_failure(self) -> None:
        self.write_plan()
        self.start_daemon()
        for modes, cause in (
            ({"implementer": "crash"}, "implementer: claude exited with code 7: agent crashed"),
            ({"reviewer": "reject"}, "reviewer: The greeting is wrong"),
        ):
            with self.subTest(modes=modes):
                self.agent_mode(**modes)
                code, out, err = self.along("run", SLUG, "--follow")
                self.assertEqual(code, 1, out + err)
                view = self.last_view()
                self.assertRegex(view["reason"], r"^Retry limit \(\d\) exhausted on step 1: ")
                self.assertIn(cause, view["reason"])
                self.assertEqual(view["stages"][-1]["status"], "failed")
                # Resuming would stop at once: only a new run starts the step again.
                self.assertEqual(view["next"], [f"along daemon run {SLUG}"])

    def test_dry_run_daemon_runs_nothing_for_a_submitted_issue(self) -> None:
        self.start_daemon("dry-run")
        code, out, err = self.along("run", SLUG, "--follow")
        self.assertEqual(code, 0, out + err)
        self.assertEqual(self.last_view()["status"], "dry-run")
        self.assertFalse(os.path.exists(os.path.join(self.repo, ".along", ".session", SLUG, "research.md")))


class TestDaemonStop(_DaemonRepo):
    """No worker or agent outlives the daemon, and the records say so."""

    def _start_hanging_run(self) -> Tuple[str, int, str, int, str]:
        self.agent_mode(default="hang")
        code, _, err = self.along("run", SLUG)
        self.assertEqual(code, 0, err)
        run_id = str(self.records()[0]["run_id"])
        sidecar = daemon.get_run_agent_path(self.repo, run_id)
        self.assertTrue(self.wait_until(lambda: os.path.isfile(sidecar)), "agent did not start")
        self.assertTrue(self.wait_until(lambda: self.last_view()["stage"] == "scout"))
        agent = json.loads(textio.read_text(sidecar))
        rec = daemon.load_run_record(self.repo, run_id) or {}
        return run_id, rec["pid"], rec["pid_token"], agent["pid"], agent["pid_token"]

    def _assert_stopped(self, started: Tuple[str, int, str, int, str], by_the_daemon: bool = False) -> None:
        run_id, pid, token, agent_pid, agent_token = started
        self.assertFalse(daemon.is_daemon_process(pid, token), "the worker outlived the daemon")
        self.assertFalse(daemon.is_daemon_process(agent_pid, agent_token), "the agent outlived the daemon")
        view = self.last_view()
        self.assertEqual(view["status"], "interrupted")
        if by_the_daemon and os.name != "nt":
            # The daemon ended its workers itself: 'stop' had nothing left to clean up.
            self.assertEqual(view["reason"], "Interrupted during daemon shutdown")
        self.assertEqual({st["status"] for st in view["stages"]} & {"running", "retry"}, set())
        self.assertFalse(handoff.is_claim_active(self.repo, SLUG))
        self.assertFalse(daemon.get_daemon_status(self.repo)["running"])
        self.assertEqual(view["next"], [f"along daemon run --resume {run_id}"])

    def test_stop_during_a_run_and_resume_afterwards(self) -> None:
        self.start_daemon()
        started = self._start_hanging_run()
        code, out, _ = self.along("runs")
        self.assertEqual(code, 0)
        self.assertEqual(len(self.records()), 1, "the agent's sidecar file is not a run")
        self.assertRegex(out, rf"{started[0]}\s+{SLUG}\s+running\s+scout")
        code, out, _ = self.along("status", "--json")
        self.assertEqual([r["run_id"] for r in json.loads(out)["active_runs"]], [started[0]])

        real_terminate = daemon.terminate_pid
        with patch.object(daemon, "DEFAULT_STOP_GRACE_SECONDS", 8.0), \
                patch.object(daemon, "terminate_pid", side_effect=real_terminate) as terminate:
            code, out, err = self.along("stop")
        self.assertEqual(code, 0, out + err)
        # Longer than the daemon's own grace period, or it is killed before it ends its workers.
        self.assertEqual(terminate.call_args.kwargs["timeout_sec"], 13.0)
        if os.name != "nt":
            self.assertIn("Waiting up to 8s for 1 active run...", out)
        self.assertIn(f"Interrupted: {started[0]}", out)
        self.assertIn(f"next: along daemon run --resume {started[0]}", out)
        self._assert_stopped(started, by_the_daemon=True)
        self.daemon_proc.wait(timeout=10)

        self.agent_mode(default="ok")
        self.start_daemon()
        code, out, err = self.along("run", "--resume", started[0], "--follow")
        self.assertEqual(code, 3, out + err)

    @unittest.skipUnless(bootstrap.have_deps(("fastapi", "pydantic", "uvicorn")), "dashboard stack not installed")
    def test_stop_under_along_serve(self) -> None:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.start_daemon("serve", str(port))
        started = self._start_hanging_run()
        if os.name == "nt":
            self.assertEqual(self.along("stop")[0], 0)
        else:
            # As systemd stops a service: a plain SIGTERM, and nobody cleans up afterwards.
            self.daemon_proc.send_signal(signal.SIGTERM)
            self.assertEqual(self.daemon_proc.wait(timeout=20), 0)
        self._assert_stopped(started, by_the_daemon=True)

    @unittest.skipIf(os.name == "nt", "a killed worker takes its agent along on Windows")
    def test_an_agent_whose_worker_was_killed_does_not_go_on(self) -> None:
        self.start_daemon()
        started = self._start_hanging_run()
        run_id, pid, _, agent_pid, agent_token = started
        os.kill(pid, signal.SIGKILL)
        self.assertTrue(self.wait_until(lambda: self.last_view()["status"] == "failed"))
        self.assertEqual(self.last_view()["reason"], "The worker process was killed by SIGKILL")
        self.assertFalse(daemon.is_daemon_process(agent_pid, agent_token), "the agent goes on without its run")

    def test_stop_finds_an_agent_whose_run_is_already_over(self) -> None:
        sleeper = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], **proc.spawn_group_kwargs())
        self.addCleanup(lambda: (sleeper.poll() is None and sleeper.kill(), sleeper.wait()))
        self.save_record("run-over", status="failed")
        textio.write_text(daemon.get_run_agent_path(self.repo, "run-over"),
                          json.dumps({"pid": sleeper.pid, "pid_token": daemon.process_identity(sleeper.pid)}))
        threading.Thread(target=sleeper.wait, daemon=True).start()  # reap it, as init would
        self.assertEqual(self.along("stop")[0], 0)
        self.assertTrue(self.wait_until(lambda: sleeper.poll() is not None, timeout=5))

    def test_stop_keeps_a_result_that_was_already_written(self) -> None:
        events = daemon.get_run_events_path(self.repo, "run-done")
        self.save_record("run-done", pid=4242, pid_token="t")
        textio.write_text(events, json.dumps({"event": "run_finished", "status": "completed", "detail": "ok"}) + "\n")
        with patch.object(daemon, "is_daemon_process", side_effect=[True, False]), \
                patch("alongkit.proc.kill_process_tree"):
            self.assertEqual(daemon.settle_running_runs(self.repo), ([], []))
        self.assertEqual(self.last_view()["status"], "completed")

    def test_follow_ends_when_the_daemon_is_killed_and_stop_settles_the_run(self) -> None:
        self.start_daemon()
        started = self._start_hanging_run()
        out: List[str] = []
        err: List[str] = []
        code: List[int] = []
        view = threading.Thread(target=lambda: code.append(daemon_runs.follow_run(
            self.repo, started[0], out=out.append, err=err.append, poll=0.05, daemon_gone_after=0.3)))
        view.start()
        self.assertTrue(self.wait_until(lambda: any("scout" in line for line in out)))
        os.kill(self.daemon_proc.pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        self.daemon_proc.wait(timeout=10)
        view.join(timeout=15)
        self.assertEqual(code, [1])
        self.assertIn("still working without it", " ".join(err))

        stopped, out_text, _ = self.along("stop")
        self.assertEqual(stopped, 0, out_text)
        self.assertIn(f"Interrupted: {started[0]}", out_text)
        self._assert_stopped(started)

    def test_a_reused_pid_is_never_signalled(self) -> None:
        self.save_record("run-reused", pid=os.getpid(), pid_token="another-start-time",
                         current_stage="scout", stages=[{"id": "scout", "status": "running"}])
        textio.write_text(daemon.get_run_agent_path(self.repo, "run-reused"),
                          json.dumps({"pid": os.getpid(), "pid_token": "another-start-time"}))
        with patch("alongkit.proc.kill_process_tree") as kill:
            ok, message = daemon.stop_daemon(self.repo)
        kill.assert_not_called()
        self.assertTrue(ok)
        self.assertIn("Interrupted: run-reused", message)
        self.assertEqual(self.last_view()["stages"][0]["status"], "interrupted")

    def test_stop_reports_a_process_it_could_not_end(self) -> None:
        self.save_record("run-stuck", pid=os.getpid(), pid_token=daemon.process_identity(os.getpid()))
        with patch("alongkit.proc.kill_process_tree"):
            code, _, err = self.along("stop")
        self.assertEqual(code, 1)
        self.assertIn(f"worker PID {os.getpid()} of run run-stuck", err)
        self.assertEqual(self.last_view()["status"], "running")
        self.save_record("run-stuck", status="interrupted", pid=None)


class TestSubmitRules(_DaemonRepo):
    """What is refused, and that a refusal queues nothing."""

    def setUp(self) -> None:
        super().setUp()
        self.running = patch.object(daemon, "get_daemon_status", return_value={"running": True, "pid": 1})

    def test_refusals_queue_nothing(self) -> None:
        code, _, err = self.along("run", SLUG)
        self.assertEqual(code, 1)
        self.assertIn("along daemon start", err)
        with self.running:
            for args, message in (
                (("run", "no-such-issue"), "No issue 'no-such-issue'"),
                (("run", "--pipeline", "no-such-file"), "no-such-file"),
                (("run", "--pipeline", "any", "--issue", "no-such-issue"), "No issue 'no-such-issue'"),
                (("run", "--resume", "run-0-none"), "not found"),
                (("run", SLUG, "--runtime", "codex"), "codex"),
            ):
                with self.subTest(args=args):
                    which = patch("shutil.which", return_value=None) if "--runtime" in args else contextlib.nullcontext()
                    with which:
                        code, out, err = self.along(*args)
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn(message, err)
            textio.write_text(os.path.join(self.repo, ".along", "config.yaml"), "version: 1\n")
            code, _, err = self.along("run", SLUG)
            self.assertEqual(code, 1)
            self.assertIn("along config set --runtime", err)
        self.assertEqual(self.records(), [])

    def test_the_daemon_itself_refuses_an_unknown_issue_of_a_pipeline(self) -> None:
        self.write_pipeline("greet", "hello\n    run: 'echo hi'")
        d = daemon.RunnerDaemon(repo_root=self.repo, log_to_stdout=False)
        with self.assertRaises(daemon_runs.UnknownIssueError):
            d.enqueue_run(kind="pipeline", pipeline="greet", slug="no-such-issue", dispatch_now=False)
        d.enqueue_run(kind="issue", slug=SLUG, dispatch_now=False)
        with self.assertRaises(daemon.RunConflictError):
            d.enqueue_run(kind="pipeline", pipeline="greet", slug=f"task--{SLUG}", dispatch_now=False)

    def test_an_issue_that_lives_only_in_its_worktree_can_run_again(self) -> None:
        issues = os.path.join(self.repo, ".along", "worktrees", "from-chat", ".along", "ISSUES")
        textio.write_text(os.path.join(issues, "task--from-chat.md"),
                          hermetic.FIXTURE_ISSUE.format(version="4.9.1").replace(SLUG, "from-chat"))
        self.assertEqual(daemon_runs.require_issue(self.repo, "from-chat"), "from-chat")
        self.assertEqual(daemon_runs.require_issue(self.repo, "task--from-chat"), "from-chat")

    def test_a_terminal_run_gets_the_daemons_telegram_chat(self) -> None:
        daemon_runs.submit_run(self.repo, kind="issue", slug=SLUG, requested_by="cli")
        self.assertNotIn("chat_id", self.records()[0])
        d = daemon.RunnerDaemon(repo_root=self.repo, log_to_stdout=False, telegram_client=Mock(),
                                chat_gateway=Mock(), allowed_chats=[42])
        with patch.object(d, "_spawn_worker_subprocess", side_effect=OSError("not started in this test")):
            d._dispatch_queued_runs()
        self.assertEqual(self.records()[0]["chat_id"], "42")

    def test_an_active_issue_is_refused_under_either_name(self) -> None:
        with self.running:
            self.assertEqual(self.along("run", SLUG)[0], 0)
            for name in (SLUG, f"task--{SLUG}"):
                code, _, err = self.along("run", name)
                self.assertEqual(code, 1)
                self.assertIn("already queued", err)
        self.assertEqual(len(self.records()), 1)

    def test_simultaneous_submits_of_one_issue_accept_exactly_one(self) -> None:
        barrier = threading.Barrier(6)
        accepted: List[str] = []
        refused: List[str] = []

        def submit() -> None:
            barrier.wait()
            try:
                accepted.append(daemon_runs.submit_run(self.repo, kind="issue", slug=SLUG)["run_id"])
            except daemon.RunConflictError as exc:
                refused.append(str(exc))

        check = daemon_runs.active_run_conflict

        def slow_check(*args: Any, **kwargs: Any) -> Optional[str]:
            found = check(*args, **kwargs)
            time.sleep(0.05)  # long enough for every other submit to look before this one writes
            return found

        threads = [threading.Thread(target=submit) for _ in range(6)]
        with patch.object(daemon_runs, "active_run_conflict", slow_check):
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=30)
        self.assertEqual((len(accepted), len(refused)), (1, 5))
        self.assertEqual(len(self.records()), 1)

    def test_usage_errors_exit_2(self) -> None:
        for args in (
            ("run",), ("run", SLUG, "--resume", "run-1"), ("run", SLUG, "--set", "a=b"),
            ("run", "--pipeline", "p", "--set", "novalue"), ("run", "--resume", "run-1", "--model", "m"),
            ("run", SLUG, "--timeout", "0"), ("run", SLUG, "--effort", "high"), ("runs", "--follow"),
            ("runs", "--limit", "0"),
        ):
            with self.subTest(args=args):
                self.assertEqual(self.along(*args)[0], 2)
        self.assertTrue(issubclass(ValidationError, CommandError))

    def test_a_late_update_of_the_daemon_keeps_a_queued_resume(self) -> None:
        self.save_record("run-paused", status="needs-input", telegram_message_id=None)
        daemon_runs.submit_resume(self.repo, "run-paused")
        daemon_runs.merge_run_fields(self.repo, "run-paused", {"telegram_message_id": 7})
        rec = daemon.load_run_record(self.repo, "run-paused") or {}
        self.assertEqual((rec["status"], rec["resume"], rec["telegram_message_id"]), ("queued", True, 7))


class TestRunView(_DaemonRepo):
    """The run object, the table and the followed lines, without a daemon."""

    def test_next_commands(self) -> None:
        worktree = hermetic.make_repo_fixture(prefix="along-test-daemon-wt-", test=self)
        for root in (self.repo, worktree):
            session.init_session(root, SLUG)
        qid = str(handoff.create_question(worktree, SLUG, "Which port?")["id"])
        resume = "along daemon run --resume run-x"
        ask = f'along -C "{worktree}" question answer {SLUG} {qid} --answer "<text>"'
        checkpoint = daemon.get_run_checkpoint_path(self.repo, "run-x")
        for fields, expected in (
            ({"status": "needs-input"}, [resume]),
            ({"status": "needs-input", "worktree_path": worktree}, [ask, resume]),
            ({"status": "interrupted"}, [resume]),
            ({"status": "interrupted", "kind": "pipeline", "checkpoint_file": checkpoint}, []),
            ({"status": "timeout"}, [f"along daemon run {SLUG} --timeout <sec>"]),
            ({"status": "completed"}, []),
        ):
            with self.subTest(fields=fields):
                self.assertEqual(daemon_runs.run_view(self.repo, self.save_record("run-x", **fields))["next"], expected)

    def test_elapsed_time_leaves_pauses_out(self) -> None:
        rec = self.save_record(
            "run-x", status="needs-input", started_at="2026-12-01T00:00:00Z",
            active_since="2026-12-01T00:00:00Z", finished_at="2026-12-01T00:00:09Z")
        self.assertEqual(daemon_runs.run_elapsed_seconds(rec), 9)
        resumed = daemon_runs.submit_resume(self.repo, "run-x")
        self.assertEqual(daemon_runs.run_elapsed_seconds(resumed), 9)
        resumed.update(active_since="2026-12-02T00:00:00Z", finished_at="2026-12-02T00:00:03Z")
        self.assertEqual(daemon_runs.run_elapsed_seconds(resumed), 12)
        # The time after a worker died unseen is not work.
        dead = {"status": "running", "active_since": "2026-12-01T00:00:00Z", "updated_at": "2026-12-01T00:00:05Z"}
        self.assertEqual(daemon_runs.run_elapsed_seconds(dead), 5)

    def test_a_newer_run_replaces_a_paused_one_in_the_waiting_list(self) -> None:
        self.save_record("run-old", status="needs-input", created_at="2026-12-01T00:00:00Z")
        self.save_record("run-new", status="completed", created_at="2026-12-02T00:00:00Z")
        self.assertEqual(daemon_runs.active_and_waiting(self.repo), ([], []))

    def test_list_and_status_text(self) -> None:
        self.save_record("run-a", status="failed", reason=f"scout: token {SECRET}", current_stage="scout",
                         created_at="2026-12-01T00:00:00Z")
        self.save_record("run-b", status="queued", created_at="2026-12-02T00:00:00Z")
        code, out, _ = self.along("runs")
        self.assertEqual(code, 0)
        self.assertLess(out.index("run-b"), out.index("run-a"))
        self.assertNotIn(SECRET, out)
        self.assertIn("Daemon is not running. Queued runs start with", out)
        self.assertEqual(len(json.loads(self.along("runs", "--json", "--limit", "1")[1])["runs"]), 1)
        self.assertEqual(self.along("runs", "run-a")[0], 1)
        self.assertEqual(self.along("runs", "run-b")[0], 0)
        self.assertEqual(self.along("runs", "run-none")[0], 1)
        text = format_status_text({"running": True, "active_runs": [
            {"run_id": "run-b", "target": SLUG, "status": "running", "stage": "scout", "elapsed_s": 42}]})
        self.assertRegex(text, rf"Active Runs:\s+1 \(run-b {SLUG}, scout, 42s\)")

    def test_follow_prints_a_sign_of_life_and_ctrl_c_ends_only_the_view(self) -> None:
        self.save_record("run-x", status="running", current_stage="scout", pid=os.getpid(),
                         pid_token=daemon.process_identity(os.getpid()))
        lines: List[str] = []
        errors: List[str] = []

        def out(line: str) -> None:
            lines.append(line)
            if len(lines) == 2:
                raise KeyboardInterrupt

        with patch.object(daemon, "get_daemon_status", return_value={"running": True, "pid": 1}):
            code = daemon_runs.follow_run(self.repo, "run-x", out=out, err=errors.append, poll=0.01, heartbeat=0.05)
        self.assertEqual(code, 130)
        self.assertRegex(lines[0], r"^00:00  scout\s+still running$")
        self.assertIn("the run goes on", errors[0])
        self.assertEqual((daemon.load_run_record(self.repo, "run-x") or {})["status"], "running")
        self.save_record("run-x", status="cancelled")


class TestOrchestratorKeepsTheCause(_DaemonRepo):
    """Causes that no agent output holds."""

    def test_a_cause_is_one_plain_line(self) -> None:
        text = f"\x1b[31mred\x1b[0m\x1b]0;title\x07 \n\tnext\x1b[2J {SECRET} \x00" + "x" * 300
        cause = orchestrator.one_line_cause(text)
        self.assertTrue(cause.startswith("red next sk-ant-[REDACTED] xxx"), cause)
        self.assertEqual((len(cause), cause[-3:]), (200, "..."))

    def _orchestrate(self, **kwargs: Any) -> List[Dict[str, Any]]:
        events_file = os.path.join(self.bin, "events.jsonl")
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo, slug=kwargs.pop("slug", SLUG), events_file=events_file)
        with contextlib.ExitStack() as stack:
            for name, value in kwargs.items():
                stack.enter_context(patch.object(orch, name, side_effect=value))
            with contextlib.suppress(RuntimeError, service_config.RuntimeNotConfiguredError):
                orch.orchestrate()
        return daemon.read_run_events(events_file)[0]

    def _summary(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        path = os.path.join(self.bin, "events.jsonl")
        self.assertTrue(events)
        return daemon._summarize_events(path)

    def test_exception_inside_a_stage(self) -> None:
        summary = self._summary(self._orchestrate(_instantiate_runner=RuntimeError(f"no adapter {SECRET}")))
        self.assertEqual(summary["terminal_event"]["detail"], "RuntimeError: no adapter sk-ant-[REDACTED]")
        self.assertEqual([(st["id"], st["status"]) for st in summary["stages"]], [("scout", "failed")])

    def test_exception_before_the_first_stage(self) -> None:
        summary = self._summary(self._orchestrate(
            _preflight_roles=service_config.RuntimeNotConfiguredError("claude not found")))
        self.assertEqual(summary["terminal_event"]["status"], "failed")
        self.assertIn("claude not found", summary["terminal_event"]["detail"])

    def test_missing_issue_file_is_not_called_a_claim(self) -> None:
        detail = self._summary(self._orchestrate(slug="only-in-the-main-checkout"))["terminal_event"]["detail"]
        self.assertIn("has no file in this working tree. Commit it", detail)
        self.assertNotIn("claimed", detail)


if __name__ == "__main__":
    unittest.main()
