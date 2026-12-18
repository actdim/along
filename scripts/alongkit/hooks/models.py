#!/usr/bin/env python3
"""
alongkit.hooks.models - Canonical event and result data models for lifecycle hooks.

Abstracts runtime-specific payload schemas (Antigravity camelCase JSON, Claude Code,
Codex) into canonical HookEvent and GateResult data classes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


#: Prefix of the notice emitted when the engine stops enforcing consecutive Stop denials.
STOP_BOUND_PREFIX: str = "[Along] Not enforced again this turn"


class HookEventType(str, Enum):
    """Supported agent lifecycle events."""
    PRE_TOOL_USE = "PreToolUse"
    POST_TOOL_USE = "PostToolUse"
    PRE_INVOCATION = "PreInvocation"
    POST_INVOCATION = "PostInvocation"
    STOP = "Stop"
    #: The user sent a message; recorded so a CLI plan approval or a gate bypass can be
    #: checked against it. Never blocks. [bug--plan-approval-self-and-lost]
    USER_PROMPT_SUBMIT = "UserPromptSubmit"


class GateDecision(str, Enum):
    """Outcome decision of a hook gate evaluation."""
    ALLOW = "allow"
    DENY = "deny"
    ASK = "ask"
    FORCE_ASK = "force_ask"


@dataclass
class HookEvent:
    """Canonical representation of an agent lifecycle hook trigger."""
    event_type: HookEventType
    tool_name: str = ""
    tool_args: Dict[str, Any] = field(default_factory=dict)
    workspace_root: str = ""
    workspace_roots: List[str] = field(default_factory=list)
    runtime: str = "generic"
    step_idx: Optional[int] = None
    invocation_num: Optional[int] = None
    conversation_id: Optional[str] = None
    model_name: Optional[str] = None
    raw_payload: Dict[str, Any] = field(default_factory=dict)
    #: Session ledger record written for this event, projected onto telemetry afterwards
    #: (ADR-2026-10-05--session-event-ledger-feeds-telemetry).
    ledger_event: Optional[Dict[str, Any]] = None
    subagent_id: Optional[str] = None
    subagent_role: Optional[str] = None


@dataclass
class GateResult:
    """Decision and remediation information produced by a gate."""
    decision: GateDecision = GateDecision.ALLOW
    reason: Optional[str] = None
    gate_name: str = ""
    permission_overrides: List[str] = field(default_factory=list)
    overwrite: Optional[Dict[str, Any]] = None
    exit_code: int = 0
    notice: Optional[str] = None

    @property
    def is_allowed(self) -> bool:
        return self.decision == GateDecision.ALLOW

    @property
    def is_denied(self) -> bool:
        return self.decision == GateDecision.DENY
