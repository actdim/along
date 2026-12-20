#!/usr/bin/env python3
"""
alongkit.acp.events - Versioned run event schema 2, redaction, and append-only assembler.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import logging
import os
import re
import threading
from typing import Any, Callable, Dict, FrozenSet, List, Optional, Tuple

from .. import textio
from ..telemetry.redactor import Redactor

_LOG = logging.getLogger(__name__)

RUN_EVENT_SCHEMA: int = 2

RUN_EVENT_KINDS: FrozenSet[str] = frozenset({
    "run.started",
    "stage.started",
    "stage.completed",
    "stage.failed",
    "stage.retrying",
    "run.needs_input",
    "run.finished",
    "session.initialized",
    "turn.started",
    "turn.completed",
    "turn.cancelled",
    "message.delta",
    "message.completed",
    "thought.delta",
    "thought.completed",
    "tool_call.started",
    "tool_call.updated",
    "tool_call.completed",
    "plan.updated",
    "file_change",
    "permission.requested",
    "permission.resolved",
    "question.opened",
    "usage.updated",
    "error",
})

RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")

_REDACTOR = Redactor()

_DELTA_TO_COMPLETED: Dict[str, str] = {
    "message.delta": "message.completed",
    "thought.delta": "thought.completed",
}

LEGACY_STAGE_SUCCESS_STATUSES: FrozenSet[str] = frozenset({
    "passed",
    "dry-run",
    "completed",
    "skipped",
    "ok",
    "done",
})

LEGACY_EVENT_TO_KIND: Dict[str, str] = {
    "run_started": "run.started",
    "stage_started": "stage.started",
    "stage_retry": "stage.retrying",
    "needs_input": "run.needs_input",
    "run_finished": "run.finished",
    "stage_finished": "stage.completed",
    "stage_skipped": "stage.completed",
}

KIND_TO_LEGACY_EVENT: Dict[str, str] = {
    "run.started": "run_started",
    "stage.started": "stage_started",
    "stage.retrying": "stage_retry",
    "run.needs_input": "needs_input",
    "run.finished": "run_finished",
    "stage.completed": "stage_finished",
    "stage.failed": "stage_finished",
}


def map_legacy_event_kind(event: str, status: str = "") -> str:
    """Map one legacy schema 1 orchestrator event name to its schema 2 kind."""
    ev_name = str(event or "")
    if ev_name == "stage_finished":
        st = str(status or "").strip().lower()
        return "stage.completed" if st in LEGACY_STAGE_SUCCESS_STATUSES else "stage.failed"
    return LEGACY_EVENT_TO_KIND.get(ev_name, "error")


def legacy_event_name(ev: Dict[str, Any]) -> str:
    """Return the legacy event name for either a schema 1 or schema 2 event dict."""
    legacy = ev.get("event")
    if legacy:
        return str(legacy)
    kind = str(ev.get("kind") or "")
    if kind == "stage.completed":
        data = ev.get("data") if isinstance(ev.get("data"), dict) else {}
        if str(data.get("status") or ev.get("status") or "").strip().lower() == "skipped":
            return "stage_skipped"
        return "stage_finished"
    return KIND_TO_LEGACY_EVENT.get(kind, "")


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


def redact_event_text(text: str) -> str:
    """Redact e-mail addresses and secrets/home paths from event text."""
    return _REDACTOR.sanitize_text(RE_EMAIL.sub("[REDACTED_EMAIL]", text))


def redact_event_value(value: Any) -> Any:
    """Recursively redact e-mail addresses, secret assignments, tokens, and home paths."""
    if isinstance(value, str):
        return redact_event_text(value)
    if isinstance(value, dict):
        cleaned = {
            redact_event_text(k) if isinstance(k, str) else k: redact_event_value(v)
            for k, v in value.items()
        }
        return _REDACTOR.sanitize_dict(cleaned)
    if isinstance(value, list):
        return [redact_event_value(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_event_value(item) for item in value)
    return value


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


@dataclass
class RunEvent:
    """Versioned schema 2 run event envelope."""

    schema: int
    seq: int
    ts: str
    run_id: str
    session_key: Optional[str]
    slug: Optional[str]
    stage_id: Optional[str]
    role: Optional[str]
    runtime: Optional[str]
    kind: str
    turn_id: Optional[str]
    item_id: Optional[str]
    data: Dict[str, Any]

    def to_dict(self) -> Dict[str, Any]:
        """Serialize the full envelope without dropping None fields."""
        return {
            "schema": self.schema,
            "seq": self.seq,
            "ts": self.ts,
            "run_id": self.run_id,
            "session_key": self.session_key,
            "slug": self.slug,
            "stage_id": self.stage_id,
            "role": self.role,
            "runtime": self.runtime,
            "kind": self.kind,
            "turn_id": self.turn_id,
            "item_id": self.item_id,
            "data": self.data,
        }


def validate_run_event(d: Any) -> List[str]:
    """Validate a schema 2 run event dict; return a list of problems (empty when valid)."""
    problems: List[str] = []
    if not isinstance(d, dict):
        return ["event must be a dict"]

    schema = d.get("schema")
    if not _is_int(schema) or schema != RUN_EVENT_SCHEMA:
        problems.append(f"schema must be {RUN_EVENT_SCHEMA}, got {schema!r}")

    seq = d.get("seq")
    if not _is_int(seq) or seq < 1:
        problems.append(f"seq must be an int >= 1, got {seq!r}")

    run_id = d.get("run_id")
    if not isinstance(run_id, str) or not run_id.strip():
        problems.append("run_id must be a non-empty string")

    kind = d.get("kind")
    if not isinstance(kind, str) or kind not in RUN_EVENT_KINDS:
        problems.append(f"unknown kind: {kind!r}")

    data = d.get("data")
    if not isinstance(data, dict):
        problems.append(f"data must be a dict, got {type(data).__name__}")

    return problems


def _scan_highest_seq(events_path: str) -> int:
    highest = 0
    if not events_path or not os.path.isfile(events_path):
        return 0
    try:
        with open(events_path, "r", encoding="utf-8", errors="replace") as handle:
            for line in handle:
                raw = line.strip()
                if not raw:
                    continue
                try:
                    obj = json.loads(raw)
                except (json.JSONDecodeError, ValueError):
                    continue
                if isinstance(obj, dict):
                    seq = obj.get("seq")
                    if _is_int(seq) and seq > highest:
                        highest = seq
    except OSError as exc:
        _LOG.debug("could not scan existing events file %s: %s", events_path, exc)
    return highest


def _append_ndjson_line(path: str, payload: Dict[str, Any]) -> None:
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(payload, ensure_ascii=True) + "\n")
        handle.flush()


class RunEventAssembler:
    """Assigns monotonic per-run `seq` numbers, redacts `data`, appends NDJSON, and coalesces transcripts."""

    def __init__(
        self,
        run_id: str,
        events_path: Optional[str],
        *,
        session_key: Optional[str] = None,
        slug: Optional[str] = None,
        listener: Optional[Callable[[Dict[str, Any]], None]] = None,
        transcript_path: Optional[str] = None,
    ) -> None:
        self.run_id = run_id
        self.events_path = str(events_path) if events_path else None
        self.session_key = session_key
        self.slug = slug
        self.listener = listener
        self.transcript_path = str(transcript_path) if transcript_path else None
        self._lock = threading.Lock()
        self._last_seq = _scan_highest_seq(self.events_path) if self.events_path else 0
        self._last_file_size = (
            os.path.getsize(self.events_path)
            if self.events_path and os.path.isfile(self.events_path)
            else 0
        )
        self._delta_buffers: Dict[Tuple[str, Optional[str], Optional[str]], Dict[str, Any]] = {}

    def emit(
        self,
        kind: str,
        *,
        stage_id: Optional[str] = None,
        role: Optional[str] = None,
        runtime: Optional[str] = None,
        turn_id: Optional[str] = None,
        item_id: Optional[str] = None,
        data: Optional[Dict[str, Any]] = None,
        extra_fields: Optional[Dict[str, Any]] = None,
        persist_events: bool = True,
    ) -> Dict[str, Any]:
        """Build, validate, redact, persist, and notify one schema 2 run event."""
        if kind not in RUN_EVENT_KINDS:
            raise ValueError(f"unknown run event kind: {kind!r}")
        raw_data = dict(data) if isinstance(data, dict) else {}
        clean_data = redact_event_value(raw_data)

        with self._lock:
            if persist_events and self.events_path:
                lock_path = self.events_path + ".lock"
                with textio.file_lock(lock_path):
                    cur_size = os.path.getsize(self.events_path) if os.path.isfile(self.events_path) else 0
                    if cur_size != self._last_file_size:
                        self._last_seq = max(self._last_seq, _scan_highest_seq(self.events_path))
                    self._last_seq += 1
                    seq = self._last_seq
                    event = RunEvent(
                        schema=RUN_EVENT_SCHEMA,
                        seq=seq,
                        ts=_utc_now_iso(),
                        run_id=self.run_id,
                        session_key=self.session_key,
                        slug=self.slug,
                        stage_id=stage_id,
                        role=role,
                        runtime=runtime,
                        kind=kind,
                        turn_id=turn_id,
                        item_id=item_id,
                        data=clean_data,
                    ).to_dict()
                    if extra_fields:
                        for k, v in extra_fields.items():
                            if k not in event:
                                event[k] = v
                    _append_ndjson_line(self.events_path, event)
                    self._last_file_size = os.path.getsize(self.events_path)
            else:
                self._last_seq += 1
                seq = self._last_seq
                event = RunEvent(
                    schema=RUN_EVENT_SCHEMA,
                    seq=seq,
                    ts=_utc_now_iso(),
                    run_id=self.run_id,
                    session_key=self.session_key,
                    slug=self.slug,
                    stage_id=stage_id,
                    role=role,
                    runtime=runtime,
                    kind=kind,
                    turn_id=turn_id,
                    item_id=item_id,
                    data=clean_data,
                ).to_dict()
                if extra_fields:
                    for k, v in extra_fields.items():
                        if k not in event:
                            event[k] = v

            if self.transcript_path:
                self._record_transcript_locked(event)

        if self.listener is not None:
            try:
                self.listener(event)
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, LookupError) as exc:
                _LOG.debug("run event listener raised and was ignored: %s", exc)

        return event

    def _record_transcript_locked(self, event: Dict[str, Any]) -> None:
        if not self.transcript_path:
            return
        kind = event["kind"]
        if kind in _DELTA_TO_COMPLETED:
            completed_kind = _DELTA_TO_COMPLETED[kind]
            key = (completed_kind, event.get("turn_id"), event.get("item_id"))
            text = str((event.get("data") or {}).get("text") or "")
            buf = self._delta_buffers.get(key)
            if buf is None:
                self._delta_buffers[key] = {
                    "base": dict(event, kind=completed_kind),
                    "chunks": [text],
                }
            else:
                buf["chunks"].append(text)
                buf["base"]["seq"] = event["seq"]
                buf["base"]["ts"] = event["ts"]
            return

        if kind in ("message.completed", "thought.completed"):
            key = (kind, event.get("turn_id"), event.get("item_id"))
            buf = self._delta_buffers.pop(key, None)
            out = dict(event)
            out_data = dict(event.get("data") or {})
            if buf is not None:
                joined = "".join(buf["chunks"])
                if not out_data.get("text"):
                    out_data["text"] = joined
                out_data["chunks"] = len(buf["chunks"])
            out["data"] = out_data
            with textio.file_lock(self.transcript_path + ".lock"):
                _append_ndjson_line(self.transcript_path, out)
            return

        with textio.file_lock(self.transcript_path + ".lock"):
            _append_ndjson_line(self.transcript_path, event)

    def close(self) -> None:
        """Flush any buffered delta chunks into the transcript file."""
        if not self.transcript_path:
            return
        with self._lock:
            if not self._delta_buffers:
                return
            pending = list(self._delta_buffers.values())
            self._delta_buffers.clear()
            with textio.file_lock(self.transcript_path + ".lock"):
                for buf in pending:
                    out = dict(buf["base"])
                    chunks = buf["chunks"]
                    out_data = dict(out.get("data") or {})
                    out_data["text"] = "".join(chunks)
                    out_data["chunks"] = len(chunks)
                    out["data"] = out_data
                    _append_ndjson_line(self.transcript_path, out)


__all__ = [
    "KIND_TO_LEGACY_EVENT",
    "LEGACY_EVENT_TO_KIND",
    "LEGACY_STAGE_SUCCESS_STATUSES",
    "RE_EMAIL",
    "RUN_EVENT_KINDS",
    "RUN_EVENT_SCHEMA",
    "RunEvent",
    "RunEventAssembler",
    "legacy_event_name",
    "map_legacy_event_kind",
    "redact_event_text",
    "redact_event_value",
    "validate_run_event",
]
