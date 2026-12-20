#!/usr/bin/env python3
"""
alongkit.gateway_actions - Callback codec, inline keyboards, /task parsing, and issue rendering.

Pure stdlib helpers shared by the runner daemon when handling Telegram gateway MVP interactions.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along daemon --help   (or: python scripts/along_exec.py daemon --help)"
    )

from dataclasses import dataclass
import re
import shlex
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple

from . import entities

CALLBACK_MAX_BYTES: int = 64
ACTION_ESC_APPROVE: str = "ea"
ACTION_ESC_REJECT: str = "er"
ACTION_QUESTION: str = "qa"
MAX_OPTION_BUTTONS: int = 8

TASK_TYPES: Tuple[str, ...] = ("feat", "bug", "debt", "task")
TASK_PRIORITIES: Tuple[str, ...] = ("high", "medium", "low")
TASK_USAGE: str = (
    'Usage: /task "<title>" [--type feat|bug|debt|task] '
    '[--priority high|medium|low] [--auto-approve-plan]   or   /task <slug>'
)

_ACTION_ARITY: Dict[str, int] = {
    ACTION_ESC_APPROVE: 1,
    ACTION_ESC_REJECT: 1,
    ACTION_QUESTION: 3,
}
_PART_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_SLUG_TOKEN_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
_SMART_QUOTES = ("\u201c", "\u201d", "\u201e", "\u00ab", "\u00bb")


def _validate_part(part: str) -> str:
    clean = str(part)
    if not _PART_RE.match(clean) or ".." in clean:
        raise ValueError(f"Invalid callback part '{part}'")
    return clean


def encode_callback(action: str, *parts: str) -> str:
    """Encode a compact Telegram callback_data string within the 64 UTF-8 byte limit."""
    clean_action = str(action)
    expected = _ACTION_ARITY.get(clean_action)
    if expected is None:
        raise ValueError(f"Unknown callback action '{action}'")
    if len(parts) != expected:
        raise ValueError(f"Action '{clean_action}' expects {expected} part(s), got {len(parts)}")
    clean_parts = tuple(_validate_part(p) for p in parts)
    if clean_action == ACTION_QUESTION and not clean_parts[2].isdigit():
        raise ValueError(f"Question option index must be digits, got '{clean_parts[2]}'")
    result = ":".join((clean_action,) + clean_parts)
    if len(result.encode("utf-8")) > CALLBACK_MAX_BYTES:
        raise ValueError(f"Callback data exceeds {CALLBACK_MAX_BYTES} bytes: '{result}'")
    return result


def decode_callback(data: str) -> Optional[Tuple[str, Tuple[str, ...]]]:
    """Decode and validate a Telegram callback_data string, returning None if invalid."""
    if not isinstance(data, str) or not data:
        return None
    if len(data.encode("utf-8")) > CALLBACK_MAX_BYTES:
        return None
    chunks = data.split(":")
    action = chunks[0]
    expected = _ACTION_ARITY.get(action)
    if expected is None or len(chunks) - 1 != expected:
        return None
    parts = tuple(chunks[1:])
    for part in parts:
        if not _PART_RE.match(part) or ".." in part:
            return None
    if action == ACTION_QUESTION and not parts[2].isdigit():
        return None
    return action, parts


def build_interaction_keyboard(
    run_id: str,
    interactions: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Build a Telegram inline_keyboard payload from pending escalations and open questions."""
    rows: List[List[Dict[str, str]]] = []

    escalations = interactions.get("escalations") if isinstance(interactions, Mapping) else None
    if isinstance(escalations, Sequence) and not isinstance(escalations, (str, bytes)):
        for req in escalations:
            if not isinstance(req, Mapping):
                continue
            req_id = str(req.get("req_id") or "")
            try:
                approve_cb = encode_callback(ACTION_ESC_APPROVE, req_id)
                reject_cb = encode_callback(ACTION_ESC_REJECT, req_id)
            except ValueError:
                continue
            rows.append([
                {"text": "Approve", "callback_data": approve_cb},
                {"text": "Reject", "callback_data": reject_cb},
            ])

    questions = interactions.get("questions") if isinstance(interactions, Mapping) else None
    if isinstance(questions, Sequence) and not isinstance(questions, (str, bytes)):
        for q in questions:
            if not isinstance(q, Mapping):
                continue
            qid = str(q.get("id") or "")
            opts = q.get("options")
            if not isinstance(opts, Sequence) or isinstance(opts, (str, bytes)):
                continue
            recommended = str(q.get("recommended") or "").strip()
            for index, opt in enumerate(opts[:MAX_OPTION_BUTTONS], start=1):
                try:
                    cb = encode_callback(ACTION_QUESTION, str(run_id), qid, str(index))
                except ValueError:
                    continue
                raw_label = str(opt).strip()
                label = raw_label[:40]
                if recommended and raw_label == recommended:
                    label = f"{label} *"
                rows.append([{"text": f"{qid}: {label}", "callback_data": cb}])

    if not rows:
        return None
    return {"inline_keyboard": rows}


@dataclass(frozen=True)
class TaskRequest:
    """Parsed arguments for `/task`."""

    title: Optional[str]
    slug: Optional[str]
    itype: str
    priority: str
    auto_approve_plan: bool


def parse_task_args(arg: Optional[str]) -> TaskRequest:
    """Parse `/task` arguments into either an existing issue slug or a new issue title request."""
    raw = str(arg or "").strip()
    if not raw:
        raise ValueError(TASK_USAGE)

    normalized = raw
    for ch in _SMART_QUOTES:
        normalized = normalized.replace(ch, '"')
    has_quote = '"' in normalized

    try:
        tokens = shlex.split(normalized)
    except ValueError:
        raise ValueError(TASK_USAGE) from None

    itype = "task"
    priority = "medium"
    auto_approve_plan = False
    positionals: List[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok == "--type":
            if i + 1 >= len(tokens) or tokens[i + 1] not in TASK_TYPES:
                raise ValueError(TASK_USAGE)
            itype = tokens[i + 1]
            i += 2
        elif tok == "--priority":
            if i + 1 >= len(tokens) or tokens[i + 1] not in TASK_PRIORITIES:
                raise ValueError(TASK_USAGE)
            priority = tokens[i + 1]
            i += 2
        elif tok == "--auto-approve-plan":
            auto_approve_plan = True
            i += 1
        elif tok.startswith("-"):
            raise ValueError(f"Unknown option '{tok}'. " + TASK_USAGE)
        else:
            positionals.append(tok)
            i += 1

    if not positionals:
        raise ValueError(TASK_USAGE)

    if len(positionals) == 1 and not has_quote and _SLUG_TOKEN_RE.match(positionals[0]):
        return TaskRequest(
            title=None,
            slug=positionals[0],
            itype=itype,
            priority=priority,
            auto_approve_plan=auto_approve_plan,
        )

    title = " ".join(" ".join(positionals).split())[:120].strip()
    if not title:
        raise ValueError(TASK_USAGE)
    return TaskRequest(
        title=title,
        slug=None,
        itype=itype,
        priority=priority,
        auto_approve_plan=auto_approve_plan,
    )


def derive_remote_slug(
    title: str,
    *,
    exists: Callable[[str], bool],
    today: str,
    token: str,
) -> str:
    """Derive a valid unique slug for a Telegram-created issue."""
    s = entities.slugify(title, max_words=5)
    if s != "untitled" and "-" not in s:
        s = f"{s}-task"
    if not entities.is_valid_slug(s) or s == "untitled" or exists(s):
        return f"remote-task-{today.replace('-', '')}-{token}"
    return s


def render_remote_issue(
    *,
    title: str,
    slug: str,
    itype: str,
    priority: str,
    requested_by: str,
    today: str,
    milestone: Optional[str],
    protocol_version: str,
) -> Tuple[str, str]:
    """Render a non-stub Along issue file for a `/task \"<title>\"` command."""
    rel_path = f".along/ISSUES/{itype}--{slug}.md"
    safe_req_by = str(requested_by).replace("\\", "\\\\").replace('"', '\\"')
    fm_lines = [
        "---",
        "protocol: along",
        f'protocol_version: "{protocol_version}"',
        f"slug: {slug}",
        f"type: {itype}",
        "status: in-progress",
        f"priority: {priority}",
        f"created: {today}",
        f"updated: {today}",
        "agent: telegram-remote",
        "source: telegram-remote",
        f'requested_by: "{safe_req_by}"',
        "tags: [telegram]",
    ]
    if milestone:
        fm_lines.append(f"milestone: {milestone}")
    fm_lines.extend([
        "blocked_by: []",
        "related: []",
        "---",
    ])
    body_lines = [
        "",
        f"# {title}",
        "",
        "## Problem",
        f"Requested from Telegram by operator {requested_by} on {today}: {title}",
        "",
        "## Requirements",
        f"- REQ-1: The change MUST do what the title asks: {title}.",
        "",
        "## Acceptance Criteria",
        f"- [ ] {title}",
        "- [ ] Automated tests passing",
        "",
    ]
    return rel_path, "\n".join(fm_lines + body_lines)


__all__ = [
    "ACTION_ESC_APPROVE",
    "ACTION_ESC_REJECT",
    "ACTION_QUESTION",
    "CALLBACK_MAX_BYTES",
    "MAX_OPTION_BUTTONS",
    "TASK_PRIORITIES",
    "TASK_TYPES",
    "TASK_USAGE",
    "TaskRequest",
    "build_interaction_keyboard",
    "decode_callback",
    "derive_remote_slug",
    "encode_callback",
    "parse_task_args",
    "render_remote_issue",
]
