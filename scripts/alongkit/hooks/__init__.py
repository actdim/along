#!/usr/bin/env python3
"""
alongkit.hooks - Programmatic runtime enforcement of Along protocols and rules.
"""

from __future__ import annotations

from .adapters import get_adapter
from .config import (
    GLOBAL_DEFAULT_HOOK_RUNTIMES,
    HookMode,
    HooksConfig,
    audit_codex_hook_format,
    audit_hook_command_paths,
    audit_installed_codex_hooks,
    audit_installed_hook_manifests,
    audit_manifest_coverage,
    extract_hook_script_path,
    get_antigravity_hook_manifest,
    get_claude_hook_manifest,
    get_codex_hook_manifest,
    get_cursor_hook_manifest,
    get_dsh_hook_manifest,
    get_hook_command,
    get_runtime_hook_narrowing,
    install_antigravity_hooks,
    install_claude_hooks,
    install_codex_hooks,
    install_cursor_hooks,
    install_dsh_hooks,
    install_global_default_hooks,
    install_pi_hooks,
    is_codex_project_trusted,
    load_config,
    purge_local_along_hooks,
    resolve_installed_hook_script,
    runtime_gate_tool_union,
)
from .engine import HookEngine, evaluate_event
from .gates import BaseGate, CliSafetyGate, ProjectionProtectionGate, TypographyGate
from .models import GateDecision, GateResult, HookEvent, HookEventType

__all__ = [
    "GLOBAL_DEFAULT_HOOK_RUNTIMES",
    "HookEventType",
    "GateDecision",
    "HookEvent",
    "GateResult",
    "HookMode",
    "HooksConfig",
    "load_config",
    "runtime_gate_tool_union",
    "audit_codex_hook_format",
    "audit_hook_command_paths",
    "audit_installed_codex_hooks",
    "audit_manifest_coverage",
    "audit_installed_hook_manifests",
    "is_codex_project_trusted",
    "extract_hook_script_path",
    "get_hook_command",
    "resolve_installed_hook_script",
    "get_runtime_hook_narrowing",
    "get_antigravity_hook_manifest",
    "install_antigravity_hooks",
    "get_claude_hook_manifest",
    "install_claude_hooks",
    "get_codex_hook_manifest",
    "install_codex_hooks",
    "get_cursor_hook_manifest",
    "install_cursor_hooks",
    "get_dsh_hook_manifest",
    "install_dsh_hooks",
    "install_global_default_hooks",
    "install_pi_hooks",
    "purge_local_along_hooks",
    "BaseGate",
    "TypographyGate",
    "ProjectionProtectionGate",
    "CliSafetyGate",
    "HookEngine",
    "evaluate_event",
    "get_adapter",
]

