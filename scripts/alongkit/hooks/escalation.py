#!/usr/bin/env python3
"""
alongkit.hooks.escalation - Escalation transport for autonomous execution.

File transport for escalation requests: a request record under ALONG_ESCALATION_DIR, an
operator decision record, polling, withdrawal and listing. Its users are the ACP permission
bridge, the daemon and Telegram. The hook layer no longer routes escalations: the command
classifier was removed (ADR-2026-12-23--gates-never-read-command-text) and with it the handler
registry and `route_escalation` [debt--commit-deletions-dead-escalation]; irreversible actions
are bounded by the runtime's own permissions and the container.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along doctor   (or: python scripts/along_exec.py doctor)"
    )

from datetime import datetime, timedelta, timezone
import json
import os
import re
import threading
import time
import uuid
from typing import Any, Dict, List, Optional, Tuple

from .. import textio
from ..telemetry.redactor import Redactor

DEFAULT_ESCALATION_TIMEOUT: float = 120.0
ESCALATION_POLL_INTERVAL: float = 0.25
ESCALATION_RECORD_SCHEMA: int = 1
ESCALATION_DECISIONS: Tuple[str, ...] = ("approve", "reject")
_SAFE_REQ_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_RE_ESC_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_ESC_REDACTOR = Redactor()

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
