#!/usr/bin/env python3
"""
alongkit.hooks.predicates - Stateful predicate handlers for declarative gates.

Implements complex condition checks requiring filesystem inspection, Git queries,
or session-level activity tracking.
"""

from __future__ import annotations

from datetime import datetime, timezone
import fnmatch
import json
import os
import posixpath
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .. import attribution, closeout, entities, frontmatter, kb, proc, repo, sanitizer, session, testruns, textio, typography, verify, worktree
from . import shellparse, shellwrite
from .models import GateDecision, GateResult, HookEvent, HookEventType


GOVERNED_TYPOGRAPHY_SUFFIXES: Tuple[str, ...] = (
    ".md", ".py", ".ts", ".js", ".tsx", ".jsx",
    ".sh", ".ps1", ".bat", ".rs", ".go", ".txt",
)

#: Canonical file-writing tools (adapters map runtime tool names onto these).
WRITE_TOOLS: Tuple[str, ...] = (
    "write_to_file", "write_file", "replace_file_content", "edit_file", "patch_file", "create_file",
)
SHELL_TOOLS: Tuple[str, ...] = (
    "run_command", "execute_command", "bash", "shell",
)


PROTECTED_PROJECTIONS: Tuple[str, ...] = (
    ".along/issues.md",
    "docs/index.md",
)

#: File-name prefixes an issue file may carry, from the canonical issue type vocabulary, plus
#: the bare `<slug>.md` form. [bug--gate-issue-prefix-missing-spike]
ISSUE_FILE_PREFIXES: Tuple[str, ...] = tuple(f"{t}--" for t in entities.ISSUE_TYPES) + ("",)

#: Managed rule packs copied by `along rules attach`; `.along/rules/gates.yaml` is not one.
RULE_PACK_PATH_RE = re.compile(r"(?:^|/)\.along/rules/(?:[^/]+/)*[^/]+\.md$", re.IGNORECASE)

#: Consecutive PreToolUse holds (same slug and plan state) before naming the single next step.
PLAN_GATE_HINT_AFTER: int = 3

def _is_pip_install_words(w: List[str]) -> Tuple[bool, bool]:
    """Returns (is_pip_install, is_exempt) for a command segment's words."""
    if not w:
        return False, False

    words = list(w)
    cmd = words[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    if cmd.endswith(".exe"):
        cmd = cmd[:-4]

    if cmd in ("sudo", "doas") and len(words) > 1:
        words = words[1:]
        cmd = words[0].lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
        if cmd.endswith(".exe"):
            cmd = cmd[:-4]

    if cmd == "uv":
        return False, False

    args = words[1:]
    is_pip = False
    if cmd == "pip" or (cmd.startswith("pip") and cmd[3:].replace(".", "").isdigit()):
        is_pip = True
    elif cmd.startswith("python"):
        if len(args) >= 2 and args[0] == "-m" and args[1].lower() in ("pip", "pip3"):
            is_pip = True
            args = args[2:]

    if not is_pip or not args or args[0].lower() != "install":
        return False, False

    exempt_flags = {"-e", "--editable", "--user", "--target", "--prefix"}
    for a in args[1:]:
        a_lower = a.lower()
        if a_lower in exempt_flags:
            return True, True
        for flag in ("--target=", "--prefix="):
            if a_lower.startswith(flag):
                return True, True

    return True, False


class PipGlobalInstallMatcher:
    """Detects un-isolated global pip installs when no virtual environment is active."""

    pattern = "Global package manager mutation (pip install)"

    def search_context(self, command: str, repo_root: Optional[str] = None) -> bool:
        return self._evaluate(command, repo_root=repo_root)

    def search(self, command: str) -> bool:
        return self._evaluate(command, repo_root=None)

    def _evaluate(self, command: str, repo_root: Optional[str] = None) -> bool:
        if not command or "pip" not in command.lower():
            return False

        venv_active = bool(
            os.environ.get("VIRTUAL_ENV")
            or (os.path.isdir(os.path.join(repo_root, ".venv")) if repo_root else os.path.isdir(".venv"))
        )

        segments = shellparse.split_segments(command)
        if segments is None:
            if re.search(r"\buv\s+pip\b", command, re.IGNORECASE):
                return False
            m = re.search(r"(?:^|[|;&({\n])\s*(?:(?:python\d*(?:\.exe)?\s+-m\s+)?pip\d*)\s+install\b", command, re.IGNORECASE)
            if not m:
                return False
            if re.search(r"\b(?:-e|--editable|--user|--target|--prefix)\b", command, re.IGNORECASE):
                return False
            return not venv_active

        for seg in segments:
            w = shellparse.words(seg)
            if not w:
                continue
            is_pip, is_exempt = _is_pip_install_words(w)
            if is_pip and not is_exempt:
                if not venv_active:
                    return True
        return False


DANGEROUS_CLI_PATTERNS: List[Tuple[Any, str]] = [
    # Heredoc syntax (<<EOF), quote-aware, body-required
    (shellwrite.HeredocWriter(), "Heredoc syntax (<<EOF)"),
    # PowerShell here-strings (@'...'@, @"..."@) sent to a file
    (re.compile(r"@['\"][ \t]*\r?\n.*?\r?\n['\"]@[^\n]*(?:\|\s*(?:Set-Content|Add-Content|Out-File|tee)\b|>)",
                re.DOTALL | re.IGNORECASE), "PowerShell here-string written to a file"),
    # Inline file writers
    # Inline file writers, matched in command position (start, or after | ; & ( { or a newline)
    # so a search pattern that merely names them does not trip the gate.
    (re.compile(r"(?:^|[|;&({\n])\s*(?:Set-Content|Add-Content)\b", re.IGNORECASE),
     "Inline PowerShell file writer (Set-Content/Add-Content)"),
    (re.compile(r"\[(?:System\.)?IO\.File\]::(?:Write|Append)", re.IGNORECASE), "Inline .NET file writer ([IO.File]::Write*)"),
    (re.compile(r"(?:^|[|;&({\n])\s*New-Item\b[^\n|;]*\s-Value\b", re.IGNORECASE), "Inline file writer (New-Item -Value)"),
    # Quote-aware: a `>` inside quotes, stderr / null redirects and pipes are no file write
    # [bug--cli-safety-redirect-false-positive].
    (shellwrite.InlineEchoWriter(), "Inline shell file writer (echo/printf > file)"),
    (re.compile(r"(?:^|[|;&({\n])\s*(?:sed\s+(?:-[a-zA-Z]*i|--in-place)\b|perl\s+-[a-zA-Z]*i)", re.IGNORECASE),
     "In-place shell edit (sed -i / perl -i)"),
    (re.compile(r"python\d*(?:\.exe)?\s+-c\s+.*open\(.*['\"][wa]['\"].*\)", re.DOTALL | re.IGNORECASE), "Inline Python file writer"),
    (re.compile(r"python\d*(?:\.exe)?\s+-c\s+['\"].*(?:import\s+(?:alongkit|along_exec)|from\s+(?:alongkit|along_exec)|sys\.path\.insert).*", re.DOTALL | re.IGNORECASE), "Ad-hoc internal module probe via python -c [gate: cli_safety] (use Along CLI, code search tools, or a scratch/ script)"),
    (re.compile(r"(?:^|[|;&({\n])\s*(?:sudo\s+)?npm\s+(?:install|i|add)\b[^|;&\n]*\s(?:-g|--global)\b", re.IGNORECASE), "Global package manager mutation (npm -g)"),
    (PipGlobalInstallMatcher(), "Global package manager mutation (pip install)"),
    (re.compile(r"(?:^|[|;&({\n])\s*(?:sudo\s+)?(?:(?:choco|winget|scoop|apt|apt-get|brew|yum|dnf)\s+install\b|pacman\s+-[a-zA-Z]*S\b)", re.IGNORECASE), "Global system package installation"),
]

#: Test runs through the Along lifecycle hook. Where `.along/scripts/test.py` exists only
#: these satisfy test_before_stop [feat--test-gate-lifecycle-hook-only].
LIFECYCLE_TEST_PATTERNS: List[re.Pattern] = [
    re.compile(r"along[-_]test", re.IGNORECASE),
    re.compile(r"\balong(?:\.ps1|_exec\.py)?\s+test\b", re.IGNORECASE),
    re.compile(r"\.along[/\\]scripts[/\\]test\.py", re.IGNORECASE),
]

#: Raw test runners: they count only in repositories without a lifecycle test hook.
TEST_COMMAND_PATTERNS: List[re.Pattern] = LIFECYCLE_TEST_PATTERNS + [
    re.compile(r"\bvitest\b", re.IGNORECASE),
    re.compile(r"\bjest\b", re.IGNORECASE),
    re.compile(r"\bgo\s+test\b", re.IGNORECASE),
    re.compile(r"\b(?:pnpm|yarn)\s+(?:run\s+)?test\b", re.IGNORECASE),
    re.compile(r"\bpytest\b", re.IGNORECASE),
    re.compile(r"\bnpm\s+test\b", re.IGNORECASE),
    re.compile(r"\bcargo\s+test\b", re.IGNORECASE),
    re.compile(r"\bdotnet\s+test\b", re.IGNORECASE),
    re.compile(r"unittest\s+discover", re.IGNORECASE),
]

# Read-only shell commands are classified segment by segment in `shellparse`; the former
# prefix/substring allowlist let `ls && rm -rf src` through. See
# [bug--safe-command-prefix-bypass].


MUTATION_WHITELIST_PATTERNS: Tuple[str, ...] = (
    ".along/.session/**",
    ".along/diagnostics/**",
    ".along/SESSIONS/**",
    # Planning artifacts: an issue (spike issues included) is how a plan is written down.
    ".along/ISSUES/**",
    "implementation_plan.md",
    "walkthrough.md",
    "living_plan.md",
    # Projections Along compiles outside .along/ (`along kb sync`, `along decision sync`,
    # wrap); see closeout.PROJECTION_FILES. [debt--gate-simplification]
    "docs/INDEX.md",
    "docs/decisions/**",
    "llms.txt",
    "llms-full.txt",
)

#: Where plan approval is recorded: session bindings and blackboard state. Inside the
#: whitelisted `.along/.session/**`, yet closed to file tools: an agent writing them would
#: approve its own plan. [bug--plan-approval-self-approval-bypass]
APPROVAL_RECORD_PATTERNS: Tuple[str, ...] = (
    ".along/.session/bindings/**",
    ".along/.session/*/state.json",
    ".along/.session/*/events.jsonl",
    # The issue-plan approval log [feat--pre-approved-plans].
    ".along/.session/plan-approvals.jsonl",
    ".along/diagnostics/activity/**",
)

#: Issue tickets, whose `plan_status: approved` only `along plan approve` may set.
ISSUE_TICKET_PATTERNS: Tuple[str, ...] = (
    ".along/ISSUES/*.md",
    ".along/ISSUES/done/*.md",
)
_PLAN_APPROVED_RE = re.compile(r"^\s*plan_status\s*:\s*[\"']?approved[\"']?\s*$", re.MULTILINE | re.IGNORECASE)

#: Edits the execution trace leaves out: the blackboard itself and machine-local diagnostics.
TRACE_EXCLUDED_PATTERNS: Tuple[str, ...] = (
    ".along/.session/**",
    ".along/diagnostics/**",
)


def _extract_target_file(event: HookEvent) -> str:
    args = event.tool_args
    return (
        args.get("TargetFile")
        or args.get("target_file")
        or args.get("Path")
        or args.get("path")
        or args.get("FilePath")
        or args.get("file_path")
        or ""
    )


def _extract_target_files(event: HookEvent) -> List[str]:
    """Return all unique non-empty target file paths carried by `event` in order."""
    args = event.tool_args or {}
    paths: List[str] = []
    seen = set()

    def _add(val: Any) -> None:
        if isinstance(val, str) and val.strip():
            s = val.strip()
            if s not in seen:
                seen.add(s)
                paths.append(s)

    primary = _extract_target_file(event)
    if primary:
        _add(primary)
    for key in ("TargetFiles", "target_files"):
        raw = args.get(key)
        if isinstance(raw, (list, tuple)):
            for item in raw:
                _add(item)
        elif isinstance(raw, str):
            _add(raw)
    return paths


def _patch_added_content_for(event: HookEvent, target: str, repo_root: str) -> Optional[str]:
    """Return per-file `added_text` from `PatchOps` when present, else None."""
    ops = (event.tool_args or {}).get("PatchOps")
    if not isinstance(ops, list) or not ops:
        return None
    target_rel = _repo_relative(target, repo_root) or repo.normalize_posix(target)
    parts: List[str] = []
    for item in ops:
        if not isinstance(item, dict):
            continue
        for p in (item.get("path"), item.get("move_to")):
            if not p:
                continue
            p_rel = _repo_relative(str(p), repo_root) or repo.normalize_posix(str(p))
            if p_rel == target_rel or repo.normalize_posix(str(p)) == repo.normalize_posix(target):
                if item.get("added_text"):
                    parts.append(str(item["added_text"]))
                break
    return "\n".join(parts)


def _extract_content(event: HookEvent) -> str:
    from .adapters.normalize import extract_multi_edit_text

    tool = event.tool_name
    args = event.tool_args
    if tool in ("write_to_file", "write_file", "create_file"):
        return args.get("CodeContent") or args.get("Content") or args.get("content") or ""
    elif tool in ("replace_file_content", "edit_file", "patch_file", "multi_replace_file_content", "multiedit"):
        return (
            args.get("ReplacementContent")
            or args.get("replacement_content")
            or args.get("Replacement")
            or args.get("new_string")
            or args.get("content")
            or extract_multi_edit_text(args.get("edits") or args.get("ReplacementChunks"))
            or ""
        )
    return ""


def _extract_command(event: HookEvent) -> str:
    args = event.tool_args
    return args.get("CommandLine") or args.get("command") or args.get("cmd") or ""


def event_session_key(event: HookEvent) -> Optional[str]:
    """Session key of the agent session that raised `event` (payload id, else env)."""
    return session.session_key(event.runtime, event.conversation_id) or session.current_session_key()


def _matches_pattern(path: str, patterns: List[str]) -> bool:
    norm = repo.normalize_posix(path).lstrip("/")
    for pat in patterns:
        pat_norm = repo.normalize_posix(pat).lstrip("/")
        if fnmatch.fnmatch(norm, pat_norm):
            return True
        if pat_norm.endswith("/**") and (norm.startswith(pat_norm[:-3]) or norm == pat_norm[:-3]):
            return True
    return False


def _matches_in_context(rel_target: str, repo_root: str, patterns: List[str]) -> bool:
    """`_matches_pattern`, also against the path relative to the subproject context owning it.

    The patterns are context-relative (`.along/ISSUES/**`, `docs/**`), so a subproject's own
    Along state and docs match like the root's. A plain `**/` prefix would not do: `fnmatch`
    `*` crosses `/`. [bug--subproject-model-overdetection] REQ-6
    """
    if _matches_pattern(rel_target, patterns):
        return True
    ctx = subproject_context(repo_root, repo.normalize_posix(rel_target))
    if not ctx:
        return False
    sub_rel = repo.canonical_relpath(os.path.join(repo_root, rel_target), ctx)
    return not sub_rel.startswith("..") and _matches_pattern(sub_rel, patterns)


def _bound_scope_covers(repo_root: str, key: Optional[str], rel_target: str) -> bool:
    """The session's bound issue declares `rel_target` in its `write_scope` / `allowed_roots`,
    or the session's own scope covers `rel_target` (a scope path or an in-progress scope
    issue's context).

    Issue entries are written by `along start --write-scope/--allow-root` and resolve against
    the issue's own context; session scope entries resolve against `session.binding_root`.
    [bug--subproject-model-overdetection] REQ-8, [feat--multi-subproject-scope] REQ-1
    """
    from . import containment
    ctx, slug = session.resolve_bound(repo_root, key)
    target = containment.canonical(os.path.join(repo_root, rel_target))
    fm = _issue_frontmatter(ctx, slug) if slug else None
    if fm:
        entries = (
            containment._as_list(fm.get("write_scope"))
            + containment._as_list(fm.get("read_roots"))
            + containment._as_list(fm.get("allowed_roots"))
        )
        if any(containment.is_within(target, containment.canonical(e, ctx)) for e in entries):
            return True
    broot = session.binding_root(repo_root)
    scope = session.load_session_scope(repo_root, key)
    if any(containment.is_within(target, containment.canonical(p, broot)) for p in scope.paths):
        return True
    for scope_ctx, _scope_slug in session.scope_issue_contexts(repo_root, key):
        if containment.is_within(target, containment.canonical(scope_ctx)):
            return True
    return False


# ---------------------------------------------------------------------------
# Activity Trace Tracker (Session-level state)
# ---------------------------------------------------------------------------

def _issues_dir(repo_root: str) -> str:
    return os.path.join(repo.state_dir(repo_root), "ISSUES")


def get_activity_trace_path(repo_root: str, key: Optional[str] = None) -> str:
    """Per-agent-session trace when the session is known, else the shared file.

    Sessions must not see each other's edits and test runs
    [bug--activity-trace-shared-across-sessions].
    """
    diag = repo.diagnostics_dir(repo_root)
    if key:
        return os.path.join(diag, "activity", f"{key}.json")
    return os.path.join(diag, "activity_trace.json")


def load_activity_trace(repo_root: str, key: Optional[str] = None) -> Dict[str, Any]:
    trace_path = get_activity_trace_path(repo_root, key)
    if not os.path.isfile(trace_path):
        return {"last_edit_time": None, "last_test_time": None, "edited_files": []}
    try:
        raw = textio.read_text(trace_path, strict=False)
        data = json.loads(raw)
        if isinstance(data, dict):
            return data
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        pass
    return {"last_edit_time": None, "last_test_time": None, "edited_files": []}


def save_activity_trace(repo_root: str, data: Dict[str, Any], key: Optional[str] = None) -> None:
    trace_path = get_activity_trace_path(repo_root, key)
    repo.ensure_diagnostics_dir(repo_root)
    os.makedirs(os.path.dirname(trace_path), exist_ok=True)
    try:
        textio.write_text(trace_path, json.dumps(data, indent=2) + "\n")
    except (OSError, UnicodeDecodeError):
        pass


#: Stop denials kept per agent session in the activity trace. REQ-5
STOP_DENIALS_MAX: int = 50


def stop_denial_id(gate: str, key: Optional[str], paths: List[str], turn_start: Optional[str]) -> str:
    """Deterministic id of a Stop denial: the gate can name it in its message."""
    import hashlib
    seed = "|".join([gate, key or "", turn_start or "", *sorted(paths)])
    return "d-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6]


#: Open denials kept per agent session in the activity trace (for retry matching).
OPEN_DENIALS_MAX: int = 50


def _target_digest(event: HookEvent) -> Optional[str]:
    """Stable digest of the command or path an event acts on (raw, never stored as text)."""
    import hashlib
    from .config import audit_target
    target = audit_target(event)
    return hashlib.sha256(target.encode("utf-8")).hexdigest()[:16] if target else None


def record_gate_denial(event: HookEvent, repo_root: Optional[str], gate: str, reason: Optional[str],
                       procedural: bool = False) -> None:
    """An enforced gate held the event: note it in the bound issue's execution trace and, for a
    held tool call, as a `deny` event in its ledger (once per gate and target while open).

    `procedural` marks gates whose denial is the normal way to the plan (settled by a later
    approval). Stop denials are not tool calls: their gate holds the turn by itself.
    See [bug--session-records-not-captured] REQ-2, [feat--anti-silent-fallback-gate].
    """
    if not repo_root:
        return
    key = event_session_key(event)
    first = (reason or "").strip().splitlines()[0] if (reason or "").strip() else ""
    first = first if len(first) <= 160 else first[:157] + "..."
    subagent_tag = f" by subagent '{event.subagent_role or event.subagent_id}'" if (event.subagent_role or event.subagent_id) else ""
    session.trace_event(repo_root, key, f"denied [{gate}]{subagent_tag} {event.tool_name}: {first}", collapse=True)
    # A later bypass flag for this gate must follow a failure the user saw.
    from .. import bypass
    bypass.record_hook_denial(repo_root, gate, key)
    if event.event_type == HookEventType.PRE_TOOL_USE:
        _record_denial_event(event, repo_root, key, gate, first, procedural)
    elif event.event_type == HookEventType.STOP:
        _record_stop_denial(repo_root, key, gate, first)


def _record_denial_event(event: HookEvent, repo_root: str, key: Optional[str], gate: str,
                         reason: str, procedural: bool) -> None:
    import hashlib
    from .config import _get_audit_redactor, audit_target
    ctx, slug = session.bound_blackboard(repo_root, key)
    if not slug:
        return
    digest = _target_digest(event)
    trace = load_activity_trace(repo_root, key)
    open_denials = [d for d in trace.get("open_denials") or [] if isinstance(d, dict)]
    proc_denials = [d for d in trace.get("procedural_denials") or [] if isinstance(d, dict)]
    proc_matches: List[Dict[str, Any]] = []
    if procedural:
        proc_matches = [
            d for d in proc_denials
            if d.get("gate") == gate and d.get("digest") == digest
            and d.get("ctx") == ctx and d.get("slug") == slug
        ]
        if proc_matches:
            open_ids = {
                d["id"] for d in session.denial_status(ctx, slug)
                if d.get("state") == session.DENIAL_OPEN
            }
            if any(m.get("id") in open_ids for m in proc_matches):
                return
            proc_denials = [
                d for d in proc_denials
                if not (d.get("ctx") == ctx and d.get("slug") == slug and d.get("id") not in open_ids)
            ]
    elif any(d.get("gate") == gate and d.get("digest") == digest for d in open_denials):
        return
    now = session._utc_now_iso()
    target = audit_target(event)
    redactor = _get_audit_redactor()
    seed_count = len(session.load_events(ctx, slug)) if (procedural and proc_matches) else len(open_denials)
    seed = f"{now}|{gate}|{event.tool_name}|{digest}|{seed_count}"
    did = "d-" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:6]
    agent_tag = event.subagent_role or event.subagent_id
    extra = {
        "id": did, "gate": gate, "tool": event.tool_name,
        "target": redactor.sanitize_text(target) if target else None,
        "reason": redactor.sanitize_text(reason) if reason else None,
        "procedural": True if procedural else None,
    }
    if agent_tag:
        extra["agent"] = redactor.sanitize_text(agent_tag)
        extra["subagent"] = redactor.sanitize_text(agent_tag)
    if event.subagent_id:
        extra["subagent_id"] = redactor.sanitize_text(event.subagent_id)
    if event.subagent_role:
        extra["subagent_role"] = redactor.sanitize_text(event.subagent_role)
    record = session.record_event(repo_root, key, "deny", extra=extra)
    if not record:
        return
    denial_entry = {"id": did, "gate": gate, "digest": digest, "ts": now,
                    "ctx": ctx, "slug": slug}
    if agent_tag:
        denial_entry["agent"] = agent_tag
        denial_entry["subagent"] = agent_tag
    if event.subagent_id:
        denial_entry["subagent_id"] = event.subagent_id
    if event.subagent_role:
        denial_entry["subagent_role"] = event.subagent_role
    if procedural:
        denial_entry["procedural"] = True
        proc_denials.append(denial_entry)
        trace["procedural_denials"] = proc_denials[-OPEN_DENIALS_MAX:]
        save_activity_trace(repo_root, trace, key)
        return
    open_denials.append(denial_entry)
    trace["open_denials"] = open_denials[-OPEN_DENIALS_MAX:]
    save_activity_trace(repo_root, trace, key)


def _record_stop_denial(repo_root: str, key: Optional[str], gate: str, reason: str) -> None:
    if gate == "unresolved_gate_denial":
        return
    from .config import _get_audit_redactor
    trace = load_activity_trace(repo_root, key)
    last = trace.get("last_stop_denial")
    if isinstance(last, dict) and last.get("gate") == gate:
        did = last["id"]
        target = ", ".join(last.get("paths") or [])
    else:
        turn_start = session.last_user_prompt_at(repo_root, key)
        did = stop_denial_id(gate, key, [reason], turn_start)
        target = None

    stop_list = [d for d in trace.get("stop_denials") or [] if isinstance(d, dict)]
    if any(d.get("id") == did for d in stop_list):
        return

    ctx, slug = session.bound_blackboard(repo_root, key)
    redactor = _get_audit_redactor()
    entry = {
        "id": did,
        "gate": gate,
        "tool": "Stop",
        "target": redactor.sanitize_text(target) if target else None,
        "reason": redactor.sanitize_text(reason) if reason else None,
        "ts": session._utc_now_iso(),
        "state": "open",
        "ctx": ctx,
        "slug": slug,
    }
    stop_list.append(entry)
    trace["stop_denials"] = stop_list[-STOP_DENIALS_MAX:]
    trace.pop("last_stop_denial", None)
    save_activity_trace(repo_root, trace, key)

    if slug:
        session.append_event(
            ctx, slug, key, "deny",
            extra={
                "id": did,
                "gate": gate,
                "tool": "Stop",
                "target": target,
                "reason": reason,
                "procedural": True,
            }
        )


def _resolve_retried_denials(event: HookEvent, repo_root: str, key: Optional[str],
                             trace: Dict[str, Any]) -> None:
    """An allowed event on the target of an open denial settles it (`resolve`, via retry).

    A file write counts once it succeeded (PostToolUse); any other tool when the gates let
    it through (PreToolUse) or once it ran (PostToolUse, after the user allowed an ask).
    """
    open_denials = [d for d in trace.get("open_denials") or [] if isinstance(d, dict)]
    if not open_denials or event.event_type not in (HookEventType.PRE_TOOL_USE, HookEventType.POST_TOOL_USE):
        return
    if event.tool_name in WRITE_TOOLS and event.event_type != HookEventType.POST_TOOL_USE:
        return
    digest = _target_digest(event)
    if not digest:
        return
    remaining = []
    _cur_ctx, cur_slug = session.bound_blackboard(repo_root, key)
    for denial in open_denials:
        if denial.get("digest") == digest:
            d_ctx, d_slug = denial.get("ctx"), denial.get("slug")
            if not d_ctx or not d_slug:
                d_ctx, d_slug = session.bound_blackboard(repo_root, key)
            if d_ctx and d_slug:
                note = f"redone successfully by {event.tool_name}"
                if cur_slug and cur_slug != d_slug:
                    note += f" under '{cur_slug}'"
                session.append_event(d_ctx, d_slug, key, "resolve",
                                     extra={"id": denial.get("id"), "via": "retry", "note": note})
                session.trace_event(repo_root, key, f"resolved denial {denial.get('id')} [{denial.get('gate')}] by retry",
                                    collapse=True)
        else:
            remaining.append(denial)
    if len(remaining) != len(open_denials):
        trace["open_denials"] = remaining
        save_activity_trace(repo_root, trace, key)


def session_denials(repo_root: str, key: Optional[str]) -> List[Dict[str, Any]]:
    """denial_status items of every issue this session has open denials in (from the
    activity trace), plus the bound issue; each item carries `ctx` and `slug`."""
    boards: List[Tuple[str, str]] = []
    seen_boards = set()
    roots = [repo_root] if repo_root else []
    broot = session.binding_root(repo_root) if repo_root else None
    if broot and os.path.realpath(broot) != os.path.realpath(repo_root):
        roots.append(broot)
    for r in roots:
        trace = load_activity_trace(r, key)
        for d in trace.get("open_denials") or []:
            if isinstance(d, dict):
                ctx, slug = d.get("ctx"), d.get("slug")
                if ctx and slug and (ctx, slug) not in seen_boards:
                    seen_boards.add((ctx, slug))
                    boards.append((ctx, slug))
    cur_ctx, cur_slug = session.bound_blackboard(repo_root, key)
    if cur_ctx and cur_slug and (cur_ctx, cur_slug) not in seen_boards:
        seen_boards.add((cur_ctx, cur_slug))
        boards.append((cur_ctx, cur_slug))

    out: List[Dict[str, Any]] = []
    for ctx, slug in boards:
        for item in session.denial_status(ctx, slug):
            item["ctx"] = ctx
            item["slug"] = slug
            out.append(item)
    return out


def stop_denials(repo_root: str, key: Optional[str]) -> List[Dict[str, Any]]:
    """Stop denial items from the activity trace (both repo_root and binding_root). REQ-5"""
    roots = [repo_root] if repo_root else []
    broot = session.binding_root(repo_root) if repo_root else None
    if broot and os.path.realpath(broot) != os.path.realpath(repo_root):
        roots.append(broot)
    seen_ids = set()
    out = []
    for r in roots:
        trace = load_activity_trace(r, key)
        for d in trace.get("stop_denials") or []:
            if isinstance(d, dict) and d.get("id") and d["id"] not in seen_ids:
                seen_ids.add(d["id"])
                st = session.DENIAL_ACKED if d.get("state") == "acked" else session.DENIAL_OPEN
                out.append({
                    "id": d["id"],
                    "gate": d.get("gate"),
                    "tool": d.get("tool", "Stop"),
                    "target": d.get("target"),
                    "reason": d.get("reason"),
                    "state": st,
                    "verified": None,
                    "note": d.get("note"),
                    "via": None,
                    "ts": d.get("ts"),
                    "ctx": d.get("ctx"),
                    "slug": d.get("slug"),
                })
    return out


def ack_stop_denials(repo_root: str, key: Optional[str], ids: List[str], note: str) -> List[Dict[str, Any]]:
    """Acknowledge Stop denials in the activity trace and append ledger ack events when blackboard exists. REQ-5"""
    id_set = set(ids)
    roots = [repo_root] if repo_root else []
    broot = session.binding_root(repo_root) if repo_root else None
    if broot and os.path.realpath(broot) != os.path.realpath(repo_root):
        roots.append(broot)
    acked_items = []
    now = session._utc_now_iso()
    for r in roots:
        trace = load_activity_trace(r, key)
        changed = False
        for d in trace.get("stop_denials") or []:
            if isinstance(d, dict) and d.get("id") in id_set and d.get("state") != "acked":
                d["state"] = "acked"
                d["note"] = note
                d["ack_ts"] = now
                changed = True
                acked_items.append(d)
                ctx = d.get("ctx")
                slug = d.get("slug")
                if ctx and slug and session.load_state(ctx, slug):
                    session.append_event(ctx, slug, key, "ack", extra={"id": d["id"], "note": note})
        if changed:
            save_activity_trace(r, trace, key)
    return acked_items


def _settle_stop_denials(
    repo_root: str,
    key: Optional[str],
    ids: Optional[List[str]],
    via: str,
    note: str = "",
) -> List[Dict[str, Any]]:
    """Resolve matching Stop denials in the activity trace and append ledger resolve events."""
    id_set = set(ids) if ids is not None else None
    roots = [repo_root] if repo_root else []
    broot = session.binding_root(repo_root) if repo_root else None
    if broot and os.path.realpath(broot) != os.path.realpath(repo_root):
        roots.append(broot)
    resolved_items: List[Dict[str, Any]] = []
    now = session._utc_now_iso()
    for r in roots:
        trace = load_activity_trace(r, key)
        changed = False
        for d in trace.get("stop_denials") or []:
            if (
                isinstance(d, dict)
                and d.get("state") != "resolved"
                and (id_set is None or d.get("id") in id_set)
            ):
                d["state"] = "resolved"
                d["via"] = via
                if note:
                    d["note"] = note
                d["resolve_ts"] = now
                changed = True
                resolved_items.append(d)
                ctx = d.get("ctx")
                slug = d.get("slug")
                if ctx and slug and session.load_state(ctx, slug):
                    extra: Dict[str, Any] = {"id": d["id"], "via": via}
                    if note:
                        extra["note"] = note
                    session.append_event(ctx, slug, key, "resolve", extra=extra)
        if changed:
            save_activity_trace(r, trace, key)
    return resolved_items


def approve_stop_denials(repo_root: str, key: Optional[str], ids: List[str], reason: str = "") -> List[Dict[str, Any]]:
    """Approve/resolve Stop denials in the activity trace and append ledger resolve events when blackboard exists."""
    return _settle_stop_denials(repo_root, key, ids, "user-approval", reason or "User approved")


def _exit_plan_mode_text(event: HookEvent) -> Optional[str]:
    """The plan the user accepted through ExitPlanMode, wherever the payload carries it.

    Claude Code calls ExitPlanMode with an empty input and writes the plan to a plan file;
    the tool result carries `{"plan", "isAgent", "filePath"}`. Older or normalized payloads
    put `plan` (and `planFilePath`) in the input. [bug--exit-plan-text-not-captured]
    """
    payload = event.raw_payload or {}
    tool_input = payload.get("tool_input") if isinstance(payload.get("tool_input"), dict) else {}
    response = payload.get("tool_response") if isinstance(payload.get("tool_response"), dict) else {}
    for plan in ((event.tool_args or {}).get("plan"), tool_input.get("plan"), response.get("plan")):
        if isinstance(plan, str) and plan.strip():
            return plan
    for path in (tool_input.get("planFilePath"), response.get("filePath")):
        if isinstance(path, str) and path and os.path.isfile(path):
            try:
                text = textio.read_text(path, strict=False)
            except OSError:
                continue
            if text.strip():
                return text
    return None


def record_tool_activity(event: HookEvent, repo_root: str) -> Optional[str]:
    """Record file modifications and test runs to track lifecycle state.

    Called by the engine only for events the gates allowed. An edit counts on PostToolUse,
    once the tool succeeded, so a write a gate (or the user) rejected is never attributed
    to the session; a test run counts on PreToolUse, after the gates let the command
    through. See [bug--hook-activation-and-gate-deadlock].
    """
    if not repo_root:
        return

    # A passing Stop settles this session's open Stop denials and clears the consecutive streak.
    if event.event_type == HookEventType.STOP:
        key = event_session_key(event)
        _settle_stop_denials(repo_root, key, None, "stop-passed")
        trace = load_activity_trace(repo_root, key)
        if "stop_streak" in trace:
            trace.pop("stop_streak", None)
            save_activity_trace(repo_root, trace, key)
        return None

    # The user's last message: CLI approvals and bypasses are checked against it.
    # [bug--plan-approval-self-and-lost]
    if event.event_type == HookEventType.USER_PROMPT_SUBMIT:
        trace_key = event_session_key(event)
        turn_start = session.record_user_prompt(repo_root, trace_key)
        # Working-tree baseline of the turn: require_plan_approval judges shell work at Stop
        # by what changed since. [debt--gate-simplification]
        from . import turnstate
        trace = load_activity_trace(repo_root, trace_key)
        trace["turn_baseline"] = turnstate.snapshot(repo_root)
        trace["turn_writes"] = []
        trace.pop("shell_pending", None)

        # Baseline of plan approval state for this session [bug--autonomous-gate-residual-holes] REQ-2
        # Store context and turn start so Stop judges each approval by its own slug and ledger.
        # [bug--gate-approval-baseline-false-positive]
        ctx, slug = session.resolve_bound(repo_root, trace_key)
        if slug:
            ctx = ctx or repo_root
            binding = session.load_binding(repo_root, trace_key)
            binding_app = bool(binding and binding.get("plan_approved"))
            st = session.load_state(ctx, slug)
            state_app = bool(st and st.get("plan_approved"))
            ledger_events = session.load_events(ctx, slug)
            ledger_app_count = sum(1 for e in ledger_events if e.get("kind") == "approve")
            trace["approval_baseline"] = {
                "slug": slug,
                "ctx": repo.canonical_relpath(ctx, repo_root),
                "turn_start": turn_start,
                "binding_approved": binding_app,
                "state_approved": state_app,
                "ledger_approves": ledger_app_count,
            }

        save_activity_trace(repo_root, trace, trace_key)
        return

    # Claude Code runs ExitPlanMode's PostToolUse only after the user accepted the plan; the
    # plan text goes into the blackboard. See [feat--plan-approval-exit-plan-mode],
    # [bug--session-records-not-captured], [bug--exit-plan-text-not-captured].
    raw_tool = str((event.raw_payload or {}).get("tool_name") or "")
    if event.event_type == HookEventType.POST_TOOL_USE and raw_tool == "ExitPlanMode":
        session.record_accepted_plan(repo_root, event_session_key(event), _exit_plan_mode_text(event))
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    key = event_session_key(event)
    trace = load_activity_trace(repo_root, key)
    _resolve_retried_denials(event, repo_root, key, trace)

    # Track file edits: repository files outside .along/ (agent state is not source), plus the
    # lifecycle hooks in .along/scripts/ [feat--rule-pack-protection-gate].
    if event.tool_name in ("write_to_file", "write_file", "replace_file_content", "edit_file", "patch_file", "create_file"):
        if event.event_type != HookEventType.POST_TOOL_USE:
            return
        _record_write_targets(event, repo_root, trace, key, now_iso)
        save_activity_trace(repo_root, trace, key)

    # Track test executions
    elif event.tool_name in ("run_command", "execute_command", "bash", "shell"):
        from . import turnstate
        if event.event_type == HookEventType.PRE_TOOL_USE:
            trace["shell_pending"] = {"snap": turnstate.snapshot(repo_root) or {}}
            save_activity_trace(repo_root, trace, key)
        elif event.event_type == HookEventType.POST_TOOL_USE:
            changed_trace = False
            pending = trace.pop("shell_pending", None)
            if isinstance(pending, dict):
                writes = trace.setdefault("turn_writes", [])
                for p in turnstate.changed_since(repo_root, pending.get("snap") or {}):
                    norm_p = repo.normalize_posix(p)
                    if norm_p not in writes:
                        writes.append(norm_p)
                trace["turn_writes"] = writes[-500:]
                changed_trace = True
            if _extract_target_files(event):
                _record_write_targets(event, repo_root, trace, key, now_iso)
                changed_trace = True
            if changed_trace:
                save_activity_trace(repo_root, trace, key)
            return None

        cmd = _extract_command(event)
        if not cmd or event.event_type != HookEventType.PRE_TOOL_USE:
            return
        is_doc_cmd = bool(re.search(r"--doc(?:-tests)?\b", cmd))
        if any(p.search(cmd) for p in LIFECYCLE_TEST_PATTERNS) or (
                not has_lifecycle_test_hook(repo_root) and any(p.search(cmd) for p in TEST_COMMAND_PATTERNS)):
            if is_doc_cmd:
                trace["last_doc_test_time"] = now_iso
            else:
                trace["last_test_time"] = now_iso
                trace["last_doc_test_time"] = now_iso
                test_mode = "plain"
                test_scope = ""
                m_scope = re.search(r"--scope(?:=|\s+)([^\s]+)", cmd)
                if m_scope:
                    test_mode = "scoped"
                    test_scope = m_scope.group(1).strip("\"'")
                elif re.search(r"--affected\b", cmd):
                    test_mode = "affected"
                elif re.search(r"--full\b", cmd):
                    test_mode = "full"
                trace["last_test_mode"] = test_mode
                trace["last_test_scope"] = test_scope

                # Clear edited files when test run covers or is plain
                bound_slug = None
                ctx_root = repo_root
                if key:
                    res = session.resolve_bound(repo_root, key)
                    if res:
                        ctx_root, bound_slug = res
                eff_policy = verify.load_effective_policy(ctx_root, bound_slug)
                req_mode = eff_policy.hook_mode() if eff_policy.tests != verify.TESTS_NONE else "full"
                req_scope = eff_policy.scope if req_mode == "scoped" else ""

                if test_mode == "plain" or testruns.covers_run(test_mode, test_scope, req_mode, req_scope):
                    trace["edited_files"] = []
            save_activity_trace(repo_root, trace, key)
        elif any(p.search(cmd) for p in TEST_COMMAND_PATTERNS):
            trace["last_raw_test_time"] = now_iso
            save_activity_trace(repo_root, trace, key)
            return (
                "[Along] This raw test run will not satisfy test_before_stop: this repository "
                "has a lifecycle test hook. Run 'python .along/scripts/test.py' (or /along-test) instead."
            )
        return None


def _record_write_targets(
    event: HookEvent,
    repo_root: str,
    trace: Dict[str, Any],
    key: Optional[str],
    now_iso: str,
) -> None:
    """Record every non-deleted target file on PostToolUse in turn_writes, ledger, and activity trace."""
    deleted_raw = (event.tool_args or {}).get("DeletedFiles") or (event.tool_args or {}).get("deleted_files") or []
    if isinstance(deleted_raw, str):
        deleted_raw = [deleted_raw]
    deleted_rels = {
        repo.normalize_posix(r)
        for d in deleted_raw
        for r in [_repo_relative(str(d), repo_root)]
        if r
    }
    deleted_norm = {repo.normalize_posix(str(d)) for d in deleted_raw if d}
    inert_globs = verify.test_inert_globs(repo_root)

    for target in _extract_target_files(event):
        rel = _repo_relative(target, repo_root)
        if not rel:
            continue
        norm_rel = repo.normalize_posix(rel)
        if norm_rel in deleted_rels or repo.normalize_posix(target) in deleted_norm:
            continue
        writes = trace.setdefault("turn_writes", [])
        if norm_rel not in writes:
            writes.append(norm_rel)
        trace["turn_writes"] = writes[-500:]
        if not _matches_pattern(rel, list(TRACE_EXCLUDED_PATTERNS)):
            record = session.record_event(repo_root, key, "edit", norm_rel)
            if record:
                event.ledger_event = record
            session.trace_event(repo_root, key, f"edit {norm_rel}", collapse=True)
        if verify.is_test_inert_path(rel, inert_globs):
            pass
        elif is_source_edit(rel):
            trace["last_edit_time"] = now_iso
            edited = trace.get("edited_files", [])
            if rel not in edited:
                edited.append(rel)
            trace["edited_files"] = edited[-200:]
        elif is_doc_edit(rel):
            trace["last_doc_edit_time"] = now_iso


def _repo_relative(target: str, repo_root: str) -> Optional[str]:
    """POSIX path of `target` relative to `repo_root`, or None when outside it.

    A path inside the root's state directory comes back as `.along/...` even when that
    directory lives elsewhere (a declared root such as `.local/.along/`), so state paths
    match the same patterns wherever the state is kept.
    """
    if not target:
        return None
    abs_target = os.path.normpath(target if os.path.isabs(target) else os.path.join(repo_root, target))
    sdir = os.path.normpath(repo.state_dir(repo_root))
    if not repo._same_path(sdir, os.path.join(repo_root, repo.STATE_DIR)) \
            and repo.is_within(abs_target, sdir):
        inner = repo.canonical_relpath(abs_target, sdir)
        return repo.STATE_DIR if inner == "." else f"{repo.STATE_DIR}/{inner}"
    if os.path.isabs(target):
        rel = repo.safe_relpath(target, repo_root)
        if rel.startswith("..") or os.path.isabs(rel):
            return None
        return repo.normalize_posix(rel)
    rel = posixpath.normpath(repo.normalize_posix(target))
    if rel == ".":
        return ""
    return rel


def is_source_edit(rel: str) -> bool:
    """True when an edit to repo-relative `rel` is a source edit for test_before_stop.

    Files under any `.along/` are agent state, except `.along/scripts/`: the repository's
    lifecycle hooks (test, build, dev, bump_version) are code.
    """
    parts = repo.normalize_posix(rel).lower().split("/")
    if ".along" not in parts:
        return not is_doc_edit(rel)
    idx = parts.index(".along")
    return len(parts) > idx + 2 and parts[idx + 1] == "scripts"


def is_doc_edit(rel: str) -> bool:
    """True for documentation outside `.along/`: Markdown anywhere (except skills, rules, code), or anything under a `docs/`.

    Not a source edit for test_before_stop unless the gate sets `count_docs: true`.
    [bug--lifecycle-test-false-pass] REQ-4
    """
    parts = repo.normalize_posix(rel).lower().split("/")
    if ".along" in parts or not parts:
        return False
    from .. import verify
    return verify.is_doc_only_path(rel)


def is_rule_pack_path(rel: str) -> bool:
    """True for a managed rule pack: `.along/rules/**/*.md` (any `.along/`, any depth)."""
    return bool(RULE_PACK_PATH_RE.search(repo.normalize_posix(rel)))


def has_lifecycle_test_hook(repo_root: str) -> bool:
    """True when the repository ships `.along/scripts/test.py`."""
    return os.path.isfile(os.path.join(repo.state_dir(repo_root), "scripts", "test.py"))


# ---------------------------------------------------------------------------
# Predicate Handlers
# ---------------------------------------------------------------------------

def check_typography(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Validate content against forbidden non-ASCII typography."""
    content = _extract_content(event)
    if not content:
        return None

    targets = _extract_target_files(event)
    target_file = targets[0] if targets else ""
    if targets:
        governed_targets = []
        for t in targets:
            norm_path = repo.normalize_posix(t)
            segments = norm_path.split("/")
            if any(seg in sanitizer.LOCALIZED_DIRS for seg in segments):
                continue
            _, ext = os.path.splitext(norm_path)
            if ext and ext.lower() not in GOVERNED_TYPOGRAPHY_SUFFIXES:
                continue
            governed_targets.append(t)
        if not governed_targets:
            return None
        target_file = governed_targets[0]

    hits = typography.findings(content)
    if not hits:
        return None

    counts: Dict[str, int] = {}
    lines: List[int] = []
    for line_num, _col, char in hits:
        cname = typography.name_of(char)
        counts[cname] = counts.get(cname, 0) + 1
        if line_num not in lines:
            lines.append(line_num)

    detail = ", ".join(f"{c} {name}" for name, c in sorted(counts.items()))
    line_str = ", ".join(str(n) for n in lines[:6])
    if len(lines) > 6:
        line_str += ", ..."

    target_label = f" in '{target_file}'" if target_file else ""
    return (
        f"Typography Gate Violation: Detected forbidden non-ASCII typography{target_label}: "
        f"{detail} (lines: {line_str}). "
        f"Replace with standard ASCII equivalents ('-', '\"', ''', '...') before writing."
    )


def check_projection_protection(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Disallow manual edits to compiled views (.along/ISSUES.md, docs/INDEX.md)."""
    for target in _extract_target_files(event):
        norm_path = repo.normalize_posix(target).lower()
        is_protected = any(
            norm_path == p or norm_path.endswith("/" + p)
            for p in PROTECTED_PROJECTIONS
        )
        if is_protected:
            return (
                f"Projection Protection Violation: Direct manual edits to '{target}' are forbidden. "
                "The Single Source of Truth (SSOT) is atomic files in '.along/ISSUES/' or 'docs/'. "
                "Modify atomic files and run 'along issue sync' or 'along kb sync' to recompile."
            )
    return None


_RULE_PACK_REMEDIATION = (
    "Managed rule packs are Along's generic conventions and are replaced by 'along rules attach'. "
    "Put project-specific guidelines in docs/topic--<slug>.md or the 'Project specifics' section of "
    "AGENTS.md. Revert local edits with 'along rules restore'; change a pack itself in the Along "
    "repository's rules/ templates."
)


def check_rule_pack_protection(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Deny agent file-tool writes to managed rule packs (`.along/rules/**/*.md`).

    Shell commands are not predicted: a rule pack changed by any means fails its header hash
    at commit (`gitgates.check_rule_packs`). [debt--gate-simplification]
    """
    for target in _extract_target_files(event):
        rel = _repo_relative(target, repo_root)
        if rel and is_rule_pack_path(rel):
            return (
                f"Rule Pack Protection Violation [gate: rule-pack-protection]: '{rel}' is a managed Along "
                f"rule pack. {_RULE_PACK_REMEDIATION}"
            )
    return None


def _check_doc_manual_lock_target(event: HookEvent, target: str, repo_root: str) -> Optional[str]:
    rel_target = _repo_relative(target, repo_root)
    if rel_target is None:
        return None

    norm_rel = repo.normalize_posix(rel_target).lstrip("/")
    if not (norm_rel.startswith("docs/") or norm_rel.startswith(".along/")):
        return None

    abs_target = os.path.normpath(target if os.path.isabs(target) else os.path.join(repo_root, target))
    if not os.path.isfile(abs_target):
        return None

    try:
        content = textio.read_text(abs_target, strict=False)
        fm, _, _ = frontmatter.try_parse(content)
        if not fm or not kb.is_manual_write_policy(fm):
            return None
    except (OSError, UnicodeDecodeError, ValueError):
        return None

    # Target has write_policy: manual (or locked: true).
    # Check if this active session is bound to an issue targeting this doc with an approved plan.
    slug = fm.get("slug") or os.path.splitext(os.path.basename(rel_target))[0].replace("topic--", "")
    key = event_session_key(event)
    active_slug = session.get_active_session_slug(repo_root, key)

    is_targeted = False
    if active_slug:
        clean_active = active_slug.replace("docs--", "").replace("topic--", "")
        if clean_active == slug or active_slug == slug or active_slug == f"docs--{slug}" or active_slug == f"topic--{slug}":
            is_targeted = True
        else:
            iss = entities.find_issue_by_slug(repo_root, active_slug)
            if iss and iss.get("file_path") and os.path.isfile(iss["file_path"]):
                try:
                    i_fm, _, _ = frontmatter.try_parse(textio.read_text(iss["file_path"], strict=False))
                    if i_fm:
                        affects = i_fm.get("affects") or []
                        if isinstance(affects, str):
                            affects = [affects]
                        norm_target = repo.normalize_posix(rel_target).lstrip("/")
                        affects_norm = [repo.normalize_posix(str(a)).lstrip("/") for a in affects]
                        target_doc = i_fm.get("target_doc") or i_fm.get("path")
                        target_doc_norm = repo.normalize_posix(str(target_doc)).lstrip("/") if target_doc else ""
                        if norm_target in affects_norm or (target_doc_norm and target_doc_norm == norm_target):
                            is_targeted = True
                except (OSError, UnicodeDecodeError, ValueError):
                    pass
        if is_targeted and session.is_plan_approved(repo_root, slug=active_slug, key=key):
            return None
    elif not key:
        # In test environments or runtimes without session tracking, verify an active doc issue exists
        issues_dir = _issues_dir(repo_root)
        if os.path.isdir(issues_dir):
            doc_issue_cand = os.path.join(issues_dir, f"docs--{slug}.md")
            if os.path.isfile(doc_issue_cand):
                try:
                    i_raw = textio.read_text(doc_issue_cand, strict=False)
                    i_fm, _, _ = frontmatter.try_parse(i_raw)
                    if i_fm and i_fm.get("status") == "in-progress":
                        return None
                except (OSError, UnicodeDecodeError, ValueError):
                    pass

    return (
        f"Manual Document Lock Violation [gate: doc-manual-lock]: "
        f"Document '{rel_target}' is governed by 'write_policy: manual'. "
        f"Automated modifications during code refactoring or blast radius sync are prohibited. "
        f"To edit this file, activate an explicit documentation issue (.along/ISSUES/docs--{slug}.md) "
        f"or modify the frontmatter write_policy."
    )


def check_doc_manual_lock(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Disallows modifying documentation marked with write_policy: manual without explicit intent."""
    for target in _extract_target_files(event):
        err = _check_doc_manual_lock_target(event, target, repo_root)
        if err:
            return err
    return None


def check_doc_routing_compliance(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Inspect writes to README.md and AGENTS.md to enforce Documentation Routing Tree [gate: doc-routing-compliance]."""
    from .. import repochecks

    for target in _extract_target_files(event):
        base_name = posixpath.basename(repo.normalize_posix(target)).lower()
        if base_name not in ("readme.md", "agents.md"):
            continue

        rel_target = _repo_relative(target, repo_root) or target
        per_file_content = _patch_added_content_for(event, target, repo_root)
        content = per_file_content if per_file_content is not None else _extract_content(event)
        if event.tool_name in ("replace_file_content", "edit_file", "patch_file"):
            abs_target = os.path.normpath(target if os.path.isabs(target) else os.path.join(repo_root, target))
            if os.path.isfile(abs_target):
                try:
                    existing = textio.read_text(abs_target, strict=False)
                    target_chunk = event.tool_args.get("TargetContent") or event.tool_args.get("old_string") or ""
                    if target_chunk and target_chunk in existing:
                        content = existing.replace(target_chunk, content, 1)
                except OSError:
                    pass

        findings = repochecks.check_doc_routing_compliance([rel_target], lambda _: content, {})
        if findings:
            return f"Write rejected by [gate: doc-routing-compliance]: {findings[0][1]}"
    return None


_ENTITY_DIR_PATTERN = re.compile(
    r"\.along[/\\]+(?:ISSUES|DECISIONS|MILESTONES)(?:[/\\]|$)",
    re.IGNORECASE,
)
_SHELL_DELETION_CMD_RE = re.compile(
    r"(?:^|[|;&(\n\s])(?:git\s+(?:-\S+\s+)*rm|(?:rm|rmdir|del|erase|Remove-Item|ri|unlink)(?:\.exe)?)\b|"
    r"(?:os\.(?:remove|unlink|rmdir)|shutil\.rmtree|\.unlink\(\))",
    re.IGNORECASE,
)
_DELETE_TOOL_NAMES = frozenset({"delete_file", "remove_file", "unlink", "delete", "file_delete", "remove"})


def _extract_all_target_paths(event: HookEvent) -> List[str]:
    args = event.tool_args or {}
    paths: List[str] = []
    for k in (
        "TargetFile", "target_file", "Path", "path", "FilePath", "file_path",
        "AbsolutePath", "TargetPath", "target_path", "filename", "file",
    ):
        val = args.get(k)
        if val:
            if isinstance(val, str):
                paths.append(val)
            elif isinstance(val, (list, tuple)):
                paths.extend(str(x) for x in val if x)
    for k in ("paths", "files", "TargetFiles", "target_files"):
        val = args.get(k)
        if isinstance(val, (list, tuple)):
            paths.extend(str(x) for x in val if x)
        elif isinstance(val, str):
            paths.append(val)
    return paths


def _is_protected_deletion_target(path: str) -> bool:
    """True when path is a canonical Along entity or entity container whose deletion is forbidden."""
    norm = path.replace("\\", "/").rstrip("/")
    if entities.is_canonical_entity_path(norm):
        return True
    parts = norm.split("/")
    for idx in range(len(parts) - 1, -1, -1):
        if parts[idx] in (".along", ".agents"):
            rest = parts[idx + 1:]
            if not rest:
                return True
            if len(rest) == 1 and rest[0] in ("ISSUES", "DECISIONS", "MILESTONES", "SESSIONS"):
                return True
            if len(rest) == 2 and rest[0] == "ISSUES" and rest[1] == "done":
                return True
            if len(rest) == 2 and rest[0] in ("ISSUES", "DECISIONS", "MILESTONES", "SESSIONS") and ("*" in rest[1] or "?" in rest[1]):
                return True
    return False


def check_entity_deletion_protection(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Intercept file deletion tools and shell commands deleting issue/ADR/milestone files."""
    tool = (event.tool_name or "").lower()

    # 1. File deletion tools
    if tool in _DELETE_TOOL_NAMES:
        for p in _extract_all_target_paths(event):
            if _is_protected_deletion_target(p):
                return (
                    "Entity file deletion rejected by [gate: entity-deletion-protection]: "
                    "Deleting an issue, ADR or milestone file is forbidden. "
                    "Use 'along issue supersede' / 'along issue rename' (split: supersede into several keys)."
                )

    # 1b. Patch deletions (e.g. Codex apply_patch `*** Delete File:`)
    deleted_files = (event.tool_args or {}).get("DeletedFiles") or (event.tool_args or {}).get("deleted_files")
    if isinstance(deleted_files, str):
        deleted_files = [deleted_files]
    if isinstance(deleted_files, (list, tuple)):
        for p in deleted_files:
            if p and _is_protected_deletion_target(str(p)):
                return (
                    "Entity file deletion rejected by [gate: entity-deletion-protection]: "
                    "Deleting an issue, ADR or milestone file is forbidden. "
                    "Use 'along issue supersede' / 'along issue rename' (split: supersede into several keys)."
                )

    # 2. Shell commands
    if tool in ("run_command", "execute_command", "bash", "shell"):
        cmd = _extract_command(event)
        if cmd and _ENTITY_DIR_PATTERN.search(cmd):
            segments = shellparse.split_segments(cmd)
            if segments is None:
                segments = [cmd]
            for seg in segments:
                if _ENTITY_DIR_PATTERN.search(seg) and _SHELL_DELETION_CMD_RE.search(seg):
                    words = shellparse.words(seg)
                    for word in words:
                        clean_word = word.strip("\"'")
                        if _is_protected_deletion_target(clean_word):
                            return (
                                "Entity file deletion rejected by [gate: entity-deletion-protection]: "
                                "Deleting an issue, ADR or milestone file is forbidden. "
                                "Use 'along issue supersede' / 'along issue rename' (split: supersede into several keys)."
                            )

    return None


def _command_base_cwd(event: HookEvent, repo_root: str) -> str:
    """Resolve the starting working directory for a shell tool event."""
    from . import containment
    args = event.tool_args or {}
    cwd = next((str(args[k]) for k in containment.CWD_ARG_KEYS if args.get(k)), "") \
        or event.workspace_root or repo_root or ""
    if cwd and not os.path.isabs(cwd) and repo_root:
        cwd = os.path.join(repo_root, cwd)
    return cwd


def check_destructive_command(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[Any]:
    """Hold an explicit recursive delete or history rewrite that git could not undo.

    ASK in interactive sessions, DENY in autonomous ones. See `alongkit.hooks.deletion`.
    [debt--gate-simplification]
    """
    cmd = _extract_command(event)
    if not cmd or not repo_root:
        return None
    from . import containment, deletion
    cwd = _command_base_cwd(event, repo_root)
    reason = deletion.find_problem(cmd, cwd, repo_root)
    if not reason:
        return None
    decision = GateDecision.DENY if containment.is_autonomous(event) else GateDecision.ASK
    return GateResult(decision=decision, reason=reason, gate_name="destructive_command",
                      exit_code=2 if decision == GateDecision.DENY else 0)


def check_head_switch(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[Any]:
    """Hold a command that moves HEAD of a checkout other agents may share.

    ASK in interactive sessions, DENY in autonomous ones. See `alongkit.hooks.headswitch`.
    [feat--shared-checkout-branch-guard]
    """
    cmd = _extract_command(event)
    if not cmd or not repo_root:
        return None
    from . import containment, headswitch
    reason = headswitch.find_problem(cmd, _command_base_cwd(event, repo_root), repo_root)
    if not reason:
        return None
    decision = GateDecision.DENY if containment.is_autonomous(event) else GateDecision.ASK
    return GateResult(decision=decision, reason=reason, gate_name="head_switch_protection",
                      exit_code=2 if decision == GateDecision.DENY else 0)


def check_head_switch_drift(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Warn at Stop when the bound issue started on another branch than the one checked out.

    [feat--shared-checkout-branch-guard] REQ-7
    """
    if not repo_root:
        return None
    sid = event_session_key(event) if event else session.current_session_key()
    binding = session.load_binding(repo_root, sid) if sid else None
    slug = str((binding or {}).get("slug") or "")
    if not slug:
        return None
    drift = session.branch_drift(repo_root, slug)
    if not drift:
        return None
    recorded, current = drift
    return (f"Branch drift [gate: head-switch-drift]: issue '{slug}' started on '{recorded}', the checkout is "
            f"now on '{current}'. Switch back, or run 'along start {slug}' to accept the new branch.")


def check_cli_safety(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Check command line for dangerous shell patterns and destructive commands."""
    entity_err = check_entity_deletion_protection(event, repo_root, **kwargs)
    if entity_err:
        return entity_err

    cmd = _extract_command(event)
    if not cmd:
        return None

    for pattern, label in DANGEROUS_CLI_PATTERNS:
        matched = False
        if hasattr(pattern, "search_context"):
            matched = pattern.search_context(cmd, repo_root=repo_root)
        else:
            matched = bool(pattern.search(cmd))
        if matched:
            return (
                f"CLI Safety Gate Violation: {label} detected in command: {cmd.strip()[:100]}. "
                "Use native file editing tools and Along lifecycle scripts instead."
            )
    return None


#: Shared unanchored, word-bounded command pattern for every commit gate.
GIT_COMMIT_RE = re.compile(
    r"""\bgit(?:\.exe)?\s+(?:(?:-[Cc]\s*(?:"[^"]*"|'[^']*'|[^\s"']+)|--(?:git-dir|work-tree|namespace)(?:=|\s+)(?:"[^"]*"|'[^']*'|[^\s"']+)|--(?:no-pager|bare|paginate))\s+)*commit\b(?!-)"""
)

_CONFLICT_MARKER_LINE = re.compile(r"^(<{7} |={7}$|>{7} |<{7}$|>{7}$)")
_COMMIT_ALL_FLAG = re.compile(r"(?:^|\s)(?:-[a-zA-Z]*a[a-zA-Z]*|--all)(?:\s|$)")
_COMMIT_MSG_FILE_RE = re.compile(r"""(?:\s-F\s*|\s--file[=\s]\s*)(?:"([^"]+)"|'([^']+)'|([^\s'"]+))""")
_COMMIT_VALUE_FLAGS = frozenset({
    "-m", "--message", "-F", "--file", "-C", "--reuse-message",
    "-c", "--reedit-message", "--fixup", "--squash", "-t", "--template",
    "--author", "--date", "--cleanup", "--trailer", "--pathspec-from-file",
    "-u", "--untracked-files", "-S", "--gpg-sign",
})
_COMMIT_SHORT_VALUE_FLAGS = frozenset({"m", "F", "C", "c", "t", "S", "u"})
_SHELL_LEAD_KEYWORDS = frozenset({
    "do", "then", "else", "elif", "if", "while", "until", "{", "(", "!",
    "time", "command", "builtin", "exec", "sudo", "doas", "env", "nohup",
})
_SHELL_WRAPPER_NAMES = frozenset({"sh", "bash", "zsh", "dash", "ksh", "pwsh", "powershell", "cmd"})
_ENV_ASSIGNMENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
_CD_COMMANDS = frozenset({"cd", "chdir", "pushd", "set-location", "sl"})


def _has_commit_all_flag(commit_args: Sequence[str]) -> bool:
    """True when `git commit` options include `-a` / `--all` (outside message/file values)."""
    skip_next = False
    for arg in commit_args:
        if skip_next:
            skip_next = False
            continue
        if arg == "--":
            break
        if arg == "--all":
            return True
        if arg.startswith("-") and not arg.startswith("--"):
            chars = arg[1:]
            for idx, ch in enumerate(chars):
                if ch == "a":
                    return True
                if ch in _COMMIT_SHORT_VALUE_FLAGS:
                    if idx == len(chars) - 1:
                        skip_next = True
                    break
            continue
        if arg in _COMMIT_VALUE_FLAGS:
            skip_next = True
    return False


def _extract_nested_shell_script(exe: str, args: Sequence[str]) -> Optional[str]:
    """Return inner command string for `sh -c ...`, `pwsh -Command ...`, or `cmd /c ...`."""
    if exe in ("sh", "bash", "zsh", "dash", "ksh"):
        for idx, arg in enumerate(args[:-1]):
            if arg == "--":
                break
            if arg.startswith("-") and not arg.startswith("--") and "c" in arg[1:]:
                return args[idx + 1]
    elif exe in ("pwsh", "powershell"):
        for idx, arg in enumerate(args[:-1]):
            if arg.lower() in ("-c", "-command"):
                return args[idx + 1]
    elif exe == "cmd":
        for idx, arg in enumerate(args[:-1]):
            if arg.lower() in ("/c", "/k"):
                return args[idx + 1]
    return None


def _extract_git_commit_invocations(
    cmd: str, base_cwd: str = "", _depth: int = 0
) -> List[Tuple[str, bool, str]]:
    """Return `(commit_cwd, commit_all, segment)` for every real `git commit` in `cmd`."""
    if not cmd or _depth >= 3 or not GIT_COMMIT_RE.search(cmd):
        return []

    segments = shellparse.split_segments(cmd)
    if segments is None:
        m = GIT_COMMIT_RE.search(cmd)
        if not m:
            return []
        commit_cwd = base_cwd
        head_words = shellparse.words(m.group(0))
        if head_words:
            commit_cwd, _ = shellparse.git_subcommand(head_words, base_cwd)
        commit_all = bool(_COMMIT_ALL_FLAG.search(cmd[m.end():]))
        return [(commit_cwd, commit_all, cmd)]

    hits: List[Tuple[str, bool, str]] = []
    cur_cwd = base_cwd

    for seg in segments:
        seg_words = shellparse.words(seg)
        if seg_words is None:
            m = GIT_COMMIT_RE.search(seg)
            if m:
                hits.append((cur_cwd, bool(_COMMIT_ALL_FLAG.search(seg[m.end():])), seg))
            continue
        if not seg_words:
            continue

        head = seg_words[0].lower()
        if head in _CD_COMMANDS:
            target_arg = None
            for arg in seg_words[1:]:
                low_arg = arg.lower()
                if low_arg in ("-path", "-literalpath", "-lp", "-pspath", "/d") or arg.startswith("-"):
                    continue
                target_arg = arg
                break
            if target_arg:
                expanded = os.path.expanduser(target_arg)
                cur_cwd = os.path.normpath(os.path.join(cur_cwd, expanded)) if cur_cwd else os.path.normpath(expanded)
            continue

        if not GIT_COMMIT_RE.search(seg):
            continue

        idx = 0
        while idx < len(seg_words):
            tok = seg_words[idx]
            low = tok.lower()
            if low in _SHELL_LEAD_KEYWORDS or _ENV_ASSIGNMENT_RE.match(tok):
                idx += 1
                continue
            break
        if idx >= len(seg_words):
            continue

        exe = os.path.basename(seg_words[idx]).lower()
        if exe.endswith(".exe"):
            exe = exe[:-4]

        if exe in _SHELL_WRAPPER_NAMES:
            nested = _extract_nested_shell_script(exe, seg_words[idx + 1:])
            if nested:
                hits.extend(_extract_git_commit_invocations(nested, cur_cwd, _depth + 1))
            continue

        if exe != "git":
            continue

        git_cwd, sub = shellparse.git_subcommand(seg_words[idx:], cur_cwd)
        if sub and sub[0] == "commit":
            hits.append((git_cwd, _has_commit_all_flag(sub[1:]), seg))

    return hits


def find_added_conflict_markers(diff_text: str) -> List[str]:
    """Return `path:marker` for every conflict marker a unified diff adds."""
    hits: List[str] = []
    current = ""
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            current = line[4:].strip()
            if current.startswith("b/"):
                current = current[2:]
            continue
        if line.startswith("+") and not line.startswith("+++"):
            added = line[1:]
            if _CONFLICT_MARKER_LINE.match(added):
                hits.append(f"{current}: {added.strip()[:20]}")
    return hits


def _run_git_diff_for_commit(
    diff_cmd: List[str], commit_cwd: str, repo_root: str
) -> Optional[proc.CommandResult]:
    """Run `diff_cmd` in `commit_cwd`, falling back to `repo_root` when `commit_cwd` is not a git repo."""
    if commit_cwd and os.path.isdir(commit_cwd):
        result = proc.run_capture(diff_cmd, cwd=commit_cwd)
        if result.returncode == 0:
            return result
        if repo_root and os.path.isdir(repo_root) and not repo._same_path(commit_cwd, repo_root):
            if not proc.run_capture(["git", "rev-parse", "--git-dir"], cwd=commit_cwd).ok:
                return proc.run_capture(diff_cmd, cwd=repo_root)
        return result
    if repo_root and os.path.isdir(repo_root):
        return proc.run_capture(diff_cmd, cwd=repo_root)
    return None


def check_commit_issue_binding(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[GateResult]:
    """Allow non-commit commands whose text merely mentions `git commit`; pass real commits to regex_match."""
    cmd = _extract_command(event)
    if not cmd:
        return GateResult(decision=GateDecision.ALLOW, gate_name="commit_issue_binding")
    base_cwd = _command_base_cwd(event, repo_root)
    if not _extract_git_commit_invocations(cmd, base_cwd):
        return GateResult(decision=GateDecision.ALLOW, gate_name="commit_issue_binding")
    return None


def check_staged_conflict_markers(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Block `git commit` when the content it would record adds conflict markers.

    Inspects `git diff --cached` (or `git diff HEAD` when the command commits all tracked
    changes with `-a` / `--all`), not the command line. See
    [bug--conflict-marker-gate-wrong-target].
    """
    cmd = _extract_command(event).strip()
    if not cmd:
        return None
    base_cwd = _command_base_cwd(event, repo_root)
    invocations = _extract_git_commit_invocations(cmd, base_cwd)
    if not invocations:
        return None
    for commit_cwd, commit_all, _seg in invocations:
        diff_cmd = ["git", "diff", "HEAD" if commit_all else "--cached", "-U0", "--no-color", "--no-ext-diff"]
        result = _run_git_diff_for_commit(diff_cmd, commit_cwd, repo_root)
        if result is None or result.returncode != 0:
            continue
        hits = find_added_conflict_markers(result.stdout or "")
        if hits:
            shown = "; ".join(hits[:5]) + (" ..." if len(hits) > 5 else "")
            return (
                "Git commit rejected by [gate: commit-no-conflict-markers]: unresolved merge conflict "
                f"markers in staged content ({shown}). Resolve the conflicts and stage the files again."
            )
    return None


def check_ai_coauthor(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Block `git commit` whose message carries an AI `Co-Authored-By:` trailer.

    Looks at the command line (`-m`, heredoc) and at a message file passed with
    `-F` / `--file`. Human co-authors pass. See [feat--suppress-ai-coauthor-attribution].
    """
    cmd = _extract_command(event)
    base_cwd = _command_base_cwd(event, repo_root)
    invocations = _extract_git_commit_invocations(cmd, base_cwd)
    if not invocations or attribution.allow_ai_coauthor(repo_root or invocations[0][0]):
        return None
    trailer = attribution.find_ai_coauthor(cmd)
    if trailer is None:
        for commit_cwd, _commit_all, seg in invocations:
            file_match = _COMMIT_MSG_FILE_RE.search(seg) or _COMMIT_MSG_FILE_RE.search(cmd)
            if not file_match:
                continue
            raw_path = file_match.group(1) or file_match.group(2) or file_match.group(3)
            if not raw_path or raw_path == "-":
                continue
            if os.path.isabs(raw_path):
                candidates = [raw_path]
            else:
                candidates = [os.path.join(p, raw_path) for p in (commit_cwd, repo_root) if p] or [raw_path]
            for msg_path in candidates:
                if os.path.isfile(msg_path):
                    try:
                        trailer = attribution.find_ai_coauthor(textio.read_text(msg_path, strict=False))
                    except OSError:
                        trailer = None
                    if trailer is not None:
                        break
            if trailer is not None:
                break
    if trailer is None:
        return None
    return (
        f"Git commit rejected by [gate: commit-no-ai-coauthor]: '{trailer[:80]}' names an AI "
        "agent as co-author. Remove the trailer; GitHub would list the vendor as a contributor."
    )


_APPROVAL_RECORD_SHELL_RE = re.compile(
    r"""(?:\.along[\\/]\.session[\\/](?:bindings[\\/][^\s"']*|[^\\/\s"']+[\\/](?:state\.json|events\.jsonl)|plan-approvals\.jsonl)|\.along[\\/]diagnostics[\\/]activity[\\/][^\s"']*)""",
    re.IGNORECASE,
)

_PWSH_RECORD_WRITERS = re.compile(
    r"\b(?:Set-Content|Add-Content|Out-File|Copy-Item|Move-Item|Remove-Item|New-Item|Clear-Content)\b",
    re.IGNORECASE,
)

_DOTNET_IO_WRITE = re.compile(r"\[(?:System\.)?IO\.File\]::Write", re.IGNORECASE)

_INLINE_INTERPRETER_RE = re.compile(
    r"""(?:\b(?:python\d*|py)(?:\.exe)?\s+(?:-[a-zA-Z]*c\b)|\bnode(?:\.exe)?\s+(?:-[a-zA-Z]*e\b)|\bperl(?:\.exe)?\s+(?:-[a-zA-Z]*e\b)|\bruby(?:\.exe)?\s+(?:-[a-zA-Z]*e\b)|\b(?:pwsh|powershell)(?:\.exe)?\s+.*-(?:c|command)\b)""",
    re.IGNORECASE,
)


def _extract_approval_record_token(seg: str) -> str:
    tokens = shellwrite._lex(seg)
    for tok_text, is_op in tokens:
        if not is_op:
            clean = shellwrite._unquote(tok_text)
            if _APPROVAL_RECORD_SHELL_RE.search(clean):
                return clean
    m = _APPROVAL_RECORD_SHELL_RE.search(seg)
    return m.group(0) if m else ".along/.session/state.json"


def check_approval_record_shell_write(event: HookEvent, repo_root: str) -> Optional[str]:
    """Deny shell commands that write to approval records before they run [REQ-2]."""
    cmd = _extract_command(event)
    if not cmd:
        return None

    segments = shellparse.split_segments(cmd)
    if segments is None:
        segments = [cmd]

    for seg in segments:
        m_rec = _APPROVAL_RECORD_SHELL_RE.search(seg)
        if not m_rec:
            continue
        record_path = _extract_approval_record_token(seg)

        # 1. Inline interpreters whose code names the record
        if _INLINE_INTERPRETER_RE.search(seg):
            return (
                f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                "only the along CLI writes it."
            )

        # 2. PowerShell .NET IO reflection
        if _DOTNET_IO_WRITE.search(seg):
            return (
                f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                "only the along CLI writes it."
            )

        # 3. PowerShell cmdlets that write/create/delete files
        if _PWSH_RECORD_WRITERS.search(seg):
            return (
                f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                "only the along CLI writes it."
            )

        # 4. dd with of=<record>
        if re.search(r"\bdd\b.*?\bof=[^\s]*\.along", seg, re.IGNORECASE):
            return (
                f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                "only the along CLI writes it."
            )

        # 5. sed -i / --in-place
        if re.search(r"\bsed\b.*?(?:-i\b|--in-place\b)", seg, re.IGNORECASE):
            return (
                f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                "only the along CLI writes it."
            )

        tokens = shellwrite._lex(seg)

        # 6. Redirections (> / >> / 1> / &> / *>) to the approval record
        for idx, (tok_text, is_op) in enumerate(tokens):
            if is_op and (tok_text.endswith(">") or tok_text.endswith(">>")):
                if idx + 1 < len(tokens):
                    target = shellwrite._unquote(tokens[idx + 1][0])
                    m_target = _APPROVAL_RECORD_SHELL_RE.search(target)
                    if m_target:
                        return (
                            f"PLAN_REQUIRED [gate: require-plan-approval]: '{target}' is an approval record; "
                            "only the along CLI writes it."
                        )

        # 7. tee targeting the approval record
        for idx, (tok_text, is_op) in enumerate(tokens):
            if not is_op and tok_text.lower() == "tee":
                for a_tok, a_op in tokens[idx + 1:]:
                    if a_op:
                        break
                    clean = shellwrite._unquote(a_tok)
                    if clean.startswith("-"):
                        continue
                    m_tee = _APPROVAL_RECORD_SHELL_RE.search(clean)
                    if m_tee:
                        return (
                            f"PLAN_REQUIRED [gate: require-plan-approval]: '{clean}' is an approval record; "
                            "only the along CLI writes it."
                        )

        # 8. Explicit file writing / deleting commands: cp, mv, install, rm, truncate, del, erase
        for idx, (tok_text, is_op) in enumerate(tokens):
            if not is_op:
                bare = shellwrite._unquote(tok_text).lower().rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
                if bare in ("cp", "mv", "install", "rm", "truncate", "del", "erase"):
                    return (
                        f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                        "only the along CLI writes it."
                    )
                if bare == "jq" and any(t[0] in ("-i", "--in-place") for t in tokens):
                    return (
                        f"PLAN_REQUIRED [gate: require-plan-approval]: '{record_path}' is an approval record; "
                        "only the along CLI writes it."
                    )
    return None


def is_unbound(repo_root: str, key: Optional[str]) -> bool:
    """True when the agent session is not bound to an issue (no binding, no runner slug)."""
    _slug, how = session.resolve_active_session(repo_root, key)
    return how not in ("binding", "env", "elsewhere")


def _enforce_unbound(options: Optional[Dict[str, Any]]) -> bool:
    """Gate option `enforce_unbound`: also hold sessions not bound to an issue (default off)."""
    return bool((options or {}).get("enforce_unbound", False))


def _approved_since(
    ctx: str,
    slug: str,
    turn_start: Optional[str],
    baseline_count: Optional[int] = None,
) -> bool:
    """True when `slug`'s ledger in `ctx` holds an approve event since `turn_start`.

    Legacy baselines without `turn_start` compare the approve event count against
    `baseline_count` (supplied for the baseline slug only).
    """
    events = session.load_events(ctx, slug)
    if turn_start:
        start_epoch = session._iso_to_epoch(turn_start)
        if start_epoch is None:
            return False
        for ev in events:
            if ev.get("kind") != "approve":
                continue
            ev_epoch = session._iso_to_epoch(ev.get("ts") or "")
            if ev_epoch is not None and ev_epoch >= start_epoch:
                return True
        return False
    if baseline_count is None:
        return False
    return sum(1 for ev in events if ev.get("kind") == "approve") > baseline_count


def _revoke_forged_approval(
    repo_root: str,
    trace_key: str,
    approval_bl: Optional[Dict[str, Any]],
) -> Optional[str]:
    """Revoke plan approvals flipped this turn without a matching ledger approve event.

    Each approval record is judged by its own slug and context ledger so approving
    or switching to another issue in the same turn is never blamed on the baseline slug.
    [bug--autonomous-gate-residual-holes] REQ-2
    [bug--gate-approval-baseline-false-positive]
    """
    if not isinstance(approval_bl, dict) or not approval_bl.get("slug"):
        return None
    bl_slug = str(approval_bl["slug"])
    bl_ctx_rel = approval_bl.get("ctx")
    bl_ctx = (
        os.path.realpath(os.path.normpath(os.path.join(repo_root, bl_ctx_rel)))
        if bl_ctx_rel
        else repo_root
    )
    bl_ctx_key = os.path.normcase(os.path.realpath(bl_ctx))
    turn_start = approval_bl.get("turn_start")
    bl_count = approval_bl.get("ledger_approves", 0)

    binding = session.load_binding(repo_root, trace_key)
    cur_binding_app = bool(binding and binding.get("plan_approved"))
    judged_slug = (binding.get("approved_slug") or binding.get("slug")) if binding else None
    judged_ctx = (session.binding_context(repo_root, binding) or repo_root) if binding else None

    binding_forged = False
    if cur_binding_app and judged_slug and judged_ctx:
        judged_ctx_key = os.path.normcase(os.path.realpath(judged_ctx))
        same_target = (judged_slug == bl_slug) and (judged_ctx_key == bl_ctx_key)
        if (not same_target) or (not approval_bl.get("binding_approved", False)):
            if not _approved_since(judged_ctx, judged_slug, turn_start, bl_count if same_target else None):
                binding_forged = True

    st = session.load_state(bl_ctx, bl_slug)
    cur_state_app = bool(st and st.get("plan_approved"))
    state_forged = False
    if (not approval_bl.get("state_approved", False)) and cur_state_app:
        if not _approved_since(bl_ctx, bl_slug, turn_start, bl_count):
            state_forged = True

    if not binding_forged and not state_forged:
        return None

    # The parts that need no state lock go first, so a lock timeout cannot leave the
    # binding approved or the denial unrecorded. [task--orchestration-runner-reliability-followup] REQ-1
    if binding_forged and binding:
        binding["plan_approved"] = False
        binding["approved_slug"] = None
        session.save_binding(repo_root, trace_key, binding)

    targets: Dict[Tuple[str, str], Tuple[str, str]] = {}
    if binding_forged and judged_slug and judged_ctx:
        targets[(os.path.normcase(os.path.realpath(judged_ctx)), judged_slug)] = (judged_ctx, judged_slug)
    if state_forged:
        targets[(bl_ctx_key, bl_slug)] = (bl_ctx, bl_slug)

    target_list = list(targets.values())
    for target_ctx, target_slug in target_list:
        session.append_event(
            target_ctx,
            target_slug,
            trace_key,
            "deny",
            extra={"gate": "require_plan_approval", "reason": "forged plan approval revoked"},
        )

    names = ", ".join(f"'{s}'" for s in sorted({s for _, s in target_list}))
    forged_msg = (
        f"PLAN_REQUIRED [gate: require-plan-approval]: the plan for {names} was marked "
        "approved this turn without 'along plan approve' or the user's plan-mode approval; "
    )
    lock_err: Optional[TimeoutError] = None
    for target_ctx, target_slug in target_list:
        try:
            session.update_state(target_ctx, target_slug, phase="planning", plan_approved=False)
        except TimeoutError as exc:
            lock_err = exc
    if lock_err is not None:
        # Stop stays blocked: the next Stop re-runs this check and finishes the revocation.
        return (
            forged_msg
            + "the session binding approval was revoked, but the blackboard state could not "
            f"be updated yet ({lock_err}). The revocation is retried on the next stop. "
            "Ask the user to approve the plan."
        )
    return forged_msg + "the approval was revoked. Ask the user to approve the plan."


_GENERIC_PLAN_APPROVE_TEXT: str = (
    "EnterPlanMode / ExitPlanMode, or write the plan directly into .along/ISSUES/<key>/plan.md "
    "('along plan draft <slug>'), show that path, and run 'along plan approve <slug>' after the user's yes"
)


def _plan_next_step(repo_root: str, slug: Optional[str], key: Optional[str]) -> str:
    """Return one concrete next step for a missing or unapproved plan (read-only)."""
    if slug is None:
        return "run 'along start <slug>' to bind this session to its issue first"
    state = session.issue_plan_state(repo_root, slug)
    raw_path = session.issue_plan_file(repo_root, slug) or session.plan_path(repo_root, slug)
    path = repo.normalize_posix(repo.safe_relpath(raw_path, repo_root))
    if state is None:
        return (
            f"run 'along plan draft {slug}', write the plan into {path}, "
            "show that path to the user, and stop editing until the user answers"
        )
    if state == "needs-approval":
        return (
            f"the plan at {path} waits for the user's yes; stop editing and ask the user; "
            f"after the yes run 'along plan approve {slug}'"
        )
    if state == "needs-rework":
        return f"revise the plan with the user: 'along plan revise {slug} --plan-file <file> --reason \"...\"'"
    if state == session.PLAN_UNCONFIRMED:
        return (
            f"the plan of {slug} is approved but not confirmed on this machine; "
            f"run 'along plan approve {slug}' after the user confirms"
        )
    if state == session.PLAN_READY and session.get_session_phase(repo_root, slug=slug, key=key) not in session.EDIT_PHASES:
        return f"run 'along start {slug}' to re-bind with the approval"
    return _GENERIC_PLAN_APPROVE_TEXT


def _bump_plan_gate_streak(
    repo_root: str,
    key: Optional[str],
    slug: Optional[str],
    plan_state: Optional[str],
) -> int:
    """Increment consecutive PreToolUse plan-gate holds for (slug, plan_state) in the trace."""
    trace = load_activity_trace(repo_root, key)
    streak = trace.get("plan_gate_streak")
    if (
        isinstance(streak, dict)
        and streak.get("slug") == slug
        and streak.get("plan_state") == plan_state
        and isinstance(streak.get("count"), int)
        and not isinstance(streak.get("count"), bool)
    ):
        count = streak["count"] + 1
    else:
        count = 1
    trace["plan_gate_streak"] = {"slug": slug, "plan_state": plan_state, "count": count}
    save_activity_trace(repo_root, trace, key)
    return count


def check_mutation_authorization(event: HookEvent, repo_root: str, options: Optional[Dict[str, Any]] = None,
                                 **kwargs: Any) -> Optional[Any]:
    """Hold repository changes made without an approved plan, judged by facts, not predictions.

    - PreToolUse of a file-writing tool: the target path (in the repository, not a planning or
      session artifact) and no approved plan.
    - Stop: what the turn changed in the working tree (`turnstate`, baseline taken at the
      user's message) outside Along state and planning artifacts, with no approved plan. This
      covers shell commands, which are never classified before they run.

    Sessions not bound to an issue are not held unless the repository sets
    `enforce_unbound: true`. [debt--gate-simplification]
    """
    if not repo_root:
        return None
    tool = event.tool_name
    if event.event_type == HookEventType.PRE_TOOL_USE:
        if tool in SHELL_TOOLS:
            denial = check_approval_record_shell_write(event, repo_root)
            if denial:
                return denial
            if not _extract_target_files(event):
                return None
        elif tool not in WRITE_TOOLS:
            return None
        changed = []
        for target in _extract_target_files(event):
            rel_target = _repo_relative(target, repo_root)
            # Outside the repository root (brain artifacts, temporary directories): not ours.
            if rel_target is None:
                continue
            # The records this gate trusts are written by the along CLI, never by a file tool,
            # bound session or not. [bug--plan-approval-self-approval-bypass]
            if _matches_in_context(rel_target, repo_root, list(APPROVAL_RECORD_PATTERNS)):
                return (
                    f"PLAN_REQUIRED [gate: require-plan-approval]: '{rel_target}' is an approval record "
                    "(session binding or blackboard state). It is written only by the along CLI "
                    "('along start', 'along plan approve', 'along scratch ...'), never by a file tool."
                )
            if _sets_plan_approved(event, rel_target, repo_root, raw_target=target):
                return (
                    f"PLAN_REQUIRED [gate: require-plan-approval]: '{rel_target}' would set plan_status: approved. "
                    "Only 'along plan approve <slug>' sets it, after the user's explicit yes to the plan; "
                    "set needs-approval and show the plan to the user."
                )
            if not (
                _matches_in_context(rel_target, repo_root, list(MUTATION_WHITELIST_PATTERNS))
                or closeout.is_compiled_projection(rel_target, repo_root)
            ):
                changed.append(rel_target)
        if not changed:
            return None
    elif event.event_type == HookEventType.STOP:
        trace_key = event_session_key(event)
        trace = load_activity_trace(repo_root, trace_key)
        forged_msg = _revoke_forged_approval(repo_root, trace_key, trace.get("approval_baseline"))
        if forged_msg:
            return forged_msg

        baseline = trace.get("turn_baseline")
        if not isinstance(baseline, dict):
            return None
        from . import turnstate
        turn_changes = turnstate.changed_since(repo_root, baseline)
        forged = _unlogged_plan_approvals(turn_changes, repo_root)
        if forged:
            return (f"PLAN_REQUIRED [gate: require-plan-approval]: this turn set plan_status: approved in "
                    f"{', '.join(forged)} without 'along plan approve'. Revert it to needs-approval and ask "
                    "the user to approve the plan.")

        writes = trace.get("turn_writes")
        if isinstance(writes, list):
            mine = set(writes)
            pending = trace.get("shell_pending")
            if isinstance(pending, dict):  # a shell command without PostToolUse: count it
                mine.update(turnstate.changed_since(repo_root, pending.get("snap") or {}))
            real_root = os.path.realpath(repo_root)

            def _norm_k(p: str) -> str:
                try:
                    abs_p = os.path.realpath(os.path.join(repo_root, p))
                    rel_p = repo.safe_relpath(abs_p, real_root)
                    return closeout.path_key(rel_p)
                except (ValueError, OSError):
                    return closeout.path_key(p)

            mine_keys = {_norm_k(p) for p in mine}
            # [bug--stop-gate-empty-writes-fallback] One rule, whatever this session wrote:
            # a change is excused only when another session recorded it in its turn_writes.
            # A change no session recorded is counted: the user's editor and a write through a
            # tool the hooks do not see (an MCP tool, say) look the same here, and excusing the
            # first would let the second bypass the plan. This session's own writes always count.
            other_writes = set()
            act_dir = os.path.join(repo.diagnostics_dir(repo_root), "activity")
            if os.path.isdir(act_dir):
                turn_start = session.last_user_prompt_at(repo_root, trace_key)
                turn_epoch = session._iso_to_epoch(turn_start) if turn_start else None
                for fname in os.listdir(act_dir):
                    if fname.endswith(".json") and fname[:-5] != trace_key:
                        if turn_epoch is not None:
                            try:
                                if os.path.getmtime(os.path.join(act_dir, fname)) < turn_epoch:
                                    continue
                            except OSError:
                                pass
                        other_trace = load_activity_trace(repo_root, fname[:-5])
                        for p in other_trace.get("turn_writes") or []:
                            other_writes.add(_norm_k(p))
            foreign = [p for p in turn_changes
                       if _norm_k(p) in other_writes and _norm_k(p) not in mine_keys]
            turn_changes = [p for p in turn_changes if p not in foreign]

            if foreign:
                session.trace_event(repo_root, trace_key,
                                    f"stop: {len(foreign)} path(s) recorded by other sessions this turn "
                                    "were not counted", collapse=True)

        changed = [p for p in turn_changes if _is_plan_governed(p, repo_root)]
        if not changed:
            return None
    else:
        return None

    key = event_session_key(event)
    if not _enforce_unbound(options) and is_unbound(repo_root, key):
        return None
    slug, how = session.resolve_active_session(repo_root, key)
    if session.is_plan_approved(repo_root, slug=slug, key=key):
        phase = session.get_session_phase(repo_root, slug=slug, key=key)
        if phase in session.EDIT_PHASES or not slug:
            return None
        if phase == session.DEFAULT_PHASE and session.issue_plan_state(repo_root, slug) == session.PLAN_READY:
            return None
        from .. import profiles
        if profiles.autonomous_from_env():
            return None

    target = f"issue '{slug}'" if slug else "this session"
    if how == "ambiguous":
        target = "this session (several in-progress issues, none bound to it)"
    approve = _GENERIC_PLAN_APPROVE_TEXT
    if event.event_type == HookEventType.STOP:
        turn_start = session.last_user_prompt_at(repo_root, key)
        did = stop_denial_id("require_plan_approval", key, changed, turn_start)
        stop_list = [d for d in trace.get("stop_denials") or [] if isinstance(d, dict)]
        if any(d.get("id") == did and d.get("state") == "acked" for d in stop_list):
            return None

        trace["last_stop_denial"] = {"id": did, "gate": "require_plan_approval", "paths": changed}
        save_activity_trace(repo_root, trace, key)

        shown = ", ".join(changed[:5]) + (f" (+{len(changed) - 5})" if len(changed) > 5 else "")
        return (f"PLAN_REQUIRED [gate: require-plan-approval]: this turn changed {shown} with no approved "
                f"plan for {target}. Ask the user: approve ({_plan_next_step(repo_root, slug, key)}) or revert ('git checkout -- <files>' / "
                f"delete the new files). Or tell the user what is left and why, then 'along gates ack {did} --note \"...\"'.")
    count = _bump_plan_gate_streak(
        repo_root, key, slug, session.issue_plan_state(repo_root, slug) if slug else None
    )
    if count >= PLAN_GATE_HINT_AFTER:
        reason = (
            f"PLAN_REQUIRED [gate: require-plan-approval]: no approved plan for {target} to edit "
            f"'{changed[0]}'. Next step: {_plan_next_step(repo_root, slug, key)} (hold {count} for this "
            "plan state; every further edit is held the same way)."
        )
    else:
        reason = (f"PLAN_REQUIRED [gate: require-plan-approval]: no approved plan for {target} to edit "
                  f"'{changed[0]}'. Fix: {approve}.")
    from .. import profiles
    from . import containment
    if profiles.resolve_active_profile(repo_root) == profiles.PROFILE_AUTONOMOUS or containment.is_autonomous(event):
        return GateResult(decision=GateDecision.DENY, reason=reason, gate_name="require_plan_approval", exit_code=2)
    from .adapters import can_ask
    if can_ask(event.runtime):
        return GateResult(decision=GateDecision.ASK, reason=reason, gate_name="require_plan_approval")
    return reason

def _is_ticket(rel: str, repo_root: str) -> bool:
    """An issue ticket (`.along/ISSUES/<key>.md`, or in `done/`), not a file in an issue folder."""
    rel = repo.normalize_posix(rel)
    return _matches_in_context(rel, repo_root, list(ISSUE_TICKET_PATTERNS)) and entities.is_issue_ticket_path(rel)


def _ticket_context(repo_root: str, rel: str) -> str:
    """The directory owning the `.along/` a ticket lives in (a subproject's, or the root)."""
    rel = repo.normalize_posix(rel)
    head = rel[:rel.rfind(".along/")].rstrip("/") if ".along/" in rel else ""
    return os.path.join(repo_root, head) if head else repo_root


def _sets_plan_approved(
    event: HookEvent,
    rel_target: str,
    repo_root: str,
    raw_target: Optional[str] = None,
) -> bool:
    """A file-tool write to a ticket that adds `plan_status: approved` it does not have yet."""
    if not _is_ticket(rel_target, repo_root):
        return False
    per_file = _patch_added_content_for(event, raw_target or rel_target, repo_root)
    written_text = per_file if per_file is not None else (_extract_content(event) or str(event.tool_args.get("new_string") or ""))
    if not _PLAN_APPROVED_RE.search(written_text):
        return False
    path = os.path.join(repo_root, rel_target)
    try:
        current = textio.read_text(path, strict=False) if os.path.isfile(path) else ""
    except OSError:
        current = ""
    return not _PLAN_APPROVED_RE.search(current)


def _unlogged_plan_approvals(changed: List[str], repo_root: str) -> List[str]:
    """Tickets changed this turn that say `plan_status: approved` while the CLI's approval log
    does not end with an approval for them (a shell write past the file-tool guard). A ticket
    approved earlier and edited for another reason this turn is not reported."""
    tickets = [p for p in changed if _is_ticket(p, repo_root)]
    if not tickets:
        return []
    forged = []
    for rel in tickets:
        path = os.path.join(repo_root, rel)
        try:
            text = textio.read_text(path, strict=False) if os.path.isfile(path) else ""
        except OSError:
            continue
        if _PLAN_APPROVED_RE.search(text) and not session.plan_approval_confirmed(
                _ticket_context(repo_root, rel), os.path.basename(rel)[:-3]):
            forged.append(rel)
    return forged


def _is_along_state(rel: str) -> bool:
    """A path under any `.along/` except its lifecycle hooks in `.along/scripts/` (code)."""
    parts = repo.normalize_posix(rel).lower().split("/")
    if ".along" not in parts:
        return False
    idx = parts.index(".along")
    return not (len(parts) > idx + 2 and parts[idx + 1] == "scripts")


def _is_plan_governed(rel: str, repo_root: str) -> bool:
    """A path whose change needs an approved plan: not Along state, not a planning
    artifact, not a projection the KB engines compile (any level). REQ-1"""
    if _matches_in_context(rel, repo_root, list(MUTATION_WHITELIST_PATTERNS)):
        return False
    if closeout.is_compiled_projection(rel, repo_root):
        return False
    return not _is_along_state(rel)


def _check_active_issue_target(
    event: HookEvent,
    target: str,
    repo_root: str,
    excludes: List[str],
) -> Optional[str]:
    # Outside the repository root (brain artifacts, temp files, another drive): not ours.
    rel_target = _repo_relative(target, repo_root)
    if rel_target is None:
        return None

    # Along's own state (any .along/, any context) is never anchored; .along/scripts/ is code.
    # [debt--gate-simplification]
    if _is_along_state(rel_target):
        return None
    if _matches_in_context(rel_target, repo_root, excludes):
        return None

    # A file of a subproject with its own .along/ is anchored by that subproject's issue
    # (subproject_boundary decides whether a root issue may cover it).
    key = event_session_key(event)
    ctx = subproject_context(repo_root, repo.normalize_posix(rel_target))
    if ctx and _subproject_issue_ok(ctx, repo_root, key):
        return None

    issues_dir = _issues_dir(repo_root)
    if not os.path.isdir(issues_dir):
        return None

    # Verify this session's bound issue first
    active_slug, how = session.resolve_active_session(repo_root, key)
    if how == "elsewhere" and _bound_scope_covers(repo_root, key, rel_target):
        return None
    if how == "elsewhere":
        bctx, bslug = session.resolve_bound(repo_root, key)
        where = repo.canonical_relpath(bctx, repo_root) if bctx else "?"
        return (
            f"Mandatory Issue Anchoring Violation [gate: require-active-issue]: this session is bound to "
            f"'{bslug}' in '{where}/.along/', and '{rel_target}' is outside that subproject. Bind an issue "
            f"of this .along/ (or an umbrella issue) with 'along start <slug>', or declare the folder in "
            f"the bound issue's scope ('along start {bslug} --write-scope <path>'). "
            f"Or add it to this session's scope: 'along session scope add <ctx>:<key>' or "
            f"'along session scope add <path>'."
        )
    if how == "ambiguous":
        return (
            f"Mandatory Issue Anchoring Violation [gate: require-active-issue]: "
            f"Several issues are in progress and none is bound to this agent session. "
            f"Run 'along start <slug>' to bind it before modifying '{rel_target}'."
        )
    if active_slug:
        has_active = False
        try:
            for prefix in ISSUE_FILE_PREFIXES:
                candidate = os.path.join(issues_dir, f"{prefix}{active_slug}.md")
                if os.path.isfile(candidate):
                    content = textio.read_text(candidate, strict=False)
                    mapping, _body, _err = frontmatter.try_parse(content)
                    if mapping and mapping.get("status") == "in-progress":
                        has_active = True
                        break
        except (OSError, UnicodeDecodeError, ValueError):
            pass

        if not has_active:
            return (
                f"Mandatory Issue Anchoring Violation [gate: require-active-issue]: "
                f"Active session '{active_slug}' is not bound to an in-progress issue in .along/ISSUES/. "
                f"Run 'along start {active_slug}' before modifying repository code."
            )
        return None

    # If no session-bound issue, check if any issue is in-progress
    has_active = False
    try:
        with os.scandir(issues_dir) as entries:
            for entry in entries:
                if entry.is_file() and entry.name.endswith(".md"):
                    content = textio.read_text(entry.path, strict=False)
                    mapping, _body, _err = frontmatter.try_parse(content)
                    if mapping and mapping.get("status") == "in-progress":
                        has_active = True
                        break
    except (OSError, UnicodeDecodeError, ValueError):
        pass

    # Runtimes without a session id keep the repository-level inquiry lock.
    gst = session.load_global_session_state(repo_root) if not key else None
    if gst and gst.get("phase") == "inquiry" and not gst.get("plan_approved", False):
        return (
            f"Mandatory Issue Anchoring Violation [gate: require-active-issue]: "
            f"Cannot modify repository file '{rel_target}'. Current session is locked in inquiry mode. "
            f"Run 'along start <slug>' to activate the issue before writing code."
        )

    if not has_active:
        return (
            f"Mandatory Issue Anchoring Violation [gate: require-active-issue]: "
            f"Cannot modify repository file '{rel_target}' without an active in-progress issue. "
            f"Identify or create an issue in .along/ISSUES/ with 'status: in-progress' before writing code."
        )
    return None


def check_active_issue(event: HookEvent, repo_root: str, exclude_paths: Optional[List[str]] = None, **kwargs: Any) -> Optional[str]:
    """Enforce that code modifications occur under an in-progress issue bound to the session."""
    if not repo_root:
        return None
    excludes = exclude_paths or ["docs/**", "CHANGELOG.md"]
    for target in _extract_target_files(event):
        err = _check_active_issue_target(event, target, repo_root, excludes)
        if err:
            return err
    return None


def check_team_step_active(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """A role-based (along-team) blackboard allows source edits only inside an in-progress step.

    See [feat--along-team-step-enforcement].
    """
    if not repo_root or event.event_type != HookEventType.PRE_TOOL_USE:
        return None
    non_along_rels = []
    for target in _extract_target_files(event):
        rel = _repo_relative(target, repo_root)
        if rel and "/.along/" not in f"/{rel.lower()}":
            non_along_rels.append(rel)
    if not non_along_rels:
        return None
    ctx, slug = session.resolve_bound(repo_root, event_session_key(event))
    st = session.load_state(ctx, slug) if slug else None
    if not session.is_role_based(st):
        return None
    if any(s.get("status") == "in-progress" for s in st.get("steps", [])):
        return None
    nxt = next((s for s in st.get("steps", []) if s.get("status") in ("pending", "failed")), None)
    hint = (f"'along scratch update {slug} --step {nxt.get('step')} --step-status in-progress'"
            if nxt else f"'along scratch update {slug} --step <N> --step-status in-progress'")
    return (
        f"along-team Step Violation [gate: team-step-active]: '{slug}' runs the along-team step loop, "
        f"but no step is in progress, so '{non_along_rels[0]}' may not be edited. Start the step first with {hint}, "
        f"or record a single-agent fallback: 'along scratch fallback {slug} --reason \"...\"'."
    )


def check_team_reviews_before_stop(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Every passed along-team step has its reviews/step-N.md before the turn ends."""
    if not repo_root:
        return None
    ctx, slug = session.resolve_bound(repo_root, event_session_key(event))
    if not slug:
        return None
    missing = session.missing_reviews(ctx, slug)
    if not missing:
        return None
    files = ", ".join(f"reviews/step-{n}.md" for n in missing)
    return (
        f"Turn Completion Rejected [gate: team-reviews-before-stop]: along-team steps {missing} of '{slug}' "
        f"are passed without a review record ({files} in .along/.session/{slug}/). Write the Reviewer's "
        "verdict there, or set the step back to in-progress."
    )


def check_unresolved_denials(event: HookEvent, repo_root: str, options: Optional[Dict[str, Any]] = None,
                             **kwargs: Any) -> Optional[str]:
    """Hold turn completion while a tool call a gate denied in this turn is neither retried
    within the gate's rules nor acknowledged (`along gates ack`): no silent fallback.

    The turn starts at the user's last message; without one on record every open denial of
    the bound issue counts. Quiet for unbound sessions (unless `enforce_unbound: true`).
    [feat--anti-silent-fallback-gate]
    """
    if not repo_root:
        return None
    key = event_session_key(event)
    if not _enforce_unbound(options) and is_unbound(repo_root, key):
        return None
    ctx, slug = session.bound_blackboard(repo_root, key)
    if not ctx or not slug:
        return None
    turn_start = session.last_user_prompt_at(repo_root, key)
    held = [d for d in session_denials(repo_root, key)
            if d["state"] == session.DENIAL_OPEN
            and d.get("tool") != "Stop"
            and (turn_start is None or str(d["ts"]) >= turn_start)]
    if not held:
        return None
    include_slug = len({d["slug"] for d in held}) > 1
    return (
        f"Turn Completion Rejected [gate: unresolved-gate-denial]: {len(held)} tool call(s) denied by a gate "
        f"in this turn are unresolved: {session.format_denials(held, include_slug=include_slug)}. Either redo the work within the "
        "gate's rules, or tell the user plainly what was not done and why, then record it with "
        f"'along gates ack <id> --note \"...\"' (or --all). Do not report the task as complete."
    )


def check_test_before_stop(event: HookEvent, repo_root: str, options: Optional[Dict[str, Any]] = None,
                           **kwargs: Any) -> Optional[str]:
    """Ensure automated tests were run after code modifications before stopping turn.

    Quiet for sessions not bound to an issue (unless `enforce_unbound: true`).
    """
    if not repo_root:
        return None

    key = event_session_key(event)
    if not _enforce_unbound(options) and is_unbound(repo_root, key):
        return None

    bound_slug = None
    ctx_root = repo_root
    if key:
        res = session.resolve_bound(repo_root, key)
        if res:
            ctx_root, bound_slug = res

    eff_policy = verify.load_effective_policy(ctx_root, bound_slug)
    if eff_policy.tests == verify.TESTS_NONE:
        return None

    req_mode = eff_policy.hook_mode()
    req_scope = eff_policy.scope if req_mode == "scoped" else ""

    trace = load_activity_trace(repo_root, key)
    edit_time = trace.get("last_edit_time")
    doc_time = trace.get("last_doc_edit_time")
    test_time = trace.get("last_test_time")
    doc_test_time = trace.get("last_doc_test_time")
    last_mode = trace.get("last_test_mode")
    last_scope = trace.get("last_test_scope") or ""

    last_covers = True
    if last_mode and last_mode != "plain":
        last_covers = testruns.covers_run(last_mode, last_scope, req_mode, req_scope)

    # [feat--test-gate-cost-reduction] REQ-2: Doc-only edits under count_docs: true
    # are satisfied by a scoped run of Markdown-facing tests.
    count_docs = bool((options or {}).get("count_docs"))
    has_source_edits = (edit_time is not None) and (test_time is None or test_time < edit_time or not last_covers)

    if count_docs and doc_time:
        has_doc_edits = (test_time is None or doc_time > test_time) and (doc_test_time is None or doc_time > doc_test_time)
    else:
        has_doc_edits = False

    if not has_source_edits and not has_doc_edits:
        return None

    # [feat--test-gate-cost-reduction] REQ-1: if the working tree has a recorded green run,
    # the gate passes without checking timestamps (covers clean / reverted trees and runs
    # recorded by agent runs, commit, wrap, or closeout).
    tree = testruns.tree_hash(repo_root)
    if tree and testruns.green_run_for(repo_root, tree, mode=req_mode, scope=req_scope):
        return None

    if has_source_edits:
        raw = trace.get("last_raw_test_time")
        hint = ""
        if raw and raw >= edit_time:
            hint = (" A raw test runner ran after the edit, but this repository has a lifecycle "
                    "test hook, and only it counts.")
        non_covering_hint = ""
        if test_time and test_time >= edit_time and not last_covers:
            scope_desc = f" ({last_scope})" if last_scope else ""
            non_covering_hint = f" The last run was {last_mode}{scope_desc}; the approved policy needs {req_mode}."
        edited = trace.get("edited_files", [])
        if edited:
            if len(edited) <= 5:
                files_str = f" ({', '.join(edited)})"
            else:
                files_str = f" ({', '.join(edited[:5])}, +{len(edited) - 5} more)"
        else:
            files_str = ""
        return (
            f"Turn Completion Rejected [gate: test-before-stop]: Source files were modified in this session{files_str}, "
            f"but automated tests have not been executed afterward.{hint}{non_covering_hint} "
            "Run tests via 'along test' or 'python .along/scripts/test.py' before completing."
        )

    if has_doc_edits:
        raw = trace.get("last_raw_test_time")
        hint = ""
        if raw and raw >= doc_time:
            hint = (" A raw test runner ran after the edit, but this repository has a lifecycle "
                    "test hook, and only it counts.")
        doc_hint = " (or doc-scoped tests via 'along test --doc')" if (options or {}).get("doc_tests") else ""
        return (
            "Turn Completion Rejected [gate: test-before-stop]: Documentation files were modified in this session, "
            f"but automated tests have not been executed afterward.{hint} "
            f"Run tests via 'along test'{doc_hint} before completing."
        )

    return None


def check_wrap_before_stop(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Every issue completed today is listed in `issues_completed` of a session log of today.

    The local date, as `along wrap` / `along issue done` write it (`entities.today_iso`).
    See [bug--session-records-not-captured] REQ-6.
    """
    if not repo_root:
        return None

    done_dir = os.path.join(_issues_dir(repo_root), "done")
    if not os.path.isdir(done_dir):
        return None

    today = entities.today_iso()
    completed_today: List[str] = []
    try:
        for entry in os.scandir(done_dir):
            if entry.is_file() and entry.name.endswith(".md"):
                parsed, _body, _err = frontmatter.try_parse(textio.read_text(entry.path, strict=False))
                if parsed and parsed.get("status") == "done" and str(parsed.get("completed", "")).startswith(today):
                    completed_today.append(entry.name[:-3])
    except (OSError, UnicodeDecodeError, ValueError):
        pass
    if not completed_today:
        return None

    logged: set = set()
    year_dir = os.path.join(repo.state_dir(repo_root), "SESSIONS", today.split("-")[0])
    if os.path.isdir(year_dir):
        for name in os.listdir(year_dir):
            if name.startswith(today) and name.endswith(".md"):
                try:
                    fm, _body, _err = frontmatter.try_parse(textio.read_text(os.path.join(year_dir, name), strict=False))
                except (OSError, UnicodeDecodeError):
                    continue
                logged.update(str(k) for k in ((fm or {}).get("issues_completed") or []))
    missing = sorted(k for k in completed_today if k not in logged)
    if not missing:
        return None
    first = entities.parse_key(missing[0])[1]
    return (
        f"Turn Completion Rejected [gate: wrap-before-stop]: issue(s) completed today ({today}) are not in "
        f"'issues_completed' of any session log of today: {', '.join(missing)}. "
        f"Record each one with 'along wrap <slug> --no-decisions -m \"...\"' (e.g. 'along wrap {first} ...'); "
        "it also works for an issue already in done/."
    )


def check_uncommitted_wrap_before_stop(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Warn if a session completed/wrapped an issue but attributed files remain uncommitted.

    [bug--wrapped-work-left-uncommitted] REQ-4. Evaluated as an optional Stop-gate warning.
    """
    if not repo_root:
        return None
    from .. import closeout
    sid = event_session_key(event) if event else session.current_session_key()
    tokens = session.completion_tokens(repo_root, sid) if sid else []
    done_attr = closeout.done_issues_attribution(repo_root)
    changes = closeout.git_changes(repo_root)
    if not changes:
        return None
    changed_keys = {closeout.path_key(p): p for p in changes}

    # Only this session's issues are listed in full; other sessions' leftovers collapse to
    # one line. [bug--stop-hook-shadow-list-scope]
    bound = session.load_binding(repo_root, sid).get("slug") if sid and session.load_binding(repo_root, sid) else None
    own_slugs = set(tokens) | ({str(bound)} if bound else set())

    def dirty(dinfo: Dict[str, Any]) -> bool:
        dfiles = list(dinfo["files"].keys()) + dinfo["entity_files"]
        return any(closeout.path_key(p) in changed_keys for p in dfiles)

    def touched_by_this_session(dinfo: Dict[str, Any]) -> bool:
        return bool(sid) and any(sid in (meta or {}).get("sessions", []) for meta in dinfo["files"].values()
                                 if isinstance(meta, dict))

    mine: List[str] = []
    others: List[str] = []
    for tok in tokens:
        if not any(info["slug"] == tok for info in done_attr.values()):
            mine.append(tok)
    for dinfo in done_attr.values():
        if not dirty(dinfo):
            continue
        # Without a session id nothing tells sessions apart: every issue is listed.
        if not sid or dinfo["slug"] in own_slugs or touched_by_this_session(dinfo):
            mine.append(dinfo["slug"])
        else:
            others.append(dinfo["slug"])

    mine = sorted(set(mine))
    others = sorted(set(others) - set(mine))
    if not mine and not others:
        return None
    parts = []
    if mine:
        first = mine[0]
        parts.append(
            f"Session wrapped issue(s) but attributed files remain uncommitted: {', '.join(mine)}. "
            f"Commit them with 'along commit -i {first} --paths ...' or close out with 'along session close {first}'.")
    if others:
        parts.append(f"{len(others)} other session issue(s) have uncommitted attributed files ('along session list').")
    return " ".join(parts)


def check_projection_sync_before_stop(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Keep every context's ISSUES.md equal to the board compiled from its issue files.

    Recompiling is mechanical, so the hook does it itself instead of rejecting the turn: a
    rejection could demand a write that another gate (or plan mode) forbids at that moment.
    Staleness is judged by content, not mtimes, so a checkout or `touch` does not count.
    Never blocks. [feat--gate-friction-and-bypass-accountability] REQ-2
    """
    if not repo_root:
        return None
    try:
        contexts = [os.path.abspath(repo_root)]
        contexts += [c for c in repo.find_agent_contexts(repo_root) if c not in contexts]
    except OSError:
        return None
    synced = []
    for ctx in contexts:
        try:
            if _resync_issues_board(ctx):
                synced.append(repo.safe_relpath(os.path.join(repo.state_dir(ctx), "ISSUES.md"), repo_root))
        except (OSError, UnicodeDecodeError, ValueError, frontmatter.FrontmatterError):
            # A projection refresh never blocks the stop; `along issue sync` reports the cause.
            continue
    if synced:
        print("[ALONG HOOK] Auto-synced stale projection(s): " + ", ".join(
            p.replace(os.sep, "/") for p in synced), file=sys.stderr)
    return None


def _resync_issues_board(ctx: str) -> bool:
    """Rewrite ctx's ISSUES.md when it differs from the compiled board; True if rewritten."""
    if not os.path.isdir(_issues_dir(ctx)):
        return False
    board = os.path.join(repo.state_dir(ctx), "ISSUES.md")
    compiled = entities.compile_issues_board(ctx)
    current = textio.read_text(board) if os.path.isfile(board) else None
    if current is not None and current.replace("\r\n", "\n").strip() == compiled.replace("\r\n", "\n").strip():
        return False
    entities.sync_issues_board(ctx)
    return True


_ENTITY_DIRS = ("ISSUES/", "MILESTONES/", "DECISIONS/", "SESSIONS/")


def _entity_files_changed(repo_root: str) -> bool:
    """True when git reports a changed entity file under the state dir (or git cannot say)."""
    real_root = os.path.realpath(repo_root)
    sdir = repo.state_dir(real_root)
    rel = repo.canonical_relpath(sdir, real_root)
    result = proc.run_capture(["git", "status", "--porcelain", "-uall", "--", rel], cwd=real_root,
                              check=False)
    if not result.ok:
        return True
    prefix = rel.rstrip("/") + "/"
    for line in result.stdout.splitlines():
        path = line[3:].split(" -> ")[-1].strip().strip('"')
        if path.startswith(prefix) and path[len(prefix):].startswith(_ENTITY_DIRS):
            return True
    return False


def check_entity_reference_integrity(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Entity files changed: no new dangling references or enum violations.

    Only problems absent at `HEAD` block; pre-existing ones belong to `along doctor
    --entities`, not to the agent that happens to touch an entity file.
    [bug--entity-gate-blocks-preexisting-problems]
    """
    if not repo_root or not os.path.isdir(repo.state_dir(repo_root)):
        return None
    if not _entity_files_changed(repo_root):
        return None
    from .. import gates
    problems, _old = gates.split_entity_integrity_errors(repo_root)
    if not problems:
        return None
    shown = "; ".join(problems[:5]) + (f"; ... {len(problems) - 5} more" if len(problems) > 5 else "")
    return (
        "Turn Completion Rejected [gate: entity-reference-integrity]: "
        f"{len(problems)} new entity graph problem(s) (absent at HEAD): {shown}. "
        "Fix them (see `along doctor --entities`); rename or retire referenced entities with "
        "`along issue rename` / `along issue supersede` instead of deleting them."
    )


def subproject_context(repo_root: str, rel_target: str) -> Optional[str]:
    """Directory of the nearest Along context below `repo_root` that owns `rel_target`, or None.

    A `.along/` holding only hook output is not a context, and the directory a declared root
    keeps its state in belongs to the declaring context, not to a subproject of its own.
    """
    abs_target = os.path.normpath(os.path.join(repo_root, rel_target))
    found = repo.find_context(os.path.dirname(abs_target))
    if not found:
        return None
    ctx, sdir = found
    if repo._same_path(ctx, repo_root):
        return None
    if repo._same_path(sdir, repo.state_dir(repo_root)):
        return None
    return ctx if repo.is_within(ctx, repo_root) else None


def _issue_frontmatter(context_root: str, slug: str, include_done: bool = False) -> Optional[Dict[str, Any]]:
    issues_dir = _issues_dir(context_root)
    dirs = [issues_dir] + ([os.path.join(issues_dir, "done")] if include_done else [])
    for d in dirs:
        for prefix in ISSUE_FILE_PREFIXES:
            path = os.path.join(d, f"{prefix}{slug}.md")
            if os.path.isfile(path):
                try:
                    mapping, _b, _e = frontmatter.try_parse(textio.read_text(path, strict=False))
                except (OSError, UnicodeDecodeError, ValueError):
                    return None
                return mapping or None
    return None


def _ref_slug(ref: Any) -> str:
    """Bare slug of an entity reference (`[root:task--x]` -> 'x')."""
    clean = str(ref).strip().strip("[]")
    if ":" in clean:
        clean = clean.split(":", 1)[1]
    return entities.parse_key(clean)[1]


def _parent_chain_slugs(context_root: str, fm: Optional[Dict[str, Any]], limit: int = 16) -> List[str]:
    """Slugs of the `parent` chain of an issue in `context_root`, nearest first.

    Each parent resolves in the nearest context of the chain from `context_root` upward
    (ISSUES/ and ISSUES/done/); a parent with the issue's own slug resolves above its context
    [bug--cross-context-parent-dangling]. Any depth, cycles stop the walk.
    """
    contexts = [owner for owner, _sdir in repo.context_chain(context_root)] or [context_root]
    chain: List[str] = []
    cur_owner, cur_slug = context_root, str((fm or {}).get("slug") or "")
    while fm and len(chain) < limit:
        parent = fm.get("parent")
        if not parent or not str(parent).strip():
            break
        pslug = _ref_slug(parent)
        if pslug in chain:
            break
        chain.append(pslug)
        nxt = None
        for owner in contexts:
            if pslug == cur_slug and repo._same_path(owner, cur_owner):
                continue
            if repo.is_within(cur_owner, owner) or repo._same_path(owner, cur_owner):
                found = _issue_frontmatter(owner, pslug, include_done=True)
                if found:
                    nxt, cur_owner, cur_slug = found, owner, pslug
                    break
        fm = nxt
    return chain


def _children_in_context(repo_root: str, fm: Optional[Dict[str, Any]], context_root: str) -> List[str]:
    """Slugs of `fm`'s `children:` entries whose qualifier resolves to `context_root`."""
    out = []
    for c in (fm or {}).get("children") or []:
        q, k = entities._ref_key(c)
        if q and q != "root":
            matches = False
            target_path = os.path.normpath(os.path.join(repo_root, q))
            if repo._same_path(target_path, context_root):
                matches = True
            elif q == os.path.basename(context_root):
                matches = True
            elif repo.canonical_relpath(context_root, repo_root).endswith("/" + q.strip("/")):
                matches = True
            elif repo.canonical_relpath(context_root, repo_root) == q.strip("/"):
                matches = True
            if matches:
                out.append(entities.parse_key(k)[1])
        elif not q or q == "root":
            if repo._same_path(repo_root, context_root):
                out.append(entities.parse_key(k)[1])
    return out


def _subproject_issue_ok(context_root: str, repo_root: str, key: Optional[str]) -> bool:
    """The session works on an issue of `context_root`, holds an in-progress scope issue
    there, or works on an umbrella issue whose child (at any depth, ISSUES/ or done/) lives
    there."""
    slug, _how = session.resolve_active_session(context_root, key)
    if slug:
        fm = _issue_frontmatter(context_root, slug)
        if fm and fm.get("status") == "in-progress":
            return True
    ctx_norm = os.path.normcase(os.path.realpath(context_root))
    for scope_ctx, _scope_slug in session.scope_issue_contexts(repo_root, key):
        if os.path.normcase(os.path.realpath(scope_ctx)) == ctx_norm:
            return True
    bctx, bslug = session.resolve_bound(repo_root, key)
    bound_fm = _issue_frontmatter(bctx, bslug) if bslug else None
    if not bound_fm:
        return False
    for cslug in _children_in_context(bctx, bound_fm, context_root):
        if _issue_frontmatter(context_root, cslug, include_done=True):
            return True
    if not repo._same_path(bctx, repo_root):
        for cslug in _children_in_context(repo_root, bound_fm, context_root):
            if _issue_frontmatter(context_root, cslug, include_done=True):
                return True
    issues_dir = _issues_dir(context_root)
    for d in (issues_dir, os.path.join(issues_dir, "done")):
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".md"):
                continue
            try:
                child, _b, _e = frontmatter.try_parse(textio.read_text(os.path.join(d, name), strict=False))
            except (OSError, UnicodeDecodeError, ValueError):
                continue
            if child and bslug in _parent_chain_slugs(context_root, child):
                return True
    return False


def _bound_subproject_owns_root_entity(repo_root: str, rel_path: str, key: Optional[str]) -> Optional[str]:
    """Subproject path when the session is bound to a subproject issue and `rel_path` (an
    entity of the root `.along/`) is not on that issue's parent chain; else None.

    Files inside .along/ISSUES/<key>/ count as entity <key> [bug--subproject-boundary-issue-folder-files].
    Decided from the target file and the binding, never from the shell cwd.
    [bug--subproject-boundary-cwd-context]
    """
    ctx, slug = session.resolve_bound(repo_root, key)
    if not slug or repo._same_path(ctx, repo_root) or not repo.is_within(ctx, repo_root):
        return None
    if not repo.is_along_state_dir(os.path.join(ctx, repo.STATE_DIR)):
        return None
    parts = rel_path.split("/")
    in_done = len(parts) >= 3 and parts[1] == "ISSUES" and parts[2] == "done"
    # A file inside .along/ISSUES/<key>/ or .along/ISSUES/done/<key>/ belongs to <key>.
    if parts[1:2] == ["ISSUES"] and len(parts) >= (5 if in_done else 4):
        stem = parts[3] if in_done else parts[2]
    else:
        stem = os.path.basename(rel_path)
    stem = stem[:-3] if stem.endswith(".md") else stem
    bound_fm = _issue_frontmatter(ctx, str(slug), include_done=True)
    if entities.parse_key(stem)[1] in _parent_chain_slugs(ctx, bound_fm):
        return None
    target_slug = entities.parse_key(stem)[1]
    target_fm = _issue_frontmatter(repo_root, target_slug, include_done=True)
    if str(slug) in _children_in_context(repo_root, target_fm, ctx):
        return None
    return repo.canonical_relpath(ctx, repo_root)


def _check_subproject_boundary_target(event: HookEvent, target: str, repo_root: str) -> Optional[str]:
    rel = _repo_relative(target, repo_root)
    if rel and not rel.lower().startswith(".along/"):
        ctx = subproject_context(repo_root, rel)
        if ctx:
            sub_rel = repo.canonical_relpath(os.path.join(repo_root, rel), ctx)
            if not sub_rel.lower().startswith(".along/") and \
                    not _subproject_issue_ok(ctx, repo_root, event_session_key(event)):
                sub = repo.canonical_relpath(ctx, repo_root)
                return (
                    f"Subproject Boundary Violation [gate: subproject-boundary]: '{rel}' belongs to subproject "
                    f"'{sub}', which has its own .along/. Work on it under an issue of '{sub}/.along/' "
                    f"('along start <slug>' from '{sub}'), give a child issue there "
                    f"'parent: <root issue key>' of the umbrella issue this session is bound to, "
                    f"list it in the root umbrella issue ('children: [<sub>:<child key>]'), "
                    f"or add an in-progress issue of '{sub}' to this session's scope "
                    f"('along session scope add {sub}:<key>')."
                )

    rel_path = rel
    if rel_path is None:
        return None

    # A root entity written while the session works on a subproject issue: allowed for that
    # issue's parent chain (the umbrella), else it belongs in the subproject's .along/.
    # Decided from the target path and the binding, not the shell cwd
    # [bug--subproject-boundary-cwd-context].
    if rel_path.lower().startswith(".along/") and not rel_path.lower().startswith(".along/.session/"):
        subpath = _bound_subproject_owns_root_entity(repo_root, rel_path, event_session_key(event))
        if subpath:
            return (
                f"Subproject Boundary Violation [gate: subproject-boundary]: "
                f"Cannot write root '{rel_path}' while this session works on an issue of subproject "
                f"'{subpath}'. Entities of that work belong in '{subpath}/.along/'; root entities "
                f"on the bound issue's parent chain (its umbrella) are allowed, "
                f"or list it in the root umbrella issue ('children: [<sub>:<child key>]')."
            )
    return None


def check_subproject_boundary(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Enforce subproject localization [gate: subproject-boundary].

    1. A source edit inside a subproject that has its own `.along/` needs an issue of that
       subproject bound to the session, or a root umbrella issue with a child there
       (`parent: <root key>`). Decided from the edited path, not the process cwd.
       See [feat--subproject-boundary-by-active-issue].
    2. Entities are not written to the root `.along/` while working inside a subproject.
    """
    if not repo_root:
        return None
    for target in _extract_target_files(event):
        err = _check_subproject_boundary_target(event, target, repo_root)
        if err:
            return err
    return None


def check_workspace_containment(event: HookEvent, repo_root: str, options: Optional[Dict[str, Any]] = None,
                                **kwargs: Any) -> Optional[Any]:
    """Keep file, search and shell-cwd paths inside the workspace scope [gate: workspace-containment].

    Writes outside scope are denied; reads outside scope ask interactively and are denied in
    autonomous runs. Policy details: alongkit.hooks.containment.
    """
    if not repo_root:
        return None
    from . import containment
    policy = containment.build_policy(
        repo_root,
        options,
        conversation_id=event.conversation_id,
        session_key=event_session_key(event),
        workspace_roots=event.workspace_roots,
        runtime=event.runtime,
    )
    base = event.workspace_root or repo_root
    bad = containment.violations(event, policy, base=base)
    if not bad:
        return None
    access, path = bad[0]
    what = {"write": "Write", "read": "Read", "cwd": "Shell working directory", "shell-read": "Shell read"}[access]
    hint = ("declare it in read_roots (alias allowed_roots) via ~/.along/config.yaml, "
            ".along/rules/gates.yaml, issue frontmatter, or 'along start <slug> --read-root <path>'")
    if access == "write":
        hint = ("writes are limited to the workspace (and its write_scope), configured external "
                "write_roots (~/.along/config.yaml repos.<exact_path>.containment.write_roots or "
                "harness workspace), the temp dir and runtime artifact dirs")
    reason = (f"Workspace containment violation [gate: workspace-containment]: {what} outside the "
              f"allowed scope: '{path}'. To allow it, {hint}.")
    if policy.is_secret(path):
        reason = (f"Workspace containment violation [gate: workspace-containment]: '{path}' is a "
                  f"credential store and is never accessible to agents.")
    elif policy.is_package_cache(path):
        reason = (f"Workspace containment violation [gate: workspace-containment]: '{path}' is a "
                  f"third-party package cache or runtime shim; agents do not read it. "
                  f"Ask the tool instead: '<cli> --version', 'along doctor runtimes', "
                  f"'npm view <pkg> version', 'pnpm list -g --depth 0', or the package docs.")
    if (access == "write" or policy.is_secret(path) or policy.is_package_cache(path)
            or containment.is_autonomous(event, policy)):
        return GateResult(decision=GateDecision.DENY, reason=reason, exit_code=2)
    return GateResult(decision=GateDecision.ASK, reason=reason, exit_code=2)


def _is_reparse_or_link(path: str) -> bool:
    """Check if path is a symlink or Windows directory junction."""
    if os.path.islink(path):
        return True
    try:
        attributes = os.lstat(path).st_file_attributes
    except (AttributeError, OSError):
        return False
    return bool(attributes & 0x400)


def _find_enclosing_git_root(path: str) -> Optional[str]:
    """Find the nearest directory enclosing `path` that contains a .git file or directory."""
    cur = os.path.abspath(path)
    if os.path.isfile(cur) or not os.path.exists(cur):
        cur = os.path.dirname(cur)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def _is_recovery_command(cmd: str) -> bool:
    """Check if command is an Along governance, recovery, or diagnostic command."""
    if not cmd or not cmd.strip():
        return False
    segments = shellparse.split_segments(cmd)
    if not segments:
        return False
    for seg in segments:
        words = shellparse.words(seg)
        if not words:
            continue
        idx = 0
        w0 = os.path.basename(words[0]).lower()
        if w0 in ("python", "python3", "python.exe", "py", "py.exe"):
            idx += 1
            while idx < len(words) and words[idx].startswith("-") and not words[idx].endswith(".py"):
                idx += 1
            if idx < len(words) and words[idx].endswith(".py"):
                script = os.path.basename(words[idx]).lower()
                if script in ("along_exec.py", "along.py", "test.py", "build.py", "dev.py"):
                    idx += 1
        elif w0 in ("along", "along.exe", "along.bat", "along.ps1", "along.cmd"):
            idx += 1

        subwords = [w.lower() for w in words[idx:]]
        if not subwords:
            continue

        if subwords[0] in ("doctor", "status", "help", "--help", "-h", "--version", "-v"):
            return True
        if subwords[0] == "gates" and len(subwords) > 1 and subwords[1] in ("ack", "stats", "denials", "check"):
            return True
        if subwords[0] == "plan" and len(subwords) > 1 and subwords[1] in ("status", "approve"):
            return True
        if subwords[0] == "worktree" and len(subwords) > 1 and subwords[1] in ("status", "list", "is_supported", "is-supported", "gc"):
            return True
        if subwords[0] in ("sanitize", "session", "issue", "wrap"):
            return True

    return False


def _effective_command_dir(cmd: str, initial_cwd: str) -> Tuple[str, bool]:
    """Parse shell command for leading directory changes and check if pure navigation."""
    if not cmd or not cmd.strip():
        return initial_cwd, True

    segments = shellparse.split_segments(cmd)
    if segments is None:
        return initial_cwd, False

    cur_dir = os.path.abspath(initial_cwd)
    all_nav = True

    for seg in segments:
        words = shellparse.words(seg)
        if not words:
            continue
        w0 = words[0].lower()
        if w0 in ("cd", "chdir", "pushd", "set-location", "sl"):
            target_arg = None
            for arg in words[1:]:
                if arg.startswith("/") or arg.startswith("-"):
                    continue
                target_arg = arg
                break
            if target_arg:
                cur_dir = os.path.normpath(os.path.join(cur_dir, target_arg))
        elif w0 in ("popd", "pwd", "dir", "ls", "get-location", "gl", "echo"):
            pass
        else:
            all_nav = False

    return cur_dir, all_nav


def _is_workspace_root(directory: str) -> bool:
    """Check if `directory` is a monorepo workspace root."""
    if os.path.isfile(os.path.join(directory, "pnpm-workspace.yaml")):
        return True
    if os.path.isfile(os.path.join(directory, "lerna.json")):
        return True
    pkg_json = os.path.join(directory, "package.json")
    if os.path.isfile(pkg_json):
        try:
            data = json.loads(textio.read_text(pkg_json))
            if "workspaces" in data:
                return True
        except (OSError, json.JSONDecodeError):
            pass
    return False


def _has_workspace_node_modules(worktree_dir: str, primary_repo: Optional[str] = None) -> bool:
    """Check if node_modules exists in worktree or in an ancestor workspace root."""
    wt_abs = os.path.abspath(worktree_dir)
    wt_nm = os.path.join(wt_abs, "node_modules")
    if os.path.exists(wt_nm) or _is_reparse_or_link(wt_nm):
        return True

    if not primary_repo:
        return False

    # Check ancestors of primary_repo for an enclosing workspace root
    cur = os.path.dirname(os.path.abspath(primary_repo))
    while True:
        if _is_workspace_root(cur):
            nm = os.path.join(cur, "node_modules")
            if os.path.isdir(nm) or _is_reparse_or_link(nm):
                return True
        parent = os.path.dirname(cur)
        if parent == cur:
            break
        cur = parent

    return False


def _check_worktree_dir_readiness(check_dir: str, repo_root: str) -> Optional[str]:
    meta = worktree.inspect_git_dir(check_dir)
    primary_repo = meta.get("primary_repo") or repo_root
    gitdir = meta.get("gitdir") or "unknown"

    if primary_repo and os.path.abspath(primary_repo) != os.path.abspath(check_dir):
        for dep in ("node_modules", ".venv"):
            root_dep = os.path.join(primary_repo, dep)
            if not os.path.isdir(root_dep):
                continue

            satisfied = False
            if dep == "node_modules":
                wt_dep = os.path.join(check_dir, dep)
                if os.path.exists(wt_dep) or _is_reparse_or_link(wt_dep):
                    satisfied = True
                elif _has_workspace_node_modules(check_dir, primary_repo):
                    satisfied = True
            elif dep == ".venv":
                wt_venv = os.path.join(check_dir, ".venv")
                env_venv = os.environ.get("VIRTUAL_ENV")
                satisfied = (
                    os.path.exists(wt_venv)
                    or _is_reparse_or_link(wt_venv)
                    or (bool(env_venv) and os.path.isdir(env_venv))
                )

            if not satisfied:
                wt_dep_path = os.path.join(check_dir, dep)
                linking_hint = (
                    f"Link dependencies before modifying files (e.g. 'cmd.exe /c mklink /J "
                    f"\"{wt_dep_path}\" \"{root_dep}\"' on Windows, "
                    f"or 'ln -s \"{root_dep}\" \"{wt_dep_path}\"' on POSIX)."
                )
                return (
                    f"Worktree Environment Readiness Violation [gate: worktree-env-readiness]: "
                    f"Detected Git worktree at '{check_dir}' (gitdir: '{gitdir}', primary repo: '{primary_repo}'). "
                    f"Primary repository contains '{dep}', but it is not linked or present in the worktree. "
                    f"{linking_hint}"
                )

    manifest_file = os.path.join(check_dir, ".along-worktree.json")
    if os.path.isfile(manifest_file):
        try:
            data = json.loads(textio.read_text(manifest_file))
            for rel_dir in data.get("linked_dirs", []):
                full_path = os.path.join(check_dir, rel_dir)
                if not (os.path.exists(full_path) or _is_reparse_or_link(full_path)):
                    return (
                        f"Worktree Environment Readiness Violation [gate: worktree-env-readiness]: "
                        f"Detected Git worktree at '{check_dir}' (gitdir: '{gitdir}'). "
                        f"Required linked directory '{rel_dir}' declared in .along-worktree.json is missing or broken."
                    )
        except (OSError, json.JSONDecodeError):
            pass

    return None


def check_worktree_env_readiness(event: HookEvent, repo_root: str, **kwargs: Any) -> Optional[str]:
    """Verify that if operating inside a Git worktree, environment dependencies are linked."""
    targets = _extract_target_files(event)
    cwd = os.getcwd()
    check_dirs: List[str] = []
    seen_dirs = set()

    if targets:
        for target in targets:
            target_abs = target if os.path.isabs(target) else os.path.normpath(os.path.join(cwd, target))
            enclosing = _find_enclosing_git_root(target_abs)
            if enclosing and worktree.is_worktree(enclosing):
                norm = os.path.normcase(os.path.abspath(enclosing))
                if norm not in seen_dirs:
                    seen_dirs.add(norm)
                    check_dirs.append(enclosing)
        if not check_dirs:
            return None
    else:
        cmd = _extract_command(event)
        if cmd:
            if _is_recovery_command(cmd):
                return None
            eff_dir, is_nav = _effective_command_dir(cmd, cwd)
            if is_nav:
                return None
            enclosing = _find_enclosing_git_root(eff_dir)
            if not enclosing or not worktree.is_worktree(enclosing):
                return None
            check_dirs.append(enclosing)

    if not check_dirs:
        enclosing = _find_enclosing_git_root(cwd)
        if enclosing and worktree.is_worktree(enclosing):
            check_dirs.append(enclosing)

    for check_dir in check_dirs:
        err = _check_worktree_dir_readiness(check_dir, repo_root)
        if err:
            return err

    return None


# ---------------------------------------------------------------------------
# Bounded Prompt Footprint and Attention Leak Gate (feat--bounded-prompt-footprint-gate)
# ---------------------------------------------------------------------------

def record_prompt_activity(
    repo_root: str,
    report: Dict[str, Any],
    key: Optional[str] = None,
) -> None:
    """Record prompt footprint metrics in activity trace."""
    data = load_activity_trace(repo_root, key)
    now_iso = datetime.now(timezone.utc).isoformat()
    pb = data.get("prompt_budget")
    if not isinstance(pb, dict):
        pb = {
            "last_checked_at": None,
            "last_prompt_bytes": 0,
            "last_prompt_tokens": 0,
            "total_checks": 0,
            "violations": 0,
            "warnings": 0,
            "leaks_detected": [],
        }
    pb["last_checked_at"] = now_iso
    pb["last_prompt_bytes"] = report.get("bytes", 0)
    pb["last_prompt_tokens"] = report.get("tokens", 0)
    pb["total_checks"] = pb.get("total_checks", 0) + 1
    if report.get("status") == "FAIL":
        pb["violations"] = pb.get("violations", 0) + 1
    elif report.get("status") == "WARN":
        pb["warnings"] = pb.get("warnings", 0) + 1
    pb["leaks_detected"] = [l.get("type") for l in report.get("leaks", [])]
    data["prompt_budget"] = pb
    save_activity_trace(repo_root, data, key)


def _extract_subagent_payload(event: HookEvent) -> str:
    """Extract synthesized subagent prompt text from hook event arguments."""
    args = event.tool_args or {}
    tool = (event.tool_name or "").lower()

    # 1. Antigravity invoke_subagent with Subagents list
    subagents = args.get("Subagents") or args.get("subagents")
    if isinstance(subagents, list):
        prompts: List[str] = []
        for s in subagents:
            if isinstance(s, dict):
                p = s.get("Prompt") or s.get("prompt") or s.get("instructions") or s.get("description") or ""
                if p:
                    prompts.append(str(p))
            elif isinstance(s, str):
                prompts.append(s)
        if prompts:
            return "\n\n".join(prompts)

    # 2. Direct string prompt keys
    for k in (
        "Prompt", "prompt", "instructions", "instruction", "description",
        "task", "Task", "message", "Message", "content", "Input", "input",
    ):
        val = args.get(k)
        if isinstance(val, str) and val.strip():
            return val

    # 3. Fallback: concatenate large string values
    parts: List[str] = []
    for k, v in args.items():
        if isinstance(v, str) and len(v) > 50 and not k.startswith("_"):
            parts.append(v)
    return "\n\n".join(parts)


def check_bounded_prompt_footprint(
    event: HookEvent,
    repo_root: str,
    options: Optional[Dict[str, Any]] = None,
    **kwargs: Any,
) -> Optional[GateResult]:
    """Inspect subagent prompt payload against bounded footprint and attention leaks.

    Enforces:
    - Hard limit: 32 KB (~8,000 tokens) ceiling (denies execution unless override flag is set).
    - Soft limit: 16 KB (~4,000 tokens) warning threshold.
    - Attention leaks: unparsed logs (> 50 lines), repeated reviews, raw code dumps (> 50 lines).
    [gate: bounded-prompt-gate]
    """
    payload = _extract_subagent_payload(event)
    if not payload:
        return None

    args = event.tool_args or {}
    allow_oversized = bool(
        args.get("allow_oversized_prompt")
        or args.get("override_prompt_budget")
    )

    limits: Dict[str, int] = {}
    if options:
        if "hard_limit_bytes" in options:
            try:
                limits["hard_limit_bytes"] = int(options["hard_limit_bytes"])
            except (ValueError, TypeError):
                pass
        if "soft_limit_bytes" in options:
            try:
                limits["soft_limit_bytes"] = int(options["soft_limit_bytes"])
            except (ValueError, TypeError):
                pass

    from .. import budget

    report = budget.check_prompt(payload, limits=limits or None, allow_oversized=allow_oversized)

    # Record trace in diagnostics
    try:
        record_prompt_activity(repo_root, report, key=event_session_key(event))
    except (OSError, ValueError, json.JSONDecodeError):
        pass

    if report["status"] == "FAIL":
        leak_notes = ""
        if report["leaks"]:
            leak_notes = " Leaks detected: " + "; ".join(l["description"] for l in report["leaks"])
        reason = (
            f"Subagent prompt payload rejected by [gate: bounded-prompt-gate]: "
            f"Prompt footprint ({report['bytes']:,} bytes, ~{report['tokens']:,} tokens) "
            f"exceeds hard limit ({report['hard_limit_bytes']:,} bytes).{leak_notes} "
            f"Distill context to maintain O(1) step footprint or set allow_oversized_prompt: true."
        )
        record_gate_denial(event, repo_root, "bounded_prompt_gate", reason)
        return GateResult(
            decision=GateDecision.DENY,
            reason=reason,
            gate_name="bounded_prompt_gate",
            exit_code=2,
        )

    elif report["status"] == "WARN":
        leak_notes = ""
        if report["leaks"]:
            leak_notes = " Leaks: " + "; ".join(l["description"] for l in report["leaks"])
        reason = (
            f"Advisory [gate: bounded-prompt-gate]: Prompt footprint ({report['bytes']:,} bytes, "
            f"~{report['tokens']:,} tokens) is approaching hard limit ({report['hard_limit_bytes']:,} bytes).{leak_notes}"
        )
        return GateResult(
            decision=GateDecision.ALLOW,
            reason=reason,
            gate_name="bounded_prompt_gate",
        )

    return None


