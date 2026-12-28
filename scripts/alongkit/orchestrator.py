#!/usr/bin/env python3
"""
alongkit.orchestrator - Cross-runtime supervisor orchestrator for tiered multi-agent loops.

Coordinates sequential execution across heterogeneous agent CLI runtimes:
- Role mapping configuration (scout, architect, implementer, reviewer)
- Phase 1: Scout / Research (generates brief, runs scout, asserts research.md)
- Phase 2: Architect (generates brief, runs planner, validates plan.md, approves plan in state.json)
- Phase 3 & 4 Step Loop:
  * Implementer: generates brief, executes step N, audits changed files and handoff note
  * Reviewer: generates brief with diff stat and tests, evaluates reviews/step-N.md front-matter
  * On pass: advances step in state.json
  * On fail: increments retry counter (max 3), feeds defects into subsequent prompt payload
  * On needs-input: halts loop with needs-input status
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along orchestrate --help   (or: python scripts/along_exec.py orchestrate --help)"
    )

import contextlib
import copy
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple, Union
import uuid

from . import entities, envcfg, frontmatter, handoff, orchestration_profiles, proc, profiles, repo, service_config, session, textio
from .runner import BaseRunner, RunResult, get_runner, oneshot_runtime_names
from .webdev import steps as webdev_steps

EXIT_NEEDS_INPUT: int = webdev_steps.EXIT_NEEDS_INPUT

SUPPORTED_ROLES: Tuple[str, ...] = ("scout", "architect", "implementer", "reviewer")
ORCHESTRATOR_RUNTIMES: Tuple[str, ...] = oneshot_runtime_names()
DEFAULT_MAX_RETRIES: int = 3
DEFAULT_TIMEOUT: int = 1800
#: The claim outlives one run by this much, so a renewal before the next run never finds it expired.
CLAIM_TTL_MARGIN_SECONDS: int = 300

DEFAULT_ROLES: Dict[str, Dict[str, Any]] = {
    "scout": {},
    "architect": {},
    "implementer": {},
    "reviewer": {},
}


def load_role_config(
    repo_root: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    profile: Optional[str] = None,
) -> Dict[str, Dict[str, Any]]:
    """Load role-to-runtime configuration from repo config, named profile, or defaults with overrides."""
    root = repo_root or repo.find_repo_root()
    profile_data = orchestration_profiles.resolve_orchestration_profile(
        name=profile,
        repo_root=root,
        overrides=overrides,
    )
    roles = profile_data.get("roles")
    config = copy.deepcopy(DEFAULT_ROLES)
    if isinstance(roles, dict):
        for r_name in SUPPORTED_ROLES:
            if r_name in roles and isinstance(roles[r_name], dict):
                config[r_name] = dict(roles[r_name])
    for r_name in SUPPORTED_ROLES:
        r_cfg = config.setdefault(r_name, {})
        if not r_cfg.get("runtime"):
            resolved = service_config.resolve_operational_defaults(
                root,
                role=r_name,
                cli_overrides=overrides,
            )
            r_cfg["runtime"] = resolved.runtime
            if r_cfg.get("model") is None and resolved.model is not None:
                r_cfg["model"] = resolved.model
            if r_cfg.get("effort") is None and resolved.effort is not None:
                r_cfg["effort"] = resolved.effort
    return config


def extract_steps_from_plan(plan_text: str) -> List[Dict[str, Any]]:
    """Parse steps from plan.md into structured step records."""
    steps: List[Dict[str, Any]] = []
    seen = set()
    pattern = re.compile(
        r"^(?:[-*]\s+(?:\[[\sx]\]\s+)?|#{1,4}\s+)?Step\s+(\d+)[:\s\-]+([^\n\r]+)",
        re.IGNORECASE | re.MULTILINE,
    )
    for m in pattern.finditer(plan_text or ""):
        try:
            num = int(m.group(1))
            title = m.group(2).strip()
            if num not in seen and title:
                seen.add(num)
                steps.append({
                    "step": num,
                    "title": title,
                    "status": "pending",
                    "retries": 0,
                    "started": None,
                    "completed": None,
                })
        except (ValueError, TypeError):
            continue
    steps.sort(key=lambda s: s["step"])
    return steps


def resolve_orchestrator_issue(repo_root: str, slug: Optional[str] = None) -> str:
    """Resolve active issue slug from parameter, active session binding, or in-progress issues."""
    if slug:
        clean_slug = str(slug).strip()
        iss = entities.find_issue_by_slug(repo_root, clean_slug)
        if iss:
            return str(iss["slug"])
        session_dir = session.get_session_dir(repo_root, clean_slug)
        if os.path.isdir(session_dir):
            return clean_slug
        return clean_slug

    active_slug = session.get_active_session_slug(repo_root)
    if active_slug:
        return active_slug

    issues = entities.scan_issues(repo_root, include_done=False)
    in_progress = [i for i in issues if i.get("status") == "in-progress"]
    if in_progress:
        return str(in_progress[0]["slug"])

    raise ValueError("No issue slug specified and no active in-progress issue found.")


#: Longest failure cause kept in a run record; the full text stays in the transcript.
FAILURE_CAUSE_MAX_CHARS = 200
#: Terminal control in agent output: OSC and CSI sequences, then any other control character.
_TERMINAL_CONTROL_RE = re.compile(
    r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)?|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[@-Z\\-_]|[\x00-\x08\x0e-\x1f\x7f-\x9f]"
)


def one_line_cause(text: Any, limit: int = FAILURE_CAUSE_MAX_CHARS) -> str:
    """`text` as one redacted line of at most `limit` characters, without terminal control codes.

    Redacted before it is cut, so a secret at the cut is never left half visible.
    [feat--daemon-run-and-follow]
    """
    from .acp import events as acp_events

    plain = _TERMINAL_CONTROL_RE.sub("", str(text or ""))
    line = " ".join(acp_events.redact_event_text(plain).split())
    return line if len(line) <= limit else line[: limit - 3].rstrip() + "..."


def describe_run_failure(role: str, runner: Any, record: Mapping[str, Any], timeout: Optional[int] = None) -> str:
    """Why an agent run ended: `<role>: <runtime> exited with code N: <message>`.

    The message is the agent's parsed text, else the runner's error, else the last stderr line.
    """
    runtime = str(record.get("runtime") or getattr(runner, "runtime", None) or "agent")
    last = getattr(runner, "last_result", None)
    if record.get("outcome") == "timeout":
        after = f" after {int(timeout)}s" if timeout else ""
        return one_line_cause(f"{role}: {runtime} timed out{after}")
    stderr_lines = [ln for ln in str(getattr(last, "stderr", "") or "").splitlines() if ln.strip()]
    message = (
        str(getattr(last, "text", "") or record.get("text") or "").strip()
        or str(record.get("error") or "").strip()
        or (stderr_lines[-1].strip() if stderr_lines else "")
    )
    code = record.get("exit_code")
    head = f"{role}: {runtime} exited with code {code}" if code else f"{role}: {runtime} reported a failure"
    return one_line_cause(f"{head}: {message}" if message else head)


class CrossRuntimeOrchestrator:
    """Supervises sequential multi-agent execution across heterogeneous CLI runtimes."""

    def __init__(
        self,
        repo_root: Optional[str] = None,
        slug: Optional[str] = None,
        role_config: Optional[Dict[str, Dict[str, Any]]] = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        timeout: Optional[int] = None,
        dry_run: bool = False,
        force: bool = False,
        runner_factory: Optional[Callable[..., BaseRunner]] = None,
        profile: Optional[str] = None,
        events_file: Optional[str] = None,
        resume: bool = False,
        run_id: Optional[str] = None,
        auto_approve_plan: bool = False,
        transport: Optional[str] = None,
    ) -> None:
        self.repo_root = os.path.abspath(repo_root) if repo_root else (repo.find_repo_root() or os.getcwd())
        self.slug = resolve_orchestrator_issue(self.repo_root, slug)
        self.profile_name = profile
        self.role_config = role_config or load_role_config(self.repo_root, profile=profile)
        for r_name in SUPPORTED_ROLES:
            cfg = self.role_config.get(r_name, {})
            rt = cfg.get("runtime")
            if rt and rt not in ORCHESTRATOR_RUNTIMES:
                raise ValueError(
                    f"Role '{r_name}' specifies unsupported runtime '{rt}'. Expected one of: {list(ORCHESTRATOR_RUNTIMES)}"
                )
        self.max_retries = int(max_retries) if max_retries is not None else DEFAULT_MAX_RETRIES
        self.timeout = int(timeout) if timeout is not None else None
        self.dry_run = bool(dry_run)
        self.force = bool(force)
        self.runner_factory = runner_factory
        self.run_id = str(run_id).strip() if run_id and str(run_id).strip() else f"orch-{uuid.uuid4().hex[:12]}"
        self.active_runner: Optional[BaseRunner] = None
        self.execution_log: List[Dict[str, Any]] = []
        self.events_file: Optional[str] = os.path.abspath(events_file) if events_file else None
        self.resume: bool = bool(resume)
        self.auto_approve_plan: bool = bool(auto_approve_plan)
        self.transport: Optional[str] = str(transport).strip().lower() if transport else None
        self._role_transport_fallback: Dict[str, str] = {}
        self.events: List[Dict[str, Any]] = []
        #: The stage whose last event is a start or a retry; closed when the run ends.
        self._open_stage: Optional[Dict[str, Any]] = None
        self._event_assembler: Optional[Any] = None

        self.tracer: Optional[Any] = None
        try:
            from .telemetry.tracer import Tracer
            self.tracer = Tracer(
                repo_root=self.repo_root,
                run_id=self.run_id,
                issue_slug=self.slug,
                agent_name="orchestrator",
            )
        except (ValueError, OSError, RuntimeError):
            self.tracer = None

    def _emit_event(
        self,
        event: str,
        *,
        stage_id: Optional[str] = None,
        attempt: Optional[int] = None,
        status: str = "",
        runtime: Optional[str] = None,
        model: Optional[str] = None,
        effort: Optional[str] = None,
        duration_ms: float = 0.0,
        detail: str = "",
    ) -> Dict[str, Any]:
        from .acp import events as acp_events

        if self._event_assembler is None or self._event_assembler.events_path != self.events_file:
            self._event_assembler = acp_events.RunEventAssembler(
                self.run_id,
                self.events_file,
                slug=self.slug,
            )
        eff_status = "skipped" if event == "stage_skipped" and not status else status
        dur = round(float(duration_ms), 1)
        det = str(detail or "")
        if event in ("stage_started", "stage_retry"):
            self._open_stage = {
                "stage_id": stage_id, "attempt": attempt, "runtime": runtime, "model": model,
                "since": time.monotonic(),
            }
        elif event in ("stage_finished", "stage_skipped", "needs_input"):
            opened = self._open_stage
            if opened is not None and opened["stage_id"] == stage_id and not dur:
                dur = round((time.monotonic() - opened["since"]) * 1000.0, 1)
            self._open_stage = None
        legacy_fields: Dict[str, Any] = {
            "pipeline": self.slug,
            "event": event,
            "stage_id": stage_id,
            "attempt": attempt,
            "status": eff_status,
            "runtime": runtime,
            "model": model,
            "effort": effort,
            "duration_ms": dur,
            "detail": det,
        }
        kind = acp_events.map_legacy_event_kind(event, eff_status)
        data = {
            "pipeline": self.slug,
            "attempt": attempt,
            "status": eff_status,
            "model": model,
            "effort": effort,
            "duration_ms": dur,
            "detail": det,
        }
        payload = self._event_assembler.emit(
            kind,
            stage_id=stage_id,
            runtime=runtime,
            data=data,
            extra_fields=legacy_fields,
            persist_events=bool(self.events_file),
        )
        self.events.append(payload)
        return payload

    def _role_agent(self, role: str) -> Dict[str, Optional[str]]:
        """`runtime` and `model` of the agent configured for `role`, named as its runner names them."""
        from .runner import registry as runner_registry

        r_cfg = self.role_config.get(role, {})
        spec = runner_registry.get_spec(r_cfg.get("runtime")) if r_cfg.get("runtime") else None
        return {
            "runtime": spec.canonical_name if spec is not None else r_cfg.get("runtime"),
            "model": r_cfg.get("model"),
        }

    def _role_timeout(self, role: str) -> int:
        """Per-run timeout for `role`: role config, then the orchestrator's, then DEFAULT_TIMEOUT."""
        return int(self.role_config.get(role, {}).get("timeout") or self.timeout or DEFAULT_TIMEOUT)

    def _renew_claim(self, role: str) -> bool:
        """Take or extend this run's claim before a runner starts; False when another run holds it.

        [bug--orchestrator-review-fail-open] REQ-6
        """
        if session.load_state(self.repo_root, self.slug) is None:
            session.init_session(self.repo_root, self.slug, execution_mode="role-based")
        return handoff.acquire_claim(
            self.repo_root,
            self.slug,
            run_id=self.run_id,
            runtime="supervisor",
            ttl_seconds=self._role_timeout(role) + CLAIM_TTL_MARGIN_SECONDS,
        )

    def _claim_lost(self, phase: str, step: Optional[int] = None) -> Dict[str, Any]:
        result: Dict[str, Any] = {
            "status": "blocked",
            "phase": phase,
            "reason": f"Issue '{self.slug}' is now claimed by another run; this run stopped before '{phase}'.",
        }
        if step is not None:
            result["step"] = step
        return result

    def _preflight_roles(self, roles: List[str]) -> None:
        """Fail fast before side effects when dry_run=False and runner_factory is None."""
        if self.dry_run or self.runner_factory is not None:
            return
        for role in roles:
            r_cfg = self.role_config.get(role, {})
            rt = r_cfg.get("runtime")
            resolved = service_config.OperationalDefaults(
                runtime=rt,
                model=r_cfg.get("model"),
                effort=r_cfg.get("effort"),
                binary=service_config.resolve_runner_binary(rt),
                role=role,
            )
            service_config.preflight_runtime(resolved)

    def _load_repo_cfg_safe(self) -> Any:
        from . import repoconfig

        try:
            return repoconfig.load_repo_config(self.repo_root)
        except (OSError, ValueError):
            return None

    def _instantiate_runner(self, role: str) -> BaseRunner:
        """Instantiate configured runner adapter for a given role."""
        from .runner import registry as runner_registry

        r_cfg = self.role_config.get(role, {})
        runtime = r_cfg.get("runtime")
        if not runtime:
            if self.runner_factory is not None:
                runtime = "generic"
            else:
                service_config.preflight_runtime(
                    service_config.OperationalDefaults(runtime=None, role=role)
                )
        model = r_cfg.get("model")
        extra_args = r_cfg.get("args") or []
        r_timeout = self._role_timeout(role)
        base_kwargs: Dict[str, Any] = {
            "repo_root": self.repo_root,
            "issue_slug": self.slug,
            "model": model,
            "timeout": r_timeout,
            "extra_args": extra_args,
            "dry_run": self.dry_run,
            "role": role,
            "env_passthrough": r_cfg.get("env_passthrough"),
        }

        if not self.runner_factory:
            spec = runner_registry.get_spec(runtime)
            if spec is not None:
                selected_transport = runner_registry.select_transport(
                    runtime,
                    cli=self.transport,
                    role_cfg=r_cfg,
                    repo_cfg=self._load_repo_cfg_safe(),
                )
                if selected_transport == "acp":
                    reason = runner_registry.preflight_acp(spec, repo_root=self.repo_root)
                    if reason is None:
                        from .runner.acp_runner import AcpRunner
                        runner = AcpRunner(spec=spec, events_file=self.events_file, **base_kwargs)
                        self.active_runner = runner
                        return runner
                    if spec.oneshot_runner_cls is not None:
                        print(f"[Warning] ACP unavailable for {runtime}: {reason}; using oneshot", file=sys.stderr)
                        self._role_transport_fallback[role] = reason
                    else:
                        raise service_config.RuntimeNotConfiguredError(reason)

        if not self.runner_factory and runtime in ("antigravity", "agy"):
            from .runner.antigravity import AntigravityRunner
            runner = AntigravityRunner(**base_kwargs)
        else:
            factory = self.runner_factory or get_runner
            runner = factory(runtime=runtime, **base_kwargs)
        fallback = self._role_transport_fallback.get(role)
        if fallback:
            runner.transport_fallback = fallback
        self.active_runner = runner
        return runner

    def run_scout_phase(self) -> Dict[str, Any]:
        """Execute Phase 1: Scout / Research."""
        self._preflight_roles(["scout"])
        st = session.load_state(self.repo_root, self.slug)
        if not st:
            st = session.init_session(self.repo_root, self.slug, execution_mode="role-based")

        session.set_session_phase(self.repo_root, phase="inquiry", slug=self.slug)
        brief = handoff.generate_brief(self.repo_root, self.slug, role="scout")
        if not self._renew_claim("scout"):
            return self._claim_lost("scout")
        runner = self._instantiate_runner("scout")
        scout_span = (
            self.tracer.phase_span(
                "phase.scout",
                role="scout",
                runtime=getattr(runner, "runtime", None),
                model=getattr(runner, "model", None),
            )
            if self.tracer
            else contextlib.nullcontext()
        )
        with scout_span:
            record = runner.execute_run(brief=brief, role="scout", step=None, dry_run=self.dry_run)
            self.execution_log.append({"phase": "scout", "record": record})

        outcome = record.get("outcome")
        if outcome == "needs-input" or handoff.has_open_questions(self.repo_root, self.slug):
            session.update_state(self.repo_root, self.slug, status="needs-input")
            return {"phase": "scout", "status": "needs-input", "outcome": outcome}

        if outcome == "timeout":
            session.update_state(self.repo_root, self.slug, status="failed")
            return {
                "phase": "scout", "status": "timeout", "outcome": outcome,
                "reason": describe_run_failure("scout", runner, record, self._role_timeout("scout")),
            }

        if outcome == "fail":
            session.update_state(self.repo_root, self.slug, status="failed")
            return {
                "phase": "scout", "status": "failed", "outcome": outcome,
                "reason": describe_run_failure("scout", runner, record),
            }

        # Assert research.md exists and is populated
        session_dir = session.get_session_dir(self.repo_root, self.slug)
        research_file = os.path.join(session_dir, "research.md")
        if not self.dry_run:
            if not os.path.isfile(research_file) or os.path.getsize(research_file) == 0:
                session.update_state(self.repo_root, self.slug, status="failed")
                return {
                    "phase": "scout",
                    "status": "failed",
                    "reason": "Scout completed but research.md is missing or empty.",
                }
            content = textio.read_text(research_file, strict=False)
            if not content.strip() or session.is_scaffold_research(content):
                session.update_state(self.repo_root, self.slug, status="failed")
                return {
                    "phase": "scout",
                    "status": "failed",
                    "reason": "Scout completed but research.md contains only unpopulated scaffold.",
                }

        session.set_session_phase(self.repo_root, phase="planning", slug=self.slug)
        return {"phase": "scout", "status": "done", "outcome": "done"}

    def run_architect_phase(self) -> Dict[str, Any]:
        """Execute Phase 2: Architect / Living Plan."""
        self._preflight_roles(["architect"])
        session.set_session_phase(self.repo_root, phase="planning", slug=self.slug)
        brief = handoff.generate_brief(self.repo_root, self.slug, role="architect")
        if not self._renew_claim("architect"):
            return self._claim_lost("architect")
        runner = self._instantiate_runner("architect")
        arch_span = (
            self.tracer.phase_span(
                "phase.architect",
                role="architect",
                runtime=getattr(runner, "runtime", None),
                model=getattr(runner, "model", None),
            )
            if self.tracer
            else contextlib.nullcontext()
        )
        with arch_span:
            record = runner.execute_run(brief=brief, role="architect", step=None, dry_run=self.dry_run)
            self.execution_log.append({"phase": "architect", "record": record})

        outcome = record.get("outcome")
        if outcome == "needs-input" or handoff.has_open_questions(self.repo_root, self.slug):
            session.update_state(self.repo_root, self.slug, status="needs-input")
            return {"phase": "architect", "status": "needs-input", "outcome": outcome}

        if outcome == "timeout":
            session.update_state(self.repo_root, self.slug, status="failed")
            return {
                "phase": "architect", "status": "timeout", "outcome": outcome,
                "reason": describe_run_failure("architect", runner, record, self._role_timeout("architect")),
            }

        if outcome == "fail":
            session.update_state(self.repo_root, self.slug, status="failed")
            return {
                "phase": "architect", "status": "failed", "outcome": outcome,
                "reason": describe_run_failure("architect", runner, record),
            }

        # Validate plan.md and requirement extraction
        plan_file = session.plan_path(self.repo_root, self.slug)
        if not self.dry_run:
            if not os.path.isfile(plan_file) or os.path.getsize(plan_file) == 0:
                session.update_state(self.repo_root, self.slug, status="failed")
                return {
                    "phase": "architect",
                    "status": "failed",
                    "reason": "Architect completed but plan.md is missing or empty.",
                }
            plan_text = textio.read_text(plan_file, strict=False)
            extracted = extract_steps_from_plan(plan_text)
            if extracted:
                with session.state_lock(self.repo_root, self.slug):
                    st = session.load_state(self.repo_root, self.slug)
                    if st:
                        st["steps"] = extracted
                        st["total_steps"] = len(extracted)
                        session.save_state(self.repo_root, self.slug, st)

        # Architect self-approval requires operator opt-in [bug--autonomous-gate-residual-holes] REQ-7
        env_ok = os.environ.get("ALONG_ARCHITECT_SELF_APPROVAL", "").strip().lower() in ("1", "true", "yes")
        self_approve = self.auto_approve_plan or env_ok
        if not self_approve:
            session.set_plan_status(self.repo_root, self.slug, "needs-approval")
            session.update_state(self.repo_root, self.slug, status="needs-input")
            return {
                "phase": "architect",
                "status": "needs-input",
                "reason": f"the architect's plan waits for the user's approval (along plan approve {self.slug})",
            }

        # Mark plan approved in state.json
        session.approve_plan(self.repo_root, slug=self.slug)
        with session.state_lock(self.repo_root, self.slug):
            st = session.load_state(self.repo_root, self.slug)
            if st:
                st["approved_by"] = "architect"
                if self.auto_approve_plan:
                    st["approved_by"] = "operator (--auto-approve-plan)"
                st["plan_approved"] = True
                st["phase"] = "execution"
                session.save_state(self.repo_root, self.slug, st)
        if self.auto_approve_plan:
            session.append_trace(
                self.repo_root,
                self.slug,
                "plan approved by the operator through --auto-approve-plan",
            )

        return {"phase": "architect", "status": "done", "outcome": "done"}

    def run_issue_plan_phase(self) -> Optional[Dict[str, Any]]:
        """Use the issue's approved plan in place of the architect. [feat--pre-approved-plans]

        None when the issue has no plan yet (the architect writes one). A plan approved on this
        machine is taken as is: steps extracted, session approved, no architect run. A plan the
        user still has to approve or rework, or one approved without an approval event here,
        halts with needs-input: the orchestrator never approves it for the user.
        """
        state = session.issue_plan_state(self.repo_root, self.slug)
        if state is None:
            return None
        if not session.load_state(self.repo_root, self.slug):
            session.init_session(self.repo_root, self.slug, execution_mode="role-based")
        if state != session.PLAN_READY:
            reason = {
                session.PLAN_UNCONFIRMED: "plan_status is approved but not confirmed on this machine; "
                                          "the user must approve the plan here",
                "needs-approval": "the plan waits for the user's approval",
                "needs-rework": "the plan needs rework with the user",
            }.get(state, f"plan_status is {state}")
            session.update_state(self.repo_root, self.slug, status="needs-input")
            return {"phase": "plan", "status": "needs-input", "reason": reason}
        if self.dry_run:
            return {"phase": "plan", "status": "done", "outcome": "done"}
        extracted = extract_steps_from_plan(session.read_plan(self.repo_root, self.slug))
        with session.state_lock(self.repo_root, self.slug):
            st = session.load_state(self.repo_root, self.slug) or {}
            if extracted:
                st["steps"] = extracted
                st["total_steps"] = len(extracted)
            st["approved_by"] = "user (issue plan)"
            session.save_state(self.repo_root, self.slug, st)
        session.approve_plan(self.repo_root, slug=self.slug)
        session.append_trace(self.repo_root, self.slug,
                             f"plan approved (approved issue plan; approved_via: {session.APPROVED_VIA_ISSUE_PLAN})")
        self.execution_log.append({"phase": "plan", "record": {"outcome": "done", "source": "issue plan"}})
        return {"phase": "plan", "status": "done", "outcome": "done"}

    def _evaluate_review(
        self,
        step: int,
        rev_runner: BaseRunner,
        rev_record: Dict[str, Any],
    ) -> Tuple[str, List[Dict[str, Any]]]:
        """(verdict, defects) for a reviewed step; anything short of a valid `pass` fails.

        A missing, unparseable or invalid verdict is a blocking defect, never a pass.
        [bug--orchestrator-review-fail-open] REQ-1
        """
        review = handoff.load_review_verdict(self.repo_root, self.slug, step)
        if review is not None:
            if review.get("valid"):
                return review["verdict"], review.get("defects", [])
            return "fail", [{
                "severity": "blocking",
                "description": f"Review verdict for step {step} is invalid: {'; '.join(review.get('errors') or [])}",
            }]

        # No review file: the reviewer may have printed the verdict front-matter instead.
        stdout_text = rev_runner.last_result.stdout if rev_runner.last_result else ""
        try:
            fm, _ = frontmatter.parse(stdout_text or "")
        except ValueError:
            fm = {}
        if fm.get("verdict"):
            raw_d = fm.get("defects", [])
            try:
                handoff.write_review_verdict(
                    self.repo_root,
                    self.slug,
                    step=step,
                    verdict=str(fm["verdict"]),
                    defects=list(raw_d) if isinstance(raw_d, list) else raw_d,
                )
            except (ValueError, TypeError) as exc:
                return "fail", [{
                    "severity": "blocking",
                    "description": f"Reviewer output for step {step} has an invalid verdict: {exc}",
                }]
            review = handoff.load_review_verdict(self.repo_root, self.slug, step)
            if review is not None and review.get("valid"):
                return review["verdict"], review.get("defects", [])

        return "fail", [{
            "severity": "blocking",
            "description": (f"Reviewer produced no machine-readable verdict for step {step} "
                            f"(exit code {rev_record.get('exit_code')})."),
        }]

    def _record_step_failure(
        self,
        step: int,
        defects: List[Dict[str, Any]],
        cause: str = "",
    ) -> Optional[Dict[str, Any]]:
        """Count a failed attempt of `step` and feed its defects to the next one.

        `cause` says why the attempt failed; without it the first defect does.
        Returns the terminal `failed` result once the retry limit is exhausted, else None.
        """
        _st, retry_exhausted = session.update_state(
            self.repo_root,
            self.slug,
            current_step=step,
            increment_retry=True,
            max_retries=self.max_retries,
        )
        defect_map = {}
        for idx, d in enumerate(defects, start=1):
            sev = d.get("severity", "blocking") if isinstance(d, dict) else "blocking"
            desc = d.get("description", str(d)) if isinstance(d, dict) else str(d)
            defect_map[f"step_{step}_defect_{idx}_{sev}"] = desc
        session.patch_blackboard(self.repo_root, self.slug, {"open_defects": defect_map})

        if not retry_exhausted:
            return None
        session.update_state(
            self.repo_root,
            self.slug,
            current_step=step,
            step_status="failed",
            status="failed",
        )
        if not cause and defects:
            first = defects[0]
            cause = "reviewer: " + str(first.get("description") if isinstance(first, dict) else first)
        reason = f"Retry limit ({self.max_retries}) exhausted on step {step}"
        return {
            "status": "failed",
            "reason": one_line_cause(f"{reason}: {cause}" if cause else reason),
            "current_step": step,
            "defects": defects,
        }

    def preview(self, skip_scout: bool = False, skip_architect: bool = False) -> Dict[str, Any]:
        """What a run would do, without touching the blackboard, claims or run records.

        [bug--orchestrator-review-fail-open] REQ-4
        """
        phases: List[Dict[str, Any]] = []

        def add(phase: str, role: str, step: Optional[int] = None, with_brief: bool = True) -> None:
            r_cfg = self.role_config.get(role, {})
            entry: Dict[str, Any] = {
                "phase": phase,
                "role": role,
                "runtime": r_cfg.get("runtime"),
                "model": r_cfg.get("model"),
                "timeout": self._role_timeout(role),
            }
            if step is not None:
                entry["step"] = step
            if with_brief:
                try:
                    entry["brief_bytes"] = len(handoff.generate_brief(self.repo_root, self.slug, role=role).encode("utf-8"))
                except (ValueError, OSError) as exc:
                    entry["brief_error"] = str(exc)
            phases.append(entry)

        if not skip_scout:
            add("scout", "scout")
        if not skip_architect:
            if session.issue_plan_state(self.repo_root, self.slug) == session.PLAN_READY:
                phases.append({"phase": "plan", "source": "approved issue plan"})
            else:
                add("architect", "architect")
        st = session.load_state(self.repo_root, self.slug) or {}
        total = int(st.get("total_steps") or 0)
        if total > 0:
            first = int(st.get("current_step") or 1)
            for step in range(first, total + 1):
                add("implementer", "implementer", step, with_brief=step == first)
                add("reviewer", "reviewer", step, with_brief=step == first)
        else:
            phases.append({"phase": "steps", "source": "read from the plan once it exists"})
        return {"status": "dry-run", "slug": self.slug, "phases": phases}

    def run_step_loop(self) -> Dict[str, Any]:
        """Execute Phase 3 & 4: Implementer & Reviewer Step Loop."""
        self._preflight_roles(["implementer", "reviewer"])
        st = session.load_state(self.repo_root, self.slug)
        if not st:
            st = session.init_session(self.repo_root, self.slug, execution_mode="role-based")

        current_step = st.get("current_step", 1)
        total_steps = st.get("total_steps", 1)
        if total_steps <= 0:
            total_steps = 1

        if self.resume:
            steps_list = st.get("steps", [])
            passed_nums = {
                int(s.get("step"))
                for s in steps_list
                if isinstance(s, dict) and s.get("status") == "passed" and s.get("step") is not None
            }
            for skipped_num in sorted(n for n in passed_nums if n < current_step):
                self._emit_event(
                    "stage_skipped",
                    stage_id=f"step-{skipped_num}",
                    status="skipped",
                    detail=f"Skipped previously passed step {skipped_num}",
                )
            while current_step <= total_steps and current_step in passed_nums:
                self._emit_event(
                    "stage_skipped",
                    stage_id=f"step-{current_step}",
                    status="skipped",
                    detail=f"Skipped previously passed step {current_step}",
                )
                current_step += 1
            if current_step > total_steps:
                session.update_state(self.repo_root, self.slug, status="completed")
                return {
                    "status": "completed",
                    "current_step": total_steps,
                    "total_steps": total_steps,
                }
            if st.get("status") == "needs-input":
                session.update_state(self.repo_root, self.slug, current_step=current_step, status="in-progress")

        while current_step <= total_steps:
            st = session.load_state(self.repo_root, self.slug)
            steps = st.get("steps", [])
            step_entry = next((s for s in steps if s.get("step") == current_step), None)
            retries = step_entry.get("retries", 0) if step_entry else 0

            if retries > self.max_retries:
                session.update_state(
                    self.repo_root,
                    self.slug,
                    current_step=current_step,
                    step_status="failed",
                    status="failed",
                )
                return {
                    "status": "failed",
                    "reason": f"Retry limit ({self.max_retries}) exhausted on step {current_step}",
                    "current_step": current_step,
                }

            # --- Implementer ---
            session.update_state(
                self.repo_root,
                self.slug,
                current_step=current_step,
                step_status="in-progress",
            )
            impl_brief = handoff.generate_brief(self.repo_root, self.slug, role="implementer")
            if not self._renew_claim("implementer"):
                return self._claim_lost("implementer", current_step)
            impl_runner = self._instantiate_runner("implementer")
            impl_t0 = time.monotonic()
            self._emit_event(
                "stage_started",
                stage_id=f"step-{current_step}",
                attempt=retries + 1,
                status="running",
                runtime=getattr(impl_runner, "runtime", None),
                model=getattr(impl_runner, "model", None),
                detail=f"Implementer step {current_step}/{total_steps}",
            )
            impl_span = (
                self.tracer.phase_span(
                    f"phase.step.{current_step}",
                    role="implementer",
                    runtime=getattr(impl_runner, "runtime", None),
                    model=getattr(impl_runner, "model", None),
                    step=current_step,
                )
                if self.tracer
                else contextlib.nullcontext()
            )
            with impl_span:
                impl_record = impl_runner.execute_run(
                    brief=impl_brief,
                    role="implementer",
                    step=current_step,
                    dry_run=self.dry_run,
                )
                self.execution_log.append({
                    "phase": "implementer",
                    "step": current_step,
                    "record": impl_record,
                })

            impl_outcome = impl_record.get("outcome")
            if impl_outcome == "needs-input" or handoff.has_open_questions(self.repo_root, self.slug):
                session.update_state(self.repo_root, self.slug, current_step=current_step, status="needs-input")
                self._emit_event(
                    "needs_input",
                    stage_id=f"step-{current_step}",
                    attempt=retries + 1,
                    status="needs-input",
                    runtime=getattr(impl_runner, "runtime", None),
                    model=getattr(impl_runner, "model", None),
                    duration_ms=(time.monotonic() - impl_t0) * 1000.0,
                    detail=f"Implementer paused on step {current_step}",
                )
                return {
                    "status": "needs-input",
                    "phase": "implementer",
                    "step": current_step,
                    "outcome": impl_outcome,
                }

            if impl_outcome == "timeout":
                session.update_state(
                    self.repo_root,
                    self.slug,
                    current_step=current_step,
                    step_status="failed",
                    status="failed",
                )
                return {
                    "status": "timeout",
                    "phase": "implementer",
                    "step": current_step,
                    "outcome": impl_outcome,
                    "reason": describe_run_failure(
                        "implementer", impl_runner, impl_record, self._role_timeout("implementer")),
                }

            if impl_outcome == "fail":
                # A failed implementation is a failed attempt; there is nothing to review.
                # [bug--orchestrator-review-fail-open] REQ-3
                cause = describe_run_failure("implementer", impl_runner, impl_record)
                self._emit_event(
                    "stage_retry",
                    stage_id=f"step-{current_step}",
                    attempt=retries + 1,
                    status="retry",
                    runtime=getattr(impl_runner, "runtime", None),
                    model=getattr(impl_runner, "model", None),
                    duration_ms=(time.monotonic() - impl_t0) * 1000.0,
                    detail=cause,
                )
                failure = self._record_step_failure(current_step, [{
                    "severity": "blocking",
                    "description": f"Implementer run failed (exit code {impl_record.get('exit_code')}).",
                }], cause=cause)
                if failure:
                    return failure
                continue

            changed_files = impl_record.get("changed_files") or []
            if changed_files:
                session.patch_blackboard(self.repo_root, self.slug, {"touched_files": changed_files})

            # Check handoff.md note
            handoff_note = handoff.read_handoff_note(self.repo_root, self.slug)

            # --- Reviewer ---
            rev_brief = handoff.generate_brief(self.repo_root, self.slug, role="reviewer")
            if not self._renew_claim("reviewer"):
                return self._claim_lost("reviewer", current_step)
            rev_runner = self._instantiate_runner("reviewer")
            rev_span = (
                self.tracer.phase_span(
                    f"phase.reviewer.{current_step}",
                    role="reviewer",
                    runtime=getattr(rev_runner, "runtime", None),
                    model=getattr(rev_runner, "model", None),
                    step=current_step,
                )
                if self.tracer
                else contextlib.nullcontext()
            )
            with rev_span:
                rev_record = rev_runner.execute_run(
                    brief=rev_brief,
                    role="reviewer",
                    step=current_step,
                    dry_run=self.dry_run,
                )
                self.execution_log.append({
                    "phase": "reviewer",
                    "step": current_step,
                    "record": rev_record,
                })

            rev_outcome = rev_record.get("outcome")
            if rev_outcome == "needs-input" or handoff.has_open_questions(self.repo_root, self.slug):
                session.update_state(self.repo_root, self.slug, current_step=current_step, status="needs-input")
                self._emit_event(
                    "needs_input",
                    stage_id=f"step-{current_step}",
                    attempt=retries + 1,
                    status="needs-input",
                    runtime=getattr(rev_runner, "runtime", None),
                    model=getattr(rev_runner, "model", None),
                    duration_ms=(time.monotonic() - impl_t0) * 1000.0,
                    detail=f"Reviewer paused on step {current_step}",
                )
                return {
                    "status": "needs-input",
                    "phase": "reviewer",
                    "step": current_step,
                    "outcome": rev_outcome,
                }

            if rev_outcome == "timeout":
                session.update_state(
                    self.repo_root,
                    self.slug,
                    current_step=current_step,
                    step_status="failed",
                    status="failed",
                )
                return {
                    "status": "timeout",
                    "phase": "reviewer",
                    "step": current_step,
                    "outcome": rev_outcome,
                    "reason": describe_run_failure(
                        "reviewer", rev_runner, rev_record, self._role_timeout("reviewer")),
                }

            verdict, defects = self._evaluate_review(current_step, rev_runner, rev_record)

            if verdict == "pass":
                self._emit_event(
                    "stage_finished",
                    stage_id=f"step-{current_step}",
                    attempt=retries + 1,
                    status="passed",
                    runtime=getattr(rev_runner, "runtime", None),
                    model=getattr(rev_runner, "model", None),
                    duration_ms=(time.monotonic() - impl_t0) * 1000.0,
                    detail="passed",
                )
                session.update_state(
                    self.repo_root,
                    self.slug,
                    current_step=current_step,
                    step_status="passed",
                )
                session.patch_blackboard(self.repo_root, self.slug, {"open_defects": None})
                current_step += 1
                st = session.load_state(self.repo_root, self.slug)
                total_steps = st.get("total_steps", 1)
                if current_step > total_steps:
                    session.update_state(self.repo_root, self.slug, status="completed")
                    return {
                        "status": "completed",
                        "current_step": total_steps,
                        "total_steps": total_steps,
                    }
                else:
                    session.update_state(
                        self.repo_root,
                        self.slug,
                        current_step=current_step,
                        step_status="pending",
                    )
            else:
                rev_cause = describe_run_failure("reviewer", rev_runner, rev_record) if rev_outcome == "fail" else ""
                self._emit_event(
                    "stage_retry",
                    stage_id=f"step-{current_step}",
                    attempt=retries + 1,
                    status="retry",
                    runtime=getattr(rev_runner, "runtime", None),
                    model=getattr(rev_runner, "model", None),
                    duration_ms=(time.monotonic() - impl_t0) * 1000.0,
                    detail=rev_cause or f"Reviewer verdict FAIL on step {current_step}",
                )
                failure = self._record_step_failure(current_step, defects, cause=rev_cause)
                if failure:
                    return failure

        session.update_state(self.repo_root, self.slug, status="completed")
        return {
            "status": "completed",
            "current_step": current_step - 1,
            "total_steps": total_steps,
        }

    def _emit_failed_start(self, exc: BaseException) -> None:
        """Leave the cause in the event stream when a run ends before its `run_started` event."""
        cause = one_line_cause(f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__)
        self._emit_event("run_started", status="running", detail=f"Starting issue '{self.slug}'")
        self._emit_event("run_finished", status="failed", detail=cause)

    def orchestrate(
        self,
        skip_scout: bool = False,
        skip_architect: bool = False,
    ) -> Dict[str, Any]:
        """Execute complete orchestration lifecycle."""
        try:
            return self._orchestrate(skip_scout=skip_scout, skip_architect=skip_architect)
        except Exception as exc:
            if not self.events:
                self._emit_failed_start(exc)
            raise

    def _orchestrate(self, skip_scout: bool = False, skip_architect: bool = False) -> Dict[str, Any]:
        run_start = time.monotonic()
        if self.dry_run:
            self._emit_event("run_started", status="dry-run", detail=f"Dry-run issue '{self.slug}'")
            preview_res = self.preview(skip_scout=skip_scout, skip_architect=skip_architect)
            self._emit_event(
                "run_finished",
                status="dry-run",
                duration_ms=(time.monotonic() - run_start) * 1000.0,
                detail=f"Dry-run issue '{self.slug}' completed",
            )
            return preview_res

        eff_skip_scout = skip_scout
        eff_skip_arch = skip_architect
        if self.resume:
            st_cur = session.load_state(self.repo_root, self.slug) or {}
            research_file = os.path.join(session.get_session_dir(self.repo_root, self.slug), "research.md")
            if st_cur.get("phase") in ("planning", "execution") or (
                os.path.isfile(research_file) and not session.is_scaffold_research(textio.read_text(research_file, strict=False))
            ):
                eff_skip_scout = True
            if st_cur.get("plan_approved") or session.issue_plan_state(self.repo_root, self.slug) == session.PLAN_READY:
                eff_skip_arch = True
        roles_to_run: List[str] = []
        if not eff_skip_scout:
            roles_to_run.append("scout")
        if not eff_skip_arch and session.issue_plan_state(self.repo_root, self.slug) != session.PLAN_READY:
            roles_to_run.append("architect")
        roles_to_run.extend(["implementer", "reviewer"])
        self._preflight_roles(roles_to_run)

        # An issue run straight from the daemon has no blackboard yet; the claim lives in it.
        if session.load_state(self.repo_root, self.slug) is None and session.issue_file(self.repo_root, self.slug):
            session.init_session(self.repo_root, self.slug, execution_mode="role-based")
        claimed = handoff.acquire_claim(
            self.repo_root,
            self.slug,
            run_id=self.run_id,
            runtime="supervisor",
            ttl_seconds=self._role_timeout("scout") + CLAIM_TTL_MARGIN_SECONDS,
            force=self.force,
        )
        if not claimed:
            if session.issue_file(self.repo_root, self.slug):
                res = {
                    "status": "blocked",
                    "reason": f"Issue '{self.slug}' is currently claimed by another process in state.json.",
                }
            else:
                # Without a ticket there is no blackboard to hold a claim: nobody else has it.
                res = {
                    "status": "blocked",
                    "reason": (
                        f"Issue '{self.slug}' has no file in this working tree. Commit it: a worktree holds "
                        f"committed files only. If branch 'along/{self.slug}' exists, merge the commit into it."
                    ),
                }
            self._emit_event("run_started", status="running", detail=f"Starting issue '{self.slug}'")
            self._emit_event(
                "run_finished",
                status="blocked",
                duration_ms=(time.monotonic() - run_start) * 1000.0,
                detail=res["reason"],
            )
            return res

        self._emit_event(
            "run_started",
            status="running",
            detail=f"{'Resuming' if self.resume else 'Starting'} issue '{self.slug}'",
        )

        if self.resume:
            st_cur = session.load_state(self.repo_root, self.slug) or {}
            research_file = os.path.join(session.get_session_dir(self.repo_root, self.slug), "research.md")
            if st_cur.get("phase") in ("planning", "execution") or (
                os.path.isfile(research_file) and not session.is_scaffold_research(textio.read_text(research_file, strict=False))
            ):
                skip_scout = True
                self._emit_event("stage_skipped", stage_id="scout", status="skipped", detail="Resumed with existing research")
            if st_cur.get("plan_approved") or session.issue_plan_state(self.repo_root, self.slug) == session.PLAN_READY:
                if not st_cur.get("plan_approved"):
                    self.run_issue_plan_phase()
                skip_architect = True
                self._emit_event("stage_skipped", stage_id="architect", status="skipped", detail="Resumed with approved plan")

        can_handle_signals = threading.current_thread() is threading.main_thread()
        old_sigint = None
        old_sigterm = None

        def _cleanup_handler(signum, frame):
            # Only this run's own claim: one taken over by another run stays. REQ-6
            handoff.release_claim(self.repo_root, self.slug, run_id=self.run_id)
            if signum == signal.SIGINT and callable(old_sigint):
                old_sigint(signum, frame)
            elif old_sigterm and signum == signal.SIGTERM and callable(old_sigterm):
                old_sigterm(signum, frame)
            sys.exit(130)

        if can_handle_signals:
            old_sigint = signal.getsignal(signal.SIGINT)
            old_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
            signal.signal(signal.SIGINT, _cleanup_handler)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, _cleanup_handler)

        final_res: Dict[str, Any] = {"status": "failed"}
        try:
            if self.tracer:
                try:
                    self.tracer.start_run()
                    if self.profile_name and self.tracer.root_span:
                        self.tracer.root_span.attributes["along.orchestration.profile"] = str(self.profile_name)
                except (ValueError, OSError, RuntimeError):
                    pass

            if not skip_scout:
                self._emit_event(
                    "stage_started", stage_id="scout", attempt=1, status="running",
                    detail="Scout phase", **self._role_agent("scout"),
                )
                scout_res = self.run_scout_phase()
                if scout_res.get("status") != "done":
                    final_res = scout_res
                    return final_res
                self._emit_event("stage_finished", stage_id="scout", attempt=1, status="passed", detail="passed")

            if not skip_architect:
                # An issue that brings its own plan runs no agent here.
                has_plan = session.issue_plan_state(self.repo_root, self.slug) is not None
                self._emit_event(
                    "stage_started", stage_id="architect", attempt=1, status="running",
                    detail="Plan / architect phase", **({} if has_plan else self._role_agent("architect")),
                )
                arch_res = self.run_issue_plan_phase() or self.run_architect_phase()
                if arch_res.get("status") != "done":
                    final_res = arch_res
                    return final_res
                self._emit_event("stage_finished", stage_id="architect", attempt=1, status="passed", detail="passed")

            final_res = self.run_step_loop()
            return final_res

        except SystemExit:
            final_res = {"status": "failed", "reason": "The worker was stopped by a signal"}
            raise
        except KeyboardInterrupt:
            final_res = {"status": "failed", "reason": "Interrupted from the keyboard"}
            raise
        except Exception as exc:
            final_res = {
                "status": "failed",
                "reason": one_line_cause(f"{type(exc).__name__}: {exc}" if str(exc) else type(exc).__name__),
            }
            raise
        finally:
            end_status = str(final_res.get("status") or "failed")
            end_detail = str(final_res.get("reason") or f"Issue '{self.slug}' finished with status '{end_status}'")
            open_stage = self._open_stage
            if end_status == "needs-input" and not any(e.get("event") == "needs_input" for e in self.events):
                self._emit_event(
                    "needs_input",
                    stage_id=str((open_stage or {}).get("stage_id") or final_res.get("phase")
                                 or f"step-{final_res.get('step', 1)}"),
                    status="needs-input",
                    detail=end_detail,
                )
            elif open_stage is not None and end_status not in ("completed", "needs-input"):
                # The stage that ended the run ends with it.
                self._emit_event(
                    "stage_finished",
                    stage_id=open_stage["stage_id"],
                    attempt=open_stage["attempt"],
                    status="timeout" if end_status == "timeout" else "failed",
                    runtime=open_stage["runtime"],
                    model=open_stage["model"],
                    duration_ms=(time.monotonic() - open_stage["since"]) * 1000.0,
                    detail=end_detail,
                )
            self._emit_event(
                "run_finished",
                status=end_status,
                duration_ms=(time.monotonic() - run_start) * 1000.0,
                detail=end_detail,
            )
            if self.tracer:
                try:
                    self.tracer.end_run()
                    self.tracer.flush()
                except (ValueError, OSError, RuntimeError):
                    pass
            handoff.release_claim(self.repo_root, self.slug, run_id=self.run_id)
            if can_handle_signals:
                if old_sigint is not None:
                    signal.signal(signal.SIGINT, old_sigint)
                if hasattr(signal, "SIGTERM") and old_sigterm is not None:
                    signal.signal(signal.SIGTERM, old_sigterm)


_VERDICT_RE = re.compile(r"VERDICT:\s*(PASS|FAIL)\b", re.IGNORECASE)
_FENCED_BLOCK_RE = re.compile(r"```([A-Za-z0-9_-]*)[ \t]*\r?\n(.*?)\r?\n```", re.DOTALL)


class PipelineOrchestrator:
    """Universal declarative stages: pipeline engine with bounded rework loops and JSONL progress."""

    def __init__(
        self,
        pipeline: Optional[Union[str, Dict[str, Any]]],
        repo_root: Optional[str] = None,
        overrides: Optional[Dict[str, Any]] = None,
        set_vars: Optional[Mapping[str, str]] = None,
        issue_slug: Optional[str] = None,
        dry_run: bool = False,
        events_file: Optional[str] = None,
        on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
        runner_factory: Optional[Callable[..., BaseRunner]] = None,
        timeout: Optional[int] = None,
        checkpoint_file: Optional[str] = None,
        from_stage: Optional[str] = None,
        resume: bool = False,
        run_id: Optional[str] = None,
        transport: Optional[str] = None,
    ) -> None:
        self.repo_root = repo.canonical_path(repo_root) if repo_root else (repo.find_repo_root() or os.getcwd())
        merged_overrides = dict(overrides) if overrides else {}
        if timeout is not None and "timeout" not in merged_overrides:
            merged_overrides["timeout"] = int(timeout)

        self.issue_slug = str(issue_slug).strip() if issue_slug else None
        self.dry_run = bool(dry_run)
        self.from_stage = str(from_stage).strip() if from_stage else None
        self.resume = bool(resume)
        self.transport: Optional[str] = str(transport).strip().lower() if transport else None
        self._stage_transport_fallback: Dict[str, str] = {}
        self._checkpoint_data: Optional[Dict[str, Any]] = None

        resolved_cp_path: Optional[str] = os.path.abspath(checkpoint_file) if checkpoint_file else None
        if self.resume:
            if not resolved_cp_path and self.issue_slug and run_id and str(run_id).strip():
                # Only this run's own checkpoint; never the newest one of the issue, which
                # may belong to another run [bug--orchestration-runner-reliability] REQ-3.
                resolved_cp_path = os.path.join(
                    handoff.get_runs_dir(self.repo_root, self.issue_slug),
                    f"{str(run_id).strip()}.checkpoint.json",
                )
            if not resolved_cp_path or not os.path.isfile(resolved_cp_path):
                raise FileNotFoundError(
                    f"Pipeline checkpoint file not found for --resume: '{resolved_cp_path or checkpoint_file or ''}'. "
                    "Pass --checkpoint-file, or --run-id of the run to resume."
                )
            raw_cp = textio.read_text(resolved_cp_path, strict=True)
            loaded_cp = json.loads(raw_cp)
            if not isinstance(loaded_cp, dict):
                raise ValueError(f"Invalid pipeline checkpoint JSON in '{resolved_cp_path}'")
            self._checkpoint_data = loaded_cp

        if pipeline is None and self._checkpoint_data:
            pipeline = self._checkpoint_data.get("pipeline_source") or self._checkpoint_data.get("pipeline")
        if pipeline is None:
            raise ValueError("Pipeline configuration path, template name, or dictionary is required")

        self._pipeline_source_spec: Optional[str] = pipeline if isinstance(pipeline, str) else None

        effective_set_vars: Dict[str, str] = {}
        if self._checkpoint_data and isinstance(self._checkpoint_data.get("vars"), dict):
            for k, v in self._checkpoint_data["vars"].items():
                sk = str(k)
                if sk in ("workspace", "config_dir") or v is None:
                    continue
                effective_set_vars[sk] = str(v)
        if set_vars:
            for k, v in set_vars.items():
                effective_set_vars[str(k)] = str(v)

        self.config = orchestration_profiles.resolve_pipeline_config(
            pipeline,
            repo_root=self.repo_root,
            overrides=merged_overrides or None,
            set_vars=effective_set_vars or None,
        )
        self.pipeline_name = str(self.config.get("name") or "pipeline")
        self.config_dir = str(self.config.get("_config_dir") or self.repo_root)
        self.vars_map: Dict[str, str] = dict(self.config.get("_vars") or {})

        if not self.issue_slug and self._checkpoint_data and self._checkpoint_data.get("issue_slug"):
            self.issue_slug = str(self._checkpoint_data["issue_slug"]).strip() or None

        if run_id and str(run_id).strip():
            self.run_id = str(run_id).strip()
        elif self._checkpoint_data and self._checkpoint_data.get("run_id"):
            self.run_id = str(self._checkpoint_data["run_id"])
        else:
            self.run_id = f"pipe-{uuid.uuid4().hex[:12]}"
        self.on_event = on_event
        self.runner_factory = runner_factory
        self.events: List[Dict[str, Any]] = []
        self._event_assembler: Optional[Any] = None
        self.execution_log: List[Dict[str, Any]] = []
        self._active_process: Optional[subprocess.Popen] = None
        self._env_map = envcfg.load_env_vars(repo_root=self.repo_root, extra_dirs=(self.config_dir,))
        self._ensured_endpoints: Dict[str, Any] = {}

        if resolved_cp_path:
            self.checkpoint_file: Optional[str] = resolved_cp_path
        elif self.issue_slug and not self.dry_run:
            self.checkpoint_file = os.path.join(
                handoff.get_runs_dir(self.repo_root, self.issue_slug),
                f"{self.run_id}.checkpoint.json",
            )
        else:
            self.checkpoint_file = None

        if events_file:
            self.events_file: Optional[str] = os.path.abspath(events_file)
            self._explicit_events_file = True
        elif self.issue_slug and not self.dry_run:
            self.events_file = os.path.join(
                handoff.get_runs_dir(self.repo_root, self.issue_slug),
                f"{self.run_id}.events.jsonl",
            )
            self._explicit_events_file = False
        elif self._checkpoint_data and self._checkpoint_data.get("events_file") and not self.dry_run:
            self.events_file = os.path.abspath(str(self._checkpoint_data["events_file"]))
            self._explicit_events_file = False
        else:
            self.events_file = None
            self._explicit_events_file = False

    def _emit_event(
        self,
        event: str,
        *,
        stage_id: Optional[str] = None,
        attempt: Optional[int] = None,
        status: str = "",
        runtime: Optional[str] = None,
        model: Optional[str] = None,
        effort: Optional[str] = None,
        duration_ms: float = 0.0,
        detail: str = "",
    ) -> Dict[str, Any]:
        from .acp import events as acp_events

        persist = bool(self.events_file and (not self.dry_run or self._explicit_events_file))
        target_path = self.events_file if persist else None
        if self._event_assembler is None or self._event_assembler.events_path != target_path:
            self._event_assembler = acp_events.RunEventAssembler(
                self.run_id,
                target_path,
                slug=self.issue_slug,
            )
        eff_status = "skipped" if event == "stage_skipped" and not status else status
        dur = round(float(duration_ms), 1)
        det = str(detail or "")
        legacy_fields: Dict[str, Any] = {
            "pipeline": self.pipeline_name,
            "event": event,
            "stage_id": stage_id,
            "attempt": attempt,
            "status": eff_status,
            "runtime": runtime,
            "model": model,
            "effort": effort,
            "duration_ms": dur,
            "detail": det,
        }
        kind = acp_events.map_legacy_event_kind(event, eff_status)
        data = {
            "pipeline": self.pipeline_name,
            "attempt": attempt,
            "status": eff_status,
            "model": model,
            "effort": effort,
            "duration_ms": dur,
            "detail": det,
        }
        payload = self._event_assembler.emit(
            kind,
            stage_id=stage_id,
            runtime=runtime,
            data=data,
            extra_fields=legacy_fields,
            persist_events=persist,
        )
        self.events.append(payload)
        if self.on_event:
            self.on_event(dict(payload))
        return payload

    def _resolve_working_dir(self, stage: Dict[str, Any]) -> str:
        raw_wd = (
            stage.get("working_dir")
            or self.config.get("working_dir")
            or (self.config.get("defaults") or {}).get("working_dir")
        )
        if not raw_wd:
            return self.repo_root
        raw_str = str(raw_wd)
        if os.path.isabs(raw_str):
            return os.path.abspath(raw_str)
        repo_cand = os.path.abspath(os.path.join(self.repo_root, raw_str))
        cfg_cand = os.path.abspath(os.path.join(self.config_dir, raw_str))
        if os.path.isdir(repo_cand):
            return repo_cand
        if os.path.isdir(cfg_cand):
            return cfg_cand
        return repo_cand

    def _rewrite_along_command(self, cmd_str: str) -> str:
        match = re.match(r"^(\s*)along(?=$|\s)(.*)$", cmd_str, re.DOTALL)
        if not match:
            return cmd_str
        if shutil.which("along") is None:
            along_exec = repo.resolve_tool_script("along_exec.py")
            if along_exec:
                return f'{match.group(1)}"{sys.executable}" "{along_exec}"{match.group(2)}'
        return cmd_str

    def _run_shell_command(
        self,
        cmd: Union[str, List[str]],
        cwd: str,
        timeout: int,
    ) -> Tuple[int, str, str, bool]:
        if isinstance(cmd, list):
            exec_cmd: Union[str, List[str]] = list(cmd)
            if exec_cmd and exec_cmd[0] == "along":
                if shutil.which("along") is None:
                    along_exec = repo.resolve_tool_script("along_exec.py")
                    if along_exec:
                        exec_cmd = [sys.executable, along_exec, *exec_cmd[1:]]
            use_shell = False
        else:
            exec_cmd = self._rewrite_along_command(str(cmd))
            if os.name == "nt":
                comspec = os.environ.get("ComSpec") or os.environ.get("COMSPEC")
                if not comspec:
                    system_root = os.environ.get("SystemRoot", "")
                    comspec = (
                        os.path.join(system_root, "System32", "cmd.exe")
                        if system_root
                        else (shutil.which("cmd.exe") or "cmd.exe")
                    )
                # /d skips AutoRun; /s unconditionally strips only our outer quotes so
                # cmd.exe preserves inner quotes regardless of quoting/operator mix.
                exec_cmd = f'"{comspec}" /d /s /c "{exec_cmd}"'
                use_shell = False
            else:
                use_shell = True

        kwargs = proc.spawn_group_kwargs()
        try:
            proc_obj = subprocess.Popen(
                exec_cmd,
                cwd=cwd,
                env=proc.child_env(),
                shell=use_shell,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                **kwargs,
            )
        except (OSError, ValueError) as exc:
            return 127, "", str(exc), False

        self._active_process = proc_obj
        try:
            stdout, stderr = proc_obj.communicate(timeout=timeout)
            return int(proc_obj.returncode or 0), stdout or "", stderr or "", False
        except subprocess.TimeoutExpired:
            proc.kill_process_tree(proc_obj, grace=5.0)
            try:
                stdout, stderr = proc_obj.communicate(timeout=10)
            except (subprocess.TimeoutExpired, OSError):
                stdout, stderr = "", ""
            return 124, stdout or "", stderr or f"Command timed out after {timeout}s", True
        finally:
            self._active_process = None

    def _resolve_skill_path(self, skill_name: str) -> str:
        clean = str(skill_name).strip()
        candidates = [
            os.path.join(self.repo_root, "skills", clean, "SKILL.md"),
            os.path.join(self.config_dir, "skills", clean, "SKILL.md"),
            os.path.join(repo.global_along_dir(), "skills", clean, "SKILL.md"),
        ]
        for tpl in repo.SKILL_TOOL_DIRS:
            candidates.append(os.path.join(os.path.expanduser(tpl.format(skill=clean)), "SKILL.md"))
        for cand in candidates:
            if os.path.isfile(cand):
                return cand
        raise FileNotFoundError(f"Skill '{clean}' SKILL.md not found in repository or global skills")

    def _resolve_existing_file(
        self,
        path_spec: str,
        search_roots: Tuple[str, ...],
    ) -> Optional[str]:
        raw = str(path_spec).strip()
        if not raw:
            return None
        if os.path.isabs(raw):
            abs_p = os.path.abspath(raw)
            return abs_p if os.path.isfile(abs_p) else None
        for root in search_roots:
            cand = os.path.abspath(os.path.join(root, raw))
            if os.path.isfile(cand):
                return cand
        return None

    def _build_agent_brief(
        self,
        stage: Dict[str, Any],
        working_dir: str,
        feedback: Optional[str],
        attempt: int,
    ) -> Tuple[str, List[str]]:
        sections: List[str] = []
        missing_dry: List[str] = []

        prompt_file = stage.get("prompt_file")
        if prompt_file:
            p_path = self._resolve_existing_file(
                str(prompt_file),
                (self.config_dir, self.repo_root, working_dir),
            )
            if not p_path:
                raise FileNotFoundError(f"Stage '{stage['id']}' prompt_file not found: '{prompt_file}'")
            raw_prompt = textio.read_text(p_path, strict=False)
            raw_prompt = envcfg.resolve_env_string(
                raw_prompt,
                self._env_map,
                key_path="prompt_file",
                source=p_path,
            )
            raw_prompt = orchestration_profiles.substitute_vars(raw_prompt, self.vars_map)
        else:
            raw_prompt = str(stage.get("prompt") or "")

        sections.append(raw_prompt.strip())

        skills = stage.get("skills") or []
        if skills:
            sections.append("\n## Skills")
            for sk in skills:
                sk_path = self._resolve_skill_path(str(sk))
                sk_text = textio.read_text(sk_path, strict=False).strip()
                sections.append(f"\n### Skill: {sk}\n{sk_text}")

        ctx_files = stage.get("context_files") or []
        if ctx_files:
            sections.append("\n## Context Files")
            for ctx_spec in ctx_files:
                resolved = self._resolve_existing_file(
                    str(ctx_spec),
                    (working_dir, self.repo_root, self.config_dir),
                )
                if not resolved:
                    if self.dry_run:
                        missing_dry.append(str(ctx_spec))
                        sections.append(
                            f"\n### Context: {ctx_spec}\n[dry-run: context file '{ctx_spec}' will be loaded at runtime]"
                        )
                        continue
                    raise FileNotFoundError(
                        f"Stage '{stage['id']}' required context_file not found: '{ctx_spec}'"
                    )
                ctx_text = textio.read_text(resolved, strict=False)
                sections.append(f"\n### Context: {ctx_spec}\n{ctx_text}")

        if feedback:
            sections.append(f"\n## Rework Feedback (Attempt {attempt})\n{feedback.strip()}")

        return "\n".join(sections).strip() + "\n", missing_dry

    def _extract_payload(self, text: str, mode: str) -> str:
        clean_mode = (mode or "raw").strip().lower()
        if clean_mode == "raw":
            return text

        blocks = list(_FENCED_BLOCK_RE.finditer(text or ""))
        if clean_mode == "markdown":
            whole_fence = re.match(
                r"^\s*```(?:markdown|md)?[ \t]*\r?\n(.*?)\r?\n```\s*$",
                text or "",
                re.DOTALL | re.IGNORECASE,
            )
            if whole_fence:
                return whole_fence.group(1).rstrip() + "\n"
            for m in blocks:
                if m.group(1).lower() in ("markdown", "md"):
                    return m.group(2).rstrip() + "\n"
            return (text or "").strip() + ("\n" if (text or "").strip() else "")

        if clean_mode == "json":
            candidate = ""
            for m in blocks:
                if m.group(1).lower() == "json":
                    candidate = m.group(2).strip()
                    break
            if not candidate and blocks:
                candidate = blocks[0].group(2).strip()
            if not candidate:
                candidate = (text or "").strip()
            try:
                json.loads(candidate)
            except (json.JSONDecodeError, ValueError) as exc:
                raise ValueError(f"Output extract='json' failed JSON validation: {exc}") from exc
            return candidate + "\n"

        if clean_mode == "yaml":
            from . import bootstrap
            ruamel_yaml = bootstrap.require("ruamel.yaml")
            yaml = ruamel_yaml.YAML(typ="safe")
            candidate = ""
            for m in blocks:
                if m.group(1).lower() in ("yaml", "yml"):
                    candidate = m.group(2).strip()
                    break
            if not candidate and blocks:
                candidate = blocks[0].group(2).strip()
            if not candidate:
                candidate = (text or "").strip()
            if not candidate:
                raise ValueError("Output extract='yaml' received empty output")
            try:
                parsed = yaml.load(candidate)
            except (ruamel_yaml.YAMLError, ValueError, TypeError, AttributeError) as exc:
                raise ValueError(f"Output extract='yaml' failed YAML validation: {exc}") from exc
            if parsed is None:
                raise ValueError("Output extract='yaml' parsed to null/empty YAML")
            return candidate + "\n"

        raise ValueError(f"Unsupported extract mode '{mode}'")

    def _resolve_output_path(self, output_spec: str, working_dir: str) -> str:
        raw = str(output_spec).strip()
        if os.path.isabs(raw):
            return os.path.abspath(raw)
        return os.path.abspath(os.path.join(working_dir, raw))

    def _check_verdict(self, text_output: str, output_file_path: Optional[str]) -> Tuple[bool, str]:
        matches = list(_VERDICT_RE.finditer(text_output or ""))
        source_text = text_output or ""
        if not matches and output_file_path and os.path.isfile(output_file_path):
            file_text = textio.read_text(output_file_path, strict=False)
            matches = list(_VERDICT_RE.finditer(file_text))
            source_text = file_text
        if not matches:
            return False, "Missing required VERDICT: PASS|FAIL in stage output"
        verdict = matches[-1].group(1).upper()
        if verdict == "PASS":
            return True, ""
        excerpt = source_text[max(0, matches[-1].start() - 120): matches[-1].end() + 240].strip()
        return False, f"Stage returned VERDICT: FAIL ({excerpt})"

    def _resolve_stage_inference(self, stage: Dict[str, Any], runtime: str) -> Any:
        from . import inference as inference_mod
        raw_inf = stage.get("inference")
        ep_arg = None if (not raw_inf or raw_inf is True) else str(raw_inf).strip()
        merged_env = dict(service_config.load_service_env(repo_root=self.repo_root))
        merged_env.update(self._env_map)
        if self.dry_run:
            _ep, launch = inference_mod.prepare_launch(
                runtime,
                ep_arg,
                ensure_endpoint=False,
                env_map=merged_env,
            )
            return launch
        if ep_arg is not None and ep_arg in self._ensured_endpoints:
            return inference_mod.runtime_launch(
                runtime,
                self._ensured_endpoints[ep_arg],
                env_map=merged_env,
            )
        try:
            ep = inference_mod.resolve(ep_arg)
        except inference_mod.InferenceNotConfigured:
            if ep_arg is None:
                _ep, launch = inference_mod.prepare_launch(
                    runtime,
                    None,
                    ensure_endpoint=False,
                    env_map=merged_env,
                )
                return launch
            raise
        if ep.name in self._ensured_endpoints:
            return inference_mod.runtime_launch(
                runtime,
                self._ensured_endpoints[ep.name],
                env_map=merged_env,
            )
        ensured_ep, launch = inference_mod.prepare_launch(
            runtime,
            ep.name,
            ensure_endpoint=True,
            env_map=merged_env,
        )
        self._ensured_endpoints[ep.name] = ensured_ep
        return launch

    def _instantiate_stage_runner(
        self,
        stage: Dict[str, Any],
        working_dir: str,
    ) -> BaseRunner:
        raw_rt = stage.get("runtime")
        runtime = str(raw_rt).strip().lower() if raw_rt else ""
        if not runtime:
            if self.runner_factory is not None:
                runtime = "generic"
            else:
                service_config.preflight_runtime(
                    service_config.OperationalDefaults(runtime=None, role=stage.get("role"))
                )
        model = stage.get("model")
        effort = stage.get("effort")
        extra_args = list(stage.get("args") or [])
        stage_timeout = int(stage.get("timeout") or orchestration_profiles.DEFAULT_TIMEOUT)
        env_passthrough = list(stage.get("env_passthrough") or [])
        env_overrides: Dict[str, str] = {
            k: self._env_map[k]
            for k in env_passthrough
            if k in self._env_map
        }
        runner_root = self.repo_root if (self.issue_slug or working_dir == self.repo_root) else working_dir

        runner_kwargs: Dict[str, Any] = {
            "repo_root": runner_root,
            "issue_slug": self.issue_slug,
            "model": model,
            "effort": effort,
            "timeout": stage_timeout,
            "extra_args": extra_args,
            "env_overrides": env_overrides or None,
            "dry_run": self.dry_run,
            "role": str(stage.get("role") or stage["id"]),
            "env_passthrough": env_passthrough,
            "allow_adhoc": (self.issue_slug is None),
        }
        from . import inference as inference_mod
        if stage.get("inference") or (self.runner_factory is None and inference_mod.is_routed(runtime)):
            runner_kwargs["inference"] = self._resolve_stage_inference(stage, runtime)

        if not self.runner_factory:
            from . import repoconfig
            from .runner import registry as runner_registry

            spec = runner_registry.get_spec(runtime)
            if spec is not None:
                try:
                    repo_cfg = repoconfig.load_repo_config(self.repo_root)
                except (OSError, ValueError):
                    repo_cfg = None
                selected_transport = runner_registry.select_transport(
                    runtime,
                    cli=self.transport,
                    stage=stage,
                    repo_cfg=repo_cfg,
                )
                if selected_transport == "acp":
                    reason = runner_registry.preflight_acp(spec, repo_root=self.repo_root)
                    if reason is None:
                        from .runner.acp_runner import AcpRunner
                        return AcpRunner(
                            spec=spec,
                            events_file=self.events_file,
                            assembler_listener=self.on_event,
                            **runner_kwargs,
                        )
                    if spec.oneshot_runner_cls is not None:
                        print(f"[Warning] ACP unavailable for {runtime}: {reason}; using oneshot", file=sys.stderr)
                        self._stage_transport_fallback[str(stage["id"])] = reason
                    else:
                        raise service_config.RuntimeNotConfiguredError(reason)

        if not self.runner_factory and runtime in ("antigravity", "agy"):
            from .runner.antigravity import AntigravityRunner
            return AntigravityRunner(**runner_kwargs)

        factory = self.runner_factory or get_runner
        runner = factory(runtime=runtime, **runner_kwargs)
        fallback = self._stage_transport_fallback.get(str(stage["id"]))
        if fallback:
            runner.transport_fallback = fallback
        return runner

    def _unsupported_stage_option(self) -> Optional[str]:
        """First agent-stage option its runtime does not support, as an error message.

        Skipped when a custom `runner_factory` is injected (it owns construction).
        [bug--orchestration-runner-reliability] REQ-4.
        """
        if self.runner_factory:
            return None
        from . import inference as inference_mod
        from .runner import RUNNER_MAP
        from .runner.antigravity import AntigravityRunner
        for stage in self.config.get("stages") or []:
            if str(stage.get("kind")) != "agent":
                continue
            if stage.get("base_url"):
                return (
                    f"Stage '{stage.get('id')}': option 'base_url' was removed; "
                    "declare the endpoint under inference.endpoints and set 'inference: <name>'"
                )
            raw_rt = stage.get("runtime")
            runtime = str(raw_rt).strip().lower() if raw_rt else ""
            if not runtime:
                continue
            runner_cls = AntigravityRunner if runtime in ("antigravity", "agy") else RUNNER_MAP.get(runtime)
            if runner_cls is None:
                continue
            if stage.get("inference") and "inference" not in runner_cls.SUPPORTED_STAGE_OPTIONS:
                return (
                    f"Stage '{stage.get('id')}': option 'inference' is not supported by runtime "
                    f"'{runtime}'"
                )
            if not stage.get("inference") and inference_mod.is_routed(runtime):
                try:
                    inference_mod.resolve(None)
                except inference_mod.InferenceNotConfigured:
                    return (
                        f"Stage '{stage.get('id')}': runtime '{runtime}' is routed through "
                        "~/.along/config.yaml; set inference.default or set 'inference: <name>' on the stage"
                    )
        return None

    def _detect_run_needs_input(self, rc: int, out_txt: str, err_txt: str) -> Tuple[bool, str]:
        """Detect structured needs-input exit code 3 or JSON status='needs-input' from a run stage."""
        parsed: Optional[Dict[str, Any]] = None
        stripped = (out_txt or "").strip()
        if stripped.startswith("{"):
            try:
                candidate = json.loads(stripped)
                if isinstance(candidate, dict):
                    parsed = candidate
            except (json.JSONDecodeError, ValueError):
                parsed = None

        if parsed and str(parsed.get("status") or "").strip().lower() == "needs-input":
            msg = str(
                parsed.get("message")
                or parsed.get("reason")
                or err_txt
                or f"Command requested operator input (exit code {rc})"
            ).strip()
            return True, msg

        if rc == EXIT_NEEDS_INPUT:
            msg = (err_txt or out_txt or f"Command exited with code {EXIT_NEEDS_INPUT} (needs-input)").strip()
            return True, msg

        return False, ""

    def _write_checkpoint(
        self,
        *,
        paused_stage: str,
        paused_stage_index: int,
        reason: str,
        stage_results: List[Dict[str, Any]],
        attempt_counts: Dict[str, int],
        retry_counts: Dict[str, int],
        pending_feedback: Dict[str, str],
        status: str = "needs-input",
    ) -> Optional[str]:
        """Write a resumable checkpoint JSON when a checkpoint target is configured.

        Written after every finished stage and on failure, not only on `needs-input`, so
        `failed` / `interrupted` runs can resume with their retry budget intact.
        """
        if not self.checkpoint_file:
            return None
        completed: List[str] = [
            str(c) for c in ((self._checkpoint_data or {}).get("completed_stages") or [])
        ]
        for s_rec in stage_results:
            sid = str(s_rec.get("id") or "")
            if s_rec.get("status") == "passed" and sid and sid not in completed:
                completed.append(sid)
        payload = {
            "schema": 1,
            "ts": session._utc_now_iso(),
            "run_id": self.run_id,
            "pipeline": self.pipeline_name,
            "pipeline_source": self._pipeline_source_spec,
            "issue_slug": self.issue_slug,
            "status": status,
            "paused_stage": paused_stage,
            "paused_stage_index": paused_stage_index,
            "reason": reason,
            "completed_stages": completed,
            "stages": stage_results,
            "vars": dict(self.vars_map),
            "attempt_counts": dict(attempt_counts),
            "retry_counts": dict(retry_counts),
            "pending_feedback": dict(pending_feedback),
            "events_file": self.events_file,
        }
        parent = os.path.dirname(self.checkpoint_file)
        if parent:
            os.makedirs(parent, exist_ok=True)
        textio.write_text(self.checkpoint_file, json.dumps(payload, indent=2) + "\n", newline="\n")
        return self.checkpoint_file

    def run(self) -> Dict[str, Any]:
        """Execute all configured pipeline stages sequentially with bounded on_fail loops."""
        run_start = time.monotonic()
        self._ensured_endpoints = {}
        stages = list(self.config.get("stages") or [])
        id_to_index = {str(st["id"]): idx for idx, st in enumerate(stages)}
        attempt_counts: Dict[str, int] = {}
        retry_counts: Dict[str, int] = {}
        pending_feedback: Dict[str, str] = {}
        stage_results: List[Dict[str, Any]] = []

        if self._checkpoint_data:
            # The retry budget and routed feedback survive a resume.
            cp_data = self._checkpoint_data
            for src, dst in (("attempt_counts", attempt_counts), ("retry_counts", retry_counts)):
                raw_map = cp_data.get(src)
                if isinstance(raw_map, dict):
                    for k, v in raw_map.items():
                        if isinstance(v, int) and not isinstance(v, bool):
                            dst[str(k)] = v
            raw_fb = cp_data.get("pending_feedback")
            if isinstance(raw_fb, dict):
                pending_feedback.update({str(k): str(v) for k, v in raw_fb.items()})

        effective_from = self.from_stage
        if not effective_from and self._checkpoint_data:
            raw_paused = self._checkpoint_data.get("paused_stage")
            if raw_paused:
                effective_from = str(raw_paused).strip()

        start_idx = 0
        skipped_stages: List[str] = []
        if effective_from:
            if effective_from not in id_to_index:
                raise ValueError(
                    f"Unknown stage '{effective_from}' for pipeline '{self.pipeline_name}' "
                    f"(available: {', '.join(id_to_index.keys())})"
                )
            start_idx = id_to_index[effective_from]

        if not self.dry_run and self.runner_factory is None:
            for stage in stages[start_idx:]:
                if str(stage.get("kind")) != "agent":
                    continue
                rt = stage.get("runtime")
                resolved = service_config.OperationalDefaults(
                    runtime=rt,
                    model=stage.get("model"),
                    effort=stage.get("effort"),
                    binary=service_config.resolve_runner_binary(rt),
                    role=stage.get("role"),
                )
                service_config.preflight_runtime(resolved)

        can_handle_signals = threading.current_thread() is threading.main_thread()
        old_sigint = None
        old_sigterm = None

        def _cleanup_handler(signum, frame):
            if self._active_process is not None:
                proc.kill_process_tree(self._active_process, grace=2.0)
            if signum == signal.SIGINT and callable(old_sigint):
                old_sigint(signum, frame)
            elif old_sigterm and signum == signal.SIGTERM and callable(old_sigterm):
                old_sigterm(signum, frame)
            sys.exit(130)

        if can_handle_signals:
            old_sigint = signal.getsignal(signal.SIGINT)
            old_sigterm = signal.getsignal(signal.SIGTERM) if hasattr(signal, "SIGTERM") else None
            signal.signal(signal.SIGINT, _cleanup_handler)
            if hasattr(signal, "SIGTERM"):
                signal.signal(signal.SIGTERM, _cleanup_handler)

        self._emit_event(
            "run_started",
            status="dry-run" if self.dry_run else "running",
            detail=(
                f"Resuming pipeline '{self.pipeline_name}' from stage '{effective_from}'"
                if effective_from
                else f"Starting pipeline '{self.pipeline_name}' ({len(stages)} stage(s))"
            ),
        )

        try:
            option_error = self._unsupported_stage_option()
            if option_error:
                self._emit_event(
                    "run_finished",
                    status="failed",
                    duration_ms=(time.monotonic() - run_start) * 1000.0,
                    detail=option_error,
                )
                return {
                    "status": "failed",
                    "run_id": self.run_id,
                    "pipeline": self.pipeline_name,
                    "reason": option_error,
                    "stages": [],
                    "events": list(self.events),
                }

            for skipped in stages[:start_idx]:
                skipped_id = str(skipped["id"])
                skipped_stages.append(skipped_id)
                self._emit_event(
                    "stage_skipped",
                    stage_id=skipped_id,
                    status="skipped",
                    detail=f"Skipped completed/preceding stage before '{effective_from}'",
                )

            idx = start_idx
            while idx < len(stages):
                stage = stages[idx]
                stage_id = str(stage["id"])
                kind = str(stage["kind"])
                attempt = attempt_counts.get(stage_id, 0) + 1
                attempt_counts[stage_id] = attempt
                working_dir = self._resolve_working_dir(stage)
                stage_timeout = int(stage.get("timeout") or orchestration_profiles.DEFAULT_TIMEOUT)
                rt_name = (
                    "shell"
                    if kind == "run"
                    else (str(stage.get("runtime")).strip().lower() if stage.get("runtime") else "unset")
                )
                model_name = stage.get("model") if kind == "agent" else None
                effort_name = stage.get("effort") if kind == "agent" else None

                self._emit_event(
                    "stage_started",
                    stage_id=stage_id,
                    attempt=attempt,
                    status="dry-run" if self.dry_run else "running",
                    runtime=rt_name,
                    model=model_name,
                    effort=effort_name,
                    detail=f"Stage {idx + 1}/{len(stages)} ({kind})",
                )

                stage_t0 = time.monotonic()
                feedback = pending_feedback.pop(stage_id, None)
                stage_failed = False
                stage_timed_out = False
                needs_input = False
                bypass_on_fail = False
                failure_reason = ""
                stage_entry: Dict[str, Any] = {
                    "id": stage_id,
                    "kind": kind,
                    "attempt": attempt,
                    "runtime": rt_name,
                    "model": model_name,
                    "effort": effort_name,
                }

                if kind == "run":
                    raw_cmd = stage["run"]
                    if self.dry_run:
                        preview_cmd = (
                            self._rewrite_along_command(raw_cmd)
                            if isinstance(raw_cmd, str)
                            else list(raw_cmd)
                        )
                        stage_entry["status"] = "dry-run"
                        stage_entry["command"] = preview_cmd
                        stage_entry["working_dir"] = working_dir
                    else:
                        rc, out_txt, err_txt, timed_out = self._run_shell_command(raw_cmd, working_dir, stage_timeout)
                        stage_entry["exit_code"] = rc
                        stage_entry["stdout"] = out_txt
                        stage_entry["stderr"] = err_txt
                        if timed_out:
                            stage_failed = True
                            stage_timed_out = True
                            failure_reason = err_txt or f"Command timed out after {stage_timeout}s"
                        else:
                            is_ni, ni_msg = self._detect_run_needs_input(rc, out_txt, err_txt)
                            if is_ni:
                                if profiles.autonomous_from_env() or not bool(stage.get("interactive", False)):
                                    stage_failed = True
                                    bypass_on_fail = True
                                    stage_entry["detail"] = ni_msg
                                    failure_reason = (
                                        f"Stage '{stage_id}' requires interactive operator input in unattended run"
                                    )
                                else:
                                    needs_input = True
                                    failure_reason = ni_msg
                            elif rc != 0:
                                stage_failed = True
                                failure_reason = (err_txt or out_txt or f"Command exited with code {rc}").strip()
                else:
                    try:
                        brief, missing_dry = self._build_agent_brief(stage, working_dir, feedback, attempt)
                    except (FileNotFoundError, OSError, ValueError) as exc:
                        stage_failed = True
                        failure_reason = str(exc)
                        brief = ""
                        missing_dry = []

                    runner: Optional[BaseRunner] = None
                    if self.dry_run and self.runner_factory is None and not stage.get("runtime"):
                        stage_entry["status"] = "dry-run"
                        stage_entry["command"] = None
                        stage_entry["brief_bytes"] = len(brief.encode("utf-8"))
                        if missing_dry:
                            stage_entry["missing_context_files"] = missing_dry
                    else:
                        if not stage_failed:
                            try:
                                runner = self._instantiate_stage_runner(stage, working_dir)
                            except (TypeError, ValueError, OSError) as exc:
                                stage_failed = True
                                failure_reason = f"Cannot start runtime for stage '{stage_id}': {exc}"
                        if not stage_failed and runner is not None:
                            record = runner.execute_run(
                                brief=brief,
                                role=str(stage.get("role") or stage_id),
                                model=model_name,
                                effort=effort_name,
                                timeout=stage_timeout,
                                step=idx + 1,
                                dry_run=self.dry_run,
                            )
                            fallback = getattr(runner, "transport_fallback", None)
                            if fallback:
                                record["transport_fallback"] = fallback
                                stage_entry["transport_fallback"] = fallback
                            self.execution_log.append({"stage_id": stage_id, "attempt": attempt, "record": record})
                            outcome = str(record.get("outcome") or "")
                            text_output = (
                                str(getattr(runner.last_result, "text", "") or "")
                                if runner.last_result is not None
                                else ""
                            ) or str(record.get("text") or "")
                            if not text_output and runner.last_result is not None and not self.dry_run:
                                text_output = str(runner.last_result.stdout or "")

                            if self.dry_run:
                                stage_entry["status"] = "dry-run"
                                stage_entry["command"] = record.get("command")
                                stage_entry["brief_bytes"] = len(brief.encode("utf-8"))
                                if missing_dry:
                                    stage_entry["missing_context_files"] = missing_dry
                            elif outcome == "needs-input":
                                ni_msg = text_output.strip() or "Stage requested operator input (needs-input)"
                                if profiles.autonomous_from_env() or not bool(stage.get("interactive", False)):
                                    stage_failed = True
                                    bypass_on_fail = True
                                    stage_entry["detail"] = ni_msg
                                    failure_reason = (
                                        f"Stage '{stage_id}' requires interactive operator input in unattended run"
                                    )
                                else:
                                    needs_input = True
                                    failure_reason = ni_msg
                            elif outcome == "timeout":
                                stage_failed = True
                                stage_timed_out = True
                                failure_reason = f"Agent stage '{stage_id}' timed out after {stage_timeout}s"
                            elif outcome != "done":
                                err_detail = (
                                    str(runner.last_result.stderr or "").strip()
                                    if runner.last_result is not None
                                    else ""
                                )
                                stage_failed = True
                                failure_reason = (
                                    err_detail
                                    or text_output.strip()
                                    or f"Agent stage '{stage_id}' failed (exit code {record.get('exit_code')})"
                                )
                            else:
                                output_spec = stage.get("output_file")
                                written_out_path: Optional[str] = None
                                if output_spec:
                                    written_out_path = self._resolve_output_path(str(output_spec), working_dir)
                                    extract_mode = str(stage.get("extract") or "raw").strip().lower()
                                    try:
                                        if not text_output.strip() and os.path.isfile(written_out_path) and extract_mode == "raw":
                                            pass
                                        else:
                                            payload = self._extract_payload(text_output, extract_mode)
                                            textio.write_text(written_out_path, payload, newline="\n")
                                    except (ValueError, OSError) as exc:
                                        stage_failed = True
                                        failure_reason = str(exc)

                                if not stage_failed and stage.get("expect_verdict"):
                                    ok_verdict, verdict_msg = self._check_verdict(text_output, written_out_path)
                                    if not ok_verdict:
                                        stage_failed = True
                                        failure_reason = verdict_msg

                                stage_entry["output_file"] = written_out_path
                                stage_entry["text"] = text_output

                # Post-stage deterministic validate command (runs on both run: and agent: stages)
                if not self.dry_run and not stage_failed and not needs_input and stage.get("validate"):
                    val_cmd = str(stage["validate"])
                    v_rc, v_out, v_err, v_to = self._run_shell_command(val_cmd, working_dir, stage_timeout)
                    stage_entry["validate_exit_code"] = v_rc
                    if v_to:
                        stage_failed = True
                        stage_timed_out = True
                        failure_reason = v_err or f"Validation timed out after {stage_timeout}s"
                    elif v_rc != 0:
                        stage_failed = True
                        failure_reason = (
                            f"Validation command failed (exit {v_rc}): "
                            f"{(v_err or v_out or '').strip()}"
                        ).strip()

                stage_dur_ms = (time.monotonic() - stage_t0) * 1000.0
                stage_entry["duration_ms"] = round(stage_dur_ms, 1)

                if needs_input:
                    stage_entry["status"] = "needs-input"
                    stage_entry["detail"] = failure_reason
                    stage_results.append(stage_entry)
                    cp_path = self._write_checkpoint(
                        paused_stage=stage_id,
                        paused_stage_index=idx,
                        reason=failure_reason,
                        stage_results=stage_results,
                        attempt_counts=attempt_counts,
                        retry_counts=retry_counts,
                        pending_feedback=pending_feedback,
                    )
                    self._emit_event(
                        "needs_input",
                        stage_id=stage_id,
                        attempt=attempt,
                        status="needs-input",
                        runtime=rt_name,
                        model=model_name,
                        effort=effort_name,
                        duration_ms=stage_dur_ms,
                        detail=failure_reason,
                    )
                    total_dur_ms = (time.monotonic() - run_start) * 1000.0
                    self._emit_event(
                        "run_finished",
                        status="needs-input",
                        duration_ms=total_dur_ms,
                        detail=failure_reason,
                    )
                    paused_res: Dict[str, Any] = {
                        "status": "needs-input",
                        "run_id": self.run_id,
                        "pipeline": self.pipeline_name,
                        "stage_id": stage_id,
                        "paused_stage": stage_id,
                        "paused_stage_index": idx,
                        "checkpoint_file": cp_path,
                        "reason": failure_reason,
                        "stages": stage_results,
                        "events": list(self.events),
                    }
                    if effective_from:
                        paused_res["resumed_from"] = effective_from
                        paused_res["skipped_stages"] = skipped_stages
                    return paused_res

                if stage_failed:
                    stage_entry["status"] = "timeout" if stage_timed_out else "failed"
                    stage_entry["error"] = failure_reason
                    stage_results.append(stage_entry)
                    self._emit_event(
                        "stage_finished",
                        stage_id=stage_id,
                        attempt=attempt,
                        status=stage_entry["status"],
                        runtime=rt_name,
                        model=model_name,
                        effort=effort_name,
                        duration_ms=stage_dur_ms,
                        detail=failure_reason,
                    )

                    on_fail_target = None if bypass_on_fail else stage.get("on_fail")
                    if on_fail_target:
                        retries_used = retry_counts.get(stage_id, 0) + 1
                        retry_counts[stage_id] = retries_used
                        raw_limit = stage.get("max_retries")
                        retry_limit = (
                            int(raw_limit)
                            if raw_limit is not None
                            else orchestration_profiles.DEFAULT_STAGE_MAX_RETRIES
                        )
                        if retries_used <= retry_limit:
                            target_id = str(on_fail_target).strip()
                            pending_feedback[target_id] = (
                                f"Failure in stage '{stage_id}' (attempt {attempt}): {failure_reason}"
                            )
                            self._emit_event(
                                "stage_retry",
                                stage_id=stage_id,
                                attempt=attempt,
                                status="retry",
                                runtime=rt_name,
                                model=model_name,
                                effort=effort_name,
                                detail=f"Routing to '{target_id}' (retry {retries_used}/{retry_limit}): {failure_reason}",
                            )
                            idx = id_to_index[target_id]
                            continue

                        failure_reason = (
                            f"Stage '{stage_id}' exceeded max_retries ({retry_limit}): {failure_reason}"
                        )

                    final_status = "timeout" if stage_timed_out and not on_fail_target else "failed"
                    self._write_checkpoint(
                        paused_stage=stage_id,
                        paused_stage_index=idx,
                        reason=failure_reason,
                        stage_results=stage_results,
                        attempt_counts=attempt_counts,
                        retry_counts=retry_counts,
                        pending_feedback=pending_feedback,
                        status="failed",
                    )
                    total_dur_ms = (time.monotonic() - run_start) * 1000.0
                    self._emit_event(
                        "run_finished",
                        status=final_status,
                        duration_ms=total_dur_ms,
                        detail=failure_reason,
                    )
                    failed_res: Dict[str, Any] = {
                        "status": final_status,
                        "run_id": self.run_id,
                        "pipeline": self.pipeline_name,
                        "failed_stage": stage_id,
                        "reason": failure_reason,
                        "stages": stage_results,
                        "events": list(self.events),
                    }
                    if effective_from:
                        failed_res["resumed_from"] = effective_from
                        failed_res["skipped_stages"] = skipped_stages
                    return failed_res

                stage_entry["status"] = "dry-run" if self.dry_run else "passed"
                stage_results.append(stage_entry)
                if not self.dry_run:
                    next_stage_id = str(stages[idx + 1]["id"]) if idx + 1 < len(stages) else ""
                    self._write_checkpoint(
                        paused_stage=next_stage_id,
                        paused_stage_index=idx + 1,
                        reason="",
                        stage_results=stage_results,
                        attempt_counts=attempt_counts,
                        retry_counts=retry_counts,
                        pending_feedback=pending_feedback,
                        status="running" if next_stage_id else "completed",
                    )
                self._emit_event(
                    "stage_finished",
                    stage_id=stage_id,
                    attempt=attempt,
                    status=stage_entry["status"],
                    runtime=rt_name,
                    model=model_name,
                    effort=effort_name,
                    duration_ms=stage_dur_ms,
                    detail="dry-run" if self.dry_run else "passed",
                )
                idx += 1

            final_status = "dry-run" if self.dry_run else "completed"
            total_dur_ms = (time.monotonic() - run_start) * 1000.0
            self._emit_event(
                "run_finished",
                status=final_status,
                duration_ms=total_dur_ms,
                detail=f"Pipeline '{self.pipeline_name}' finished with status '{final_status}'",
            )
            completed_res: Dict[str, Any] = {
                "status": final_status,
                "run_id": self.run_id,
                "pipeline": self.pipeline_name,
                "stages": stage_results,
                "events": list(self.events),
            }
            if effective_from:
                completed_res["resumed_from"] = effective_from
                completed_res["skipped_stages"] = skipped_stages
            return completed_res
        finally:
            if can_handle_signals:
                if old_sigint is not None:
                    signal.signal(signal.SIGINT, old_sigint)
                if hasattr(signal, "SIGTERM") and old_sigterm is not None:
                    signal.signal(signal.SIGTERM, old_sigterm)


def run_pipeline_orchestration(
    pipeline: Optional[Union[str, Dict[str, Any]]],
    repo_root: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    set_vars: Optional[Mapping[str, str]] = None,
    issue_slug: Optional[str] = None,
    dry_run: bool = False,
    events_file: Optional[str] = None,
    on_event: Optional[Callable[[Dict[str, Any]], None]] = None,
    runner_factory: Optional[Callable[..., BaseRunner]] = None,
    timeout: Optional[int] = None,
    checkpoint_file: Optional[str] = None,
    from_stage: Optional[str] = None,
    resume: bool = False,
    run_id: Optional[str] = None,
    transport: Optional[str] = None,
) -> Dict[str, Any]:
    """Convenience helper to validate and execute a declarative stages: pipeline."""
    orch = PipelineOrchestrator(
        pipeline=pipeline,
        repo_root=repo_root,
        overrides=overrides,
        set_vars=set_vars,
        issue_slug=issue_slug,
        dry_run=dry_run,
        events_file=events_file,
        on_event=on_event,
        runner_factory=runner_factory,
        timeout=timeout,
        checkpoint_file=checkpoint_file,
        from_stage=from_stage,
        resume=resume,
        run_id=run_id,
        transport=transport,
    )
    return orch.run()


def run_orchestration(
    repo_root: Optional[str] = None,
    slug: Optional[str] = None,
    overrides: Optional[Dict[str, Any]] = None,
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout: Optional[int] = None,
    dry_run: bool = False,
    force: bool = False,
    skip_scout: bool = False,
    skip_architect: bool = False,
    runner_factory: Optional[Callable[..., BaseRunner]] = None,
    profile: Optional[str] = None,
    events_file: Optional[str] = None,
    resume: bool = False,
    run_id: Optional[str] = None,
    auto_approve_plan: bool = False,
    transport: Optional[str] = None,
) -> Dict[str, Any]:
    """Convenience function to configure and execute orchestration."""
    role_cfg = load_role_config(repo_root, overrides=overrides, profile=profile)
    orch = CrossRuntimeOrchestrator(
        repo_root=repo_root,
        slug=slug,
        role_config=role_cfg,
        max_retries=max_retries,
        timeout=timeout,
        dry_run=dry_run,
        force=force,
        runner_factory=runner_factory,
        profile=profile,
        events_file=events_file,
        resume=resume,
        run_id=run_id,
        auto_approve_plan=auto_approve_plan,
        transport=transport,
    )
    return orch.orchestrate(skip_scout=skip_scout, skip_architect=skip_architect)


__all__ = [
    "CrossRuntimeOrchestrator",
    "DEFAULT_MAX_RETRIES",
    "DEFAULT_ROLES",
    "DEFAULT_TIMEOUT",
    "EXIT_NEEDS_INPUT",
    "PipelineOrchestrator",
    "SUPPORTED_ROLES",
    "extract_steps_from_plan",
    "load_role_config",
    "resolve_orchestrator_issue",
    "run_orchestration",
    "run_pipeline_orchestration",
]
