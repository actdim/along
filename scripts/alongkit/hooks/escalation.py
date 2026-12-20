#!/usr/bin/env python3
"""
alongkit.hooks.escalation - Escalation routing and classification for autonomous execution.

Under the autonomous profile, interactive confirmation is disabled. Operations requiring human
or remote operator approval are routed through the escalation pipeline:
- Push to default branch ('main', 'master')
- Tag or release commands
- Package publication
- Deployment commands
- Dangerous filesystem deletions or history rewrites

Escalations are dispatched to an escalation handler (e.g. Telegram Live Status Card). If no handler
is configured or if escalation times out, the operation is denied deterministically and recorded
in the session run record.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along doctor   (or: python scripts/along_exec.py doctor)"
    )

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import time
import uuid
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .. import proc, repo, session, textio
from ..telemetry.redactor import Redactor
from . import deletion, shellparse
from .adapters.normalize import SHELL_TOOLS
from .models import GateDecision, GateResult, HookEvent

DEFAULT_ESCALATION_TIMEOUT: float = 120.0
ESCALATION_POLL_INTERVAL: float = 0.25
ESCALATION_RECORD_SCHEMA: int = 1
ESCALATION_DECISIONS: Tuple[str, ...] = ("approve", "reject")
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_RE_ESC_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ESC_REDACTOR = Redactor()

OP_PUSH_DEFAULT = "push_to_default_branch"
OP_TAG_RELEASE = "tag_or_release"
OP_PACKAGE_PUBLISH = "package_publish"
OP_DEPLOY = "deploy"
OP_DANGEROUS_DELETION = "dangerous_deletion"

DEFAULT_BRANCHES: Tuple[str, ...] = ("main", "master")

ALL_ESCALATION_OPERATIONS: Tuple[str, ...] = (
    OP_PUSH_DEFAULT,
    OP_TAG_RELEASE,
    OP_PACKAGE_PUBLISH,
    OP_DEPLOY,
    OP_DANGEROUS_DELETION,
)

EscalationHandler = Callable[[HookEvent, str, str, str], Optional[GateResult]]

_GLOBAL_ESCALATION_HANDLER: Optional[EscalationHandler] = None


def set_escalation_handler(handler: Optional[EscalationHandler]) -> None:
    """Register a custom escalation handler (for Telegram approval, daemon runner, or tests)."""
    global _GLOBAL_ESCALATION_HANDLER
    _GLOBAL_ESCALATION_HANDLER = handler


def get_escalation_handler() -> Optional[EscalationHandler]:
    """Retrieve the currently registered escalation handler."""
    return _GLOBAL_ESCALATION_HANDLER


def reset_escalation_handler() -> None:
    """Reset escalation handler to default None."""
    global _GLOBAL_ESCALATION_HANDLER
    _GLOBAL_ESCALATION_HANDLER = None


def _is_git_push_default_branch(words: List[str], cwd: str, repo_root: str) -> Optional[str]:
    """Detect if git push targets main or master."""
    if not words:
        return None
    cmd = os.path.basename(words[0]).lower()
    if cmd in ("git", "git.exe"):
        sub = deletion._strip_git_globals(words)
        if sub and sub[0] == "push":
            args = sub[1:]
            # Look for explicit branch target
            for arg in args:
                if arg.startswith("-"):
                    continue
                clean = arg.lstrip("+")
                for b in DEFAULT_BRANCHES:
                    if clean == b or clean.endswith(f":{b}") or clean.endswith(f"/{b}"):
                        return f"git push to default branch '{b}'"
            # If no refspec specified, check current branch in cwd/repo_root
            check_dir = cwd if os.path.isdir(cwd) else repo_root
            res = proc.run_capture(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=check_dir, check=False)
            if res.ok and res.stdout.strip() in DEFAULT_BRANCHES:
                branch = res.stdout.strip()
                return f"git push on current default branch '{branch}'"
    return None


def _is_tag_or_release(words: List[str]) -> Optional[str]:
    """Detect git tag or release commands [REQ-6]."""
    if not words:
        return None
    cmd = os.path.basename(words[0]).lower()
    args = words[1:]
    if cmd in ("git", "git.exe"):
        sub = deletion._strip_git_globals(words)
        if sub and sub[0] == "tag":
            tag_args = sub[1:]
            if not tag_args:
                return None
            if any(a in ("-d", "--delete") for a in tag_args):
                return "git tag operation"
            if any(a in ("-a", "-s", "-u", "-f", "-m", "--message") for a in tag_args):
                return "git tag operation"
            # Inspection / listing flags: not an escalation
            list_flags = {"-l", "--list", "-v", "--verify", "--contains", "--no-contains", "--points-at", "--sort"}
            if any(a in list_flags or a.startswith("-n") for a in tag_args):
                return None
            # Positional tag argument without listing flags is tag creation
            if any(not a.startswith("-") for a in tag_args):
                return "git tag operation"
            return None
        if sub and sub[0] == "push":
            push_args = sub[1:]
            for a in push_args:
                if a in ("--tags", "--follow-tags"):
                    return "git push tag release operation"
                clean_ref = a.lstrip("+")
                if clean_ref.startswith("refs/tags/") or re.match(r"^v\d+(?:\.\d+)*", clean_ref):
                    return "git push tag release operation"

    if cmd in ("gh", "gh.exe") and len(args) >= 2 and args[0] == "release":
        if args[1] in ("create", "edit", "upload", "delete"):
            return f"gh release {args[1]} operation"

    if cmd == "along":
        sub_words = [w for w in args if not w.startswith("-")]
        if sub_words and sub_words[0] in ("bump", "version-bump", "release"):
            return f"along {sub_words[0]} release operation"
    elif cmd in ("python", "python.exe", "py") and args:
        script_idx = -1
        script_name = ""
        for i, a in enumerate(args):
            base = os.path.basename(a).lower()
            if base in ("along_exec.py", "along_version_bump.py", "along"):
                script_idx = i
                script_name = base
                break
        if script_idx != -1:
            if script_name == "along_version_bump.py":
                return "along version-bump release operation"
            sub_words = [w for w in args[script_idx + 1:] if not w.startswith("-")]
            if sub_words and sub_words[0] in ("bump", "version-bump", "release"):
                return f"along {sub_words[0]} release operation"

    if cmd in ("npm", "pnpm", "yarn") and args and args[0] == "version":
        return f"{cmd} version release operation"
    if cmd == "cargo" and args and args[0] == "release":
        return "cargo release operation"
    return None


def _is_package_publish(words: List[str]) -> Optional[str]:
    """Detect package publishing commands."""
    if not words:
        return None
    cmd = os.path.basename(words[0]).lower()
    args = words[1:]
    if cmd in ("npm", "pnpm", "yarn") and args and args[0] == "publish":
        return f"{cmd} publish operation"
    if cmd == "twine" and args and args[0] == "upload":
        return "twine upload package publication"
    if cmd in ("flit", "poetry") and args and args[0] == "publish":
        return f"{cmd} publish operation"
    if cmd == "cargo" and args and args[0] == "publish":
        return "cargo publish operation"
    if cmd == "dotnet" and len(args) >= 2 and args[0] == "nuget" and args[1] == "push":
        return "dotnet nuget push package publication"
    return None


def _is_deploy(words: List[str]) -> Optional[str]:
    """Detect infrastructure deployment commands."""
    if not words:
        return None
    cmd = os.path.basename(words[0]).lower()
    args = words[1:]
    if cmd == "kubectl" and args and args[0] in ("apply", "delete", "replace", "patch", "rollout"):
        return f"kubectl {args[0]} deployment"
    if cmd == "helm" and args and args[0] in ("install", "upgrade", "rollback", "uninstall"):
        return f"helm {args[0]} deployment"
    if cmd == "terraform" and args and args[0] in ("apply", "destroy"):
        return f"terraform {args[0]} deployment"
    if cmd == "docker" and len(args) >= 2 and args[0] == "compose" and args[1] in ("up", "down"):
        return f"docker compose {args[1]} deployment"
    if cmd == "docker" and len(args) >= 2 and args[0] == "stack" and args[1] in ("deploy", "rm"):
        return f"docker stack {args[1]} deployment"
    if cmd in ("aws", "gcloud", "flyctl") and args and "deploy" in args:
        return f"{cmd} deploy deployment"
    if cmd == "deploy":
        return "direct deploy invocation"
    return None


def classify_escalation(
    event: HookEvent,
    repo_root: Optional[str] = None,
) -> Optional[Tuple[str, str]]:
    """Determine whether an event is on the escalation list.

    Returns:
        (operation_type, detail_string) if in escalation list, else None.
    """
    effective_root = repo_root or event.workspace_root
    cmd = event.tool_args.get("CommandLine") or event.tool_args.get("command") or ""
    if not cmd:
        return None

    args = event.tool_args or {}
    from . import containment
    cwd = next((str(args[k]) for k in containment.CWD_ARG_KEYS if args.get(k)), "") \
        or event.workspace_root or effective_root or "."
    if not os.path.isabs(cwd) and effective_root:
        cwd = os.path.join(effective_root, cwd)

    segments = shellparse.split_segments(cmd)
    if segments is None:
        segments = [cmd]

    for seg in segments:
        words = shellparse.words(seg)
        if not words:
            continue

        # 1. Dangerous deletion / destructive command
        if effective_root:
            prob = deletion.find_problem(seg, cwd, effective_root)
            if prob:
                return OP_DANGEROUS_DELETION, f"destructive deletion/reset: {prob}"

        # 2. Push to default branch
        push_detail = _is_git_push_default_branch(words, cwd, effective_root or ".")
        if push_detail:
            return OP_PUSH_DEFAULT, push_detail

        # 3. Tag or release
        rel_detail = _is_tag_or_release(words)
        if rel_detail:
            return OP_TAG_RELEASE, rel_detail

        # 4. Package publish
        pub_detail = _is_package_publish(words)
        if pub_detail:
            return OP_PACKAGE_PUBLISH, pub_detail

        # 5. Deployment
        dep_detail = _is_deploy(words)
        if dep_detail:
            return OP_DEPLOY, dep_detail

    return None


def record_escalation_outcome(
    repo_root: str,
    operation: str,
    outcome: str,
    detail: str,
    slug: Optional[str] = None,
) -> None:
    """Record escalation decision / timeout in session run record and activity trace."""
    effective_slug = slug
    if not effective_slug:
        effective_slug, _ = session.resolve_active_session(repo_root)
    if not effective_slug:
        candidates = session.in_progress_slugs(repo_root)
        if len(candidates) == 1:
            effective_slug = candidates[0]

    timestamp = session._utc_now_iso()
    entry = {
        "operation": operation,
        "outcome": outcome,
        "detail": detail,
        "timestamp": timestamp,
    }

    # 1. Update latest run record if available
    if effective_slug:
        try:
            from .. import handoff
            records = handoff.list_run_records(repo_root, effective_slug)
            if records:
                latest = records[-1]
                latest_id = str(latest.get("run_id", ""))
                rec = handoff.load_run_record(repo_root, effective_slug, latest_id)
                if rec:
                    rec.setdefault("escalations", []).append(entry)
                    if outcome == "timeout":
                        rec["outcome"] = "timeout"
                    handoff.save_run_record(repo_root, effective_slug, rec)
        except (OSError, UnicodeDecodeError, ValueError, KeyError, AttributeError):
            pass

    # 2. Append to activity trace
    try:
        from .predicates import load_activity_trace, save_activity_trace
        trace = load_activity_trace(repo_root)
        trace.setdefault("escalations", []).append(entry)
        save_activity_trace(repo_root, trace)
    except (OSError, UnicodeDecodeError, ValueError, KeyError, AttributeError):
        pass


def _utc_iso_after(seconds: float = 0.0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(seconds=float(seconds))
    return dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def _redact_escalation_text(text: str) -> str:
    if not text:
        return ""
    return _ESC_REDACTOR.sanitize_text(_RE_ESC_EMAIL.sub("[REDACTED_EMAIL]", str(text)))


def _atomic_write_json(path: str, payload: Dict[str, Any]) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp_path = f"{path}.tmp.{os.getpid()}.{uuid.uuid4().hex[:8]}"
    data = json.dumps(payload, indent=2, ensure_ascii=True) + "\n"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(data)
        handle.flush()
    os.replace(tmp_path, path)


def _escalation_timeout_from_env(default: float = DEFAULT_ESCALATION_TIMEOUT) -> float:
    raw = os.environ.get("ALONG_ESCALATION_TIMEOUT")
    if raw is None or not str(raw).strip():
        return float(default)
    try:
        val = float(str(raw).strip())
        return val if val > 0 else float(default)
    except ValueError:
        return float(default)


def write_escalation_request(directory: str, record: Dict[str, Any]) -> str:
    """Atomically write `<req_id>.request.json` matching the shared escalation schema."""
    req_id = str(record.get("req_id") or f"esc-{uuid.uuid4().hex[:12]}").strip()
    timeout_s = float(record.get("timeout_seconds") or DEFAULT_ESCALATION_TIMEOUT)
    created_at = str(record.get("created_at") or _utc_iso_after(0.0))
    expires_at = str(record.get("expires_at") or _utc_iso_after(timeout_s))
    payload: Dict[str, Any] = {
        "schema": ESCALATION_RECORD_SCHEMA,
        "req_id": req_id,
        "run_id": str(record.get("run_id") or ""),
        "issue_slug": str(record.get("issue_slug") or ""),
        "source": str(record.get("source") or "hook"),
        "kind": str(record.get("kind") or "tool"),
        "op_type": str(record.get("op_type") or ""),
        "tool_name": str(record.get("tool_name") or ""),
        "redacted_detail": _redact_escalation_text(str(record.get("redacted_detail") or "")),
        "redacted_command": _redact_escalation_text(str(record.get("redacted_command") or "")),
        "options": list(record.get("options") or []),
        "created_at": created_at,
        "expires_at": expires_at,
    }
    req_path = os.path.join(directory, f"{req_id}.request.json")
    _atomic_write_json(req_path, payload)
    return req_id


def await_escalation_decision(
    directory: str,
    req_id: str,
    timeout: float = DEFAULT_ESCALATION_TIMEOUT,
    *,
    poll_interval: float = ESCALATION_POLL_INTERVAL,
    cancel_event: Optional[threading.Event] = None,
) -> Optional[Dict[str, Any]]:
    """Poll `<req_id>.decision.json` every `poll_interval` seconds; return None on timeout or cancel."""
    dec_path = os.path.join(directory, f"{req_id}.decision.json")
    withdrawn_path = os.path.join(directory, f"{req_id}.withdrawn.json")
    deadline = time.monotonic() + max(0.0, float(timeout))
    step = max(0.01, float(poll_interval))
    while True:
        if cancel_event is not None and cancel_event.is_set():
            return None
        if os.path.isfile(withdrawn_path):
            return None
        if os.path.isfile(dec_path):
            try:
                with open(dec_path, "r", encoding="utf-8", errors="replace") as handle:
                    data = json.loads(handle.read())
                if isinstance(data, dict):
                    return data
            except (OSError, json.JSONDecodeError, ValueError):
                return None
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        time.sleep(min(step, remaining))


def withdraw_escalation(directory: str, req_id: str, reason: str = "cancelled") -> str:
    """Atomically write `<req_id>.withdrawn.json` when an in-flight escalation is cancelled."""
    path = os.path.join(directory, f"{req_id}.withdrawn.json")
    _atomic_write_json(path, {
        "schema": ESCALATION_RECORD_SCHEMA,
        "req_id": str(req_id),
        "reason": str(reason or "cancelled"),
        "withdrawn_at": _utc_iso_after(0.0),
    })
    return path


def _parse_esc_iso_utc(raw: Any) -> Optional[datetime]:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (ValueError, TypeError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def write_escalation_decision(
    directory: str,
    req_id: str,
    decision: str,
    *,
    user_id: str,
    username: Optional[str] = None,
    option_id: Optional[str] = None,
) -> Tuple[bool, Dict[str, Any]]:
    """Exclusively and atomically write `<req_id>.decision.json`.

    Returns `(True, record)` if this call created the decision file, or
    `(False, existing_record)` if another decision already won the race.
    """
    clean_req_id = str(req_id or "")
    if not _SAFE_REQ_ID_RE.match(clean_req_id) or ".." in clean_req_id:
        raise ValueError(f"Invalid req_id '{req_id}'")
    clean_decision = str(decision or "")
    if clean_decision not in ESCALATION_DECISIONS:
        raise ValueError(f"Invalid decision '{decision}'; expected one of {ESCALATION_DECISIONS}")

    os.makedirs(directory, exist_ok=True)
    record: Dict[str, Any] = {
        "schema": ESCALATION_RECORD_SCHEMA,
        "req_id": clean_req_id,
        "decision": clean_decision,
        "option_id": option_id,
        "user_id": str(user_id),
        "username": username,
        "decided_at": _utc_iso_after(0.0),
    }
    final_path = os.path.join(directory, f"{clean_req_id}.decision.json")
    tmp_path = os.path.join(directory, f"{clean_req_id}.decision.json.{os.getpid()}.tmp")
    textio.write_text(tmp_path, json.dumps(record, indent=2, ensure_ascii=True) + "\n", newline="\n")
    try:
        os.link(tmp_path, final_path)
        return True, record
    except FileExistsError:
        existing: Dict[str, Any] = {}
        try:
            data = json.loads(textio.read_text(final_path, strict=False))
            if isinstance(data, dict):
                existing = data
        except (OSError, json.JSONDecodeError, ValueError):
            existing = {}
        return False, existing
    finally:
        try:
            os.unlink(tmp_path)
        except FileNotFoundError:
            pass
        except OSError:
            pass


def list_escalations(directory: str, now: Optional[datetime] = None) -> List[Dict[str, Any]]:
    """Return every `*.request.json` record in `directory` annotated with its current `state`."""
    if not directory or not os.path.isdir(directory):
        return []
    ref_now = now if now is not None else datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    ref_now = ref_now.astimezone(timezone.utc)

    items: List[Dict[str, Any]] = []
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return []

    suffix = ".request.json"
    for fname in names:
        if not fname.endswith(suffix):
            continue
        req_path = os.path.join(directory, fname)
        try:
            data = json.loads(textio.read_text(req_path, strict=False))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue

        base = fname[:-len(suffix)]
        dec_path = os.path.join(directory, f"{base}.decision.json")
        withdrawn_path = os.path.join(directory, f"{base}.withdrawn.json")
        if os.path.isfile(dec_path):
            dec_data: Optional[Dict[str, Any]] = None
            try:
                raw_dec = json.loads(textio.read_text(dec_path, strict=False))
                if isinstance(raw_dec, dict):
                    dec_data = raw_dec
            except (OSError, json.JSONDecodeError, ValueError):
                dec_data = None
            if dec_data is not None:
                verdict = str(dec_data.get("decision") or "").strip().lower()
                data["state"] = "approved" if verdict in ("approve", "allow", "allow_once") else "rejected"
                data["decision_record"] = dec_data
                items.append(data)
                continue

        if os.path.isfile(withdrawn_path):
            data["state"] = "withdrawn"
            items.append(data)
            continue

        exp_dt = _parse_esc_iso_utc(data.get("expires_at"))
        if exp_dt is not None and exp_dt < ref_now:
            data["state"] = "expired"
        else:
            data["state"] = "pending"
        items.append(data)

    return items


class FileEscalationHandler:
    """File-based escalation handler polling `<ALONG_ESCALATION_DIR>/<req_id>.decision.json`."""

    def __init__(self, directory: str, timeout: float = DEFAULT_ESCALATION_TIMEOUT) -> None:
        self.directory = str(directory)
        self.timeout = float(timeout)

    def __call__(
        self,
        event: HookEvent,
        op_type: str,
        detail: str,
        repo_root: str,
    ) -> GateResult:
        from .predicates import event_session_key

        key = event_session_key(event)
        slug, _ = session.resolve_active_session(repo_root, key=key)
        if not slug:
            candidates = session.in_progress_slugs(repo_root)
            if len(candidates) == 1:
                slug = candidates[0]
        raw_cmd = ""
        if isinstance(event.tool_args, dict):
            raw_cmd = str(event.tool_args.get("command") or event.tool_args.get("cmd") or "")
        req_id = write_escalation_request(self.directory, {
            "run_id": os.environ.get("ALONG_DAEMON_RUN_ID") or os.environ.get("ALONG_RUN_ID") or "",
            "issue_slug": slug or "",
            "source": "hook",
            "kind": "tool",
            "op_type": op_type,
            "tool_name": event.tool_name or "",
            "redacted_detail": detail,
            "redacted_command": raw_cmd,
            "options": [
                {"optionId": "allow_once", "kind": "allow_once"},
                {"optionId": "reject_once", "kind": "reject_once"},
            ],
            "timeout_seconds": self.timeout,
        })
        decision = await_escalation_decision(self.directory, req_id, self.timeout)
        if decision is None:
            raise TimeoutError(f"escalation {req_id} timed out after {self.timeout:.1f}s")
        verdict = str(decision.get("decision") or "").strip().lower()
        if verdict in ("allow", "approve", "allow_once"):
            return GateResult(
                decision=GateDecision.ALLOW,
                reason=f"Escalation {req_id} approved",
                gate_name="escalation",
                exit_code=0,
            )
        return GateResult(
            decision=GateDecision.DENY,
            reason=f"Escalation {req_id} rejected: {verdict or 'denied'}",
            gate_name="escalation",
            exit_code=2,
        )


def route_escalation(
    event: HookEvent,
    op_type: str,
    detail: str,
    repo_root: str,
    original_reason: Optional[str] = None,
) -> GateResult:
    """Route an escalation operation to registered handler, or deny deterministically."""
    from .predicates import event_session_key
    key = event_session_key(event)
    slug, _ = session.resolve_active_session(repo_root, key=key)
    if not slug:
        candidates = session.in_progress_slugs(repo_root)
        if len(candidates) == 1:
            slug = candidates[0]

    handler = get_escalation_handler()
    if handler is None:
        esc_dir = os.environ.get("ALONG_ESCALATION_DIR")
        if esc_dir and str(esc_dir).strip():
            handler = FileEscalationHandler(str(esc_dir).strip(), _escalation_timeout_from_env())
    if handler is not None:
        try:
            res = handler(event, op_type, detail, repo_root)
            if isinstance(res, GateResult):
                outcome = "allow" if res.is_allowed else "denied"
                record_escalation_outcome(repo_root, op_type, outcome, detail, slug=slug)
                return res
        except TimeoutError:
            record_escalation_outcome(repo_root, op_type, "timeout", detail, slug=slug)
            return GateResult(
                decision=GateDecision.DENY,
                reason=f"Escalation timed out: {detail} was not approved within timeout window.",
                gate_name="escalation",
                exit_code=2,
            )
        except (OSError, ValueError, RuntimeError, TypeError) as exc:
            record_escalation_outcome(repo_root, op_type, "error", f"{detail} error: {exc}", slug=slug)
            return GateResult(
                decision=GateDecision.DENY,
                reason=f"Escalation handler error: {exc}",
                gate_name="escalation",
                exit_code=2,
            )

    # Default autonomous behavior: no handler configured -> deterministic deny
    reason = f"Autonomous escalation denied: {detail} requires operator approval (escalation handler not configured)."
    if original_reason:
        reason = f"{reason} Details: {original_reason}"
    record_escalation_outcome(repo_root, op_type, "unhandled", detail, slug=slug)
    return GateResult(
        decision=GateDecision.DENY,
        reason=reason,
        gate_name="escalation",
        exit_code=2,
    )
