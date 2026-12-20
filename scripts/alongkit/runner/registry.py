#!/usr/bin/env python3
"""
alongkit.runner.registry - Single data-driven registry of Along runtime specs.

`RUNNER_MAP`, `ORCHESTRATOR_RUNTIMES`, `VALID_RUNTIMES`, and `_get_runner_class`
derive from `REGISTRY`. `inference_api` delegates dynamically to
`inference.RUNTIME_API_MAP` instead of copying it.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

from dataclasses import dataclass
import os
import re
import shutil
import sys
from typing import Any, Dict, Mapping, Optional, Tuple, Type

from .. import proc, runtime_home
from .antigravity import AntigravityRunner
from .base import BaseRunner
from .claude import ClaudeCodeRunner
from .codex import CodexRunner
from .deepseek import DeepSeekHarnessRunner
from .generic import GenericCliRunner
from .opencode import OpenCodeRunner
from .pi import PiRunner


@dataclass(frozen=True)
class RuntimeSpec:
    """Data-driven specification for one supported agent runtime."""

    canonical_name: str
    aliases: Tuple[str, ...]
    default_transport: str
    acp_command: Tuple[str, ...]
    acp_pinned_package: Optional[str]
    hook_runtime: str
    oneshot_runner_cls: Optional[Type[BaseRunner]]
    preflight_binary: str
    role_modes: Mapping[str, Tuple[str, ...]]
    min_versions: Mapping[str, str]
    ide_runner_cls: Optional[Type[BaseRunner]] = None

    @property
    def inference_api(self) -> Optional[str]:
        """Read wire API dynamically from `inference.RUNTIME_API_MAP` (single source of truth)."""
        from .. import inference as inference_mod

        return inference_mod.RUNTIME_API_MAP.get(self.canonical_name)

    @property
    def pinned_version(self) -> Optional[str]:
        """Version suffix of `acp_pinned_package` (for conformance handshake checks)."""
        if not self.acp_pinned_package:
            return None
        if "@" not in self.acp_pinned_package:
            return self.acp_pinned_package
        return self.acp_pinned_package.rsplit("@", 1)[-1]


REGISTRY: Tuple[RuntimeSpec, ...] = (
    RuntimeSpec(
        canonical_name="claude",
        aliases=("claude", "claude-code"),
        default_transport="acp",
        acp_command=("npx", "-y", "@agentclientprotocol/claude-agent-acp@0.117.1"),
        acp_pinned_package="@agentclientprotocol/claude-agent-acp@0.117.1",
        hook_runtime="claude",
        oneshot_runner_cls=ClaudeCodeRunner,
        preflight_binary="npx",
        role_modes={
            "scout": ("plan", "read-only"),
            "architect": ("plan", "read-only"),
            "reviewer": ("plan", "read-only"),
            "implementer": ("acceptEdits", "auto"),
        },
        min_versions={},
    ),
    RuntimeSpec(
        canonical_name="codex",
        aliases=("codex",),
        default_transport="oneshot",
        acp_command=("npx", "-y", "@agentclientprotocol/codex-acp@2.14.0"),
        acp_pinned_package="@agentclientprotocol/codex-acp@2.14.0",
        hook_runtime="codex",
        oneshot_runner_cls=CodexRunner,
        preflight_binary="npx",
        role_modes={
            "scout": ("read-only", "plan"),
            "architect": ("read-only", "plan"),
            "reviewer": ("read-only", "plan"),
            "implementer": ("workspace-write",),
        },
        min_versions={"node": "22.15"},
    ),
    RuntimeSpec(
        canonical_name="dsh",
        aliases=("deepseek", "deepseek-harness", "dsh"),
        default_transport="oneshot",
        acp_command=(),
        acp_pinned_package=None,
        hook_runtime="dsh",
        oneshot_runner_cls=DeepSeekHarnessRunner,
        preflight_binary="dsh",
        role_modes={},
        min_versions={},
    ),
    RuntimeSpec(
        canonical_name="opencode",
        aliases=("opencode",),
        default_transport="acp",
        acp_command=("opencode", "acp"),
        acp_pinned_package="opencode@2.4.2",
        hook_runtime="opencode",
        oneshot_runner_cls=OpenCodeRunner,
        preflight_binary="opencode",
        role_modes={
            "scout": ("plan",),
            "architect": ("plan",),
            "reviewer": ("plan",),
            "implementer": ("build",),
        },
        min_versions={"opencode": "2.3.2"},
    ),
    RuntimeSpec(
        canonical_name="pi",
        aliases=("pi",),
        default_transport="oneshot",
        acp_command=(),
        acp_pinned_package=None,
        hook_runtime="pi",
        oneshot_runner_cls=PiRunner,
        preflight_binary="pi",
        role_modes={},
        min_versions={},
    ),
    RuntimeSpec(
        canonical_name="generic",
        aliases=("generic",),
        default_transport="oneshot",
        acp_command=(),
        acp_pinned_package=None,
        hook_runtime="generic",
        oneshot_runner_cls=GenericCliRunner,
        preflight_binary="bash",
        role_modes={},
        min_versions={},
    ),
    RuntimeSpec(
        canonical_name="antigravity",
        aliases=("antigravity", "agy"),
        default_transport="acp",
        acp_command=("agy", "acp"),
        acp_pinned_package="agy@1.5.27",
        hook_runtime="antigravity",
        oneshot_runner_cls=None,
        preflight_binary="agy",
        role_modes={
            "scout": ("plan",),
            "architect": ("plan",),
            "reviewer": ("plan",),
            "implementer": ("accept-edits", "auto"),
        },
        min_versions={},
        ide_runner_cls=AntigravityRunner,
    ),
)


def get_spec(name: Optional[str]) -> Optional[RuntimeSpec]:
    """Resolve a runtime canonical name or alias to its `RuntimeSpec`, or None."""
    key = str(name or "").strip().lower()
    if not key:
        return None
    for spec in REGISTRY:
        if key == spec.canonical_name or key in spec.aliases:
            return spec
    return None


def oneshot_runner_map() -> Dict[str, Type[BaseRunner]]:
    """Build the ordered name -> runner class mapping for oneshot-capable runtimes."""
    out: Dict[str, Type[BaseRunner]] = {}
    for spec in REGISTRY:
        if spec.oneshot_runner_cls is None:
            continue
        for alias in spec.aliases:
            out[alias] = spec.oneshot_runner_cls
    return out


def oneshot_runtime_names() -> Tuple[str, ...]:
    """Ordered tuple of runtime names/aliases that expose a oneshot runner."""
    return tuple(oneshot_runner_map().keys())


def all_runtime_names() -> Tuple[str, ...]:
    """Ordered tuple of all runtime names/aliases across the registry."""
    seen: list[str] = []
    for spec in REGISTRY:
        for alias in spec.aliases:
            if alias not in seen:
                seen.append(alias)
        if spec.canonical_name not in seen:
            seen.append(spec.canonical_name)
    return tuple(seen)


VALID_TRANSPORTS: Tuple[str, ...] = ("acp", "oneshot")
_VERSION_RE = re.compile(r"(\d+)\.(\d+)(?:\.(\d+))?")


def _parse_version_tuple(raw: str) -> Optional[Tuple[int, int, int]]:
    m = _VERSION_RE.search(str(raw or ""))
    if not m:
        return None
    return (int(m.group(1)), int(m.group(2)), int(m.group(3) or 0))


def _probe_binary_version(binary: str, args: Tuple[str, ...] = ("--version",)) -> Optional[str]:
    resolved = shutil.which(binary)
    if not resolved:
        return None
    res = proc.run_capture([resolved, *args], timeout=10)
    combined = f"{res.stdout or ''}\n{res.stderr or ''}".strip()
    m = _VERSION_RE.search(combined)
    return m.group(0) if m else None


def _effective_default_transport(spec: RuntimeSpec) -> str:
    if spec.canonical_name == "codex":
        return "acp" if runtime_home.CODEX_ACP_HOOKS_TRUSTED else "oneshot"
    return spec.default_transport


def _repo_runtime_transport(spec: RuntimeSpec, repo_cfg: Any) -> Optional[str]:
    if repo_cfg is None:
        return None
    raw_map = getattr(repo_cfg, "raw", None)
    if isinstance(raw_map, Mapping):
        runtimes = raw_map.get("runtimes")
    elif isinstance(repo_cfg, Mapping):
        runtimes = repo_cfg.get("runtimes")
    else:
        return None
    if not isinstance(runtimes, Mapping):
        return None
    for key in (spec.canonical_name, *spec.aliases):
        entry = runtimes.get(key)
        if isinstance(entry, Mapping) and entry.get("transport") is not None:
            return str(entry.get("transport"))
        if isinstance(entry, str) and entry.strip():
            return entry
    return None


def select_transport(
    runtime: str,
    *,
    cli: Optional[str] = None,
    stage: Optional[Mapping[str, Any]] = None,
    role_cfg: Optional[Mapping[str, Any]] = None,
    repo_cfg: Any = None,
) -> str:
    """Resolve transport ('acp' | 'oneshot'): CLI > stage/role > repo runtimes.<name>.transport > default."""
    spec = get_spec(runtime)
    if spec is None:
        raise ValueError(f"Unknown runtime '{runtime}'")

    chosen: Optional[str] = None
    if cli is not None and str(cli).strip():
        chosen = str(cli).strip().lower()
    elif isinstance(stage, Mapping) and stage.get("transport") is not None and str(stage.get("transport")).strip():
        chosen = str(stage["transport"]).strip().lower()
    elif isinstance(role_cfg, Mapping) and role_cfg.get("transport") is not None and str(role_cfg.get("transport")).strip():
        chosen = str(role_cfg["transport"]).strip().lower()
    else:
        repo_t = _repo_runtime_transport(spec, repo_cfg)
        if repo_t is not None and str(repo_t).strip():
            chosen = str(repo_t).strip().lower()
        else:
            chosen = _effective_default_transport(spec)

    if chosen not in VALID_TRANSPORTS:
        raise ValueError("transport must be acp or oneshot")
    return chosen


def preflight_acp(spec: RuntimeSpec, *, repo_root: Optional[str] = None) -> Optional[str]:
    """Return None when ACP can run for `spec`, else a human-readable reason string."""
    _ = repo_root
    if not spec.acp_command:
        return f"runtime '{spec.canonical_name}' does not support ACP"
    if spec.canonical_name == "antigravity" and sys.platform != "win32":
        return "agy acp is BLOCKED on this OS (Windows host only)"
    if spec.canonical_name == "codex" and not runtime_home.CODEX_ACP_HOOKS_TRUSTED:
        return "codex-acp user hooks are not trusted (CODEX_ACP_HOOKS_TRUSTED is False)"

    if not shutil.which(spec.preflight_binary):
        return f"'{spec.preflight_binary}' not found on PATH"

    for dep_bin, min_ver_str in spec.min_versions.items():
        min_tuple = _parse_version_tuple(min_ver_str)
        if min_tuple is None:
            continue
        if not shutil.which(dep_bin):
            return f"'{dep_bin}' not found on PATH (requires >= {min_ver_str})"
        found_str = _probe_binary_version(dep_bin)
        if found_str is None:
            return f"could not detect '{dep_bin}' version (requires >= {min_ver_str})"
        found_tuple = _parse_version_tuple(found_str)
        if found_tuple is None or found_tuple < min_tuple:
            return f"{dep_bin} {found_str} < required {min_ver_str}"

    if spec.canonical_name == "claude" and os.name != "nt" and not shutil.which("python3"):
        return "python3 not found on PATH for POSIX Along hook command"

    return None


__all__ = [
    "REGISTRY",
    "RuntimeSpec",
    "VALID_TRANSPORTS",
    "all_runtime_names",
    "get_spec",
    "oneshot_runner_map",
    "oneshot_runtime_names",
    "preflight_acp",
    "select_transport",
]
