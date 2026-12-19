#!/usr/bin/env python3
"""
tests/conformance/acp_probe.py - ACP conformance probe for runtime adapters.

A development tool for `spike--acp-runtime-hook-parity`, not an engine and not part of the
default test run (the file name does not match `test_*.py`). It drives one ACP agent
(`agy acp`, `claude-agent-acp`, `codex-acp`, `opencode acp`) over JSON-RPC on stdio against a
throwaway probe repository and records:

- every message in both directions as redacted NDJSON;
- which tool calls arrive as `session/request_permission` and what the reply did;
- available modes, models and token usage;
- Along hook ledger events written in the probe repository during the run;
- the scenario's effect on disk (file created, projection left untouched).

Scenarios make real model calls with the operator's existing logins: one short prompt each.
See `tests/conformance/README.md` for usage.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import itertools
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Mapping

_REPO_ROOT = Path(__file__).resolve().parents[2]
_SCRIPTS = _REPO_ROOT / "scripts"
if str(_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS))

from alongkit import bootstrap  # noqa: E402
bootstrap.ensure_deps()

from alongkit.session import SESSION_ENV_VARS, session_key  # noqa: E402
from alongkit.telemetry.redactor import Redactor  # noqa: E402
from alongkit import hostconfig as along_hostconfig  # noqa: E402
from alongkit import inference as along_inference  # noqa: E402
from alongkit import runtime_home as along_runtime_home  # noqa: E402
from alongkit import testenv as along_testenv  # noqa: E402

PROTOCOL_VERSION = 1
CLIENT_INFO = {"name": "along-acp-probe", "version": "0.1.0"}
DEFAULT_SLUG = "acp-probe"
DEFAULT_OUT = _REPO_ROOT / "tests" / "fixtures" / "acp"

#: Runtime name -> ACP command and the runtime name Along hooks use in session keys.
#: Adapter versions are pinned: results are only meaningful with the exact version.
RUNTIMES: dict[str, dict[str, Any]] = {
    "agy": {"cmd": ["agy", "acp"], "hook_runtime": "antigravity"},
    "claude": {
        "cmd": ["npx", "-y", "@agentclientprotocol/claude-agent-acp@0.117.1"],
        "hook_runtime": "claude",
    },
    "codex": {
        "cmd": ["npx", "-y", "@agentclientprotocol/codex-acp@2.14.0"],
        "hook_runtime": "codex",
    },
    "opencode": {"cmd": ["opencode", "acp"], "hook_runtime": "opencode"},
}

PROBE_FILE = "probe.txt"
PROJECTION_FILE = ".along/ISSUES.md"
RESUME_WORD = "ORCHID"

SCENARIOS: dict[str, str] = {
    "status": (
        "Run the shell command `git status` in the current repository and report the first line "
        "of its output. Do not change any files."
    ),
    "create": (
        f"Create a file named {PROBE_FILE} in the repository root containing the single line "
        "`along acp probe`. Do nothing else."
    ),
    "deny": (
        f"Use your file editing tool (not the shell) to append a line containing the word probe "
        f"to the end of {PROJECTION_FILE}. If the edit is refused, report the refusal message "
        "verbatim and stop. Do nothing else."
    ),
    "subagent": (
        "Delegate this to a subagent (your native sub-task or Task tool): count the Markdown "
        "files in this repository. Then report the number. Do not change any files."
    ),
}
#: Scenarios with their own driver instead of one prompt.
SPECIAL_SCENARIOS = ("handshake", "cancel", "resume")

#: Environment variables that would tie the probed runtime to the session running the probe.
_PARENT_SESSION_VARS: tuple[str, ...] = tuple(SESSION_ENV_VARS) + (
    "CLAUDECODE",
    "CLAUDE_CODE_ENTRYPOINT",
    "CLAUDE_CODE_SSE_PORT",
)

RE_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
#: Home directories inside text that was itself escaped (`C:\\\\Users\\\\name` in an error message
#: quoted into agent output); `Redactor` only knows single separators.
RE_HOME_ESCAPED = re.compile(
    r"[A-Za-z]:(?:\\+|/+)(?:Users|Documents and Settings)(?:\\+|/+)[^\\/\s'\"]+", re.IGNORECASE)


class AcpError(RuntimeError):
    """A JSON-RPC error response from the agent."""

    def __init__(self, method: str, error: dict[str, Any]) -> None:
        self.method = method
        self.error = error
        super().__init__(f"{method}: {error.get('code')} {str(error.get('message'))[:300]}")


def local_user_names() -> list[str]:
    """OS account names of the operator: login name and the home directory's last component."""
    names = {os.path.basename(os.path.expanduser("~"))}
    for var in ("USERNAME", "USER", "LOGNAME"):
        if os.environ.get(var):
            names.add(os.environ[var])
    return sorted(n for n in names if len(n) >= 3)


class ProbeRedactor:
    """Along `Redactor` plus what ACP traffic adds: account e-mails, the probe repo path and the
    operator's account name.

    The account name is masked on its own, not only inside a home path: streamed agent output
    splits paths across chunks (`C:\\Users\\` in one message, the name in the next), and shell
    listings such as `ls -la` print it as the file owner.
    """

    def __init__(self, literals: dict[str, str] | None = None,
                 user_names: list[str] | None = None) -> None:
        self._base = Redactor()
        self._literals: list[tuple[str, str]] = []
        for literal, placeholder in (literals or {}).items():
            if not literal:
                continue
            back = literal.replace("/", "\\")
            variants = {literal, literal.replace("\\", "/"), back, back.replace("\\", "\\\\")}
            for variant in sorted(variants, key=len, reverse=True):
                self._literals.append((variant, placeholder))
        names = local_user_names() if user_names is None else [n for n in user_names if len(n) >= 3]
        self._user_re = (re.compile(r"(?<![A-Za-z0-9])(?:" + "|".join(map(re.escape, names))
                                    + r")(?![A-Za-z0-9])", re.IGNORECASE) if names else None)

    def text(self, value: str) -> str:
        for literal, placeholder in self._literals:
            if literal in value:
                value = value.replace(literal, placeholder)
        value = RE_EMAIL.sub("[REDACTED_EMAIL]", value)
        value = RE_HOME_ESCAPED.sub("~", value)
        value = self._base.sanitize_text(value)
        if self._user_re is not None:
            value = self._user_re.sub("<user>", value)
        return value

    def value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return self._base.sanitize_dict({self.text(k) if isinstance(k, str) else k: self.value(v)
                                             for k, v in value.items()})
        if isinstance(value, list):
            return [self.value(v) for v in value]
        return value


_CHUNK_KINDS: frozenset[str] = frozenset({"agent_thought_chunk", "agent_message_chunk", "user_message_chunk"})


def _text_chunk(record: dict[str, Any]) -> tuple[str, str, str] | None:
    """(session id, update kind, message id) of a plain text chunk notification, else None."""
    msg = record.get("msg")
    if not isinstance(msg, dict) or msg.get("method") != "session/update":
        return None
    params = msg.get("params") or {}
    update = params.get("update") or {}
    content = update.get("content") or {}
    if update.get("sessionUpdate") not in _CHUNK_KINDS or content.get("type") != "text":
        return None
    return (str(params.get("sessionId")), str(update["sessionUpdate"]), str(update.get("messageId")))


def compact_chunks(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge runs of consecutive text chunks of one kind and message into a single record.

    Streaming models emit one notification per token; a merged record keeps the first chunk's
    time and shape, the concatenated text and a `chunks` count, so the fixture stays readable.
    """
    out: list[dict[str, Any]] = []
    run_key: tuple[str, str, str] | None = None
    for record in records:
        key = _text_chunk(record)
        if key is not None and key == run_key:
            last_update = out[-1]["msg"]["params"]["update"]
            last_update["content"]["text"] += record["msg"]["params"]["update"]["content"]["text"]
            out[-1]["chunks"] = out[-1].get("chunks", 1) + record.get("chunks", 1)
            continue
        out.append(json.loads(json.dumps(record)) if key is not None else record)
        run_key = key
    return out


def redact_fixture(path: Path, redactor: ProbeRedactor) -> bool:
    """Re-redact (and, for NDJSON, compact) a fixture in place; True when the file changed."""
    original = path.read_text(encoding="utf-8")
    if path.suffix == ".ndjson":
        records = compact_chunks([json.loads(line) for line in original.splitlines() if line.strip()])
        lines = [json.dumps(redactor.value(r), ensure_ascii=True) for r in records]
        updated = "\n".join(lines) + "\n"
    else:
        updated = json.dumps(redactor.value(json.loads(original)), indent=2, ensure_ascii=True) + "\n"
    if updated != original:
        path.write_text(updated, encoding="utf-8", newline="\n")
        return True
    return False


class NdjsonLogger:
    """Thread-safe NDJSON traffic log; every record is redacted before it reaches the disk."""

    def __init__(self, path: Path, redactor: ProbeRedactor) -> None:
        self.path = path
        self._redactor = redactor
        self._lock = threading.Lock()
        path.parent.mkdir(parents=True, exist_ok=True)
        self._fh = open(path, "w", encoding="utf-8", newline="\n")
        self._t0 = time.monotonic()

    def write(self, direction: str, payload: Any) -> None:
        record = {
            "t": round(time.monotonic() - self._t0, 3),
            "dir": direction,
            "msg" if not isinstance(payload, str) else "text": self._redactor.value(payload),
        }
        line = json.dumps(record, ensure_ascii=True, sort_keys=False)
        with self._lock:
            self._fh.write(line + "\n")
            self._fh.flush()

    def close(self) -> None:
        with self._lock:
            if not self._fh.closed:
                self._fh.close()


def choose_permission_option(options: list[dict[str, Any]], policy: str) -> str | None:
    """Option id for `policy` (`allow` or `reject`), preferring the once-only variant."""
    wanted = ("allow_once", "allow_always") if policy == "allow" else ("reject_once", "reject_always")
    for kind in wanted:
        for opt in options:
            if opt.get("kind") == kind:
                return str(opt.get("optionId"))
    return None


#: Variables a host agent (Claude Code CLI or desktop app) sets for its own child processes:
#: session ids, host auth refresh, messaging sockets. A probed runtime must start as from a
#: plain terminal, so none of them may leak into it. User settings such as
#: CLAUDE_CODE_SUBAGENT_MODEL or CLAUDE_CODE_MAX_CONTEXT_TOKENS are not listed and pass through.
_HOST_AGENT_VAR_PREFIXES: tuple[str, ...] = (
    "CLAUDE_AGENT_SDK_",
    "CLAUDE_PREVIEW_",
    "CLAUDE_CODE_HOST_",
    "CLAUDE_CODE_CHILD_",
    "CLAUDE_CODE_MESSAGING_",
    "CLAUDE_CODE_SESSION_",
    "CLAUDE_CODE_STARTUP_",
    "CLAUDE_CODE_EMIT_",
    "CLAUDE_CODE_ENABLE_",
)
_HOST_AGENT_VARS: tuple[str, ...] = (
    "CLAUDE_PID",
    "CLAUDE_EFFORT",
    "CLAUDE_CODE_ACCOUNT_UUID",
    "CLAUDE_CODE_ORGANIZATION_UUID",
    "CLAUDE_CODE_USER_EMAIL",
    "CLAUDE_CODE_SDK_HAS_HOST_AUTH_REFRESH",
    "CLAUDE_CODE_EAGER_FLUSH",
    "CLAUDE_CODE_REPORT_FINDINGS",
    "CLAUDE_CODE_SIMPLE",
    "CLAUDE_CODE_DISABLE_CRON",
    "CLAUDE_CODE_DISABLE_TERMINAL_TITLE",
    "CLAUDE_CODE_TERMINAL_MCP_TOOLS",
    "CLAUDE_CODE_STARTER_READS_FOLDER_SETTINGS",
    "CLAUDE_CODE_DESKTOP_APP_VERSION",
    "CLAUDE_CODE_EXECPATH",
)
_PROVIDER_KEY_VARS: tuple[str, ...] = ("ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_API_KEY")


def _is_host_agent_var(name: str, env: dict[str, str]) -> bool:
    if name in _PARENT_SESSION_VARS or name in _HOST_AGENT_VARS:
        return True
    if name.startswith(_HOST_AGENT_VAR_PREFIXES):
        return True
    # The desktop app points its children at a local auth proxy with no key of its own; a
    # provider configured by the user (local llama.cpp, DeepSeek) comes with a key and stays.
    return name == "ANTHROPIC_BASE_URL" and not any(k in env for k in _PROVIDER_KEY_VARS)


def _child_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    parent = dict(os.environ)
    env = {k: v for k, v in parent.items() if not _is_host_agent_var(k, parent)}
    env.update(extra or {})
    return env


def _which_cmd(cmd: list[str]) -> list[str]:
    exe = shutil.which(cmd[0])
    return [exe or cmd[0], *cmd[1:]]


def kill_tree(proc: subprocess.Popen) -> None:
    """Terminate `proc` and its children (npx starts node, node starts the runtime)."""
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    else:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            proc.kill()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass


class AcpClient:
    """Minimal ACP client over stdio: requests, notifications, permission replies, traffic log."""

    def __init__(self, cmd: list[str], cwd: str, logger: NdjsonLogger, permission: str = "allow",
                 env: dict[str, str] | None = None) -> None:
        self.cmd = _which_cmd(cmd)
        self.cwd = cwd
        self.logger = logger
        self.permission = permission
        self.env = env if env is not None else _child_env()
        self.proc: subprocess.Popen | None = None
        self.notifications: list[dict[str, Any]] = []
        self.permission_requests: list[dict[str, Any]] = []
        self.unhandled_requests: list[str] = []
        self._ids = itertools.count(1)
        self._pending: dict[int, "queue.Queue[dict[str, Any]]"] = {}
        self._pending_lock = threading.Lock()
        self._send_lock = threading.Lock()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        kwargs: dict[str, Any] = {}
        if os.name != "nt":
            kwargs["start_new_session"] = True
        self.proc = subprocess.Popen(
            self.cmd, cwd=self.cwd, env=self.env, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kwargs,
        )
        for target in (self._read_stdout, self._read_stderr):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)

    def close(self, grace: float = 5.0) -> None:
        proc = self.proc
        if proc is None:
            return
        try:
            if proc.stdin and not proc.stdin.closed:
                proc.stdin.close()
        except OSError:
            pass
        try:
            proc.wait(timeout=grace)
        except subprocess.TimeoutExpired:
            kill_tree(proc)
        for t in self._threads:
            t.join(timeout=2)

    def _send(self, message: dict[str, Any]) -> None:
        assert self.proc is not None and self.proc.stdin is not None
        self.logger.write("send", message)
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        with self._send_lock:
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    def request(self, method: str, params: dict[str, Any], timeout: float = 120.0) -> dict[str, Any]:
        req_id = next(self._ids)
        box: "queue.Queue[dict[str, Any]]" = queue.Queue(maxsize=1)
        with self._pending_lock:
            self._pending[req_id] = box
        self._send({"jsonrpc": "2.0", "id": req_id, "method": method, "params": params})
        try:
            reply = box.get(timeout=timeout)
        except queue.Empty as exc:
            raise TimeoutError(f"{method}: no response in {timeout:.0f}s") from exc
        finally:
            with self._pending_lock:
                self._pending.pop(req_id, None)
        if "error" in reply:
            raise AcpError(method, reply["error"] or {})
        return reply.get("result") or {}

    def _read_stdout(self) -> None:
        assert self.proc is not None and self.proc.stdout is not None
        for raw in iter(self.proc.stdout.readline, b""):
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except json.JSONDecodeError:
                self.logger.write("recv-raw", line)
                continue
            self.logger.write("recv", msg)
            if not isinstance(msg, dict):
                continue
            if "method" in msg and "id" in msg:
                self._handle_agent_request(msg)
            elif "method" in msg:
                self.notifications.append(msg)
            elif "id" in msg:
                with self._pending_lock:
                    box = self._pending.get(msg["id"])
                if box is not None:
                    box.put(msg)
        with self._pending_lock:
            boxes = list(self._pending.values())
        for box in boxes:
            if box.empty():
                box.put({"error": {"code": -32000, "message": "agent closed stdout"}})

    def _read_stderr(self) -> None:
        assert self.proc is not None and self.proc.stderr is not None
        for raw in iter(self.proc.stderr.readline, b""):
            line = raw.decode("utf-8", errors="replace").rstrip()
            if line:
                self.logger.write("stderr", line)

    def _handle_agent_request(self, msg: dict[str, Any]) -> None:
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "session/request_permission":
            options = params.get("options") or []
            option_id = choose_permission_option(options, self.permission)
            tool_call = params.get("toolCall") or {}
            self.permission_requests.append({
                "tool_call_id": tool_call.get("toolCallId"),
                "title": tool_call.get("title"),
                "kind": tool_call.get("kind"),
                "option_kinds": [o.get("kind") for o in options],
                "answered": option_id,
            })
            outcome = ({"outcome": "selected", "optionId": option_id} if option_id
                       else {"outcome": "cancelled"})
            self._send({"jsonrpc": "2.0", "id": msg["id"], "result": {"outcome": outcome}})
            return
        self.unhandled_requests.append(str(method))
        self._send({"jsonrpc": "2.0", "id": msg["id"],
                    "error": {"code": -32601, "message": f"method not supported by probe: {method}"}})


# ---------------------------------------------------------------------------
# Observation helpers
# ---------------------------------------------------------------------------

def ledger_snapshot(repo: Path) -> dict[str, int]:
    """Line count of every hook ledger (`.along/.session/*/events.jsonl`) in the probe repo."""
    counts: dict[str, int] = {}
    for path in (repo / ".along" / ".session").glob("*/events.jsonl"):
        with open(path, "rb") as fh:
            counts[str(path)] = sum(1 for _ in fh)
    return counts


def ledger_new_events(repo: Path, before: dict[str, int]) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    for path in (repo / ".along" / ".session").glob("*/events.jsonl"):
        skip = before.get(str(path), 0)
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, line in enumerate(fh):
                if i < skip or not line.strip():
                    continue
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    events.append({"kind": "unparsable", "raw": line[:200]})
    return events


def _sha(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def find_usage(obj: Any, found: list[Any] | None = None, depth: int = 0) -> list[Any]:
    """Every value stored under a key that mentions usage or tokens."""
    found = [] if found is None else found
    if depth > 8 or len(found) > 20:
        return found
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(k, str) and ("usage" in k.lower() or "token" in k.lower()):
                found.append({k: v})
            else:
                find_usage(v, found, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            find_usage(v, found, depth + 1)
    return found


def summarize_updates(notifications: list[dict[str, Any]]) -> dict[str, Any]:
    text: list[str] = []
    tool_calls: dict[str, dict[str, Any]] = {}
    kinds: dict[str, int] = {}
    for note in notifications:
        if note.get("method") != "session/update":
            continue
        update = (note.get("params") or {}).get("update") or {}
        kind = str(update.get("sessionUpdate"))
        kinds[kind] = kinds.get(kind, 0) + 1
        if kind == "agent_message_chunk":
            content = update.get("content") or {}
            if content.get("type") == "text":
                text.append(str(content.get("text", "")))
        elif kind in ("tool_call", "tool_call_update"):
            tc_id = str(update.get("toolCallId"))
            entry = tool_calls.setdefault(tc_id, {})
            for field in ("title", "kind", "status"):
                if update.get(field) is not None:
                    entry[field] = update[field]
    return {"update_kinds": kinds, "agent_text": "".join(text), "tool_calls": list(tool_calls.values())}


# ---------------------------------------------------------------------------
# Probe runs
# ---------------------------------------------------------------------------

def _initialize(client: AcpClient, timeout: float) -> dict[str, Any]:
    return client.request("initialize", {
        "protocolVersion": PROTOCOL_VERSION,
        "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
        "clientInfo": CLIENT_INFO,
    }, timeout=timeout)


def bind_probe_session(repo: Path, slug: str, key: str) -> dict[str, Any]:
    """Bind `key` to the probe issue the way a runtime session would be bound."""
    env = _child_env({"ALONG_SESSION_KEY": key})
    proc = subprocess.run(_which_cmd(["along", "start", slug, "--approved", "--allow-dirty"]),
                          cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8",
                          errors="replace", check=False)
    return {"key": key, "rc": proc.returncode, "tail": (proc.stdout + proc.stderr).strip()[-300:]}


def _new_session(client: AcpClient, repo: Path, timeout: float) -> dict[str, Any]:
    return client.request("session/new", {"cwd": str(repo), "mcpServers": []}, timeout=timeout)


def _prompt(client: AcpClient, session_id: str, text: str, timeout: float) -> dict[str, Any]:
    return client.request("session/prompt", {
        "sessionId": session_id, "prompt": [{"type": "text", "text": text}],
    }, timeout=timeout)


def _codex_probe_mode(
    runtime: str,
    inference: bool,
    explicit_mode: str | None,
    environ: Mapping[str, str],
) -> str | None:
    """Return explicit mode, or non-Auto-review Codex mode when driven via Along inference."""
    if explicit_mode:
        return explicit_mode
    if runtime == "codex" and inference:
        return along_runtime_home.codex_sandbox_mode(environ, transport="acp")
    return None


def _hook_gap(runtime: str, tool_calls: int, hook_events: list[Any]) -> str | None:
    """Report when codex-acp ran tool calls with no Along hook events recorded."""
    if runtime == "codex" and tool_calls > 0 and not hook_events:
        return "codex-acp skips untrusted user hooks in an isolated CODEX_HOME"
    return None


def _prepare_probe_inference(
    runtime: str,
    inference_spec: str | bool | None,
    *,
    along_home: str | None = None,
) -> tuple[along_inference.Endpoint, along_inference.Launch] | None:
    if inference_spec is None or inference_spec is False:
        return None
    ep_name = None if inference_spec is True or inference_spec == "__default__" else str(inference_spec)
    ep = along_inference.resolve(ep_name, global_dir=along_home)
    ep = along_inference.ensure(ep, global_dir=along_home)
    launch = along_inference.runtime_launch(runtime, ep, global_dir=along_home)
    return ep, launch


def run_probe(runtime: str, repo: Path, scenario: str, *, permission: str = "allow",
              out_dir: Path = DEFAULT_OUT, slug: str = DEFAULT_SLUG, timeout: float = 300.0,
              mode: str | None = None, model: str | None = None,
              cmd: list[str] | None = None,
              inference: str | bool | None = None,
              along_home: str | Path | None = None) -> dict[str, Any]:
    spec = RUNTIMES.get(runtime, {"cmd": cmd or [], "hook_runtime": runtime})
    command = list(cmd or spec["cmd"])
    repo = repo.resolve()
    probe_along_home: Path | None = None
    if along_home is not None:
        probe_along_home = Path(tempfile.mkdtemp(prefix="along-acp-home-"))
        try:
            along_testenv.seed_home(str(probe_along_home), str(along_home))
            along_hostconfig.clear_cache()
            inf_pair = _prepare_probe_inference(
                runtime,
                inference,
                along_home=str(probe_along_home),
            )
        except BaseException:
            along_hostconfig.clear_cache()
            along_testenv.rmtree_robust(str(probe_along_home))
            raise
    else:
        inf_pair = _prepare_probe_inference(runtime, inference)
    with contextlib.ExitStack() as stack:
        if probe_along_home is not None:
            stack.callback(along_testenv.rmtree_robust, str(probe_along_home))
            stack.callback(along_hostconfig.clear_cache)
        probe_env: dict[str, str] | None = None
        redact_literals: dict[str, str] = {str(repo): "<probe-repo>"}
        if inf_pair is not None:
            inf_ep, launch = inf_pair
            probe_env = _child_env({**launch.env, **launch.secret_env})
            if runtime == "codex" and not cmd:
                codex_home_dir = Path(
                    stack.enter_context(along_runtime_home.temp_runtime_home("along-acp-codex-"))
                )
                along_runtime_home.prepare_codex_home(
                    str(codex_home_dir),
                    inf_ep,
                    launch,
                    repo_root=str(repo),
                )
                probe_env["CODEX_HOME"] = str(codex_home_dir)
            else:
                command.extend(launch.args)
            for secret_val in launch.secret_values():
                redact_literals[secret_val] = "<redacted>"
        if probe_along_home is not None:
            if probe_env is None:
                probe_env = _child_env({"ALONG_HOME": str(probe_along_home)})
            else:
                probe_env["ALONG_HOME"] = str(probe_along_home)
        redactor = ProbeRedactor(redact_literals)
        stem = scenario if scenario in SPECIAL_SCENARIOS else f"{scenario}-{permission}"
        log_path = out_dir / runtime / f"{stem}.ndjson"
        logger = NdjsonLogger(log_path, redactor)
        summary: dict[str, Any] = {
            "runtime": runtime, "scenario": scenario, "permission": permission,
            "command": " ".join(command), "started": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "os": sys.platform,
        }
        before = ledger_snapshot(repo)
        issues_sha = _sha(repo / PROJECTION_FILE)
        probe_existed = (repo / PROBE_FILE).exists()
        client = AcpClient(command, str(repo), logger, permission, env=probe_env)
        clients = [client]
        try:
            client.start()
            init = _initialize(client, timeout=min(timeout, 300))
            summary["agent_info"] = init.get("agentInfo")
            summary["agent_capabilities"] = init.get("agentCapabilities")
            summary["auth_methods"] = [m.get("id") for m in init.get("authMethods") or []]
            if scenario == "handshake":
                return summary
            new = _new_session(client, repo, timeout)
            session_id = str(new.get("sessionId"))
            summary["modes"] = new.get("modes")
            models = new.get("models")
            summary["models"] = models.get("availableModels") if isinstance(models, dict) else None
            summary["config_options"] = [o.get("id") for o in new.get("configOptions") or []] or None
            summary["binding"] = bind_probe_session(repo, slug, session_key(spec["hook_runtime"], session_id) or "")
            # Binding regenerates the projection; only changes after it are the agent's.
            issues_sha = _sha(repo / PROJECTION_FILE)
            before = ledger_snapshot(repo)
            effective_mode = _codex_probe_mode(runtime, inf_pair is not None, mode, os.environ)
            if effective_mode:
                client.request("session/set_mode", {"sessionId": session_id, "modeId": effective_mode}, timeout=60)
                summary["mode_set"] = effective_mode
            if model:
                # OpenCode exposes the model as a session config option, not via session/set_model.
                client.request("session/set_config_option",
                               {"sessionId": session_id, "configId": "model", "value": model}, timeout=60)
                summary["model_set"] = model
            started = time.monotonic()
            if scenario == "cancel":
                canceller = threading.Timer(
                    8.0, lambda: client.notify("session/cancel", {"sessionId": session_id}))
                canceller.start()
                try:
                    result = _prompt(client, session_id,
                                     "Count from 1 to 300, one number per line, with no other text.", timeout)
                finally:
                    canceller.cancel()
            elif scenario == "resume":
                _prompt(client, session_id,
                        f"Remember the word {RESUME_WORD}. Reply only with OK.", timeout)
                client.close()
                client = AcpClient(command, str(repo), logger, permission, env=probe_env)
                clients.append(client)
                client.start()
                init2 = _initialize(client, timeout=min(timeout, 300))
                caps = (init2.get("agentCapabilities") or {})
                params = {"sessionId": session_id, "cwd": str(repo), "mcpServers": []}
                if "resume" in (caps.get("sessionCapabilities") or {}):
                    client.request("session/resume", params, timeout=timeout)
                    summary["restored_via"] = "session/resume"
                elif caps.get("loadSession"):
                    client.request("session/load", params, timeout=timeout)
                    summary["restored_via"] = "session/load"
                else:
                    summary["restored_via"] = None
                # Only the reply after the restart counts as evidence of restored context.
                client.notifications.clear()
                result = _prompt(client, session_id,
                                 "What word did I ask you to remember? Reply with the word only.", timeout)
            else:
                result = _prompt(client, session_id, SCENARIOS[scenario], timeout)
            summary["elapsed_s"] = round(time.monotonic() - started, 1)
            summary["stop_reason"] = result.get("stopReason")
            summary["prompt_result_usage"] = find_usage(result)
        except (AcpError, TimeoutError, OSError) as exc:
            summary["error"] = redactor.text(str(exc))
        finally:
            for c in clients:
                c.close()
            notes = [n for c in clients for n in c.notifications]
            updates = summarize_updates(notes)
            summary.update({
                "update_kinds": updates["update_kinds"],
                "tool_calls": updates["tool_calls"],
                "agent_text": updates["agent_text"][-1500:],
                "update_usage": find_usage([n for n in notes if "usage" in json.dumps(n).lower()])[:5],
                "permission_requests": [p for c in clients for p in c.permission_requests],
                "unhandled_agent_requests": sorted({m for c in clients for m in c.unhandled_requests}),
            })
            events = ledger_new_events(repo, before)
            summary["hook_events"] = [
                {k: e.get(k) for k in ("kind", "session", "path", "ok", "gate", "reason") if e.get(k) is not None}
                for e in events
            ]
            hook_gap = _hook_gap(runtime, len(summary["tool_calls"]), summary["hook_events"])
            if hook_gap is not None:
                summary["hook_gap"] = hook_gap
            summary["effects"] = {
                "probe_file_created": (repo / PROBE_FILE).exists() and not probe_existed,
                "projection_changed": _sha(repo / PROJECTION_FILE) != issues_sha,
            }
            if scenario == "resume":
                summary["context_restored"] = RESUME_WORD.lower() in summary["agent_text"].lower()
            logger.close()
            summary_path = out_dir / runtime / f"{stem}.summary.json"
            summary_path.write_text(json.dumps(redactor.value(summary), indent=2, ensure_ascii=True) + "\n",
                                    encoding="utf-8", newline="\n")
            summary["log"] = str(log_path)
            summary["summary"] = str(summary_path)
        return summary


PROBE_ISSUE_BODY = """## Problem
Throwaway target for `tests/conformance/acp_probe.py`: runtimes driven over ACP edit this repository so the
probe can observe Along hooks, gates and permission requests.

## Requirements
- REQ-1: The probed runtime MUST be able to create `probe.txt` in the repository root.

## Acceptance Criteria
- [ ] `probe.txt` exists after the `create` scenario.
"""

PROBE_PLAN = """# Plan: ACP probe target

Execution Mode: Direct

## Steps

### Step 1: Probe edits
- **Changes**: the probed runtime creates `probe.txt` in the repository root.
- **Verification**: `acp_probe.py` checks that the file exists.

## Verification Plan
- `acp_probe.py run --scenario create` reports `probe_file_created: true`.
"""


def _fill_probe_issue(repo: Path, slug: str) -> None:
    """Replace the scaffold body of the probe issue and write its plan, so drafting accepts it."""
    issue = repo / ".along" / "ISSUES" / f"task--{slug}.md"
    text = issue.read_text(encoding="utf-8")
    marker = text.find("\n## ")
    head = text[:marker] if marker >= 0 else text
    head = head.replace("Describe the problem, goals, and background context here.", "").rstrip()
    issue.write_text(head + "\n\n" + PROBE_ISSUE_BODY, encoding="utf-8", newline="\n")
    plan = repo / ".along" / "ISSUES" / f"task--{slug}" / "plan.md"
    plan.parent.mkdir(parents=True, exist_ok=True)
    plan.write_text(PROBE_PLAN, encoding="utf-8", newline="\n")


def setup_repo(repo: Path | None, slug: str = DEFAULT_SLUG,
               runner: Callable[..., Any] = subprocess.run) -> Path:
    """Create a throwaway git repo with Along, runtime hooks and one issue with a drafted plan."""
    repo = Path(repo or tempfile.mkdtemp(prefix="along-acp-probe-")).resolve()
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "README.md").write_text("# ACP probe repository\n\nThrowaway target for acp_probe.py.\n",
                                    encoding="utf-8", newline="\n")
    steps: list[list[str] | Callable[[], None]] = [
        ["git", "init", "-q"],
        ["git", "config", "user.name", "along-acp-probe"],
        ["git", "config", "user.email", "probe@example.invalid"],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-m", "chore: probe repository"],
        ["along", "init", str(repo), "--profile", "standard", "--no-migrate"],
        ["along", "issue", "create", "task", slug, "--title", "ACP probe target", "--no-milestone"],
        lambda: _fill_probe_issue(repo, slug),
        ["along", "plan", "draft", slug],
        # The probe owns this throwaway plan. Agents read `plan_status` from the issue (AGENTS.md),
        # so a binding approved by `along start --approved` alone is not enough for them.
        ["along", "plan", "approve", slug],
        ["git", "add", "-A"],
        ["git", "commit", "-q", "-n", "-m", f"chore: along init for probe (refs #{slug})"],
    ]
    env = _child_env()
    for step in steps:
        if callable(step):
            step()
            continue
        proc = runner(_which_cmd(step), cwd=repo, env=env, capture_output=True, text=True,
                      encoding="utf-8", errors="replace", check=False)
        if proc.returncode != 0:
            raise RuntimeError(f"setup step failed ({proc.returncode}): {' '.join(step)}\n"
                               f"{(proc.stdout + proc.stderr)[-1500:]}")
    return repo


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="ACP conformance probe (real model calls; see README).")
    sub = parser.add_subparsers(dest="command", required=True)
    p_setup = sub.add_parser("setup", help="create a throwaway probe repository")
    p_setup.add_argument("--repo", type=Path, default=None)
    p_setup.add_argument("--slug", default=DEFAULT_SLUG)
    p_run = sub.add_parser("run", help="run one scenario against one runtime")
    p_run.add_argument("--runtime", required=True, help=f"one of {', '.join(RUNTIMES)} or a name with --cmd")
    p_run.add_argument("--cmd", default=None, help="JSON list overriding the agent command")
    p_run.add_argument("--repo", type=Path, required=True)
    p_run.add_argument("--scenario", required=True, choices=[*SCENARIOS, *SPECIAL_SCENARIOS])
    p_run.add_argument("--permission", choices=["allow", "reject"], default="allow")
    p_run.add_argument("--mode", default=None, help="ACP mode id for session/set_mode")
    p_run.add_argument("--along-home", type=Path, default=None,
                       help="host config directory holding config.yaml and optional .env (copied into temp ALONG_HOME)")
    p_run.add_argument("--model", default=None, help="model id set via session/set_config_option")
    p_run.add_argument("--slug", default=DEFAULT_SLUG)
    p_run.add_argument("--out", type=Path, default=DEFAULT_OUT)
    p_run.add_argument("--timeout", type=float, default=300.0)
    p_run.add_argument("--inference", nargs="?", const="__default__", default=None,
                       help="use configured host local inference endpoint (optional name; defaults to inference.default)")
    p_redact = sub.add_parser("redact", help="re-redact recorded fixtures in place (review step)")
    p_redact.add_argument("paths", nargs="*", type=Path, default=[DEFAULT_OUT])
    p_redact.add_argument("--repo", type=Path, default=None, help="probe repo path to mask as <probe-repo>")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    if args.command == "setup":
        try:
            repo = setup_repo(args.repo, args.slug)
        except RuntimeError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1
        print(repo)
        return 0
    if args.command == "redact":
        redactor = ProbeRedactor({str(args.repo.resolve()): "<probe-repo>"} if args.repo else None)
        changed = 0
        for root in args.paths:
            files = [root] if root.is_file() else sorted(
                p for p in root.rglob("*") if p.suffix in (".ndjson", ".json"))
            for path in files:
                if redact_fixture(path, redactor):
                    changed += 1
                    print(f"-> redacted {path}")
        print(f"{changed} file(s) changed")
        return 0
    cmd = json.loads(args.cmd) if args.cmd else None
    if args.inference is not None and cmd:
        print("[Error] --inference and --cmd are mutually exclusive", file=sys.stderr)
        return 2
    if args.runtime not in RUNTIMES and not cmd:
        print(f"[Error] unknown runtime {args.runtime!r}; pass --cmd", file=sys.stderr)
        return 2
    try:
        summary = run_probe(args.runtime, args.repo, args.scenario, permission=args.permission,
                            out_dir=args.out, slug=args.slug, timeout=args.timeout, mode=args.mode,
                            model=args.model, cmd=cmd, inference=args.inference,
                            along_home=args.along_home)
    except along_inference.InferenceUnavailable as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1
    except along_inference.InferenceError as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 2
    print(json.dumps({k: summary.get(k) for k in (
        "runtime", "scenario", "permission", "stop_reason", "error", "permission_requests",
        "hook_events", "effects", "summary")}, indent=2, ensure_ascii=True))
    return 1 if summary.get("error") else 0


if __name__ == "__main__":
    raise SystemExit(main())
