#!/usr/bin/env python3
"""
alongkit.hooks.config - Configuration and audit logging for lifecycle hooks.

Supports dual-mode governance:
- 'enforce': Blocks execution on gate violations.
- 'shadow': Evaluates gates and logs violations to .along/diagnostics/hooks_audit.jsonl
  without blocking tool execution.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
import re
import shlex
import sys
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

from .. import attribution, repo, service_config, textio
from ..telemetry.redactor import Redactor
from .adapters.normalize import SHELL_TOOLS, WRITE_TOOLS
from .models import GateResult, HookEvent, HookEventType


class HookMode:
    ENFORCE = "enforce"
    SHADOW = "shadow"
    OFF = "off"


#: Baseline modes of gates whose catalogue profiles do not decide alone. Override per repo in
#: `.along/config.yaml` hooks.gates or with ALONG_HOOK_MODE.
DEFAULT_GATE_MODES: Dict[str, str] = {
    "projection_protection": HookMode.ENFORCE,
    "wrapped_work_uncommitted": HookMode.SHADOW,
}


#: State layer gates [feat--gate-strictness-profiles] REQ-2:
#: Anchoring and core integrity rules that MUST remain active ('block') in all profiles.
STATE_LAYER_GATES: Tuple[str, ...] = (
    "require_active_issue",
    "projection_protection",
    "test_before_stop",
)


def is_state_layer_gate(gate_name: str) -> bool:
    return gate_name in STATE_LAYER_GATES


SEVERITY_TO_MODE: Dict[str, str] = {
    "block": HookMode.ENFORCE,
    "warn": HookMode.SHADOW,
    "off": HookMode.OFF,
}


#: Gate tiers [feat--gate-friction-and-bypass-accountability] REQ-4:
#: - invariant: hard safety and state-integrity rules; always enforced, a repo config or
#:   ALONG_HOOK_MODE cannot shadow or disable them, and no bypass flag covers them;
#: - advisory: report only, always shadow;
#: - process (every other gate): enforced by default, shadowable per repo, and bypassable
#:   through `alongkit.bypass` with a reason the user accepted.
#: The catalogue (default_gates.yaml) carries the same `tier:` per gate; a test keeps them equal.
TIER_INVARIANT = "invariant"
TIER_PROCESS = "process"
TIER_ADVISORY = "advisory"
GATE_TIERS: Dict[str, str] = {
    "workspace_containment": TIER_INVARIANT,
    "no_tracked_secrets": TIER_INVARIANT,
    "projection_protection": TIER_INVARIANT,
    "rule_pack_protection": TIER_INVARIANT,
    "entity_deletion_protection": TIER_INVARIANT,
    "wrapped_work_uncommitted": TIER_ADVISORY,
    "projection_sync_before_stop": TIER_ADVISORY,
    "head_switch_drift": TIER_ADVISORY,
}


def gate_tier(gate_name: str) -> str:
    return GATE_TIERS.get(gate_name, TIER_PROCESS)


_DEFAULT_GATE_PROFILES_CACHE: Optional[Dict[str, Dict[str, str]]] = None


def get_default_gate_profiles() -> Dict[str, Dict[str, str]]:
    """Lazy load {gate_id: {strict: s, standard: s, light: s}} from default_gates.yaml."""
    global _DEFAULT_GATE_PROFILES_CACHE
    if _DEFAULT_GATE_PROFILES_CACHE is None:
        from .declarative import DEFAULT_GATES_FILE, load_gate_entries
        cache: Dict[str, Dict[str, str]] = {}
        for defn, _raw in load_gate_entries(DEFAULT_GATES_FILE):
            if defn.profiles:
                cache[defn.id] = dict(defn.profiles)
        _DEFAULT_GATE_PROFILES_CACHE = cache
    return _DEFAULT_GATE_PROFILES_CACHE


def load_gate_profiles_table(repo_root: Optional[str] = None) -> Dict[str, Dict[str, str]]:
    """Collect {gate_id: {strict: s, standard: s, light: s}} from default and repo YAML."""
    from .declarative import DEFAULT_GATES_FILE, load_gate_entries, merge_override
    table: Dict[str, Dict[str, str]] = {}
    defs_by_id = {}
    for defn, raw in load_gate_entries(DEFAULT_GATES_FILE):
        defs_by_id[defn.id] = defn
    if repo_root:
        repo_rules_dir = os.path.join(repo.state_dir(repo_root), "rules")
        repo_gates_file = os.path.join(repo_rules_dir, "gates.yaml")
        if os.path.isfile(repo_gates_file):
            for defn, raw in load_gate_entries(repo_gates_file):
                base = defs_by_id.get(defn.id)
                defs_by_id[defn.id] = merge_override(base, defn, raw) if base else defn
    for gid, defn in defs_by_id.items():
        if defn.profiles:
            table[gid] = dict(defn.profiles)
    return table


@dataclass
class HooksConfig:
    """Runtime configuration for hook execution."""
    mode: str = HookMode.ENFORCE
    gates: Dict[str, str] = field(default_factory=lambda: dict(DEFAULT_GATE_MODES))
    record_transcript: bool = False
    profile: Optional[str] = None
    gate_profiles: Dict[str, Dict[str, str]] = field(default_factory=dict)

    def get_gate_mode(self, gate_name: str) -> str:
        """Resolve mode for an individual gate; invariant tier and state layer win."""
        tier = gate_tier(gate_name)
        if tier == TIER_INVARIANT:
            return HookMode.ENFORCE
        if tier == TIER_ADVISORY:
            return HookMode.SHADOW

        # If global mode was explicitly set to shadow (e.g. ALONG_HOOK_MODE=shadow or test fixture)
        if self.mode == HookMode.SHADOW:
            return HookMode.SHADOW

        # Explicit per-gate override from repo config or test fixture
        # (excluding default gate modes that merely reflect baseline defaults)
        if gate_name in self.gates and gate_name not in DEFAULT_GATE_MODES:
            return self.gates[gate_name]

        # State layer gates always enforce across all profiles [REQ-2]
        if is_state_layer_gate(gate_name):
            if gate_name in self.gates and self.gates[gate_name] != DEFAULT_GATE_MODES.get(gate_name):
                return self.gates[gate_name]
            return HookMode.ENFORCE

        # Profile severity lookup
        profs = self.gate_profiles if self.gate_profiles else get_default_gate_profiles()
        gate_prof = profs.get(gate_name, {})
        active_prof = self.profile or "standard"
        if active_prof in gate_prof:
            sev = gate_prof[active_prof]
            return SEVERITY_TO_MODE.get(sev, HookMode.ENFORCE)
        elif active_prof == "autonomous":
            sev = gate_prof.get("standard", "block")
            return SEVERITY_TO_MODE.get(sev, HookMode.ENFORCE)

        if gate_name in self.gates:
            return self.gates[gate_name]
        return self.mode

    def overridden_gates(self) -> Dict[str, str]:
        """Gates a repo config or env set to shadow (process tier only)."""
        names = set(self.gates) | ({n for n in GATE_TIERS} if self.mode == HookMode.SHADOW else set())
        return {n: self.get_gate_mode(n) for n in sorted(names)
                if gate_tier(n) == TIER_PROCESS and self.get_gate_mode(n) == HookMode.SHADOW
                and DEFAULT_GATE_MODES.get(n) != HookMode.SHADOW}

    def is_enforcing(self, gate_name: str) -> bool:
        """True if the gate should actively block on violation."""
        return self.get_gate_mode(gate_name) == HookMode.ENFORCE

    def is_enabled(self, gate_name: str) -> bool:
        """True if gate is active (not off)."""
        return self.get_gate_mode(gate_name) != HookMode.OFF


def load_config(repo_root: Optional[str] = None) -> HooksConfig:
    """Load hooks configuration from repository or environment."""
    if not repo_root:
        repo_root = repo.find_repo_root()

    from .. import profiles
    active_profile = profiles.resolve_active_profile(repo_root)

    config = HooksConfig(profile=active_profile)
    config.gate_profiles = load_gate_profiles_table(repo_root)

    env_mode = os.environ.get("ALONG_HOOK_MODE", "").strip().lower()
    if env_mode in (HookMode.ENFORCE, HookMode.SHADOW):
        config.mode = env_mode
        for k in config.gates:
            config.gates[k] = env_mode

    if not repo_root:
        repo_root = repo.find_repo_root()

    if repo_root:
        from .. import repoconfig
        try:
            hooks_data = repoconfig.load_repo_config(repo_root).hooks
            if isinstance(hooks_data, dict):
                if "mode" in hooks_data and hooks_data["mode"] in (HookMode.ENFORCE, HookMode.SHADOW):
                    if not env_mode:
                        config.mode = hooks_data["mode"]
                if "gates" in hooks_data and isinstance(hooks_data["gates"], dict):
                    from .declarative import is_removed_gate
                    for gname, gmode in hooks_data["gates"].items():
                        if is_removed_gate(gname):
                            continue
                        if gmode in (HookMode.ENFORCE, HookMode.SHADOW):
                            config.gates[gname] = gmode
                if "record_transcript" in hooks_data:
                    config.record_transcript = bool(hooks_data["record_transcript"])
        except (OSError, ValueError):
            pass

    return config


_AUDIT_REDACTOR: Optional[Redactor] = None


def _get_audit_redactor() -> Redactor:
    global _AUDIT_REDACTOR
    if _AUDIT_REDACTOR is None:
        _AUDIT_REDACTOR = Redactor()
    return _AUDIT_REDACTOR


#: Longest audit `target` kept; a longer command is cut with "...".
AUDIT_TARGET_MAX = 200


def audit_target(event: HookEvent) -> Optional[str]:
    """The command or file path an event acts on, cut to AUDIT_TARGET_MAX (not yet redacted)."""
    args = event.tool_args or {}
    for key in ("CommandLine", "command", "cmd", "TargetFile", "target_file", "file_path", "FilePath",
                "Path", "path", "notebook_path"):
        value = args.get(key)
        if isinstance(value, str) and value.strip():
            text = " ".join(value.split())
            return text if len(text) <= AUDIT_TARGET_MAX else text[:AUDIT_TARGET_MAX - 3] + "..."
    return None


def record_audit_entry(
    repo_root: Optional[str],
    event: HookEvent,
    result: GateResult,
    mode: str,
) -> None:
    """Append a violation record to .along/diagnostics/hooks_audit.jsonl.

    `decision` is `warn` for a shadow-mode record (nothing was blocked); `target` is the
    redacted command or path the gate judged, so false positives can be measured.
    [debt--gate-simplification]
    """
    if not repo_root:
        repo_root = repo.find_repo_root()
    if not repo_root:
        return

    from .. import testenv
    if testenv.refuses_repo_write(repo_root):
        return

    try:
        diagnostics_dir = repo.ensure_diagnostics_dir(repo_root)
        audit_file = os.path.join(diagnostics_dir, "hooks_audit.jsonl")
        redactor = _get_audit_redactor()
        target = audit_target(event)
        decision = result.decision.value
        if mode == HookMode.SHADOW and decision != "allow":
            decision = "warn"
        entry = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "gate": redactor.sanitize_text(result.gate_name) if result.gate_name else result.gate_name,
            "decision": decision,
            "mode": mode,
            "runtime": redactor.sanitize_text(event.runtime) if event.runtime else event.runtime,
            "tool": redactor.sanitize_text(event.tool_name) if event.tool_name else event.tool_name,
            "reason": redactor.sanitize_text(result.reason) if result.reason else result.reason,
            "conversation_id": redactor.sanitize_text(event.conversation_id) if isinstance(event.conversation_id, str) else event.conversation_id,
            "step_idx": event.step_idx,
            # Appended last: earlier keys keep their order for existing readers.
            "target": redactor.sanitize_text(target) if target else None,
        }
        subagent = event.subagent_role or event.subagent_id
        if subagent:
            entry["subagent"] = redactor.sanitize_text(subagent)
        if event.subagent_id:
            entry["subagent_id"] = redactor.sanitize_text(event.subagent_id)
        if event.subagent_role:
            entry["subagent_role"] = redactor.sanitize_text(event.subagent_role)
        with open(audit_file, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry) + "\n")
    except OSError:
        pass


#: `along_hook.py` and the 8.3 names Windows gives it (`ALONG_~1.PY`, `AL5D17~1.PY`), which
#: older versions wrote into hook commands when the home folder has a space in its path.
_ALONG_HOOK_NAME_RE = re.compile(r"along_hook\.py|(?<=[/\\])(?:along_|al[0-9a-f]{4})~\d+\.py(?![\w.])",
                                 re.IGNORECASE)


def runs_along_hook(command: str) -> bool:
    """True when a hook command starts `along_hook.py`, by its own or by its 8.3 name."""
    match = _ALONG_HOOK_NAME_RE.search(command)
    # A short name can belong to another script; `--runtime` is what Along always passes.
    return bool(match) and ("~" not in match.group(0) or "--runtime" in command)


def _format_hook_script_path(script_path: str) -> str:
    """Format script path safely across operating systems.

    On Windows, wrapping paths in quotes inside cmd /c commands spawned by Go/Node
    causes quotes to be escaped as \\", which cmd.exe does not unescape, passing
    literal quotes into Python and triggering [Errno 22] Invalid argument.
    If whitespace is present on Windows, resolve the 8.3 short path. If no
    whitespace exists (or short path succeeds), omit quotes. The file keeps its long
    name: every check that looks for Along's hooks goes by it.

    On Windows the result always uses forward slashes: Claude Code runs hooks through
    Git Bash, which strips unquoted backslashes (`C:\\Users\\Admin` -> `C:UsersAdmin`),
    so Python cannot open the script and exits 2, which Claude Code reads as "block".
    Forward slashes are valid for bash, cmd.exe, and Python alike.
    """
    if sys.platform == "win32":
        if " " in script_path:
            try:
                import ctypes
                norm = os.path.normpath(script_path)
                buf = ctypes.create_unicode_buffer(500)
                if ctypes.windll.kernel32.GetShortPathNameW(norm, buf, 500) > 0:
                    folder, _, name = buf.value.replace("\\", "/").rpartition("/")
                    long_name = norm.replace("\\", "/").rpartition("/")[2]
                    return f"{folder}/{name if ' ' in long_name else long_name}"
            except (AttributeError, OSError, ValueError, RuntimeError):
                pass
            return '"' + script_path.replace("\\", "/") + '"'
        return script_path.replace("\\", "/")
    if " " in script_path:
        return f'"{script_path}"'
    return script_path


def resolve_installed_hook_script(
    repo_root: Optional[str] = None,
    is_global: bool = False,
) -> Optional[str]:
    """Resolve an existing `along_hook.py` script path for runtime hook commands.

    Global and local installs alike, in every repository (the Along source repository
    included), resolve the installed `along_hook.py`:
    `<ALONG_ENGINE_DIR>/bin/along_hook.py` (when set), then
    `<ALONG_HOME or ~/.along>/bin/along_hook.py`, then the engine this code runs from.
    A repository's own `scripts/along_hook.py` is never selected: hooks run the installed
    engine, not the tree's. [debt--installed-engine-drift]
    Returns None when no runnable script exists on disk.
    """
    engine_dir = (os.environ.get("ALONG_ENGINE_DIR") or "").strip()
    if engine_dir:
        engine_hook = os.path.abspath(os.path.join(engine_dir, "bin", "along_hook.py"))
        if os.path.isfile(engine_hook):
            return engine_hook

    global_dir = service_config.resolve_global_dir() or repo.global_along_dir()
    if global_dir:
        installed_hook = os.path.abspath(os.path.join(global_dir, "bin", "along_hook.py"))
        if os.path.isfile(installed_hook):
            return installed_hook

    resolved = repo.resolve_tool_script("along_hook.py")
    if resolved and os.path.isfile(resolved):
        return resolved
    return None


def _hook_python() -> str:
    """Return the hook interpreter command for the current OS platform."""
    return "python" if os.name == "nt" else "python3"


def get_hook_command(
    runtime: str,
    event: str,
    is_global: bool = False,
    repo_root: Optional[str] = None,
) -> str:
    """Generate command string for a runtime lifecycle hook."""
    script_path = resolve_installed_hook_script(repo_root=repo_root, is_global=is_global)
    if not script_path:
        raise FileNotFoundError(
            "Cannot locate installed along_hook.py script "
            "(checked ALONG_HOME/bin/along_hook.py and Along tool search paths)."
        )
    formatted_path = (
        script_path
        if script_path == "scripts/along_hook.py"
        else _format_hook_script_path(script_path)
    )
    return f"{_hook_python()} {formatted_path} --runtime {runtime} --event {event}"


#: Runtimes whose global hooks are installed/refreshed automatically by installers and
#: consumer `along init`. Cursor global hooks remain opt-in (`along hook install --runtime cursor --global`).
GLOBAL_DEFAULT_HOOK_RUNTIMES: Tuple[str, ...] = (
    "antigravity",
    "claude",
    "codex",
    "opencode",
    "dsh",
    "pi",
)


def install_global_default_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
) -> Tuple[bool, List[Tuple[str, str, str]]]:
    """Install or refresh global hooks for every non-opt-in runtime."""
    installers: Tuple[Tuple[str, Callable[..., Tuple[str, str]]], ...] = (
        ("antigravity", install_antigravity_hooks),
        ("claude", install_claude_hooks),
        ("codex", install_codex_hooks),
        ("opencode", install_opencode_hooks),
        ("dsh", install_dsh_hooks),
        ("pi", install_pi_hooks),
    )
    results: List[Tuple[str, str, str]] = []
    for rt, fn in installers:
        status, msg = fn(repo_root=repo_root, dry_run=dry_run, is_global=True)
        results.append((rt, status, msg))
    all_ok = all(status in ("installed", "present", "dry-run") for _, status, _ in results)
    return all_ok, results


_RUNTIME_TOOL_UNION_CACHE: Dict[Tuple[str, int, Optional[str]], Tuple[str, ...]] = {}

#: Claude Code capitalised tool spellings that never appear in DeepSeek Harness and are
#: explicitly excluded from DSH matchers (see tests/test_hooks_dsh.py).
_DSH_FORBIDDEN_CLAUDE_NAMES: FrozenSet[str] = frozenset((
    "Write", "Edit", "Bash", "Read", "Glob", "Grep",
))

#: Native tool-name aliases per runtime, merged with the catalogue runtime gate union when
#: generating PreToolUse / PostToolUse manifest matchers.
ANTIGRAVITY_PRE_TOOL_ALIASES: Tuple[str, ...] = (
    "write_to_file", "write_file", "replace_file_content", "edit_file",
    "multi_replace_file_content", "view_file", "read_file", "view_file_outline",
    "view_code_item", "list_dir", "find_by_name", "grep_search", "run_command",
)
ANTIGRAVITY_POST_TOOL_ALIASES: Tuple[str, ...] = (
    "write_to_file", "write_file", "replace_file_content", "edit_file",
    "multi_replace_file_content", "run_command",
)
CLAUDE_PRE_TOOL_ALIASES: Tuple[str, ...] = (
    "Write", "WriteFile", "write_file", "Edit", "EditFile", "edit_file",
    "MultiEdit", "NotebookEdit", "Bash", "bash", "PowerShell", "powershell",
    "Read", "Grep", "Glob", "LS", "Task", "Agent", "TodoWrite", "SendMessage",
)
CLAUDE_POST_TOOL_ALIASES: Tuple[str, ...] = (
    "Write", "WriteFile", "write_file", "Edit", "EditFile", "edit_file",
    "MultiEdit", "NotebookEdit", "ExitPlanMode", "Bash", "bash", "PowerShell", "powershell",
)
CODEX_PRE_TOOL_ALIASES: Tuple[str, ...] = (
    "write_file", "WriteFile", "Write", "create_file", "CreateFile",
    "edit_file", "EditFile", "Edit", "patch", "patch_file", "apply_patch",
    "functions\\.apply_patch", "mcp__.*",
    "shell", "exec", "execute", "bash", "Bash", "powershell", "PowerShell", "cmd",
    "read_file", "ReadFile", "Read", "view_image", "ViewImage",
    "list_dir", "ListDir", "list_directory", "ListDirectory", "LS",
    "grep_search", "GrepSearch", "grep", "Grep",
    "find_by_name", "find_files", "FindFiles", "file_search", "FileSearch", "Glob",
    "delete_file", "DeleteFile", "remove_file", "RemoveFile", "unlink", "Unlink",
    "delete", "Delete", "file_delete", "FileDelete", "remove", "Remove",
    "Task", "Agent", "TodoWrite", "SendMessage",
)
CODEX_POST_TOOL_ALIASES: Tuple[str, ...] = (
    "write_file", "WriteFile", "Write", "create_file", "CreateFile",
    "edit_file", "EditFile", "Edit", "patch", "patch_file", "apply_patch",
    "functions\\.apply_patch", "mcp__.*",
    "shell", "exec", "execute", "bash", "Bash", "powershell", "PowerShell", "cmd",
)
CURSOR_PRE_TOOL_ALIASES: Tuple[str, ...] = (
    "Shell", "Read", "Write", "Edit", "StrReplace", "str_replace",
    "MultiEdit", "NotebookEdit", "edit_notebook", "search_replace", "apply_patch",
    "Delete", "Grep", "GrepSearch", "ripgrep", "codebase_search",
    "Glob", "glob_file_search", "FileSearch",
    "LS", "ListDir", "ListDirectory",
    "Task", "Agent", "Subagent", "subagent", "TodoWrite", "SendMessage",
    "WebFetch", "WebSearch",
    "run_terminal_cmd", "RunTerminalCmd",
    "ReadFile", "ViewFile", "ViewImage", "read_image", "CreateFile",
    "FileDelete", "ExecuteCommand", "FindFiles",
    "write_file", "WriteFile", "edit_file", "EditFile",
    "delete_file", "DeleteFile", "remove_file", "RemoveFile", "unlink", "Unlink",
    "delete", "remove", "Remove",
    "bash", "Bash", "shell", "powershell", "PowerShell", "cmd", "run", "exec", "execute",
    "patch", "patch_file", "write", "edit",
)
CURSOR_POST_TOOL_ALIASES: Tuple[str, ...] = (
    "Shell", "Write", "Edit", "StrReplace", "str_replace",
    "MultiEdit", "NotebookEdit", "edit_notebook", "search_replace", "apply_patch",
    "write_file", "WriteFile", "CreateFile", "edit_file", "EditFile", "patch", "write", "edit",
    "run_terminal_cmd", "RunTerminalCmd", "ExecuteCommand",
    "powershell", "PowerShell", "cmd", "run", "exec", "execute",
)
DSH_PRE_TOOL_ALIASES: Tuple[str, ...] = (
    "read", "write", "edit", "glob", "grep", "pwsh", "bash", "read_image",
    "web_fetch", "web_search", "todo_write", "subagent", "subagent_fork",
    "send_message", "ask_user_question", "exit_plan_mode",
    "tool-pwsh", "tool_pwsh", "tool-bash", "tool_bash",
    "tool-fs", "tool_fs", "tool-fs/write", "tool-fs/edit", "tool-fs/create",
    "fs", "fs_write", "fs_edit", "tool-fs-search", "tool_fs_search", "fs_search",
    "tool-web", "tool_web", "tool-subagent", "tool_subagent",
    "PowerShell", "powershell", "WriteFile", "EditFile", "LS",
)
DSH_POST_TOOL_ALIASES: Tuple[str, ...] = (
    "write", "edit", "pwsh", "bash", "exit_plan_mode",
    "tool-pwsh", "tool_pwsh", "tool-bash", "tool_bash",
    "tool-fs", "tool_fs", "tool-fs/write", "tool-fs/edit", "tool-fs/create",
    "fs", "fs_write", "fs_edit", "PowerShell", "powershell", "WriteFile", "EditFile",
)

#: Explicit runtime narrowing records for runtimes whose native tool surface or hook
#: support cannot express the full canonical catalogue [bug--antigravity-manifest-matcher-unenforceable-invariants].
RUNTIME_HOOK_NARROWINGS: Dict[str, Dict[str, Any]] = {
    "cursor": {
        "unexpressible_tools": ("view_image", "send_message", "spawn_subagent"),
        "missing_capabilities": ("ask", "global_installer_hooks"),
        "notes": (
            "Cursor preToolUse has no dedicated native tool names for view_image, send_message, "
            "or spawn_subagent (and IDE editor-tab/@-mention reads bypass hooks); GenericCliAdapter "
            "cannot prompt ASK natively, and global installers do not register Cursor hooks by default."
        ),
    },
}


def get_runtime_hook_narrowing(runtime_name: str) -> Optional[Dict[str, Any]]:
    """Return explicit narrowing metadata for `runtime_name`, or None if full-coverage."""
    key = (runtime_name or "").strip().lower()
    entry = RUNTIME_HOOK_NARROWINGS.get(key)
    return dict(entry) if entry else None


def runtime_gate_tool_union(
    gates_file: Optional[str] = None,
    event_type: Optional[HookEventType] = None,
) -> Tuple[str, ...]:
    """Ordered union of `tools:` across every enabled `runtime`-enforced gate in the catalogue."""
    from . import declarative

    target = os.path.abspath(gates_file or declarative.DEFAULT_GATES_FILE)
    try:
        mtime_ns = os.stat(target).st_mtime_ns
    except OSError:
        mtime_ns = -1
    ev_key = event_type.value if event_type is not None else None
    cache_key = (target, mtime_ns, ev_key)
    cached = _RUNTIME_TOOL_UNION_CACHE.get(cache_key)
    if cached is not None:
        return cached

    ordered: List[str] = []
    seen = set()
    for defn in declarative.load_gate_definitions(target):
        if not defn.enabled or "runtime" not in defn.enforcement:
            continue
        if event_type is not None:
            if event_type != defn.event_type and event_type not in defn.extra_events:
                continue
        for tool in defn.tools:
            if tool and tool not in seen:
                seen.add(tool)
                ordered.append(tool)
    result = tuple(ordered)
    _RUNTIME_TOOL_UNION_CACHE[cache_key] = result
    return result


def _merge_matcher_tokens(
    *groups: Sequence[str],
    exclude: FrozenSet[str] = frozenset(),
) -> str:
    ordered: List[str] = []
    seen = set()
    for group in groups:
        for item in group:
            tok = str(item or "").strip()
            if tok and tok not in exclude and tok not in seen:
                seen.add(tok)
                ordered.append(tok)
    return "|".join(ordered)


def build_pre_tool_matcher(
    runtime_aliases: Sequence[str] = (),
    gates_file: Optional[str] = None,
    exclude: FrozenSet[str] = frozenset(),
) -> str:
    """Build a PreToolUse matcher covering `runtime_aliases` and all runtime gate tools."""
    gate_tools = runtime_gate_tool_union(gates_file=gates_file, event_type=HookEventType.PRE_TOOL_USE)
    return _merge_matcher_tokens(runtime_aliases, gate_tools, exclude=exclude)


def build_post_tool_matcher(
    runtime_aliases: Sequence[str] = (),
    gates_file: Optional[str] = None,
    exclude: FrozenSet[str] = frozenset(),
) -> str:
    """Build a PostToolUse matcher covering writes, shells, `runtime_aliases`, and PostToolUse gates."""
    post_gate_tools = runtime_gate_tool_union(gates_file=gates_file, event_type=HookEventType.POST_TOOL_USE)
    return _merge_matcher_tokens(runtime_aliases, WRITE_TOOLS, SHELL_TOOLS, post_gate_tools, exclude=exclude)


def _matcher_matches_tool(matcher: Optional[str], tool: str) -> bool:
    """True if a manifest `matcher` string admits `tool`."""
    if matcher is None:
        return True
    pat = str(matcher).strip()
    if not pat or pat in ("*", ".*"):
        return True
    tokens = {part.strip() for part in pat.split("|") if part.strip()}
    if tool in tokens:
        return True
    # Only fall back to regex fullmatch when a token uses regex syntax (e.g. `mcp__.*`),
    # never substring search so `"write"` cannot falsely claim `"write_to_file"`.
    if any(ch in pat for ch in (".", "*", "+", "?", "[", "]", "(", ")", "^", "$")):
        try:
            return re.fullmatch(pat, tool) is not None
        except re.error:
            return False
    return False


def _extract_pre_tool_matchers(runtime_name: str, manifest: Any) -> Tuple[bool, List[Optional[str]]]:
    """Return (has_along_hook, list_of_pre_tool_matchers) for a parsed manifest."""
    rt = (runtime_name or "").strip().lower()
    if rt == "opencode":
        if isinstance(manifest, str):
            has_before = bool(re.search(r'tool\.hook\(\s*["\']execute\.before["\']', manifest))
            return has_before, ["*"] if has_before else []
        if isinstance(manifest, dict):
            has_before = "tool.execute.before" not in (manifest.get("missing_hooks") or []) and bool(manifest.get("valid", True))
            return has_before, ["*"] if has_before else []
        return False, []

    if rt == "pi":
        if isinstance(manifest, str):
            has_tool_call = bool(re.search(r'pi\.on\(\s*["\']tool_call["\']', manifest))
            return has_tool_call, ["*"] if has_tool_call else []
        if isinstance(manifest, dict):
            has_tool_call = bool(manifest.get("valid", True)) and "tool_call" not in (manifest.get("missing_hooks") or [])
            return has_tool_call, ["*"] if has_tool_call else []
        return False, []

    if not isinstance(manifest, dict):
        return False, []

    entries: List[Any] = []
    if rt == "antigravity":
        gate_block = manifest.get("along-runtime-gates")
        if isinstance(gate_block, dict):
            entries = list(gate_block.get("PreToolUse") or [])
    elif rt == "claude":
        container = manifest.get("hooks") if isinstance(manifest.get("hooks"), dict) else manifest
        if isinstance(container, dict):
            entries = list(container.get("PreToolUse") or [])
    elif rt in ("codex", "dsh"):
        container = manifest.get("hooks") if isinstance(manifest.get("hooks"), dict) else manifest
        if isinstance(container, dict):
            entries = list(container.get("PreToolUse") or [])
    elif rt == "cursor":
        container = manifest.get("hooks") if isinstance(manifest.get("hooks"), dict) else manifest
        if isinstance(container, dict):
            entries = list(container.get("preToolUse") or container.get("PreToolUse") or [])

    matchers: List[Optional[str]] = []
    found = False
    for item in entries:
        if not isinstance(item, dict):
            continue
        if is_along_hook_entry(item, "PreToolUse") or rt == "antigravity":
            if rt == "antigravity" and not hook_entry_commands(item):
                continue
            found = True
            matchers.append(item.get("matcher"))
    return found, matchers


def audit_manifest_coverage(
    runtime_name: str,
    manifest: Any = None,
    gates_file: Optional[str] = None,
) -> Dict[str, Any]:
    """Compare `runtime_name`'s manifest matcher(s) against the catalogue runtime gate union."""
    rt = (runtime_name or "").strip().lower()
    if rt == "claude-code":
        rt = "claude"
    if manifest is None:
        if rt == "antigravity":
            manifest = get_antigravity_hook_manifest(gates_file=gates_file)
        elif rt == "claude":
            manifest = get_claude_hook_manifest(gates_file=gates_file)
        elif rt == "codex":
            manifest = get_codex_hook_manifest(gates_file=gates_file)
        elif rt == "cursor":
            manifest = get_cursor_hook_manifest(gates_file=gates_file)
        elif rt == "dsh":
            manifest = get_dsh_hook_manifest(gates_file=gates_file)
        elif rt == "opencode":
            src = os.path.join(os.path.dirname(__file__), "opencode_plugin.js")
            manifest = textio.read_text(src, strict=False) if os.path.isfile(src) else ""
        elif rt == "pi":
            src = os.path.join(os.path.dirname(__file__), "pi_extension.ts")
            manifest = textio.read_text(src, strict=False) if os.path.isfile(src) else ""

    required = runtime_gate_tool_union(gates_file=gates_file, event_type=HookEventType.PRE_TOOL_USE)
    has_hook, matchers = _extract_pre_tool_matchers(rt, manifest)
    if not has_hook:
        missing = list(required)
    else:
        missing = [
            tool for tool in required
            if not any(_matcher_matches_tool(m, tool) for m in matchers)
        ]

    # Also verify runtime-native aliases in the adapter map are matched for non-OpenCode manifests
    unmatched_aliases: List[str] = []
    if has_hook and rt in ("antigravity", "claude", "codex", "cursor", "dsh"):
        required_set = set(required)
        alias_source: Sequence[str] = ()
        if rt == "antigravity":
            alias_source = ANTIGRAVITY_PRE_TOOL_ALIASES
        elif rt == "claude":
            from .adapters.claude import TOOL_NAME_MAP as _CLAUDE_MAP
            alias_source = [k for k, v in _CLAUDE_MAP.items() if v in required_set]
        elif rt == "codex":
            from .adapters.codex import TOOL_NAME_MAP as _CODEX_MAP
            alias_source = [k for k, v in _CODEX_MAP.items() if v in required_set]
        elif rt == "cursor":
            alias_source = CURSOR_PRE_TOOL_ALIASES
        elif rt == "dsh":
            alias_source = DSH_PRE_TOOL_ALIASES
        for alias in alias_source:
            if not any(_matcher_matches_tool(m, alias) for m in matchers):
                unmatched_aliases.append(alias)

    narrowing = get_runtime_hook_narrowing(rt)
    explicit_missing_matcher = (rt == "cursor" and has_hook and any(m is None for m in matchers))
    result: Dict[str, Any] = {
        "runtime": rt,
        "has_hook": has_hook,
        "required_tools": list(required),
        "missing_tools": missing,
        "unmatched_aliases": unmatched_aliases,
        "explicit_missing_matcher": explicit_missing_matcher,
        "is_superset": has_hook and not missing and not unmatched_aliases and not explicit_missing_matcher,
        "narrowing": narrowing,
    }
    if rt == "codex":
        result["codex_format"] = audit_codex_hook_format(manifest)
    return result


def _extract_hook_script_token(command: str) -> Optional[str]:
    """Return the raw `along_hook.py` path token from a hook command string, or None."""
    if not command or not isinstance(command, str):
        return None
    try:
        tokens = shlex.split(command, posix=False)
    except ValueError:
        tokens = command.split()
    for raw_tok in tokens:
        tok = raw_tok.strip()
        if (tok.startswith('"') and tok.endswith('"')) or (tok.startswith("'") and tok.endswith("'")):
            tok = tok[1:-1]
        norm = tok.replace("\\", "/").lower()
        if norm == "along_hook.py" or norm.endswith("/along_hook.py"):
            return tok
        if "~" in norm and _ALONG_HOOK_NAME_RE.search(norm) and runs_along_hook(command):
            return tok
    if "along_hook.py" in command.lower():
        match = re.search(r"""(?:["']([^"']*along_hook\.py)["']|(\S*along_hook\.py))""", command, re.IGNORECASE)
        if match:
            return match.group(1) or match.group(2)
    return None


def extract_hook_script_path(command: str, base_dir: Optional[str] = None) -> Optional[str]:
    """Parse and resolve the `along_hook.py` script path referenced by `command`."""
    token = _extract_hook_script_token(command)
    if not token:
        return None
    expanded = os.path.expanduser(token)
    if os.path.isabs(expanded) or re.match(r"^[A-Za-z]:[/\\]", expanded):
        return os.path.normpath(expanded)
    if base_dir:
        return os.path.normpath(os.path.join(base_dir, expanded))
    return os.path.normpath(expanded)


def _iter_command_manifest_candidates(
    repo_root: Optional[str] = None,
    include_dsh_patch: bool = False,
) -> List[Tuple[str, str, bool, str]]:
    """Return (runtime, path, is_project, remediation) entries for installed manifests."""
    home = os.path.expanduser("~")
    candidates: List[Tuple[str, str, bool, str]] = [
        ("antigravity", os.path.join(home, ".gemini", "config", "hooks.json"), False, "along hook install --runtime antigravity --global"),
        ("claude", os.path.join(home, ".claude", "settings.json"), False, "along hook install --runtime claude --global"),
        ("codex", os.path.join(home, ".codex", "hooks.json"), False, "along hook install --runtime codex --global"),
        ("cursor", os.path.join(home, ".cursor", "hooks.json"), False, "along hook install --runtime cursor --global"),
    ]
    dsh_base = os.environ.get("DSH_HOME") or os.path.join(home, ".dsh")
    dsh_profiles = os.path.join(dsh_base, "profiles")
    if os.path.isdir(dsh_profiles):
        try:
            for entry in sorted(os.listdir(dsh_profiles)):
                cand = os.path.join(dsh_profiles, entry, DSH_HOOKS_FILE_NAME)
                if os.path.isfile(cand):
                    candidates.append(("dsh", cand, False, "along hook install --runtime dsh --global"))
                if include_dsh_patch:
                    patch_cand = os.path.join(dsh_profiles, entry, "cordis.patch.yml")
                    if os.path.isfile(patch_cand):
                        candidates.append(("dsh", patch_cand, False, "along hook install --runtime dsh --global"))
        except OSError:
            pass

    if repo_root:
        is_dev = repo.is_dev_repo(repo_root)
        for rt, rel in (
            ("antigravity", os.path.join(".agents", "hooks.json")),
            ("claude", os.path.join(".claude", "settings.json")),
            ("claude", os.path.join(".claude", "settings.local.json")),
            ("codex", os.path.join(".codex", "hooks.json")),
            ("cursor", os.path.join(".cursor", "hooks.json")),
            ("dsh", os.path.join(".dsh", DSH_HOOKS_FILE_NAME)),
        ):
            remediation = (
                f"along hook install --runtime {rt}"
                if is_dev
                else f"along update (or along init) to purge consumer project hooks, or along hook install --runtime {rt}"
            )
            candidates.append((rt, os.path.join(repo_root, rel), True, remediation))
        if include_dsh_patch:
            remediation = (
                "along hook install --runtime dsh"
                if is_dev
                else "along update (or along init) to purge consumer project hooks, or along hook install --runtime dsh"
            )
            candidates.append(("dsh", os.path.join(repo_root, ".dsh", "cordis.patch.yml"), True, remediation))
    return candidates


def _iter_manifest_event_commands(runtime_name: str, data: Any) -> List[Tuple[str, str]]:
    """Yield (event_name, command) pairs from a parsed hook manifest JSON payload."""
    if not isinstance(data, dict):
        return []
    events_map: Any = None
    if runtime_name == "antigravity":
        events_map = data.get("along-runtime-gates")
    elif runtime_name == "codex":
        events_map = data.get("hooks") if isinstance(data.get("hooks"), dict) else data
    else:
        events_map = data.get("hooks")
    if not isinstance(events_map, dict):
        return []

    pairs: List[Tuple[str, str]] = []
    for event_name, entries in events_map.items():
        if isinstance(entries, str):
            pairs.append((str(event_name), entries))
            continue
        if not isinstance(entries, list):
            continue
        for item in entries:
            for cmd in hook_entry_commands(item):
                pairs.append((str(event_name), cmd))
    return pairs


def audit_hook_command_paths(repo_root: Optional[str] = None) -> List[Dict[str, Any]]:
    """Audit installed project and global Along hook manifests for missing/invalid script paths."""
    candidates = _iter_command_manifest_candidates(repo_root=repo_root, include_dsh_patch=True)

    findings: List[Dict[str, Any]] = []
    seen_paths = set()
    for rt, path, is_project, remediation in candidates:
        norm = os.path.normcase(os.path.abspath(path))
        if norm in seen_paths or not os.path.isfile(path):
            continue
        seen_paths.add(norm)

        if path.endswith(".yml"):
            try:
                from .. import bootstrap
                ruamel = bootstrap.require("ruamel.yaml")
                yaml = ruamel.YAML()
                content = textio.read_text(path, strict=False)
                if not content.strip():
                    continue
                try:
                    loaded = yaml.load(content)
                except ruamel.yaml.YAMLError:
                    continue
            except (ImportError, OSError, ValueError):
                continue
            entries = loaded if isinstance(loaded, list) else ([loaded] if isinstance(loaded, dict) else [])
            for item in entries:
                if not (isinstance(item, dict) and item.get("id") == "along-hooks-bridge"):
                    continue
                cfg = item.get("config")
                cfg_path = cfg.get("configPath") if isinstance(cfg, dict) else None
                if not isinstance(cfg_path, str) or not cfg_path.strip():
                    findings.append({
                        "runtime": rt,
                        "scope": "project" if is_project else "global",
                        "manifest_path": path,
                        "event": "cordis.patch.yml",
                        "command": "configPath: <unset>",
                        "missing_script": "<unset>",
                        "remediation": remediation,
                    })
                    continue
                raw_cfg = cfg_path.strip()
                expanded = os.path.expanduser(raw_cfg)
                is_abs = os.path.isabs(expanded) or bool(re.match(r"^[A-Za-z]:[/\\]", expanded))
                if is_abs:
                    resolved = os.path.normpath(expanded)
                elif is_project and repo_root:
                    resolved = os.path.normpath(os.path.join(repo_root, expanded))
                else:
                    resolved = os.path.normpath(os.path.join(os.path.dirname(path), expanded))
                if not os.path.isfile(resolved) or (not is_project and not is_abs):
                    findings.append({
                        "runtime": rt,
                        "scope": "project" if is_project else "global",
                        "manifest_path": path,
                        "event": "cordis.patch.yml",
                        "command": f"configPath: {raw_cfg}",
                        "missing_script": resolved,
                        "remediation": remediation,
                    })
            continue

        try:
            content = textio.read_text(path, strict=False)
            if not content.strip():
                continue
            data = json.loads(content)
        except (OSError, ValueError):
            continue

        base_dir = repo_root if is_project else None
        for event_name, cmd in _iter_manifest_event_commands(rt, data):
            raw_token = _extract_hook_script_token(cmd)
            if not raw_token:
                continue
            expanded_token = os.path.expanduser(raw_token)
            raw_is_abs = os.path.isabs(expanded_token) or bool(re.match(r"^[A-Za-z]:[/\\]", expanded_token))
            resolved_script = extract_hook_script_path(cmd, base_dir=base_dir)
            missing = not resolved_script or not os.path.isfile(resolved_script)
            spurious_rel_consumer = is_project and not raw_is_abs
            rel_in_global = (not is_project) and (not raw_is_abs)
            if missing or spurious_rel_consumer or rel_in_global:
                findings.append({
                    "runtime": rt,
                    "scope": "project" if is_project else "global",
                    "manifest_path": path,
                    "event": event_name,
                    "command": cmd,
                    "missing_script": resolved_script or raw_token,
                    "remediation": remediation,
                })
    return findings


def audit_installed_hook_manifests(
    repo_root: Optional[str] = None,
    gates_file: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Inspect every installed Along hook manifest (global and local) for stale/narrow matchers."""
    home = os.path.expanduser("~")
    candidates: List[Tuple[str, str, str]] = [
        (rt, path, f"along hook install --runtime {rt}" + ("" if is_proj else " --global"))
        for rt, path, is_proj, _ in _iter_command_manifest_candidates(repo_root=repo_root, include_dsh_patch=False)
    ]
    pi_base = os.environ.get("PI_CODING_AGENT_DIR") or os.path.join(home, ".pi", "agent")
    candidates.append(("pi", os.path.join(pi_base, "extensions", "along-gates.ts"), "along hook install --runtime pi --global"))
    if repo_root:
        candidates.append(("pi", os.path.join(repo_root, ".pi", "extensions", "along-gates.ts"), "along hook install --runtime pi"))

    results: List[Dict[str, Any]] = []
    seen_paths = set()
    for rt, path, remediation in candidates:
        norm = os.path.normcase(os.path.abspath(path))
        if norm in seen_paths or not os.path.isfile(path):
            continue
        seen_paths.add(norm)
        try:
            content = textio.read_text(path, strict=False)
            if not content.strip():
                continue
            data: Any = content if rt == "pi" else json.loads(content)
        except (OSError, ValueError):
            continue
        audit = audit_manifest_coverage(rt, data, gates_file=gates_file)
        if not audit["has_hook"]:
            continue
        audit["path"] = path
        audit["remediation"] = remediation
        results.append(audit)
    return results


def get_antigravity_hook_manifest(
    is_global: bool = False,
    gates_file: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Canonical hook configuration dictionary for Google Antigravity."""
    pre_matcher = build_pre_tool_matcher(ANTIGRAVITY_PRE_TOOL_ALIASES, gates_file=gates_file)
    post_matcher = build_post_tool_matcher(ANTIGRAVITY_POST_TOOL_ALIASES, gates_file=gates_file)
    return {
        "along-runtime-gates": {
            "PreToolUse": [
                {
                    "matcher": pre_matcher,
                    "hooks": [
                        {
                            "type": "command",
                            "command": get_hook_command("antigravity", "PreToolUse", is_global=is_global, repo_root=repo_root),
                            "timeout": 15,
                        }
                    ],
                }
            ],
            "PostToolUse": [
                {
                    "matcher": post_matcher,
                    "hooks": [
                        {
                            "type": "command",
                            "command": get_hook_command("antigravity", "PostToolUse", is_global=is_global, repo_root=repo_root),
                            "timeout": 15,
                        }
                    ],
                }
            ],
        }
    }


def install_antigravity_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update hooks.json for Antigravity globally or in repo_root."""
    if is_global:
        agents_dir = target_home or os.path.expanduser("~/.gemini/config")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        agents_dir = os.path.join(repo_root, ".agents")
    hooks_file = os.path.join(agents_dir, "hooks.json")

    existing: Dict[str, Any] = {}
    if os.path.isfile(hooks_file):
        try:
            content = textio.read_text(hooks_file, strict=False)
            if content.strip():
                existing = json.loads(content)
                if not isinstance(existing, dict):
                    return "failed", f"left {hooks_file} alone: top-level is not a JSON object"
        except (OSError, ValueError) as exc:
            return "failed", f"left {hooks_file} alone: cannot parse JSON ({exc})"

    try:
        spec = get_antigravity_hook_manifest(is_global=is_global, repo_root=repo_root)
    except FileNotFoundError as exc:
        return "failed", str(exc)
    gate_key = "along-runtime-gates"
    if existing.get(gate_key) == spec[gate_key]:
        return "present", f"{hooks_file}: already up to date"

    if dry_run:
        return "dry-run", f"would update {hooks_file} with {gate_key}"

    existing[gate_key] = spec[gate_key]
    os.makedirs(agents_dir, exist_ok=True)
    textio.write_text(hooks_file, json.dumps(existing, indent=2) + "\n", newline="\n")
    return "installed", f"updated {hooks_file} with {gate_key}"


#: Key of Along's block in Antigravity `hooks.json`, and id of its entry in DSH `cordis.patch.yml`.
ANTIGRAVITY_GATE_KEY: str = "along-runtime-gates"
DSH_BRIDGE_ID: str = "along-hooks-bridge"

#: Bridge files Along writes whole: (provider, path below its home, template beside this module).
#: The second OpenCode name is the one older versions used.
BRIDGE_FILES: Tuple[Tuple[str, Tuple[str, str], str], ...] = (
    ("opencode", ("plugins", "along-gates.js"), "opencode_plugin.js"),
    ("opencode", ("plugins", "along-opencode-plugin.js"), "opencode_plugin.js"),
    ("pi", ("extensions", "along-gates.ts"), "pi_extension.ts"),
)

#: Seconds Claude Code waits for one Along hook process before it gives up on it.
CLAUDE_HOOK_TIMEOUT: int = 30

#: Claude Code tools the PreToolUse gates inspect: Claude aliases plus the catalogue
#: runtime gate tool union.
CLAUDE_PRE_TOOL_MATCHER: str = build_pre_tool_matcher(CLAUDE_PRE_TOOL_ALIASES)

#: PostToolUse: edits, shells, and ExitPlanMode (the user accepted a plan).
CLAUDE_POST_TOOL_MATCHER: str = build_post_tool_matcher(CLAUDE_POST_TOOL_ALIASES)


def hook_entry_commands(item: Any) -> List[str]:
    """Every command string of a hook entry, flat (`command`) or nested (`hooks[].command`)."""
    commands: List[str] = []
    if not isinstance(item, dict):
        return commands
    if "command" in item:
        commands.append(str(item.get("command", "")))
    inner = item.get("hooks")
    if isinstance(inner, list):
        for hook in inner:
            if isinstance(hook, dict) and "command" in hook:
                commands.append(str(hook.get("command", "")))
    return commands


_HOOK_EVENT_ALIASES: Dict[str, Tuple[str, ...]] = {
    "beforesubmitprompt": ("userpromptsubmit", "beforesubmitprompt"),
}


def is_along_hook_entry(item: Any, event_name: Optional[str] = None) -> bool:
    """True when a hook entry (either schema) runs along_hook.py, for `event_name` if given."""
    targets: Optional[Tuple[str, ...]] = None
    if event_name is not None:
        key = event_name.lower()
        targets = tuple(f"--event {name}".lower() for name in _HOOK_EVENT_ALIASES.get(key, (key,)))
    for command in hook_entry_commands(item):
        if not runs_along_hook(command):
            continue
        if targets is None:
            return True
        lowered = command.lower()
        if any(target in lowered for target in targets):
            return True
    return False


def _strip_along_hooks(entries: List[Any],
                       drop: Optional[Callable[[str], bool]] = None) -> Tuple[List[Any], bool]:
    """Remove Along commands from a hook event list, keeping every foreign hook.

    A nested entry that mixes Along and foreign commands keeps its foreign commands. With
    `drop` only the Along commands it accepts are removed.
    """
    def ours(command: str) -> bool:
        return runs_along_hook(command) and (drop is None or drop(command))

    kept: List[Any] = []
    modified = False
    for item in entries:
        if not any(ours(command) for command in hook_entry_commands(item)):
            kept.append(item)
            continue
        modified = True
        inner = item.get("hooks") if isinstance(item, dict) else None
        if isinstance(inner, list) and "command" not in item:
            foreign = [h for h in inner if not (isinstance(h, dict) and ours(str(h.get("command", ""))))]
            if foreign:
                kept.append({**item, "hooks": foreign})
    return kept, modified


def _strip_hooks_container(hooks_dict: Dict[str, Any], drop: Optional[Callable[[str], bool]] = None) -> bool:
    """Strip Along hook entries from every event list in a hooks container."""
    modified = False
    for ev in list(hooks_dict.keys()):
        ev_list = hooks_dict[ev]
        if isinstance(ev_list, list):
            new_list, ev_modified = _strip_along_hooks(ev_list, drop)
            if ev_modified:
                modified = True
                if new_list:
                    hooks_dict[ev] = new_list
                else:
                    del hooks_dict[ev]
    return modified


def _hooks_container(runtime: str, data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """The `{event: [entries]}` mapping of a parsed hook manifest of `runtime`, or None."""
    if runtime == "antigravity":
        container = data.get(ANTIGRAVITY_GATE_KEY)
    elif runtime in ("codex", "dsh"):
        container = data.get("hooks", data)
    else:
        container = data.get("hooks")
    return container if isinstance(container, dict) else None


def _strip_manifest(runtime: str, data: Dict[str, Any], drop: Optional[Callable[[str], bool]] = None) -> bool:
    """Remove Along's hooks from a parsed manifest of `runtime` in place; True when it changed.

    Shared by `purge_local_along_hooks` (a repository, no `drop`) and `uninstall_global_hooks`
    (provider homes), so the two cannot drift apart.
    """
    if runtime == "antigravity" and drop is None and ANTIGRAVITY_GATE_KEY in data:
        del data[ANTIGRAVITY_GATE_KEY]
        return True
    container = _hooks_container(runtime, data)
    if container is None or not _strip_hooks_container(container, drop):
        return False
    key = ANTIGRAVITY_GATE_KEY if runtime == "antigravity" else "hooks"
    if key in data and not data[key]:
        del data[key]
    return True


def _without_dsh_bridge(entries: Any) -> Optional[List[Any]]:
    """The entries of a parsed `cordis.patch.yml` without Along's bridge; None when it has none."""
    if isinstance(entries, dict):
        entries = [entries]
    if not isinstance(entries, list):
        return None
    kept = [item for item in entries if not (isinstance(item, dict) and item.get("id") == DSH_BRIDGE_ID)]
    return kept if len(kept) != len(entries) else None


def _nested_hook_entry(
    runtime: str,
    event: str,
    matcher: Optional[str],
    is_global: bool,
    repo_root: Optional[str] = None,
    timeout: int = 30,
) -> Dict[str, Any]:
    """Build a nested hook entry `{matcher?, hooks: [{type, command, timeout}]}`."""
    entry: Dict[str, Any] = {}
    if matcher:
        entry["matcher"] = matcher
    entry["hooks"] = [{
        "type": "command",
        "command": get_hook_command(runtime, event, is_global=is_global, repo_root=repo_root),
        "timeout": timeout,
    }]
    return entry


def _claude_entry(
    event: str,
    matcher: Optional[str],
    is_global: bool,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    return _nested_hook_entry("claude", event, matcher, is_global, repo_root=repo_root, timeout=CLAUDE_HOOK_TIMEOUT)


def get_claude_hook_manifest(
    is_global: bool = False,
    gates_file: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Canonical hook configuration for Anthropic Claude Code (.claude/settings.json).

    Claude Code reads only the nested schema `{matcher, hooks: [{type, command, timeout}]}`;
    a flat `{matcher, command}` entry is ignored. See [bug--claude-hook-manifest-flat-schema].
    """
    pre_matcher = build_pre_tool_matcher(CLAUDE_PRE_TOOL_ALIASES, gates_file=gates_file) if gates_file else CLAUDE_PRE_TOOL_MATCHER
    post_matcher = build_post_tool_matcher(CLAUDE_POST_TOOL_ALIASES, gates_file=gates_file) if gates_file else CLAUDE_POST_TOOL_MATCHER
    return {
        "PreToolUse": [_claude_entry("PreToolUse", pre_matcher, is_global, repo_root=repo_root)],
        "PostToolUse": [_claude_entry("PostToolUse", post_matcher, is_global, repo_root=repo_root)],
        "Stop": [_claude_entry("Stop", None, is_global, repo_root=repo_root)],
        # Timestamp of the user's last message: CLI plan approval and gate bypasses are
        # checked against it. [bug--plan-approval-self-and-lost]
        "UserPromptSubmit": [_claude_entry("UserPromptSubmit", None, is_global, repo_root=repo_root)],
    }


def install_claude_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update settings.json for Claude Code globally or in repo_root."""
    if is_global:
        claude_dir = target_home or os.path.expanduser("~/.claude")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        claude_dir = os.path.join(repo_root, ".claude")
    settings_file = os.path.join(claude_dir, "settings.json")

    existing: Dict[str, Any] = {}
    if os.path.isfile(settings_file):
        try:
            content = textio.read_text(settings_file, strict=False)
            if content.strip():
                existing = json.loads(content)
                if not isinstance(existing, dict):
                    return "failed", f"left {settings_file} alone: top-level is not a JSON object"
        except (OSError, ValueError) as exc:
            return "failed", f"left {settings_file} alone: cannot parse JSON ({exc})"

    try:
        spec = get_claude_hook_manifest(is_global=is_global, repo_root=repo_root)
    except FileNotFoundError as exc:
        return "failed", str(exc)
    existing_hooks = existing.get("hooks")
    if not isinstance(existing_hooks, dict):
        existing_hooks = {}
        existing["hooks"] = existing_hooks

    changed = False
    for event_name, hook_list in spec.items():
        cur_list = existing_hooks.get(event_name)
        if not isinstance(cur_list, list):
            cur_list = []
            existing_hooks[event_name] = cur_list
            changed = True

        # One Along entry per event, in the nested schema: legacy flat entries and
        # duplicates are replaced in place, foreign hooks keep their position.
        along_idx = [i for i, item in enumerate(cur_list) if is_along_hook_entry(item, event_name)]
        expected_hook = hook_list[0]
        if not along_idx:
            cur_list.append(expected_hook)
            changed = True
        else:
            if cur_list[along_idx[0]] != expected_hook:
                cur_list[along_idx[0]] = expected_hook
                changed = True
            for idx in reversed(along_idx[1:]):
                del cur_list[idx]
                changed = True

    # Keep AI co-author trailers out of commits [gate: commit-no-ai-coauthor].
    if not attribution.allow_ai_coauthor(repo_root):
        changed = attribution.apply_claude_attribution(existing) or changed

    if not changed:
        return "present", f"{settings_file}: already up to date"

    if dry_run:
        return "dry-run", f"would update {settings_file} with Along hooks"

    os.makedirs(claude_dir, exist_ok=True)
    textio.write_text(settings_file, json.dumps(existing, indent=2) + "\n", newline="\n")
    return "installed", f"updated {settings_file} with Along hooks"



#: Seconds OpenAI Codex waits for one Along hook process before it gives up on it.
CODEX_HOOK_TIMEOUT: int = 30

#: Lifecycle events required in an OpenAI Codex hooks.json manifest.
CODEX_REQUIRED_EVENTS: Tuple[str, ...] = ("PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit")

_CODEX_ROOT_EVENT_KEYS: FrozenSet[str] = frozenset({
    "PreToolUse", "PostToolUse", "Stop", "UserPromptSubmit",
    "SessionStart", "pre_tool_use", "post_tool_use", "stop", "user_prompt_submit",
})
_HOOK_RUNTIME_FLAG_RE = re.compile(r"(?:^|\s)--runtime(?:\s+|=)([^\s\"']+)")


def _extract_hook_runtime_flag(command: str) -> Optional[str]:
    match = _HOOK_RUNTIME_FLAG_RE.search(command or "")
    return match.group(1).strip().lower() if match else None


def _codex_entry(
    event: str,
    matcher: Optional[str],
    is_global: bool,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    return _nested_hook_entry("codex", event, matcher, is_global, repo_root=repo_root, timeout=CODEX_HOOK_TIMEOUT)


def get_codex_hook_manifest(
    is_global: bool = False,
    gates_file: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Canonical hook configuration dictionary for OpenAI Codex (.codex/hooks.json).

    Codex CLI (0.172+) reads the nested schema `{matcher?, hooks: [{type, command, timeout}]}`
    under top-level `hooks`; flat `{matcher, command}` entries are silently ignored.
    """
    pre_matcher = build_pre_tool_matcher(CODEX_PRE_TOOL_ALIASES, gates_file=gates_file)
    post_matcher = build_post_tool_matcher(CODEX_POST_TOOL_ALIASES, gates_file=gates_file)
    return {
        "hooks": {
            "PreToolUse": [_codex_entry("PreToolUse", pre_matcher, is_global, repo_root=repo_root)],
            "PostToolUse": [_codex_entry("PostToolUse", post_matcher, is_global, repo_root=repo_root)],
            "Stop": [_codex_entry("Stop", None, is_global, repo_root=repo_root)],
            "UserPromptSubmit": [_codex_entry("UserPromptSubmit", None, is_global, repo_root=repo_root)],
        }
    }


def _reconcile_nested_along_entries(
    cur_list: List[Any],
    expected_hook: Dict[str, Any],
) -> List[Any]:
    """Replace flat/stale Along entries in `cur_list` with one `expected_hook`, keeping foreign hooks."""
    new_list: List[Any] = []
    inserted = False
    for item in cur_list:
        if not is_along_hook_entry(item):
            new_list.append(item)
            continue
        inner = item.get("hooks") if isinstance(item, dict) else None
        if isinstance(inner, list) and "command" not in item:
            foreign = [
                h for h in inner
                if not (isinstance(h, dict) and runs_along_hook(str(h.get("command", ""))))
            ]
        else:
            foreign = []
        if not inserted:
            new_list.append(expected_hook)
            inserted = True
        if foreign:
            new_list.append({**item, "hooks": foreign})
    if not inserted:
        new_list.append(expected_hook)
    return new_list


def install_codex_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update hooks.json for OpenAI Codex globally or in repo_root."""
    if is_global:
        codex_dir = target_home or os.path.expanduser("~/.codex")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        codex_dir = os.path.join(repo_root, ".codex")
    hooks_file = os.path.join(codex_dir, "hooks.json")

    existing: Dict[str, Any] = {}
    if os.path.isfile(hooks_file):
        try:
            content = textio.read_text(hooks_file, strict=False)
            if content.strip():
                existing = json.loads(content)
                if not isinstance(existing, dict):
                    return "failed", f"left {hooks_file} alone: top-level is not a JSON object"
        except (OSError, ValueError) as exc:
            return "failed", f"left {hooks_file} alone: cannot parse JSON ({exc})"

    try:
        spec = get_codex_hook_manifest(is_global=is_global, repo_root=repo_root)
    except FileNotFoundError as exc:
        return "failed", str(exc)
    spec_hooks = spec.get("hooks", {})

    changed = False
    if not isinstance(existing.get("hooks"), dict):
        existing["hooks"] = {}
        if existing:
            changed = True
    hooks_container: Dict[str, Any] = existing["hooks"]

    # Migrate root-level event arrays (e.g. files written without outer "hooks" wrapper).
    for root_key in list(existing.keys()):
        if root_key == "hooks":
            continue
        root_val = existing[root_key]
        is_event_list = isinstance(root_val, list) and (
            root_key in _CODEX_ROOT_EVENT_KEYS
            or any(is_along_hook_entry(item) for item in root_val)
        )
        if not is_event_list:
            continue
        dest = hooks_container.get(root_key)
        if not isinstance(dest, list):
            hooks_container[root_key] = list(root_val)
        else:
            hooks_container[root_key] = list(dest) + list(root_val)
        del existing[root_key]
        changed = True

    # Scrub Along entries from any stray event keys outside CODEX_REQUIRED_EVENTS.
    for ev in list(hooks_container.keys()):
        if ev in spec_hooks:
            continue
        ev_list = hooks_container[ev]
        if isinstance(ev_list, list):
            kept, ev_mod = _strip_along_hooks(ev_list)
            if ev_mod:
                changed = True
                if kept:
                    hooks_container[ev] = kept
                else:
                    del hooks_container[ev]

    for event_name, hook_list in spec_hooks.items():
        cur_list = hooks_container.get(event_name)
        if not isinstance(cur_list, list):
            cur_list = []
            hooks_container[event_name] = cur_list
            changed = True
        new_list = _reconcile_nested_along_entries(cur_list, hook_list[0])
        if new_list != cur_list:
            hooks_container[event_name] = new_list
            changed = True

    if not changed:
        return "present", f"{hooks_file}: already up to date"

    if dry_run:
        return "dry-run", f"would update {hooks_file} with Along hooks"

    os.makedirs(codex_dir, exist_ok=True)
    textio.write_text(hooks_file, json.dumps(existing, indent=2) + "\n", newline="\n")
    return "installed", f"updated {hooks_file} with Along hooks (in Codex 0.172+, trust updated hooks via '/hooks' or pass --dangerously-bypass-hook-trust for codex exec)"


def audit_codex_hook_format(manifest: Any) -> Dict[str, Any]:
    """Validate Codex hooks.json schema, `--runtime codex` invocation, and required events."""
    flat_entries: List[str] = []
    wrong_runtime: List[Dict[str, str]] = []
    root_level_events: List[str] = []
    valid_nested_events: set = set()
    has_along_hooks = False

    if not isinstance(manifest, dict):
        return {
            "valid": False,
            "has_along_hooks": False,
            "flat_entries": flat_entries,
            "wrong_runtime": wrong_runtime,
            "missing_events": list(CODEX_REQUIRED_EVENTS),
            "root_level_events": root_level_events,
        }

    event_sources: List[Tuple[str, Any, bool]] = []
    hooks_block = manifest.get("hooks")
    if isinstance(hooks_block, dict):
        for ev, entries in hooks_block.items():
            event_sources.append((str(ev), entries, False))

    for k, val in manifest.items():
        if k == "hooks":
            continue
        if isinstance(val, list) and (k in _CODEX_ROOT_EVENT_KEYS or any(is_along_hook_entry(i) for i in val)):
            root_level_events.append(str(k))
            event_sources.append((str(k), val, True))

    for ev, entries, is_root in event_sources:
        if not isinstance(entries, list):
            continue
        for item in entries:
            if not is_along_hook_entry(item):
                continue
            has_along_hooks = True
            inner = item.get("hooks") if isinstance(item, dict) else None
            if isinstance(item, dict) and "command" in item:
                if ev not in flat_entries:
                    flat_entries.append(ev)
                cmd = str(item.get("command", ""))
                rt_flag = _extract_hook_runtime_flag(cmd)
                if rt_flag != "codex":
                    wrong_runtime.append({"event": ev, "runtime": rt_flag or "<unset>", "command": cmd})
            elif isinstance(inner, list):
                for hook in inner:
                    if not isinstance(hook, dict):
                        continue
                    cmd = str(hook.get("command", ""))
                    if not runs_along_hook(cmd):
                        continue
                    rt_flag = _extract_hook_runtime_flag(cmd)
                    if rt_flag != "codex":
                        wrong_runtime.append({"event": ev, "runtime": rt_flag or "<unset>", "command": cmd})
                    elif ev in CODEX_REQUIRED_EVENTS and hook.get("type") == "command" and not is_root:
                        valid_nested_events.add(ev)
            else:
                if ev not in flat_entries:
                    flat_entries.append(ev)

    missing_events = [ev for ev in CODEX_REQUIRED_EVENTS if ev not in valid_nested_events]
    valid = (
        has_along_hooks
        and not flat_entries
        and not wrong_runtime
        and not root_level_events
        and not missing_events
    )
    return {
        "valid": valid,
        "has_along_hooks": has_along_hooks,
        "flat_entries": flat_entries,
        "wrong_runtime": wrong_runtime,
        "missing_events": missing_events,
        "root_level_events": root_level_events,
    }


def is_codex_project_trusted(repo_root: str, home: Optional[str] = None) -> bool:
    """True when ~/.codex/config.toml explicitly records `trust_level = 'trusted'` for `repo_root`."""
    if not repo_root:
        return False
    home_dir = home or os.path.expanduser("~")
    config_path = os.path.join(home_dir, ".codex", "config.toml")
    if not os.path.isfile(config_path):
        return False
    projects: Any = None
    try:
        import tomllib
    except ImportError:
        tomllib = None
    if tomllib is not None:
        try:
            with open(config_path, "rb") as fh:
                data = tomllib.load(fh)
            projects = data.get("projects") if isinstance(data, dict) else None
        except (OSError, ValueError, TypeError):
            return False
    else:
        projects = {}
        try:
            current_proj: Optional[str] = None
            for raw_line in textio.read_text(config_path, strict=False).splitlines():
                line = raw_line.strip()
                if not line or line.startswith("#"):
                    continue
                if line.startswith("["):
                    m = re.match(r'^\[projects\.(?:"([^"]+)"|\'([^\']+)\')\]$', line)
                    current_proj = (m.group(1) or m.group(2)) if m else None
                    continue
                if current_proj and "=" in line:
                    k, v = line.split("=", 1)
                    if k.strip() == "trust_level":
                        projects[current_proj] = {"trust_level": v.strip().strip("\"'")}
        except OSError:
            return False
    if not isinstance(projects, dict):
        return False
    for proj_path, meta in projects.items():
        if not isinstance(meta, dict):
            continue
        if str(meta.get("trust_level", "")).strip().lower() != "trusted":
            continue
        raw_proj = str(proj_path)
        if raw_proj.startswith("\\\\?\\"):
            raw_proj = raw_proj[4:]
        if repo._same_path(raw_proj, repo_root):
            return True
    return False


def audit_installed_codex_hooks(repo_root: Optional[str] = None) -> List[Dict[str, Any]]:
    """Audit installed global and local Codex hooks.json files for schema, runtime, and trust issues."""
    home = os.path.expanduser("~")
    candidates: List[Tuple[str, bool, str]] = [
        (os.path.join(home, ".codex", "hooks.json"), False, "along hook install --runtime codex --global"),
    ]
    if repo_root:
        is_dev = repo.is_dev_repo(repo_root)
        local_rem = (
            "along hook install --runtime codex"
            if is_dev
            else "along update (or along init) to purge consumer project hooks, or along hook install --runtime codex"
        )
        candidates.append((os.path.join(repo_root, ".codex", "hooks.json"), True, local_rem))

    findings: List[Dict[str, Any]] = []
    seen = set()
    for path, is_project, remediation in candidates:
        norm = os.path.normcase(os.path.abspath(path))
        if norm in seen or not os.path.isfile(path):
            continue
        seen.add(norm)
        try:
            content = textio.read_text(path, strict=False)
            if not content.strip():
                continue
            data = json.loads(content)
        except (OSError, ValueError):
            continue
        fmt = audit_codex_hook_format(data)
        if not fmt["has_along_hooks"]:
            continue
        untrusted_local = bool(is_project and repo_root and not is_codex_project_trusted(repo_root, home=home))
        if fmt["valid"] and not untrusted_local:
            continue
        fmt["path"] = path
        fmt["scope"] = "project" if is_project else "global"
        fmt["remediation"] = remediation
        fmt["untrusted_local"] = untrusted_local
        findings.append(fmt)
    return findings


def get_cursor_hook_manifest(
    is_global: bool = False,
    gates_file: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Canonical hook configuration dictionary for Cursor (.cursor/hooks.json).

    Includes explicit `preToolUse`/`postToolUse` matchers covering Cursor's native tool
    names and the catalogue runtime gate union. Remaining Cursor platform narrowings
    (unexpressible tools, no native ASK, advisory installer default) are recorded in
    `RUNTIME_HOOK_NARROWINGS['cursor']` and reported by `along doctor`.
    """
    pre_matcher = build_pre_tool_matcher(CURSOR_PRE_TOOL_ALIASES, gates_file=gates_file)
    post_matcher = build_post_tool_matcher(CURSOR_POST_TOOL_ALIASES, gates_file=gates_file)
    return {
        "version": 1,
        "hooks": {
            "preToolUse": [
                {
                    "matcher": pre_matcher,
                    "command": get_hook_command("cursor", "PreToolUse", is_global=is_global, repo_root=repo_root),
                }
            ],
            "postToolUse": [
                {
                    "matcher": post_matcher,
                    "command": get_hook_command("cursor", "PostToolUse", is_global=is_global, repo_root=repo_root),
                }
            ],
            "stop": [
                {
                    "command": get_hook_command("cursor", "Stop", is_global=is_global, repo_root=repo_root),
                }
            ],
            "beforeSubmitPrompt": [
                {
                    "command": get_hook_command("cursor", "UserPromptSubmit", is_global=is_global, repo_root=repo_root),
                }
            ],
        },
    }


def install_cursor_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update hooks.json for Cursor globally or in repo_root."""
    if is_global:
        cursor_dir = target_home or os.path.expanduser("~/.cursor")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        cursor_dir = os.path.join(repo_root, ".cursor")
    hooks_file = os.path.join(cursor_dir, "hooks.json")

    existing: Dict[str, Any] = {}
    if os.path.isfile(hooks_file):
        try:
            content = textio.read_text(hooks_file, strict=False)
            if content.strip():
                existing = json.loads(content)
                if not isinstance(existing, dict):
                    return "failed", f"left {hooks_file} alone: top-level is not a JSON object"
        except (OSError, ValueError) as exc:
            return "failed", f"left {hooks_file} alone: cannot parse JSON ({exc})"

    try:
        spec = get_cursor_hook_manifest(is_global=is_global, repo_root=repo_root)
    except FileNotFoundError as exc:
        return "failed", str(exc)
    spec_hooks = spec.get("hooks", {})

    changed = False
    if "version" not in existing:
        existing["version"] = 1
        changed = True

    hooks_container = existing.get("hooks")
    if not isinstance(hooks_container, dict):
        hooks_container = {}
        existing["hooks"] = hooks_container

    for event_name, hook_list in spec_hooks.items():
        cur_list = hooks_container.get(event_name)
        if not isinstance(cur_list, list):
            cur_list = []
            hooks_container[event_name] = cur_list
            changed = True

        for expected_hook in hook_list:
            matched_idx = -1
            for idx, item in enumerate(cur_list):
                if is_along_hook_entry(item, event_name):
                    matched_idx = idx
                    break

            if matched_idx >= 0:
                if cur_list[matched_idx] != expected_hook:
                    cur_list[matched_idx] = expected_hook
                    changed = True
            else:
                cur_list.append(expected_hook)
                changed = True

    # Cursor reads commit attribution from the user-level cli-config.json only.
    if is_global and not attribution.allow_ai_coauthor(repo_root):
        attr_status, attr_msg = _install_cursor_attribution(cursor_dir, dry_run=dry_run)
        if attr_status == "failed":
            return attr_status, attr_msg

    if not changed:
        return "present", f"{hooks_file}: already up to date"

    if dry_run:
        return "dry-run", f"would update {hooks_file} with Along hooks"

    os.makedirs(cursor_dir, exist_ok=True)
    textio.write_text(hooks_file, json.dumps(existing, indent=2) + "\n", newline="\n")
    return "installed", f"updated {hooks_file} with Along hooks"


def install_opencode_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update along-gates.js plugin for OpenCode globally or in repo_root."""
    if is_global:
        base_dir = target_home or os.path.expanduser("~/.config/opencode")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        base_dir = os.path.join(repo_root, ".opencode")

    plugins_dir = os.path.join(base_dir, "plugins")
    plugin_file = os.path.join(plugins_dir, "along-gates.js")

    src_plugin = os.path.join(os.path.dirname(__file__), "opencode_plugin.js")
    if not os.path.isfile(src_plugin):
        return "failed", f"Source plugin template not found: {src_plugin}"

    try:
        plugin_content = textio.read_text(src_plugin, strict=False)
    except OSError as exc:
        return "failed", f"cannot read {src_plugin}: {exc}"

    # REQ-10: validate registered hook names against the OpenCode runtime contract before installing
    from .. import runtime as along_runtime
    contract = along_runtime.load_opencode_contract(repo_root)
    valid_by_domain = {
        "tool": set(contract.get("tool_hooks") or []),
        "session": set(contract.get("session_hooks") or []),
        "shell": set(contract.get("shell_hooks") or []),
    }
    invalid_hooks: List[str] = []
    for domain, hook_name in re.findall(r"(tool|session|shell)\.hook\(\s*[\"']([^\"']+)[\"']", plugin_content):
        if hook_name not in valid_by_domain.get(domain, set()):
            invalid_hooks.append(f"{domain}.{hook_name}")
    if invalid_hooks:
        return "failed", f"OpenCode plugin registers unsupported hook(s) for {contract.get('version', '2.3.2')}: {', '.join(invalid_hooks)}"

    pruned_msg = ""
    if is_global and repo_root and not dry_run:
        proj_plugin = os.path.join(repo_root, ".opencode", "plugins", "along-gates.js")
        if os.path.isfile(proj_plugin):
            try:
                proj_text = textio.read_text(proj_plugin, strict=False)
                if "along-gates" in proj_text:
                    os.remove(proj_plugin)
                    pruned_msg = f" (pruned duplicate project plugin {proj_plugin})"
            except OSError:
                pass

    if os.path.isfile(plugin_file):
        try:
            existing = textio.read_text(plugin_file, strict=False)
            if existing.replace("\r\n", "\n") == plugin_content.replace("\r\n", "\n"):
                return "present", f"{plugin_file}: already up to date{pruned_msg}"
        except OSError:
            pass

    if dry_run:
        return "dry-run", f"{plugin_file}: would install OpenCode Along plugin"

    try:
        os.makedirs(plugins_dir, exist_ok=True)
        legacy_file = os.path.join(plugins_dir, "along-opencode-plugin.js")
        if os.path.isfile(legacy_file):
            try:
                os.remove(legacy_file)
            except OSError:
                pass
        textio.write_text(plugin_file, plugin_content, newline="\n")
        return "installed", f"{plugin_file}: installed OpenCode Along plugin{pruned_msg}"
    except OSError as exc:
        return "failed", f"cannot write {plugin_file}: {exc}"


def install_pi_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update along-gates.ts extension for Pi Coding Agent globally or in repo_root."""
    if is_global:
        base_dir = target_home or os.environ.get("PI_CODING_AGENT_DIR") or os.path.expanduser("~/.pi/agent")
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        base_dir = os.path.join(repo_root, ".pi")

    extensions_dir = os.path.join(base_dir, "extensions")
    extension_file = os.path.join(extensions_dir, "along-gates.ts")

    src_ext = os.path.join(os.path.dirname(__file__), "pi_extension.ts")
    if not os.path.isfile(src_ext):
        return "failed", f"Source extension template not found: {src_ext}"

    try:
        extension_content = textio.read_text(src_ext, strict=False)
    except OSError as exc:
        return "failed", f"cannot read {src_ext}: {exc}"

    if os.path.isfile(extension_file):
        try:
            existing = textio.read_text(extension_file, strict=False)
            if existing.replace("\r\n", "\n") == extension_content.replace("\r\n", "\n"):
                return "present", f"{extension_file}: already up to date"
        except OSError:
            pass

    if dry_run:
        return "dry-run", f"{extension_file}: would install Pi Along extension"

    try:
        os.makedirs(extensions_dir, exist_ok=True)
        textio.write_text(extension_file, extension_content, newline="\n")
        return "installed", f"{extension_file}: installed Pi Along extension"
    except OSError as exc:
        return "failed", f"cannot write {extension_file}: {exc}"


#: DeepSeek Harness tool names the PreToolUse gates inspect. The bridge reads a
#: pipe-separated pattern as literal alternatives matched against the harness tool name, so
#: these must be the model-facing names (`read`, `write`, `pwsh`, ...) plus the catalogue
#: runtime gate tool union, never the Claude Code capitalised ones (`Read`, `Write`, `Bash`),
#: which match nothing there.
DSH_PRE_TOOL_MATCHER: str = build_pre_tool_matcher(
    DSH_PRE_TOOL_ALIASES,
    exclude=_DSH_FORBIDDEN_CLAUDE_NAMES,
)

#: PostToolUse: mutations, shells, and the plan-exit signal.
DSH_POST_TOOL_MATCHER: str = build_post_tool_matcher(
    DSH_POST_TOOL_ALIASES,
    exclude=_DSH_FORBIDDEN_CLAUDE_NAMES,
)

#: File the bridge mounts: inside the profile for a global install, `<repo>/.dsh` locally.
DSH_HOOKS_FILE_NAME: str = "along-hooks.json"


def _dsh_entry(
    event: str,
    matcher: Optional[str],
    is_global: bool,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    entry: Dict[str, Any] = {}
    if matcher:
        entry["matcher"] = matcher
    entry["hooks"] = [{
        "type": "command",
        "command": get_hook_command("dsh", event, is_global=is_global, repo_root=repo_root),
        "timeout": CLAUDE_HOOK_TIMEOUT,
    }]
    return entry


def get_dsh_hook_manifest(
    is_global: bool = False,
    gates_file: Optional[str] = None,
    repo_root: Optional[str] = None,
) -> Dict[str, Any]:
    """Hooks file mounted into DeepSeek Harness by the Claude-dialect bridge.

    A DSH-specific matcher list, not the Claude one: the harness matches the pattern against
    its own tool names, so a Claude Code manifest admits nothing.
    See [bug--dsh-tool-name-map-and-ask-capability].
    """
    pre_matcher = (
        build_pre_tool_matcher(DSH_PRE_TOOL_ALIASES, gates_file=gates_file, exclude=_DSH_FORBIDDEN_CLAUDE_NAMES)
        if gates_file else DSH_PRE_TOOL_MATCHER
    )
    post_matcher = (
        build_post_tool_matcher(DSH_POST_TOOL_ALIASES, gates_file=gates_file, exclude=_DSH_FORBIDDEN_CLAUDE_NAMES)
        if gates_file else DSH_POST_TOOL_MATCHER
    )
    return {
        "hooks": {
            "PreToolUse": [_dsh_entry("PreToolUse", pre_matcher, is_global, repo_root=repo_root)],
            "PostToolUse": [_dsh_entry("PostToolUse", post_matcher, is_global, repo_root=repo_root)],
            "Stop": [_dsh_entry("Stop", None, is_global, repo_root=repo_root)],
            "UserPromptSubmit": [_dsh_entry("UserPromptSubmit", None, is_global, repo_root=repo_root)],
        }
    }


def _write_dsh_hooks_file(
    path: str,
    is_global: bool = False,
    dry_run: bool = False,
    repo_root: Optional[str] = None,
) -> Tuple[str, str]:
    """Write the hooks file the bridge mounts, idempotently."""
    try:
        manifest = get_dsh_hook_manifest(is_global=is_global, repo_root=repo_root)
    except FileNotFoundError as exc:
        return "failed", str(exc)
    payload = json.dumps(manifest, indent=2) + "\n"
    if os.path.isfile(path):
        try:
            existing = textio.read_text(path, strict=False)
        except OSError:
            existing = ""
        if existing.replace("\r\n", "\n") == payload:
            return "present", f"{path}: already up to date"
    if dry_run:
        return "dry-run", f"would write {path}"
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        textio.write_text(path, payload, newline="\n")
    except OSError as exc:
        return "failed", f"cannot write {path}: {exc}"
    return "installed", f"updated {path}"


def install_dsh_hooks(
    repo_root: Optional[str] = None,
    dry_run: bool = False,
    is_global: bool = False,
    target_home: Optional[str] = None,
) -> Tuple[str, str]:
    """Scaffold or update cordis.patch.yml for DeepSeek Harness (DSH)."""
    from .. import bootstrap
    ruamel = bootstrap.require("ruamel.yaml")
    yaml = ruamel.YAML()
    yaml.default_flow_style = False

    if is_global:
        base_dir = target_home or os.environ.get("DSH_HOME") or os.path.expanduser("~/.dsh")
        profiles_dir = os.path.join(base_dir, "profiles")
        candidate_dirs: List[str] = []
        if os.path.isdir(profiles_dir):
            for entry in os.listdir(profiles_dir):
                full_entry = os.path.join(profiles_dir, entry)
                if os.path.isdir(full_entry):
                    candidate_dirs.append(full_entry)
        if not candidate_dirs:
            candidate_dirs.append(os.path.join(profiles_dir, "desktop"))
    else:
        if not repo_root:
            return "failed", "repo_root is required for local hook install"
        candidate_dirs = [os.path.join(repo_root, ".dsh")]

    changed_any = False
    messages: List[str] = []
    statuses: List[str] = []

    for cdir in candidate_dirs:
        # The bridge mounts this file, so it must exist and carry the DSH matcher; pointing
        # the bridge at the Claude manifest admitted no harness tool name at all.
        hooks_file = os.path.join(cdir, DSH_HOOKS_FILE_NAME)
        config_path = os.path.abspath(hooks_file).replace("\\", "/") if is_global else ("./.dsh/" + DSH_HOOKS_FILE_NAME)
        expected_patch = {
            "id": "along-hooks-bridge",
            "name": "@deepseek-ai/dsh-hooks-claude-code",
            "config": {
                "configPath": config_path,
            },
        }
        hooks_status, hooks_message = _write_dsh_hooks_file(
            hooks_file, is_global=is_global, dry_run=dry_run, repo_root=repo_root
        )
        messages.append(hooks_message)
        statuses.append(hooks_status)
        if hooks_status == "failed":
            continue
        patch_file = os.path.join(cdir, "cordis.patch.yml")
        existing_entries: List[Any] = []
        if os.path.isfile(patch_file):
            try:
                content = textio.read_text(patch_file, strict=False)
                if content.strip():
                    loaded = yaml.load(content)
                    if isinstance(loaded, list):
                        existing_entries = loaded
                    elif isinstance(loaded, dict):
                        existing_entries = [loaded]
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
                messages.append(f"left {patch_file} alone: cannot parse YAML ({exc})")
                statuses.append("failed")
                continue

        matched_idx = -1
        for idx, item in enumerate(existing_entries):
            if isinstance(item, dict) and item.get("id") == "along-hooks-bridge":
                matched_idx = idx
                break

        changed = False
        if matched_idx >= 0:
            cur_item = existing_entries[matched_idx]
            cur_config = cur_item.get("config") if isinstance(cur_item, dict) else None
            if cur_item.get("name") != expected_patch["name"] or cur_config != expected_patch["config"]:
                existing_entries[matched_idx] = dict(expected_patch)
                changed = True
        else:
            existing_entries.append(dict(expected_patch))
            changed = True

        if not changed:
            messages.append(f"{patch_file}: already up to date")
            statuses.append("present")
            continue

        changed_any = True
        if dry_run:
            messages.append(f"would update {patch_file} with Along DSH hook bridge")
            statuses.append("dry-run")
            continue

        try:
            os.makedirs(cdir, exist_ok=True)
            import io
            buf = io.StringIO()
            yaml.dump(existing_entries, buf)
            textio.write_text(patch_file, buf.getvalue(), newline="\n")
            messages.append(f"updated {patch_file} with Along DSH hook bridge")
            statuses.append("installed")
        except OSError as exc:
            messages.append(f"cannot write {patch_file}: {exc}")
            statuses.append("failed")

    if any(s == "failed" for s in statuses):
        return "failed", "; ".join(messages)
    if any(s == "installed" for s in statuses):
        return "installed", "; ".join(messages)
    if any(s == "dry-run" for s in statuses):
        return "dry-run", "; ".join(messages)
    return "present", "; ".join(messages) if messages else "no DSH profiles configured"



def _apply_json_settings(
    config_file: str,
    apply: Callable[[Dict[str, Any]], bool],
    dry_run: bool = False,
) -> Tuple[str, str]:
    """Merge settings into a JSON object file through `apply`, keeping every other key."""
    existing: Dict[str, Any] = {}
    if os.path.isfile(config_file):
        try:
            content = textio.read_text(config_file, strict=False)
            if content.strip():
                existing = json.loads(content)
                if not isinstance(existing, dict):
                    return "failed", f"left {config_file} alone: top-level is not a JSON object"
        except (OSError, ValueError) as exc:
            return "failed", f"left {config_file} alone: cannot parse JSON ({exc})"

    if not apply(existing):
        return "present", f"{config_file}: attribution already up to date"
    if dry_run:
        return "dry-run", f"would update {config_file} with attribution settings"
    os.makedirs(os.path.dirname(config_file), exist_ok=True)
    textio.write_text(config_file, json.dumps(existing, indent=2) + "\n", newline="\n")
    return "installed", f"updated {config_file} with attribution settings"


def _install_cursor_attribution(cursor_dir: str, dry_run: bool = False) -> Tuple[str, str]:
    """Turn off agent commit attribution in Cursor `cli-config.json` [gate: commit-no-ai-coauthor]."""
    return _apply_json_settings(
        os.path.join(cursor_dir, "cli-config.json"), attribution.apply_cursor_attribution, dry_run
    )


def reconcile_attribution(
    claude_home: Optional[str] = None,
    cursor_home: Optional[str] = None,
    dry_run: bool = False,
    repo_root: Optional[str] = None,
    runtimes: Tuple[str, ...] = ("claude", "cursor"),
) -> List[Tuple[str, str]]:
    """Turn off AI commit attribution in every installed runtime's user-level config.

    Only touches a runtime whose home directory already exists, so nothing is created
    for a runtime the user does not have. Writes only the attribution keys, never hooks.
    Called by `along-update` and the installers [gate: commit-no-ai-coauthor].
    """
    if attribution.allow_ai_coauthor(repo_root):
        return [("present", "attribution left alone: commits.allow_ai_coauthor is true")]
    claude_home = claude_home or os.path.expanduser("~/.claude")
    cursor_home = cursor_home or os.path.expanduser("~/.cursor")
    results: List[Tuple[str, str]] = []
    if "claude" in runtimes and os.path.isdir(claude_home):
        results.append(_apply_json_settings(
            os.path.join(claude_home, "settings.json"), attribution.apply_claude_attribution, dry_run
        ))
    if "cursor" in runtimes and os.path.isdir(cursor_home):
        results.append(_install_cursor_attribution(cursor_home, dry_run=dry_run))
    return results


def purge_local_along_hooks(repo_root: str, recursive: bool = True, dry_run: bool = False) -> List[str]:
    """Purge spurious local Along hooks and workaround scripts from a consumer repository and its subprojects."""
    actions: List[str] = []
    if not repo_root or not os.path.isdir(repo_root):
        return actions

    contexts = [os.path.abspath(repo_root)]
    if recursive:
        try:
            # Installations, plus folders an older Along version initialized (a managed protocol
            # block in their AGENTS.md): both may hold hooks Along wrote and must remove.
            for c in repo.find_agent_contexts(repo_root) + repo.find_managed_agents_md_dirs(repo_root):
                abs_c = os.path.abspath(c)
                if abs_c not in contexts:
                    contexts.append(abs_c)
        except (OSError, ValueError):
            pass

    for ctx in contexts:
        # 1. Purge .agents/hooks.json
        agents_hooks = os.path.join(ctx, ".agents", "hooks.json")
        if os.path.isfile(agents_hooks):
            try:
                content = textio.read_text(agents_hooks, strict=False)
                data = json.loads(content) if content.strip() else {}
                if isinstance(data, dict) and _strip_manifest("antigravity", data):
                    if not data:
                        if not dry_run:
                            os.remove(agents_hooks)
                        actions.append(f"removed {agents_hooks}")
                        # Note: We do not remove agents_dir (.agents) even if empty, because active
                        # agent processes (e.g. Antigravity) may hold in-memory hook registrations
                        # with cwd set to this directory; deleting it causes OS-level chdir failures.
                    else:
                        if not dry_run:
                            textio.write_text(agents_hooks, json.dumps(data, indent=2) + "\n", newline="\n")
                        actions.append(f"cleaned along-runtime-gates from {agents_hooks}")
            except (OSError, ValueError):
                pass

        # 2. Purge .claude/settings.json
        claude_settings = os.path.join(ctx, ".claude", "settings.json")
        if os.path.isfile(claude_settings):
            try:
                content = textio.read_text(claude_settings, strict=False)
                data = json.loads(content) if content.strip() else {}
                if isinstance(data, dict) and _strip_manifest("claude", data):
                    if not data:
                        if not dry_run:
                            os.remove(claude_settings)
                        actions.append(f"removed {claude_settings}")
                        # Note: preserve .claude directory to protect active Claude processes
                    else:
                        if not dry_run:
                            textio.write_text(claude_settings, json.dumps(data, indent=2) + "\n", newline="\n")
                        actions.append(f"cleaned Along hooks from {claude_settings}")
            except (OSError, ValueError):
                pass

        # 3. Purge .codex/hooks.json
        codex_hooks = os.path.join(ctx, ".codex", "hooks.json")
        if os.path.isfile(codex_hooks):
            try:
                content = textio.read_text(codex_hooks, strict=False)
                data = json.loads(content) if content.strip() else {}
                if isinstance(data, dict) and _strip_manifest("codex", data):
                    if not data:
                        if not dry_run:
                            os.remove(codex_hooks)
                        actions.append(f"removed {codex_hooks}")
                        # Note: preserve .codex directory to protect active Codex processes
                    else:
                        if not dry_run:
                            textio.write_text(codex_hooks, json.dumps(data, indent=2) + "\n", newline="\n")
                        actions.append(f"cleaned Along hooks from {codex_hooks}")
            except (OSError, ValueError):
                pass

        # 4. Purge .cursor/hooks.json
        cursor_hooks = os.path.join(ctx, ".cursor", "hooks.json")
        if os.path.isfile(cursor_hooks):
            try:
                content = textio.read_text(cursor_hooks, strict=False)
                data = json.loads(content) if content.strip() else {}
                if isinstance(data, dict) and _strip_manifest("cursor", data):
                    keys_left = [k for k in data.keys() if k != "version"]
                    if not keys_left:
                        if not dry_run:
                            os.remove(cursor_hooks)
                        actions.append(f"removed {cursor_hooks}")
                        # Note: preserve .cursor directory to protect active Cursor processes
                    else:
                        if not dry_run:
                            textio.write_text(cursor_hooks, json.dumps(data, indent=2) + "\n", newline="\n")
                        actions.append(f"cleaned Along hooks from {cursor_hooks}")
            except (OSError, ValueError):
                pass

        # 5. Purge .pi/extensions/along-gates.ts
        pi_ext = os.path.join(ctx, ".pi", "extensions", "along-gates.ts")
        if os.path.isfile(pi_ext):
            try:
                content = textio.read_text(pi_ext, strict=False)
                if "alongGatesExtension" in content or "along_hook.py" in content:
                    if not dry_run:
                        os.remove(pi_ext)
                    actions.append(f"removed {pi_ext}")
            except (OSError, ValueError):
                pass

        # 6. Purge OpenCode, DSH, and workaround along_hook.py scripts in consumer repos
        if not repo.is_dev_repo(ctx):
            for oc_name in ("along-gates.js", "along-opencode-plugin.js"):
                oc_plugin = os.path.join(ctx, ".opencode", "plugins", oc_name)
                if os.path.isfile(oc_plugin):
                    try:
                        content = textio.read_text(oc_plugin, strict=False)
                        if "along-gates" in content or "along_hook.py" in content or "AlongPlugin" in content:
                            if not dry_run:
                                os.remove(oc_plugin)
                            actions.append(f"removed {oc_plugin}")
                    except (OSError, ValueError):
                        pass

            dsh_hooks = os.path.join(ctx, ".dsh", DSH_HOOKS_FILE_NAME)
            if os.path.isfile(dsh_hooks):
                try:
                    content = textio.read_text(dsh_hooks, strict=False)
                    data = json.loads(content) if content.strip() else {}
                    if isinstance(data, dict) and _strip_manifest("dsh", data):
                        if not data:
                            if not dry_run:
                                os.remove(dsh_hooks)
                            actions.append(f"removed {dsh_hooks}")
                        else:
                            if not dry_run:
                                textio.write_text(dsh_hooks, json.dumps(data, indent=2) + "\n", newline="\n")
                            actions.append(f"cleaned Along hooks from {dsh_hooks}")
                except (OSError, ValueError):
                    pass

            dsh_patch = os.path.join(ctx, ".dsh", "cordis.patch.yml")
            if os.path.isfile(dsh_patch):
                try:
                    from .. import bootstrap
                    ruamel = bootstrap.require("ruamel.yaml")
                    yaml = ruamel.YAML()
                    yaml.default_flow_style = False
                    content = textio.read_text(dsh_patch, strict=False)
                    if content.strip():
                        try:
                            loaded = yaml.load(content)
                        except ruamel.yaml.YAMLError:
                            loaded = None
                        kept = _without_dsh_bridge(loaded)
                        if kept:
                            if not dry_run:
                                import io
                                buf = io.StringIO()
                                yaml.dump(kept, buf)
                                textio.write_text(dsh_patch, buf.getvalue(), newline="\n")
                            actions.append(f"cleaned along-hooks-bridge from {dsh_patch}")
                        elif kept is not None:
                            if not dry_run:
                                os.remove(dsh_patch)
                            actions.append(f"removed {dsh_patch}")
                except (ImportError, OSError, ValueError, TypeError, KeyError, AttributeError):
                    pass

            for candidate_script in [
                os.path.join(ctx, "scripts", "along_hook.py"),
                os.path.join(ctx, ".along", "scripts", "along_hook.py"),
            ]:
                if os.path.isfile(candidate_script):
                    try:
                        if not dry_run:
                            os.remove(candidate_script)
                        actions.append(f"removed workaround {candidate_script}")
                        s_dir = os.path.dirname(candidate_script)
                        if not dry_run and os.path.isdir(s_dir) and not os.listdir(s_dir):
                            os.rmdir(s_dir)
                            actions.append(f"removed empty directory {s_dir}")
                    except OSError:
                        pass

    return actions


def uninstall_global_hooks(
    homes: Dict[str, str],
    engine_dir: str,
    source_dir: str = "",
    bridge_digests: Optional[Dict[str, str]] = None,
    deleted_files: Sequence[str] = (),
    dry_run: bool = False,
) -> Dict[str, List[str]]:
    """Take Along's hooks out of the provider homes; `removed`, `kept` and `failed`, one line each.

    An entry goes when its `along_hook.py` lies in `engine_dir` (the engine being uninstalled)
    or `source_dir` (the checkout it was installed from), is one of the `deleted_files` this
    uninstall removes, or does not exist: Python exits 2 for a missing script, which Claude Code
    reads as "block the tool". An entry that starts another existing engine stays. A bridge file
    goes when it is the shipped one or has the digest in `bridge_digests` ({manifest key:
    digest}); a changed one stays.

    Every file is read and prepared before the first one is written, so a file that cannot be
    parsed changes nothing anywhere. [bug--uninstall-leaves-runtime-hooks]
    """
    from .. import install

    removed: List[str] = []
    kept: List[str] = []
    failed: List[str] = []
    #: (path, new text or None to delete the file, report line)
    changes: List[Tuple[str, Optional[str], str]] = []

    deleted_hooks = [path for path in deleted_files if path.endswith("/along_hook.py")]

    def drop(command: str) -> bool:
        token = _extract_hook_script_token(command)
        if not token:
            return False
        script = os.path.expanduser(os.path.expandvars(token))
        if not (os.path.isabs(script) or re.match(r"^[A-Za-z]:[/\\]", script)):
            return True  # depends on the folder of the session: never a working global hook
        if any(root and install.under(script, root) for root in (engine_dir, source_dir)):
            return True
        return not os.path.isfile(script) or any(install.same_path(script, path) for path in deleted_hooks)

    def read_if_ours(path: str, marker: "re.Pattern[str]") -> Optional[str]:
        """The text of a file that mentions `marker`; a file without it is not Along's concern."""
        try:
            with open(path, "rb") as handle:
                if not marker.search(handle.read().decode("latin-1")):
                    return None
            return textio.read_text(path).lstrip("\ufeff")
        except FileNotFoundError:
            return None
        except (OSError, UnicodeDecodeError) as exc:
            failed.append(f"{path}: cannot read ({exc})")
            return None

    def prepare_manifest(runtime: str, path: str, own_file: bool = False) -> bool:
        """Plan the change of one JSON manifest; False when hooks stay in an `own_file`."""
        text = read_if_ours(path, _ALONG_HOOK_NAME_RE)
        if text is None:
            return not (own_file and os.path.isfile(path))
        try:
            data = json.loads(text)
        except ValueError as exc:
            failed.append(f"{path}: cannot parse JSON ({exc})")
            return False
        if not isinstance(data, dict):
            failed.append(f"{path}: the top level is not a JSON object")
            return False
        events: List[str] = []
        for event, entries in (_hooks_container(runtime, data) or {}).items():
            for entry in entries if isinstance(entries, list) else ():
                for command in hook_entry_commands(entry):
                    if not runs_along_hook(command):
                        continue
                    if drop(command):
                        events.append(event)
                    else:
                        kept.append(f"{path}: {event} starts another engine ({command})")
        if _strip_manifest(runtime, data, drop):
            delete = own_file and not data
            new_text = None if delete else json.dumps(data, indent=2, ensure_ascii=False) + "\n"
            changes.append((path, new_text, f"{path} ({', '.join(dict.fromkeys(events))})"))
        return not (own_file and data)

    for runtime, name in (("claude", "settings.json"), ("codex", "hooks.json"),
                          ("antigravity", "hooks.json"), ("cursor", "hooks.json")):
        home = homes.get(runtime) or ""
        if home:
            prepare_manifest(runtime, os.path.join(home, name))

    dsh_home = homes.get("dsh") or ""
    profiles_dir = os.path.join(dsh_home, "profiles")
    for profile in sorted(os.listdir(profiles_dir)) if dsh_home and os.path.isdir(profiles_dir) else ():
        folder = os.path.join(profiles_dir, profile)
        unused = prepare_manifest("dsh", os.path.join(folder, DSH_HOOKS_FILE_NAME), own_file=True)
        patch_file = os.path.join(folder, "cordis.patch.yml")
        text = read_if_ours(patch_file, re.compile(re.escape(DSH_BRIDGE_ID)))
        if text is None:
            continue
        if not unused:
            kept.append(f"{patch_file}: {DSH_BRIDGE_ID} still mounts hooks in {DSH_HOOKS_FILE_NAME}")
            continue
        from .. import bootstrap
        ruamel = bootstrap.require("ruamel.yaml")
        yaml = ruamel.YAML()
        yaml.default_flow_style = False
        yaml.preserve_quotes = True
        yaml.width = 4096
        try:
            entries_left = _without_dsh_bridge(yaml.load(text))
        except (ruamel.YAMLError, ValueError, TypeError, KeyError, AttributeError) as exc:
            failed.append(f"{patch_file}: cannot parse YAML ({exc})")
            continue
        if entries_left is None:
            continue
        import io
        buf = io.StringIO()
        yaml.dump(entries_left, buf)
        changes.append((patch_file, buf.getvalue(), f"{patch_file} ({DSH_BRIDGE_ID})"))

    digests = bridge_digests or {}
    template_dirs = (os.path.dirname(os.path.abspath(__file__)),
                     os.path.join(engine_dir, "bin", "alongkit", "hooks"))
    for provider, parts, template in BRIDGE_FILES:
        home = homes.get(provider) or ""
        path = os.path.join(home, *parts)
        if not home or not os.path.isfile(path):
            continue
        if (install.file_digest(path) == digests.get(install.path_key(path))
                or any(install.same_text(path, os.path.join(folder, template)) for folder in template_dirs)):
            changes.append((path, None, path))
        else:
            kept.append(f"{path}: changed since Along wrote it (inactive without an engine)")

    if failed:
        return {"removed": [], "kept": kept, "failed": failed}
    for path, new_text, line in changes:
        if not dry_run:
            try:
                if new_text is None:
                    os.remove(path)
                else:
                    # A linked settings file stays a link: its target is rewritten.
                    textio.write_text(os.path.realpath(path), new_text, newline="\n")
            except OSError as exc:
                failed.append(f"{path}: {exc}")
                break
        removed.append(line)
    return {"removed": removed, "kept": kept, "failed": failed}
