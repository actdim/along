#!/usr/bin/env python3
"""
alongkit.hooks.containment - workspace containment policy for `[gate: workspace-containment]`.

Prose telling an agent to stay inside the repository decays over a long transcript; this
module decides deterministically whether a tool call's path is inside the allowed scope.

Scopes (every path is canonicalized with `os.path.realpath`, so `..` and symlinks cannot
escape, and compared case-insensitively where the filesystem is):

- write: the workspace root (or only its `write_scope` subfolders plus `.along/` when a
  write scope is declared), the system temp dir, the runtime's brain artifacts
  (`~/.gemini/antigravity/brain/<conversation-id>/`), Claude Code project memory
  (`~/.claude/projects/`) and Claude Code plan files (`~/.claude/plans/`).
- read: everything writable, plus declared `allowed_roots`, the main checkout of a git
  worktree, and the global skill/config dirs (`~/.gemini`, `~/.claude`, `~/.codex`,
  `~/.cursor`, `~/.along`), which are read-only.
- never: credential stores in the home directory (`~/.ssh`, `~/.aws`, ...), and third-party
  package-manager caches or runtime shims (`npm-cache`, `_npx`, `~/.npm`, `PNPM_HOME`,
  `~/.codex/packages`, ...), for reads and writes alike.

Configuration sources, merged: the gate entry in `.along/rules/gates.yaml`
(`allowed_roots`, `write_scope`, `on_violation`), the in-progress issue frontmatter
(`allowed_roots`, `write_scope`; written by `along start --allow-root/--write-scope`).
Relative entries resolve against the workspace root.

A write outside scope is always denied. A read outside scope asks in interactive mode and is
denied in autonomous mode (Claude Code `bypassPermissions`, `ALONG_AUTONOMOUS=1`, or
`on_violation: deny`).
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along hook verify   (or: python scripts/along_exec.py hook verify)"
    )

import json
import os
import re
import tempfile
from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .. import frontmatter, hostconfig, repo, session, textio
from . import shellparse
from .adapters.normalize import (
    CONTENT_SEARCH_TOOLS, PATH_SEARCH_TOOLS, SEARCH_TOOLS, SHELL_TOOLS, WRITE_TOOLS,
)
from .models import HookEvent

AUTONOMOUS_ENV = "ALONG_AUTONOMOUS"
#: Claude Code permission modes that run without asking the user.
AUTONOMOUS_PERMISSION_MODES: Tuple[str, ...] = ("bypassPermissions",)
VIOLATION_MODES: Tuple[str, ...] = ("auto", "ask", "deny")

#: Read tools whose path argument is checked (URL/MCP/messaging tools carry no path).
PATH_READ_TOOLS: Tuple[str, ...] = ("view_file", "read_file", "view_image", "list_dir", "list_directory")

#: Keys that name the path a tool touches, across runtimes.
PATH_ARG_KEYS: Tuple[str, ...] = (
    "TargetFile", "target_file", "file_path", "FilePath", "Path", "notebook_path", "path",
    "AbsolutePath", "DirectoryPath", "SearchDirectory", "SearchPath", "Directory", "filename",
)
CWD_ARG_KEYS: Tuple[str, ...] = ("Cwd", "cwd", "working_directory", "WorkingDirectory")
COMMAND_ARG_KEYS: Tuple[str, ...] = ("CommandLine", "command", "cmd")
#: Explicit read commands inspected narrowly for package-cache and credential-store paths.
SHELL_READ_COMMANDS = frozenset({
    "cat", "type", "gc", "get-content", "head", "tail", "less", "more", "bat",
    "sed", "awk", "grep", "rg", "findstr", "sls", "select-string", "strings",
    "xxd", "od",
})
_PATH_VALUE_FLAGS = frozenset({"-path", "-literalpath", "-filepath"})
_SHELL_ENV_VARS = frozenset({"LOCALAPPDATA", "APPDATA", "HOME", "USERPROFILE", "PNPM_HOME"})
_WIN_PCT_ENV_RE = re.compile(r"%([A-Za-z_][A-Za-z0-9_]*)%")
_PS_ENV_RE = re.compile(r"\$env:([A-Za-z_][A-Za-z0-9_]*)", re.IGNORECASE)
_POSIX_ENV_RE = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)(?![A-Za-z0-9_])")

#: Home-relative global dirs readable by default (skills, rules, installed engines).
GLOBAL_READ_DIRS: Tuple[str, ...] = (".gemini", ".claude", ".codex", ".cursor", ".along")
#: Home-relative credential stores that are never readable.
SECRET_DIRS: Tuple[str, ...] = (
    ".ssh", ".aws", ".gnupg", ".azure", ".kube", ".docker", ".config/gcloud",
    ".netrc", ".git-credentials", ".npmrc", ".pypirc",
)
BRAIN_DIR = (".gemini", "antigravity", "brain")
CLAUDE_PROJECTS_DIR = (".claude", "projects")
#: Claude Code plan mode writes its plan here [bug--runtime-plan-dir-containment].
CLAUDE_PLANS_DIR = (".claude", "plans")

_GLOB_CHARS = re.compile(r"[*?\[{]")


def canonical(path: str, base: Optional[str] = None) -> str:
    """Absolute, symlink-free, `..`-free path; relative paths resolve against `base`."""
    expanded = os.path.expanduser(str(path))
    if not os.path.isabs(expanded) and base:
        expanded = os.path.join(base, expanded)
    return os.path.normcase(os.path.realpath(expanded))


def is_within(path: str, root: str) -> bool:
    """True when canonical `path` equals or lies under canonical `root`."""
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:          # different drives on Windows
        return False


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value if str(v).strip()]
    return []


def _is_unsafe_write_root(canon_path: str, home_dir: str) -> bool:
    """True when `canon_path` is the home directory, an ancestor of home, or a filesystem root."""
    if not canon_path:
        return True
    if os.path.dirname(canon_path) == canon_path:
        return True
    home_canon = canonical(home_dir)
    if is_within(home_canon, canon_path):
        return True
    return False


def _harness_write_roots(runtime: Optional[str], home_dir: str) -> List[str]:
    """Runtime-scoped user-level writable directories (never repo-local files).

    - `claude`: `~/.claude/settings.json` -> `permissions.additionalDirectories`
    - `codex`: `~/.codex/config.toml` -> `sandbox_workspace_write.writable_roots` (via stdlib `tomllib`)
    """
    rt = (runtime or "").strip().lower()
    raw_dirs: List[str] = []
    if rt in ("claude", "claudecode", "claude-code"):
        settings_path = os.path.join(home_dir, ".claude", "settings.json")
        if os.path.isfile(settings_path):
            try:
                data = json.loads(textio.read_text(settings_path, strict=False))
                if isinstance(data, dict):
                    perms = data.get("permissions")
                    if isinstance(perms, dict):
                        raw_dirs.extend(_as_list(perms.get("additionalDirectories")))
            except (OSError, ValueError, TypeError):
                pass
    elif rt in ("codex", "openaicodex", "openai-codex", "openai"):
        config_path = os.path.join(home_dir, ".codex", "config.toml")
        if os.path.isfile(config_path):
            try:
                import tomllib
            except ImportError:
                tomllib = None  # Python 3.10 fallback until task--require-python-311 lands
            if tomllib is not None:
                try:
                    with open(config_path, "rb") as fh:
                        data = tomllib.load(fh)
                    if isinstance(data, dict):
                        sww = data.get("sandbox_workspace_write")
                        if isinstance(sww, dict):
                            raw_dirs.extend(_as_list(sww.get("writable_roots")))
                except (OSError, ValueError, TypeError):
                    pass
    out: List[str] = []
    for item in raw_dirs:
        s = item.strip()
        if s and (s.startswith("~") or os.path.isabs(s)):
            out.append(canonical(s))
    return out


def _env_lookup(env: Mapping[str, str], key: str) -> str:
    """Case-insensitive lookup returning a stripped string, or ''."""
    if key in env:
        val = env.get(key)
        return val.strip() if isinstance(val, str) else ""
    key_lower = key.lower()
    for k, val in env.items():
        if isinstance(k, str) and k.lower() == key_lower and isinstance(val, str):
            return val.strip()
    return ""


def package_cache_roots(
    home_dir: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    workspace_root: Optional[str] = None,
) -> List[str]:
    """Canonical third-party package-manager cache and runtime shim roots (no subprocesses).

    Drops any root that contains `workspace_root` so a repo living inside a cache-like
    directory is never locked out of itself.
    """
    env_map: Mapping[str, str] = os.environ if env is None else env
    home = home_dir or _env_lookup(env_map, "HOME") or _env_lookup(env_map, "USERPROFILE") or os.path.expanduser("~")
    candidates: List[str] = []

    npm_cache = _env_lookup(env_map, "npm_config_cache")
    if npm_cache:
        candidates.append(npm_cache)

    local_app_data = _env_lookup(env_map, "LOCALAPPDATA")
    if local_app_data:
        candidates.append(os.path.join(local_app_data, "npm-cache"))
        candidates.append(os.path.join(local_app_data, "pnpm"))
    elif os.name == "nt" and home:
        candidates.append(os.path.join(home, "AppData", "Local", "npm-cache"))
        candidates.append(os.path.join(home, "AppData", "Local", "pnpm"))

    app_data = _env_lookup(env_map, "APPDATA")
    if app_data:
        candidates.append(os.path.join(app_data, "npm-cache"))
    elif os.name == "nt" and home:
        candidates.append(os.path.join(home, "AppData", "Roaming", "npm-cache"))

    pnpm_home = _env_lookup(env_map, "PNPM_HOME")
    if pnpm_home:
        candidates.append(pnpm_home)

    pnpm_store = _env_lookup(env_map, "npm_config_store_dir")
    if pnpm_store:
        candidates.append(pnpm_store)

    if home:
        candidates.extend([
            os.path.join(home, ".npm"),
            os.path.join(home, ".local", "share", "pnpm"),
            os.path.join(home, "Library", "pnpm"),
            os.path.join(home, ".pnpm-store"),
            os.path.join(home, ".codex", "packages"),
        ])

    ws_canon = canonical(workspace_root) if workspace_root else ""
    out: List[str] = []
    seen = set()
    for raw in candidates:
        cand = canonical(raw)
        if cand in seen:
            continue
        if ws_canon and is_within(ws_canon, cand):
            continue
        seen.add(cand)
        out.append(cand)
    return out


@dataclass
class ContainmentPolicy:
    root: str                                   # canonical workspace root
    write_roots: List[str] = field(default_factory=list)
    read_roots: List[str] = field(default_factory=list)
    denied_roots: List[str] = field(default_factory=list)
    package_cache_roots: List[str] = field(default_factory=list)
    write_scope: List[str] = field(default_factory=list)   # empty: whole workspace
    on_violation: str = "auto"
    builtin_write_roots: List[str] = field(default_factory=list)
    write_denied_roots: List[str] = field(default_factory=list)

    def can_write(self, path: str) -> bool:
        path = canonical(path)
        if any(is_within(path, d) for d in self.denied_roots):
            return False
        if any(is_within(path, c) for c in self.package_cache_roots):
            return False
        if is_within(path, self.root):
            if not self.write_scope:
                return True
            return any(is_within(path, s) for s in self.write_scope)
        if any(is_within(path, b) for b in self.builtin_write_roots):
            return True
        if any(is_within(path, wd) for wd in self.write_denied_roots):
            return False
        return any(is_within(path, w) for w in self.write_roots)

    def can_read(self, path: str) -> bool:
        path = canonical(path)
        if any(is_within(path, d) for d in self.denied_roots):
            return False
        if any(is_within(path, c) for c in self.package_cache_roots):
            return False
        if is_within(path, self.root):
            return True
        return any(
            is_within(path, r)
            for r in self.builtin_write_roots + self.write_roots + self.read_roots
        )

    def is_secret(self, path: str) -> bool:
        return any(is_within(path, d) for d in self.denied_roots)

    def is_package_cache(self, path: str) -> bool:
        canon = canonical(path)
        return any(is_within(canon, c) for c in self.package_cache_roots)


def _worktree_main_checkout(root: str) -> Optional[str]:
    """In a git worktree `.git` is a file `gitdir: <main>/.git/worktrees/<name>`."""
    dot_git = os.path.join(root, ".git")
    if not os.path.isfile(dot_git):
        return None
    try:
        line = textio.read_text(dot_git, strict=False).strip()
    except (OSError, UnicodeDecodeError):
        return None
    if not line.startswith("gitdir:"):
        return None
    gitdir = canonical(line[len("gitdir:"):].strip(), root)
    parts = gitdir.split(os.sep)
    if "worktrees" in parts:
        idx = len(parts) - 1 - parts[::-1].index("worktrees")
        common = os.sep.join(parts[:idx])       # <main>/.git
        return os.path.dirname(common)
    return None


def issue_scope(repo_root: str, session_key: Optional[str] = None) -> Tuple[List[str], List[str]]:
    """(allowed_roots, write_scope) declared by the session's issue, else by in-progress issues.

    A session bound to an issue of a subproject context reads that issue in its own context;
    its relative entries resolve against that context, and a declared write scope always keeps
    the issue's own context writable. [bug--subproject-model-overdetection] REQ-8
    """
    ctx, active = session.resolve_bound(repo_root, session_key)
    roots: List[str] = []
    scope: List[str] = []

    # Extra working directories registered in host session binding or blackboard state
    # [bug--engine-atomicity-and-gate-resilience] REQ-7
    if session_key:
        binding = session.load_binding(repo_root, session_key)
        if binding:
            extra_dirs = (
                _as_list(binding.get("extra_working_dirs"))
                + _as_list(binding.get("working_directories"))
                + _as_list(binding.get("read_roots"))
                + _as_list(binding.get("allowed_roots"))
            )
            roots += [canonical(p, ctx) for p in extra_dirs]

    if active:
        state = session.load_state(ctx, active)
        if state:
            extra_dirs = (
                _as_list(state.get("extra_working_dirs"))
                + _as_list(state.get("working_directories"))
                + _as_list(state.get("read_roots"))
                + _as_list(state.get("allowed_roots"))
            )
            roots += [canonical(p, ctx) for p in extra_dirs]
            extra_writes = _as_list(state.get("extra_write_scope") or state.get("write_scope"))
            scope += [canonical(p, ctx) for p in extra_writes]

    for env_key in ("ALONG_EXTRA_WORKING_DIRS", "ALONG_READ_ROOTS", "ALONG_ALLOWED_ROOTS"):
        env_roots = os.environ.get(env_key)
        if env_roots:
            roots += [canonical(p.strip(), ctx) for p in env_roots.split(os.pathsep) if p.strip()]

    issues_dir = os.path.join(repo.state_dir(ctx), "ISSUES")
    if os.path.isdir(issues_dir):
        try:
            entries = sorted(e for e in os.listdir(issues_dir) if e.endswith(".md"))
        except OSError:
            entries = []
        for name in entries:
            stem = name[:-3]
            if active and stem != active and stem.split("--", 1)[-1] != active:
                continue
            try:
                mapping, _body, _err = frontmatter.try_parse(
                    textio.read_text(os.path.join(issues_dir, name), strict=False))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if not mapping or mapping.get("status") != "in-progress":
                continue
            roots += [canonical(p, ctx) for p in _as_list(mapping.get("read_roots")) + _as_list(mapping.get("allowed_roots"))]
            scope += [canonical(p, ctx) for p in _as_list(mapping.get("write_scope"))]
    if scope:
        if canonical(ctx) != canonical(repo_root):
            scope.append(canonical(ctx))
        # Extend an already-declared write scope with session scope (never narrow an empty scope).
        broot = session.binding_root(repo_root)
        sess_scope = session.load_session_scope(repo_root, session_key)
        for p in sess_scope.paths:
            cp = canonical(p, broot)
            if cp not in scope:
                scope.append(cp)
        for scope_ctx, _scope_slug in session.scope_issue_contexts(repo_root, session_key):
            cp = canonical(scope_ctx)
            if cp not in scope:
                scope.append(cp)
    return roots, scope


def session_write_roots(repo_root: str, session_key: Optional[str] = None) -> List[str]:
    """Explicit external `write_roots` from session binding/state and `ALONG_WRITE_ROOTS`.

    Never reads `write_roots` from issue frontmatter (anti-self-escalation boundary).
    """
    ctx, active = session.resolve_bound(repo_root, session_key)
    writes: List[str] = []
    if session_key:
        binding = session.load_binding(repo_root, session_key)
        if binding:
            writes += [canonical(p, ctx) for p in _as_list(binding.get("write_roots"))]
    if active:
        state = session.load_state(ctx, active)
        if state:
            writes += [canonical(p, ctx) for p in _as_list(state.get("write_roots"))]
    env_writes = os.environ.get("ALONG_WRITE_ROOTS")
    if env_writes:
        writes += [canonical(p.strip(), ctx) for p in env_writes.split(os.pathsep) if p.strip()]
    return writes


def build_policy(repo_root: str, options: Optional[Dict[str, Any]] = None,
                 conversation_id: Optional[str] = None, home: Optional[str] = None,
                 temp_dir: Optional[str] = None,
                 session_key: Optional[str] = None,
                 workspace_roots: Optional[Sequence[str]] = None,
                 runtime: Optional[str] = None,
                 env: Optional[Mapping[str, str]] = None) -> ContainmentPolicy:
    """Policy from built-in defaults, host config, harness roots, gate options, and the bound issue."""
    opts = options or {}
    root = canonical(repo_root)
    home_dir = home or os.path.expanduser("~")
    issue_roots, issue_write = issue_scope(repo_root, session_key)

    inherit_host_opt = opts.get("inherit_host")
    inherit_override = False if inherit_host_opt is False else None
    host_global_dir = os.path.join(home_dir, ".along") if home else None
    host_read_roots, host_write_roots, _inherit = hostconfig.resolve_repo_containment(
        root,
        global_dir=host_global_dir,
        inherit_host_override=inherit_override,
    )

    brain = os.path.join(home_dir, *BRAIN_DIR)
    if conversation_id:
        brain = os.path.join(brain, conversation_id)
    builtin_write_roots = [
        canonical(temp_dir or tempfile.gettempdir()),
        canonical(brain),
        canonical(os.path.join(home_dir, *CLAUDE_PROJECTS_DIR)),
        canonical(os.path.join(home_dir, *CLAUDE_PLANS_DIR)),
    ]

    raw_write_roots: List[str] = []
    raw_write_roots += [canonical(p) for p in host_write_roots]
    raw_write_roots += session_write_roots(repo_root, session_key)
    for ws_dir in (workspace_roots or ()):
        if isinstance(ws_dir, str) and ws_dir.strip():
            raw_write_roots.append(canonical(ws_dir, root))
    raw_write_roots += _harness_write_roots(runtime, home_dir)

    write_roots: List[str] = []
    seen_writes = set()
    for cand in raw_write_roots:
        if cand in seen_writes or _is_unsafe_write_root(cand, home_dir):
            continue
        seen_writes.add(cand)
        write_roots.append(cand)

    global_read_dirs = [canonical(os.path.join(home_dir, d)) for d in GLOBAL_READ_DIRS]
    read_roots = list(global_read_dirs)
    main = _worktree_main_checkout(root)
    if main:
        read_roots.append(canonical(main))
    read_roots += [canonical(p) for p in host_read_roots]
    opt_read_roots = _as_list(opts.get("read_roots")) + _as_list(opts.get("allowed_roots"))
    read_roots += [canonical(p, root) for p in opt_read_roots + issue_roots]

    declared_scope = _as_list(opts.get("write_scope")) + issue_write
    write_scope: List[str] = []
    if declared_scope:
        write_scope = [canonical(p, root) for p in declared_scope]
        write_scope.append(canonical(repo.state_dir(root)))

    mode = str(opts.get("on_violation", "auto")).strip().lower()
    denied = [canonical(os.path.join(home_dir, d)) for d in SECRET_DIRS]
    is_along_repo = os.path.isfile(os.path.join(root, "skills", "along-init", "protocol.md")) and \
                    os.path.isdir(os.path.join(root, "scripts", "alongkit"))
    if not is_along_repo:
        denied.append(canonical(os.path.join(home_dir, ".along", "bin")))
        denied.append(canonical(os.path.join(root, ".along", "bin")))
        engine_dir = ((os.environ if env is None else env).get("ALONG_ENGINE_DIR") or "").strip()
        if engine_dir:
            denied.append(canonical(os.path.join(engine_dir, "bin")))

    cache_roots = package_cache_roots(home_dir, os.environ if env is None else env, workspace_root=root)

    return ContainmentPolicy(
        root=root,
        write_roots=write_roots,
        read_roots=read_roots,
        denied_roots=denied,
        package_cache_roots=cache_roots,
        write_scope=write_scope,
        on_violation=mode if mode in VIOLATION_MODES else "auto",
        builtin_write_roots=builtin_write_roots,
        write_denied_roots=global_read_dirs,
    )


def is_autonomous(event: HookEvent, policy: Optional[ContainmentPolicy] = None,
                  repo_root: Optional[str] = None) -> bool:
    """Autonomous runs get DENY instead of ASK (no user to ask)."""
    if policy is not None and policy.on_violation == "deny":
        return True
    if policy is not None and policy.on_violation == "ask":
        return False
    if os.environ.get(AUTONOMOUS_ENV, "").strip().lower() in ("1", "true", "yes"):
        return True
    if os.environ.get("ALONG_PROFILE", "").strip().lower() == "autonomous":
        return True
    payload = event.raw_payload or {}
    if str(payload.get("permission_mode") or "") in AUTONOMOUS_PERMISSION_MODES:
        return True
    from .. import profiles
    try:
        root = repo_root or event.workspace_root or repo.find_repo_root()
        if profiles.resolve_active_profile(root) == profiles.PROFILE_AUTONOMOUS:
            return True
    except (OSError, ValueError, KeyError, AttributeError):
        pass
    return False


def _glob_base(pattern: str) -> Optional[str]:
    """Directory prefix of an absolute glob pattern (`C:/x/**/*.py` -> `C:/x`)."""
    expanded = os.path.expanduser(pattern)
    if not os.path.isabs(expanded):
        return None
    match = _GLOB_CHARS.search(expanded)
    prefix = expanded[:match.start()] if match else expanded
    return os.path.dirname(prefix) if match else prefix


def touched_paths(event: HookEvent) -> List[Tuple[str, str]]:
    """(access, raw path) pairs a tool call touches: access is `write`, `read` or `cwd`."""
    args = event.tool_args or {}
    tool = event.tool_name
    out: List[Tuple[str, str]] = []
    seen = set()
    if tool in SHELL_TOOLS:
        for key in CWD_ARG_KEYS:
            if args.get(key):
                out.append(("cwd", str(args[key])))
                break
        for list_key in ("TargetFiles", "target_files"):
            values = args.get(list_key)
            if isinstance(values, (list, tuple)):
                for item in values:
                    if isinstance(item, str) and item.strip() and item not in seen:
                        seen.add(item)
                        out.append(("write", item))
        return out
    if tool in WRITE_TOOLS:
        access = "write"
    elif tool in SEARCH_TOOLS or tool in PATH_READ_TOOLS:
        access = "read"
    else:
        return out
    for key in PATH_ARG_KEYS:
        value = args.get(key)
        if isinstance(value, str) and value.strip() and value not in seen:
            seen.add(value)
            out.append((access, value))
    if tool in WRITE_TOOLS:
        for list_key in ("TargetFiles", "target_files"):
            values = args.get(list_key)
            if isinstance(values, (list, tuple)):
                for item in values:
                    if isinstance(item, str) and item.strip() and item not in seen:
                        seen.add(item)
                        out.append((access, item))
    if tool in PATH_SEARCH_TOOLS:
        globs = [args.get("pattern"), args.get("Pattern")]
    elif tool in CONTENT_SEARCH_TOOLS:
        globs = []
        for key in ("glob", "Glob", "Includes"):
            value = args.get(key)
            globs.extend(value if isinstance(value, (list, tuple)) else [value])
    else:
        globs = []
    for raw in globs:
        if not isinstance(raw, str):
            continue
        base = _glob_base(raw)
        if base and base not in seen:
            seen.add(base)
            out.append(("read", base))
    return out


def _expand_env_refs(raw: str, env: Mapping[str, str]) -> str:
    """Expand `~` and `%VAR%` / `$env:VAR` / `$VAR` forms of known cache/home env vars."""
    text = raw
    used_win_ref = False

    def _replace(match: re.Match[str], win_style: bool = False) -> str:
        nonlocal used_win_ref
        name = match.group(1)
        if name.upper() not in _SHELL_ENV_VARS:
            return match.group(0)
        val = _env_lookup(env, name)
        if not val:
            return match.group(0)
        if win_style:
            used_win_ref = True
        return val

    text = _WIN_PCT_ENV_RE.sub(lambda m: _replace(m, win_style=True), text)
    text = _PS_ENV_RE.sub(lambda m: _replace(m, win_style=True), text)
    text = _POSIX_ENV_RE.sub(lambda m: _replace(m, win_style=False), text)

    if used_win_ref and os.sep == "/":
        text = text.replace("\\", "/")

    if text == "~" or text.startswith(("~/", "~\\")):
        home = _env_lookup(env, "HOME") or _env_lookup(env, "USERPROFILE")
        if home:
            rest = text[2:]
            if os.sep == "/":
                rest = rest.replace("\\", "/")
            text = os.path.join(home, rest) if rest else home
    return text


def shell_read_paths(event: HookEvent, env: Optional[Mapping[str, str]] = None) -> List[str]:
    """Candidate path arguments from explicit read commands in `SHELL_TOOLS`.

    Fails open (returns `[]` or skips a segment) when a command cannot be parsed cleanly or
    contains a command substitution (`SUBST`).
    """
    if event.tool_name not in SHELL_TOOLS:
        return []
    args = event.tool_args or {}
    command = ""
    for key in COMMAND_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            command = val
            break
    if not command:
        return []
    segments = shellparse.split_segments(command)
    if segments is None:
        return []
    env_map: Mapping[str, str] = os.environ if env is None else env
    eff_cwd = ""
    for key in CWD_ARG_KEYS:
        val = args.get(key)
        if isinstance(val, str) and val.strip():
            eff_cwd = val.strip()
            break

    out: List[str] = []
    seen = set()
    for seg in segments:
        seg_words = shellparse.words(seg)
        if not seg_words:
            continue
        cmd_name = seg_words[0].replace("\\", "/").rsplit("/", 1)[-1].lower()
        if cmd_name.endswith(".exe"):
            cmd_name = cmd_name[:-4]
        if cmd_name not in SHELL_READ_COMMANDS:
            continue
        if any(w == shellparse.SUBSTITUTION for w in seg_words):
            continue
        candidates: List[str] = []
        idx = 1
        while idx < len(seg_words):
            word = seg_words[idx]
            if word.lower() in _PATH_VALUE_FLAGS:
                if idx + 1 < len(seg_words):
                    candidates.append(seg_words[idx + 1])
                    idx += 2
                    continue
                idx += 1
                continue
            if word.startswith("-"):
                idx += 1
                continue
            candidates.append(word)
            idx += 1
        for cand in candidates:
            if not cand or "\x00" in cand:
                continue
            expanded = _expand_env_refs(cand, env_map)
            if not expanded or "\x00" in expanded:
                continue
            if eff_cwd and not os.path.isabs(expanded) and not expanded.startswith("~"):
                expanded = os.path.join(eff_cwd, expanded)
            if expanded not in seen:
                seen.add(expanded)
                out.append(expanded)
    return out


def violations(event: HookEvent, policy: ContainmentPolicy, base: Optional[str] = None,
               env: Optional[Mapping[str, str]] = None) -> List[Tuple[str, str]]:
    """(access, canonical path) pairs outside the policy."""
    anchor = base or policy.root
    bad: List[Tuple[str, str]] = []
    for access, raw in touched_paths(event):
        path = canonical(raw, anchor)
        allowed = policy.can_write(path) if access == "write" else policy.can_read(path)
        if not allowed:
            bad.append((access, path))
    for raw in shell_read_paths(event, env=env):
        path = canonical(raw, anchor)
        if policy.is_package_cache(path) or policy.is_secret(path):
            bad.append(("shell-read", path))
    return bad


__all__: Sequence[str] = (
    "COMMAND_ARG_KEYS", "ContainmentPolicy", "SHELL_READ_COMMANDS", "build_policy",
    "canonical", "is_within", "is_autonomous", "issue_scope", "package_cache_roots",
    "session_write_roots", "shell_read_paths", "touched_paths", "violations",
    "AUTONOMOUS_ENV",
)
