#!/usr/bin/env python3
"""
alongkit.permissions - Single source of truth for auto-mode permission rules.
[feat--along-command-permission-allowlist]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

from dataclasses import dataclass
import json
from typing import Sequence, Tuple


@dataclass(frozen=True)
class CommandRule:
    words: Tuple[str, ...]   # subcommand words after "along", e.g. ("plan", "draft")
    tier: str                # "allow" or "ask"
    reason: str              # one line, ASCII


RULES: Tuple[CommandRule, ...] = (
    CommandRule(
        ("issue",),
        "allow",
        "Issue entities in .along/ISSUES (create, update, show, find, sync, done, rename, supersede).",
    ),
    CommandRule(
        ("issue", "delete"),
        "ask",
        "Deleting an issue is the user's decision.",
    ),
    CommandRule(
        ("plan", "draft"),
        "allow",
        "Writes plan_status: needs-approval for an issue plan.",
    ),
    CommandRule(
        ("plan", "status"),
        "allow",
        "Read-only plan and binding status.",
    ),
    CommandRule(
        ("plan", "revise"),
        "allow",
        "Appends a correction to an approved plan.",
    ),
    CommandRule(
        ("plan", "approve"),
        "ask",
        "Plan approval is the user's decision.",
    ),
    CommandRule(
        ("start",),
        "ask",
        "Binds this session to an issue; the user confirms.",
    ),
    CommandRule(
        ("wrap",),
        "allow",
        "Closes the bound issue: session log, HISTORY, projections, commit.",
    ),
    CommandRule(
        ("history",),
        "allow",
        "Appends or updates a .along/HISTORY.md line.",
    ),
    CommandRule(
        ("commit",),
        "allow",
        "Issue-bound commit through the typography and lint gates (no push).",
    ),
    CommandRule(
        ("lint",),
        "allow",
        "Commit-time checks on demand; read-only.",
    ),
)

PUSH_ASK_PATTERNS: Tuple[str, ...] = (
    "along commit *--push*",
    "along commit -p*",
    "along commit * -p",
    "along commit * -p *",
)
PUSH_ASK_REASON = "Pushing to a remote is the user's decision."
TIERS: Tuple[str, ...] = ("allow", "ask", "none")
VALID_TOOLS: Tuple[str, ...] = ("Bash", "PowerShell")


@dataclass(frozen=True)
class Classification:
    tier: str                    # "allow" | "ask" | "none"
    patterns: Tuple[str, ...]    # e.g. ("along issue", "along issue *"), empty for "none"
    reason: str


def rule_patterns(rule: CommandRule) -> Tuple[str, str]:
    """Return bare and argument-taking patterns for a command rule."""
    base = "along " + " ".join(rule.words)
    return (base, base + " *")


def _validate_tool(tool: str) -> str:
    if tool not in VALID_TOOLS:
        raise ValueError("tool must be Bash or PowerShell")
    return tool


def tool_wrap(pattern: str, tool: str = "Bash") -> str:
    """Wrap a raw command pattern with a Claude Code tool prefix."""
    return f"{_validate_tool(tool)}({pattern})"


def classify(words: Sequence[str]) -> Classification:
    """Classify an along command word sequence into allow, ask, or none."""
    tokens = [str(w).lower() for w in words]
    if tokens and tokens[0] == "along":
        tokens = tokens[1:]
    if not tokens:
        return Classification("none", (), "Not pre-approved; the runtime asks as usual.")

    if tokens[0] == "commit" and any(
        w in ("--push", "-p") or w.startswith("--push=") for w in tokens[1:]
    ):
        return Classification("ask", PUSH_ASK_PATTERNS, PUSH_ASK_REASON)

    best: CommandRule | None = None
    for rule in RULES:
        rlen = len(rule.words)
        if tuple(tokens[:rlen]) == rule.words:
            if best is None or rlen > len(best.words):
                best = rule

    if best is not None:
        return Classification(best.tier, rule_patterns(best), best.reason)

    return Classification("none", (), "Not pre-approved; the runtime asks as usual.")


def render_claude_settings(tool: str = "Bash") -> str:
    """Render Claude Code permissions JSON snippet for the given tool."""
    _validate_tool(tool)
    allow_patterns = [
        tool_wrap(pattern, tool)
        for rule in RULES
        if rule.tier == "allow"
        for pattern in rule_patterns(rule)
    ]
    ask_patterns = [
        tool_wrap(pattern, tool)
        for rule in RULES
        if rule.tier == "ask"
        for pattern in rule_patterns(rule)
    ]
    ask_patterns.extend(tool_wrap(pattern, tool) for pattern in PUSH_ASK_PATTERNS)

    payload = {
        "permissions": {
            "allow": allow_patterns,
            "ask": ask_patterns,
        }
    }
    return json.dumps(payload, indent=2) + "\n"


def render_table() -> str:
    """Render human-readable table of all permission rules."""
    lines = [
        f"{rule.tier:<6} {rule_patterns(rule)[1]:<28} {rule.reason}"
        for rule in RULES
    ]
    for pattern in PUSH_ASK_PATTERNS:
        lines.append(f"{'ask':<6} {pattern:<28} {PUSH_ASK_REASON}")
    return "\n".join(lines)
