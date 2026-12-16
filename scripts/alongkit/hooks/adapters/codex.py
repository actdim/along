#!/usr/bin/env python3
"""
alongkit.hooks.adapters.codex - OpenAI Codex hook protocol adapter.

Translates OpenAI Codex JSON stdin payloads to canonical HookEvent, and GateResult
to Codex structured JSON stdout responses (immune to Windows shell exit-code coercion).
"""

from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple

from .base import BaseAdapter
from . import normalize
from .. import patchparse
from ..models import GateDecision, GateResult, HookEvent, HookEventType


EVENT_TYPE_MAP: Dict[str, HookEventType] = {
    "PreToolUse": HookEventType.PRE_TOOL_USE,
    "pre_tool_use": HookEventType.PRE_TOOL_USE,
    "PostToolUse": HookEventType.POST_TOOL_USE,
    "post_tool_use": HookEventType.POST_TOOL_USE,
    "Stop": HookEventType.STOP,
    "stop": HookEventType.STOP,
    "UserPromptSubmit": HookEventType.USER_PROMPT_SUBMIT,
    "user_prompt_submit": HookEventType.USER_PROMPT_SUBMIT,
}

TOOL_NAME_MAP: Dict[str, str] = {
    "write_to_file": "write_to_file",
    "write_file": "write_to_file",
    "WriteFile": "write_to_file",
    "Write": "write_to_file",
    "create_file": "write_to_file",
    "CreateFile": "write_to_file",
    "replace_file_content": "replace_file_content",
    "edit_file": "replace_file_content",
    "EditFile": "replace_file_content",
    "Edit": "replace_file_content",
    "patch": "replace_file_content",
    "patch_file": "replace_file_content",
    "apply_patch": "replace_file_content",
    "functions.apply_patch": "replace_file_content",
    "run_command": "run_command",
    "execute_command": "execute_command",
    "shell": "run_command",
    "exec": "run_command",
    "execute": "run_command",
    "bash": "run_command",
    "Bash": "run_command",
    "powershell": "run_command",
    "PowerShell": "run_command",
    "cmd": "run_command",
    "view_file": "view_file",
    "read_file": "read_file",
    "ReadFile": "read_file",
    "Read": "view_file",
    "view_image": "view_image",
    "ViewImage": "view_image",
    "list_dir": "list_dir",
    "ListDir": "list_dir",
    "list_directory": "list_directory",
    "ListDirectory": "list_directory",
    "LS": "list_dir",
    "grep_search": "grep_search",
    "GrepSearch": "grep_search",
    "grep": "grep_search",
    "Grep": "grep_search",
    "find_by_name": "find_by_name",
    "find_files": "find_files",
    "FindFiles": "find_files",
    "file_search": "file_search",
    "FileSearch": "file_search",
    "Glob": "find_by_name",
    "delete_file": "delete_file",
    "DeleteFile": "delete_file",
    "remove_file": "remove_file",
    "RemoveFile": "remove_file",
    "unlink": "unlink",
    "Unlink": "unlink",
    "delete": "delete",
    "Delete": "delete",
    "file_delete": "file_delete",
    "FileDelete": "file_delete",
    "remove": "remove",
    "Remove": "remove",
    "invoke_subagent": "invoke_subagent",
    "spawn_subagent": "spawn_subagent",
    "Task": "Task",
    "Agent": "manage_task",
    "send_message": "send_message",
    "SendMessage": "send_message",
    "manage_task": "manage_task",
    "TodoWrite": "manage_task",
}


class CodexAdapter(BaseAdapter):
    """Adapter for OpenAI Codex CLI and headless hook protocol."""

    runtime_name: str = "codex"

    def __init__(self) -> None:
        self._event_type: Optional[HookEventType] = None
        self._stop_hook_active: bool = False

    def parse(self, raw_input: str, event_type: HookEventType = HookEventType.PRE_TOOL_USE) -> HookEvent:
        payload: Dict[str, Any] = {}
        if raw_input and raw_input.strip():
            clean_text = raw_input.lstrip("\ufeff").strip()
            try:
                parsed = json.loads(clean_text)
                if isinstance(parsed, dict):
                    payload = parsed
            except json.JSONDecodeError:
                pass

        # Resolve event type from payload hook_event_name or event_type if present
        raw_event_name = (
            payload.get("hook_event_name")
            or payload.get("event_type")
            or payload.get("event")
            or payload.get("type")
        )
        effective_event_type = event_type
        if raw_event_name:
            raw_event_str = str(raw_event_name)
            if raw_event_str in EVENT_TYPE_MAP:
                effective_event_type = EVENT_TYPE_MAP[raw_event_str]
            else:
                try:
                    effective_event_type = HookEventType(raw_event_str)
                except ValueError:
                    effective_event_type = event_type

        # Map tool name
        raw_tool_name = str(
            payload.get("tool_name")
            or payload.get("tool")
            or payload.get("name")
            or ""
        )
        tool_call = payload.get("tool_call") or payload.get("toolCall")
        if not raw_tool_name and isinstance(tool_call, dict):
            raw_tool_name = str(tool_call.get("name") or tool_call.get("tool") or "")

        tool_name = TOOL_NAME_MAP.get(raw_tool_name, raw_tool_name)

        # Handle payload parameters from tool_input, parameters, arguments, or args
        raw_params = None
        for key in ("tool_input", "parameters", "arguments", "args"):
            if key in payload and payload[key] is not None:
                raw_params = payload[key]
                break

        if raw_params is None and isinstance(tool_call, dict):
            for key in ("tool_input", "parameters", "arguments", "args"):
                if key in tool_call and tool_call[key] is not None:
                    raw_params = tool_call[key]
                    break

        tool_args: Dict[str, Any] = {}
        is_patch_tool = raw_tool_name in ("apply_patch", "functions.apply_patch", "patch", "patch_file")
        if isinstance(raw_params, str) and raw_params.strip():
            try:
                parsed_params = json.loads(raw_params)
                if isinstance(parsed_params, dict):
                    tool_args = dict(parsed_params)
                elif is_patch_tool or patchparse.looks_like_patch(raw_params):
                    tool_args = {"patch": raw_params}
            except json.JSONDecodeError:
                if is_patch_tool or patchparse.looks_like_patch(raw_params):
                    tool_args = {"patch": raw_params}
        elif isinstance(raw_params, dict):
            tool_args = dict(raw_params)

        # Fallback if arguments were passed directly in root payload
        if not tool_args and isinstance(payload, dict):
            for k in (
                "TargetFile", "target_file", "Path", "file_path", "path", "filePath", "FilePath",
                "AbsolutePath", "DirectoryPath", "SearchPath", "SearchDirectory", "Directory",
                "filename", "CodeContent", "Content", "content", "text", "code", "file_text",
                "ReplacementContent", "Replacement", "new_string", "replacement", "new_content",
                "patch", "input", "diff", "changes", "edits", "ReplacementChunks", "command", "cmd", "script",
            ):
                if k in payload:
                    tool_args = dict(payload)
                    break

        # Parse V4A / unified patch payloads and shell apply_patch invocations
        patch_ops = []
        if tool_name in normalize.SHELL_TOOLS:
            for key in ("CommandLine", "command", "cmd", "script"):
                raw_cmd = tool_args.get(key)
                if isinstance(raw_cmd, str) and raw_cmd.strip():
                    patch_ops = patchparse.parse_shell_apply_patch(raw_cmd)
                    if patch_ops:
                        break
        elif is_patch_tool or any(k in tool_args for k in ("patch", "input", "diff", "changes")):
            for key in ("patch", "input", "diff", "command", "cmd"):
                raw_patch = tool_args.get(key)
                if isinstance(raw_patch, str) and raw_patch.strip():
                    patch_ops = patchparse.parse_patch_operations(raw_patch)
                    if patch_ops:
                        break
            if not patch_ops and "changes" in tool_args:
                patch_ops = patchparse.parse_structured_changes(tool_args.get("changes"))

        if patch_ops:
            target_files = []
            seen_targets = set()
            deleted_files = []
            seen_deleted = set()
            added_parts = []
            for pop in patch_ops:
                for cand in (pop.path, pop.move_to):
                    if cand and cand not in seen_targets:
                        seen_targets.add(cand)
                        target_files.append(cand)
                if pop.op == "delete" and pop.path and pop.path not in seen_deleted:
                    seen_deleted.add(pop.path)
                    deleted_files.append(pop.path)
                if pop.added_text:
                    added_parts.append(pop.added_text)
            if target_files:
                tool_args.setdefault("TargetFile", target_files[0])
                tool_args["TargetFiles"] = target_files
            if deleted_files:
                tool_args["DeletedFiles"] = deleted_files
            tool_args["PatchOps"] = [
                {"op": pop.op, "path": pop.path, "move_to": pop.move_to, "added_text": pop.added_text}
                for pop in patch_ops
            ]
            combined_added = "\n".join(added_parts)
            tool_args["ReplacementContent"] = combined_added
            if tool_name == "replace_file_content" or tool_name in normalize.SHELL_TOOLS:
                tool_args["content"] = combined_added
            else:
                tool_args.setdefault("content", combined_added)

        # Normalize arguments:
        # Path, file_path, path, filePath, AbsolutePath, ... -> TargetFile
        for key in (
            "Path", "file_path", "path", "filePath", "FilePath", "target_file",
            "AbsolutePath", "DirectoryPath", "filename",
        ):
            if key in tool_args and tool_args[key] is not None:
                tool_args.setdefault("TargetFile", tool_args[key])
                break

        # Content, content, text, code, file_text -> CodeContent (and content)
        for key in ("Content", "content", "text", "code", "file_text"):
            if key in tool_args and tool_args[key] is not None:
                tool_args.setdefault("CodeContent", tool_args[key])
                tool_args.setdefault("content", tool_args[key])
                break

        # edits / ReplacementChunks / Replacement / new_string / replacement -> ReplacementContent (and content)
        normalize.apply_multi_edit_content(tool_args)
        fallback_repl_keys = (
            ("Replacement", "new_string", "replacement", "new_content")
            if patch_ops
            else ("Replacement", "new_string", "replacement", "new_content", "patch")
        )
        for key in fallback_repl_keys:
            if key in tool_args and tool_args[key] is not None:
                tool_args.setdefault("ReplacementContent", tool_args[key])
                if tool_name == "replace_file_content":
                    tool_args["content"] = tool_args[key]
                else:
                    tool_args.setdefault("content", tool_args[key])
                break

        # command, cmd, script -> CommandLine
        for key in ("command", "cmd", "script"):
            if key in tool_args and tool_args[key] is not None:
                tool_args.setdefault("CommandLine", tool_args[key])
                break

        # cwd, workspace_root, workdir + workspace root lists
        workspace_root, workspace_roots = normalize.extract_workspace_roots(payload, tool_args)

        # session_id, conversation_id, id -> conversation_id
        conversation_id: Optional[str] = None
        for key in ("session_id", "conversation_id", "id"):
            val = payload.get(key) or tool_args.get(key)
            if val:
                conversation_id = str(val)
                break

        self._event_type = effective_event_type
        self._stop_hook_active = bool(payload.get("stop_hook_active"))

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
        """Format GateResult into Codex JSON stdout output (exit 0).

        On Windows, Codex wraps hook commands via `powershell.exe -Command`, which
        coerces exit code 2 to 1 (causing Codex to treat denials as hook errors and
        fail open). Emitting Codex's documented JSON schema on stdout with exit 0
        enforces blocks across both Unix and Windows shells.
        """
        if result.is_denied or result.decision in (GateDecision.ASK, GateDecision.FORCE_ASK):
            reason = (result.reason or "").strip() or "Operation rejected by Along protocol gate."
            ev = self._event_type
            if ev in (None, HookEventType.PRE_TOOL_USE):
                return 0, json.dumps({
                    "hookSpecificOutput": {
                        "hookEventName": "PreToolUse",
                        "permissionDecision": "deny",
                        "permissionDecisionReason": reason,
                    }
                })
            if ev == HookEventType.STOP:
                if self._stop_hook_active:
                    return 0, json.dumps({"systemMessage": f"[Along] Not enforced again this turn: {reason}"})
                return 0, json.dumps({"decision": "block", "reason": reason})
            if ev in (HookEventType.POST_TOOL_USE, HookEventType.USER_PROMPT_SUBMIT):
                return 0, json.dumps({"decision": "block", "reason": reason})
            return 2, reason

        if result.notice:
            ev = self._event_type
            if ev in (HookEventType.PRE_TOOL_USE, HookEventType.POST_TOOL_USE, HookEventType.USER_PROMPT_SUBMIT):
                return 0, json.dumps({
                    "systemMessage": result.notice,
                    "hookSpecificOutput": {
                        "hookEventName": ev.value,
                        "additionalContext": result.notice,
                    },
                })
            return 0, json.dumps({"systemMessage": result.notice})
        return 0, ""
