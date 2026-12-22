#!/usr/bin/env python3
"""
alongkit.daemon - VPS runner host daemon and Telegram ingress dispatcher.

Provides persistent background runner supervisor for autonomous agent loops:
- Daemon lifecycle: start (foreground or daemonized with PID tracking), stop (graceful
  SIGTERM/SIGINT signal delivery), status (PID, uptime, active task), logs tailing.
- Telegram long-polling dispatcher: polling loop querying Telegram Bot API getUpdates
  with authorization filtering on allowed chat_id/user_id, parsing /task <slug> or
  /run <slug> commands.
- Execution dispatch: delegates to alongkit.orchestrator.CrossRuntimeOrchestrator to
  run the issue, respecting claims in state.json (one run at a time per repo).
- Worker isolation: uses alongkit.worktree when configured or repository root in
  container mode.
- Graceful shutdown handlers releasing locks and PID files.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along daemon --help   (or: python scripts/along_exec.py daemon --help)"
    )

from dataclasses import dataclass, field
import hashlib
import json
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from . import auth, entities, gateway_actions, handoff, orchestration_profiles, orchestrator, proc, repo, service_config, session, textio, worktree
from .hooks import escalation
from .proc import is_pid_alive
from .version import CURRENT_PROTOCOL_VERSION
from .telegram import (
    API_BASE,
    OperationalChatGateway,
    TelegramAuthError,
    TelegramChatGateway,
    TelegramClient,
    TelegramConflictError,
    TelegramRateLimitError,
    resolve_settings as resolve_telegram_settings,
)

DAEMON_DIR_NAME: str = ".daemon"
RUNS_DIR_NAME: str = "runs"
PID_FILE_NAME: str = "daemon.pid"
STATE_FILE_NAME: str = "daemon.json"
LOG_FILE_NAME: str = "daemon.log"
DEFAULT_POLL_INTERVAL: float = 5.0
DEFAULT_TIMEOUT_SEC: float = 10.0
#: Commands older than this (seconds) were queued while the daemon was down; they are not run.
DEFAULT_MAX_COMMAND_AGE: float = 600.0
#: How long shutdown waits for a running task; below systemd's TimeoutStopSec=30.
DEFAULT_STOP_GRACE_SECONDS: float = 20.0
MAX_POLL_BACKOFF_SECONDS: float = 300.0
#: Bounded retry window (seconds) for HTTP 409 Conflict before stopping with EXIT_CONFIG.
DEFAULT_CONFLICT_WINDOW: float = 60.0
LOG_MAX_BYTES: int = 5 * 1024 * 1024
#: sysexits EX_CONFIG: a bad bot token. The systemd unit does not restart on it.
EXIT_CONFIG: int = 78

ACTIVE_RUN_STATUSES: frozenset[str] = frozenset({"queued", "running"})
TERMINAL_RUN_STATUSES: frozenset[str] = frozenset({
    "completed",
    "failed",
    "timeout",
    "blocked",
    "cancelled",
    "interrupted",
    "dry-run",
})
_SAFE_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
_SEED_ISSUE_PATH_RE = re.compile(r"^\.along/ISSUES/[a-z]+--[a-z0-9-]+\.md$")
_QUESTION_ID_RE = re.compile(r"^q-\d+$")


class RunConflictError(ValueError):
    """Raised when a run violates exclusive per-issue/worktree locks or invalid state transitions."""


class RunNotFoundError(LookupError):
    """Raised when a requested run_id does not exist in `.along/.daemon/runs/`."""


def _utc_now_iso() -> str:
    """ISO 8601 formatted UTC timestamp with trailing Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_now_display() -> str:
    """Human-readable UTC timestamp for logging."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def get_daemon_dir(repo_root: str) -> str:
    """Return the filesystem directory for daemon runtime files."""
    return os.path.join(repo.state_dir(repo_root), DAEMON_DIR_NAME)


def get_pid_file(repo_root: str) -> str:
    """Return the filesystem path for the daemon PID file."""
    return os.path.join(get_daemon_dir(repo_root), PID_FILE_NAME)


def get_state_file(repo_root: str) -> str:
    """Return the filesystem path for the daemon state JSON file."""
    return os.path.join(get_daemon_dir(repo_root), STATE_FILE_NAME)


def get_log_file(repo_root: str) -> str:
    """Return the filesystem path for the daemon log file."""
    return os.path.join(get_daemon_dir(repo_root), LOG_FILE_NAME)


def get_runs_dir(repo_root: str) -> str:
    """Return the filesystem directory holding disk-backed daemon run records."""
    return os.path.join(get_daemon_dir(repo_root), RUNS_DIR_NAME)


def _validate_run_id(run_id: str) -> str:
    clean = str(run_id or "").strip()
    if not _SAFE_RUN_ID_RE.match(clean) or ".." in clean:
        raise ValueError(f"Invalid run_id '{run_id}'")
    return clean


def get_run_record_path(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/runs/<run_id>.json` path."""
    return os.path.join(get_runs_dir(repo_root), f"{_validate_run_id(run_id)}.json")


def get_run_events_path(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/runs/<run_id>.events.jsonl` path."""
    return os.path.join(get_runs_dir(repo_root), f"{_validate_run_id(run_id)}.events.jsonl")


def get_run_checkpoint_path(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/runs/<run_id>.checkpoint.json` path."""
    return os.path.join(get_runs_dir(repo_root), f"{_validate_run_id(run_id)}.checkpoint.json")


def get_run_agent_path(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/runs/<run_id>.agent.json` (agent pid sidecar written by the runner)."""
    return os.path.join(get_runs_dir(repo_root), f"{_validate_run_id(run_id)}.agent.json")


def get_run_escalation_dir(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/escalations/<run_id>` directory for file-based escalations."""
    return os.path.join(get_daemon_dir(repo_root), "escalations", _validate_run_id(run_id))


def _format_decision_by(dec: Mapping[str, Any]) -> str:
    """Format the operator identity from an escalation decision record."""
    uname = str(dec.get("username") or "").strip().lstrip("@")
    if uname:
        return f"@{uname}"
    uid = str(dec.get("user_id") or "").strip()
    return f"user {uid}" if uid else "operator"


def kill_agent_from_sidecar(repo_root: str, run_id: str) -> bool:
    """Kill the agent tree named by the run's sidecar when it is still the same live process.

    The pid is signalled only when its start-time token matches the recorded one. The sidecar
    is removed afterwards. Returns True when a process tree was killed.
    """
    path = get_run_agent_path(repo_root, run_id)
    if not os.path.isfile(path):
        return False
    killed = False
    try:
        data = json.loads(textio.read_text(path, strict=False))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict):
        pid = data.get("pid")
        if isinstance(pid, int) and is_daemon_process(pid, data.get("pid_token")):
            proc.kill_process_tree(pid, grace=3.0)
            killed = True
    try:
        os.unlink(path)
    except OSError:
        pass
    return killed


def release_run_claim(repo_root: str, rec: Mapping[str, Any]) -> None:
    """Release the issue claim held by this run (main repo and its worktree); idempotent."""
    run_id = str(rec.get("run_id") or "")
    slug = rec.get("slug")
    if not slug or not run_id:
        return
    roots = [repo_root]
    wt_path = rec.get("worktree_path")
    if wt_path and os.path.isdir(str(wt_path)):
        roots.append(str(wt_path))
    for root in roots:
        if not os.path.isdir(session.get_session_dir(root, str(slug))):
            continue
        try:
            handoff.release_claim(root, str(slug), run_id)
        except (TimeoutError, OSError, ValueError) as exc:
            append_daemon_log(repo_root, f"Could not release claim for '{slug}' ({run_id}): {exc}", level="WARNING")


def finalize_cancelled_run(repo_root: str, rec: Mapping[str, Any]) -> None:
    """Make a cancelled run's durable state consistent after its processes were killed.

    A hard kill (Windows `taskkill /F`) skips the worker's `finally` blocks, so the daemon
    appends the missing `run_finished` (`cancelled`) event and releases the run's claim itself.
    Both steps are idempotent.
    """
    run_id = str(rec.get("run_id") or "")
    events_file = rec.get("events_file")
    if events_file:
        summary = _summarize_events(str(events_file))
        if summary.get("terminal_event") is None:
            payload = {
                "schema": 1,
                "ts": _utc_now_iso(),
                "run_id": run_id,
                "pipeline": str(rec.get("pipeline") or rec.get("target") or rec.get("slug") or ""),
                "event": "run_finished",
                "stage_id": None,
                "attempt": None,
                "status": "cancelled",
                "runtime": None,
                "model": None,
                "effort": None,
                "duration_ms": 0.0,
                "detail": str(rec.get("reason") or "Cancelled by operator"),
            }
            lead = ""
            try:
                with open(str(events_file), "rb") as handle:
                    handle.seek(0, os.SEEK_END)
                    if handle.tell() > 0:
                        handle.seek(-1, os.SEEK_END)
                        if handle.read(1) != b"\n":
                            lead = "\n"
            except OSError:
                lead = ""
            parent = os.path.dirname(str(events_file))
            if parent:
                os.makedirs(parent, exist_ok=True)
            with open(str(events_file), "a", encoding="utf-8", newline="\n") as handle:
                handle.write(lead + json.dumps(payload, ensure_ascii=True) + "\n")
    release_run_claim(repo_root, rec)


def get_run_log_path(repo_root: str, run_id: str) -> str:
    """Return `.along/.daemon/runs/<run_id>.output.log` path."""
    return os.path.join(get_runs_dir(repo_root), f"{_validate_run_id(run_id)}.output.log")


def load_run_record(repo_root: str, run_id: str) -> Optional[Dict[str, Any]]:
    """Load a run record dictionary from `.along/.daemon/runs/<run_id>.json`."""
    try:
        path = get_run_record_path(repo_root, run_id)
    except ValueError:
        return None
    if not os.path.isfile(path):
        return None
    try:
        raw = textio.read_text(path, strict=False)
        data = json.loads(raw)
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError, ValueError):
        return None


def save_run_record(repo_root: str, record: Dict[str, Any]) -> str:
    """Persist a run record atomically to `.along/.daemon/runs/<run_id>.json`."""
    run_id = _validate_run_id(str(record.get("run_id") or ""))
    rdir = get_runs_dir(repo_root)
    os.makedirs(rdir, exist_ok=True)
    path = get_run_record_path(repo_root, run_id)
    record["updated_at"] = _utc_now_iso()
    textio.write_text(path, json.dumps(record, indent=2) + "\n", newline="\n")
    return path


def list_run_records(
    repo_root: str,
    *,
    status: Optional[str] = None,
    limit: Optional[int] = None,
) -> List[Dict[str, Any]]:
    """List disk-backed run records sorted newest-first."""
    rdir = get_runs_dir(repo_root)
    if not os.path.isdir(rdir):
        return []
    records: List[Dict[str, Any]] = []
    try:
        names = sorted(os.listdir(rdir))
    except OSError:
        return []
    for fname in names:
        if not fname.endswith(".json") or fname.endswith(".checkpoint.json"):
            continue
        rid = fname[:-5]
        rec = load_run_record(repo_root, rid)
        if rec is None:
            continue
        if status and rec.get("status") != status:
            continue
        records.append(rec)
    records.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("run_id") or "")), reverse=True)
    if limit is not None and limit >= 0:
        return records[:limit]
    return records


def read_run_events(
    events_path: Optional[str],
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    """Read structured JSONL events starting at byte `offset`; return `(events, new_offset)`."""
    if not events_path or not os.path.isfile(events_path):
        return [], offset
    events: List[Dict[str, Any]] = []
    new_offset = offset
    try:
        with open(events_path, "r", encoding="utf-8", errors="replace") as handle:
            if offset > 0:
                handle.seek(offset)
            while True:
                line = handle.readline()
                if not line:
                    break
                if not line.endswith("\n"):
                    # Wait for complete line write before advancing offset
                    break
                new_offset = handle.tell()
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    parsed = json.loads(stripped)
                    if isinstance(parsed, dict):
                        events.append(parsed)
                except (json.JSONDecodeError, ValueError):
                    continue
    except OSError:
        return [], offset
    return events, new_offset


def _new_fold() -> Dict[str, Any]:
    """Empty incremental fold state for `_fold_events`."""
    return {
        "stages_map": {}, "stage_order": [], "current_stage": None,
        "terminal_event": None, "needs_input_event": None,
    }


def _fold_events(fold: Dict[str, Any], events: Sequence[Dict[str, Any]]) -> None:
    """Fold more events into `fold` (stages, current stage, terminal outcome); incremental."""
    stages_map: Dict[str, Dict[str, Any]] = fold["stages_map"]
    stage_order: List[str] = fold["stage_order"]
    current_stage: Optional[str] = fold["current_stage"]
    terminal_event: Optional[Dict[str, Any]] = fold["terminal_event"]
    needs_input_event: Optional[Dict[str, Any]] = fold["needs_input_event"]

    from .acp import events as acp_events

    for ev in events:
        if not isinstance(ev, dict):
            continue
        ev_type = acp_events.legacy_event_name(ev)
        if not ev_type:
            continue
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}

        def _field(name: str, _ev: Dict[str, Any] = ev, _data: Dict[str, Any] = data) -> Any:
            val = _ev.get(name)
            return val if val is not None else _data.get(name)

        if ev_type == "run_started":
            terminal_event = None
            needs_input_event = None
        sid = _field("stage_id")
        if sid:
            sid_str = str(sid)
            attempt_val = _field("attempt")
            runtime_val = _field("runtime")
            model_val = _field("model")
            effort_val = _field("effort")
            duration_val = _field("duration_ms")
            detail_val = _field("detail")
            status_val = _field("status")
            if sid_str not in stages_map:
                stage_order.append(sid_str)
                stages_map[sid_str] = {
                    "id": sid_str,
                    "status": "pending",
                    "attempt": attempt_val or 1,
                    "runtime": runtime_val,
                    "model": model_val,
                    "effort": effort_val,
                    "duration_ms": duration_val or 0.0,
                    "detail": detail_val or "",
                }
            entry = stages_map[sid_str]
            if attempt_val is not None:
                entry["attempt"] = attempt_val
            if runtime_val:
                entry["runtime"] = runtime_val
            if model_val:
                entry["model"] = model_val
            if effort_val:
                entry["effort"] = effort_val
            if duration_val:
                entry["duration_ms"] = duration_val
            if detail_val:
                entry["detail"] = detail_val

            if ev_type == "stage_started":
                entry["status"] = status_val or "running"
                current_stage = sid_str
            elif ev_type == "stage_retry":
                entry["status"] = "retry"
                current_stage = sid_str
            elif ev_type == "stage_skipped":
                entry["status"] = "skipped"
            elif ev_type == "needs_input":
                entry["status"] = "needs-input"
                current_stage = sid_str
                needs_input_event = ev
            elif ev_type == "stage_finished":
                entry["status"] = status_val or "passed"

        if ev_type == "run_finished":
            terminal_event = ev

    fold["current_stage"] = current_stage
    fold["terminal_event"] = terminal_event
    fold["needs_input_event"] = needs_input_event


def _fold_summary(fold: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "stages": [dict(fold["stages_map"][k]) for k in fold["stage_order"]],
        "current_stage": fold["current_stage"],
        "terminal_event": fold["terminal_event"],
        "needs_input_event": fold["needs_input_event"],
    }


def _summarize_events(events_path: Optional[str]) -> Dict[str, Any]:
    """Summarize stages, current stage, and terminal outcome from an `.events.jsonl` stream."""
    events, _ = read_run_events(events_path, 0)
    fold = _new_fold()
    _fold_events(fold, events)
    return {
        "events": events,
        "stages": [fold["stages_map"][k] for k in fold["stage_order"]],
        "current_stage": fold["current_stage"],
        "terminal_event": fold["terminal_event"],
        "needs_input_event": fold["needs_input_event"],
    }


def reconcile_orphaned_runs(
    repo_root: str,
    *,
    active_run_ids: Sequence[str] = (),
) -> List[Dict[str, Any]]:
    """Reconcile `.along/.daemon/runs/*.json` records left `running` across a daemon restart.

    Verifies `(pid, process_identity(pid))` via `is_daemon_process` before marking a dead
    or PID-reused worker `interrupted` (or recovering its true terminal event from
    `.events.jsonl`). Never signals an unverified PID.
    """
    active_set = set(active_run_ids)
    updated: List[Dict[str, Any]] = []
    for rec in list_run_records(repo_root):
        rid = str(rec.get("run_id") or "")
        if not rid or rid in active_set:
            continue
        if rec.get("status") != "running":
            continue
        pid = rec.get("pid")
        pid_token = rec.get("pid_token")
        if is_daemon_process(pid, pid_token):
            # Process is genuinely still alive with matching start-time identity
            continue

        # The worker is gone; its agent may not be (own session on POSIX).
        kill_agent_from_sidecar(repo_root, rid)

        summary = _summarize_events(rec.get("events_file"))
        term = summary.get("terminal_event")
        ni = summary.get("needs_input_event")
        if summary["stages"]:
            rec["stages"] = summary["stages"]
        if summary["current_stage"]:
            rec["current_stage"] = summary["current_stage"]

        if term and term.get("status") in ("completed", "failed", "timeout", "blocked", "needs-input", "dry-run"):
            rec["status"] = str(term["status"])
            rec["reason"] = str(term.get("detail") or "") or None
        elif ni is not None:
            rec["status"] = "needs-input"
            rec["reason"] = str(ni.get("detail") or "Paused awaiting operator input")
        else:
            rec["status"] = "interrupted"
            rec["reason"] = "Daemon restarted after worker process exited or PID identity changed."

        rec["finished_at"] = rec.get("finished_at") or _utc_now_iso()
        rec["pid"] = None
        rec["pid_token"] = None
        save_run_record(repo_root, rec)
        if rec["status"] == "interrupted":
            release_run_claim(repo_root, rec)
        updated.append(rec)
    return updated


def process_identity(pid: int) -> Optional[str]:
    """Opaque start-time token of a live process, or None when it cannot be read.

    A PID alone is reused by the OS; the PID plus its start time names one process. Stop and
    status act only on a PID whose token matches the one recorded at start.
    [bug--runner-daemon-lifecycle-safety] REQ-4
    """
    if pid <= 0:
        return None
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        try:
            times = [wintypes.FILETIME() for _ in range(4)]
            if not kernel32.GetProcessTimes(handle, *[ctypes.byref(t) for t in times]):
                return None
            return str((times[0].dwHighDateTime << 32) | times[0].dwLowDateTime)
        finally:
            kernel32.CloseHandle(handle)
    stat_path = f"/proc/{pid}/stat"
    if os.path.isfile(stat_path):
        try:
            raw = textio.read_text(stat_path, strict=False)
            # Field 22 (starttime); the command name in field 2 may hold spaces and ')'.
            fields = raw[raw.rindex(")") + 2:].split()
            return fields[19]
        except (OSError, ValueError, IndexError):
            return None
    try:
        res = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (res.stdout or "").strip()
    return out if res.returncode == 0 and out else None


def is_daemon_process(pid: Optional[int], token: Optional[str]) -> bool:
    """True when `pid` is alive and is the very process that recorded `token`."""
    if pid is None or not token or not is_pid_alive(pid):
        return False
    return process_identity(pid) == token


def read_pid_record(repo_root: str) -> Tuple[Optional[int], Optional[str]]:
    """(pid, identity token) from the PID file; the token is None in a pre-identity file."""
    pid_path = get_pid_file(repo_root)
    if not os.path.isfile(pid_path):
        return None, None
    try:
        lines = textio.read_text(pid_path, strict=False).splitlines()
        val = int(lines[0].strip())
    except (OSError, ValueError, TypeError, IndexError):
        return None, None
    if val <= 0:
        return None, None
    token = lines[1].strip() if len(lines) > 1 and lines[1].strip() else None
    return val, token


def read_pid(repo_root: str) -> Optional[int]:
    """Read running daemon PID from PID file if valid."""
    return read_pid_record(repo_root)[0]


def write_pid(repo_root: str, pid: int, token: Optional[str] = None) -> None:
    """Write daemon PID (and its identity token) to file, replacing any previous one."""
    ddir = get_daemon_dir(repo_root)
    os.makedirs(ddir, exist_ok=True)
    pid_path = get_pid_file(repo_root)
    ident = token if token is not None else process_identity(pid)
    textio.write_text(pid_path, f"{pid}\n{ident or ''}\n")


def acquire_pid_file(repo_root: str) -> bool:
    """Create the PID file for this process exclusively; False when a live daemon holds it.

    A file whose process is gone, or whose identity does not match (PID reused, or written
    before identities were recorded), is stale and is replaced. [bug--runner-daemon-lifecycle-safety] REQ-5
    """
    os.makedirs(get_daemon_dir(repo_root), exist_ok=True)
    pid_path = get_pid_file(repo_root)
    my_pid = os.getpid()
    content = f"{my_pid}\n{process_identity(my_pid) or ''}\n"
    for _ in range(2):
        try:
            fd = os.open(pid_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            other_pid, other_token = read_pid_record(repo_root)
            if is_daemon_process(other_pid, other_token):
                return False
            remove_pid(repo_root)
            continue
        with os.fdopen(fd, "w", encoding="ascii") as fh:
            fh.write(content)
        return True
    return False


def remove_pid(repo_root: str) -> None:
    """Remove daemon PID file if present."""
    pid_path = get_pid_file(repo_root)
    if os.path.isfile(pid_path):
        try:
            os.remove(pid_path)
        except OSError:
            pass


def load_daemon_state(repo_root: str) -> Dict[str, Any]:
    """Load daemon state metadata from daemon.json."""
    spath = get_state_file(repo_root)
    if not os.path.isfile(spath):
        return {}
    try:
        raw = textio.read_text(spath, strict=False)
        data = json.loads(raw)
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError, ValueError):
        return {}


def save_daemon_state(repo_root: str, state: Dict[str, Any]) -> None:
    """Save daemon state metadata to daemon.json."""
    ddir = get_daemon_dir(repo_root)
    os.makedirs(ddir, exist_ok=True)
    spath = get_state_file(repo_root)
    try:
        textio.write_text(spath, json.dumps(state, indent=2) + "\n")
    except OSError:
        pass


def append_daemon_log(repo_root: str, message: str, level: str = "INFO") -> None:
    """Append a formatted entry to the daemon log file."""
    ddir = get_daemon_dir(repo_root)
    os.makedirs(ddir, exist_ok=True)
    lpath = get_log_file(repo_root)
    entry = f"[{_utc_now_display()}] [{level.upper()}] {message}\n"
    try:
        # One rotated generation keeps a long-running daemon from filling the disk.
        if os.path.isfile(lpath) and os.path.getsize(lpath) > LOG_MAX_BYTES:
            os.replace(lpath, lpath + ".1")
        with open(lpath, "a", encoding="utf-8", errors="replace") as f:
            f.write(entry)
    except OSError:
        pass


def terminate_pid(pid: int, timeout_sec: float = DEFAULT_TIMEOUT_SEC) -> bool:
    """Send graceful termination signal to process and wait up to timeout_sec."""
    if not is_pid_alive(pid):
        return True

    # 1. Graceful signal
    try:
        if os.name == "nt":
            import signal
            os.kill(pid, signal.SIGTERM)
        else:
            import signal
            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass

    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        if not is_pid_alive(pid):
            return True
        time.sleep(0.1)

    # 2. Force termination if still active
    if is_pid_alive(pid):
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/PID", str(pid)],
                    capture_output=True,
                    check=False,
                )
            else:
                import signal
                os.kill(pid, signal.SIGKILL)
        except OSError:
            pass

        # Final verification
        deadline = time.time() + 2.0
        while time.time() < deadline:
            if not is_pid_alive(pid):
                return True
            time.sleep(0.1)

    return not is_pid_alive(pid)


def get_daemon_status(repo_root: str) -> Dict[str, Any]:
    """Retrieve detailed daemon running status and metadata.

    `running` only for the process that wrote the PID file (PID and identity token match); a
    live PID with another or no token is a reused PID, reported as `stale-pid`.
    """
    pid, token = read_pid_record(repo_root)
    state = load_daemon_state(repo_root)

    if pid is not None:
        if is_daemon_process(pid, token):
            started_at = state.get("started_at")
            uptime_seconds = None
            if started_at:
                try:
                    dt = datetime.fromisoformat(started_at.replace("Z", "+00:00"))
                    now = datetime.now(timezone.utc)
                    uptime_seconds = max(0.0, (now - dt).total_seconds())
                except (ValueError, TypeError):
                    pass

            return {
                "running": True,
                "pid": pid,
                "status": state.get("status", "running"),
                "uptime_seconds": uptime_seconds,
                "started_at": started_at,
                "current_task": state.get("current_task"),
                "current_run_id": state.get("current_run_id"),
                "worktree": state.get("worktree", False),
                "poll_interval": state.get("poll_interval", DEFAULT_POLL_INTERVAL),
                "last_poll_at": state.get("last_poll_at"),
            }
        else:
            # Stale PID file
            return {
                "running": False,
                "pid": pid,
                "status": "stale-pid",
                "uptime_seconds": None,
                "started_at": state.get("started_at"),
                "current_task": None,
                "current_run_id": None,
                "worktree": state.get("worktree", False),
                "poll_interval": state.get("poll_interval", DEFAULT_POLL_INTERVAL),
                "stale": True,
                # Alive but not ours: the PID was reused, or an older version wrote no token.
                "pid_alive": is_pid_alive(pid),
            }

    return {
        "running": False,
        "pid": None,
        "status": "stopped",
        "uptime_seconds": None,
        "started_at": state.get("started_at"),
        "current_task": None,
        "current_run_id": None,
        "worktree": state.get("worktree", False),
        "poll_interval": state.get("poll_interval", DEFAULT_POLL_INTERVAL),
    }


def stop_daemon(repo_root: str, timeout_sec: float = DEFAULT_TIMEOUT_SEC) -> Tuple[bool, str]:
    """Gracefully terminate running runner daemon."""
    status = get_daemon_status(repo_root)
    pid = status.get("pid")

    if not status.get("running"):
        if pid is not None and status.get("stale"):
            remove_pid(repo_root)
            st = load_daemon_state(repo_root)
            st["status"] = "stopped"
            save_daemon_state(repo_root, st)
            if status.get("pid_alive"):
                append_daemon_log(repo_root, f"Stale PID file names live PID {pid} that is not this daemon; "
                                  "not signalled", level="WARNING")
                return True, (f"Cleaned up stale daemon PID file ({pid}). PID {pid} is alive but is not a "
                              "verified along daemon (reused PID, or started by an older version); it was "
                              "not signalled. Stop it by hand if it is yours.")
            return True, f"Cleaned up stale daemon PID file ({pid}). Daemon was not running."
        return True, "Daemon is not running."

    append_daemon_log(repo_root, f"Termination requested for PID {pid}", level="INFO")
    ok = terminate_pid(pid, timeout_sec=timeout_sec)
    if ok:
        remove_pid(repo_root)
        st = load_daemon_state(repo_root)
        st["status"] = "stopped"
        save_daemon_state(repo_root, st)
        append_daemon_log(repo_root, f"Daemon PID {pid} stopped successfully", level="INFO")
        return True, f"Daemon (PID {pid}) stopped successfully."
    else:
        append_daemon_log(repo_root, f"Failed to stop daemon PID {pid}", level="ERROR")
        return False, f"Failed to stop daemon (PID {pid}): process did not terminate."


def tail_daemon_logs(
    repo_root: str,
    lines: int = 50,
    follow: bool = False,
    output_fn: Optional[Callable[[str], None]] = None,
) -> None:
    """Print or tail daemon log output."""
    out = output_fn or print
    log_path = get_log_file(repo_root)

    if not os.path.isfile(log_path):
        out(f"No daemon log file found at {log_path}")
        return

    try:
        with open(log_path, "r", encoding="utf-8", errors="replace") as f:
            all_lines = f.readlines()
            for line in all_lines[-lines:]:
                out(line.rstrip("\r\n"))

            if not follow:
                return

            f.seek(0, os.SEEK_END)
            while True:
                line = f.readline()
                if line:
                    out(line.rstrip("\r\n"))
                else:
                    time.sleep(0.5)
    except KeyboardInterrupt:
        pass


def parse_telegram_command(text: str) -> Tuple[Optional[str], Optional[str]]:
    """Parse incoming Telegram text message for commands and arguments.

    Supports:
      /task <slug>
      /run <slug>
      /status
      /stop
      /help
    Also handles @botname suffixes (e.g. /task@my_runner_bot <slug>).

    Returns:
      (command, argument) or (None, None)
    """
    if not text:
        return None, None
    raw = text.strip()
    if not raw.startswith("/"):
        return None, None

    parts = raw.split(None, 1)
    cmd_part = parts[0]
    arg = parts[1].strip() if len(parts) > 1 else None

    # Strip leading slash if present: /task -> task
    if cmd_part.startswith("/"):
        cmd_part = cmd_part[1:]

    # Strip bot handle if present: task@along_bot -> task
    if "@" in cmd_part:
        cmd_part = cmd_part.split("@", 1)[0]

    return cmd_part.lower(), arg


def is_sender_authorized(
    allowed_ids: Optional[Sequence[Union[int, str]]],
    chat_id: Optional[Union[int, str]],
    user_id: Optional[Union[int, str]],
    operators: Optional[Sequence[Any]] = None,
) -> bool:
    """Verify sender authorization via strict immutable numeric user_id matching.

    Security invariants (fail-closed):
    - A missing or non-numeric `user_id` NEVER passes authorization.
    - When `operators` is configured, `user_id` MUST match an allowlisted operator's
      numeric ID; if `allowed_ids` (`chat_ids`) room restriction is also configured,
      BOTH `chat_id` and `user_id` must pass.
    - In legacy mode (no `operators` configured, only `allowed_ids`), `user_id` MUST
      explicitly match `allowed_ids`; matching `chat_id` alone in a group NEVER grants
      access.
    """
    norm_uid = service_config.normalize_numeric_id(user_id, allow_negative=False)
    if not norm_uid:
        return False

    norm_cid = service_config.normalize_numeric_id(chat_id, allow_negative=True)
    allowed_chat_set = set()
    if allowed_ids:
        for item in allowed_ids:
            cid = service_config.normalize_numeric_id(item, allow_negative=True)
            if cid:
                allowed_chat_set.add(cid)

    if operators is not None and len(operators) > 0:
        parsed_ops = service_config.parse_operators(operators)
        op_ids = {op.telegram_id for op in parsed_ops if op.telegram_id}
        if not op_ids or norm_uid not in op_ids:
            return False
        if allowed_chat_set and (not norm_cid or norm_cid not in allowed_chat_set):
            return False
        return True

    if not allowed_chat_set:
        return False

    return norm_uid in allowed_chat_set


def resolve_daemon_config(
    repo_root: str,
    *,
    service_config_path: Optional[str] = None,
    global_dir: Optional[str] = None,
    environ: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """Resolve two-layer daemon and host service settings from repo and host configs."""
    svc = service_config.load_service_config(
        repo_root=repo_root,
        service_config_path=service_config_path,
        global_dir=global_dir,
        environ=environ,
    )
    return {
        "bot_token": svc.bot_token,
        "bot_username": svc.bot_username,
        "chat_ids": list(svc.chat_ids),
        "operators": list(svc.operators),
        "cookie_secret": svc.cookie_secret,
        "public_url": svc.public_url,
        "host": svc.host,
        "port": svc.port,
        "allow_insecure_bind": svc.allow_insecure_bind,
        "trusted_proxy": svc.trusted_proxy,
        "runtime": svc.runtime,
        "model": svc.model,
        "effort": svc.effort,
        "concurrency": svc.concurrency,
        "poll_interval": svc.poll_interval,
        "worktree": svc.worktree,
        "max_command_age": svc.max_command_age,
        "conflict_window": svc.conflict_window,
        "warnings": list(svc.warnings),
        "service_config": svc,
    }


# ---------------------------------------------------------------------------
# Runner Daemon Engine
# ---------------------------------------------------------------------------

@dataclass
class _WorkerHandle:
    """In-memory supervision state for a running worker subprocess."""

    run_id: str
    popen: Optional[subprocess.Popen]
    pid: Optional[int]
    pid_token: Optional[str]
    worktree_info: Optional[worktree.WorktreeInfo] = None
    worktree_slug: Optional[str] = None
    events_offset: int = 0
    cancel_requested: bool = False
    events_path: Optional[str] = None
    fold: Dict[str, Any] = field(default_factory=_new_fold)
    interaction_fp: str = ""


class RunnerDaemon:
    """Supervises VPS background execution loop, subprocess worker pool, and Telegram ingress."""

    def __init__(
        self,
        repo_root: Optional[str] = None,
        poll_interval: Optional[float] = None,
        use_worktree: bool = False,
        dry_run: bool = False,
        telegram_token: Optional[str] = None,
        allowed_chats: Optional[Sequence[Union[int, str]]] = None,
        telegram_client: Optional[TelegramClient] = None,
        orchestrator_fn: Optional[Callable[..., Dict[str, Any]]] = None,
        log_to_stdout: bool = True,
        max_command_age: Optional[float] = None,
        stop_grace_seconds: float = DEFAULT_STOP_GRACE_SECONDS,
        conflict_window: Optional[float] = None,
        operators: Optional[Sequence[Any]] = None,
        service_config_path: Optional[str] = None,
        global_dir: Optional[str] = None,
        concurrency: Optional[int] = None,
        auth_provider: Optional[auth.OperatorAuthProvider] = None,
        chat_gateway: Optional[OperationalChatGateway] = None,
    ) -> None:
        self.repo_root = os.path.abspath(repo_root) if repo_root else (repo.find_repo_root() or os.getcwd())
        self.service_config_path = service_config_path
        self.global_dir = global_dir
        config = resolve_daemon_config(
            self.repo_root,
            service_config_path=service_config_path,
            global_dir=global_dir,
        )
        self.service_config: service_config.ServiceConfig = config["service_config"]
        self.config_warnings: List[str] = list(config.get("warnings") or [])

        self.bot_token = telegram_token or config.get("bot_token", "")
        self.allowed_chats = list(allowed_chats) if allowed_chats is not None else config.get("chat_ids", [])
        if operators is not None:
            self.operators = service_config.parse_operators(operators)
        else:
            self.operators = list(config.get("operators") or [])
        self.poll_interval = float(poll_interval) if poll_interval is not None else float(config.get("poll_interval", DEFAULT_POLL_INTERVAL))
        eff_concurrency = int(concurrency) if concurrency is not None else int(config.get("concurrency", 1))
        if eff_concurrency < 1:
            raise ValueError(f"concurrency must be >= 1, got {eff_concurrency}")
        self.concurrency = eff_concurrency
        self.use_worktree = bool(use_worktree or config.get("worktree", False) or self.concurrency > 1)
        self.dry_run = bool(dry_run)
        self.log_to_stdout = bool(log_to_stdout)

        self.client = telegram_client or (TelegramClient(self.bot_token) if self.bot_token else None)
        if chat_gateway is not None:
            self.chat_gateway: Optional[OperationalChatGateway] = chat_gateway
        elif self.client is not None:
            self.chat_gateway = TelegramChatGateway(self.client)
        else:
            self.chat_gateway = None
        self._legacy_inline_mode = orchestrator_fn is not None
        self.orchestrator_fn = orchestrator_fn or orchestrator.run_orchestration
        if auth_provider is not None:
            self.auth_provider = auth_provider
        else:
            effective_ops = list(self.operators)
            if not effective_ops and self.allowed_chats:
                effective_ops = service_config.parse_operators(self.allowed_chats)
            self.auth_provider = auth.OperatorAuthProvider(
                operators=effective_ops,
                cookie_secret=str(config.get("cookie_secret") or ""),
                bot_token=self.bot_token,
                bot_username=config.get("bot_username"),
                public_url=config.get("public_url"),
                trusted_proxy=bool(config.get("trusted_proxy", False)),
                challenges_path=os.path.join(get_daemon_dir(self.repo_root), "auth_challenges.json"),
            )

        self.max_command_age = float(max_command_age if max_command_age is not None
                                     else config.get("max_command_age", DEFAULT_MAX_COMMAND_AGE))
        self.conflict_window = float(conflict_window if conflict_window is not None
                                     else config.get("conflict_window", DEFAULT_CONFLICT_WINDOW))
        self.stop_grace_seconds = float(stop_grace_seconds)

        self._stop_requested = False
        self._stop_event = threading.Event()
        self.current_task: Optional[str] = None
        self.current_run_id: Optional[str] = None
        # The acknowledged Telegram offset survives restarts: an update accepted before a crash
        # is never handed out again. [bug--runner-daemon-lifecycle-safety] REQ-2
        saved_offset = load_daemon_state(self.repo_root).get("telegram_offset")
        self.last_update_id: Optional[int] = saved_offset if isinstance(saved_offset, int) else None
        self.started_at: Optional[str] = None
        # Legacy single-task lock + modern worker pool lock
        self._task_lock = threading.Lock()
        self._queue_lock = threading.RLock()
        self._state_lock = threading.RLock()
        self._async_tasks = False
        self._worker: Optional[threading.Thread] = None
        self._task_chat: Optional[Union[int, str]] = None
        self._workers: Dict[str, _WorkerHandle] = {}
        self._supervisor_wake = threading.Event()
        self._supervisor_thread: Optional[threading.Thread] = None
        self._along_exec_path = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
            "along_exec.py",
        )

    def log(self, message: str, level: str = "INFO") -> None:
        """Write structured log to file and optional stdout."""
        append_daemon_log(self.repo_root, message, level=level)
        if self.log_to_stdout:
            print(f"[{_utc_now_display()}] [{level.upper()}] {message}")

    def request_stop(self) -> None:
        """Request loop termination."""
        self._stop_requested = True
        self._stop_event.set()
        self._supervisor_wake.set()

    def _sleep(self, seconds: float) -> None:
        """Wait between polls; returns early when a stop is requested."""
        self._stop_event.wait(seconds)

    def _backoff_delay(self, failures: int) -> float:
        """Compute exponential backoff delay with equal jitter in [d/2, d]."""
        d = min(self.poll_interval * (2 ** (max(1, failures) - 1)), MAX_POLL_BACKOFF_SECONDS)
        return (d / 2.0) + random.uniform(0.0, d / 2.0)

    def _update_daemon_state(self, **updates: Any) -> Dict[str, Any]:
        """Thread-safe read-modify-write update of `daemon.json` preserving `telegram_offset`."""
        with self._state_lock:
            st = load_daemon_state(self.repo_root)
            st.update(updates)
            if self.last_update_id is not None:
                cur_off = st.get("telegram_offset")
                if not isinstance(cur_off, int) or self.last_update_id > cur_off:
                    st["telegram_offset"] = self.last_update_id
            save_daemon_state(self.repo_root, st)
            return st

    def _save_offset(self, update_id: int) -> None:
        self._update_daemon_state(telegram_offset=update_id)

    def _setup_signals(self) -> None:
        """Register signal handlers for graceful termination."""
        def _handler(signum, frame):
            sig_name = "SIGINT" if signum == signal.SIGINT else "SIGTERM"
            self.log(f"Received signal {sig_name}; shutting down daemon gracefully...")
            self.request_stop()

        try:
            signal.signal(signal.SIGINT, _handler)
        except (ValueError, OSError):
            pass
        if hasattr(signal, "SIGTERM"):
            try:
                signal.signal(signal.SIGTERM, _handler)
            except (ValueError, OSError):
                pass

    def _send_telegram(self, chat_id: Union[int, str], text: str) -> None:
        """Send message to Telegram if client is configured."""
        if self.client:
            try:
                self.client.send_message(chat_id, text)
            except (urllib.error.URLError, OSError, ValueError, RuntimeError, TimeoutError) as exc:
                self.log(f"Failed to send Telegram notification to {chat_id}: {exc}", level="WARNING")

    def _broadcast_telegram(self, text: str) -> None:
        """Broadcast message to all authorized Telegram chat IDs."""
        if not self.client or not self.allowed_chats:
            return
        for cid in self.allowed_chats:
            self._send_telegram(cid, text)

    def handle_status_command(self, chat_id: Union[int, str]) -> None:
        """Handle /status inquiry via Telegram."""
        st = get_daemon_status(self.repo_root)
        uptime = st.get("uptime_seconds")
        uptime_str = f"{int(uptime)}s" if uptime is not None else "unknown"
        active_runs = [r for r in self.list_runs() if r.get("status") == "running"]
        queued_runs = [r for r in self.list_runs() if r.get("status") == "queued"]
        if active_runs:
            task_str = ", ".join(f"{r.get('target')} ({r.get('run_id')})" for r in active_runs)
        else:
            task_str = self.current_task or "None (idle)"
        msg = (
            f"[Along Runner Status]\n"
            f"Status: {st.get('status', 'running')}\n"
            f"PID: {st.get('pid')}\n"
            f"Uptime: {uptime_str}\n"
            f"Active Task: {task_str}\n"
            f"Concurrency: {self.concurrency} (running: {len(active_runs)}, queued: {len(queued_runs)})\n"
            f"Worktree Isolation: {'Enabled' if self.use_worktree else 'Disabled'}\n"
            f"Poll Interval: {self.poll_interval}s"
        )
        self._send_telegram(chat_id, msg)

    # -----------------------------------------------------------------------
    # Subprocess Worker Pool, Queue & Worktree Concurrency Locks
    # -----------------------------------------------------------------------

    def list_runs(
        self,
        *,
        status: Optional[str] = None,
        limit: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """List disk-backed run records for this repository."""
        with self._queue_lock:
            return list_run_records(self.repo_root, status=status, limit=limit)

    def get_run(self, run_id: str) -> Optional[Dict[str, Any]]:
        """Get a single run record refreshed with latest event summary if available."""
        with self._queue_lock:
            rec = load_run_record(self.repo_root, run_id)
            if rec is None:
                return None
            if rec.get("events_file") and os.path.isfile(str(rec["events_file"])):
                summary = _summarize_events(str(rec["events_file"]))
                if summary["stages"]:
                    rec["stages"] = summary["stages"]
                if summary["current_stage"]:
                    rec["current_stage"] = summary["current_stage"]
            return rec

    def _sync_daemon_summary_state(self) -> None:
        """Synchronize daemon.json summary pointers with active/queued disk runs."""
        with self._queue_lock:
            all_runs = list_run_records(self.repo_root)
            running = [r for r in all_runs if r.get("status") == "running"]
            queued = [r for r in all_runs if r.get("status") == "queued"]
            updates: Dict[str, Any] = {
                "concurrency": self.concurrency,
                "worktree": self.use_worktree,
                "active_runs": [r.get("run_id") for r in running],
                "queued_runs": [r.get("run_id") for r in queued],
            }
            if running:
                first = running[0]
                updates["status"] = "busy"
                updates["current_task"] = first.get("target") or first.get("slug")
                updates["current_run_id"] = first.get("run_id")
                self.current_task = updates["current_task"]
                self.current_run_id = updates["current_run_id"]
            else:
                if not self._legacy_inline_mode or self.current_task is None:
                    updates["status"] = "idle"
                    updates["current_task"] = None
                    updates["current_run_id"] = None
                if not self._legacy_inline_mode:
                    self.current_task = None
                    self.current_run_id = None
            self._update_daemon_state(**updates)

    def _active_issue_or_branch_conflicts(
        self,
        *,
        slug: Optional[str],
        exclude_run_id: Optional[str] = None,
    ) -> Optional[str]:
        """Return conflict description if `slug` is already locked by an active/queued run."""
        if not slug:
            return None
        for rec in list_run_records(self.repo_root):
            rid = str(rec.get("run_id") or "")
            if exclude_run_id and rid == exclude_run_id:
                continue
            if rec.get("status") not in ACTIVE_RUN_STATUSES:
                continue
            if rec.get("slug") == slug or rec.get("worktree_slug") == slug:
                return f"Issue '{slug}' is already {rec.get('status')} under run '{rid}'."
        return None

    def enqueue_run(
        self,
        *,
        kind: str,
        slug: Optional[str] = None,
        pipeline: Optional[str] = None,
        set_vars: Optional[Mapping[str, Any]] = None,
        overrides: Optional[Mapping[str, Any]] = None,
        from_stage: Optional[str] = None,
        dry_run: Optional[bool] = None,
        worktree_mode: Optional[bool] = None,
        chat_id: Optional[Union[int, str]] = None,
        requested_by: Optional[str] = None,
        dispatch_now: bool = True,
        auto_approve_plan: bool = False,
        seed_issue: Optional[Mapping[str, str]] = None,
    ) -> Dict[str, Any]:
        """Validate, persist to `.along/.daemon/runs/<run_id>.json`, and wake worker pool."""
        clean_kind = str(kind or "").strip().lower()
        if clean_kind not in ("issue", "pipeline"):
            raise ValueError(f"Invalid run kind '{kind}'; expected 'issue' or 'pipeline'.")

        clean_slug: Optional[str] = None
        if slug is not None and str(slug).strip():
            clean_slug = str(slug).strip()
            if not _SAFE_SLUG_RE.match(clean_slug):
                raise ValueError(f"Invalid slug '{clean_slug}'. Use only alphanumeric characters, hyphens, and underscores.")

        clean_pipeline: Optional[str] = None
        if clean_kind == "issue":
            if not clean_slug:
                raise ValueError("Issue run requires a non-empty 'slug'.")
            target_label = clean_slug
        else:
            raw_pipe = str(pipeline or "").strip()
            if not raw_pipe:
                raise ValueError("Pipeline run requires a pipeline template name or config path.")
            # Resolve relative filesystem path cleanly before worker might switch into a worktree
            if os.path.isfile(raw_pipe):
                clean_pipeline = os.path.abspath(raw_pipe)
            elif os.path.isfile(os.path.join(self.repo_root, raw_pipe)):
                clean_pipeline = os.path.abspath(os.path.join(self.repo_root, raw_pipe))
            else:
                clean_pipeline = raw_pipe
            target_label = raw_pipe

        effective_dry_run = self.dry_run if dry_run is None else bool(dry_run)
        effective_wt = bool(self.use_worktree or self.concurrency > 1 or (worktree_mode is True))
        if worktree_mode is False and self.concurrency <= 1 and not self.use_worktree:
            effective_wt = False

        run_id = f"run-{int(time.time())}-{uuid.uuid4().hex[:8]}"
        wt_slug = (clean_slug if clean_slug else f"run-{run_id}") if effective_wt else None

        clean_vars: Dict[str, str] = {}
        if set_vars:
            for k, v in set_vars.items():
                clean_vars[str(k)] = "" if v is None else str(v)

        clean_overrides: Dict[str, Any] = {}
        if overrides:
            for ok_key in ("runtime", "model", "effort", "timeout"):
                if overrides.get(ok_key) is not None and str(overrides[ok_key]).strip() != "":
                    clean_overrides[ok_key] = overrides[ok_key]

        if not effective_dry_run:
            self._preflight_run_request(
                kind=clean_kind,
                pipeline=clean_pipeline,
                set_vars=clean_vars,
                overrides=clean_overrides,
                from_stage=from_stage,
            )

        with self._queue_lock:
            conflict = self._active_issue_or_branch_conflicts(slug=clean_slug)
            if conflict:
                raise RunConflictError(conflict)

            if clean_slug and not effective_dry_run and handoff.is_claim_active(self.repo_root, clean_slug):
                claim_info = handoff.get_claim(self.repo_root, clean_slug)
                owner = claim_info.get("run_id") if claim_info else "another process"
                raise RunConflictError(f"Issue '{clean_slug}' is claimed in state.json by {owner}.")

            events_file = get_run_events_path(self.repo_root, run_id)
            checkpoint_file = get_run_checkpoint_path(self.repo_root, run_id) if clean_kind == "pipeline" else None
            log_file = get_run_log_path(self.repo_root, run_id)

            effective_chat_id = str(chat_id) if chat_id is not None else None
            if not effective_chat_id and self.client is not None:
                if self.allowed_chats:
                    effective_chat_id = str(self.allowed_chats[0])
                elif requested_by and service_config.normalize_numeric_id(requested_by, allow_negative=False):
                    effective_chat_id = str(requested_by)

            record: Dict[str, Any] = {
                "schema": 1,
                "run_id": run_id,
                "kind": clean_kind,
                "target": target_label,
                "slug": clean_slug,
                "pipeline": clean_pipeline,
                "set_vars": clean_vars,
                "overrides": clean_overrides,
                "from_stage": str(from_stage).strip() if from_stage else None,
                "resume": False,
                "auto_approve_plan": bool(auto_approve_plan),
                "seed_issue": dict(seed_issue) if seed_issue else None,
                "escalations": [],
                "status": "queued",
                "dry_run": effective_dry_run,
                "worktree": effective_wt,
                "worktree_slug": wt_slug,
                "worktree_path": None,
                "worktree_branch": None,
                "pid": None,
                "pid_token": None,
                "chat_id": effective_chat_id,
                "requested_by": str(requested_by) if requested_by is not None else None,
                "telegram_message_id": None,
                "events_file": events_file,
                "checkpoint_file": checkpoint_file,
                "log_file": log_file,
                "created_at": _utc_now_iso(),
                "started_at": None,
                "finished_at": None,
                "exit_code": None,
                "current_stage": None,
                "stages": [],
                "reason": None,
            }
            save_run_record(self.repo_root, record)
            self._sync_daemon_summary_state()
            self.log(
                f"Enqueued {clean_kind} run '{target_label}' (run_id={run_id}, "
                f"worktree={effective_wt}, concurrency={self.concurrency})"
            )

        self._supervisor_wake.set()
        if dispatch_now:
            self.step_supervisor()
            latest = self.get_run(run_id)
            if latest is not None:
                return latest
        return record

    def _preflight_run_request(
        self,
        *,
        kind: str,
        pipeline: Optional[str],
        set_vars: Mapping[str, str],
        overrides: Mapping[str, Any],
        from_stage: Optional[str],
    ) -> None:
        """Fail fast before enqueuing when an LLM run has an unset runtime or missing binary."""
        if kind == "issue":
            explicit_rt = overrides.get("runtime")
            if explicit_rt:
                resolved = service_config.OperationalDefaults(
                    runtime=str(explicit_rt).strip().lower(),
                    model=overrides.get("model"),
                    effort=overrides.get("effort"),
                    binary=service_config.resolve_runner_binary(str(explicit_rt).strip().lower()),
                )
                service_config.preflight_runtime(resolved)
                return

            profile_data = orchestration_profiles.resolve_orchestration_profile(
                repo_root=self.repo_root,
                overrides=dict(overrides) if overrides else None,
            )
            roles_map = profile_data.get("roles") or {}
            for r_name in orchestration_profiles.SUPPORTED_ROLES:
                r_cfg = roles_map.get(r_name, {}) if isinstance(roles_map, Mapping) else {}
                rt = r_cfg.get("runtime") if isinstance(r_cfg, Mapping) else None
                if rt:
                    resolved = service_config.OperationalDefaults(
                        runtime=str(rt).strip().lower(),
                        model=r_cfg.get("model"),
                        effort=r_cfg.get("effort"),
                        binary=service_config.resolve_runner_binary(str(rt).strip().lower()),
                        role=r_name,
                    )
                else:
                    resolved = service_config.resolve_operational_defaults(
                        self.repo_root,
                        role=r_name,
                        global_dir=self.global_dir,
                        service_config_path=self.service_config_path,
                        cli_overrides=overrides or None,
                    )
                service_config.preflight_runtime(resolved)
            return

        if kind == "pipeline" and pipeline:
            cfg = orchestration_profiles.resolve_pipeline_config(
                pipeline,
                repo_root=self.repo_root,
                overrides=dict(overrides) if overrides else None,
                set_vars=set_vars or None,
            )
            stages = list(cfg.get("stages") or [])
            start_idx = 0
            if from_stage:
                id_to_idx = {str(st.get("id")): i for i, st in enumerate(stages)}
                if from_stage in id_to_idx:
                    start_idx = id_to_idx[from_stage]
            for st in stages[start_idx:]:
                if str(st.get("kind")) != "agent":
                    continue
                rt = st.get("runtime")
                if not rt and (self.global_dir is not None or self.service_config_path is not None):
                    resolved = service_config.resolve_operational_defaults(
                        self.repo_root,
                        role=st.get("role"),
                        global_dir=self.global_dir,
                        service_config_path=self.service_config_path,
                        cli_overrides=overrides or None,
                    )
                else:
                    resolved = service_config.OperationalDefaults(
                        runtime=rt,
                        model=st.get("model"),
                        effort=st.get("effort"),
                        binary=service_config.resolve_runner_binary(rt),
                        role=st.get("role"),
                    )
                service_config.preflight_runtime(resolved)

    def _build_worker_command(self, rec: Mapping[str, Any]) -> List[str]:
        """Build isolated child CLI command for `along orchestrate`."""
        cmd = [sys.executable, self._along_exec_path, "orchestrate"]
        kind = str(rec.get("kind") or "issue")
        overrides = rec.get("overrides") if isinstance(rec.get("overrides"), Mapping) else {}
        events_file = str(rec.get("events_file") or "")
        run_id = str(rec.get("run_id") or "")

        if kind == "issue":
            cmd.append(str(rec["slug"]))
            if run_id:
                cmd.extend(["--run-id", run_id])
            if events_file:
                cmd.extend(["--events-file", events_file])
            if rec.get("resume"):
                cmd.append("--resume")
            if rec.get("auto_approve_plan"):
                cmd.append("--auto-approve-plan")
            if rec.get("dry_run"):
                cmd.append("--dry-run")
            rt = overrides.get("runtime")
            if rt:
                for role_flag in ("--scout", "--architect", "--implementer", "--reviewer"):
                    cmd.extend([role_flag, str(rt)])
            if overrides.get("model"):
                cmd.extend(["--model", str(overrides["model"])])
            if overrides.get("effort"):
                cmd.extend(["--effort", str(overrides["effort"])])
            if overrides.get("transport"):
                cmd.extend(["--transport", str(overrides["transport"])])
            if overrides.get("timeout") is not None:
                cmd.extend(["--timeout", str(int(overrides["timeout"]))])
            return cmd

        # Pipeline run
        cmd.append("pipeline")
        cp_file = rec.get("checkpoint_file")
        if rec.get("pipeline"):
            cmd.append(str(rec["pipeline"]))
        if rec.get("resume") and cp_file:
            cmd.append("--resume")
        if cp_file:
            cmd.extend(["--checkpoint-file", str(cp_file)])
        if rec.get("from_stage"):
            cmd.extend(["--from-stage", str(rec["from_stage"])])
        if events_file:
            cmd.extend(["--events-file", events_file])
        if run_id:
            cmd.extend(["--run-id", run_id])
        if rec.get("slug"):
            cmd.extend(["--issue", str(rec["slug"])])
        if rec.get("dry_run"):
            cmd.append("--dry-run")
        if overrides.get("runtime"):
            cmd.extend(["--runtime", str(overrides["runtime"])])
        if overrides.get("model"):
            cmd.extend(["--model", str(overrides["model"])])
        if overrides.get("effort"):
            cmd.extend(["--effort", str(overrides["effort"])])
        if overrides.get("transport"):
            cmd.extend(["--transport", str(overrides["transport"])])
        if overrides.get("timeout") is not None:
            cmd.extend(["--timeout", str(int(overrides["timeout"]))])
        set_vars = rec.get("set_vars")
        if isinstance(set_vars, Mapping):
            for k, v in set_vars.items():
                cmd.extend(["--set", f"{k}={v}"])
        return cmd

    def _spawn_worker_subprocess(
        self,
        cmd: List[str],
        cwd: str,
        log_file: str,
        extra_env: Optional[Mapping[str, str]] = None,
    ) -> subprocess.Popen:
        """Spawn isolated worker subprocess in its own process group with log redirection."""
        parent = os.path.dirname(log_file)
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(log_file, "a", encoding="utf-8", errors="replace") as log_handle:
            return subprocess.Popen(
                cmd,
                cwd=cwd,
                env=proc.child_env(dict(extra_env) if extra_env else None),
                stdin=subprocess.DEVNULL,
                stdout=log_handle,
                stderr=subprocess.STDOUT,
                **proc.spawn_group_kwargs(),
            )

    def _dispatch_queued_runs(self) -> List[str]:
        """Launch queued runs up to `self.concurrency`, enforcing worktree and issue locks."""
        started_ids: List[str] = []
        with self._queue_lock:
            records = list_run_records(self.repo_root)
            running_recs = [r for r in records if r.get("status") == "running"]
            # A worker that was asked to stop but is not reaped yet still occupies a slot.
            running_count = len({str(r.get("run_id")) for r in running_recs} | set(self._workers))
            if running_count >= self.concurrency:
                return started_ids

            queued = [r for r in records if r.get("status") == "queued"]
            # FIFO order by created_at
            queued.sort(key=lambda r: (str(r.get("created_at") or ""), str(r.get("run_id") or "")))

            for rec in queued:
                if running_count >= self.concurrency:
                    break
                rid = str(rec["run_id"])
                slug = rec.get("slug")
                # Check exclusive lock against currently running runs
                conflict = False
                for active_rec in running_recs:
                    if slug and (active_rec.get("slug") == slug or active_rec.get("worktree_slug") == slug):
                        conflict = True
                        break
                if conflict:
                    continue

                use_wt = bool(rec.get("worktree") or self.use_worktree or self.concurrency > 1)
                wt_slug = rec.get("worktree_slug") or (slug if slug else f"run-{rid}") if use_wt else None
                wt_info: Optional[worktree.WorktreeInfo] = None
                exec_cwd = self.repo_root

                try:
                    if use_wt and wt_slug:
                        wt_info = worktree.create_worktree(self.repo_root, wt_slug)
                        exec_cwd = wt_info.path
                        rec["worktree"] = True
                        rec["worktree_slug"] = wt_slug
                        rec["worktree_path"] = wt_info.path
                        rec["worktree_branch"] = wt_info.branch

                    seed = rec.get("seed_issue")
                    if seed is not None:
                        seed_path = seed.get("path") if isinstance(seed, Mapping) else None
                        seed_content = seed.get("content") if isinstance(seed, Mapping) else None
                        if (
                            not isinstance(seed_path, str)
                            or not isinstance(seed_content, str)
                            or not _SEED_ISSUE_PATH_RE.match(seed_path)
                        ):
                            rec["status"] = "failed"
                            rec["finished_at"] = _utc_now_iso()
                            rec["reason"] = "Invalid seed issue path"
                            save_run_record(self.repo_root, rec)
                            self.log(f"Failed starting run '{rid}': Invalid seed issue path", level="ERROR")
                            if rec.get("chat_id"):
                                self._send_telegram(rec["chat_id"], f"Run '{rid}' failed to start: Invalid seed issue path")
                            continue
                        target_issue_path = os.path.join(exec_cwd, *seed_path.split("/"))
                        if not os.path.exists(target_issue_path):
                            os.makedirs(os.path.dirname(target_issue_path), exist_ok=True)
                            textio.write_text(target_issue_path, seed_content, newline="\n", atomic=True)

                    esc_dir = get_run_escalation_dir(self.repo_root, rid)
                    os.makedirs(esc_dir, exist_ok=True)

                    cmd = self._build_worker_command(rec)
                    popen_obj = self._spawn_worker_subprocess(
                        cmd,
                        exec_cwd,
                        str(rec["log_file"]),
                        extra_env={
                            "ALONG_DAEMON_RUN_ID": rid,
                            "ALONG_DAEMON_RUNS_DIR": get_runs_dir(self.repo_root),
                            "ALONG_ESCALATION_DIR": esc_dir,
                        },
                    )
                except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                    rec["status"] = "failed"
                    rec["finished_at"] = _utc_now_iso()
                    rec["reason"] = f"Failed to start worker subprocess: {exc}"
                    save_run_record(self.repo_root, rec)
                    self.log(f"Failed starting run '{rid}': {exc}", level="ERROR")
                    if rec.get("chat_id"):
                        self._send_telegram(rec["chat_id"], f"Run '{rid}' failed to start: {exc}")
                    continue

                pid_tok = process_identity(popen_obj.pid)
                rec["status"] = "running"
                rec["started_at"] = rec.get("started_at") or _utc_now_iso()
                rec["pid"] = popen_obj.pid
                rec["pid_token"] = pid_tok
                save_run_record(self.repo_root, rec)

                self._workers[rid] = _WorkerHandle(
                    run_id=rid,
                    popen=popen_obj,
                    pid=popen_obj.pid,
                    pid_token=pid_tok,
                    worktree_info=wt_info,
                    worktree_slug=wt_slug,
                )
                running_count += 1
                running_recs.append(rec)
                started_ids.append(rid)
                self.log(f"Started worker subprocess PID {popen_obj.pid} for run '{rid}' ({rec.get('target')})")
                if rec.get("chat_id"):
                    self._on_run_started_notification(rec)

            self._sync_daemon_summary_state()
        return started_ids

    def _teardown_worker_worktree(self, rec: Dict[str, Any], wt_slug: Optional[str], wt_path: Optional[str]) -> None:
        """Clean up worktree according to run outcome and issue vs ad-hoc pipeline kind."""
        if not wt_slug or not wt_path or not os.path.isdir(wt_path):
            return
        status_str = str(rec.get("status") or "")
        # Keep paused worktrees intact so resuming preserves intermediate outputs
        if status_str == "needs-input":
            self.log(f"Preserving worktree '{wt_slug}' while run '{rec.get('run_id')}' is paused (needs-input)")
            return

        git_st = proc.git(["status", "--porcelain"], cwd=wt_path)
        if not git_st.ok or (git_st.stdout or "").strip():
            self.log(
                f"Worktree '{wt_slug}' has uncommitted changes (or git status failed); kept at {wt_path}",
                level="WARNING",
            )
            rec["worktree_kept"] = True
            return

        is_issue_bound = bool(rec.get("slug"))
        try:
            worktree.remove_worktree(
                self.repo_root,
                wt_slug,
                force=True,
                delete_branch=(not is_issue_bound),
            )
            if not is_issue_bound:
                eph_sess = os.path.join(repo.state_dir(self.repo_root), ".session", wt_slug)
                if os.path.isdir(eph_sess):
                    shutil.rmtree(eph_sess, ignore_errors=True)
        except (OSError, RuntimeError) as exc:
            self.log(f"Failed removing worktree '{wt_slug}': {exc}", level="WARNING")

    def _reap_workers(self) -> List[Dict[str, Any]]:
        """Check running subprocesses, finalize finished runs, and tear down clean worktrees."""
        finished: List[Dict[str, Any]] = []
        with self._queue_lock:
            for rid, handle in list(self._workers.items()):
                rc: Optional[int] = None
                exited = False
                if handle.popen is not None:
                    rc = handle.popen.poll()
                    exited = rc is not None
                else:
                    exited = not is_daemon_process(handle.pid, handle.pid_token)

                # Poll new events before finalizing
                self._poll_worker_events_locked(rid, handle)
                if not exited:
                    continue

                rec = load_run_record(self.repo_root, rid) or {"run_id": rid}
                summary = _fold_summary(handle.fold)
                if summary["stages"]:
                    rec["stages"] = summary["stages"]
                if summary["current_stage"]:
                    rec["current_stage"] = summary["current_stage"]

                term = summary.get("terminal_event")
                ni = summary.get("needs_input_event")
                if handle.cancel_requested or rec.get("status") == "cancelled":
                    final_status = "cancelled"
                    reason = rec.get("reason") or "Cancelled by operator"
                elif term and term.get("status") in ("completed", "failed", "timeout", "blocked", "dry-run"):
                    final_status = str(term["status"])
                    reason = str(term.get("detail") or "") or None
                elif (term and term.get("status") == "needs-input") or ni is not None or rc == orchestrator.EXIT_NEEDS_INPUT:
                    final_status = "needs-input"
                    reason = (
                        (ni or term or {}).get("detail")
                        or "Paused awaiting operator input"
                    )
                elif rc == 0:
                    final_status = "dry-run" if rec.get("dry_run") else "completed"
                    reason = None
                elif rc is None:
                    final_status = "interrupted"
                    reason = "Worker exited after daemon restart without final event"
                else:
                    final_status = "failed"
                    reason = f"Worker subprocess exited with code {rc}"

                rec["status"] = final_status
                rec["exit_code"] = rc
                rec["finished_at"] = _utc_now_iso()
                rec["pid"] = None
                rec["pid_token"] = None
                rec["reason"] = reason if final_status not in ("completed", "dry-run") else None

                wt_slug = handle.worktree_slug or rec.get("worktree_slug")
                wt_path = (handle.worktree_info.path if handle.worktree_info else None) or rec.get("worktree_path")
                save_run_record(self.repo_root, rec)
                if final_status == "cancelled":
                    finalize_cancelled_run(self.repo_root, rec)
                self._teardown_worker_worktree(rec, wt_slug, wt_path)
                save_run_record(self.repo_root, rec)

                self._workers.pop(rid, None)
                finished.append(rec)
                self.log(f"Run '{rid}' finished with status '{final_status}'" + (f": {reason}" if reason else ""))
                if rec.get("chat_id"):
                    self._on_run_finished_notification(rec)

            if finished:
                self._sync_daemon_summary_state()
        return finished

    def _run_context_root(self, rec: Mapping[str, Any]) -> str:
        """Return the active working root for a run (worktree when present, else repo root)."""
        wt_path = rec.get("worktree_path")
        if wt_path and os.path.isdir(str(wt_path)):
            return str(wt_path)
        return self.repo_root

    def _collect_interactions(self, rec: Mapping[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        """Collect pending tool escalations and open question files for a run."""
        rid = str(rec.get("run_id") or "")
        pending_esc: List[Dict[str, Any]] = []
        if rid:
            try:
                esc_dir = get_run_escalation_dir(self.repo_root, rid)
                for item in escalation.list_escalations(esc_dir):
                    if item.get("state") == "pending" and item.get("kind") == "tool":
                        pending_esc.append(item)
            except ValueError:
                pass
        open_qs: List[Dict[str, Any]] = []
        if rec.get("status") == "needs-input" and rec.get("slug"):
            ctx_root = self._run_context_root(rec)
            for q in handoff.list_questions(ctx_root, str(rec["slug"]), status="open"):
                open_qs.append({
                    "id": q.get("id"),
                    "question": q.get("question"),
                    "options": list(q.get("options") or []),
                    "recommended": q.get("recommended"),
                })
        return {"escalations": pending_esc, "questions": open_qs}

    def _sync_escalation_history(self, rec: Dict[str, Any]) -> bool:
        """Append resolved escalation records from disk into `rec['escalations']`."""
        rid = str(rec.get("run_id") or "")
        if not rid:
            return False
        try:
            esc_dir = get_run_escalation_dir(self.repo_root, rid)
            items = escalation.list_escalations(esc_dir)
        except ValueError:
            return False
        history = rec.get("escalations")
        if not isinstance(history, list):
            history = []
            rec["escalations"] = history
        seen = {
            str(entry.get("req_id") or "")
            for entry in history
            if isinstance(entry, Mapping) and entry.get("req_id")
        }
        changed = False
        for item in items:
            state = str(item.get("state") or "")
            if state == "pending":
                continue
            req_id = str(item.get("req_id") or "")
            if not req_id or req_id in seen:
                continue
            dec = item.get("decision_record") if isinstance(item.get("decision_record"), Mapping) else {}
            outcome = "timeout" if state == "expired" else state
            by = _format_decision_by(dec) if dec else "system"
            at = dec.get("decided_at") if dec else item.get("expires_at")
            history.append({
                "req_id": req_id,
                "op_type": str(item.get("op_type") or ""),
                "tool_name": str(item.get("tool_name") or ""),
                "outcome": outcome,
                "by": by,
                "at": at,
            })
            seen.add(req_id)
            changed = True
        return changed

    def _send_card(
        self,
        rec: Dict[str, Any],
        *,
        events: Optional[Sequence[Mapping[str, Any]]] = None,
        force: bool = False,
    ) -> None:
        """Send or update a run's Live Status Card with current interactions and keyboard."""
        if self.chat_gateway is None or not rec.get("chat_id"):
            return
        interactions = self._collect_interactions(rec)
        changed = self._sync_escalation_history(rec)
        markup = gateway_actions.build_interaction_keyboard(str(rec.get("run_id") or ""), interactions)
        before_mid = rec.get("telegram_message_id")
        self.chat_gateway.send_or_update_run_card(
            rec,
            events=events,
            force=force or changed,
            reply_markup=markup,
            interactions=interactions,
        )
        if rec.get("telegram_message_id") != before_mid or changed:
            save_run_record(self.repo_root, rec)

    def _poll_worker_events_locked(self, rid: str, handle: _WorkerHandle) -> None:
        """Read newly appended `.events.jsonl` lines for a running worker and update record/cards.

        Incremental: reads from the cached byte offset and folds only the new events into the
        handle's summary; interaction state is checked on every tick so escalations surface fast.
        """
        cur_rec = load_run_record(self.repo_root, rid)
        if cur_rec is not None and handle.events_path is None:
            handle.events_path = str(cur_rec.get("events_file") or "")
        if cur_rec is not None and cur_rec.get("chat_id"):
            interactions = self._collect_interactions(cur_rec)
            fp = hashlib.sha256(
                json.dumps(interactions, sort_keys=True, default=str).encode("utf-8")
            ).hexdigest()
            if fp != handle.interaction_fp:
                handle.interaction_fp = fp
                self._send_card(cur_rec, force=True)
        if not handle.events_path:
            return
        new_events, new_offset = read_run_events(handle.events_path, handle.events_offset)
        if not new_events:
            return
        handle.events_offset = new_offset
        _fold_events(handle.fold, new_events)
        rec = load_run_record(self.repo_root, rid)
        if not rec:
            return
        summary = _fold_summary(handle.fold)
        rec["stages"] = summary["stages"]
        if summary["current_stage"]:
            rec["current_stage"] = summary["current_stage"]
        save_run_record(self.repo_root, rec)
        if rec.get("chat_id"):
            self._on_run_events_notification(rec, new_events)

    def _on_run_started_notification(self, rec: Dict[str, Any]) -> None:
        """Send initial Live Status Card for a started run."""
        if self.chat_gateway is not None:
            self._send_card(rec, force=True)
            return
        target = rec.get("target") or rec.get("slug") or rec.get("run_id")
        self._send_telegram(rec["chat_id"], f"Starting execution for '{target}' (run: {rec['run_id']})...")

    def _on_run_events_notification(self, rec: Dict[str, Any], new_events: List[Dict[str, Any]]) -> None:
        """Update Live Status Card from incremental `.events.jsonl` events."""
        if self.chat_gateway is None:
            return
        force = any(ev.get("event") in ("needs_input", "run_finished") for ev in new_events)
        self._send_card(rec, events=new_events, force=force)

    def _on_run_finished_notification(self, rec: Dict[str, Any]) -> None:
        """Flush terminal Live Status Card immediately on completion, pause, or failure."""
        if self.chat_gateway is not None:
            self._send_card(rec, force=True)
            return
        target = rec.get("target") or rec.get("slug") or rec.get("run_id")
        st = rec.get("status")
        reason = rec.get("reason")
        if st == "completed":
            self._send_telegram(rec["chat_id"], f"Run '{target}' ({rec['run_id']}) completed successfully.")
        elif st == "needs-input":
            self._send_telegram(
                rec["chat_id"],
                f"Run '{target}' ({rec['run_id']}) paused: awaiting operator input."
                + (f" Reason: {reason}." if reason else ""),
            )
        else:
            self._send_telegram(
                rec["chat_id"],
                f"Run '{target}' ({rec['run_id']}) finished: {st}"
                + (f" ({reason})" if reason else ""),
            )

    def reconcile_orphans(self) -> List[Dict[str, Any]]:
        """Reconcile any runs marked `running` on disk whose daemon crashed or restarted."""
        with self._queue_lock:
            reconciled = reconcile_orphaned_runs(
                self.repo_root,
                active_run_ids=list(self._workers.keys()),
            )
            # Attach monitor handles for any genuinely live post-restart orphans
            for rec in list_run_records(self.repo_root, status="running"):
                rid = str(rec.get("run_id") or "")
                if rid and rid not in self._workers:
                    pid = rec.get("pid")
                    pid_tok = rec.get("pid_token")
                    if is_daemon_process(pid, pid_tok):
                        self._workers[rid] = _WorkerHandle(
                            run_id=rid,
                            popen=None,
                            pid=pid,
                            pid_token=pid_tok,
                            worktree_slug=rec.get("worktree_slug"),
                        )
            self._sync_daemon_summary_state()
            return reconciled

    def step_supervisor(self) -> Dict[str, Any]:
        """Execute one non-blocking supervisor tick (poll events, reap finished, dispatch queued)."""
        with self._queue_lock:
            for rid, handle in list(self._workers.items()):
                self._poll_worker_events_locked(rid, handle)
            finished = self._reap_workers()
            started = self._dispatch_queued_runs()
            return {"started": started, "finished": [r["run_id"] for r in finished]}

    def stop_run(self, run_id: str) -> Dict[str, Any]:
        """Cancel a queued run or kill an active subprocess worker tree cleanly.

        Flags and snapshots state under `_queue_lock`, kills processes outside it (a kill can
        block for seconds), then finalizes under the lock: status, the missing `run_finished`
        event and the issue claim.
        """
        with self._queue_lock:
            rec = load_run_record(self.repo_root, run_id)
            if rec is None:
                raise RunNotFoundError(f"Run '{run_id}' not found")

            cur_status = str(rec.get("status") or "")
            if cur_status == "queued":
                rec["status"] = "cancelled"
                rec["finished_at"] = _utc_now_iso()
                rec["reason"] = "Cancelled before execution started"
                save_run_record(self.repo_root, rec)
                self._sync_daemon_summary_state()
                return rec

            if cur_status != "running":
                raise RunConflictError(f"Run '{run_id}' is '{cur_status}' and cannot be stopped.")

            handle = self._workers.get(run_id)
            tracked = handle is not None
            if handle is not None:
                handle.cancel_requested = True
                kill_target: Any = handle.popen if handle.popen is not None else handle.pid
                verified = handle.popen is not None or is_daemon_process(handle.pid, handle.pid_token)
            else:
                kill_target = rec.get("pid")
                verified = is_daemon_process(rec.get("pid"), rec.get("pid_token"))

        # Kills run outside the lock; only an identity-verified PID is ever signalled.
        if kill_target and verified:
            proc.kill_process_tree(kill_target, grace=3.0)
        kill_agent_from_sidecar(self.repo_root, run_id)

        with self._queue_lock:
            rec = load_run_record(self.repo_root, run_id) or rec
            if str(rec.get("status") or "") == "running":
                if tracked or verified:
                    rec["status"] = "cancelled"
                    rec["reason"] = "Cancelled by operator"
                else:
                    rec["status"] = "interrupted"
                    rec["reason"] = "Worker process already exited or PID identity mismatch"
                rec["pid"] = None
                rec["pid_token"] = None
                rec["finished_at"] = rec.get("finished_at") or _utc_now_iso()
                save_run_record(self.repo_root, rec)
            if rec.get("status") == "cancelled":
                finalize_cancelled_run(self.repo_root, rec)
            else:
                release_run_claim(self.repo_root, rec)
            if tracked:
                self._reap_workers()
                return load_run_record(self.repo_root, run_id) or rec
            self._teardown_worker_worktree(rec, rec.get("worktree_slug"), rec.get("worktree_path"))
            save_run_record(self.repo_root, rec)
            self._sync_daemon_summary_state()
            return rec

    def resume_run(
        self,
        run_id: str,
        *,
        from_stage: Optional[str] = None,
        answer: Optional[str] = None,
        set_vars: Optional[Mapping[str, Any]] = None,
        dispatch_now: bool = True,
    ) -> Dict[str, Any]:
        """Resume a paused `needs-input` (or `interrupted`/`failed`) run without repeating finished stages."""
        with self._queue_lock:
            rec = load_run_record(self.repo_root, run_id)
            if rec is None:
                raise RunNotFoundError(f"Run '{run_id}' not found")

            cur_status = str(rec.get("status") or "")
            if cur_status not in ("needs-input", "interrupted", "failed"):
                raise RunConflictError(f"Run '{run_id}' is '{cur_status}' and cannot be resumed.")

            if str(rec.get("kind") or "") == "pipeline" and cur_status in ("interrupted", "failed"):
                cp_path = str(rec.get("checkpoint_file") or get_run_checkpoint_path(self.repo_root, run_id))
                if not os.path.isfile(cp_path):
                    raise RunConflictError(
                        f"Run '{run_id}' ({cur_status}) cannot be resumed: its checkpoint file '{cp_path}' "
                        "is missing. Start a new run instead."
                    )

            slug = rec.get("slug")
            conflict = self._active_issue_or_branch_conflicts(slug=slug, exclude_run_id=run_id)
            if conflict:
                raise RunConflictError(conflict)

            if answer and slug:
                target_root = self._run_context_root(rec)
                for q in handoff.list_questions(target_root, str(slug), status="open"):
                    handoff.answer_question(target_root, str(slug), str(q["id"]), str(answer), answered_by="operator")

            if set_vars:
                merged_vars = dict(rec.get("set_vars") or {})
                for k, v in set_vars.items():
                    merged_vars[str(k)] = "" if v is None else str(v)
                rec["set_vars"] = merged_vars

            if from_stage and str(from_stage).strip():
                rec["from_stage"] = str(from_stage).strip()
            rec["resume"] = True
            rec["status"] = "queued"
            rec["finished_at"] = None
            rec["exit_code"] = None
            rec["pid"] = None
            rec["pid_token"] = None
            rec["reason"] = None
            save_run_record(self.repo_root, rec)
            self._sync_daemon_summary_state()
            self.log(f"Queued resume for run '{run_id}' (from_stage={rec.get('from_stage')})")

        self._supervisor_wake.set()
        if dispatch_now:
            self.step_supervisor()
            latest = self.get_run(run_id)
            if latest is not None:
                return latest
        return rec

    def _supervisor_loop(self) -> None:
        """Background worker pool supervisor loop."""
        while not self._stop_requested:
            try:
                self.step_supervisor()
            except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
                self.log(f"Supervisor tick error: {exc}", level="ERROR")
            self._supervisor_wake.wait(0.25)
            self._supervisor_wake.clear()

    def start_supervisor(self) -> None:
        """Start the background worker pool supervisor thread if not already running."""
        if self._supervisor_thread is not None and self._supervisor_thread.is_alive():
            return
        self.reconcile_orphans()
        self._supervisor_thread = threading.Thread(
            target=self._supervisor_loop,
            name="along-daemon-supervisor",
            daemon=True,
        )
        self._supervisor_thread.start()

    def stop_supervisor(self) -> None:
        """Stop supervisor thread and terminate/wait on active worker subprocesses."""
        self.request_stop()
        sup = self._supervisor_thread
        if sup is not None and sup.is_alive():
            sup.join(timeout=max(2.0, self.stop_grace_seconds))
        with self._queue_lock:
            active_handles = list(self._workers.items())
        if active_handles:
            deadline = time.monotonic() + self.stop_grace_seconds
            while time.monotonic() < deadline:
                self._reap_workers()
                with self._queue_lock:
                    if not self._workers:
                        break
                time.sleep(0.1)
            with self._queue_lock:
                remaining = list(self._workers.items())
            for rid, handle in remaining:
                target = handle.popen if handle.popen is not None else handle.pid
                if target and (handle.popen is not None or is_daemon_process(handle.pid, handle.pid_token)):
                    self.log(f"Terminating active worker for run '{rid}' at shutdown...", level="WARNING")
                    proc.kill_process_tree(target, grace=2.0)
                kill_agent_from_sidecar(self.repo_root, rid)
                with self._queue_lock:
                    rec = load_run_record(self.repo_root, rid)
                    if rec and rec.get("status") == "running":
                        rec["status"] = "interrupted"
                        rec["finished_at"] = _utc_now_iso()
                        rec["pid"] = None
                        rec["pid_token"] = None
                        rec["reason"] = "Interrupted during daemon shutdown"
                        save_run_record(self.repo_root, rec)
                        release_run_claim(self.repo_root, rec)
                    self._workers.pop(rid, None)
            with self._queue_lock:
                self._sync_daemon_summary_state()

    def handle_task_command(
        self,
        chat_id: Union[int, str],
        slug: Optional[str],
        *,
        user_id: Any = None,
        username: Optional[str] = None,
        is_run: bool = False,
    ) -> None:
        """Handle /task or /run command to dispatch execution or create a Telegram issue."""
        if not slug or not str(slug).strip():
            self._send_telegram(chat_id, "Error: Missing issue slug. Usage: /task <slug> or /run <slug>")
            return

        actor_id = str(user_id if user_id is not None else chat_id)
        raw_arg = str(slug).strip()
        auto_approve_plan = False

        if is_run:
            tokens = raw_arg.split()
            filtered: List[str] = []
            for tok in tokens:
                if tok == "--auto-approve-plan":
                    auto_approve_plan = True
                else:
                    filtered.append(tok)
            if len(filtered) != 1:
                self._send_telegram(chat_id, "Error: Usage: /run <slug> [--auto-approve-plan]")
                return
            clean_slug = filtered[0].strip()
        elif self._legacy_inline_mode:
            try:
                req = gateway_actions.parse_task_args(raw_arg)
            except ValueError as exc:
                self._send_telegram(chat_id, str(exc))
                return
            if req.title is not None:
                self._send_telegram(chat_id, "Creating issues from Telegram needs the worker pool.")
                return
            clean_slug = str(req.slug or "").strip()
            auto_approve_plan = req.auto_approve_plan
        else:
            try:
                req = gateway_actions.parse_task_args(raw_arg)
            except ValueError as exc:
                self._send_telegram(chat_id, str(exc))
                return
            auto_approve_plan = req.auto_approve_plan
            if req.title is not None:
                today = entities.today_iso()
                active_slugs = {
                    str(r.get("slug"))
                    for r in self.list_runs()
                    if r.get("status") in ACTIVE_RUN_STATUSES and r.get("slug")
                }

                def _exists(cand: str) -> bool:
                    return cand in active_slugs or entities.find_issue_by_slug(self.repo_root, cand) is not None

                new_slug = gateway_actions.derive_remote_slug(
                    req.title,
                    exists=_exists,
                    today=today,
                    token=uuid.uuid4().hex[:4],
                )
                milestone = entities.resolve_in_progress_milestone(self.repo_root)
                rel_path, content = gateway_actions.render_remote_issue(
                    title=req.title,
                    slug=new_slug,
                    itype=req.itype,
                    priority=req.priority,
                    requested_by=actor_id,
                    today=today,
                    milestone=milestone,
                    protocol_version=CURRENT_PROTOCOL_VERSION,
                )
                try:
                    rec = self.enqueue_run(
                        kind="issue",
                        slug=new_slug,
                        chat_id=chat_id,
                        requested_by=actor_id,
                        auto_approve_plan=auto_approve_plan,
                        seed_issue={"path": rel_path, "content": content},
                        dispatch_now=True,
                    )
                    reply = f"Created {req.itype}--{new_slug} and queued run {rec['run_id']}."
                    if rec.get("worktree"):
                        reply += f" The issue file lives on branch along/{new_slug}."
                    self._send_telegram(chat_id, reply)
                except (RunConflictError, ValueError) as exc:
                    self.log(f"Rejected remote task creation for '{new_slug}': {exc}", level="WARNING")
                    self._send_telegram(chat_id, str(exc))
                return

            clean_slug = str(req.slug or "").strip()
            if not _SAFE_SLUG_RE.match(clean_slug):
                self._send_telegram(chat_id, f"Error: Invalid slug '{clean_slug}'. Use only alphanumeric characters, hyphens, and underscores.")
                return
            if entities.find_issue_by_slug(self.repo_root, clean_slug) is None:
                self._send_telegram(
                    chat_id,
                    f"No issue '{clean_slug}'. To create one, quote the title: /task \"<title>\"",
                )
                return

        # Security sanitization on slug: only standard alphanumeric, hyphens, underscores
        if not _SAFE_SLUG_RE.match(clean_slug):
            self._send_telegram(chat_id, f"Error: Invalid slug '{clean_slug}'. Use only alphanumeric characters, hyphens, and underscores.")
            return

        if not self._legacy_inline_mode:
            try:
                rec = self.enqueue_run(
                    kind="issue",
                    slug=clean_slug,
                    chat_id=chat_id,
                    requested_by=actor_id,
                    auto_approve_plan=auto_approve_plan,
                    dispatch_now=True,
                )
                if rec.get("status") == "queued":
                    self._send_telegram(chat_id, f"Queued issue '{clean_slug}' (run: {rec['run_id']}).")
            except (RunConflictError, ValueError) as exc:
                self.log(f"Rejected dispatch for '{clean_slug}': {exc}", level="WARNING")
                self._send_telegram(chat_id, str(exc))
            return

        with self._task_lock:
            # 1. Single concurrency enforcement: Check if daemon is currently executing a task
            if self.current_task is not None:
                self.log(f"Rejected dispatch for '{clean_slug}': daemon is busy with '{self.current_task}'", level="WARNING")
                self._send_telegram(
                    chat_id,
                    f"Runner busy: currently executing task '{self.current_task}'. Only one task runs at a time per repository.",
                )
                return

            # 2. Check if issue is already claimed by another runner in state.json
            if handoff.is_claim_active(self.repo_root, clean_slug) and not self.dry_run:
                claim_info = handoff.get_claim(self.repo_root, clean_slug)
                owner = claim_info.get("run_id") if claim_info else "another process"
                self.log(f"Rejected dispatch for '{clean_slug}': already claimed by {owner} in state.json", level="WARNING")
                self._send_telegram(
                    chat_id,
                    f"Task '{clean_slug}' is currently claimed in state.json by {owner}. Handoff claim active.",
                )
                return

            # 3. Dispatch execution
            self.current_task = clean_slug
            run_id = f"vps-{int(time.time())}"
            self.current_run_id = run_id
            self._task_chat = chat_id

        # Update daemon state
        self._update_daemon_state(status="busy", current_task=clean_slug, current_run_id=run_id)

        self.log(f"Dispatched execution for task '{clean_slug}' (run_id: {run_id}, worktree: {self.use_worktree})...")
        self._send_telegram(chat_id, f"Starting execution for issue '{clean_slug}' (run: {run_id})...")

        if self._async_tasks:
            # Off the poll loop, so /status, busy replies and SIGTERM work during a run.
            # [bug--runner-daemon-lifecycle-safety] REQ-6
            self._worker = threading.Thread(
                target=self._execute_task, args=(chat_id, clean_slug, run_id),
                name=f"along-task-{clean_slug}", daemon=True,
            )
            self._worker.start()
        else:
            self._execute_task(chat_id, clean_slug, run_id)

    def handle_pipeline_command(self, chat_id: Union[int, str], user_id: Union[int, str, None], arg: Optional[str]) -> None:
        """Handle /pipeline <template_or_path> [--issue <slug>] [KEY=VAL ...] via Telegram."""
        if not arg:
            self._send_telegram(chat_id, "Usage: /pipeline <name_or_path> [--issue <slug>] [KEY=VAL ...]")
            return
        tokens = arg.split()
        target = tokens[0]
        issue_slug: Optional[str] = None
        set_vars: Dict[str, str] = {}
        i = 1
        while i < len(tokens):
            tok = tokens[i]
            if tok == "--issue" and i + 1 < len(tokens):
                issue_slug = tokens[i + 1]
                i += 2
            elif "=" in tok:
                k, v = tok.split("=", 1)
                if k.strip():
                    set_vars[k.strip()] = v
                i += 1
            else:
                i += 1
        try:
            rec = self.enqueue_run(
                kind="pipeline",
                pipeline=target,
                slug=issue_slug,
                set_vars=set_vars or None,
                chat_id=chat_id,
                requested_by=str(user_id) if user_id is not None else str(chat_id),
                dispatch_now=True,
            )
            if rec.get("status") == "queued":
                self._send_telegram(chat_id, f"Queued pipeline '{target}' (run: {rec['run_id']}).")
        except (RunConflictError, ValueError) as exc:
            self._send_telegram(chat_id, str(exc))

    def handle_stop_command(self, chat_id: Union[int, str], arg: Optional[str]) -> None:
        """Handle /stop [run_id] via Telegram."""
        target_id = (arg or "").strip()
        if not target_id:
            active = [r for r in self.list_runs() if r.get("status") in ACTIVE_RUN_STATUSES]
            if len(active) == 1:
                target_id = str(active[0]["run_id"])
            elif not active:
                self._send_telegram(chat_id, "No active or queued runs to stop.")
                return
            else:
                ids = ", ".join(str(r["run_id"]) for r in active)
                self._send_telegram(chat_id, f"Multiple active runs ({ids}). Specify: /stop <run_id>")
                return
        try:
            rec = self.stop_run(target_id)
            self._send_telegram(chat_id, f"Run '{target_id}' status: {rec.get('status')}.")
        except (RunNotFoundError, RunConflictError, ValueError) as exc:
            self._send_telegram(chat_id, str(exc))

    def handle_resume_command(self, chat_id: Union[int, str], arg: Optional[str]) -> None:
        """Handle /resume <run_id> [from_stage] via Telegram."""
        if not arg:
            self._send_telegram(chat_id, "Usage: /resume <run_id> [from_stage]")
            return
        parts = arg.split(None, 1)
        target_id = parts[0].strip()
        from_stage = parts[1].strip() if len(parts) > 1 else None
        try:
            rec = self.resume_run(target_id, from_stage=from_stage, dispatch_now=True)
            self._send_telegram(chat_id, f"Resuming run '{target_id}' (status: {rec.get('status')}).")
        except (RunNotFoundError, RunConflictError, ValueError) as exc:
            self._send_telegram(chat_id, str(exc))

    def _answer_callback(self, cq_id: str, text: str, alert: bool) -> None:
        """Acknowledge a Telegram callback query if the client supports it."""
        if not cq_id or self.client is None:
            return
        fn = getattr(self.client, "answer_callback_query", None)
        if not callable(fn):
            return
        try:
            fn(cq_id, text=text, show_alert=alert)
        except (OSError, ValueError, RuntimeError) as exc:
            self.log(f"Failed answering callback query {cq_id}: {exc}", level="WARNING")

    def _decide_escalation(
        self,
        req_id: str,
        *,
        approve: bool,
        user_id: Any,
        username: Optional[str],
    ) -> Tuple[str, bool]:
        """Resolve a pending escalation request exclusively via its decision file."""
        target_rec: Optional[Dict[str, Any]] = None
        target_dir = ""
        for rec in self.list_runs(status="running"):
            rid = str(rec.get("run_id") or "")
            if not rid:
                continue
            try:
                esc_dir = get_run_escalation_dir(self.repo_root, rid)
            except ValueError:
                continue
            if os.path.isfile(os.path.join(esc_dir, f"{req_id}.request.json")):
                target_rec = rec
                target_dir = esc_dir
                break

        if target_rec is None:
            return "Request not found or its run has finished.", True

        for item in escalation.list_escalations(target_dir):
            if str(item.get("req_id") or "") != req_id:
                continue
            state = str(item.get("state") or "")
            if state in ("approved", "rejected"):
                dec = item.get("decision_record") if isinstance(item.get("decision_record"), Mapping) else {}
                return f"Decision already recorded by {_format_decision_by(dec)}.", True
            if state == "expired":
                return "Request expired; the action was denied.", True
            if state == "withdrawn":
                return "Request was withdrawn.", True
            break

        decision = "approve" if approve else "reject"
        ok, record = escalation.write_escalation_decision(
            target_dir,
            req_id,
            decision,
            user_id=str(user_id),
            username=username,
        )
        if not ok:
            return f"Decision already recorded by {_format_decision_by(record)}.", True

        by = _format_decision_by(record)
        verdict = "approved" if approve else "rejected"
        self.log(f"Escalation {req_id} {verdict} by {by} (run {target_rec['run_id']})")
        self._send_card(target_rec, force=True)
        return ("Approved." if approve else "Rejected.", False)

    def _apply_question_answer(
        self,
        rec: Dict[str, Any],
        qid: str,
        answer: str,
        *,
        by: str,
    ) -> str:
        """Write an answer to a question file and resume the run once no open questions remain."""
        run_id = str(rec.get("run_id") or "")
        slug = str(rec.get("slug") or "")
        ctx_root = self._run_context_root(rec)
        handoff.answer_question(ctx_root, slug, qid, answer, answered_by=by)
        remaining = handoff.list_questions(ctx_root, slug, status="open")
        if remaining:
            self._send_card(rec, force=True)
            return f"Answer recorded; {len(remaining)} question(s) left."
        try:
            self.resume_run(run_id, dispatch_now=True)
            return f"Answer recorded; run {run_id} resumed."
        except (RunNotFoundError, RunConflictError, ValueError) as exc:
            return f"Answer recorded; resume failed: {exc}"

    def _answer_question_option(
        self,
        run_id: str,
        qid: str,
        index: int,
        *,
        user_id: Any,
        username: Optional[str],
    ) -> Tuple[str, bool]:
        """Answer an open question from a Telegram inline option button callback."""
        rec = load_run_record(self.repo_root, run_id)
        if rec is None:
            return "Run not found.", True
        status = str(rec.get("status") or "")
        if status != "needs-input":
            return f"Run {run_id} is {status}; nothing to answer.", True
        slug = str(rec.get("slug") or "")
        if not slug:
            return "Question not found.", True
        ctx_root = self._run_context_root(rec)
        try:
            q = handoff.load_question(ctx_root, slug, qid)
        except ValueError:
            q = None
        if q is None:
            return "Question not found.", True
        if q.get("status") == "answered":
            return f"Already answered by {q.get('answered_by') or 'operator'}.", True
        opts = q.get("options") if isinstance(q.get("options"), list) else []
        if index < 1 or index > len(opts):
            return "Unknown option.", True
        clean_user = str(username).lstrip("@") if username else ""
        label = f"telegram:@{clean_user}" if clean_user else f"telegram:{user_id}"
        return self._apply_question_answer(rec, qid, str(opts[index - 1]), by=label), False

    def handle_callback_query(self, cq: Mapping[str, Any]) -> None:
        """Handle an incoming Telegram `callback_query` with strict sender authorization."""
        cq_id = str(cq.get("id") or "")
        sender = cq.get("from") if isinstance(cq.get("from"), Mapping) else {}
        user_id = sender.get("id")
        username = sender.get("username")
        msg = cq.get("message") if isinstance(cq.get("message"), Mapping) else {}
        chat = msg.get("chat") if isinstance(msg.get("chat"), Mapping) else {}
        chat_id = chat.get("id")
        data = str(cq.get("data") or "")

        if not is_sender_authorized(self.allowed_chats, chat_id, user_id, operators=self.operators):
            self.log(
                f"Unauthorized callback rejected from chat_id={chat_id}, user_id={user_id}",
                level="WARNING",
            )
            self._answer_callback(cq_id, "Access denied: unauthorized sender ID.", True)
            return

        decoded = gateway_actions.decode_callback(data)
        if decoded is None:
            self._answer_callback(cq_id, "Unknown or expired button.", True)
            return

        action, parts = decoded
        if action == gateway_actions.ACTION_ESC_APPROVE:
            text, alert = self._decide_escalation(parts[0], approve=True, user_id=user_id, username=username)
        elif action == gateway_actions.ACTION_ESC_REJECT:
            text, alert = self._decide_escalation(parts[0], approve=False, user_id=user_id, username=username)
        else:
            text, alert = self._answer_question_option(
                parts[0],
                parts[1],
                int(parts[2]),
                user_id=user_id,
                username=username,
            )
        self._answer_callback(cq_id, text, alert)

    def handle_answer_command(
        self,
        chat_id: Union[int, str],
        user_id: Any,
        username: Optional[str],
        arg: Optional[str],
    ) -> None:
        """Handle `/answer <run_id> [<qid>] <text>` via Telegram."""
        raw = str(arg or "").strip()
        tokens = raw.split()
        if len(tokens) < 2:
            self._send_telegram(chat_id, "Usage: /answer <run_id> [<qid>] <text>")
            return

        run_id, rest = raw.split(None, 1)
        rec = load_run_record(self.repo_root, run_id)
        if rec is None:
            self._send_telegram(chat_id, "Run not found.")
            return
        status = str(rec.get("status") or "")
        if status != "needs-input":
            self._send_telegram(chat_id, f"Run {run_id} is {status}; nothing to answer.")
            return
        slug = str(rec.get("slug") or "")
        if not slug:
            self._send_telegram(chat_id, f"No open question for run {run_id}.")
            return
        ctx_root = self._run_context_root(rec)

        if len(tokens) >= 3 and _QUESTION_ID_RE.match(tokens[1]):
            qid = tokens[1]
            answer_text = rest.split(None, 1)[1].strip()
            try:
                q = handoff.load_question(ctx_root, slug, qid)
            except ValueError:
                q = None
            if q is None:
                self._send_telegram(chat_id, "Question not found.")
                return
            if q.get("status") == "answered":
                self._send_telegram(chat_id, f"Already answered by {q.get('answered_by') or 'operator'}.")
                return
        else:
            answer_text = rest.strip()
            open_qs = handoff.list_questions(ctx_root, slug, status="open")
            if not open_qs:
                self._send_telegram(chat_id, f"No open question for run {run_id}.")
                return
            if len(open_qs) > 1:
                ids = ", ".join(str(q.get("id")) for q in open_qs)
                self._send_telegram(chat_id, f"Several open questions ({ids}): /answer {run_id} <qid> <text>")
                return
            qid = str(open_qs[0]["id"])

        clean_user = str(username).lstrip("@") if username else ""
        label = f"telegram:@{clean_user}" if clean_user else f"telegram:{user_id}"
        self._send_telegram(chat_id, self._apply_question_answer(rec, qid, answer_text, by=label))

    def _teardown_worktree(self, chat_id: Union[int, str], slug: str, wt_info: Any) -> None:
        """Remove a clean worktree, keep its branch; keep a dirty worktree whole.

        The branch holds the run's commits and nothing has merged it yet.
        [bug--runner-daemon-lifecycle-safety] REQ-1
        """
        status = proc.git(["status", "--porcelain"], cwd=wt_info.path)
        if not status.ok or (status.stdout or "").strip():
            self.log(f"Worktree for '{slug}' has uncommitted changes (or git status failed); kept at {wt_info.path}",
                     level="WARNING")
            self._send_telegram(chat_id, f"Worktree for '{slug}' has uncommitted changes and was kept at "
                                         f"{wt_info.path} (branch {wt_info.branch}).")
            return
        self.log(f"Tearing down isolated worktree for '{slug}' (keeping branch {wt_info.branch})...")
        try:
            worktree.remove_worktree(self.repo_root, slug, force=True, delete_branch=False)
        except (OSError, RuntimeError) as wt_err:
            self.log(f"Failed to remove worktree for '{slug}': {wt_err}", level="WARNING")
        self._send_telegram(chat_id, f"Work for '{slug}' is on branch {wt_info.branch}.")

    def _execute_task(self, chat_id: Union[int, str], clean_slug: str, run_id: str) -> None:
        """Run one dispatched task to its end and return the runner to idle."""
        exec_root = self.repo_root
        wt_info = None

        try:
            if self.use_worktree:
                self.log(f"Creating isolated worktree for '{clean_slug}'...")
                wt_info = worktree.create_worktree(self.repo_root, clean_slug)
                exec_root = wt_info.path
                self.log(f"Isolated worktree created at {exec_root}")

            # Run orchestration
            res = self.orchestrator_fn(
                repo_root=exec_root,
                slug=clean_slug,
                dry_run=self.dry_run,
            )

            status_out = res.get("status", "unknown") if isinstance(res, dict) else "completed"
            if status_out == "completed":
                self.log(f"Task '{clean_slug}' completed successfully.")
                self._send_telegram(chat_id, f"Task '{clean_slug}' completed successfully.")
            elif status_out == "needs-input":
                reason = res.get("reason") if isinstance(res, dict) else None
                self.log(f"Task '{clean_slug}' paused: needs operator input." + (f" {reason}" if reason else ""))
                self._send_telegram(chat_id, f"Task '{clean_slug}' paused: awaiting operator input."
                                    + (f" Reason: {reason}." if reason else ""))
            elif status_out == "blocked":
                reason = res.get("reason", "unknown") if isinstance(res, dict) else ""
                self.log(f"Task '{clean_slug}' blocked: {reason}", level="WARNING")
                self._send_telegram(chat_id, f"Task '{clean_slug}' blocked: {reason}")
            elif status_out == "timeout":
                self.log(f"Task '{clean_slug}' timed out.", level="ERROR")
                self._send_telegram(chat_id, f"Task '{clean_slug}' timed out.")
            elif status_out == "dry-run":
                phases = ", ".join(str(p.get("phase")) for p in res.get("phases", [])) if isinstance(res, dict) else ""
                self.log(f"Dry run for '{clean_slug}': {phases}")
                self._send_telegram(chat_id, f"Dry run for '{clean_slug}' (nothing changed): {phases}")
            else:
                reason = res.get("reason", status_out) if isinstance(res, dict) else status_out
                self.log(f"Task '{clean_slug}' finished with status '{status_out}': {reason}", level="WARNING")
                self._send_telegram(chat_id, f"Task '{clean_slug}' finished: {status_out} ({reason})")

        except (RuntimeError, OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError) as exc:
            self.log(f"Unhandled error during task execution for '{clean_slug}': {exc}", level="ERROR")
            self._send_telegram(chat_id, f"Error during execution of task '{clean_slug}': {exc}")
        finally:
            if wt_info is not None:
                self._teardown_worktree(chat_id, clean_slug, wt_info)

            with self._task_lock:
                self.current_task = None
                self.current_run_id = None
                self._task_chat = None
            self._update_daemon_state(status="idle", current_task=None, current_run_id=None)
            self.log(f"Runner returned to idle state.")

    def process_update(self, update: Dict[str, Any]) -> None:
        """Process a single Telegram update with authorization filtering."""
        cq = update.get("callback_query")
        if isinstance(cq, dict):
            self.handle_callback_query(cq)
            return

        msg = update.get("message")
        if not isinstance(msg, dict):
            return

        chat = msg.get("chat", {})
        sender = msg.get("from", {})
        chat_id = chat.get("id")
        user_id = sender.get("id")
        username = sender.get("username")
        text = msg.get("text", "")

        # Authorization filter
        if not is_sender_authorized(self.allowed_chats, chat_id, user_id, operators=self.operators):
            self.log(
                f"Unauthorized ingress attempt rejected from chat_id={chat_id}, user_id={user_id}",
                level="WARNING",
            )
            if chat_id:
                self._send_telegram(chat_id, "Access denied: unauthorized sender ID.")
            return

        cmd, arg = parse_telegram_command(text)
        if not cmd:
            return

        # Commands queued while the daemon was down are not run late without the sender knowing.
        # [bug--runner-daemon-lifecycle-safety] REQ-3
        sent_at = msg.get("date")
        if (self.max_command_age > 0 and isinstance(sent_at, (int, float))
                and time.time() - sent_at > self.max_command_age):
            when = datetime.fromtimestamp(sent_at, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            self.log(f"Ignored stale command '/{cmd}' from chat_id={chat_id} sent at {when}", level="WARNING")
            self._send_telegram(chat_id, f"Ignored /{cmd}{' ' + arg if arg else ''} sent at {when} (older than "
                                         f"{int(self.max_command_age)}s); send it again if you still want it.")
            return

        self.log(f"Authorized Telegram command '{cmd}' from user_id={user_id} in chat_id={chat_id}")

        login_nonce = auth.parse_login_nonce_command(cmd, arg)
        if login_nonce:
            ok, reply_msg, _challenge = self.auth_provider.approve_challenge_by_nonce(login_nonce, user_id)
            if ok:
                self.log(f"Approved Dashboard login challenge for user_id={user_id}")
            else:
                self.log(f"Rejected Dashboard login challenge from user_id={user_id}: {reply_msg}", level="WARNING")
            self._send_telegram(chat_id, reply_msg)
            return

        if cmd == "task":
            self.handle_task_command(chat_id, arg, user_id=user_id, username=username, is_run=False)
        elif cmd == "run":
            self.handle_task_command(chat_id, arg, user_id=user_id, username=username, is_run=True)
        elif cmd == "answer":
            self.handle_answer_command(chat_id, user_id, username, arg)
        elif cmd == "pipeline":
            self.handle_pipeline_command(chat_id, user_id, arg)
        elif cmd == "stop":
            self.handle_stop_command(chat_id, arg)
        elif cmd == "resume":
            self.handle_resume_command(chat_id, arg)
        elif cmd == "status":
            self.handle_status_command(chat_id)
        elif cmd in ("help", "start"):
            help_msg = (
                "[Along Runner Daemon]\n"
                "Available commands:\n"
                "- /task <slug>     : Dispatch issue execution\n"
                '- /task "<title>"  : Create an issue and run it (--type, --priority, --auto-approve-plan)\n'
                "- /run <slug>      : Alias for /task\n"
                "- /pipeline <name> : Dispatch stages YAML pipeline\n"
                "- /stop [run_id]   : Cancel a queued or running execution\n"
                "- /resume <run_id> : Resume a paused needs-input run\n"
                "- /answer <run_id> [<qid>] <text> : Answer a paused run's question\n"
                "- /status          : Check runner daemon health and active runs\n"
                "- /help            : Show this message"
            )
            self._send_telegram(chat_id, help_msg)
        else:
            self._send_telegram(chat_id, f"Unknown command '{cmd}'. Send /help for command list.")

    def run(self, *, setup_signals: bool = True, acquire_pid: bool = True) -> int:
        """Main entry point for runner daemon event loop."""
        my_pid = os.getpid()
        self.started_at = _utc_now_iso()
        if acquire_pid and not acquire_pid_file(self.repo_root):
            self.log(f"Another runner daemon (PID {read_pid(self.repo_root)}) is running for this repository; "
                     "exiting.", level="ERROR")
            return 1
        if setup_signals:
            self._setup_signals()
        self._async_tasks = True
        for warn in self.config_warnings:
            self.log(warn, level="WARNING")

        initial_state = {
            "pid": my_pid,
            "status": "idle",
            "started_at": self.started_at,
            "current_task": None,
            "current_run_id": None,
            "concurrency": self.concurrency,
            "worktree": self.use_worktree,
            "poll_interval": self.poll_interval,
            "last_poll_at": None,
            "telegram_offset": self.last_update_id,
        }
        with self._state_lock:
            save_daemon_state(self.repo_root, initial_state)
        self.start_supervisor()

        self.log(
            f"Runner daemon started (PID {my_pid}, interval={self.poll_interval}s, "
            f"concurrency={self.concurrency}, worktree={self.use_worktree}, dry_run={self.dry_run})"
        )

        if not self.bot_token:
            self.log(
                "No Telegram bot token configured. Daemon running in idle standby heartbeat mode.",
                level="WARNING",
            )

        exit_code = 0
        failures = 0
        conflict_since: Optional[float] = None
        try:
            while not self._stop_requested:
                now_iso = _utc_now_iso()
                self._update_daemon_state(last_poll_at=now_iso)

                if self.client and self.bot_token:
                    try:
                        timeout_val = max(1, min(20, int(self.poll_interval)))
                        offset_val = (self.last_update_id + 1) if self.last_update_id is not None else None
                        updates = self.client.get_updates(
                            offset=offset_val,
                            timeout=timeout_val,
                        )
                        failures = 0
                        conflict_since = None
                        for upd in updates:
                            if self._stop_requested:
                                break
                            upd_id = upd.get("update_id")
                            if isinstance(upd_id, int):
                                # Persisted before the update runs: a crash mid-task never replays it.
                                self.last_update_id = upd_id
                                self._save_offset(upd_id)
                            self.process_update(upd)
                    except TelegramAuthError as auth_exc:
                        self.log(f"{auth_exc}; check the bot token. Stopping.", level="ERROR")
                        exit_code = EXIT_CONFIG
                        break
                    except TelegramConflictError as conflict_exc:
                        now_mono = time.monotonic()
                        if conflict_since is None:
                            conflict_since = now_mono
                        if (now_mono - conflict_since) < self.conflict_window:
                            failures += 1
                            delay = self._backoff_delay(failures)
                            self.log(
                                f"Telegram polling warning: {conflict_exc}; retrying in {delay:.0f}s",
                                level="WARNING",
                            )
                            self._sleep(delay)
                        else:
                            msg = (
                                "Runner daemon stopped: another consumer uses this bot token "
                                "(another daemon or a webhook). Stop the other consumer or "
                                "delete the webhook, then restart."
                            )
                            self.log(msg, level="ERROR")
                            self._broadcast_telegram(msg)
                            exit_code = EXIT_CONFIG
                            break
                    except TelegramRateLimitError as rate_exc:
                        failures += 1
                        delay = float(rate_exc.retry_after) if rate_exc.retry_after is not None else self._backoff_delay(failures)
                        self.log(
                            f"Telegram polling warning: {rate_exc}; retrying in {delay:.0f}s",
                            level="WARNING",
                        )
                        self._sleep(delay)
                    except (urllib.error.URLError, OSError, ValueError, RuntimeError, TimeoutError) as poll_exc:
                        failures += 1
                        delay = self._backoff_delay(failures)
                        self.log(f"Telegram polling warning: {poll_exc}; retrying in {delay:.0f}s",
                                 level="WARNING")
                        self._sleep(delay)
                else:
                    # Standby idle heartbeat mode
                    self._sleep(self.poll_interval)

        except KeyboardInterrupt:
            self.log("KeyboardInterrupt received; terminating runner loop...")
        finally:
            self.log("Runner daemon shutting down...")
            self._finish_worker()
            self.stop_supervisor()
            if acquire_pid:
                remove_pid(self.repo_root)
            self._update_daemon_state(status="stopped", current_task=None)
            self.log("Runner daemon stopped cleanly.")

        return exit_code

    def _finish_worker(self) -> None:
        """At shutdown, give a running task `stop_grace_seconds` to end, telling its chat."""
        worker = self._worker
        if worker is None or not worker.is_alive():
            return
        task, chat = self.current_task, self._task_chat
        self.log(f"Waiting up to {self.stop_grace_seconds:.0f}s for task '{task}' before exiting...", level="WARNING")
        if chat is not None:
            self._send_telegram(chat, f"Runner is stopping; task '{task}' may be interrupted.")
        worker.join(timeout=self.stop_grace_seconds)
        if worker.is_alive():
            self.log(f"Task '{task}' still running at shutdown; its claim expires by TTL.", level="WARNING")


def start_daemon(
    repo_root: str,
    poll_interval: Optional[float] = None,
    use_worktree: bool = False,
    dry_run: bool = False,
    foreground: bool = False,
    concurrency: Optional[int] = None,
    service_config_path: Optional[str] = None,
) -> int:
    """Start runner daemon in foreground or detached background process."""
    status = get_daemon_status(repo_root)
    if status.get("running"):
        pid = status.get("pid")
        print(f"[Error] Runner daemon is already running (PID {pid}).", file=sys.stderr)
        print("Run 'along daemon status' or 'along daemon stop'.", file=sys.stderr)
        return 1

    if not dry_run:
        try:
            op = service_config.resolve_operational_defaults(
                repo_root,
                service_config_path=service_config_path,
            )
            service_config.preflight_runtime(op)
        except service_config.RuntimeNotConfiguredError as exc:
            print(f"[Warning] {exc}", file=sys.stderr)

    if foreground:
        daemon = RunnerDaemon(
            repo_root=repo_root,
            poll_interval=poll_interval,
            use_worktree=use_worktree,
            dry_run=dry_run,
            log_to_stdout=True,
            concurrency=concurrency,
            service_config_path=service_config_path,
        )
        return daemon.run()

    # Daemonized background execution: the engine next to this alongkit package, never a
    # `scripts/along_daemon.py` the target repository happens to carry. REQ-8
    daemon_script = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "along_daemon.py")

    cmd = [
        sys.executable,
        daemon_script,
        "start",
        "--foreground",
    ]
    if poll_interval is not None:
        cmd.extend(["--poll-interval", str(poll_interval)])
    if use_worktree:
        cmd.append("--worktree")
    if dry_run:
        cmd.append("--dry-run")
    if concurrency is not None:
        cmd.extend(["--concurrency", str(concurrency)])
    if service_config_path:
        cmd.extend(["--config", service_config_path])

    env = proc.child_env()

    if os.name == "nt":
        # Windows detached process creation flags
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        DETACHED_PROCESS = 0x00000008
        CREATE_NO_WINDOW = 0x08000000
        p = subprocess.Popen(
            cmd,
            cwd=repo_root,
            env=env,
            creationflags=CREATE_NEW_PROCESS_GROUP | DETACHED_PROCESS | CREATE_NO_WINDOW,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    else:
        # POSIX detached session
        p = subprocess.Popen(
            cmd,
            cwd=repo_root,
            env=env,
            start_new_session=True,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    # Wait briefly to confirm PID registration
    deadline = time.time() + 5.0
    spawned_pid = None
    while time.time() < deadline:
        st = get_daemon_status(repo_root)
        if st.get("running"):
            spawned_pid = st.get("pid")
            break
        time.sleep(0.2)

    if spawned_pid:
        print(f"-> Runner daemon started in background (PID {spawned_pid}).")
        print("Run 'along daemon status' or 'along daemon logs -f' to monitor.")
        return 0
    exit_status = p.poll()
    if exit_status is not None:
        print(f"[Error] Runner daemon exited during startup (exit code {exit_status}). "
              "See 'along daemon logs'.", file=sys.stderr)
        return 1
    print(f"-> Runner daemon process spawned (PID {p.pid}), still initializing; "
          "check 'along daemon status'.", file=sys.stderr)
    return 0


__all__ = [
    "ACTIVE_RUN_STATUSES",
    "DEFAULT_CONFLICT_WINDOW",
    "DEFAULT_MAX_COMMAND_AGE",
    "DEFAULT_POLL_INTERVAL",
    "DEFAULT_TIMEOUT_SEC",
    "EXIT_CONFIG",
    "RunConflictError",
    "RunNotFoundError",
    "RunnerDaemon",
    "TERMINAL_RUN_STATUSES",
    "TelegramAuthError",
    "TelegramClient",
    "TelegramConflictError",
    "TelegramRateLimitError",
    "acquire_pid_file",
    "append_daemon_log",
    "get_daemon_dir",
    "get_daemon_status",
    "get_log_file",
    "get_pid_file",
    "get_run_checkpoint_path",
    "get_run_events_path",
    "get_run_log_path",
    "get_run_record_path",
    "get_runs_dir",
    "get_state_file",
    "is_daemon_process",
    "is_pid_alive",
    "is_sender_authorized",
    "list_run_records",
    "load_daemon_state",
    "load_run_record",
    "parse_telegram_command",
    "process_identity",
    "read_pid",
    "read_pid_record",
    "read_run_events",
    "reconcile_orphaned_runs",
    "remove_pid",
    "resolve_daemon_config",
    "save_daemon_state",
    "save_run_record",
    "start_daemon",
    "stop_daemon",
    "tail_daemon_logs",
    "terminate_pid",
    "write_pid",
]
