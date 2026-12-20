#!/usr/bin/env python3
"""
alongkit.acp.client - Stdlib stdio JSON-RPC 2.0 client for ACP agents.

Hardened from the conformance probe logic without importing from tests/ or
any optional SDK package.
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

from collections import deque
import itertools
import json
import logging
import os
import queue
import shutil
import subprocess
import threading
from typing import Any, Callable, Deque, Dict, List, Mapping, Optional, Sequence

from .. import proc
from ..inference import HOST_AGENT_VARS, HOST_AGENT_VAR_PREFIXES

_LOG = logging.getLogger(__name__)

_STDERR_TAIL_LIMIT = 200
_METHOD_NOT_FOUND = -32601
_CLOSED_STDOUT_CODE = -32000


class AcpRpcError(RuntimeError):
    """Raised when an ACP peer returns a JSON-RPC error response."""

    def __init__(self, code: int, message: str, data: Any = None) -> None:
        self.code = int(code)
        self.message = str(message)
        self.data = data
        super().__init__(f"ACP RPC error {self.code}: {self.message}")


def _resolve_argv(argv: Sequence[str]) -> List[str]:
    items = [str(part) for part in argv]
    if not items:
        raise ValueError("ACP agent argv must be non-empty")
    resolved = shutil.which(items[0])
    if resolved:
        items[0] = resolved
    return items


class AcpStdioClient:
    """Line-delimited JSON-RPC 2.0 client communicating with an ACP subprocess over stdio."""

    def __init__(
        self,
        argv: Sequence[str],
        *,
        cwd: str,
        env: Optional[Mapping[str, str]] = None,
        handshake_timeout: float = 120.0,
        request_timeout: Optional[float] = None,
    ) -> None:
        self.argv = _resolve_argv(argv)
        self.cwd = str(cwd)
        self.env = dict(env) if env is not None else dict(os.environ)
        self.handshake_timeout = float(handshake_timeout)
        self.request_timeout = float(request_timeout) if request_timeout is not None else None
        self.proc: Optional[subprocess.Popen] = None
        self._ids = itertools.count(1)
        self._pending: Dict[Any, "queue.Queue[Dict[str, Any]]"] = {}
        self._pending_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._handlers_lock = threading.Lock()
        self._notification_callbacks: List[Callable[[Dict[str, Any]], None]] = []
        self._request_handlers: Dict[str, Callable[[Dict[str, Any]], Any]] = {}
        self._threads: List[threading.Thread] = []
        self._agent_req_threads: List[threading.Thread] = []
        self._stderr_buf: Deque[str] = deque(maxlen=_STDERR_TAIL_LIMIT)
        self._closed = False

    @property
    def pid(self) -> Optional[int]:
        return self.proc.pid if self.proc is not None else None

    @property
    def stderr_tail(self) -> List[str]:
        return list(self._stderr_buf)

    def on_notification(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        """Register a listener invoked for every incoming JSON-RPC notification."""
        with self._handlers_lock:
            self._notification_callbacks.append(callback)

    def on_request(self, method: str, handler: Callable[[Dict[str, Any]], Any]) -> None:
        """Register a handler for incoming agent-to-client JSON-RPC requests."""
        with self._handlers_lock:
            self._request_handlers[str(method)] = handler

    def start(self) -> None:
        """Launch the ACP child process and start stdout/stderr reader threads."""
        if self.proc is not None:
            return
        self._closed = False
        spawn_kwargs = proc.spawn_group_kwargs(hide_window=True)
        self.proc = subprocess.Popen(
            self.argv,
            cwd=self.cwd,
            env=self.env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            **spawn_kwargs,
        )
        for name, target in (
            ("acp-stdout", self._read_stdout),
            ("acp-stderr", self._read_stderr),
        ):
            thread = threading.Thread(target=target, name=name, daemon=True)
            thread.start()
            self._threads.append(thread)

    def __enter__(self) -> "AcpStdioClient":
        self.start()
        return self

    def __exit__(self, _exc_type, _exc, _tb) -> None:
        self.close()

    def _send(self, message: Dict[str, Any]) -> None:
        popen = self.proc
        if popen is None or popen.stdin is None:
            raise RuntimeError("ACP client is not started")
        raw = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._send_lock:
            popen.stdin.write(raw)
            popen.stdin.flush()

    def notify(self, method: str, params: Optional[Dict[str, Any]] = None) -> None:
        """Send a JSON-RPC notification (no id, no response expected)."""
        self._send({
            "jsonrpc": "2.0",
            "method": str(method),
            "params": params if params is not None else {},
        })

    def request(
        self,
        method: str,
        params: Optional[Dict[str, Any]] = None,
        timeout: Optional[float] = None,
    ) -> Any:
        """Send a JSON-RPC request and block until the matching response or timeout."""
        if self.proc is None:
            raise RuntimeError("ACP client is not started")
        if timeout is None:
            if method == "initialize":
                eff_timeout = self.handshake_timeout
            elif self.request_timeout is not None:
                eff_timeout = self.request_timeout
            else:
                eff_timeout = 120.0
        else:
            eff_timeout = float(timeout)

        req_id = next(self._ids)
        box: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=1)
        with self._pending_lock:
            self._pending[req_id] = box
        try:
            self._send({
                "jsonrpc": "2.0",
                "id": req_id,
                "method": str(method),
                "params": params if params is not None else {},
            })
        except OSError as exc:
            with self._pending_lock:
                self._pending.pop(req_id, None)
            raise AcpRpcError(_CLOSED_STDOUT_CODE, f"failed to write {method}: {exc}") from exc

        try:
            reply = box.get(timeout=eff_timeout)
        except queue.Empty as exc:
            raise TimeoutError(f"{method}: no response in {eff_timeout:.1f}s") from exc
        finally:
            with self._pending_lock:
                self._pending.pop(req_id, None)

        if "error" in reply:
            err = reply.get("error") or {}
            if not isinstance(err, dict):
                err = {"code": _CLOSED_STDOUT_CODE, "message": str(err)}
            raise AcpRpcError(
                int(err.get("code", _CLOSED_STDOUT_CODE)),
                str(err.get("message") or "unknown error"),
                err.get("data"),
            )
        return reply.get("result")

    def _wake_all_pending(self, message: str = "agent closed stdout") -> None:
        with self._pending_lock:
            boxes = list(self._pending.values())
        for box in boxes:
            try:
                box.put_nowait({"error": {"code": _CLOSED_STDOUT_CODE, "message": message}})
            except queue.Full:
                continue

    def _read_stdout(self) -> None:
        popen = self.proc
        if popen is None or popen.stdout is None:
            return
        try:
            for raw in iter(popen.stdout.readline, b""):
                line = raw.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except (json.JSONDecodeError, ValueError):
                    self._stderr_buf.append(f"[non-json stdout] {line[:300]}")
                    continue
                if not isinstance(msg, dict):
                    continue
                if "method" in msg and "id" in msg:
                    self._dispatch_agent_request(msg)
                elif "method" in msg:
                    self._dispatch_notification(msg)
                elif "id" in msg:
                    with self._pending_lock:
                        box = self._pending.get(msg["id"])
                    if box is not None:
                        try:
                            box.put_nowait(msg)
                        except queue.Full:
                            continue
        except (OSError, ValueError) as exc:
            _LOG.debug("ACP stdout reader exited: %s", exc)
        finally:
            self._wake_all_pending()

    def _read_stderr(self) -> None:
        popen = self.proc
        if popen is None or popen.stderr is None:
            return
        try:
            for raw in iter(popen.stderr.readline, b""):
                line = raw.decode("utf-8", errors="replace").rstrip()
                if line:
                    self._stderr_buf.append(line)
        except (OSError, ValueError) as exc:
            _LOG.debug("ACP stderr reader exited: %s", exc)

    def _dispatch_notification(self, msg: Dict[str, Any]) -> None:
        with self._handlers_lock:
            callbacks = list(self._notification_callbacks)
        for cb in callbacks:
            try:
                cb(msg)
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError, LookupError) as exc:
                _LOG.debug("ACP notification callback error ignored: %s", exc)

    def _dispatch_agent_request(self, msg: Dict[str, Any]) -> None:
        req_id = msg.get("id")
        method = str(msg.get("method") or "")
        params = msg.get("params")
        if not isinstance(params, dict):
            params = {}
        with self._handlers_lock:
            handler = self._request_handlers.get(method)
        if handler is None:
            self._reply_error(req_id, _METHOD_NOT_FOUND, f"method not supported: {method}")
            return

        def _run_handler() -> None:
            try:
                result = handler(params)
                if not self._closed:
                    self._send({"jsonrpc": "2.0", "id": req_id, "result": result if result is not None else {}})
            except AcpRpcError as rpc_exc:
                if not self._closed:
                    self._reply_error(req_id, rpc_exc.code, rpc_exc.message, rpc_exc.data)
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AttributeError) as exc:
                if not self._closed:
                    self._reply_error(req_id, _CLOSED_STDOUT_CODE, str(exc))

        thread = threading.Thread(target=_run_handler, name=f"acp-req-{method}", daemon=True)
        thread.start()
        self._agent_req_threads = [t for t in self._agent_req_threads if t.is_alive()]
        self._agent_req_threads.append(thread)

    def _reply_error(self, req_id: Any, code: int, message: str, data: Any = None) -> None:
        err: Dict[str, Any] = {"code": int(code), "message": str(message)}
        if data is not None:
            err["data"] = data
        try:
            self._send({"jsonrpc": "2.0", "id": req_id, "error": err})
        except (OSError, RuntimeError):
            return

    def close(self, grace: float = 2.0) -> None:
        """Close stdin, kill the child process tree if still running, and join reader threads."""
        self._closed = True
        popen = self.proc
        if popen is not None:
            try:
                if popen.stdin and not popen.stdin.closed:
                    popen.stdin.close()
            except OSError:
                _LOG.debug("ignoring stdin close error during ACP shutdown")
            if popen.poll() is None:
                proc.kill_process_tree(popen, grace=grace)
            try:
                popen.wait(timeout=max(0.5, grace))
            except subprocess.TimeoutExpired:
                proc.kill_process_tree(popen, grace=0.5)
            for pipe in (popen.stdout, popen.stderr):
                if pipe is not None and not pipe.closed:
                    try:
                        pipe.close()
                    except OSError:
                        _LOG.debug("ignoring pipe close error during ACP shutdown")
        self._wake_all_pending("ACP client closed")
        for thread in self._threads:
            thread.join(timeout=2.0)
        for thread in self._agent_req_threads:
            thread.join(timeout=0.5)
        self._threads.clear()
        self._agent_req_threads.clear()


__all__ = [
    "AcpRpcError",
    "AcpStdioClient",
    "HOST_AGENT_VARS",
    "HOST_AGENT_VAR_PREFIXES",
]
