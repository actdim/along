#!/usr/bin/env python3
"""
alongkit.session - Ephemeral multi-agent session blackboard and state management.

Provides persistent state machine tracking for `along-team` workflows:
- Externalizes execution state to `.along/.session/<slug>/`
- Tracks Living Plan (`plan.md`), findings (`research.md`), and step gate audits (`reviews/`)
- Enforces strict retry budgets (maximum 2 retries per step) stored in `state.json`
- Supports resumption across context resets and CLI-driven state transitions
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along scratch --help   (or: python scripts/along_exec.py scratch --help)"
    )

import copy
import contextlib
from dataclasses import dataclass
import json
import os
import re
import shutil
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, List, Optional, Tuple

from . import proc, repo, textio

DEFAULT_RETRY_LIMIT: int = 2
STEP_STATUSES: tuple = ("pending", "in-progress", "passed", "failed")
SESSION_STATUSES: tuple = ("in-progress", "completed", "failed")
SESSION_PHASES: tuple = ("inquiry", "planning", "execution")
EDIT_PHASES: tuple = ("execution",)
DEFAULT_PHASE: str = "inquiry"
STATE_FILENAME: str = "state.json"
BLACKBOARD_FILENAME: str = "blackboard.json"
STATE_LOCK_FILENAME: str = "state.lock"
#: Wait this long for the per-session lock before failing loudly (never write unlocked).
STATE_LOCK_TIMEOUT_SECONDS: float = 10.0
STATE_LOCK_STALE_SECONDS: float = 30.0

ALLOWED_BLACKBOARD_KEYS: tuple = (
    "active_hypotheses",
    "discovered_symbols",
    "touched_files",
    "open_defects",
    "custom",
)


def make_default_blackboard() -> Dict[str, Any]:
    """Return a fresh default structured blackboard state dictionary."""
    return {
        "active_hypotheses": {},
        "discovered_symbols": {},
        "touched_files": [],
        "open_defects": {},
        "custom": {},
    }


def _dedup_list(items: List[Any]) -> List[Any]:
    """Preserve element insertion order while eliminating duplicates."""
    out: List[Any] = []
    seen_hashable = set()
    seen_unhashable: List[Any] = []
    for item in items:
        try:
            if item in seen_hashable:
                continue
            seen_hashable.add(item)
            out.append(item)
        except TypeError:
            if item in seen_unhashable:
                continue
            seen_unhashable.append(item)
            out.append(item)
    return out


def merge_patch(base: Dict[str, Any], delta: Dict[str, Any]) -> Dict[str, Any]:
    r"""Deterministic runtime merge operator with null-deletion semantics.

    Mathematical formulation: Sigma_{t+1} = Sigma_t \oplus \Delta Sigma_t.
    Rules:
    - Nested dictionaries are recursively merged.
    - Setting any key to None (JSON null) removes the key from the dictionary.
    - None values inside nested patch dictionaries remove those nested keys.
    - Lists for 'touched_files' and 'discovered_symbols' (when list) are merged
      with order-preserving deduplication.
    - Other lists are concatenated.
    - Primitive scalars replace previous values.
    """
    result = copy.deepcopy(base) if isinstance(base, dict) else {}
    for key, val in delta.items():
        if val is None:
            result.pop(key, None)
        elif isinstance(val, dict):
            existing_sub = result.get(key)
            if isinstance(existing_sub, dict):
                result[key] = merge_patch(existing_sub, val)
            else:
                result[key] = merge_patch({}, val)
        elif isinstance(val, list):
            existing_val = result.get(key)
            if isinstance(existing_val, list):
                if key in ("touched_files", "discovered_symbols"):
                    result[key] = _dedup_list(existing_val + list(val))
                else:
                    result[key] = existing_val + list(val)
            else:
                if key in ("touched_files", "discovered_symbols"):
                    result[key] = _dedup_list(list(val))
                else:
                    result[key] = list(val)
        else:
            result[key] = val
    return result


def validate_blackboard_patch(delta: Any) -> None:
    """Validate patch delta against structured blackboard schema rules."""
    if not isinstance(delta, dict):
        raise ValueError("Patch delta must be a JSON object (dict)")
    for key, val in delta.items():
        if key not in ALLOWED_BLACKBOARD_KEYS:
            allowed = ", ".join(sorted(ALLOWED_BLACKBOARD_KEYS))
            raise ValueError(f"Invalid blackboard key '{key}'. Allowed keys: {allowed}")
        if val is None:
            continue
        if key in ("active_hypotheses", "discovered_symbols", "open_defects"):
            if not isinstance(val, (dict, list)):
                raise ValueError(f"Field '{key}' must be a dict or list (or null), got {type(val).__name__}")
        elif key == "touched_files":
            if not isinstance(val, list):
                raise ValueError(f"Field 'touched_files' must be a list of file paths (or null), got {type(val).__name__}")
            for item in val:
                if not isinstance(item, str):
                    raise ValueError(f"Field 'touched_files' elements must be string paths, got {type(item).__name__}")
        elif key == "custom":
            if not isinstance(val, dict):
                raise ValueError(f"Field 'custom' must be a dict (or null), got {type(val).__name__}")


def validate_blackboard_state(state: Any) -> None:
    """Validate full persistent blackboard state dictionary."""
    if not isinstance(state, dict):
        raise ValueError("Blackboard state must be a JSON object (dict)")
    for key, val in state.items():
        if key not in ALLOWED_BLACKBOARD_KEYS:
            allowed = ", ".join(sorted(ALLOWED_BLACKBOARD_KEYS))
            raise ValueError(f"Invalid blackboard key '{key}' in state. Allowed keys: {allowed}")
        if key in ("active_hypotheses", "discovered_symbols", "open_defects"):
            if not isinstance(val, (dict, list)):
                raise ValueError(f"Field '{key}' in state must be a dict or list, got {type(val).__name__}")
        elif key == "touched_files":
            if not isinstance(val, list):
                raise ValueError(f"Field 'touched_files' in state must be a list, got {type(val).__name__}")
            for item in val:
                if not isinstance(item, str):
                    raise ValueError(f"Field 'touched_files' in state must be string paths, got {type(item).__name__}")
        elif key == "custom":
            if not isinstance(val, dict):
                raise ValueError(f"Field 'custom' in state must be a dict, got {type(val).__name__}")


def _utc_now_iso() -> str:
    """ISO 8601 formatted UTC timestamp with trailing Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def get_session_dir(repo_root: str, slug: str) -> str:
    """Absolute path to the ephemeral session blackboard directory."""
    return os.path.join(repo.state_dir(repo_root), ".session", slug)


def get_blackboard_file(repo_root: str, slug: str) -> str:
    """Absolute path to ephemeral blackboard.json in session directory."""
    return os.path.join(get_session_dir(repo_root, slug), BLACKBOARD_FILENAME)


@contextlib.contextmanager
def state_lock(repo_root: str, slug: str) -> Iterator[None]:
    """Per-session lock around every state.json / blackboard.json read-modify-write.

    Re-entrant within a thread. Raises `TimeoutError` (naming the lock file) when another
    process holds it too long; the update is never dropped silently or applied unlocked.
    """
    lock_path = os.path.join(get_session_dir(repo_root, slug), STATE_LOCK_FILENAME)
    try:
        with textio.file_lock(lock_path, STATE_LOCK_TIMEOUT_SECONDS, STATE_LOCK_STALE_SECONDS):
            yield
    except TimeoutError as exc:
        raise TimeoutError(
            f"Session state for '{slug}' is locked by another process; update not applied: {lock_path}"
        ) from exc


def load_state(repo_root: str, slug: str) -> Optional[Dict[str, Any]]:
    """Read and parse state.json from session blackboard, or None if absent."""
    state_file = os.path.join(get_session_dir(repo_root, slug), "state.json")
    if not os.path.isfile(state_file):
        return None
    try:
        raw = textio.read_text(state_file, strict=True)
        return json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def save_state(repo_root: str, slug: str, state: Dict[str, Any]) -> None:
    """Save state dict atomically to state.json in session blackboard."""
    session_dir = get_session_dir(repo_root, slug)
    os.makedirs(session_dir, exist_ok=True)
    state["updated"] = _utc_now_iso()
    raw = json.dumps(state, indent=2) + "\n"
    textio.write_text(os.path.join(session_dir, "state.json"), raw, newline="\n")


def current_branch(repo_root: str) -> Optional[str]:
    """Branch checked out in `repo_root`, None when HEAD is detached or git is unavailable."""
    try:
        result = proc.run_capture(["git", "symbolic-ref", "--short", "-q", "HEAD"], cwd=repo_root, check=False)
    except (OSError, ValueError):
        return None
    branch = (result.stdout or "").strip() if result.ok else ""
    return branch or None


def record_branch(repo_root: str, slug: str) -> Optional[str]:
    """Record the branch an issue's work starts on (`along start`). [feat--shared-checkout-branch-guard]"""
    branch = current_branch(repo_root)
    with state_lock(repo_root, slug):
        st = load_state(repo_root, slug)
        if st is None:
            return branch
        if branch:
            st["branch"] = branch
        else:
            st.pop("branch", None)
        save_state(repo_root, slug, st)
    return branch


def branch_drift(repo_root: str, slug: str) -> Optional[Tuple[str, str]]:
    """(recorded, current) when `slug` started on another branch than the one checked out.

    None when no branch was recorded (older sessions, detached HEAD at start), when HEAD is
    detached now, or when they match. [feat--shared-checkout-branch-guard] REQ-6
    """
    st = load_state(repo_root, slug) or {}
    recorded = str(st.get("branch") or "")
    if not recorded:
        return None
    current = current_branch(repo_root)
    # The issue's worktree branch is its own too: work is committed there, the wrap commit
    # lands on the start branch. [bug--worktree-start-remove-gaps] REQ-2
    if not current or current in (recorded, str(st.get("worktree_branch") or "")):
        return None
    return recorded, current


def record_worktree_branch(repo_root: str, slug: str, branch: str) -> None:
    """Record the branch of `slug`'s worktree next to its start branch (`along start --worktree`).

    [bug--worktree-start-remove-gaps] REQ-2
    """
    with state_lock(repo_root, slug):
        st = load_state(repo_root, slug)
        if st is None:
            return
        st["worktree_branch"] = branch
        save_state(repo_root, slug, st)


def load_blackboard(repo_root: str, slug: str) -> Optional[Dict[str, Any]]:
    """Read and validate blackboard.json from session blackboard, or None if absent."""
    bb_file = get_blackboard_file(repo_root, slug)
    if not os.path.isfile(bb_file):
        return None
    try:
        raw = textio.read_text(bb_file, strict=True)
        data = json.loads(raw)
        validate_blackboard_state(data)
        return data
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return None


def save_blackboard(repo_root: str, slug: str, blackboard: Dict[str, Any]) -> None:
    """Save blackboard dict atomically to blackboard.json in session directory."""
    validate_blackboard_state(blackboard)
    session_dir = get_session_dir(repo_root, slug)
    os.makedirs(session_dir, exist_ok=True)
    raw = json.dumps(blackboard, indent=2) + "\n"
    textio.write_text(get_blackboard_file(repo_root, slug), raw, newline="\n")


def patch_blackboard(repo_root: str, slug: str, delta: Dict[str, Any],
                     key: Optional[str] = None) -> Dict[str, Any]:
    """Apply atomic patch delta to session blackboard with deterministic merge.

    Validates schema conformity, merges delta into persistent state using null-deletion
    semantics, writes atomically to blackboard.json, and appends trace and event entries.
    """
    validate_blackboard_patch(delta)
    with state_lock(repo_root, slug):
        if not load_state(repo_root, slug):
            init_session(repo_root, slug)
        current = load_blackboard(repo_root, slug)
        if current is None:
            current = make_default_blackboard()
        updated = merge_patch(current, delta)
        save_blackboard(repo_root, slug, updated)
    keys_summary = ", ".join(sorted(delta.keys()))
    append_trace(repo_root, slug, f"blackboard patched: {keys_summary}")
    append_event(repo_root, slug, key or current_session_key(), "blackboard_patch", ok=True)
    return updated


def get_global_session_file(repo_root: str) -> str:
    """Path to the repository-level session phase lock (.along/.session/state.json)."""
    return os.path.join(repo.state_dir(repo_root), ".session", "state.json")


def load_global_session_state(repo_root: str) -> Optional[Dict[str, Any]]:
    """Read and parse global session state from .along/.session/state.json, or None."""
    gfile = get_global_session_file(repo_root)
    if not os.path.isfile(gfile):
        return None
    try:
        raw = textio.read_text(gfile, strict=False)
        return json.loads(raw)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def save_global_session_state(repo_root: str, state: Dict[str, Any]) -> None:
    """Save global session state dict to .along/.session/state.json."""
    gfile = get_global_session_file(repo_root)
    os.makedirs(os.path.dirname(gfile), exist_ok=True)
    state["updated"] = _utc_now_iso()
    raw = json.dumps(state, indent=2) + "\n"
    textio.write_text(gfile, raw, newline="\n")


# ---------------------------------------------------------------------------
# Agent-session bindings
#
# Several agent sessions may work in one repository at once. Each one is bound to its own
# issue slug through `.along/.session/bindings/<runtime>--<session_id>.json`; gates resolve
# the slug from the binding of the session that triggered the hook, never from a
# repository-wide pointer. See [bug--session-state-cross-session-leak].
# ---------------------------------------------------------------------------

BINDINGS_DIRNAME: str = "bindings"
PROMPTS_DIRNAME: str = "prompts"
WEBDEV_DIRNAME: str = "webdev"
RESERVED_SESSION_DIRS: frozenset[str] = frozenset({BINDINGS_DIRNAME, PROMPTS_DIRNAME, WEBDEV_DIRNAME})
#: Bindings untouched for this long are removed by `gc_bindings`.
BINDING_MAX_AGE_HOURS: int = 72

#: Environment variables that name the agent session a CLI call runs in, per runtime.
#: `ALONG_SESSION_ID` (with optional `ALONG_SESSION_RUNTIME`) is the runtime-neutral override.
SESSION_ENV_MARKERS: Tuple[Tuple[str, str], ...] = (
    ("CLAUDE_CODE_SESSION_ID", "claude"),
    ("ANTIGRAVITY_CONVERSATION_ID", "antigravity"),
    ("CODEX_SESSION_ID", "codex"),
    ("OPENCODE_SESSION_ID", "opencode"),
    ("PI_SESSION_ID", "pi"),
)

#: Every environment variable that ties a process to an agent session or issue; the test
#: runner clears them so the suite stays hermetic.
SESSION_ENV_VARS: Tuple[str, ...] = tuple(v for v, _ in SESSION_ENV_MARKERS) + (
    "ALONG_SESSION_KEY", "ALONG_SESSION_ID", "ALONG_SESSION_RUNTIME", "ALONG_ISSUE_SLUG",
)


def _safe_key_part(value: str) -> str:
    return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in value)[:128]


def session_key(runtime: Optional[str], session_id: Optional[str]) -> Optional[str]:
    """`<runtime>--<session_id>` or None when the session id is unknown."""
    if not session_id:
        return None
    return f"{_safe_key_part(runtime or 'generic')}--{_safe_key_part(str(session_id))}"


def current_session_key(env: Optional[Dict[str, str]] = None) -> Optional[str]:
    """Session key of the agent session this process runs in, from its environment."""
    env = dict(os.environ) if env is None else env
    direct = (env.get("ALONG_SESSION_KEY") or "").strip()
    if direct:
        return direct
    explicit = (env.get("ALONG_SESSION_ID") or "").strip()
    if explicit:
        return session_key((env.get("ALONG_SESSION_RUNTIME") or "generic").strip(), explicit)
    for var, runtime_name in SESSION_ENV_MARKERS:
        value = (env.get(var) or "").strip()
        if value:
            return session_key(runtime_name, value)
    return None


def _same_dir(a: str, b: str) -> bool:
    try:
        return os.path.samefile(a, b)
    except (OSError, ValueError):
        return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _is_or_above_home(path: str) -> bool:
    home = os.path.expanduser("~")
    if _same_dir(path, home):
        return True
    return repo.is_within(home, path)


def binding_root(repo_root: str) -> str:
    """Workspace directory that holds the bindings: the outermost `.along/` owner.

    One binding per agent session for the whole workspace, so a session bound to a
    subproject issue is visible to gates evaluated at the workspace root. The walk stops
    at the git repository top (a `.git` directory; submodules have a `.git` file) and
    never climbs to or above the home directory, whose `~/.along` is the global install.
    """
    cur = os.path.realpath(os.path.abspath(repo_root))
    best = cur
    while True:
        if _is_or_above_home(cur):
            break
        if os.path.isdir(os.path.join(cur, repo.STATE_DIR)) or os.path.isdir(os.path.join(cur, repo.LEGACY_STATE_DIR)):
            best = cur
        if os.path.isdir(os.path.join(cur, ".git")):
            break
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent
    return best


def bindings_dir(repo_root: str) -> str:
    return os.path.join(repo.state_dir(binding_root(repo_root)), ".session", BINDINGS_DIRNAME)


def live_context(ctx: str) -> str:
    """`ctx` itself, or its primary checkout when `ctx` is an Along worktree that no longer exists.

    A worktree links its session dir to the primary's (`worktree.link_environment`), so the
    ledger and state of a removed worktree live on in the primary checkout.
    [bug--worktree-remove-revokes-approval] REQ-1
    """
    path = os.path.realpath(os.path.normpath(ctx))
    if os.path.isdir(path):
        return path
    parent = os.path.dirname(path)
    state = os.path.dirname(parent)
    if os.path.basename(parent) == "worktrees" and \
            os.path.basename(state) in (repo.STATE_DIR, repo.LEGACY_STATE_DIR):
        primary = os.path.dirname(state)
        if os.path.isdir(primary):
            return primary
    return path


def binding_context(repo_root: str, binding: Optional[Dict[str, Any]]) -> Optional[str]:
    """Absolute directory of the `.along/` the bound issue lives in (a removed worktree resolves
    to its primary checkout, see `live_context`)."""
    if not binding:
        return None
    rel = binding.get("context") or "."
    return live_context(os.path.join(binding_root(repo_root), rel))


def _binding_file(repo_root: str, key: str) -> str:
    return os.path.join(bindings_dir(repo_root), f"{key}.json")


def load_binding(repo_root: str, key: Optional[str]) -> Optional[Dict[str, Any]]:
    if not key:
        return None
    path = _binding_file(repo_root, key)
    if not os.path.isfile(path):
        return None
    try:
        data = json.loads(textio.read_text(path, strict=False))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    return data if isinstance(data, dict) else None


def save_binding(repo_root: str, key: str, data: Dict[str, Any]) -> Dict[str, Any]:
    data["key"] = key
    data["updated"] = _utc_now_iso()
    os.makedirs(bindings_dir(repo_root), exist_ok=True)
    textio.write_text(_binding_file(repo_root, key), json.dumps(data, indent=2) + "\n", newline="\n")
    return data


# ---------------------------------------------------------------------------
# Session scope [feat--multi-subproject-scope]
#
# Stored on the agent-session binding so it survives switching the active issue via
# `along start`. Issue refs are `<ctx posix rel to binding_root>:<type>--<slug>` and
# paths are posix paths relative to `binding_root`.
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class SessionScope:
    issues: Tuple[str, ...] = ()
    paths: Tuple[str, ...] = ()


def _raw_scope_lists(binding: Optional[Dict[str, Any]]) -> Tuple[List[str], List[str]]:
    raw = (binding or {}).get("scope") or {}
    if not isinstance(raw, dict):
        return [], []
    issues = [str(v) for v in (raw.get("issues") or []) if isinstance(v, str) and v.strip()]
    paths = [str(v) for v in (raw.get("paths") or []) if isinstance(v, str) and v.strip()]
    return issues, paths


def classify_scope_entry(repo_root: str, entry: str) -> Tuple[str, str, str, str]:
    """Classify and normalize a session scope entry relative to `binding_root(repo_root)`.

    Returns `(kind, abs_target, rel_posix, normalized_entry)`:
    - For `<ctx>:<type>--<slug>` (where the right part parses with a valid issue type):
      `("issue", ctx_abs, ctx_rel, "<ctx_rel>:<type>--<slug>")`.
    - Otherwise: `("path", abs_path, rel_posix, rel_posix)`.
    Raises `ValueError` when empty or outside `binding_root`.
    """
    from . import entities

    raw = str(entry or "").strip()
    if not raw:
        raise ValueError("scope entry cannot be empty")
    broot = binding_root(repo_root)
    real_root = os.path.realpath(os.path.abspath(repo_root))

    if ":" in raw:
        raw_ctx, raw_key = raw.rsplit(":", 1)
        itype, slug = entities.parse_key(raw_key)
        if itype is not None and slug:
            ctx_token = raw_ctx.strip()
            if ctx_token in ("", "."):
                ctx_abs = broot
            elif os.path.isabs(ctx_token):
                ctx_abs = os.path.realpath(os.path.normpath(ctx_token))
            else:
                cand_repo = os.path.realpath(os.path.normpath(os.path.join(real_root, ctx_token)))
                cand_broot = os.path.realpath(os.path.normpath(os.path.join(broot, ctx_token)))
                ctx_abs = cand_repo if (os.path.isdir(cand_repo) or _same_dir(real_root, broot)) else cand_broot
            if not repo.is_within(ctx_abs, broot):
                raise ValueError(f"scope path outside the workspace: {entry}")
            ctx_rel = repo.canonical_relpath(ctx_abs, broot)
            canon_key = entities.canonical_key(itype, slug)
            return "issue", ctx_abs, ctx_rel, f"{ctx_rel}:{canon_key}"

    if os.path.isabs(raw):
        abs_path = os.path.realpath(os.path.normpath(raw))
    else:
        abs_path = os.path.realpath(os.path.normpath(os.path.join(real_root, raw)))
    if not repo.is_within(abs_path, broot):
        raise ValueError(f"scope path outside the workspace: {entry}")
    rel_posix = repo.canonical_relpath(abs_path, broot)
    return "path", abs_path, rel_posix, rel_posix


def load_session_scope(repo_root: str, key: Optional[str]) -> SessionScope:
    """Return the session's declared scope, or an empty `SessionScope` when absent."""
    if not key:
        return SessionScope()
    binding = load_binding(repo_root, key)
    if not binding:
        return SessionScope()
    issues, paths = _raw_scope_lists(binding)
    return SessionScope(issues=tuple(issues), paths=tuple(paths))


def add_session_scope(repo_root: str, key: str, entry: str) -> SessionScope:
    """Add an issue ref or path to session `key`'s scope (deduplicated, order preserved)."""
    kind, _abs_target, _rel_posix, normalized = classify_scope_entry(repo_root, entry)
    binding = load_binding(repo_root, key) or {"created": _utc_now_iso()}
    issues, paths = _raw_scope_lists(binding)
    if kind == "issue":
        if normalized not in issues:
            issues.append(normalized)
    else:
        if normalized not in paths:
            paths.append(normalized)
    binding["scope"] = {"issues": issues, "paths": paths}
    save_binding(repo_root, key, binding)
    return SessionScope(issues=tuple(issues), paths=tuple(paths))


def remove_session_scope(repo_root: str, key: str, entry: str) -> bool:
    """Remove an entry from session `key`'s scope. Returns True when something was removed."""
    binding = load_binding(repo_root, key)
    if not binding:
        return False
    issues, paths = _raw_scope_lists(binding)
    if not issues and not paths:
        return False
    raw = str(entry or "").strip()
    removed = False
    try:
        kind, _abs_target, _rel_posix, normalized = classify_scope_entry(repo_root, entry)
    except ValueError:
        kind, normalized = "", raw
    if kind == "issue" and normalized in issues:
        issues.remove(normalized)
        removed = True
    elif kind == "path" and normalized in paths:
        paths.remove(normalized)
        removed = True
    elif raw in issues:
        issues.remove(raw)
        removed = True
    elif raw in paths:
        paths.remove(raw)
        removed = True
    if not removed:
        return False
    if issues or paths:
        binding["scope"] = {"issues": issues, "paths": paths}
    else:
        binding.pop("scope", None)
    _save_or_drop_binding(repo_root, key, binding)
    return True


def clear_session_scope(repo_root: str, key: str) -> int:
    """Clear all entries from session `key`'s scope. Returns the count removed."""
    binding = load_binding(repo_root, key)
    if not binding:
        return 0
    issues, paths = _raw_scope_lists(binding)
    count = len(issues) + len(paths)
    if count == 0:
        return 0
    binding.pop("scope", None)
    _save_or_drop_binding(repo_root, key, binding)
    return count


def scope_issue_contexts(repo_root: str, key: Optional[str]) -> List[Tuple[str, str]]:
    """`(abs ctx, slug)` for each scope issue that currently exists and is `in-progress`."""
    from . import entities

    scope = load_session_scope(repo_root, key)
    if not scope.issues:
        return []
    broot = binding_root(repo_root)
    out: List[Tuple[str, str]] = []
    for ref in scope.issues:
        if ":" not in ref:
            continue
        ctx_rel, issue_key = ref.rsplit(":", 1)
        ctx_abs = os.path.realpath(os.path.normpath(os.path.join(broot, ctx_rel)))
        if not os.path.isdir(ctx_abs) or not os.path.isdir(repo.state_dir(ctx_abs)):
            continue
        _itype, slug = entities.parse_key(issue_key)
        if not slug:
            continue
        iss = entities.find_issue_by_slug(ctx_abs, slug)
        if iss and not iss.get("done") and iss.get("status") == "in-progress":
            out.append((ctx_abs, iss["slug"]))
    return out


def bind_session(repo_root: str, slug: str, key: Optional[str] = None,
                 approved: Optional[bool] = None,
                 profile: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Bind the agent session `key` (default: this process's session) to `slug`.

    A plan approval recorded before any slug was bound (ExitPlanMode at the start of a
    session) carries over to the first slug. An ExitPlanMode approval also carries to a
    later slug while no user message arrived after it (the user approved that plan, then
    the agent ran `along start`) [bug--plan-approval-self-and-lost] REQ-4; otherwise binding
    a different slug drops it. Returns the binding, or None when the session id is unknown.
    """
    key = key or current_session_key()
    if not key:
        return None
    binding = load_binding(repo_root, key) or {"created": _utc_now_iso()}
    old_slug = binding.get("approved_slug") or binding.get("slug")
    pending = binding.get("plan_approved") and not binding.get("approved_slug")
    carried_plan: Optional[str] = None
    carried = False
    if approved is not None:
        binding["plan_approved"] = bool(approved)
        binding["approved_slug"] = slug if approved else None
        if approved:
            binding["approved_at"] = _utc_now_iso()
    elif pending:
        binding["approved_slug"] = slug
    elif binding.get("approved_slug") != slug:
        if _exit_plan_approval_current(repo_root, key, binding):
            binding["approved_slug"] = slug
            carried_plan = binding.get("approved_plan")
            carried = True
        else:
            binding["plan_approved"] = False
            binding["approved_slug"] = None
    if profile:
        binding["profile"] = profile
    # A plan accepted before any slug was bound goes with its approval to the first slug.
    pending_plan = binding.pop("pending_plan", None)
    binding["slug"] = slug
    binding["context"] = repo.canonical_relpath(repo_root, binding_root(repo_root))
    saved = save_binding(repo_root, key, binding)
    if pending_plan and pending and approved is None:
        record_plan(repo_root, slug, pending_plan, "ExitPlanMode")
    elif carried_plan and approved is None and load_state(repo_root, slug) is not None \
            and not plan_recorded(repo_root, slug):
        record_plan(repo_root, slug, carried_plan, "ExitPlanMode (carried)")
    if carried and load_state(repo_root, slug) is not None:
        note = f"carried from {old_slug}" if old_slug else "carried"
        append_event(
            repo_root,
            slug,
            key,
            "approve",
            extra={"via": APPROVED_VIA_EXIT_PLAN_MODE, "note": note},
        )
    return saved


#: How a plan approval was given: the runtime's own accept dialog (ExitPlanMode), the CLI
#: after a user message newer than the plan, or the CLI where no user message is on record.
APPROVED_VIA_EXIT_PLAN_MODE = "exit-plan-mode"
APPROVED_VIA_CLI = "cli"
APPROVED_VIA_CLI_UNVERIFIED = "cli-unverified"
PROMPTS_DIRNAME = "prompts"


def _prompt_file(repo_root: str, key: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", key)
    return os.path.join(repo.state_dir(binding_root(repo_root)), ".session", PROMPTS_DIRNAME, f"{safe}.json")


def record_user_prompt(repo_root: str, key: Optional[str], when: Optional[str] = None) -> Optional[str]:
    """Remember when the user of session `key` last sent a message (UserPromptSubmit).

    Kept apart from the binding, so an unbound session stays unbound.
    [bug--plan-approval-self-and-lost]
    """
    if not key:
        return None
    stamp = when or _utc_now_iso()
    path = _prompt_file(repo_root, key)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    textio.write_text(path, json.dumps({"key": key, "last_user_prompt_at": stamp}) + "\n", newline="\n")
    return stamp


def last_user_prompt_at(repo_root: str, key: Optional[str]) -> Optional[str]:
    """ISO timestamp of the session's last user message, or None when none is on record."""
    if not key:
        return None
    path = _prompt_file(repo_root, key)
    try:
        data = json.loads(textio.read_text(path, strict=False)) if os.path.isfile(path) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None
    value = data.get("last_user_prompt_at") if isinstance(data, dict) else None
    return str(value) if value else None


def _iso_to_epoch(value: str) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def is_plan_draft(text: Optional[str]) -> bool:
    """True when plan text declares status: draft or draft: true in its frontmatter."""
    if not text:
        return False
    from . import frontmatter
    try:
        fm, _, _ = frontmatter.try_parse(text)
        if not fm:
            return False
        status = str(fm.get("status") or "").strip().lower()
        if status == "draft":
            return True
        if fm.get("draft") is True:
            return True
    except (ValueError, TypeError):
        pass
    return False


def check_cli_approval(repo_root: str, key: Optional[str], plan_path: Optional[str]) -> Tuple[Optional[str], str]:
    """(refusal, approved_via) for a plan approval given through the CLI.

    The agent can run `along plan approve` itself; the approval counts only when the user
    sent a message after the plan last changed. A refusal is a message; None means allowed.
    Without a recorded user message (runtime without a UserPromptSubmit hook) the approval
    is allowed and marked unverified. [bug--plan-approval-self-and-lost] REQ-2
    """
    if plan_path and os.path.isfile(plan_path):
        try:
            content = textio.read_text(plan_path, strict=False)
            if is_plan_draft(content):
                return ("plan is marked with status: draft; finalize plan before approving", APPROVED_VIA_CLI)
        except OSError:
            pass
    last = last_user_prompt_at(repo_root, key)
    if not last:
        return None, APPROVED_VIA_CLI_UNVERIFIED
    last_epoch = _iso_to_epoch(last)
    if not plan_path or not os.path.isfile(plan_path):
        return ("no plan to approve: write the plan, show it to the user and wait for a reply", APPROVED_VIA_CLI)
    if last_epoch is not None and os.path.getmtime(plan_path) > last_epoch:
        return ("plan changed after the user's last message; show it and wait for a reply "
                "before 'along plan approve'", APPROVED_VIA_CLI)
    return None, APPROVED_VIA_CLI


def plan_sha256(text: Optional[str]) -> Optional[str]:
    import hashlib
    if not text or not text.strip():
        return None
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()


def _exit_plan_approval_current(repo_root: str, key: str, binding: Dict[str, Any]) -> bool:
    """An ExitPlanMode approval with no user message after it: it carries to a new slug."""
    if not binding.get("plan_approved") or binding.get("approved_via") != APPROVED_VIA_EXIT_PLAN_MODE:
        return False
    approved = _iso_to_epoch(binding.get("approved_at") or "")
    last = last_user_prompt_at(repo_root, key)
    last_epoch = _iso_to_epoch(last) if last else None
    return approved is not None and (last_epoch is None or last_epoch <= approved)


def pending_accepted_plan(repo_root: str, key: Optional[str]) -> Optional[str]:
    """Plan text the user accepted (ExitPlanMode) in session `key` before any slug was bound,
    with no user message since: it can still be given to an issue. [feat--pre-approved-plans]"""
    binding = load_binding(repo_root, key) if key else None
    if not binding or binding.get("approved_slug") or not binding.get("approved_plan"):
        return None
    if not _exit_plan_approval_current(repo_root, str(key), binding):
        return None
    return str(binding["approved_plan"])


def release_pending_plan(repo_root: str, key: Optional[str]) -> None:
    """The pending accepted plan went to an issue ahead of its start: it must not also carry
    to whatever this session starts next."""
    binding = load_binding(repo_root, key) if key else None
    if not binding:
        return
    for field in ("pending_plan", "approved_plan"):
        binding.pop(field, None)
    if not binding.get("approved_slug"):
        binding["plan_approved"] = False
    save_binding(repo_root, str(key), binding)


def mark_approval(repo_root: str, key: Optional[str], via: str, plan_text: Optional[str] = None) -> None:
    """Record how the binding's current approval was given (`approved_via`, plan hash)."""
    if not key:
        return
    binding = load_binding(repo_root, key)
    if not binding:
        return
    binding["approved_via"] = via
    sha = plan_sha256(plan_text)
    if sha:
        binding["plan_sha256"] = sha
    save_binding(repo_root, key, binding)


def record_plan_approval(repo_root: str, key: Optional[str], via: str = APPROVED_VIA_EXIT_PLAN_MODE,
                         plan_text: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """The user approved a plan in session `key`: approve its bound slug, or the next one.

    Records how (`approved_via`), when, and the plan hash. [bug--plan-approval-self-and-lost]
    """
    if not key:
        return None
    binding = load_binding(repo_root, key) or {"created": _utc_now_iso()}
    slug = binding.get("slug")
    binding["plan_approved"] = True
    binding["approved_slug"] = slug
    binding["approved_at"] = _utc_now_iso()
    binding["approved_via"] = via
    sha = plan_sha256(plan_text)
    if sha:
        binding["plan_sha256"] = sha
        if via == APPROVED_VIA_EXIT_PLAN_MODE:
            binding["approved_plan"] = plan_text.strip() if plan_text else None
    saved = save_binding(repo_root, key, binding)
    ctx = binding_context(repo_root, binding) if slug else None
    if slug and ctx and load_state(ctx, slug):
        update_state(ctx, slug, phase="execution", plan_approved=True)
    return saved


def record_accepted_plan(repo_root: str, key: Optional[str], plan_text: Optional[str]) -> Optional[Dict[str, Any]]:
    """The user accepted `plan_text` in session `key` (ExitPlanMode): record it, then approve.

    The plan goes into the bound slug's plan.md; with no slug bound yet it waits in the
    binding (`pending_plan`) for the first `along start`. See [bug--session-records-not-captured].
    """
    if not key:
        return None
    binding = load_binding(repo_root, key) or {}
    slug = binding.get("slug")
    if plan_text and plan_text.strip():
        if slug:
            ctx = binding_context(repo_root, binding) or repo_root
            record_plan(ctx, str(slug), plan_text, "ExitPlanMode", key=key)
        else:
            binding.setdefault("created", _utc_now_iso())
            binding["pending_plan"] = plan_text.strip()
            save_binding(repo_root, key, binding)
    saved = record_plan_approval(repo_root, key, APPROVED_VIA_EXIT_PLAN_MODE, plan_text)
    ctx = binding_context(repo_root, binding) or repo_root
    if slug and plan_text and plan_text.strip():
        # The accepted plan is the issue's plan now: keep its status with the ticket.
        approve_issue_plan(ctx, str(slug), APPROVED_VIA_EXIT_PLAN_MODE, key=key)
    if slug and load_state(ctx, str(slug)):
        sha = plan_sha256(plan_text)
        append_trace(ctx, str(slug), "plan approved (ExitPlanMode) approved_via: exit-plan-mode"
                     + (f", plan_sha256: {sha[:12]}" if sha else ""))
        append_event(ctx, str(slug), key, "approve")
    return saved


def unbind_slug(repo_root: str, slug: str) -> int:
    """Remove every binding that points at `slug`. Returns how many were removed."""
    removed = 0
    bdir = bindings_dir(repo_root)
    if not os.path.isdir(bdir):
        return 0
    for entry in os.scandir(bdir):
        if not entry.name.endswith(".json"):
            continue
        data = load_binding(repo_root, entry.name[:-5])
        ctx = binding_context(repo_root, data)
        if data and data.get("slug") == slug and (not ctx or _same_dir(ctx, repo_root)):
            try:
                os.remove(entry.path)
                removed += 1
            except OSError:
                pass
    return removed


def list_bindings(repo_root: str) -> List[Dict[str, Any]]:
    bdir = bindings_dir(repo_root)
    out: List[Dict[str, Any]] = []
    if not os.path.isdir(bdir):
        return out
    for entry in sorted(os.scandir(bdir), key=lambda e: e.name):
        if entry.name.endswith(".json"):
            data = load_binding(repo_root, entry.name[:-5])
            if data:
                out.append(data)
    return out


def gc_bindings(repo_root: str, max_age_hours: int = BINDING_MAX_AGE_HOURS,
                now: Optional[datetime] = None, dry_run: bool = False) -> List[str]:
    """Remove bindings older than `max_age_hours` or bound to a slug with no blackboard."""
    now = now or datetime.now(timezone.utc)
    stale: List[str] = []
    for data in list_bindings(repo_root):
        key = str(data.get("key", ""))
        updated = str(data.get("updated", ""))
        try:
            age_h = (now - datetime.strptime(updated, "%Y-%m-%dT%H:%M:%SZ").replace(
                tzinfo=timezone.utc)).total_seconds() / 3600
        except ValueError:
            age_h = max_age_hours + 1
        slug = data.get("slug")
        ctx = binding_context(repo_root, data) or repo_root
        orphan = bool(slug) and not os.path.isdir(get_session_dir(ctx, str(slug)))
        if age_h > max_age_hours or orphan:
            stale.append(key)
            if not dry_run:
                try:
                    os.remove(_binding_file(repo_root, key))
                except OSError:
                    pass
    return stale


# ---------------------------------------------------------------------------
# Completion tokens [bug--commit-blocked-after-wrap]
#
# `along wrap` purges the blackboard and the bindings of the wrapped slug. The session that
# wrapped an issue it had an approved plan for keeps a completion token in its binding, so
# the plan gate lets exactly that session commit exactly that issue (`along commit -i <slug>`)
# without a new approval. A successful commit consumes the token.
# ---------------------------------------------------------------------------

def _token_age_hours(token: Dict[str, Any], now: datetime) -> float:
    try:
        wrapped = datetime.strptime(str(token.get("wrapped_at", "")), "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return float("inf")
    return (now - wrapped.replace(tzinfo=timezone.utc)).total_seconds() / 3600


def record_completion_token(repo_root: str, key: Optional[str], slug: str) -> bool:
    """Session `key` wrapped `slug`: keep a completion token when its plan was approved.

    The binding stays with the token; its slug and approval are cleared. Returns False (no
    change) when the session has no approval for `slug`.
    """
    binding = load_binding(repo_root, key)
    if not key or not binding or not binding.get("plan_approved") or binding.get("approved_slug") != slug:
        return False
    tokens = [t for t in binding.get("completed") or [] if isinstance(t, dict) and t.get("slug") != slug]
    tokens.append({"slug": slug, "approved_at": binding.get("approved_at"), "wrapped_at": _utc_now_iso()})
    binding["completed"] = tokens
    binding["slug"] = None
    binding["plan_approved"] = False
    binding["approved_slug"] = None
    save_binding(repo_root, key, binding)
    return True


def completion_tokens(repo_root: str, key: Optional[str], now: Optional[datetime] = None) -> List[str]:
    """Slugs session `key` wrapped and has not committed yet (tokens younger than the gc age)."""
    binding = load_binding(repo_root, key)
    if not binding:
        return []
    now = now or datetime.now(timezone.utc)
    return [str(t["slug"]) for t in binding.get("completed") or []
            if isinstance(t, dict) and t.get("slug") and _token_age_hours(t, now) <= BINDING_MAX_AGE_HOURS]


def completion_token_owners(repo_root: str, slug: str) -> List[str]:
    """Keys of the sessions that hold a completion token for `slug`."""
    return [str(b.get("key")) for b in list_bindings(repo_root)
            if slug in completion_tokens(repo_root, str(b.get("key")))]


def consume_completion_token(repo_root: str, key: Optional[str], slug: str) -> bool:
    """Drop the token of `slug` (a commit used it). A binding left empty is removed."""
    binding = load_binding(repo_root, key)
    if not key or not binding:
        return False
    tokens = [t for t in binding.get("completed") or [] if isinstance(t, dict)]
    kept = [t for t in tokens if t.get("slug") != slug]
    if len(kept) == len(tokens):
        return False
    binding["completed"] = kept
    _save_or_drop_binding(repo_root, key, binding)
    return True


def _save_or_drop_binding(repo_root: str, key: str, binding: Dict[str, Any]) -> None:
    """Save `binding`, or remove its file when it holds no slug, token, closeout approval or scope."""
    scope_issues, scope_paths = _raw_scope_lists(binding)
    if (binding.get("slug") or binding.get("completed")
            or (binding.get("closeout") or {}).get("slugs")
            or scope_issues or scope_paths):
        save_binding(repo_root, key, binding)
        return
    try:
        os.remove(_binding_file(repo_root, key))
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Closeout approval [feat--parallel-session-closeout] REQ-6
#
# `along plan approve --closeout <slug>...` (after the user's explicit yes) records the set of
# issues this session may close out: `along session close` and `along commit -i <slug>` of
# those slugs pass without a per-issue plan approval. Works from a fresh session with no
# binding; consumed by the closeout.
# ---------------------------------------------------------------------------

def record_closeout_approval(repo_root: str, key: Optional[str], slugs: List[str]) -> Optional[Dict[str, Any]]:
    if not key:
        return None
    binding = load_binding(repo_root, key) or {"created": _utc_now_iso()}
    known = set(closeout_approved(repo_root, key))
    binding["closeout"] = {"slugs": sorted(known | {s for s in slugs if s}), "approved_at": _utc_now_iso()}
    return save_binding(repo_root, key, binding)


def closeout_approved(repo_root: str, key: Optional[str], now: Optional[datetime] = None) -> List[str]:
    """Slugs session `key` was approved to close out (approvals older than the gc age lapse)."""
    closeout = (load_binding(repo_root, key) or {}).get("closeout") or {}
    if not closeout.get("slugs"):
        return []
    if _token_age_hours({"wrapped_at": closeout.get("approved_at")}, now or datetime.now(timezone.utc)) \
            > BINDING_MAX_AGE_HOURS:
        return []
    return [str(s) for s in closeout["slugs"]]


def consume_closeout_approval(repo_root: str, key: Optional[str], slugs: List[str]) -> None:
    """Drop `slugs` from the session's closeout approval once they are closed."""
    binding = load_binding(repo_root, key)
    if not key or not binding or not binding.get("closeout"):
        return
    left = [s for s in (binding["closeout"].get("slugs") or []) if s not in set(slugs)]
    if left:
        binding["closeout"]["slugs"] = left
    else:
        binding.pop("closeout", None)
    _save_or_drop_binding(repo_root, key, binding)


def in_progress_slugs(repo_root: str) -> List[str]:
    """Slugs of blackboards with status in-progress, sorted."""
    s_root = os.path.join(repo.state_dir(repo_root), ".session")
    found: List[str] = []
    if os.path.isdir(s_root):
        try:
            for entry in os.scandir(s_root):
                if entry.is_dir() and not entry.name.startswith(".") and entry.name not in RESERVED_SESSION_DIRS:
                    st = load_state(repo_root, entry.name)
                    if st and st.get("status") == "in-progress":
                        found.append(entry.name)
        except (OSError, UnicodeDecodeError):
            pass
    return sorted(found)


def resolve_active_session(repo_root: str, key: Optional[str] = None) -> Tuple[Optional[str], str]:
    """(slug, how) for the agent session `key` (default: this process's session).

    how is 'env' (ALONG_ISSUE_SLUG from a runner), 'binding', 'elsewhere' (the session is
    bound to an issue of another `.along/` context; slug is None here), 'single' (no binding,
    exactly one in-progress blackboard), 'ambiguous' (no binding, several) or 'none'.
    """
    env_slug = (os.environ.get("ALONG_ISSUE_SLUG") or "").strip()
    if env_slug:
        return env_slug, "env"
    key = key or current_session_key()
    binding = load_binding(repo_root, key)
    if binding and binding.get("slug"):
        ctx = binding_context(repo_root, binding)
        if ctx and not _same_dir(ctx, repo_root):
            return None, "elsewhere"
        return str(binding["slug"]), "binding"
    candidates = in_progress_slugs(repo_root)
    if key:
        # A slug another session is bound to is that session's work, not ours.
        taken = {str(b.get("slug")) for b in list_bindings(repo_root) if b.get("key") != key}
        candidates = [c for c in candidates if c not in taken]
    if len(candidates) == 1:
        return candidates[0], "single"
    if len(candidates) > 1:
        return None, "ambiguous"
    return None, "none"


def resolve_bound(repo_root: str, key: Optional[str] = None) -> Tuple[str, Optional[str]]:
    """(context_root, slug) of the session's issue, following a binding into another context."""
    key = key or current_session_key()
    slug, how = resolve_active_session(repo_root, key)
    if how == "elsewhere":
        binding = load_binding(repo_root, key) or {}
        return binding_context(repo_root, binding) or repo_root, binding.get("slug")
    return repo_root, slug


def get_active_session_slug(repo_root: str, key: Optional[str] = None) -> Optional[str]:
    """Slug the agent session `key` works on, or None when unbound and not unique."""
    return resolve_active_session(repo_root, key)[0]


def get_session_phase(repo_root: str, slug: Optional[str] = None, key: Optional[str] = None) -> str:
    """Current phase ('inquiry', 'planning', 'execution') of the session's slug."""
    key = key or current_session_key()
    effective_slug = slug or get_active_session_slug(repo_root, key)
    state_root = repo_root
    if not effective_slug:
        # Bound to an issue of another .along/ context: its blackboard holds the phase.
        binding = load_binding(repo_root, key)
        if binding and binding.get("slug"):
            effective_slug = str(binding["slug"])
            state_root = binding_context(repo_root, binding) or repo_root
    if effective_slug:
        st = load_state(state_root, effective_slug)
        if st and "phase" in st:
            return str(st["phase"])
    elif not key:
        # Runtimes that pass no session id keep the repository-level state.
        gst = load_global_session_state(repo_root)
        if gst and "phase" in gst:
            return str(gst["phase"])
    return DEFAULT_PHASE


def is_plan_approved(repo_root: str, slug: Optional[str] = None, key: Optional[str] = None) -> bool:
    """True when the plan for the session's slug was approved.

    The binding of session `key` counts (an approval recorded for this slug, e.g. from
    ExitPlanMode), as does `plan_approved` in the slug's own blackboard. When the session id
    is known, the blackboard counts only for the session bound to that slug: an unbound
    session must not inherit the approval of a blackboard whose session ended
    [bug--commit-blocked-after-wrap].

    Autonomous runs are approved the same way: `approve_plan` (the orchestrator, `along plan
    approve`) sets `plan_approved` in the blackboard, and a runner's `ALONG_ISSUE_SLUG` makes
    its worker the owner. Text an agent can write (plan.md, issue front-matter, other
    state.json keys) never approves a plan [bug--plan-approval-self-approval-bypass].
    """
    key = key or current_session_key()
    binding = load_binding(repo_root, key)
    bound_slug = (binding or {}).get("slug")
    if slug and bound_slug and slug != bound_slug:
        return False
    effective_slug = slug or bound_slug or get_active_session_slug(repo_root, key)

    if binding and binding.get("plan_approved"):
        # Approval belongs to the session and the slug it is bound to, in any context.
        approved_slug = binding.get("approved_slug")
        if approved_slug is None or approved_slug == bound_slug or approved_slug == effective_slug:
            return True

    if effective_slug and key:
        owner = bound_slug or (os.environ.get("ALONG_ISSUE_SLUG") or "").strip()
        if owner != effective_slug:
            return False

    if effective_slug:
        st = load_state(repo_root, effective_slug)
        if st:
            return bool(st.get("plan_approved", False))
    elif not key:
        gst = load_global_session_state(repo_root)
        if gst:
            return bool(gst.get("plan_approved", False))
    return False


def set_session_phase(
    repo_root: str,
    phase: str,
    slug: Optional[str] = None,
    plan_approved: Optional[bool] = None,
) -> Dict[str, Any]:
    """Set session phase ('inquiry', 'planning', 'execution') and optional approval."""
    if phase not in SESSION_PHASES:
        raise ValueError(f"Invalid session phase '{phase}'. Allowed: {', '.join(SESSION_PHASES)}")

    key = current_session_key()
    effective_slug = slug or get_active_session_slug(repo_root, key)
    now = _utc_now_iso()

    if effective_slug:
        with state_lock(repo_root, effective_slug):
            st = load_state(repo_root, effective_slug) or init_session(repo_root, effective_slug)
            st["phase"] = phase
            if plan_approved is not None:
                st["plan_approved"] = plan_approved
            save_state(repo_root, effective_slug, st)
        # Only this session's binding learns about the approval, never a repo-wide pointer.
        if key and plan_approved is not None:
            bind_session(repo_root, effective_slug, key=key, approved=plan_approved)
        return st
    elif key:
        if plan_approved:
            return record_plan_approval(repo_root, key) or {}
        binding = load_binding(repo_root, key) or {"created": now}
        if plan_approved is False:
            binding["plan_approved"] = False
            binding["approved_slug"] = None
        return save_binding(repo_root, key, binding)
    else:
        gst = load_global_session_state(repo_root) or {
            "phase": DEFAULT_PHASE,
            "plan_approved": False,
            "created": now,
        }
        gst["phase"] = phase
        if plan_approved is not None:
            gst["plan_approved"] = plan_approved
        save_global_session_state(repo_root, gst)
        return gst


def approve_plan(repo_root: str, slug: Optional[str] = None) -> Dict[str, Any]:
    """Grant plan approval and transition phase to 'execution'."""
    return set_session_phase(repo_root, phase="execution", slug=slug, plan_approved=True)



# ---------------------------------------------------------------------------
# along-team step discipline [feat--along-team-step-enforcement]
# ---------------------------------------------------------------------------

#: 'role-based' blackboards (along-team, `along scratch init`) are held to the step loop;
#: 'direct' ones (`along start`, or a recorded single-agent fallback) are not.
EXECUTION_MODES: Tuple[str, ...] = ("direct", "role-based")
TRACE_FILENAME: str = "execution_trace.md"


def is_role_based(state: Optional[Dict[str, Any]]) -> bool:
    return bool(state) and state.get("execution_mode") == "role-based"


def review_file(repo_root: str, slug: str, step: int) -> str:
    return os.path.join(get_session_dir(repo_root, slug), "reviews", f"step-{step}.md")


#: Entries kept in execution_trace.md; older ones are dropped behind a marker.
TRACE_MAX_ENTRIES: int = 400
_TRACE_ENTRY = re.compile(r"^- (\S+) (.*)$")
_TRACE_COUNT = re.compile(r"^(.*) \(x(\d+)\)$")
_TRACE_TRIMMED = re.compile(r"^\((\d+) earlier entries trimmed\)$")


def append_trace(repo_root: str, slug: str, line: str, collapse: bool = False) -> str:
    """Append a timestamped line to the blackboard's execution_trace.md.

    With `collapse`, a line equal to the last entry bumps its `(xN)` count instead. The trace
    keeps the newest `TRACE_MAX_ENTRIES` entries. [bug--session-records-not-captured]
    """
    path = os.path.join(get_session_dir(repo_root, slug), TRACE_FILENAME)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    existing = textio.read_text(path, strict=False) if os.path.isfile(path) else f"# Execution Trace: {slug}\n\n"
    lines = existing.rstrip("\n").split("\n")
    entries = [i for i, text in enumerate(lines) if _TRACE_ENTRY.match(text)]
    stamp = _utc_now_iso()
    last = _TRACE_ENTRY.match(lines[entries[-1]]) if entries else None
    if collapse and last:
        body = last.group(2)
        counted = _TRACE_COUNT.match(body)
        base, count = (counted.group(1), int(counted.group(2))) if counted else (body, 1)
        if base == line:
            lines[entries[-1]] = f"- {stamp} {line} (x{count + 1})"
            textio.write_text(path, "\n".join(lines) + "\n", newline="\n")
            return path
    lines.append(f"- {stamp} {line}")
    entries.append(len(lines) - 1)
    excess = len(entries) - TRACE_MAX_ENTRIES
    if excess > 0:
        trimmed = excess
        drop = set(entries[:excess])
        kept = []
        for i, text in enumerate(lines):
            m = _TRACE_TRIMMED.match(text)
            if m:
                trimmed += int(m.group(1))
                continue
            if i not in drop:
                kept.append(text)
        first = next(i for i, text in enumerate(kept) if _TRACE_ENTRY.match(text))
        kept.insert(first, f"({trimmed} earlier entries trimmed)")
        lines = kept
    textio.write_text(path, "\n".join(lines) + "\n", newline="\n")
    return path


def bound_blackboard(repo_root: str, key: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """(context root, slug) of the blackboard session `key` is bound to (or a runner's
    `ALONG_ISSUE_SLUG`); (None, None) for an unbound session or a missing blackboard.
    Never the 'single' fallback: an unbound session's work is nobody's.
    """
    binding = load_binding(repo_root, key) or {}
    slug = binding.get("slug") or (os.environ.get("ALONG_ISSUE_SLUG") or "").strip()
    if not slug:
        return None, None
    ctx = (binding_context(repo_root, binding) if binding.get("slug") else repo_root) or repo_root
    if not load_state(ctx, str(slug)):
        return None, None
    return ctx, str(slug)


def trace_event(repo_root: str, key: Optional[str], line: str, collapse: bool = False) -> Optional[str]:
    """Append `line` to the trace of the issue session `key` is bound to (or a runner's
    `ALONG_ISSUE_SLUG`); nothing for an unbound session or a missing blackboard.

    Hooks call it, so a failed write is reported on stderr, never raised.
    """
    ctx, slug = bound_blackboard(repo_root, key)
    if not slug or not ctx:
        return None
    try:
        return append_trace(ctx, str(slug), line, collapse=collapse)
    except OSError as exc:
        print(f"[Along] Could not write the execution trace of '{slug}': {exc}", file=sys.stderr)
        return None


def trace_test_run(repo_root: str, ok: bool, source: str) -> Optional[str]:
    """A test run of this process's session and its result, into the bound issue's trace
    and event ledger."""
    key = current_session_key()
    record_event(repo_root, key, "test", ok=ok)
    return trace_event(repo_root, key, f"test {'pass' if ok else 'FAIL'} ({source})")


# ---------------------------------------------------------------------------
# Session event ledger [feat--parallel-session-closeout] REQ-1, REQ-2;
# ADR-2026-10-05--session-event-ledger-feeds-telemetry.
#
# One versioned record per event, appended (never rewritten in the hot path) to the bound
# issue's `.along/.session/<slug>/events.jsonl`. It is the source of truth for attribution,
# readiness and closeout; telemetry gets the same record as a fail-open projection.
# ---------------------------------------------------------------------------

EVENTS_FILENAME: str = "events.jsonl"
EVENT_SCHEMA: int = 1
EVENT_KINDS: Tuple[str, ...] = ("edit", "test", "tool", "plan", "approve", "deny", "resolve", "ack")
#: Fields an `extra` dict may add to a ledger record (gate denials and their outcome).
#: [feat--anti-silent-fallback-gate]
EVENT_EXTRA_FIELDS: Tuple[str, ...] = (
    "id", "gate", "tool", "target", "reason", "procedural", "via", "note",
    "agent", "subagent", "subagent_id", "subagent_role", "paths", "existed",
    # `tool` records of orchestrated runs [bug--hook-otel-export-noop]
    "phase", "runtime", "decision", "exit_code", "duration_ms", "run_id",
)
PATH_KINDS: Tuple[str, ...] = ("source", "docs", "state")
#: Events kept per issue; when exceeded, the oldest edit events go first.
EVENTS_MAX: int = 2000
_EVENTS_COMPACT_BYTES: int = 400_000
LEDGER_ERRORS_FILENAME: str = "ledger_errors.json"
#: (realpath(ctx), slug) pairs already noticed as purged in this process.
_PURGED_NOTICES: set = set()


def path_kind(rel: str) -> str:
    """`state` (Along state), `docs` (docs/ and root Markdown) or `source`."""
    rel = repo.normalize_posix(rel).lstrip("/")
    parts = rel.split("/")
    if repo.STATE_DIR in parts:
        return "state"
    if "docs" in parts[:-1] or (len(parts) == 1 and rel.lower().endswith(".md")):
        return "docs"
    return "source"


def events_path(ctx: str, slug: str) -> str:
    return os.path.join(get_session_dir(ctx, slug), EVENTS_FILENAME)


def workspace_path(repo_root: str, rel: str) -> str:
    """`rel` (relative to `repo_root`) as a POSIX path relative to the workspace root
    (`binding_root`), the form every ledger entry uses."""
    real_root = os.path.realpath(os.path.abspath(repo_root))
    absolute = os.path.realpath(os.path.join(real_root, rel))
    return repo.canonical_relpath(absolute, binding_root(real_root))


def _ledger_errors_file(repo_root: str) -> str:
    return os.path.join(repo.diagnostics_dir(repo_root), LEDGER_ERRORS_FILENAME)


def ledger_errors(repo_root: str) -> Dict[str, Dict[str, Any]]:
    """{slug: {count, last_error, ts}} of failed ledger writes on this machine."""
    path = _ledger_errors_file(repo_root)
    try:
        data = json.loads(textio.read_text(path, strict=False)) if os.path.isfile(path) else {}
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _report_ledger_error(repo_root: str, slug: str, error: str) -> None:
    print(f"[Along] Could not write the event ledger of '{slug}': {error}", file=sys.stderr)
    try:
        errors = ledger_errors(repo_root)
        entry = errors.get(slug) or {"count": 0}
        errors[slug] = {"count": int(entry.get("count", 0)) + 1, "last_error": error, "ts": _utc_now_iso()}
        repo.ensure_diagnostics_dir(repo_root)
        textio.write_text(_ledger_errors_file(repo_root), json.dumps(errors, indent=2) + "\n", newline="\n")
    except OSError:
        pass


def _clear_ledger_error(repo_root: str, slug: str) -> None:
    """Drop any recorded ledger error for `slug` when its session is purged."""
    try:
        errors = ledger_errors(repo_root)
        if slug not in errors:
            return
        errors.pop(slug, None)
        textio.write_text(_ledger_errors_file(repo_root), json.dumps(errors, indent=2) + "\n", newline="\n")
    except OSError:
        pass


def _session_dir_is_live(ctx: str, slug: str) -> bool:
    """True only when `slug` resolves in `ctx` to an `in-progress`, not-done issue."""
    try:
        from . import entities
        iss = entities.find_issue_by_slug(ctx, slug)
    except (OSError, ValueError):
        return False
    return bool(iss) and iss.get("status") == "in-progress" and not iss.get("done")


def _notice_purged(ctx: str, slug: str) -> None:
    """Print one stderr notice per `(realpath(ctx), slug)` per process for a purged session."""
    key = (os.path.realpath(ctx), slug)
    if key in _PURGED_NOTICES:
        return
    _PURGED_NOTICES.add(key)
    print(
        f"[Along] Ledger of '{slug}' skipped: its session was purged (wrapped or archived).",
        file=sys.stderr,
    )


def append_event(ctx: str, slug: str, key: Optional[str], kind: str, path: Optional[str] = None,
                 ok: Optional[bool] = None, extra: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Append one ledger record to the blackboard of `slug` in `ctx`. `path` is already
    workspace-relative. `extra` adds the `EVENT_EXTRA_FIELDS` it holds (others are dropped);
    the record stays schema 1, readers ignore fields they do not know.
    If the session directory is missing, it is recreated for a live (`in-progress`) issue;
    for a purged session (closed, done, or missing issue) the write is skipped with one stderr
    notice and no ledger error. Any other failed write is reported (stderr + ledger_errors.json),
    not raised."""
    event: Dict[str, Any] = {"schema": EVENT_SCHEMA, "ts": _utc_now_iso(), "session": key, "slug": slug,
                             "kind": kind, "path": path, "path_kind": path_kind(path) if path else None,
                             "ok": ok}
    for field in EVENT_EXTRA_FIELDS:
        if extra and extra.get(field) is not None:
            event[field] = extra[field]
    ctx = live_context(ctx)  # a removed worktree writes to its primary [bug--worktree-remove-revokes-approval]
    sdir = get_session_dir(ctx, slug)
    if not os.path.isdir(sdir):
        if not _session_dir_is_live(ctx, slug):
            _notice_purged(ctx, slug)
            return None
        try:
            os.makedirs(sdir, exist_ok=True)
        except OSError as exc:
            _report_ledger_error(ctx, slug, str(exc))
            return None
    target = events_path(ctx, slug)
    try:
        with open(target, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(event, separators=(",", ":")) + "\n")
        if os.path.getsize(target) > _EVENTS_COMPACT_BYTES:
            _compact_events(ctx, slug)
    except FileNotFoundError as exc:
        if not os.path.isdir(sdir) and not _session_dir_is_live(ctx, slug):
            _notice_purged(ctx, slug)
            return None
        _report_ledger_error(ctx, slug, str(exc))
        return None
    except OSError as exc:
        _report_ledger_error(ctx, slug, str(exc))
        return None
    return event


def record_event(repo_root: str, key: Optional[str], kind: str, path: Optional[str] = None,
                 ok: Optional[bool] = None, extra: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """Ledger record for the issue session `key` is bound to; `path` relative to `repo_root`.
    Nothing for an unbound session (its changes stay unattributed)."""
    ctx, slug = bound_blackboard(repo_root, key)
    if not slug or not ctx:
        return None
    return append_event(ctx, slug, key, kind, workspace_path(repo_root, path) if path else None, ok, extra)


def load_events(ctx: str, slug: str) -> List[Dict[str, Any]]:
    """The ledger of `slug`, oldest first; unreadable lines are skipped. Records without a
    `schema` field are read as schema 1."""
    path = events_path(ctx, slug)
    out: List[Dict[str, Any]] = []
    if not os.path.isfile(path):
        return out
    try:
        text = textio.read_text(path, strict=False)
    except (OSError, UnicodeDecodeError):
        return out
    for line in text.splitlines():
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(event, dict) and event.get("kind"):
            event.setdefault("schema", EVENT_SCHEMA)
            out.append(event)
    return out


def _compact_events(ctx: str, slug: str) -> None:
    """Keep at most `EVENTS_MAX` events, dropping the oldest tool-call events first, then the
    oldest edit events: per-call `tool` records never push out attribution data.
    [bug--hook-otel-export-noop]"""
    events = load_events(ctx, slug)
    excess = len(events) - EVENTS_MAX
    if excess <= 0:
        return
    kept: List[Dict[str, Any]] = events
    for droppable in ("tool", "edit"):
        survivors: List[Dict[str, Any]] = []
        for event in kept:
            if excess > 0 and event.get("kind") == droppable:
                excess -= 1
                continue
            survivors.append(event)
        kept = survivors
    kept = kept[-EVENTS_MAX:]
    textio.write_text(events_path(ctx, slug),
                      "".join(json.dumps(e, separators=(",", ":")) + "\n" for e in kept), newline="\n")


def attributed_files(ctx: str, slug: str) -> Dict[str, Dict[str, Any]]:
    """{workspace path: {path_kind, edits, last, sessions}} from the edit events of `slug`."""
    files: Dict[str, Dict[str, Any]] = {}
    for event in load_events(ctx, slug):
        if event.get("kind") != "edit" or not event.get("path"):
            continue
        entry = files.setdefault(str(event["path"]), {"path_kind": event.get("path_kind") or "source",
                                                      "edits": 0, "last": None, "sessions": []})
        entry["edits"] += 1
        entry["last"] = event.get("ts")
        if event.get("session") and event["session"] not in entry["sessions"]:
            entry["sessions"].append(event["session"])
    return files


# ---------------------------------------------------------------------------
# Gate denials [feat--anti-silent-fallback-gate]
#
# An enforced gate denial is a `deny` ledger event. It is settled by a `resolve` event (the
# same target later went through), by a later `approve` event when the gate is procedural
# (the denial was the way to the plan), or disclosed by an `ack` event that counts once the
# user has replied after it.
# ---------------------------------------------------------------------------

DENIAL_OPEN: str = "open"
DENIAL_RESOLVED: str = "resolved"
DENIAL_ACKED: str = "acked"


#: How to settle a denial that cannot be retried; one meaning per command [bug--gates-ack-approve-confusion].
DENIAL_SETTLE_HINT = (
    "'along gates ack <id> --note \"...\"' (you told the user what was not done; "
    "settles once they replied after the denial) or 'along gates approve <id>' "
    "(the user already accepted it; needs their message after the denial)"
)


#: `via` of a denial whose gate was removed from the catalogue. [debt--gates-drop-command-parsing]
DENIAL_VIA_GATE_REMOVED = "gate-removed"


def _gate_removed(gate: Any) -> bool:
    from .hooks.declarative import is_removed_gate
    return is_removed_gate(gate)


#: `via` of a denial whose file target existed when denied and is gone now. [feat--gate-denial-lifecycle]
DENIAL_VIA_TARGET_GONE = "target-gone"


def _owner_active(ctx: str, owner: str, slug: str, current: Optional[str]) -> bool:
    """The session that recorded a denial is still working on `slug`: it is this session, or
    its binding still names the issue. [feat--gate-denial-lifecycle] REQ-2"""
    if not owner:
        return False
    if current and owner == current:
        return True
    binding = load_binding(ctx, owner)
    return bool(binding and _bare_slug(str(binding.get("slug") or "")) == _bare_slug(slug))


def short_session(key: Optional[str]) -> str:
    """`<runtime>--<first 8 of the id>` of a session key, for listings."""
    text = str(key or "")
    if not text:
        return "unknown"
    prefix, sep, rest = text.partition("--")
    return f"{prefix}--{rest[:8]}" if sep else text[:16]


def denial_age(ts: Any, now: Optional[datetime] = None) -> str:
    """Age of a denial as `12m`, `5h` or `3d` ('?' when the time cannot be read)."""
    at = _iso_to_epoch(str(ts or ""))
    if at is None:
        return "?"
    secs = max(0.0, (now or datetime.now(timezone.utc)).timestamp() - at)
    if secs < 3600:
        return f"{int(secs // 60)}m"
    if secs < 86400:
        return f"{int(secs // 3600)}h"
    return f"{int(secs // 86400)}d"


def denial_owner_text(d: Dict[str, Any]) -> str:
    """`session <short key>, <age>, active|inherited` of a denial item."""
    state = "active" if d.get("owner_active") else "inherited"
    return f"session {short_session(d.get('session'))}, {denial_age(d.get('ts'))}, {state}"


def settle_gone_targets(ctx: str, slug: str, key: Optional[str] = None) -> List[str]:
    """Settle the open denials whose file targets all existed when denied and none exists now
    (`resolve` via `target-gone`). A denied create and a denial without recorded paths (shell
    tools, denials recorded before paths were) never settle this way. Idempotent.
    [feat--gate-denial-lifecycle] REQ-1"""
    settled: List[str] = []
    key = key or current_session_key()
    for d in denial_status(ctx, slug):
        paths, existed = d.get("paths") or [], d.get("existed") or []
        if (d["state"] == DENIAL_RESOLVED or d.get("procedural") or not paths
                or len(existed) != len(paths) or not all(existed)):
            continue
        if any(os.path.lexists(os.path.join(ctx, *p.split("/"))) for p in paths):
            continue
        append_event(ctx, slug, key, "resolve", extra={
            "id": d["id"], "via": DENIAL_VIA_TARGET_GONE,
            "note": f"{', '.join(paths)} no longer exist{'s' if len(paths) == 1 else ''}",
        })
        settled.append(d["id"])
    return settled


def denial_status(ctx: str, slug: str) -> List[Dict[str, Any]]:
    """Every gate denial of `slug`, oldest first: id, gate, tool, target, reason, ts, session,
    paths / existed (file targets at denial time), owner_active / inherited (the recording
    session still works on the issue, or not), state (open | resolved | acked), via (retry |
    approve | target-gone | gate-removed | ...), note, and for an ack `verified`
    (True: the user replied after it; False: not yet; None: the runtime records no user
    messages, so the ack is allowed unverified, as for bypasses)."""
    denials: Dict[str, Dict[str, Any]] = {}
    order: List[str] = []
    approvals: List[int] = []
    for idx, event in enumerate(load_events(ctx, slug)):
        kind = event.get("kind")
        did = str(event.get("id") or "")
        if kind == "approve":
            approvals.append(idx)
        elif kind == "deny" and did:
            if did not in denials:
                order.append(did)
            denials[did] = {"id": did, "gate": event.get("gate"), "tool": event.get("tool"),
                            "target": event.get("target"), "reason": event.get("reason"),
                            "agent": event.get("agent") or event.get("subagent"),
                            "subagent": event.get("subagent") or event.get("agent"),
                            "subagent_id": event.get("subagent_id"),
                            "subagent_role": event.get("subagent_role"),
                            "ts": event.get("ts"), "session": event.get("session"),
                            "paths": [p for p in event.get("paths") or [] if isinstance(p, str)],
                            "existed": [bool(e) for e in event.get("existed") or []],
                            "procedural": bool(event.get("procedural")), "idx": idx,
                            "state": DENIAL_OPEN, "via": None, "note": None, "verified": None,
                            "ack_ts": None, "ack_session": None}
        elif kind == "resolve" and did in denials:
            denials[did].update(state=DENIAL_RESOLVED, via=event.get("via") or "retry",
                                note=event.get("note"))
        elif kind == "ack" and did in denials and denials[did]["state"] != DENIAL_RESOLVED:
            denials[did].update(state=DENIAL_ACKED, note=event.get("note"),
                                ack_ts=event.get("ts"), ack_session=event.get("session"))
    out: List[Dict[str, Any]] = []
    owners: Dict[str, bool] = {}
    current = current_session_key()
    for did in order:
        item = denials[did]
        owner = str(item.get("session") or "")
        if owner not in owners:
            owners[owner] = _owner_active(ctx, owner, slug, current)
        item["owner_active"] = owners[owner]
        item["inherited"] = not owners[owner]
        if item["state"] != DENIAL_RESOLVED and item["procedural"] and any(a > item["idx"] for a in approvals):
            item.update(state=DENIAL_RESOLVED, via="approve")
        if item["state"] != DENIAL_RESOLVED and _gate_removed(item.get("gate")):
            # The gate no longer exists: an upgrade must not leave the session held by it.
            item.update(state=DENIAL_RESOLVED, via=DENIAL_VIA_GATE_REMOVED)
        if item["state"] == DENIAL_ACKED:
            # The user's reply must follow the denial, not the ack: a decision the user gave
            # before the agent ran `ack` counts too [bug--gates-ack-approve-confusion].
            prompt = last_user_prompt_at(ctx, item["ack_session"])
            if prompt is None:
                item["verified"] = None
            else:
                p_at, d_at = _iso_to_epoch(prompt), _iso_to_epoch(str(item["ts"]))
                item["verified"] = bool(p_at is not None and d_at is not None and p_at > d_at)
        del item["idx"]
        out.append(item)
    return out


def denial_blockers(ctx: str, slug: str) -> List[str]:
    """Why `slug` cannot close because of its gate denials (empty when nothing holds it).
    Denials whose file target is gone are settled first; inherited ones still block, tagged."""
    settle_gone_targets(ctx, slug)
    items = denial_status(ctx, slug)
    open_items = [d for d in items if d["state"] == DENIAL_OPEN]
    waiting = [d for d in items if d["state"] == DENIAL_ACKED and d["verified"] is False]
    reasons: List[str] = []
    if open_items:
        reasons.append(f"{len(open_items)} gate denial(s) unresolved ({format_denials(open_items, 3, owner=True)}): "
                       f"retry within the gate's rules, or {DENIAL_SETTLE_HINT}")
    if waiting:
        reasons.append(f"{len(waiting)} acknowledged gate denial(s) awaiting the user's reply "
                       f"({format_denials(waiting, 3, owner=True)})")
    return reasons


def format_denials(items: List[Dict[str, Any]], limit: int = 5, include_slug: bool = False,
                   owner: bool = False) -> str:
    """`id [gate] target` for the first `limit` denials, `; `-separated; with `owner`, a denial
    recorded by a session that has ended is tagged `inherited from session <key>, <age>`."""
    parts = []
    for d in items[:limit]:
        target = str(d.get("target") or d.get("tool") or "")
        target = target if len(target) <= 60 else target[:57] + "..."
        agent = d.get("subagent_role") or d.get("agent") or d.get("subagent")
        by_agent = f" by subagent '{agent}'" if agent else ""
        issue_part = f" (issue: {d['slug']})" if include_slug and d.get("slug") else ""
        inherited = ""
        if owner and d.get("inherited"):
            inherited = f" (inherited from session {short_session(d.get('session'))}, {denial_age(d.get('ts'))})"
        parts.append(f"{d['id']} [{d.get('gate')}]{by_agent} {target}{issue_part}".rstrip() + inherited)
    if len(items) > limit:
        parts.append(f"+{len(items) - limit} more")
    return "; ".join(parts)


def settle_projection_denials(repo_root: str, slug: Optional[str] = None) -> List[str]:
    """Auto-settle projection_protection denials when projections are regenerated via canonical tools."""
    key = current_session_key()
    if not slug:
        ctx, slug = bound_blackboard(repo_root, key)
    else:
        ctx = repo_root
    if not ctx or not slug:
        return []
    denials = denial_status(ctx, slug)
    settled = []
    for d in denials:
        if d.get("state") != DENIAL_RESOLVED and d.get("gate") == "projection_protection":
            append_event(ctx, slug, key, "resolve", extra={
                "id": d["id"],
                "via": "superseded",
                "note": "Projections regenerated via canonical tool",
            })
            trace_event(repo_root, key, f"auto-settled denial {d['id']} [projection_protection]: superseded by canonical tool")
            settled.append(d["id"])
    return settled


# ---------------------------------------------------------------------------
# Recorded plan [bug--session-records-not-captured] REQ-1
# ---------------------------------------------------------------------------

PLAN_FILENAME: str = "plan.md"
_SCAFFOLD_PLAN_LINE = re.compile(r"^(# Living Plan:.*|Title:.*|## Steps|- \[[ x]\] Step (\d+): Step (\d+))$")
_PLAN_REVISION = re.compile(r"^## Revision (\d+) \(", re.MULTILINE)


def scaffold_plan_text(
    slug: str,
    title: str,
    steps: Optional[List[Dict[str, Any]]] = None,
) -> str:
    """Default placeholder plan text recognized by `is_scaffold_plan`."""
    step_items = steps if steps is not None else [{"step": 1, "title": "Step 1"}]
    step_lines = "\n".join(f"- [ ] Step {s['step']}: {s['title']}" for s in step_items)
    return (
        f"# Living Plan: {_bare_slug(slug)}\n\n"
        f"Title: {title}\n\n"
        f"## Steps\n{step_lines}\n"
    )


def is_scaffold_plan(text: Optional[str]) -> bool:
    """True when `text` holds nothing but the `init_session` scaffold (or nothing at all)."""
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        m = _SCAFFOLD_PLAN_LINE.match(line)
        if not m or (m.group(2) and m.group(2) != m.group(3)):
            return False
    return True


# ---------------------------------------------------------------------------
# Issue plans [feat--pre-approved-plans]
#
# An issue's plan lives next to its ticket, `.along/ISSUES/<type>--<slug>/plan.md`: committed,
# moved with the ticket, one living file for the whole issue (approved baseline, then
# revisions). Blackboards without an issue keep plan.md in their own directory.
#
# The ticket's `plan_status` says where the plan stands. `approved` is trusted only together
# with an approval event the CLI appended to `.along/.session/plan-approvals.jsonl`, which
# file tools may not write; a status written by hand, or approved on another machine, has
# no event here and the user is asked again.
# ---------------------------------------------------------------------------

PLAN_STATUS_FIELD: str = "plan_status"
PLAN_STATUSES: Tuple[str, ...] = ("needs-approval", "approved", "needs-rework")
PLAN_APPROVALS_FILENAME: str = "plan-approvals.jsonl"
APPROVED_VIA_ISSUE_PLAN = "issue-plan"
#: `issue_plan_state` results beyond the statuses themselves.
PLAN_READY = "ready"
PLAN_UNCONFIRMED = "unconfirmed"


def _bare_slug(slug: str) -> str:
    return slug.split("--", 1)[1] if "--" in slug else slug


def issue_file(repo_root: str, slug: str) -> Optional[str]:
    """The ticket of `slug` (or `<type>--<slug>`), open or done, found by file name."""
    from .entities import archive
    sdir = repo.state_dir(repo_root)
    bare = _bare_slug(slug)
    if "--" in slug:
        found = archive.locate(sdir, slug)
        if found:
            return found
    base = archive.issues_dir(sdir)
    if os.path.isdir(base):
        for name in sorted(os.listdir(base)):
            if name.endswith(".md") and name[:-3].split("--", 1)[-1] == bare \
                    and os.path.isfile(os.path.join(base, name)):
                return os.path.join(base, name)
    return archive.locate_by_slug(sdir, bare)


def issue_dir_for(issue_path: str) -> str:
    """The folder that goes with a ticket file: the ticket path without `.md`."""
    return os.path.splitext(issue_path)[0]


def issue_plan_file(repo_root: str, slug: str) -> Optional[str]:
    path = issue_file(repo_root, slug)
    return os.path.join(issue_dir_for(path), PLAN_FILENAME) if path else None


def plan_path(repo_root: str, slug: str) -> str:
    """The issue's plan when the issue exists, else the blackboard's own plan.md.

    A plan an agent wrote into the blackboard of an issue (older instructions, sessions begun
    before plans moved to the issue folder) is moved into the issue folder on first use.
    """
    board_plan = os.path.join(get_session_dir(repo_root, slug), PLAN_FILENAME)
    issue_plan = issue_plan_file(repo_root, slug)
    if not issue_plan:
        return board_plan
    if not os.path.exists(issue_plan) and os.path.isfile(board_plan):
        text = textio.read_text(board_plan, strict=False)
        if not is_scaffold_plan(text):
            os.makedirs(os.path.dirname(issue_plan), exist_ok=True)
            textio.write_text(issue_plan, text, newline="\n")
        try:
            os.remove(board_plan)
        except OSError:
            pass
    return issue_plan


def read_plan(repo_root: str, slug: str) -> str:
    path = plan_path(repo_root, slug)
    return textio.read_text(path, strict=False) if os.path.isfile(path) else ""


def plan_recorded(repo_root: str, slug: str) -> bool:
    """True when the slug's plan holds more than the scaffold."""
    return not is_scaffold_plan(read_plan(repo_root, slug))


def _write_plan_revision(path: str, slug: str, text: str, source: str, reason: Optional[str] = None) -> int:
    """Write `text` into the plan at `path` as its next revision; 0 when it is the latest already."""
    current = textio.read_text(path, strict=False) if os.path.isfile(path) else ""
    stamp = f"({_utc_now_iso()}, {source})"
    why = f"Reason: {reason.strip()}\n\n" if reason and reason.strip() else ""
    if is_scaffold_plan(current):
        revision = 1
        content = f"# Living Plan: {_bare_slug(slug)}\n\n## Revision 1 {stamp}\n\n{why}{text}\n"
    else:
        if current.rstrip().endswith(text):
            return 0
        found = [int(n) for n in _PLAN_REVISION.findall(current)]
        # A plan written into plan.md directly (along-team) is revision 1.
        revision = (max(found) if found else 1) + 1
        content = current.rstrip("\n") + f"\n\n## Revision {revision} {stamp}\n\n{why}{text}\n"
    os.makedirs(os.path.dirname(path), exist_ok=True)
    textio.write_text(path, content, newline="\n")
    return revision


def record_plan(repo_root: str, slug: str, text: str, source: str, key: Optional[str] = None,
                reason: Optional[str] = None) -> int:
    """Write a plan into the slug's plan (`plan_path`); returns its revision number.

    The scaffold is replaced by revision 1; a later plan is appended as the next revision, so
    earlier revisions stay. A plan identical to the latest one is not recorded again (0).
    """
    text = (text or "").strip()
    if not text:
        return 0
    if not load_state(repo_root, slug):
        init_session(repo_root, slug)
    revision = _write_plan_revision(plan_path(repo_root, slug), slug, text, source, reason)
    if revision:
        append_trace(repo_root, slug, f"plan recorded: revision {revision} ({source})"
                     + (f": {reason.strip()}" if reason and reason.strip() else ""))
        append_event(repo_root, slug, key or current_session_key(), "plan")
    return revision


def write_issue_plan(repo_root: str, slug: str, text: str, source: str, reason: Optional[str] = None) -> int:
    """Record a plan for an issue that has not started: no blackboard is created."""
    path = issue_plan_file(repo_root, slug)
    text = (text or "").strip()
    if not path or not text:
        return 0
    return _write_plan_revision(path, slug, text, source, reason)


def plan_status(repo_root: str, slug: str) -> Optional[str]:
    """The ticket's `plan_status`, or None (no ticket, or no plan yet)."""
    from . import frontmatter
    path = issue_file(repo_root, slug)
    if not path:
        return None
    try:
        fm, _, _ = frontmatter.try_parse(textio.read_text(path, strict=False), path=path)
    except (OSError, ValueError):
        return None
    value = str(fm.get(PLAN_STATUS_FIELD) or "").strip().lower()
    return value or None


def set_plan_status(repo_root: str, slug: str, status: str) -> None:
    from . import frontmatter
    if status not in PLAN_STATUSES:
        raise ValueError(f"Invalid plan status '{status}'. Allowed: {', '.join(PLAN_STATUSES)}")
    path = issue_file(repo_root, slug)
    if not path:
        raise ValueError(f"Issue '{slug}' not found.")
    content = textio.read_text(path)
    textio.write_text(path, frontmatter.update(content, {PLAN_STATUS_FIELD: status}, path=path), newline="\n")


def _plan_approvals_file(repo_root: str) -> str:
    return os.path.join(repo.state_dir(repo_root), ".session", PLAN_APPROVALS_FILENAME)


def plan_approval_events(repo_root: str, slug: str) -> List[Dict[str, Any]]:
    """Approval log entries for `slug`, oldest first."""
    path = _plan_approvals_file(repo_root)
    if not os.path.isfile(path):
        return []
    bare = _bare_slug(slug)
    out: List[Dict[str, Any]] = []
    for line in textio.read_text(path, strict=False).splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and item.get("slug") == bare:
            out.append(item)
    return out


def record_plan_approval_event(repo_root: str, slug: str, event: str, via: Optional[str] = None,
                               key: Optional[str] = None, reason: Optional[str] = None,
                               verify: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Append `approve` / `rework` for `slug` to the approval log (written only by the CLI)."""
    item: Dict[str, Any] = {"slug": _bare_slug(slug), "event": event, "at": _utc_now_iso()}
    if via:
        item["via"] = via
    if key:
        item["session"] = key
    if reason:
        item["reason"] = reason
    if verify is not None:
        item["verify"] = dict(verify)
    path = _plan_approvals_file(repo_root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(item) + "\n")
    return item


def merge_plan_approvals(src_root: str, dst_root: str) -> int:
    """Carry the approval log of checkout `src_root` into `dst_root`; returns entries added.

    Entries already in `dst_root` are kept once; the result is ordered by `at` so the latest
    approve / rework of a slug stays last. Used before a worktree is removed: its log is not
    linked to the primary. [bug--worktree-remove-revokes-approval] REQ-3
    """
    src = _plan_approvals_file(src_root)
    if not os.path.isfile(src):
        return 0
    dst = _plan_approvals_file(dst_root)
    dst_lines = textio.read_text(dst, strict=False).splitlines() if os.path.isfile(dst) else []
    seen = {line.strip() for line in dst_lines if line.strip()}
    added = [line.strip() for line in textio.read_text(src, strict=False).splitlines()
             if line.strip() and line.strip() not in seen]
    added = list(dict.fromkeys(added))
    if not added:
        return 0

    def _at(line: str) -> float:
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            return 0.0
        epoch = _iso_to_epoch(str(item.get("at") or "")) if isinstance(item, dict) else None
        return float(epoch) if epoch is not None else 0.0

    merged = sorted([line.strip() for line in dst_lines if line.strip()] + added, key=_at)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    textio.write_text(dst, "\n".join(merged) + "\n", newline="\n")
    return len(added)


def rebind_context(repo_root: str, old_ctx: str, new_ctx: str) -> List[str]:
    """Point every binding whose context is `old_ctx` at `new_ctx`; returns the session keys.

    Approval fields stay as they are: the bound issue and its ledger are the same, only the
    checkout changed. [bug--worktree-remove-revokes-approval] REQ-1
    """
    root = binding_root(repo_root)
    old_key = os.path.normcase(os.path.realpath(os.path.normpath(old_ctx)))
    new_rel = repo.canonical_relpath(new_ctx, root)
    moved: List[str] = []
    for data in list_bindings(repo_root):
        rel = data.get("context") or "."
        here = os.path.normcase(os.path.realpath(os.path.normpath(os.path.join(root, rel))))
        if here != old_key or not data.get("key"):
            continue
        data["context"] = new_rel
        save_binding(repo_root, str(data["key"]), data)
        moved.append(str(data["key"]))
    return moved


def approved_verify_snapshot(repo_root: str, slug: str) -> Optional[Dict[str, Any]]:
    """The verify block of the latest approve event for slug, or None."""
    events = plan_approval_events(repo_root, slug)
    if not events:
        return None
    latest = events[-1]
    if latest.get("event") == "approve" and "verify" in latest:
        val = latest.get("verify")
        return dict(val) if isinstance(val, dict) else {}
    return None


def plan_approval_confirmed(repo_root: str, slug: str, since: Optional[str] = None) -> bool:
    """True when the latest approval event for `slug` (newer than `since`) is an approval."""
    events = plan_approval_events(repo_root, slug)
    if not events or events[-1].get("event") != "approve":
        return False
    if since:
        at, floor = _iso_to_epoch(events[-1].get("at") or ""), _iso_to_epoch(since)
        return at is not None and floor is not None and at >= floor
    return True


def issue_plan_state(repo_root: str, slug: str) -> Optional[str]:
    """`ready` (approved, confirmed here, plan present), `unconfirmed` (approved without an
    approval event here), the other `plan_status` values, or None (no plan)."""
    status = plan_status(repo_root, slug)
    if status != "approved":
        return status
    path = issue_plan_file(repo_root, slug)
    if not path or is_scaffold_plan(textio.read_text(path, strict=False) if os.path.isfile(path) else ""):
        return None
    return PLAN_READY if plan_approval_confirmed(repo_root, slug) else PLAN_UNCONFIRMED


def plan_approved_for_close(repo_root: str, slug: str) -> bool:
    """The issue's plan was approved through a recorded approval, by any session.

    Closing reads no session key: an approval given in an earlier session still counts.
    `plan_status: approved` without an approval event (`unconfirmed`) does not.
    [bug--wrap-ignores-plan-approval]
    """
    st = load_state(repo_root, slug) or {}
    return bool(st.get("plan_approved")) or issue_plan_state(repo_root, slug) == PLAN_READY


def approve_issue_plan(repo_root: str, slug: str, via: str, key: Optional[str] = None,
                       verify: Optional[Dict[str, Any]] = None) -> bool:
    """Mark the ticket's plan approved and log the approval. False when there is no ticket."""
    ipath = issue_file(repo_root, slug)
    if not ipath:
        return False
    if verify is None:
        try:
            from . import entities
            iss = entities.find_issue_by_slug(repo_root, slug)
            if iss and iss.get("frontmatter") and isinstance(iss["frontmatter"].get("verify"), dict):
                verify = dict(iss["frontmatter"]["verify"])
        except (OSError, ValueError, KeyError):
            pass
    set_plan_status(repo_root, slug, "approved")
    record_plan_approval_event(repo_root, slug, "approve", via=via, key=key, verify=verify)

    try:
        from . import frontmatter, planscope
        from .hooks import containment
        plan_content = read_plan(repo_root, slug)
        paths = planscope.plan_paths(plan_content)
        if paths:
            raw_fm = textio.read_text(ipath, strict=False) if os.path.isfile(ipath) else ""
            mapping, _body, _err = frontmatter.try_parse(raw_fm)
            current_allowed_roots = (
                containment._as_list(mapping.get("read_roots"))
                + containment._as_list(mapping.get("allowed_roots"))
            ) if mapping else []
            current_write_scope = containment._as_list(mapping.get("write_scope")) if mapping else []
            b_root = binding_root(repo_root)
            grant, rejected = planscope.split_grantable(
                paths, repo_root, b_root, current_allowed_roots
            )
            if grant:
                new_scope = list(current_write_scope)
                changed = False
                for p in grant:
                    if p not in new_scope:
                        new_scope.append(p)
                        changed = True
                if changed:
                    content = textio.read_text(ipath)
                    textio.write_text(
                        ipath,
                        frontmatter.update(content, {"write_scope": new_scope}, path=ipath),
                        newline="\n",
                    )
                print(f"-> Plan grants write scope: {', '.join(grant)}")
            if rejected:
                print(f"[Notice] Not granted (outside workspace): {', '.join(rejected)}")
    except (OSError, ValueError) as e:
        print(f"[Notice] Plan write-scope inspection skipped: {e}")

    return True


def request_plan_rework(repo_root: str, slug: str, reason: str, key: Optional[str] = None) -> None:
    """The plan cannot be followed within the ticket: `needs-rework`, the reason kept in the plan."""
    set_plan_status(repo_root, slug, "needs-rework")
    record_plan_approval_event(repo_root, slug, "rework", key=key, reason=reason)
    path = issue_plan_file(repo_root, slug)
    if path:
        current = textio.read_text(path, strict=False) if os.path.isfile(path) else ""
        note = f"## Rework requested ({_utc_now_iso()})\n\n{reason.strip()}\n"
        os.makedirs(os.path.dirname(path), exist_ok=True)
        textio.write_text(path, (current.rstrip("\n") + "\n\n" if current.strip() else "") + note, newline="\n")


def missing_reviews(repo_root: str, slug: str) -> List[int]:
    """Passed steps of a role-based blackboard that lack reviews/step-N.md."""
    st = load_state(repo_root, slug)
    if not is_role_based(st):
        return []
    return [int(s.get("step", 0)) for s in st.get("steps", [])
            if s.get("status") == "passed" and not os.path.isfile(review_file(repo_root, slug, int(s.get("step", 0))))]


def completion_problems(repo_root: str, slug: str) -> List[str]:
    """Why a role-based blackboard may not be purged yet (empty when it may)."""
    st = load_state(repo_root, slug)
    if not is_role_based(st):
        return []
    problems = [f"step {s.get('step')} '{s.get('title')}' is {s.get('status')}"
                for s in st.get("steps", []) if s.get("status") != "passed"]
    problems += [f"step {n} passed without reviews/step-{n}.md" for n in missing_reviews(repo_root, slug)]
    return problems


_SCAFFOLD_RESEARCH_LINE = re.compile(
    r"^(# Research & Findings:.*|## Target Symbols and Files|## Constraints & Risks|## Architectural Patterns)$")


def is_scaffold_research(text: Optional[str]) -> bool:
    """True when research.md holds only the default scaffold headings (or is empty)."""
    if not text:
        return True
    return all(_SCAFFOLD_RESEARCH_LINE.match(line.strip()) for line in text.splitlines() if line.strip())


_is_scaffold_research = is_scaffold_research


def _is_scaffold_steps(steps: List[Dict[str, Any]]) -> bool:
    """Generic `Step N` titles, none ever started: the scaffold's step list, not a plan."""
    return all(s.get("title") == f"Step {s.get('step')}" and s.get("status") == "pending"
               and not s.get("started") for s in steps)


def render_blackboard_markdown(repo_root: str, slug: str, reason: Optional[str] = None) -> str:
    """The blackboard as a session-log section (steps, research, trace, notes, reviews), or ''.

    `along wrap`, `along scratch purge` and `along issue done` write it into the session log
    before the blackboard is deleted. Scaffold placeholders (template plan, empty research
    headings, the generic step list) are not rendered as content; `reason` is why the
    blackboard was archived without completing. See [feat--wrap-session-log-from-blackboard],
    [bug--session-records-not-captured].
    """
    sdir = get_session_dir(repo_root, slug)
    st = load_state(repo_root, slug)
    if not st or not os.path.isdir(sdir):
        return ""

    def _read(name: str) -> str:
        path = os.path.join(sdir, name)
        return textio.read_text(path, strict=False).strip() if os.path.isfile(path) else ""

    def _demote(text: str) -> str:
        # Nest the file's own headings under the section's level-3 headings (not inside fences).
        lines, in_fence = [], False
        for line in text.splitlines():
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
            lines.append("###" + line if line.startswith("#") and not in_fence else line)
        return "\n".join(lines)

    out = [f"## Blackboard Record\n",
           f"Execution mode: {st.get('execution_mode', 'direct')}; plan revision "
           f"{st.get('plan_revision', 1)}; approved: {str(bool(st.get('plan_approved'))).lower()}.\n"]
    if reason:
        out.append(f"Archived without completing: {reason}\n")
    steps = st.get("steps", [])
    if steps and not _is_scaffold_steps(steps):
        out.append("| Step | Title | Status | Retries | Review |")
        out.append("| --- | --- | --- | --- | --- |")
        for s in steps:
            n = int(s.get("step", 0))
            has_review = "yes" if os.path.isfile(review_file(repo_root, slug, n)) else "no"
            out.append(f"| {n} | {s.get('title', '')} | {s.get('status', '')} | {s.get('retries', 0)} | {has_review} |")
        out.append("")
    # Denied tool calls that were not redone: what the work left out [feat--anti-silent-fallback-gate].
    unsettled = [d for d in denial_status(repo_root, slug) if d["state"] != DENIAL_RESOLVED]
    if unsettled:
        out.append("### Disclosed Gate Denials\n")
        for d in unsettled:
            state = "acknowledged" if d["state"] == DENIAL_ACKED else "never resolved"
            if d.get("inherited"):
                state += f", inherited from session {short_session(d.get('session'))}"
            out.append(f"- {d['id']} [{d.get('gate')}] {d.get('target') or d.get('tool') or ''} "
                       f"({state}){': ' + str(d['note']) if d.get('note') else ''}")
        out.append("")
    # Attributed files go to the log's `files:` front matter (`attributed_file_list`), and
    # the approved plan is not copied: git and the plan gate already hold both
    # [debt--entity-model-slimming]. An issue's plan is committed in its issue folder.
    plan_file = issue_plan_file(repo_root, slug)
    if plan_file and os.path.isfile(plan_file):
        revisions = len(_PLAN_REVISION.findall(textio.read_text(plan_file, strict=False)))
        out.append(f"Plan: kept with the issue (`{os.path.basename(issue_dir_for(plan_file))}/plan.md`, "
                   f"{revisions or 1} revision(s)).\n")
    for title, name in (("Research", "research.md"), ("Execution Trace", TRACE_FILENAME)):
        text = _read(name)
        if name == "research.md" and is_scaffold_research(text):
            continue
        if text:
            out.append(f"### {title}\n\n{_demote(text)}\n")
    notes_text = _read("notes.md")
    if notes_text:
        out.append(f"### Notes\n\n{_demote(notes_text)}\n")
    rdir = os.path.join(sdir, "reviews")
    if os.path.isdir(rdir):
        for name in sorted(os.listdir(rdir)):
            text = _read(os.path.join("reviews", name))
            if name.endswith(".md") and text:
                out.append(f"### Review {name[:-3]}\n\n{_demote(text)}\n")
    from . import handoff
    from .runner import format_usage_summary
    agg_usage, usage_runs = handoff.aggregate_run_usage(handoff.list_run_records(repo_root, slug))
    if agg_usage and usage_runs:
        out.append("### Token Usage\n")
        if len(usage_runs) > 1:
            out.append(f"- **Total ({len(usage_runs)} runs)**: {format_usage_summary(agg_usage)}")
        for rec in usage_runs:
            rid = rec.get("run_id") or "unknown"
            rt = rec.get("runtime") or "unknown"
            role = rec.get("role") or "unknown"
            out.append(f"- `{rid}` ({rt}/{role}): {format_usage_summary(rec.get('usage'))}")
        out.append("")
    bb = load_blackboard(repo_root, slug)
    if bb and any(bb.get(k) for k in ALLOWED_BLACKBOARD_KEYS):
        out.append("### Structured Working Context\n")
        hypos = bb.get("active_hypotheses")
        if hypos:
            out.append("#### Active Hypotheses\n")
            if isinstance(hypos, dict):
                for hk, hv in sorted(hypos.items()):
                    val_str = json.dumps(hv, ensure_ascii=True) if isinstance(hv, (dict, list)) else str(hv)
                    out.append(f"- **{hk}**: {val_str}")
            elif isinstance(hypos, list):
                for item in hypos:
                    val_str = json.dumps(item, ensure_ascii=True) if isinstance(item, (dict, list)) else str(item)
                    out.append(f"- {val_str}")
            out.append("")
        symbols = bb.get("discovered_symbols")
        if symbols:
            out.append("#### Discovered Symbols\n")
            if isinstance(symbols, dict):
                for sk, sv in sorted(symbols.items()):
                    out.append(f"- `{sk}`: {sv}")
            elif isinstance(symbols, list):
                for item in symbols:
                    out.append(f"- `{item}`")
            out.append("")
        touched = bb.get("touched_files")
        if touched:
            out.append("#### Touched Files\n")
            for tf in touched:
                out.append(f"- `{tf}`")
            out.append("")
        defects = bb.get("open_defects")
        if defects:
            out.append("#### Open Defects\n")
            if isinstance(defects, dict):
                for dk, dv in sorted(defects.items()):
                    val_str = json.dumps(dv, ensure_ascii=True) if isinstance(dv, (dict, list)) else str(dv)
                    out.append(f"- **{dk}**: {val_str}")
            elif isinstance(defects, list):
                for item in defects:
                    val_str = json.dumps(item, ensure_ascii=True) if isinstance(item, (dict, list)) else str(item)
                    out.append(f"- {val_str}")
            out.append("")
        custom = bb.get("custom")
        if custom:
            out.append("#### Custom Variables\n")
            for ck, cv in sorted(custom.items()):
                val_str = json.dumps(cv, ensure_ascii=True) if isinstance(cv, (dict, list)) else str(cv)
                out.append(f"- **{ck}**: {val_str}")
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def unrecorded_files(repo_root: str, slug: str) -> List[str]:
    """Relative paths of any files in the blackboard that would be deleted unrecorded.

    A file is considered recorded or safely accounted for if:
    - state.json (engine state, rendered in header and steps table)
    - blackboard.json (structured working context, rendered in Structured Working Context)
    - events.jsonl (engine ledger, kept as the log's `files:` front matter)
    - plan.md, living_plan.md (checked by the plan gate at wrap; not copied into the log)
    - research.md (rendered under Research if edited, or recognized scaffold)
    - execution_trace.md (rendered under Execution Trace)
    - notes.md (rendered under Notes)
    - reviews/*.md (rendered under Review <step>)

    Any other file (e.g. unknown scripts, data dumps, non-md reviews) is unrecorded.
    """
    sdir = get_session_dir(repo_root, slug)
    if not os.path.isdir(sdir):
        return []
    unrecorded: List[str] = []
    known_root = {
        STATE_FILENAME,
        BLACKBOARD_FILENAME,
        EVENTS_FILENAME,
        PLAN_FILENAME,
        "living_plan.md",
        "research.md",
        TRACE_FILENAME,
        "notes.md",
        "handoff.md",
        STATE_LOCK_FILENAME,
        "claim.lock",
    }
    for root, dirs, files in os.walk(sdir):
        dirs.sort()
        files.sort()
        for f in files:
            full_path = os.path.join(root, f)
            rel_path = repo.canonical_relpath(full_path, sdir)
            if "/" not in rel_path:
                if rel_path in known_root:
                    continue
                unrecorded.append(rel_path)
            else:
                parts = rel_path.split("/")
                if parts[0] == "reviews" and len(parts) == 2 and parts[1].endswith(".md"):
                    continue
                if parts[0] == "runs" and len(parts) == 2 and (
                    parts[1].endswith(".json")
                    or parts[1].endswith(".events.jsonl")
                    or parts[1].endswith(".checkpoint.json")
                    or parts[1].endswith(".transcript.log")
                    or parts[1].endswith(".transcript.ndjson")
                ):
                    continue
                if parts[0] == "questions" and len(parts) == 2 and parts[1].endswith(".md"):
                    continue
                unrecorded.append(rel_path)
    return unrecorded



def record_fallback(repo_root: str, slug: str, reason: str) -> Dict[str, Any]:
    """Switch a blackboard to single-agent execution, keeping the reason in the trace."""
    with state_lock(repo_root, slug):
        st = load_state(repo_root, slug) or init_session(repo_root, slug)
        st["execution_mode"] = "direct"
        save_state(repo_root, slug, st)
    append_trace(repo_root, slug, f"Single-agent fallback: {reason}")
    return st


def init_session(
    repo_root: str,
    slug: str,
    title: Optional[str] = None,
    total_steps: Optional[int] = None,
    step_titles: Optional[List[str]] = None,
    retry_limit: int = DEFAULT_RETRY_LIMIT,
    force_restart: bool = False,
    execution_mode: str = "direct",
    profile: Optional[str] = None,
) -> Dict[str, Any]:
    """Initialize or load session blackboard with plan.md, research.md, reviews/, and state.json."""
    with state_lock(repo_root, slug):
        return _init_session_unlocked(
            repo_root, slug, title, total_steps, step_titles, retry_limit,
            force_restart, execution_mode, profile,
        )


def _init_session_unlocked(
    repo_root: str,
    slug: str,
    title: Optional[str] = None,
    total_steps: Optional[int] = None,
    step_titles: Optional[List[str]] = None,
    retry_limit: int = DEFAULT_RETRY_LIMIT,
    force_restart: bool = False,
    execution_mode: str = "direct",
    profile: Optional[str] = None,
) -> Dict[str, Any]:
    """Initialize or load session blackboard with plan.md, research.md, reviews/, and state.json."""
    session_dir = get_session_dir(repo_root, slug)
    reviews_dir = os.path.join(session_dir, "reviews")
    os.makedirs(reviews_dir, exist_ok=True)

    if execution_mode not in EXECUTION_MODES:
        raise ValueError(f"Invalid execution mode '{execution_mode}'. Allowed: {', '.join(EXECUTION_MODES)}")
    existing_state = load_state(repo_root, slug)
    if existing_state and not force_restart:
        needs_save = False
        if execution_mode == "role-based" and existing_state.get("execution_mode") != "role-based":
            existing_state["execution_mode"] = "role-based"
            needs_save = True
        if profile is not None and existing_state.get("profile") != profile:
            existing_state["profile"] = profile
            needs_save = True
        if needs_save:
            save_state(repo_root, slug, existing_state)
        return existing_state

    plan_revision = 1
    preserve_approval = False
    key = current_session_key()
    if existing_state and force_restart:
        plan_revision = existing_state.get("plan_revision", 1) + 1
    if force_restart:
        preserve_approval = (
            issue_plan_state(repo_root, slug) == PLAN_READY
            or is_plan_approved(repo_root, slug=slug, key=key)
        )

    now = _utc_now_iso()
    effective_title = title or slug

    # Initialize step structures
    steps_list: List[Dict[str, Any]] = []
    if step_titles:
        for idx, stitle in enumerate(step_titles, start=1):
            steps_list.append({
                "step": idx,
                "title": stitle,
                "status": "pending",
                "retries": 0,
                "started": None,
                "completed": None,
            })
    else:
        count = total_steps if total_steps and total_steps > 0 else 1
        for idx in range(1, count + 1):
            steps_list.append({
                "step": idx,
                "title": f"Step {idx}",
                "status": "pending",
                "retries": 0,
                "started": None,
                "completed": None,
            })

    state: Dict[str, Any] = {
        "slug": slug,
        "title": effective_title,
        "status": "in-progress",
        "execution_mode": execution_mode,
        "phase": "execution" if preserve_approval else DEFAULT_PHASE,
        "plan_approved": True if preserve_approval else False,
        "current_step": 1,
        "total_steps": len(steps_list),
        "retry_limit": retry_limit,
        "plan_revision": plan_revision,
        "created": now,
        "updated": now,
        "steps": steps_list,
    }
    if profile:
        state["profile"] = profile
    save_state(repo_root, slug, state)

    if preserve_approval:
        needs_approve_event = (
            not existing_state
            or not existing_state.get("plan_approved")
            or not any(e.get("kind") == "approve" for e in load_events(repo_root, slug))
            or any(d.get("state") == DENIAL_OPEN and d.get("procedural") for d in denial_status(repo_root, slug))
        )
        if needs_approve_event:
            append_event(repo_root, slug, key, "approve")

    # Initialize plan.md; an issue's plan lives in its issue folder and gets no scaffold.
    plan_file = os.path.join(session_dir, "plan.md")
    if issue_plan_file(repo_root, slug) is None and (not os.path.exists(plan_file) or force_restart):
        plan_content = scaffold_plan_text(slug, effective_title, steps=steps_list)
        textio.write_text(plan_file, plan_content, newline="\n")

    # Initialize research.md
    research_file = os.path.join(session_dir, "research.md")
    if not os.path.exists(research_file) or force_restart:
        research_content = (
            f"# Research & Findings: {slug}\n\n"
            f"## Target Symbols and Files\n\n"
            f"## Constraints & Risks\n\n"
            f"## Architectural Patterns\n"
        )
        textio.write_text(research_file, research_content, newline="\n")

    # Initialize blackboard.json
    bb_file = get_blackboard_file(repo_root, slug)
    if not os.path.exists(bb_file) or force_restart:
        save_blackboard(repo_root, slug, make_default_blackboard())

    return state


def update_state(
    repo_root: str,
    slug: str,
    current_step: Optional[int] = None,
    step_status: Optional[str] = None,
    status: Optional[str] = None,
    phase: Optional[str] = None,
    plan_approved: Optional[bool] = None,
    plan_revision: Optional[int] = None,
    increment_retry: bool = False,
    max_retries: Optional[int] = None,
    profile: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Update session state under the per-session lock. Returns (updated_state, retry_exhausted)."""
    with state_lock(repo_root, slug):
        return _update_state_unlocked(
            repo_root, slug, current_step, step_status, status, phase, plan_approved,
            plan_revision, increment_retry, max_retries, profile,
        )


def _update_state_unlocked(
    repo_root: str,
    slug: str,
    current_step: Optional[int] = None,
    step_status: Optional[str] = None,
    status: Optional[str] = None,
    phase: Optional[str] = None,
    plan_approved: Optional[bool] = None,
    plan_revision: Optional[int] = None,
    increment_retry: bool = False,
    max_retries: Optional[int] = None,
    profile: Optional[str] = None,
) -> Tuple[Dict[str, Any], bool]:
    """Update session state. Returns tuple (updated_state, retry_exhausted_bool)."""
    state = load_state(repo_root, slug)
    if not state:
        state = init_session(repo_root, slug)
    changes: List[str] = []

    if status:
        state["status"] = status

    if profile is not None:
        state["profile"] = profile

    if phase and phase != state.get("phase"):
        changes.append(f"phase: {state.get('phase', DEFAULT_PHASE)} -> {phase}")
    if phase:
        if phase not in SESSION_PHASES:
            raise ValueError(f"Invalid session phase '{phase}'. Allowed: {', '.join(SESSION_PHASES)}")
        state["phase"] = phase

    if plan_approved is not None:
        state["plan_approved"] = bool(plan_approved)

    if plan_revision is not None:
        state["plan_revision"] = int(plan_revision)

    target_step = current_step if current_step is not None else state.get("current_step", 1)
    state["current_step"] = target_step

    retry_limit = max_retries if max_retries is not None else state.get("retry_limit", DEFAULT_RETRY_LIMIT)
    retry_exhausted = False

    steps = state.get("steps", [])
    step_entry: Optional[Dict[str, Any]] = None
    for s in steps:
        if s.get("step") == target_step:
            step_entry = s
            break

    if not step_entry:
        step_entry = {
            "step": target_step,
            "title": f"Step {target_step}",
            "status": "pending",
            "retries": 0,
            "started": None,
            "completed": None,
        }
        steps.append(step_entry)
        steps.sort(key=lambda x: x.get("step", 0))
        state["steps"] = steps
        state["total_steps"] = len(steps)

    now = _utc_now_iso()
    if step_status and step_status != step_entry.get("status"):
        changes.append(f"step {target_step}: {step_entry.get('status')} -> {step_status}")
    if step_status:
        step_entry["status"] = step_status
        if step_status == "in-progress" and not step_entry.get("started"):
            step_entry["started"] = now
        elif step_status in ("passed", "done", "completed"):
            step_entry["completed"] = now

    if increment_retry:
        retries = step_entry.get("retries", 0) + 1
        step_entry["retries"] = retries
        if retries > retry_limit:
            retry_exhausted = True
            step_entry["status"] = "failed"
        changes.append(f"step {target_step}: retry {retries}/{retry_limit}"
                       + (" (exhausted)" if retry_exhausted else ""))

    save_state(repo_root, slug, state)
    for change in changes:
        append_trace(repo_root, slug, change)
    # No repository-wide pointer: parallel sessions read their own bindings
    # [bug--session-state-cross-session-leak].
    return state, retry_exhausted


def get_session_profile(repo_root: str, slug: Optional[str] = None, key: Optional[str] = None) -> Optional[str]:
    """Resolve profile from session binding or state.json."""
    key = key or current_session_key()
    if key:
        b = load_binding(repo_root, key)
        if b and b.get("profile"):
            return str(b["profile"]).strip().lower()
        if not slug and b:
            slug = b.get("slug")
    if slug:
        st = load_state(repo_root, slug)
        if st and st.get("profile"):
            return str(st["profile"]).strip().lower()
    return None


def purge_session(repo_root: str, slug: str, key: Optional[str] = None, complete: bool = False) -> bool:
    """Remove ephemeral session blackboard directory and every binding to `slug`.

    With `complete` (`along wrap`), the session `key` (default: this process's session) keeps
    a completion token for `slug` when it had an approved plan for it.
    True if the blackboard was purged, False if it did not exist.
    """
    unrecorded = unrecorded_files(repo_root, slug)
    if unrecorded:
        raise RuntimeError(
            f"Refusing to purge blackboard '{slug}': unknown non-scaffold file(s): "
            f"{', '.join(unrecorded)}"
        )
    if complete:
        record_completion_token(repo_root, key or current_session_key(), slug)
    unbind_slug(repo_root, slug)
    _clear_ledger_error(repo_root, slug)
    gst = load_global_session_state(repo_root)
    if gst and gst.get("active_slug") == slug:
        try:
            os.remove(get_global_session_file(repo_root))
        except OSError:
            pass
    session_dir = get_session_dir(repo_root, slug)
    if os.path.exists(session_dir):
        shutil.rmtree(session_dir)
        return True
    return False


def format_state_summary(state: Dict[str, Any]) -> str:
    """Format a clean ASCII summary of the session state."""
    slug = state.get("slug", "unknown")
    status = state.get("status", "unknown")
    phase = state.get("phase", DEFAULT_PHASE)
    approved = state.get("plan_approved", False)
    title = state.get("title", slug)
    curr = state.get("current_step", 1)
    total = state.get("total_steps", 1)
    rev = state.get("plan_revision", 1)
    limit = state.get("retry_limit", DEFAULT_RETRY_LIMIT)

    lines = [
        f"Session:  {slug} (status: {status})",
        f"Title:    {title}",
        f"Phase:    {phase} (plan_approved: {approved})",
        f"Step:     {curr} of {total} (Plan Rev {rev}, Retry Limit: {limit})",
        "Steps:"
    ]

    for s in state.get("steps", []):
        s_idx = s.get("step", 0)
        s_title = s.get("title", "")
        s_status = s.get("status", "pending")
        s_retries = s.get("retries", 0)
        marker = "->" if s_idx == curr else "  "
        lines.append(f"{marker} [{s_idx}] {s_title} ({s_status}, retries: {s_retries}/{limit})")

    return "\n".join(lines)


