#!/usr/bin/env python3
"""
alongkit.hooks.adapters.pi - Pi Coding Agent lifecycle hook adapter.

Normalizes Pi's built-in tools (`bash`, `read`, `write`, `edit`, plus search/list
aliases) and extension bridge events (`tool_call`, `tool_result`, `agent_end`,
`before_agent_start`) into canonical `HookEvent` instances.
"""

from __future__ import annotations

import json
from typing import Any, Dict, Tuple

from . import normalize
from .base import BaseAdapter
from ..models import GateResult, HookEvent, HookEventType, STOP_BOUND_PREFIX

EVENT_TYPE_MAP: Dict[str, HookEventType] = {
    "PreToolUse": HookEventType.PRE_TOOL_USE,
    "pre_tool_use": HookEventType.PRE_TOOL_USE,
    "tool_call": HookEventType.PRE_TOOL_USE,
    "PostToolUse": HookEventType.POST_TOOL_USE,
    "post_tool_use": HookEventType.POST_TOOL_USE,
    "tool_result": HookEventType.POST_TOOL_USE,
    "Stop": HookEventType.STOP,
    "stop": HookEventType.STOP,
    "agent_end": HookEventType.STOP,
    "UserPromptSubmit": HookEventType.USER_PROMPT_SUBMIT,
    "user_prompt_submit": HookEventType.USER_PROMPT_SUBMIT,
    "before_agent_start": HookEventType.USER_PROMPT_SUBMIT,
}

TOOL_NAME_MAP: Dict[str, str] = {
    # Pi built-in tools
    "bash": "bash",
    "read": "read_file",
    "write": "write_to_file",
    "edit": "replace_file_content",
    # Optional Pi read/search tools
    "grep": "grep_search",
    "find": "find_by_name",
    "ls": "list_dir",
    # Capitalized aliases
    "Bash": "bash",
    "Read": "read_file",
    "Write": "write_to_file",
    "Edit": "replace_file_content",
    # Canonical identity mappings
    "write_to_file": "write_to_file",
    "write_file": "write_file",
    "replace_file_content": "replace_file_content",
    "edit_file": "edit_file",
    "patch_file": "patch_file",
    "create_file": "create_file",
    "run_command": "run_command",
    "execute_command": "execute_command",
    "shell": "shell",
    "read_file": "read_file",
    "view_file": "view_file",
    "view_image": "view_image",
    "list_dir": "list_dir",
    "list_directory": "list_directory",
    "grep_search": "grep_search",
    "find_by_name": "find_by_name",
    "find_files": "find_files",
    "file_search": "file_search",
    "delete_file": "delete_file",
    "remove_file": "remove_file",
    "unlink": "unlink",
    "delete": "delete",
    "file_delete": "file_delete",
    "remove": "remove",
    "invoke_subagent": "invoke_subagent",
    "spawn_subagent": "spawn_subagent",
    "Task": "Task",
    "send_message": "send_message",
    "manage_task": "manage_task",
}


class PiAdapter(BaseAdapter):
    """Adapter for Pi Coding Agent TypeScript extension bridge hooks."""

    runtime_name: str = "pi"

    def parse(self, raw_input: str, event_type: HookEventType = HookEventType.PRE_TOOL_USE) -> HookEvent:
        """Parse Pi hook payload and normalize tool names and argument keys."""
        payload: Dict[str, Any] = {}
        clean_text = (raw_input or "").lstrip("\ufeff").strip()
        if clean_text:
            try:
                loaded = json.loads(clean_text)
                if isinstance(loaded, dict):
                    payload = loaded
            except (json.JSONDecodeError, ValueError):
                return HookEvent(
                    event_type=event_type,
                    tool_name="bash",
                    tool_args={"CommandLine": clean_text, "command": clean_text},
                    workspace_root="",
                    runtime=self.runtime_name,
                    raw_payload={"raw_text": clean_text},
                )

        raw_event = (
            payload.get("hook_event_name")
            or payload.get("event_type")
            or payload.get("event")
            or payload.get("hook")
        )
        effective_event_type = event_type
        if raw_event:
            raw_ev_str = str(raw_event).strip()
            if raw_ev_str in EVENT_TYPE_MAP:
                effective_event_type = EVENT_TYPE_MAP[raw_ev_str]
            else:
                for key, mapped_ev in EVENT_TYPE_MAP.items():
                    if key.lower() == raw_ev_str.lower():
                        effective_event_type = mapped_ev
                        break

        raw_tool_name = str(
            payload.get("tool_name")
            or payload.get("toolName")
            or payload.get("tool")
            or payload.get("name")
            or ""
        ).strip()
        tool_name = TOOL_NAME_MAP.get(raw_tool_name, raw_tool_name)

        raw_args = None
        for key in ("tool_input", "input", "tool_args", "args", "arguments", "parameters"):
            if key in payload and payload[key] is not None:
                raw_args = payload[key]
                break

        tool_args: Dict[str, Any] = {}
        if isinstance(raw_args, dict):
            tool_args = dict(raw_args)
        elif isinstance(raw_args, str):
            try:
                parsed_args = json.loads(raw_args)
                tool_args = parsed_args if isinstance(parsed_args, dict) else {"raw_input": raw_args}
            except (json.JSONDecodeError, ValueError):
                tool_args = {"raw_input": raw_args}

        if tool_name in ("bash", "run_command", "execute_command", "shell"):
            cmd = (
                tool_args.get("CommandLine")
                or tool_args.get("command")
                or tool_args.get("cmd")
                or ""
            )
            if cmd:
                tool_args.setdefault("CommandLine", str(cmd))
                tool_args.setdefault("command", str(cmd))

        if tool_name in (
            "write_to_file",
            "write_file",
            "replace_file_content",
            "edit_file",
            "patch_file",
            "create_file",
            "read_file",
            "view_file",
            "delete_file",
            "remove_file",
            "grep_search",
            "find_by_name",
            "list_dir",
        ):
            target = (
                tool_args.get("TargetFile")
                or tool_args.get("target_file")
                or tool_args.get("file_path")
                or tool_args.get("FilePath")
                or tool_args.get("Path")
                or tool_args.get("path")
                or ""
            )
            if target:
                tool_args.setdefault("TargetFile", str(target))
                tool_args.setdefault("file_path", str(target))

        if tool_name in ("write_to_file", "write_file", "create_file"):
            for key in ("CodeContent", "content", "Content"):
                if key in tool_args and tool_args[key] is not None:
                    tool_args.setdefault("CodeContent", str(tool_args[key]))
                    tool_args.setdefault("content", str(tool_args[key]))
                    break

        if tool_name in ("replace_file_content", "edit_file", "patch_file"):
            normalize.apply_multi_edit_content(tool_args)
            for key in ("ReplacementContent", "newText", "new_text", "new_string", "newString", "replacement", "content"):
                if key in tool_args and tool_args[key] is not None:
                    tool_args.setdefault("ReplacementContent", str(tool_args[key]))
                    tool_args.setdefault("content", str(tool_args[key]))
                    break
            for key in ("oldText", "old_text", "old_string", "oldString", "OldString"):
                if key in tool_args and tool_args[key] is not None:
                    tool_args.setdefault("OldString", str(tool_args[key]))
                    break

        workspace_root, workspace_roots = normalize.extract_workspace_roots(payload)
        session_id = (
            payload.get("session_id")
            or payload.get("sessionId")
            or payload.get("conversation_id")
        )
        conversation_id = str(session_id) if session_id else None

        return HookEvent(
            event_type=effective_event_type,
            tool_name=tool_name,
            tool_args=tool_args,
            workspace_root=workspace_root,
            workspace_roots=workspace_roots,
            runtime=self.runtime_name,
            conversation_id=conversation_id,
            raw_payload=payload,
        )

    def format_response(self, result: GateResult) -> Tuple[int, str]:
        """Format GateResult into exit code 0 (allow) or 2 (deny) with stderr remediation."""
        if result.is_denied:
            return 2, result.reason or "Operation rejected by Along protocol gate."
        if result.notice and result.notice.startswith(STOP_BOUND_PREFIX):
            return 0, result.notice
        return 0, ""
