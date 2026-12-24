#!/usr/bin/env python3
"""
alongkit.hooks.adapters.normalize - Fail-closed tool-name normalization shared by all adapters.

Every gate in `default_gates.yaml` lists the canonical tool names it applies to. A runtime
tool name that an adapter does not map would otherwise fall through unchanged, match no
gate, and be allowed: Claude Code `MultiEdit` bypassed every write gate that way. The engine
therefore passes each event through `fail_closed()` before evaluating gates:

- a known canonical name is kept as is;
- an unknown name that looks like a mutation (by name, or because its arguments carry a
  file path together with new content) is treated as `replace_file_content`, so write gates
  apply;
- anything else stays unknown and is reported as `unmapped_tool` in
  `.along/diagnostics/hooks_audit.jsonl`, so coverage gaps are visible instead of silent.

See [bug--claude-adapter-unmapped-tools].
"""

from __future__ import annotations

import os
import re
from dataclasses import replace
from typing import Any, Dict, FrozenSet, List, Optional, Tuple

from ...searchtools import (
    CONTENT_SEARCH_TOOLS,
    PATH_SEARCH_TOOLS,
    RAW_PATH_GLOB_SEARCH_TOOLS,
    SEARCH_TOOLS,
)
from ..models import HookEvent

#: Payload keys carrying a single workspace/working directory path.
WORKSPACE_SINGLE_KEYS: Tuple[str, ...] = (
    "cwd", "workspace_root", "workspaceRoot", "workdir",
)

#: Payload keys carrying a list of attached workspace/harness directories.
WORKSPACE_LIST_KEYS: Tuple[str, ...] = (
    "workspacePaths", "workspace_roots", "workspaceRoots",
    "workspace_dirs", "working_directories",
    "additional_directories", "additionalDirectories",
)


def extract_workspace_roots(
    payload: Dict[str, Any],
    tool_args: Optional[Dict[str, Any]] = None,
    *,
    prefer_list_primary: bool = False,
) -> Tuple[str, List[str]]:
    """Extract `(primary_workspace_root, deduplicated_workspace_roots)` from a hook payload.

    Preserves adapter precedence (`prefer_list_primary=True` for Antigravity where
    `workspacePaths[0]` is primary; `False` elsewhere where `cwd` is primary) while
    retaining every attached harness folder in order.
    """
    single_vals: List[str] = []
    for key in WORKSPACE_SINGLE_KEYS:
        val = payload.get(key)
        if isinstance(val, str) and val.strip():
            single_vals.append(val.strip())
    if tool_args:
        for key in WORKSPACE_SINGLE_KEYS:
            val = tool_args.get(key)
            if isinstance(val, str) and val.strip():
                single_vals.append(val.strip())

    list_vals: List[str] = []
    for key in WORKSPACE_LIST_KEYS:
        raw = payload.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                if isinstance(item, str) and item.strip():
                    list_vals.append(item.strip())
        elif isinstance(raw, str) and raw.strip():
            list_vals.append(raw.strip())

    ordered_raw = (list_vals + single_vals) if prefer_list_primary else (single_vals + list_vals)
    seen = set()
    roots: List[str] = []
    for item in ordered_raw:
        key = os.path.normcase(os.path.normpath(os.path.expanduser(item)))
        if key not in seen:
            seen.add(key)
            roots.append(item)
    primary = roots[0] if roots else ""
    return primary, roots

WRITE_TOOLS: Tuple[str, ...] = (
    "write_to_file", "write_file", "replace_file_content", "edit_file", "patch_file", "create_file",
)
SHELL_TOOLS: Tuple[str, ...] = ("run_command", "execute_command", "bash", "shell")
READ_TOOLS: Tuple[str, ...] = (
    "view_file", "read_file", "view_image", "list_dir", "list_directory", "read_url_content",
    "search_web", "manage_task", "schedule", "send_message", "ask_question", "call_mcp_tool",
    "list_resources", "read_resource",
)
DELETE_TOOLS: Tuple[str, ...] = (
    "delete_file", "remove_file", "unlink", "delete", "file_delete", "remove",
)
SUBAGENT_TOOLS: Tuple[str, ...] = (
    "invoke_subagent", "spawn_subagent", "Task",
)

#: Every canonical name some gate or safe-list refers to.
CANONICAL_TOOLS: FrozenSet[str] = frozenset(WRITE_TOOLS + SHELL_TOOLS + SEARCH_TOOLS + READ_TOOLS + DELETE_TOOLS + SUBAGENT_TOOLS)

#: Marker the engine reads to audit a tool no adapter maps.
UNMAPPED_MARKER = "_along_unmapped_tool"
#: Marker recording the original runtime name of a tool inferred to be a write.
INFERRED_MARKER = "_along_inferred_from"

_MUTATION_NAME = re.compile(
    r"(?i)(write|edit|patch|create|replace|insert|append|delete|remove|move|rename|notebook)"
)
_PATH_KEYS: Tuple[str, ...] = (
    "TargetFile", "target_file", "Path", "file_path", "path", "notebook_path", "FilePath", "filename",
)
_CONTENT_KEYS: Tuple[str, ...] = (
    "CodeContent", "Content", "content", "ReplacementContent", "Replacement", "replacement_content",
    "replacement", "new_string", "newString", "new_source", "new_content", "edits",
    "ReplacementChunks", "text", "patch", "diff",
)


def extract_multi_edit_text(chunks: Any) -> Optional[str]:
    """Extract combined replacement text from `edits` or Antigravity `ReplacementChunks`."""
    if not isinstance(chunks, list):
        return None
    parts: List[str] = []
    for item in chunks:
        if not isinstance(item, dict):
            continue
        for key in (
            "ReplacementContent", "replacement_content", "Replacement",
            "new_string", "newString", "replacement", "content",
        ):
            if key in item and item[key] is not None:
                parts.append(str(item[key]))
                break
    return "\n".join(parts)


def apply_multi_edit_content(tool_args: Dict[str, Any]) -> None:
    """Populate `ReplacementContent` and `content` from `edits` or `ReplacementChunks`."""
    for key in ("edits", "ReplacementChunks"):
        combined = extract_multi_edit_text(tool_args.get(key))
        if combined is not None:
            tool_args.setdefault("ReplacementContent", combined)
            tool_args.setdefault("content", combined)
            return


def is_canonical(tool_name: str) -> bool:
    return tool_name in CANONICAL_TOOLS


def may_change_state(event: HookEvent) -> bool:
    """True for a tool call that is not a known read or search.

    A write, a delete, a shell command, a subagent, and any tool no adapter maps: when the
    engine must not let anything change, what it cannot classify counts as a change.
    """
    name = event.tool_name or ""
    return bool(name) and name not in READ_TOOLS and name not in SEARCH_TOOLS


def looks_like_mutation(tool_name: str, tool_args: Dict[str, Any]) -> bool:
    """A name that says it writes, or arguments that carry a path plus new content."""
    if _MUTATION_NAME.search(tool_name or ""):
        return True
    has_path = any(tool_args.get(k) for k in _PATH_KEYS)
    has_content = any(k in tool_args for k in _CONTENT_KEYS)
    return has_path and has_content


def fail_closed(event: HookEvent) -> HookEvent:
    """Return an event whose tool name every applicable gate recognizes."""
    name = event.tool_name or ""
    if not name or is_canonical(name):
        return event
    args = dict(event.tool_args or {})
    if looks_like_mutation(name, args):
        args[INFERRED_MARKER] = name
        return replace(event, tool_name="replace_file_content", tool_args=args)
    args[UNMAPPED_MARKER] = name
    return replace(event, tool_args=args)
