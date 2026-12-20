#!/usr/bin/env python3
"""
tests/support/fake_acp_agent.py - Stdlib NDJSON replay agent for ACP bridge tests.

Reads a recorded fixture (`tests/fixtures/acp/<runtime>/<scenario>.ndjson`) and
answers client JSON-RPC requests with the recorded agent->client responses in
order, emitting recorded notifications and agent-to-client requests in between.
"""

from __future__ import annotations

import argparse
import json
import os
import queue
import sys
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


class _FakeAgentServer:
    def __init__(self, args: argparse.Namespace) -> None:
        self.args = args
        self.entries: List[Tuple[str, Optional[str], Dict[str, Any]]] = []
        self.used: List[bool] = []
        self.last_prompt_error: Optional[Dict[str, Any]] = None
        self.last_cancel_result: Optional[Dict[str, Any]] = None
        self._write_lock = threading.Lock()
        self._log_lock = threading.Lock()
        self._req_id_counter = 9000
        self._agent_replies: Dict[Any, "queue.Queue[Dict[str, Any]]"] = {}
        self._replies_lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._emitted_extra_perm = False
        self._delays = self._parse_delays(args.delay_method or [])
        if args.fixture and os.path.isfile(args.fixture):
            self._load_fixture(args.fixture)

    @staticmethod
    def _parse_delays(specs: List[str]) -> Dict[str, float]:
        out: Dict[str, float] = {}
        for item in specs:
            if ":" in item:
                m, s = item.rsplit(":", 1)
                try:
                    out[m.strip()] = float(s.strip())
                except ValueError:
                    continue
        return out

    def _load_fixture(self, path: str) -> None:
        send_methods: Dict[Any, str] = {}
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            for raw in handle:
                line = raw.strip()
                if not line:
                    continue
                rec = json.loads(line)
                if not isinstance(rec, dict):
                    continue
                direction = rec.get("dir")
                msg = rec.get("msg")
                if not isinstance(msg, dict):
                    continue
                if direction == "send":
                    if "id" in msg and "method" in msg:
                        send_methods[msg["id"]] = str(msg["method"])
                elif direction == "recv":
                    if "method" in msg and "id" in msg:
                        self.entries.append(("agent_request", str(msg["method"]), msg))
                        self.used.append(False)
                    elif "method" in msg:
                        self.entries.append(("notification", str(msg["method"]), msg))
                        self.used.append(False)
                    elif "id" in msg:
                        method = send_methods.get(msg["id"])
                        self.entries.append(("response", method, msg))
                        self.used.append(False)
                        if method == "session/prompt":
                            if "error" in msg:
                                self.last_prompt_error = msg["error"]
                            elif isinstance(msg.get("result"), dict):
                                if msg["result"].get("stopReason") == "cancelled":
                                    self.last_cancel_result = msg["result"]

    def _log(self, event: str, payload: Dict[str, Any]) -> None:
        if not self.args.log:
            return
        parent = os.path.dirname(os.path.abspath(self.args.log))
        if parent:
            os.makedirs(parent, exist_ok=True)
        line = json.dumps({"event": event, "msg": payload}, ensure_ascii=True) + "\n"
        with self._log_lock:
            with open(self.args.log, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line)

    def _send(self, msg: Dict[str, Any]) -> None:
        raw = json.dumps(msg, ensure_ascii=False) + "\n"
        with self._write_lock:
            sys.stdout.write(raw)
            sys.stdout.flush()

    def _emit_agent_request(self, msg: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        self._req_id_counter += 1
        req_id = self._req_id_counter
        outbound = dict(msg)
        outbound["id"] = req_id
        box: "queue.Queue[Dict[str, Any]]" = queue.Queue(maxsize=1)
        with self._replies_lock:
            self._agent_replies[req_id] = box
        self._send(outbound)
        try:
            reply = box.get(timeout=self.args.agent_request_timeout)
        except queue.Empty:
            return None
        finally:
            with self._replies_lock:
                self._agent_replies.pop(req_id, None)
        return reply

    def _emit_preceding(self, target_idx: int) -> None:
        for i in range(target_idx):
            if self.used[i]:
                continue
            kind, _method, msg = self.entries[i]
            if kind == "notification":
                self.used[i] = True
                self._send(msg)
            elif kind == "agent_request":
                self.used[i] = True
                self._emit_agent_request(msg)

    def _emit_trailing_notifications(self, start_idx: int) -> None:
        for i in range(start_idx, len(self.entries)):
            if self.used[i]:
                continue
            kind, _method, msg = self.entries[i]
            if kind == "response":
                break
            if kind == "notification":
                self.used[i] = True
                self._send(msg)
            elif kind == "agent_request":
                self.used[i] = True
                self._emit_agent_request(msg)

    def _find_response(self, method: str) -> Optional[int]:
        for i, (kind, rec_method, _msg) in enumerate(self.entries):
            if not self.used[i] and kind == "response" and rec_method == method:
                return i
        return None

    def _maybe_emit_extra_permission(self, method: str) -> None:
        if (
            self.args.emit_permission_json
            and not self._emitted_extra_perm
            and method == self.args.permission_on_method
        ):
            self._emitted_extra_perm = True
            params = json.loads(self.args.emit_permission_json)
            self._emit_agent_request({
                "jsonrpc": "2.0",
                "method": "session/request_permission",
                "params": params,
            })

    def _handle_request(self, msg: Dict[str, Any]) -> None:
        req_id = msg["id"]
        method = str(msg.get("method") or "")
        if self.args.hang:
            return

        delay = self._delays.get(method, 0.0)
        if method == "session/prompt" and delay > 0:
            self._cancel_event.wait(timeout=delay)
            if self._cancel_event.is_set():
                result = self.last_cancel_result or {"stopReason": "cancelled"}
                self._send({"jsonrpc": "2.0", "id": req_id, "result": result})
                return
        elif delay > 0:
            time.sleep(delay)

        self._maybe_emit_extra_permission(method)

        idx = self._find_response(method)
        if idx is None:
            if method == "session/prompt" and self.args.repeat_prompt_error and self.last_prompt_error:
                self._send({"jsonrpc": "2.0", "id": req_id, "error": self.last_prompt_error})
                return
            if method == "session/set_mode" or self.args.allow_missing_methods:
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {}})
                return
            if method == "session/prompt":
                self._send({"jsonrpc": "2.0", "id": req_id, "result": {"stopReason": "end_turn"}})
                return
            self._send({
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"no recorded response for {method}"},
            })
            return

        self._emit_preceding(idx)
        self.used[idx] = True
        rec_msg = dict(self.entries[idx][2])
        rec_msg["id"] = req_id
        # Emit any notifications between this response and the next response before replying
        # for prompt turns so streaming notifications arrive ahead of turn completion.
        if method == "session/prompt":
            self._emit_trailing_notifications(idx + 1)
            if self._cancel_event.is_set() and self.last_cancel_result:
                rec_msg = {"jsonrpc": "2.0", "id": req_id, "result": self.last_cancel_result}
        self._send(rec_msg)
        if method != "session/prompt":
            self._emit_trailing_notifications(idx + 1)

    def serve(self) -> int:
        if self.args.sleep_forever:
            time.sleep(60.0)
            return 0
        for raw in sys.stdin:
            line = raw.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except (json.JSONDecodeError, ValueError):
                continue
            if not isinstance(msg, dict):
                continue
            self._log("recv", msg)
            if "method" in msg and "id" in msg:
                worker = threading.Thread(target=self._handle_request, args=(msg,), daemon=True)
                worker.start()
            elif "method" in msg:
                if msg.get("method") == "session/cancel":
                    self._cancel_event.set()
            elif "id" in msg:
                with self._replies_lock:
                    box = self._agent_replies.get(msg["id"])
                if box is not None:
                    box.put_nowait(msg)
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Fake ACP agent replaying NDJSON fixtures.")
    parser.add_argument("fixture", nargs="?", default="", help="Path to recorded *.ndjson fixture")
    parser.add_argument("--hang", action="store_true", help="Read stdin and never reply to requests")
    parser.add_argument("--sleep-forever", action="store_true", help="Sleep without replying")
    parser.add_argument("--log", default="", help="Append received client messages as JSONL")
    parser.add_argument("--emit-permission-json", default="", help="Params JSON for session/request_permission")
    parser.add_argument("--permission-on-method", default="session/prompt")
    parser.add_argument("--repeat-prompt-error", action="store_true")
    parser.add_argument("--delay-method", action="append", default=[])
    parser.add_argument("--allow-missing-methods", action="store_true")
    parser.add_argument("--agent-request-timeout", type=float, default=30.0)
    args = parser.parse_args()
    return _FakeAgentServer(args).serve()


if __name__ == "__main__":
    raise SystemExit(main())
