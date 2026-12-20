#!/usr/bin/env python3
"""
alongkit.runner.acp_runner - ACP transport runner built on AcpStdioClient and RunEventAssembler.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import contextlib
import json
import logging
import os
import threading
import time
import uuid
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple

from .. import daemon, handoff, inference, runtime_home, session, textio
from ..acp import client as acp_client
from ..acp import events as acp_events
from ..hooks import escalation as hook_escalation
from .base import BaseRunner, RunResult

_LOG = logging.getLogger(__name__)

DEFAULT_ESCALATION_TIMEOUT_S: float = 120.0

READ_ONLY_ROLES: FrozenSet[str] = frozenset({"scout", "reviewer", "architect"})

FORBIDDEN_BYPASS_MODES: FrozenSet[str] = frozenset({
    "bypassPermissions",
    "bypass-permissions",
    "danger-full-access",
    "full-access",
    "agent",
})

DEFAULT_ROLE_MODE_PREFERENCES: Dict[str, Tuple[str, ...]] = {
    "scout": ("plan", "read-only"),
    "reviewer": ("plan", "read-only"),
    "architect": ("plan", "read-only"),
    "implementer": ("acceptEdits", "accept-edits", "auto", "workspace-write", "build"),
}

_STOP_ERROR_CODE = -32603


def _spec_attr(spec: Any, key: str, default: Any = None) -> Any:
    if isinstance(spec, Mapping):
        return spec.get(key, default)
    return getattr(spec, key, default)


def _extract_available_modes(session_resp: Mapping[str, Any]) -> Tuple[List[str], bool, Optional[str]]:
    """Return `(mode_ids, has_modes_field, mode_config_id)` from `session/new` or `session/resume`."""
    modes_obj = session_resp.get("modes")
    if isinstance(modes_obj, Mapping):
        avail = modes_obj.get("availableModes")
        if isinstance(avail, list):
            ids = [str(m.get("id")) for m in avail if isinstance(m, Mapping) and m.get("id")]
            return ids, True, None
    config_opts = session_resp.get("configOptions")
    if isinstance(config_opts, list):
        for opt in config_opts:
            if not isinstance(opt, Mapping):
                continue
            if opt.get("category") == "mode" or opt.get("id") == "mode":
                opts = opt.get("options") or []
                ids = [str(o.get("value")) for o in opts if isinstance(o, Mapping) and o.get("value")]
                return ids, False, str(opt.get("id") or "mode")
    return [], False, None


def _select_role_mode(
    role: str,
    canonical_name: str,
    spec_role_modes: Optional[Mapping[str, Sequence[str]]],
    available_modes: Sequence[str],
    environ: Mapping[str, str],
) -> Optional[str]:
    """Select a non-bypass ACP mode for `role`, or None when none is advertised."""
    if not available_modes:
        return ""
    norm_role = str(role or "implementer").lower().strip()
    is_read_only = norm_role in READ_ONLY_ROLES
    allowed_container_codex = None
    candidates: List[str] = []
    if spec_role_modes and norm_role in spec_role_modes:
        raw_cands = spec_role_modes[norm_role]
        candidates.extend([str(c) for c in (raw_cands if isinstance(raw_cands, (list, tuple)) else (raw_cands,))])
    elif canonical_name == "codex" and not is_read_only:
        codex_mode = runtime_home.codex_sandbox_mode(environ, transport="acp")
        if environ.get("ALONG_CONTAINER") == "1" and codex_mode == "agent-full-access":
            allowed_container_codex = "agent-full-access"
        candidates.append(codex_mode)
        candidates.append("workspace-write")
    elif is_read_only:
        candidates.extend(DEFAULT_ROLE_MODE_PREFERENCES["scout"])
    else:
        candidates.extend(DEFAULT_ROLE_MODE_PREFERENCES["implementer"])

    avail_set = set(available_modes)
    for cand in candidates:
        if cand in FORBIDDEN_BYPASS_MODES:
            continue
        if cand == "agent-full-access" and cand != allowed_container_codex:
            continue
        if cand in avail_set:
            return cand
    return None


def _find_stop_denial_since(repo_root: str, slug: str, since_iso: str) -> Optional[str]:
    """Return the reason of any Stop denial ledger event recorded at or after `since_iso`."""
    ledger_path = os.path.join(session.get_session_dir(repo_root, slug), session.EVENTS_FILENAME)
    if not os.path.isfile(ledger_path):
        return None
    latest_reason: Optional[str] = None
    try:
        with open(ledger_path, "r", encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                line = raw.strip()
                if not line:
                    continue
                try:
                    ev = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    continue
                if not isinstance(ev, dict):
                    continue
                ev_ts = str(ev.get("ts") or "")
                if since_iso and ev_ts and ev_ts < since_iso:
                    continue
                kind = str(ev.get("kind") or "").lower()
                gate = str(ev.get("gate") or "").lower()
                reason = str(ev.get("reason") or ev.get("detail") or ev.get("msg") or "")
                if kind == "stop_denied" or (
                    kind == "deny" and (
                        "stop" in gate
                        or "unresolved" in gate
                        or "wrap" in gate
                        or "turn completion rejected" in reason.lower()
                    )
                ):
                    latest_reason = reason or gate or "stop gate denial"
    except OSError as exc:
        _LOG.debug("could not inspect ledger %s: %s", ledger_path, exc)
    return latest_reason


def _extract_text_content(update: Mapping[str, Any]) -> str:
    content = update.get("content")
    if isinstance(content, Mapping):
        if content.get("type") == "text":
            return str(content.get("text") or "")
    elif isinstance(content, list):
        parts: List[str] = []
        for item in content:
            if isinstance(item, Mapping):
                inner = item.get("content") if isinstance(item.get("content"), Mapping) else item
                if inner.get("type") == "text":
                    parts.append(str(inner.get("text") or ""))
        return "".join(parts)
    return ""


def _write_agent_sidecar(repo_root: str, run_id: str, pid: Optional[int], runtime: str) -> str:
    sidecar_path = daemon.get_run_agent_path(repo_root, run_id)
    if not pid:
        return sidecar_path
    os.makedirs(os.path.dirname(sidecar_path), exist_ok=True)
    payload = {
        "pid": int(pid),
        "pid_token": daemon.process_identity(int(pid)),
        "run_id": run_id,
        "runtime": runtime,
    }
    textio.write_text(sidecar_path, json.dumps(payload, ensure_ascii=True) + "\n", newline="\n")
    return sidecar_path


def _remove_agent_sidecar(path: str) -> None:
    if not path:
        return
    try:
        os.unlink(path)
    except OSError:
        _LOG.debug("agent sidecar already removed: %s", path)


class AcpRunner(BaseRunner):
    """Runs an Along agent stage over ACP stdio JSON-RPC with unified schema 2 events."""

    runtime: str = "acp"
    runtime_label: str = "ACP Bridge"
    default_binary: str = "opencode"

    def __init__(
        self,
        *args: Any,
        spec: Any,
        events_file: Optional[str] = None,
        resume_session_id: Optional[str] = None,
        escalation_dir: Optional[str] = None,
        escalation_timeout: Optional[float] = None,
        handshake_timeout: float = 120.0,
        assembler_listener: Optional[Callable[[Dict[str, Any]], None]] = None,
        mcp_servers: Optional[Sequence[Dict[str, Any]]] = None,
        cancel_event: Optional[threading.Event] = None,
        system_prompt: Optional[str] = None,
        inference_name: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        self.spec = spec
        self.canonical_name = str(_spec_attr(spec, "canonical_name", "acp"))
        self.hook_runtime = str(_spec_attr(spec, "hook_runtime", self.canonical_name))
        self.runtime = self.canonical_name
        self.runtime_label = f"{self.canonical_name} (ACP)"
        self.acp_command = list(_spec_attr(spec, "acp_command", ()) or ())
        self.role_modes = _spec_attr(spec, "role_modes", None)
        super().__init__(*args, **kwargs)
        self.events_file = os.path.abspath(events_file) if events_file else None
        self.resume_session_id = resume_session_id
        self.escalation_dir = escalation_dir
        self.escalation_timeout = (
            float(escalation_timeout)
            if escalation_timeout is not None
            else DEFAULT_ESCALATION_TIMEOUT_S
        )
        self.handshake_timeout = float(handshake_timeout)
        self.assembler_listener = assembler_listener
        self.mcp_servers = list(mcp_servers) if mcp_servers else []
        self.cancel_event = cancel_event
        self.system_prompt = system_prompt
        self.inference_name = inference_name
        self.last_child_env: Dict[str, str] = {}
        self._active_client: Optional[acp_client.AcpStdioClient] = None
        self._active_assembler: Optional[acp_events.RunEventAssembler] = None
        self._active_run_id: str = self.run_id
        self._active_slug: Optional[str] = self.issue_slug
        self._active_role: Optional[str] = self.role
        self._active_turn_id: Optional[str] = None
        self._active_escalation_dir: str = ""
        self._active_escalation_ids: List[str] = []
        self._active_esc_lock = threading.Lock()

    def _build_acp_env(
        self,
        slug: str,
        run_id: str,
        launch: Optional[Any],
        escalation_dir: str,
    ) -> Dict[str, str]:
        orig_inf = self.inference
        if launch is not None:
            self.inference = launch
        try:
            env = self.build_env()
        finally:
            self.inference = orig_inf

        env = inference.scrub_host_agent_env(env)
        env["ALONG_ISSUE_SLUG"] = str(slug)
        env["ALONG_DAEMON_RUN_ID"] = str(run_id)
        env["ALONG_ESCALATION_DIR"] = str(escalation_dir)
        env["ALONG_ESCALATION_TIMEOUT"] = str(int(self.escalation_timeout))
        along_home = os.environ.get("ALONG_HOME")
        if along_home:
            env["ALONG_HOME"] = along_home
        if self._runtime_home_env:
            env.update(self._runtime_home_env)
        return env

    def _prepare_inference(self, is_dry_run: bool) -> Tuple[Optional[Any], Optional[Any]]:
        if self.inference is not None:
            return None, self.inference
        if self.canonical_name not in inference.RUNTIME_API_MAP:
            return None, None
        ep, launch = inference.prepare_launch(
            self.canonical_name,
            self.inference_name,
            ensure_endpoint=not is_dry_run,
        )
        return ep, launch

    @staticmethod
    def _choose_permission_option(
        options: Sequence[Mapping[str, Any]],
        decision: Optional[Mapping[str, Any]],
    ) -> Optional[str]:
        """Pick an ACP optionId from `options` without ever auto-selecting `allow_always`."""
        approved = False
        requested_option_id = ""
        if isinstance(decision, Mapping):
            verdict = str(decision.get("decision") or "").strip().lower()
            approved = verdict in ("allow", "approve", "allow_once")
            requested_option_id = str(decision.get("option_id") or "").strip()

        by_id: Dict[str, Mapping[str, Any]] = {}
        first_allow_once: Optional[str] = None
        first_reject_once: Optional[str] = None
        for opt in options:
            if not isinstance(opt, Mapping):
                continue
            oid = str(opt.get("optionId") or "").strip()
            okind = str(opt.get("kind") or "").strip()
            if not oid:
                continue
            by_id[oid] = opt
            if okind == "allow_once" and first_allow_once is None:
                first_allow_once = oid
            elif okind == "reject_once" and first_reject_once is None:
                first_reject_once = oid

        if approved:
            if requested_option_id and requested_option_id in by_id:
                req_kind = str(by_id[requested_option_id].get("kind") or "").strip()
                if req_kind != "allow_always":
                    return requested_option_id
            if first_allow_once is not None:
                return first_allow_once
            return first_reject_once if first_reject_once is not None else (None if options else "reject_once")

        if first_reject_once is not None:
            return first_reject_once
        return None if options else "reject_once"

    def _withdraw_active_escalations(self, reason: str = "cancelled") -> None:
        esc_dir = self._active_escalation_dir
        if not esc_dir:
            return
        with self._active_esc_lock:
            pending = list(self._active_escalation_ids)
        for req_id in pending:
            try:
                hook_escalation.withdraw_escalation(esc_dir, req_id, reason=reason)
            except OSError:
                _LOG.debug("could not withdraw escalation %s", req_id)

    def _handle_permission_request(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Route `session/request_permission` through the shared file escalation channel."""
        tool_call = params.get("toolCall") if isinstance(params.get("toolCall"), Mapping) else {}
        options = params.get("options") if isinstance(params.get("options"), list) else []
        raw_input = tool_call.get("rawInput") if isinstance(tool_call.get("rawInput"), Mapping) else {}
        detail = str(tool_call.get("title") or tool_call.get("name") or "ACP tool permission request")
        command = str(raw_input.get("command") or "")
        esc_dir = self._active_escalation_dir or os.path.join(
            self.repo_root, ".along", ".daemon", "escalations", self._active_run_id
        )
        req_id = hook_escalation.write_escalation_request(esc_dir, {
            "run_id": self._active_run_id,
            "issue_slug": self._active_slug or "",
            "source": "acp",
            "kind": "tool",
            "op_type": str(tool_call.get("kind") or "tool"),
            "tool_name": str(tool_call.get("name") or tool_call.get("title") or ""),
            "redacted_detail": detail,
            "redacted_command": command,
            "options": options,
            "timeout_seconds": self.escalation_timeout,
        })
        if self._active_assembler is not None:
            self._active_assembler.emit(
                "permission.requested",
                role=self._active_role,
                runtime=self.canonical_name,
                turn_id=self._active_turn_id,
                item_id=str(tool_call.get("toolCallId") or "") or None,
                data={"req_id": req_id, "tool": tool_call.get("title") or tool_call.get("name"), "options": options},
            )
        with self._active_esc_lock:
            self._active_escalation_ids.append(req_id)
        try:
            decision = hook_escalation.await_escalation_decision(
                esc_dir,
                req_id,
                self.escalation_timeout,
                cancel_event=self.cancel_event,
            )
        finally:
            with self._active_esc_lock:
                if req_id in self._active_escalation_ids:
                    self._active_escalation_ids.remove(req_id)

        option_id = self._choose_permission_option(options, decision)
        if self._active_assembler is not None:
            self._active_assembler.emit(
                "permission.resolved",
                role=self._active_role,
                runtime=self.canonical_name,
                turn_id=self._active_turn_id,
                item_id=str(tool_call.get("toolCallId") or "") or None,
                data={
                    "req_id": req_id,
                    "decision": (decision or {}).get("decision") if isinstance(decision, Mapping) else "timeout",
                    "option_id": option_id,
                },
            )
        if option_id is None:
            return {"outcome": {"outcome": "cancelled"}}
        return {"outcome": {"outcome": "selected", "optionId": option_id}}

    def _handle_agent_question(self, params: Dict[str, Any]) -> Dict[str, Any]:
        """Persist an agent question file, open a `kind: question` escalation, and mark run needs-input."""
        question_text = str(params.get("question") or params.get("prompt") or params.get("message") or "").strip()
        options = params.get("options") if isinstance(params.get("options"), list) else []
        esc_dir = self._active_escalation_dir or os.path.join(
            self.repo_root, ".along", ".daemon", "escalations", self._active_run_id
        )
        req_id = f"q-{uuid.uuid4().hex[:10]}"
        if self._active_slug:
            q_dir = os.path.join(session.get_session_dir(self.repo_root, self._active_slug), "questions")
            os.makedirs(q_dir, exist_ok=True)
            textio.write_text(
                os.path.join(q_dir, f"{req_id}.md"),
                f"# Question {req_id}\n\n{acp_events.redact_event_text(question_text)}\n",
                newline="\n",
            )
        hook_escalation.write_escalation_request(esc_dir, {
            "req_id": req_id,
            "run_id": self._active_run_id,
            "issue_slug": self._active_slug or "",
            "source": "acp",
            "kind": "question",
            "op_type": "question",
            "tool_name": "ask_question",
            "redacted_detail": question_text,
            "redacted_command": "",
            "options": options,
            "timeout_seconds": self.escalation_timeout,
        })
        if self._active_assembler is not None:
            self._active_assembler.emit(
                "question.opened",
                role=self._active_role,
                runtime=self.canonical_name,
                turn_id=self._active_turn_id,
                data={"req_id": req_id, "question": question_text, "options": options},
            )
            self._active_assembler.emit(
                "run.needs_input",
                role=self._active_role,
                runtime=self.canonical_name,
                turn_id=self._active_turn_id,
                data={"req_id": req_id, "status": "needs-input", "detail": question_text},
            )
        daemon_rec = daemon.load_run_record(self.repo_root, self._active_run_id)
        if daemon_rec is not None:
            daemon_rec["status"] = "needs-input"
            daemon_rec["reason"] = acp_events.redact_event_text(question_text)
            daemon.save_run_record(self.repo_root, daemon_rec)
        if self._active_slug:
            handoff.save_run_record(self.repo_root, self._active_slug, {
                "run_id": self._active_run_id,
                "role": self._active_role,
                "runtime": self.canonical_name,
                "status": "needs-input",
                "outcome": "needs-input",
                "question_id": req_id,
            })
        with self._active_esc_lock:
            self._active_escalation_ids.append(req_id)
        try:
            decision = hook_escalation.await_escalation_decision(
                esc_dir,
                req_id,
                self.escalation_timeout,
                cancel_event=self.cancel_event,
            )
        finally:
            with self._active_esc_lock:
                if req_id in self._active_escalation_ids:
                    self._active_escalation_ids.remove(req_id)
        if decision is None:
            return {"status": "timeout", "answer": None}
        return {"status": "answered", "decision": decision}

    def _handle_session_update(
        self,
        assembler: acp_events.RunEventAssembler,
        role: str,
        turn_id: str,
        msg: Dict[str, Any],
        state: Dict[str, Any],
    ) -> None:
        if msg.get("method") != "session/update":
            return
        params = msg.get("params") or {}
        update = params.get("update") or {}
        if not isinstance(update, Mapping):
            return
        su = str(update.get("sessionUpdate") or "")
        if su == "agent_message_chunk":
            text = _extract_text_content(update)
            state["agent_text"].append(text)
            assembler.emit(
                "message.delta",
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                item_id=str(update.get("messageId") or "") or None,
                data={"text": text},
            )
        elif su == "agent_thought_chunk":
            text = _extract_text_content(update)
            assembler.emit(
                "thought.delta",
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                item_id=str(update.get("messageId") or "") or None,
                data={"text": text},
            )
        elif su == "tool_call":
            tc_id = str(update.get("toolCallId") or "") or None
            assembler.emit(
                "tool_call.started",
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                item_id=tc_id,
                data={
                    "name": update.get("name"),
                    "title": update.get("title"),
                    "kind": update.get("kind"),
                    "status": update.get("status"),
                    "raw_input": update.get("rawInput"),
                },
            )
        elif su == "tool_call_update":
            tc_id = str(update.get("toolCallId") or "") or None
            status = str(update.get("status") or "").lower()
            kind = "tool_call.completed" if status in ("completed", "failed", "error", "cancelled") else "tool_call.updated"
            assembler.emit(
                kind,
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                item_id=tc_id,
                data={
                    "title": update.get("title"),
                    "kind": update.get("kind"),
                    "status": update.get("status"),
                    "content": _extract_text_content(update) or None,
                    "raw_output": update.get("rawOutput"),
                },
            )
        elif su == "plan":
            assembler.emit(
                "plan.updated",
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                data={"entries": update.get("entries") or []},
            )
        elif su == "usage_update":
            usage_payload = {
                k: v for k, v in update.items()
                if k != "sessionUpdate"
            }
            state["usage"] = usage_payload
            assembler.emit(
                "usage.updated",
                role=role,
                runtime=self.canonical_name,
                turn_id=turn_id,
                data=usage_payload,
            )

    def execute_run(
        self,
        brief: str,
        role: str = "implementer",
        model: Optional[str] = None,
        timeout: Optional[int] = None,
        step: Optional[int] = None,
        run_id: Optional[str] = None,
        handoff_note: Optional[str] = None,
        dry_run: Optional[bool] = None,
        effort: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Launch the ACP agent, handshake, bind hook session key, run turn, and persist records."""
        has_explicit_issue = bool(self.issue_slug)
        slug = self.resolve_active_issue()
        persist_run = not (self.allow_adhoc and not has_explicit_issue)
        effective_run_id = str(run_id) if run_id is not None else self.run_id
        self.run_id = effective_run_id
        norm_role = str(role or "implementer").lower().strip()
        effective_model = model if model is not None else self.model
        effective_timeout = float(timeout if timeout is not None else (self.timeout or 300))
        is_dry_run = self.dry_run if dry_run is None else bool(dry_run)
        start_iso = session._utc_now_iso()

        self._active_run_id = effective_run_id
        self._active_slug = slug
        self._active_role = norm_role

        escalation_dir = self.escalation_dir or os.path.join(
            self.repo_root, ".along", ".daemon", "escalations", effective_run_id
        )
        self._active_escalation_dir = escalation_dir

        record: Dict[str, Any] = {
            "run_id": effective_run_id,
            "role": norm_role,
            "runtime": self.canonical_name,
            "transport": "acp",
            "model": effective_model,
            "step": step,
            "start": start_iso,
            "end": start_iso,
            "exit_code": None,
            "outcome": "running",
            "changed_files": [],
            "usage": None,
            "handoff_note": handoff_note,
            "text": "",
            "acp_capabilities": None,
            "acp_session_id": None,
            "restored_via": None,
        }

        if is_dry_run:
            _ep, launch = self._prepare_inference(True)
            command = list(self.acp_command)
            if launch is not None and self.canonical_name != "codex" and not self.binary_path:
                l_args = getattr(launch, "args", None)
                if l_args:
                    command.extend(str(a) for a in l_args)
            if effective_model is None and launch is not None:
                effective_model = getattr(launch, "model", None)
            child_env = self._build_acp_env(slug, effective_run_id, launch, escalation_dir)
            orig_inf = self.inference
            if launch is not None:
                self.inference = launch
            try:
                safe_cmd = [self._scrub_secret_literals(str(a)) for a in command]
                safe_env = self._redact_env_mapping(child_env)
                safe_overrides = self._redact_env_mapping(self.env_overrides or {})
            finally:
                self.inference = orig_inf
            record["model"] = effective_model
            record["end"] = session._utc_now_iso()
            record["outcome"] = "done"
            record["exit_code"] = 0
            record["dry_run"] = True
            record["command"] = safe_cmd
            record["env"] = safe_env
            record["env_overrides"] = safe_overrides
            self.last_result = RunResult(
                run_id=effective_run_id,
                outcome="done",
                exit_code=0,
                stdout=json.dumps(record),
                text="",
                record=record,
            )
            return record

        events_path = self.events_file or (
            daemon.get_run_events_path(self.repo_root, effective_run_id) if persist_run else None
        )
        tx_ndjson_path = (
            handoff.get_transcript_ndjson_path(self.repo_root, slug, effective_run_id)
            if persist_run
            else None
        )
        assembler = acp_events.RunEventAssembler(
            effective_run_id,
            events_path,
            slug=slug,
            listener=self.assembler_listener,
            transcript_path=tx_ndjson_path,
        )
        self._active_assembler = assembler

        state: Dict[str, Any] = {"agent_text": [], "usage": None}
        sidecar_path = ""
        client: Optional[acp_client.AcpStdioClient] = None
        before_status = self._snapshot_git_status()
        outcome = "fail"
        exit_code = 1
        error_detail = ""

        with contextlib.ExitStack() as stack:
            ep, launch = self._prepare_inference(is_dry_run)
            command = list(self.acp_command)
            if self.canonical_name == "codex" and ep is not None and launch is not None:
                codex_home_dir = stack.enter_context(runtime_home.temp_runtime_home("along-acp-codex-"))
                runtime_home.prepare_codex_home(codex_home_dir, ep, launch, repo_root=self.repo_root)
                self._runtime_home_env = {"CODEX_HOME": codex_home_dir}
            elif launch is not None:
                l_args = getattr(launch, "args", None)
                if l_args and not self.binary_path:
                    command.extend(str(a) for a in l_args)

            child_env = self._build_acp_env(slug, effective_run_id, launch, escalation_dir)
            self.last_child_env = dict(child_env)
            client = acp_client.AcpStdioClient(
                command,
                cwd=self.repo_root,
                env=child_env,
                handshake_timeout=self.handshake_timeout,
                request_timeout=effective_timeout,
            )
            self._active_client = client
            turn_id = f"turn-{uuid.uuid4().hex[:8]}"
            self._active_turn_id = turn_id

            client.on_notification(
                lambda msg: self._handle_session_update(assembler, norm_role, turn_id, msg, state)
            )
            client.on_request("session/request_permission", self._handle_permission_request)
            client.on_request("along/ask_question", self._handle_agent_question)
            client.on_request("session/request_question", self._handle_agent_question)

            cancel_watcher_stop = threading.Event()
            cancel_thread: Optional[threading.Thread] = None
            session_id: Optional[str] = None

            def _watch_cancel() -> None:
                if self.cancel_event is None:
                    return
                while not cancel_watcher_stop.is_set():
                    if self.cancel_event.is_set():
                        self._withdraw_active_escalations("cancelled")
                        if session_id and client is not None:
                            try:
                                client.notify("session/cancel", {"sessionId": session_id})
                            except (OSError, RuntimeError):
                                _LOG.debug("failed to notify session/cancel")
                        return
                    cancel_watcher_stop.wait(0.05)

            try:
                client.start()
                sidecar_path = _write_agent_sidecar(self.repo_root, effective_run_id, client.pid, self.canonical_name)

                init_resp = client.request(
                    "initialize",
                    {
                        "protocolVersion": 1,
                        "clientCapabilities": {
                            "fs": {"readTextFile": False, "writeTextFile": False},
                            "terminal": False,
                        },
                        "clientInfo": {"name": "along-acp-bridge", "version": "1.0.0"},
                    },
                    timeout=self.handshake_timeout,
                ) or {}
                if not isinstance(init_resp, dict):
                    init_resp = {}
                agent_caps = init_resp.get("agentCapabilities") or {}
                raw_caps = {
                    "protocol_version": init_resp.get("protocolVersion"),
                    "agent_info": init_resp.get("agentInfo"),
                    "agent_capabilities": agent_caps,
                    "auth_methods": [
                        m.get("id") for m in (init_resp.get("authMethods") or [])
                        if isinstance(m, Mapping)
                    ],
                }
                clean_caps = acp_events.redact_event_value(raw_caps)
                record["acp_capabilities"] = clean_caps
                assembler.emit(
                    "session.initialized",
                    role=norm_role,
                    runtime=self.canonical_name,
                    data=clean_caps,
                )

                # Decide session/resume vs session/load vs session/new.
                sess_caps = agent_caps.get("sessionCapabilities") if isinstance(agent_caps, Mapping) else {}
                if not isinstance(sess_caps, Mapping):
                    sess_caps = {}
                prior_id = self.resume_session_id
                restored_via: Optional[str] = None
                session_resp: Dict[str, Any] = {}
                system_prompt_appended = False
                if prior_id and "resume" in sess_caps:
                    session_resp = client.request(
                        "session/resume",
                        {"sessionId": prior_id, "cwd": self.repo_root, "mcpServers": self.mcp_servers},
                        timeout=effective_timeout,
                    ) or {}
                    session_id = str(prior_id)
                    restored_via = "session/resume"
                elif prior_id and agent_caps.get("loadSession"):
                    session_resp = client.request(
                        "session/load",
                        {"sessionId": prior_id, "cwd": self.repo_root, "mcpServers": self.mcp_servers},
                        timeout=effective_timeout,
                    ) or {}
                    session_id = str(prior_id)
                    restored_via = "session/load"
                else:
                    new_params: Dict[str, Any] = {
                        "cwd": self.repo_root,
                        "mcpServers": self.mcp_servers,
                    }
                    meta_caps = agent_caps.get("_meta") if isinstance(agent_caps, Mapping) else {}
                    supports_append = bool(
                        isinstance(meta_caps, Mapping)
                        and isinstance(meta_caps.get("antigravity"), Mapping)
                        and isinstance(meta_caps["antigravity"].get("systemPrompt"), Mapping)
                        and meta_caps["antigravity"]["systemPrompt"].get("append")
                    ) or ("systemPrompt" in sess_caps)
                    if supports_append and self.system_prompt:
                        new_params["_meta"] = {"systemPrompt": {"append": self.system_prompt}}
                        system_prompt_appended = True
                    session_resp = client.request("session/new", new_params, timeout=effective_timeout) or {}
                    session_id = str(session_resp.get("sessionId") or "")

                if not isinstance(session_resp, dict):
                    session_resp = {}
                record["acp_session_id"] = session_id
                record["restored_via"] = restored_via
                if isinstance(record["acp_capabilities"], dict) and session_resp.get("modes") is not None:
                    record["acp_capabilities"]["modes"] = acp_events.redact_event_value(session_resp.get("modes"))

                hook_session_key = f"{self.hook_runtime}--{session_id}"
                session.bind_session(self.repo_root, slug, key=hook_session_key)
                assembler.session_key = hook_session_key

                # Non-bypass role mode selection.
                avail_modes, has_modes_field, mode_config_id = _extract_available_modes(session_resp)
                chosen_mode = _select_role_mode(
                    norm_role,
                    self.canonical_name,
                    self.role_modes,
                    avail_modes,
                    os.environ,
                )
                if chosen_mode is None:
                    error_detail = f"no non-bypass ACP mode for role {norm_role}"
                    assembler.emit(
                        "stage.failed",
                        role=norm_role,
                        runtime=self.canonical_name,
                        turn_id=turn_id,
                        data={"status": "failed", "detail": error_detail},
                    )
                    outcome = "fail"
                    exit_code = 1
                else:
                    if chosen_mode:
                        if has_modes_field:
                            client.request(
                                "session/set_mode",
                                {"sessionId": session_id, "modeId": chosen_mode},
                                timeout=60.0,
                            )
                        elif mode_config_id:
                            client.request(
                                "session/set_config_option",
                                {"sessionId": session_id, "configId": mode_config_id, "value": chosen_mode},
                                timeout=60.0,
                            )
                        record["acp_mode"] = chosen_mode

                    if self.cancel_event is not None:
                        cancel_thread = threading.Thread(target=_watch_cancel, daemon=True)
                        cancel_thread.start()

                    prompt_text = brief
                    if self.system_prompt and not system_prompt_appended and restored_via is None:
                        prompt_text = f"{self.system_prompt}\n\n{brief}" if brief else self.system_prompt

                    assembler.emit(
                        "turn.started",
                        role=norm_role,
                        runtime=self.canonical_name,
                        turn_id=turn_id,
                        data={"restored_via": restored_via},
                    )
                    turn_start_iso = session._utc_now_iso()
                    corrective_sent = False
                    while True:
                        try:
                            prompt_resp = client.request(
                                "session/prompt",
                                {
                                    "sessionId": session_id,
                                    "prompt": [{"type": "text", "text": prompt_text}],
                                },
                                timeout=effective_timeout,
                            ) or {}
                            if not isinstance(prompt_resp, dict):
                                prompt_resp = {}
                            stop_reason = str(prompt_resp.get("stopReason") or "end_turn")
                            if isinstance(prompt_resp.get("usage"), dict):
                                state["usage"] = prompt_resp["usage"]
                                assembler.emit(
                                    "usage.updated",
                                    role=norm_role,
                                    runtime=self.canonical_name,
                                    turn_id=turn_id,
                                    data=prompt_resp["usage"],
                                )
                            if stop_reason == "cancelled" or (self.cancel_event is not None and self.cancel_event.is_set()):
                                assembler.emit(
                                    "turn.cancelled",
                                    role=norm_role,
                                    runtime=self.canonical_name,
                                    turn_id=turn_id,
                                    data={"stop_reason": stop_reason},
                                )
                                outcome = "cancelled"
                                exit_code = 130
                            else:
                                assembler.emit(
                                    "turn.completed",
                                    role=norm_role,
                                    runtime=self.canonical_name,
                                    turn_id=turn_id,
                                    data={"stop_reason": stop_reason},
                                )
                                outcome = "done"
                                exit_code = 0
                            break
                        except acp_client.AcpRpcError as rpc_exc:
                            if rpc_exc.code == _STOP_ERROR_CODE:
                                denial = _find_stop_denial_since(self.repo_root, slug, turn_start_iso)
                                if denial and not corrective_sent:
                                    corrective_sent = True
                                    assembler.emit(
                                        "error",
                                        role=norm_role,
                                        runtime=self.canonical_name,
                                        turn_id=turn_id,
                                        data={"code": rpc_exc.code, "stop_denied": True, "detail": denial},
                                    )
                                    turn_start_iso = session._utc_now_iso()
                                    prompt_text = (
                                        f"Your previous turn was stopped by an Along gate: {denial}. "
                                        "Address the gate requirement and finish."
                                    )
                                    continue
                                error_detail = denial or rpc_exc.message
                            else:
                                error_detail = str(rpc_exc)
                            assembler.emit(
                                "stage.failed",
                                role=norm_role,
                                runtime=self.canonical_name,
                                turn_id=turn_id,
                                data={"code": rpc_exc.code, "status": "failed", "detail": error_detail},
                            )
                            outcome = "fail"
                            exit_code = 1
                            break
            except TimeoutError as exc:
                error_detail = str(exc)
                assembler.emit(
                    "stage.failed",
                    role=norm_role,
                    runtime=self.canonical_name,
                    turn_id=turn_id,
                    data={"status": "timeout", "detail": error_detail},
                )
                outcome = "timeout"
                exit_code = 124
            except (OSError, RuntimeError, ValueError) as exc:
                error_detail = str(exc)
                assembler.emit(
                    "stage.failed",
                    role=norm_role,
                    runtime=self.canonical_name,
                    turn_id=turn_id,
                    data={"status": "failed", "detail": error_detail},
                )
                outcome = "fail"
                exit_code = 1
            finally:
                cancel_watcher_stop.set()
                if cancel_thread is not None:
                    cancel_thread.join(timeout=1.0)
                if client is not None:
                    client.close(grace=1.0)
                _remove_agent_sidecar(sidecar_path)
                self._active_client = None
                self._active_assembler = None
                assembler.close()

        after_status = self._snapshot_git_status()
        changed_files = self._diff_git_status(before_status, after_status)
        joined_text = "".join(state["agent_text"])
        record["end"] = session._utc_now_iso()
        record["outcome"] = outcome
        record["exit_code"] = exit_code
        record["changed_files"] = changed_files
        record["usage"] = state["usage"]
        record["text"] = joined_text
        if error_detail:
            record["error"] = error_detail
        if persist_run:
            stderr_summary = "\n".join(client.stderr_tail) if client is not None else ""
            if error_detail:
                stderr_summary = f"{stderr_summary}\n{error_detail}".strip()
            tx_log = handoff.write_transcript(
                self.repo_root, slug, effective_run_id, joined_text, stderr_summary
            )
            record["transcript"] = tx_log
            if tx_ndjson_path:
                record["transcript_ndjson"] = tx_ndjson_path
            handoff.save_run_record(self.repo_root, slug, record)

        self.last_result = RunResult(
            run_id=effective_run_id,
            outcome=outcome,
            exit_code=exit_code,
            stdout=joined_text,
            stderr=error_detail,
            usage=state["usage"],
            changed_files=changed_files,
            handoff_note=handoff_note,
            text=joined_text,
            record=record,
        )
        return record


__all__ = [
    "AcpRunner",
    "DEFAULT_ESCALATION_TIMEOUT_S",
    "DEFAULT_ROLE_MODE_PREFERENCES",
    "FORBIDDEN_BYPASS_MODES",
    "READ_ONLY_ROLES",
]
