#!/usr/bin/env python3
"""tests/test_orchestrator.py - Unit tests for cross-runtime supervisor orchestrator."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import sys
import unittest
from unittest import mock

if not os.environ.get("ALONG_TEST_RUNNER"):
    raise SystemExit(
        "[Error] Tests must not be run directly or via standard test commands (unittest/pytest).\n"
        "To run tests with automatically resolved dependencies, use the official project entry point:\n"
        "    python .along/scripts/test.py"
    )

import hermetic
from alongkit import entities, handoff, orchestrator, service_config, session, textio
from alongkit.commands.orchestrator import handle_orchestrate_command, handle_team_command
from alongkit.runner import BaseRunner, RunResult


class MockRunner(BaseRunner):
    """Hermetic simulated runner for orchestrator unit tests."""

    def __init__(
        self,
        outcome: str = "done",
        changed_files: list | None = None,
        exit_code: int = 0,
        on_execute: callable | None = None,
        **kwargs,
    ) -> None:
        super().__init__(**kwargs)
        self.outcome = outcome
        self.changed_files = changed_files or []
        self.mock_exit_code = exit_code
        self.on_execute = on_execute
        self.invocations: list = []

    def execute_run(
        self,
        brief: str,
        role: str = "implementer",
        model: str | None = None,
        timeout: int | None = None,
        step: int | None = None,
        run_id: str | None = None,
        handoff_note: str | None = None,
        dry_run: bool | None = None,
    ) -> dict:
        eff_run_id = str(run_id or self.run_id)
        self.invocations.append({
            "role": role,
            "step": step,
            "brief": brief,
            "run_id": eff_run_id,
        })
        if self.on_execute:
            self.on_execute(self, role, step, brief)

        record = handoff.create_run_record(
            repo_root=self.repo_root,
            slug=self.issue_slug or "test-task",
            run_id=eff_run_id,
            role=role,
            runtime=self.runtime,
            step=step,
        )
        record = handoff.finish_run_record(
            repo_root=self.repo_root,
            slug=self.issue_slug or "test-task",
            run_id=eff_run_id,
            outcome=self.outcome,
            exit_code=self.mock_exit_code,
            changed_files=self.changed_files,
            handoff_note=handoff_note,
        )
        self.last_result = RunResult(
            run_id=eff_run_id,
            outcome=self.outcome,
            exit_code=self.mock_exit_code,
            stdout="mock runner stdout",
            stderr="",
            changed_files=self.changed_files,
            handoff_note=handoff_note,
            record=record,
        )
        return record


class TestRoleConfiguration(unittest.TestCase):
    """Verify loading and precedence of role-to-runtime mapping configurations."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-cfg-")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_default_role_configuration(self) -> None:
        env_dir = os.path.join(self.repo, "_isolated_home")
        os.makedirs(env_dir, exist_ok=True)
        with mock.patch.dict(
            os.environ,
            {"HOME": env_dir, "USERPROFILE": env_dir, "ALONG_HOME": os.path.join(env_dir, ".along")},
            clear=True,
        ):
            cfg = orchestrator.load_role_config(self.repo)
        for role in ("scout", "architect", "implementer", "reviewer"):
            self.assertIn(role, cfg)
            self.assertIsNone(cfg[role].get("runtime"))

    def test_load_from_yaml_config(self) -> None:
        along_dir = os.path.join(self.repo, ".along")
        os.makedirs(along_dir, exist_ok=True)
        yaml_path = os.path.join(along_dir, "config.yaml")
        yaml_content = (
            "orchestration:\n"
            "  scout:\n"
            "    runtime: opencode\n"
            "    model: ollama/qwen2.5\n"
            "  architect:\n"
            "    runtime: claude-code\n"
            "    model: claude-3-7-sonnet\n"
            "  implementer: codex\n"
            "  reviewer:\n"
            "    runtime: claude-code\n"
        )
        textio.write_text(yaml_path, yaml_content, newline="\n")

        cfg = orchestrator.load_role_config(self.repo)
        self.assertEqual(cfg["scout"]["runtime"], "opencode")
        self.assertEqual(cfg["scout"]["model"], "ollama/qwen2.5")
        self.assertEqual(cfg["architect"]["runtime"], "claude-code")
        self.assertEqual(cfg["architect"]["model"], "claude-3-7-sonnet")
        self.assertEqual(cfg["implementer"]["runtime"], "codex")
        self.assertEqual(cfg["reviewer"]["runtime"], "claude-code")

    def test_load_from_json_config(self) -> None:
        along_dir = os.path.join(self.repo, ".along")
        os.makedirs(along_dir, exist_ok=True)
        yaml_path = os.path.join(along_dir, "config.yaml")
        yaml_content = (
            "version: 1\n"
            "orchestration:\n"
            "  scout:\n    runtime: opencode\n"
            "  architect:\n    runtime: opencode\n"
            "  implementer:\n    runtime: generic\n"
            "  reviewer:\n    runtime: generic\n"
        )
        textio.write_text(yaml_path, yaml_content, newline="\n")

        cfg = orchestrator.load_role_config(self.repo)
        self.assertEqual(cfg["scout"]["runtime"], "opencode")
        self.assertEqual(cfg["architect"]["runtime"], "opencode")
        self.assertEqual(cfg["implementer"]["runtime"], "generic")
        self.assertEqual(cfg["reviewer"]["runtime"], "generic")

    def test_antigravity_rejected_as_orchestrator_runtime(self) -> None:
        session.init_session(self.repo, "orch-task", title="Orch Task")
        role_cfg = {
            "scout": {"runtime": "antigravity"},
            "architect": {"runtime": "claude-code"},
            "implementer": {"runtime": "generic"},
            "reviewer": {"runtime": "generic"},
        }
        with self.assertRaises(ValueError) as ctx:
            orchestrator.CrossRuntimeOrchestrator(
                repo_root=self.repo,
                slug="orch-task",
                role_config=role_cfg,
            )
        self.assertIn("antigravity", str(ctx.exception))

    def test_runtime_override_gets_own_default_args(self) -> None:
        session.init_session(self.repo, "orch-task", title="Orch Task")
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug="orch-task",
            role_config={"implementer": {"runtime": "codex"}},
        )
        runner = orch._instantiate_runner("implementer")
        cmd = runner.build_command("Test brief")
        self.assertIn("--sandbox", cmd)
        self.assertIn("workspace-write", cmd)
        self.assertNotIn("--dangerously-skip-permissions", cmd)

    def test_claude_permission_flag_not_duplicated(self) -> None:
        session.init_session(self.repo, "orch-task", title="Orch Task")
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug="orch-task",
            role_config={"implementer": {"runtime": "claude-code", "args": ["--dangerously-skip-permissions"]}},
        )
        runner = orch._instantiate_runner("implementer")
        cmd = runner.build_command("Test brief")
        self.assertEqual(cmd.count("--dangerously-skip-permissions"), 1)

    def test_codex_implementer_sandbox_allows_writes(self) -> None:
        session.init_session(self.repo, "orch-task", title="Orch Task")
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug="orch-task",
            role_config={"implementer": {"runtime": "codex"}},
        )
        runner = orch._instantiate_runner("implementer")
        cmd = runner.build_command("Test brief")
        self.assertIn("--sandbox", cmd)
        idx = cmd.index("--sandbox")
        self.assertEqual(cmd[idx + 1], "workspace-write")

    def test_cli_overrides_precedence(self) -> None:
        along_dir = os.path.join(self.repo, ".along")
        os.makedirs(along_dir, exist_ok=True)
        yaml_path = os.path.join(along_dir, "config.yaml")
        textio.write_text(
            yaml_path,
            "version: 1\norchestration:\n  implementer:\n    runtime: generic\n  reviewer:\n    runtime: generic\n",
            newline="\n",
        )

        overrides = {
            "implementer": "claude-code",
            "reviewer": "opencode",
            "model": "claude-3-5-haiku",
            "timeout": 450,
        }
        cfg = orchestrator.load_role_config(self.repo, overrides=overrides)
        self.assertEqual(cfg["implementer"]["runtime"], "claude-code")
        self.assertEqual(cfg["reviewer"]["runtime"], "opencode")
        self.assertEqual(cfg["implementer"]["model"], "claude-3-5-haiku")
        self.assertEqual(cfg["reviewer"]["timeout"], 450)


class TestPhasedExecutionFlow(unittest.TestCase):
    """Verify phased execution lifecycle: Scout -> Architect -> Implementer -> Reviewer."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-flow-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_phased_lifecycle_success(self) -> None:
        session_dir = session.get_session_dir(self.repo, self.slug)

        def on_scout(runner, role, step, brief):
            research_path = os.path.join(session_dir, "research.md")
            research_body = (
                "# Research: fixture-sample-task\n\n"
                "## Findings\nTarget files identified in src/auth.py.\n"
            )
            textio.write_text(research_path, research_body, newline="\n")

        def on_architect(runner, role, step, brief):
            plan_path = os.path.join(session_dir, "plan.md")
            plan_body = (
                "# Living Plan: fixture-sample-task\n\n"
                "## Steps\n"
                "- [ ] Step 1: Implement auth token verification\n"
                "- [ ] Step 2: Add test coverage\n"
            )
            textio.write_text(plan_path, plan_body, newline="\n")

        def on_implementer(runner, role, step, brief):
            handoff.write_handoff_note(
                self.repo,
                self.slug,
                done=f"Finished step {step} implementation.",
                remaining="Pending next step.",
            )

        def on_reviewer(runner, role, step, brief):
            handoff.write_review_verdict(
                self.repo,
                self.slug,
                step=step,
                verdict="pass",
                defects=[],
                body=f"Step {step} review audit passed without defects.",
            )

        def custom_runner_factory(runtime, **kwargs):
            role = kwargs.get("extra_args", [])
            # Route behavior by role
            runner = MockRunner(**kwargs)
            return runner

        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            max_retries=3,
            runner_factory=custom_runner_factory,
        )

        # 1. Scout Phase
        scout_runner = MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_scout)
        orch._instantiate_runner = lambda role: scout_runner
        res_scout = orch.run_scout_phase()
        self.assertEqual(res_scout["status"], "done")
        self.assertTrue(os.path.isfile(os.path.join(session_dir, "research.md")))

        # 2. Architect Phase
        arch_runner = MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_architect)
        orch._instantiate_runner = lambda role: arch_runner
        with mock.patch.dict(os.environ, {"ALONG_ARCHITECT_SELF_APPROVAL": "1"}):
            res_arch = orch.run_architect_phase()
        self.assertEqual(res_arch["status"], "done")

        st = session.load_state(self.repo, self.slug)
        self.assertTrue(st["plan_approved"])
        self.assertEqual(st["phase"], "execution")
        self.assertEqual(st["total_steps"], 2)

        # 3. Step Loop Phase
        def step_runner_factory(role):
            if role == "implementer":
                return MockRunner(
                    repo_root=self.repo,
                    issue_slug=self.slug,
                    changed_files=["src/auth.py"],
                    on_execute=on_implementer,
                )
            elif role == "reviewer":
                return MockRunner(
                    repo_root=self.repo,
                    issue_slug=self.slug,
                    on_execute=on_reviewer,
                )
            return MockRunner(repo_root=self.repo, issue_slug=self.slug)

        orch._instantiate_runner = step_runner_factory
        res_loop = orch.run_step_loop()
        self.assertEqual(res_loop["status"], "completed")

        final_st = session.load_state(self.repo, self.slug)
        self.assertEqual(final_st["status"], "completed")
        self.assertEqual(final_st["current_step"], 2)


class TestExplicitRunId(unittest.TestCase):
    """`--run-id` replaces the minted orch-* id; standalone runs keep minting."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-runid-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_constructor_uses_given_id_or_mints(self) -> None:
        minted = orchestrator.CrossRuntimeOrchestrator(repo_root=self.repo, slug=self.slug)
        self.assertTrue(minted.run_id.startswith("orch-"))
        fixed = orchestrator.CrossRuntimeOrchestrator(repo_root=self.repo, slug=self.slug, run_id="run-abc123")
        self.assertEqual(fixed.run_id, "run-abc123")

    def test_cli_passes_run_id_through(self) -> None:
        with mock.patch.object(orchestrator, "run_orchestration", return_value={"status": "completed"}) as run_fn:
            rc = handle_orchestrate_command(self.repo, [self.slug, "--run-id", "run-abc123", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(run_fn.call_args.kwargs["run_id"], "run-abc123")

    def test_cli_rejects_unsafe_run_id(self) -> None:
        with mock.patch.object(orchestrator, "run_orchestration") as run_fn:
            rc = handle_orchestrate_command(self.repo, [self.slug, "--run-id", "a/b", "--json"])
        self.assertEqual(rc, 2)
        run_fn.assert_not_called()


class TestReviewVerdictBranchingAndRetryLoop(unittest.TestCase):
    """Verify reviewer verdict parsing, defects feeding, and fix-retry loop."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-verdict-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")
        session.approve_plan(self.repo, self.slug)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_review_fail_triggers_retry_and_feeds_defects(self) -> None:
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            max_retries=3,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )

        review_attempts = 0
        captured_implementer_briefs = []

        def on_implement(runner, role, step, brief):
            captured_implementer_briefs.append(brief)

        def on_review(runner, role, step, brief):
            nonlocal review_attempts
            review_attempts += 1
            if review_attempts == 1:
                # First attempt: review fails with blocking defect
                handoff.write_review_verdict(
                    self.repo,
                    self.slug,
                    step=step,
                    verdict="fail",
                    defects=[{
                        "severity": "blocking",
                        "description": "Token signature verification is skipped.",
                        "file": "src/auth.py",
                        "line": 42,
                    }],
                )
            else:
                # Second attempt: review passes
                handoff.write_review_verdict(
                    self.repo,
                    self.slug,
                    step=step,
                    verdict="pass",
                    defects=[],
                )

        def runner_factory(role):
            if role == "implementer":
                return MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_implement)
            return MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_review)

        orch._instantiate_runner = runner_factory
        res = orch.run_step_loop()

        self.assertEqual(res["status"], "completed")
        self.assertEqual(review_attempts, 2)
        self.assertEqual(len(captured_implementer_briefs), 2)

        # Verify second implementer prompt contained the review defect
        second_brief = captured_implementer_briefs[1]
        self.assertIn("Token signature verification is skipped", second_brief)

    def test_retry_exhaustion_halts_with_failure(self) -> None:
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            max_retries=2,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )

        def on_review(runner, role, step, brief):
            handoff.write_review_verdict(
                self.repo,
                self.slug,
                step=step,
                verdict="fail",
                defects=[{"severity": "blocking", "description": "Persistent syntax error"}],
            )

        def runner_factory(role):
            return MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_review)

        orch._instantiate_runner = runner_factory
        res = orch.run_step_loop()

        self.assertEqual(res["status"], "failed")
        self.assertIn("Retry limit (2) exhausted", res.get("reason", ""))

        st = session.load_state(self.repo, self.slug)
        self.assertEqual(st["status"], "failed")


class TestNeedsInputAndTimeoutHandling(unittest.TestCase):
    """Verify graceful handling when child processes timeout or request operator input."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-needs-input-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")
        session.approve_plan(self.repo, self.slug)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_needs_input_halts_step_loop(self) -> None:
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        needs_input_runner = MockRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            outcome="needs-input",
        )
        orch._instantiate_runner = lambda role: needs_input_runner

        res = orch.run_step_loop()
        self.assertEqual(res["status"], "needs-input")

        st = session.load_state(self.repo, self.slug)
        self.assertEqual(st["status"], "needs-input")

    def test_open_question_halts_step_loop(self) -> None:
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )

        def on_implement(runner, role, step, brief):
            handoff.create_question(
                self.repo,
                self.slug,
                question="Should we support RS256 or HS256 tokens?",
                options=["RS256", "HS256"],
            )

        runner = MockRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            outcome="done",
            on_execute=on_implement,
        )
        orch._instantiate_runner = lambda role: runner

        res = orch.run_step_loop()
        self.assertEqual(res["status"], "needs-input")

    def test_timeout_halts_step_loop(self) -> None:
        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        timeout_runner = MockRunner(
            repo_root=self.repo,
            issue_slug=self.slug,
            outcome="timeout",
            exit_code=124,
        )
        orch._instantiate_runner = lambda role: timeout_runner

        res = orch.run_step_loop()
        self.assertEqual(res["status"], "timeout")

        st = session.load_state(self.repo, self.slug)
        self.assertEqual(st["status"], "failed")


class TestReviewFailClosed(unittest.TestCase):
    """No step passes without a valid review; failures and dry runs are honest.

    [bug--orchestrator-review-fail-open]
    """

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-failclosed-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")
        session.approve_plan(self.repo, self.slug)

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def _orch(self, **kwargs) -> orchestrator.CrossRuntimeOrchestrator:
        kwargs.setdefault("runner_factory", lambda runtime, **kw: MockRunner(**kw))
        return orchestrator.CrossRuntimeOrchestrator(repo_root=self.repo, slug=self.slug, **kwargs)

    def _open_defects(self) -> str:
        bb = session.load_blackboard(self.repo, self.slug) or {}
        return json.dumps(bb.get("open_defects") or {})

    def test_reviewer_without_verdict_fails_the_step(self) -> None:
        orch = self._orch(max_retries=1)
        orch._instantiate_runner = lambda role: MockRunner(repo_root=self.repo, issue_slug=self.slug)
        res = orch.run_step_loop()
        self.assertEqual(res["status"], "failed", "A step without any review verdict must not pass")
        self.assertIn("no machine-readable verdict", self._open_defects())

    def test_invalid_review_files_fail_the_step(self) -> None:
        for text in ("defects: []\n",
                     "verdict: fail\ndefects:\n  - severity: nit\n    description: Style only\n"):
            with self.subTest(text=text):
                # run_step_loop called directly keeps its claim; orchestrate() is what releases it.
                handoff.release_claim(self.repo, self.slug, run_id="", force=True)
                session.update_state(self.repo, self.slug, current_step=1, status="in-progress")
                st = session.load_state(self.repo, self.slug)
                for s in st.get("steps", []):
                    s["retries"] = 0
                session.save_state(self.repo, self.slug, st)

                def on_review(runner, role, step, brief, text=text):
                    if role == "reviewer":
                        textio.write_text(session.review_file(self.repo, self.slug, step),
                                          f"---\n{text}---\n", newline="\n")

                orch = self._orch(max_retries=0)
                orch._instantiate_runner = lambda role: MockRunner(
                    repo_root=self.repo, issue_slug=self.slug, on_execute=on_review)
                res = orch.run_step_loop()
                self.assertEqual(res["status"], "failed")
                self.assertIn("invalid", self._open_defects())

    def test_implementer_failure_skips_review_and_counts_an_attempt(self) -> None:
        reviewer_calls = []

        def runner_factory(role):
            if role == "implementer":
                return MockRunner(repo_root=self.repo, issue_slug=self.slug, outcome="fail", exit_code=1)
            return MockRunner(repo_root=self.repo, issue_slug=self.slug,
                              on_execute=lambda *a: reviewer_calls.append(a))

        orch = self._orch(max_retries=1)
        orch._instantiate_runner = runner_factory
        res = orch.run_step_loop()
        self.assertEqual(res["status"], "failed")
        self.assertEqual(reviewer_calls, [], "A failed implementation must not be reviewed")
        self.assertIn("Implementer run failed", self._open_defects())

    def test_dry_run_changes_nothing(self) -> None:
        session_dir = session.get_session_dir(self.repo, self.slug)

        def snapshot():
            out = {}
            for root, _dirs, files in os.walk(session_dir):
                for name in files:
                    path = os.path.join(root, name)
                    with open(path, "rb") as fh:
                        out[os.path.relpath(path, session_dir)] = fh.read()
            return out

        before = snapshot()
        res = orchestrator.run_orchestration(
            repo_root=self.repo, slug=self.slug, dry_run=True,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        self.assertEqual(res["status"], "dry-run")
        self.assertTrue(any(ph.get("phase") == "implementer" for ph in res["phases"]))
        self.assertEqual(snapshot(), before, "A dry run must not touch the blackboard")
        self.assertIsNone(handoff.get_claim(self.repo, self.slug))

    def test_claim_taken_over_mid_run_blocks_and_is_left_alone(self) -> None:
        def runner_factory(role):
            if role == "implementer":
                def take_over(runner, r, step, brief):
                    handoff.acquire_claim(self.repo, self.slug, run_id="other-run", runtime="codex", force=True)
                return MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=take_over)
            return MockRunner(repo_root=self.repo, issue_slug=self.slug)

        orch = self._orch()
        orch._instantiate_runner = runner_factory
        res = orch.orchestrate(skip_scout=True, skip_architect=True)
        self.assertEqual(res["status"], "blocked")
        claim = handoff.get_claim(self.repo, self.slug)
        self.assertIsNotNone(claim, "The orchestrator must not release a claim another run holds")
        self.assertEqual(claim["run_id"], "other-run")

    def test_runner_timeout_defaults_to_default_timeout(self) -> None:
        captured = []

        def factory(runtime, **kw):
            captured.append(kw.get("timeout"))
            return MockRunner(**kw)

        orch = self._orch(runner_factory=factory)
        orch._instantiate_runner("implementer")
        self.assertEqual(captured, [orchestrator.DEFAULT_TIMEOUT])


class TestArchitectSelfApprovalGate(unittest.TestCase):
    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-arch-gate-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_architect_without_opt_in_halts_needs_approval(self) -> None:
        def on_architect(runner, role, step, brief):
            plan_path = session.plan_path(self.repo, self.slug)
            textio.write_text(plan_path, "# Plan\n\n- [ ] Step 1: Implement\n")
            return {"outcome": "done"}

        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        orch._instantiate_runner = lambda role: MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_architect)

        with mock.patch.dict(os.environ, {}, clear=True):
            res = orch.run_architect_phase()

        self.assertEqual(res["status"], "needs-input")
        self.assertIn("along plan approve", res.get("reason", ""))
        st = session.load_state(self.repo, self.slug)
        self.assertFalse(st.get("plan_approved", False))
        issue = entities.find_issue_by_slug(self.repo, self.slug)
        self.assertEqual(issue["frontmatter"].get("plan_status"), "needs-approval")

    def test_architect_with_opt_in_approves_and_advances(self) -> None:
        def on_architect(runner, role, step, brief):
            plan_path = session.plan_path(self.repo, self.slug)
            textio.write_text(plan_path, "# Plan\n\n- [ ] Step 1: Implement\n")
            return {"outcome": "done"}

        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        orch._instantiate_runner = lambda role: MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_architect)

        with mock.patch.dict(os.environ, {"ALONG_ARCHITECT_SELF_APPROVAL": "1"}):
            res = orch.run_architect_phase()

        self.assertEqual(res["status"], "done")
        st = session.load_state(self.repo, self.slug)
        self.assertTrue(st.get("plan_approved", False))
        self.assertEqual(st.get("phase"), "execution")

    def test_architect_with_auto_approve_flag_advances(self) -> None:
        def on_architect(runner, role, step, brief):
            plan_path = session.plan_path(self.repo, self.slug)
            textio.write_text(plan_path, "# Plan\n\n- [ ] Step 1: Implement\n")
            return {"outcome": "done"}

        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            auto_approve_plan=True,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        orch._instantiate_runner = lambda role: MockRunner(repo_root=self.repo, issue_slug=self.slug, on_execute=on_architect)

        with mock.patch.dict(os.environ, {}, clear=True):
            res = orch.run_architect_phase()

        self.assertEqual(res["status"], "done")
        st = session.load_state(self.repo, self.slug)
        self.assertTrue(st.get("plan_approved", False))
        self.assertEqual(st.get("approved_by"), "operator (--auto-approve-plan)")
        self.assertEqual(st.get("phase"), "execution")

    def test_auto_approve_flag_does_not_approve_waiting_issue_plan(self) -> None:
        plan_path = session.plan_path(self.repo, self.slug)
        textio.write_text(plan_path, "# Plan\n\n- [ ] Step 1: Implement\n")
        session.set_plan_status(self.repo, self.slug, "needs-approval")

        orch = orchestrator.CrossRuntimeOrchestrator(
            repo_root=self.repo,
            slug=self.slug,
            auto_approve_plan=True,
            runner_factory=lambda runtime, **kw: MockRunner(**kw),
        )
        with mock.patch.dict(os.environ, {}, clear=True):
            res = orch.run_issue_plan_phase()

        self.assertIsNotNone(res)
        self.assertEqual(res["status"], "needs-input")


class TestCliOrchestratorCommands(unittest.TestCase):
    """Verify CLI routing for along orchestrate and along team."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-cli-")
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_orchestrate_dry_run_command(self) -> None:
        code = handle_orchestrate_command(self.repo, [self.slug, "--dry-run", "--json"])
        self.assertEqual(code, 0)

    def test_team_orchestrate_dry_run_command(self) -> None:
        code = handle_team_command(self.repo, ["orchestrate", self.slug, "--dry-run"])
        self.assertEqual(code, 0)

    def test_team_status_command(self) -> None:
        code = handle_team_command(self.repo, ["status", self.slug])
        self.assertEqual(code, 0)

    def test_team_unknown_subcommand(self) -> None:
        code = handle_team_command(self.repo, ["invalid-subcommand"])
        self.assertEqual(code, 1)

    def test_cli_passes_auto_approve_plan(self) -> None:
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            return_value={"status": "completed"},
        ) as mock_run:
            code = handle_orchestrate_command(self.repo, [self.slug, "--auto-approve-plan"])
        self.assertEqual(code, 0)
        self.assertTrue(mock_run.called)
        self.assertIs(mock_run.call_args.kwargs.get("auto_approve_plan"), True)


class TestCliInteractiveQuestions(unittest.TestCase):
    """Verify inline TTY prompting and bounded resume loop in along orchestrate."""

    def setUp(self) -> None:
        hermetic.along_home(self)
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-interactive-", test=self)
        self.slug = "fixture-sample-task"
        session.init_session(self.repo, self.slug, title="Fixture Sample Task")

    def _invoke(self, argv: list[str], stdin_text: str, is_tty: bool) -> tuple[int, str, str]:
        out = io.StringIO()
        err = io.StringIO()
        with (
            mock.patch("alongkit.commands.orchestrator._stdio_is_tty", return_value=is_tty),
            mock.patch("sys.stdin", io.StringIO(stdin_text)),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            code = handle_orchestrate_command(self.repo, argv)
        return code, out.getvalue(), err.getvalue()

    def test_tty_prompt_answers_and_resumes(self) -> None:
        calls: list[dict] = []

        def fake_run(**kw):
            calls.append(kw)
            if len(calls) == 1:
                handoff.create_question(
                    self.repo,
                    self.slug,
                    question="Which signing algorithm?",
                    options=["RS256", "HS256"],
                    recommended="RS256",
                )
                return {"status": "needs-input"}
            return {"status": "completed"}

        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            side_effect=fake_run,
        ):
            code, _out, _err = self._invoke([self.slug], "2\n", is_tty=True)

        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertIs(calls[1]["resume"], True)
        self.assertTrue(calls[0]["run_id"])
        self.assertEqual(calls[0]["run_id"], calls[1]["run_id"])
        q = handoff.load_question(self.repo, self.slug, "q-1")
        self.assertIsNotNone(q)
        self.assertEqual(q["answer"], "HS256")
        self.assertEqual(q["answered_by"], "operator-cli")

    def test_non_tty_halts_without_prompt(self) -> None:
        handoff.create_question(self.repo, self.slug, question="Pick one?", options=["a", "b"])
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            return_value={"status": "needs-input"},
        ) as mock_run:
            code, _out, _err = self._invoke([self.slug], "1\n", is_tty=False)

        self.assertEqual(code, orchestrator.EXIT_NEEDS_INPUT)
        self.assertEqual(mock_run.call_count, 1)
        q = handoff.load_question(self.repo, self.slug, "q-1")
        self.assertEqual(q["status"], "open")

    def test_no_interactive_flag_halts(self) -> None:
        handoff.create_question(self.repo, self.slug, question="Pick one?", options=["a", "b"])
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            return_value={"status": "needs-input"},
        ) as mock_run:
            code, _out, _err = self._invoke([self.slug, "--no-interactive"], "1\n", is_tty=True)

        self.assertEqual(code, orchestrator.EXIT_NEEDS_INPUT)
        self.assertEqual(mock_run.call_count, 1)

    def test_empty_input_stops(self) -> None:
        handoff.create_question(self.repo, self.slug, question="Pick one?", options=["a", "b"])
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            return_value={"status": "needs-input"},
        ) as mock_run:
            code, _out, _err = self._invoke([self.slug], "\n", is_tty=True)

        self.assertEqual(code, orchestrator.EXIT_NEEDS_INPUT)
        self.assertEqual(mock_run.call_count, 1)
        q = handoff.load_question(self.repo, self.slug, "q-1")
        self.assertEqual(q["status"], "open")

    def test_plan_wait_does_not_prompt(self) -> None:
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            return_value={"status": "needs-input", "reason": "the plan waits for the user's approval"},
        ) as mock_run:
            code, _out, err = self._invoke([self.slug], "yes\n", is_tty=True)

        self.assertEqual(code, orchestrator.EXIT_NEEDS_INPUT)
        self.assertEqual(mock_run.call_count, 1)
        self.assertIn("along plan approve", err)

    def test_rounds_are_bounded(self) -> None:
        from alongkit.commands import orchestrator as orch_cmd

        calls = 0

        def fake_run(**_kw):
            nonlocal calls
            calls += 1
            handoff.create_question(self.repo, self.slug, question=f"Question {calls}?")
            return {"status": "needs-input"}

        answers = "".join(f"ans-{i}\n" for i in range(20))
        with mock.patch(
            "alongkit.commands.orchestrator.orchestrator.run_orchestration",
            side_effect=fake_run,
        ):
            code, _out, _err = self._invoke([self.slug], answers, is_tty=True)

        self.assertEqual(code, orchestrator.EXIT_NEEDS_INPUT)
        self.assertEqual(calls, 1 + orch_cmd.MAX_INTERACTIVE_ROUNDS)


class TestCrossRuntimePreflight(unittest.TestCase):
    """Verify CrossRuntimeOrchestrator fails fast before claim or session side effects."""

    def setUp(self) -> None:
        self.repo = hermetic.make_repo_fixture(prefix="along-test-orch-preflight-")
        self.slug = "fixture-sample-task"
        self.host_dir = os.path.join(self.repo, "_iso_home")
        os.makedirs(self.host_dir, exist_ok=True)
        self.env = {
            "HOME": self.host_dir,
            "USERPROFILE": self.host_dir,
            "ALONG_HOME": os.path.join(self.host_dir, ".along"),
        }

    def tearDown(self) -> None:
        shutil.rmtree(self.repo, ignore_errors=True)

    def test_unset_runtime_fails_before_claim_or_session_state(self) -> None:
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            orch = orchestrator.CrossRuntimeOrchestrator(repo_root=self.repo, slug=self.slug, dry_run=False)
            with self.assertRaises(service_config.RuntimeNotConfiguredError) as ctx:
                orch.orchestrate()
        self.assertIn("along config set --runtime", str(ctx.exception))
        self.assertIsNone(session.load_state(self.repo, self.slug))
        self.assertIsNone(handoff.get_claim(self.repo, self.slug))

    def test_missing_binary_fails_before_claim_or_session_state(self) -> None:
        textio.write_text(os.path.join(self.repo, ".along", "config.yaml"), "runtime: codex\n")
        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            orch = orchestrator.CrossRuntimeOrchestrator(repo_root=self.repo, slug=self.slug, dry_run=False)
            with self.assertRaises(service_config.RuntimeNotConfiguredError) as ctx:
                orch.orchestrate()
        self.assertIn("codex", str(ctx.exception))
        self.assertIsNone(session.load_state(self.repo, self.slug))
        self.assertIsNone(handoff.get_claim(self.repo, self.slug))

    def test_cli_orchestrate_unset_exits_1_with_hint_and_dry_run_shows_unset(self) -> None:
        import io
        from contextlib import redirect_stderr, redirect_stdout

        with mock.patch.dict(os.environ, self.env, clear=True), mock.patch("shutil.which", return_value=None):
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc = handle_orchestrate_command(self.repo, [self.slug])
            self.assertEqual(rc, 1)
            self.assertIn("along config set --runtime", err_buf.getvalue())

            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc_dry = handle_orchestrate_command(self.repo, [self.slug, "--dry-run"])
            self.assertEqual(rc_dry, 0)
            self.assertIn("unset", out_buf.getvalue())


if __name__ == "__main__":
    unittest.main()
