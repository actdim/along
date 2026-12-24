#!/usr/bin/env python3
"""
alongkit.hooks.engine - Core execution pipeline for lifecycle gates.

Coordinates gate evaluation, respects shadow vs enforce modes, and logs telemetry.
"""

from __future__ import annotations

from dataclasses import replace
import os
import sys
from typing import List, Optional

from .. import enginefit, profiles, repo, session
from .config import HooksConfig, load_config, record_audit_entry
from .containment import is_autonomous as check_is_autonomous, touched_paths as containment_touched_paths
from .declarative import get_all_declarative_gates
from .gates import BaseGate, ProjectionProtectionGate
from .adapters import can_ask, normalize
from .models import GateDecision, GateResult, HookEvent, HookEventType, STOP_BOUND_PREFIX
from .predicates import (
    event_session_key,
    load_activity_trace,
    record_gate_denial,
    record_tool_activity,
    save_activity_trace,
)


#: Maximum consecutive denied Stops per session and turn before the engine lets the turn end.
STOP_RETRY_MAX: int = 2


#: Activity-trace key: this session was already told that the installed engine lags.
SESSION_NOTICE_FLAG: str = "engine_copy_notice"

#: Name under which the engine's own stop is audited. Not a catalogue gate.
ENGINE_STOP_NAME: str = "engine_fit"


#: Used only when the declarative catalogue cannot be loaded.
FALLBACK_GATES: List[BaseGate] = [
    ProjectionProtectionGate(),
]


def _is_procedural(gate: BaseGate) -> bool:
    """A catalogue entry with `denial: procedural`: its denials are the normal way to the
    plan and settle on a later approval. [feat--anti-silent-fallback-gate]"""
    options = getattr(getattr(gate, "defn", None), "options", None) or {}
    return str(options.get("denial") or "").strip().lower() == "procedural"


class HookEngine:
    """Orchestrates gate evaluation for an incoming HookEvent."""

    def __init__(
        self,
        gates: Optional[List[BaseGate]] = None,
        config: Optional[HooksConfig] = None,
        repo_root: Optional[str] = None,
    ):
        self.repo_root = repo_root
        self.config: HooksConfig = config if config is not None else load_config(repo_root)

        if gates is not None:
            self.gates: List[BaseGate] = gates
        else:
            decl_gates = get_all_declarative_gates(repo_root=repo_root)
            self.gates = list(decl_gates) if decl_gates else list(FALLBACK_GATES)

    def evaluate(self, event: HookEvent, repo_root: Optional[str] = None) -> GateResult:
        """Run all registered gates against the event."""
        explicit_root = repo_root or self.repo_root
        if explicit_root:
            effective_root = explicit_root
            if os.path.isdir(effective_root):
                enclosing = repo.find_hook_root(cwd=effective_root)
                if enclosing:
                    effective_root = enclosing
        else:
            touched = containment_touched_paths(event)
            target_path = touched[0][1] if touched else None
            effective_root = (
                repo.find_hook_root(
                    cwd=event.workspace_root or None,
                    workspace_roots=event.workspace_roots,
                    target_path=target_path,
                )
                or event.workspace_root
            )
        is_auto = (self.config.profile == profiles.PROFILE_AUTONOMOUS
                   or check_is_autonomous(event, repo_root=effective_root))

        # Fail closed on tool names no adapter maps: infer writes, audit the rest.
        # See [bug--claude-adapter-unmapped-tools].
        event = normalize.fail_closed(event)
        unmapped = event.tool_args.get(normalize.UNMAPPED_MARKER)
        if unmapped and event.event_type == HookEventType.PRE_TOOL_USE:
            record_audit_entry(
                effective_root,
                event,
                GateResult(
                    decision=GateDecision.ALLOW,
                    reason=f"unmapped_tool: '{unmapped}' is not mapped by the {event.runtime} adapter",
                    gate_name="unmapped_tool",
                ),
                "audit",
            )

        stopped = self._engine_stop(event, effective_root)
        if stopped is not None:
            return stopped

        has_embedded_patch = (
            event.event_type == HookEventType.PRE_TOOL_USE
            and event.tool_name in normalize.SHELL_TOOLS
            and bool(event.tool_args.get("TargetFiles") or event.tool_args.get("DeletedFiles"))
        )
        eval_events = [event, replace(event, tool_name="patch_file")] if has_embedded_patch else [event]

        for gate in self.gates:
            if not self.config.is_enabled(gate.name):
                continue
            # Propagate effective repo_root to declarative gates if needed
            if hasattr(gate, "repo_root") and getattr(gate, "repo_root") is None:
                setattr(gate, "repo_root", effective_root)

            for cur_event in eval_events:
                result = gate.evaluate(cur_event)
                if not result.is_allowed:
                    gate_mode = self.config.get_gate_mode(gate.name)
                    record_audit_entry(effective_root, event, result, gate_mode)

                    if self.config.is_enforcing(gate.name):
                        record_gate_denial(event, effective_root, result.gate_name or gate.name, result.reason,
                                           procedural=_is_procedural(gate))
                        bounded = self._stop_bound(event, effective_root, result)
                        if bounded:
                            return bounded
                        if result.decision in (GateDecision.ASK, GateDecision.FORCE_ASK):
                            if is_auto:
                                # Autonomous profile: no gate returns interactive ask.
                                # General ask decisions become deny with a clear actionable reason.
                                return GateResult(
                                    decision=GateDecision.DENY,
                                    reason=result.reason or "Operation rejected: interactive confirmation is disabled under autonomous profile.",
                                    gate_name=result.gate_name or gate.name,
                                    exit_code=2,
                                )
                            # Runtimes with a native ask keep it; the rest cannot prompt.
                            if not can_ask(event.runtime):
                                return GateResult(
                                    decision=GateDecision.DENY,
                                    reason=result.reason or "Operation rejected: plan approval required before code mutations.",
                                    gate_name=result.gate_name or gate.name,
                                    exit_code=2,
                                )
                        return result
                    else:
                        # Shadow mode: print warning to stderr and continue
                        sys.stderr.write(f"[ALONG HOOK: SHADOW] Would block execution ({result.decision.value}): {result.reason}\n")
                        sys.stderr.flush()
                        break

        # Track session activity (edits and test runs) only for what the gates let through:
        # a rejected write or test run is not the session's. [bug--hook-activation-and-gate-deadlock]
        notice = None
        if effective_root:
            notice = record_tool_activity(event, effective_root)
            notice = self._session_notice(event, effective_root) or notice

        return GateResult(decision=GateDecision.ALLOW, exit_code=0, notice=notice)

    def _engine_stop(self, event: HookEvent, root: Optional[str]) -> Optional[GateResult]:
        """The answer when this engine does not fit the repository, else None.

        A precondition of the whole pipeline, not a gate of the catalogue: it holds in every
        profile and mode, and its denial is not an unresolved gate denial (nothing the agent
        can do settles it; the user refreshes the engine or migrates the repository). The
        gates below are not run at all: they would read a layout this engine does not know.
        Reads stay allowed, a prompt is refused where the runtime can refuse one, and a turn
        may end. [debt--installed-engine-drift] REQ-4
        """
        verdict = enginefit.context_fit(root)
        if not verdict.stops:
            return None
        message = f"[Along] {verdict.message()}"
        if event.event_type == HookEventType.STOP:
            return GateResult(decision=GateDecision.ALLOW, exit_code=0,
                              gate_name=ENGINE_STOP_NAME, notice=message)
        blocks = (event.event_type == HookEventType.USER_PROMPT_SUBMIT
                  or (event.event_type == HookEventType.PRE_TOOL_USE
                      and normalize.may_change_state(event)))
        if not blocks:
            return GateResult(decision=GateDecision.ALLOW, exit_code=0)
        result = GateResult(decision=GateDecision.DENY, reason=message,
                            gate_name=ENGINE_STOP_NAME, exit_code=2)
        record_audit_entry(root, event, result, "enforce")
        return result

    def _session_notice(self, event: HookEvent, root: str) -> Optional[str]:
        """Once per session, on its first prompt: the installed engine lags behind its source.

        A statement to the agent, added to the prompt where the runtime can add context; the
        lifecycle commands refuse on their own, so a runtime that cannot is still stopped.
        [debt--installed-engine-drift] REQ-2
        """
        if event.event_type != HookEventType.USER_PROMPT_SUBMIT:
            return None
        key = event_session_key(event)
        trace = load_activity_trace(root, key)
        if trace.get(SESSION_NOTICE_FLAG):
            return None
        text = enginefit.session_notice(root)
        if not text:
            return None
        trace[SESSION_NOTICE_FLAG] = True
        save_activity_trace(root, trace, key)
        return text

    def _stop_bound(
        self,
        event: HookEvent,
        root: Optional[str],
        result: GateResult,
    ) -> Optional[GateResult]:
        """Allow the turn to end after STOP_RETRY_MAX consecutive denied Stops in one turn."""
        if event.event_type != HookEventType.STOP or not root:
            return None
        key = event_session_key(event)
        turn = session.last_user_prompt_at(root, key) or ""
        # Load after record_gate_denial so stop_denials saved there are preserved.
        trace = load_activity_trace(root, key)
        streak = trace.get("stop_streak")
        count = int(streak.get("count") or 0) + 1 if isinstance(streak, dict) and streak.get("turn") == turn else 1
        trace["stop_streak"] = {"turn": turn, "count": count}
        save_activity_trace(root, trace, key)
        if count > STOP_RETRY_MAX:
            allowed = GateResult(
                decision=GateDecision.ALLOW,
                exit_code=0,
                gate_name=result.gate_name,
                reason=result.reason,
                notice=f"{STOP_BOUND_PREFIX}: {result.reason}",
            )
            record_audit_entry(root, event, allowed, "stop-bound")
            return allowed
        return None


def evaluate_event(
    event: HookEvent,
    repo_root: Optional[str] = None,
    config: Optional[HooksConfig] = None,
) -> GateResult:
    """Convenience helper to evaluate an event against the default pipeline."""
    engine = HookEngine(repo_root=repo_root, config=config)
    return engine.evaluate(event, repo_root=repo_root)
