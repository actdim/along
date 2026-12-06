#!/usr/bin/env python3
"""alongkit.webdev.daemon - Interactive browser session daemon and transcript recorder (REQ-10)."""

from __future__ import annotations

import http.server
import json
import os
import secrets
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import ruamel.yaml

from .. import entities, proc, repo, textio
from . import browser, capture, config, redact, services, session, steps


DEFAULT_IDLE_TIMEOUT_SECONDS = 900  # 15 minutes


def get_session_info_path(repo_root: str) -> str:
    """Return path to active session JSON file."""
    sdir = repo.state_dir(repo_root)
    return os.path.join(sdir, ".session", "webdev_session.json")


def read_session_info(repo_root: str) -> Optional[Dict[str, Any]]:
    """Read session info if active session file exists and is valid."""
    path = get_session_info_path(repo_root)
    if not os.path.isfile(path):
        return None
    try:
        raw = textio.read_text(path)
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("port") and data.get("token"):
            return data
    except (OSError, ValueError, TypeError):
        pass
    return None


class InteractiveSessionServer:
    """HTTP daemon managing an interactive browser session."""

    def __init__(
        self,
        repo_root: str,
        issue_key: str,
        service_names: Optional[List[str]] = None,
        idle_timeout_seconds: int = DEFAULT_IDLE_TIMEOUT_SECONDS,
        port: int = 0,
        headed: bool = False,
    ):
        self.repo_root = os.path.abspath(repo_root)
        self.issue_key = issue_key
        self.service_names = service_names or []
        self.idle_timeout_seconds = idle_timeout_seconds
        self.requested_port = port
        self.headed = headed

        self.token = secrets.token_hex(16)
        self.transcript: List[Dict[str, Any]] = []
        self.last_active_time = time.monotonic()
        self.is_running = False

        self.httpd: Optional[http.server.HTTPServer] = None
        self.server_thread: Optional[threading.Thread] = None
        self.watchdog_thread: Optional[threading.Thread] = None

        self.b_proc: Optional[browser.BrowserProcess] = None
        self.pw: Optional[Any] = None
        self.page: Optional[Any] = None
        self.startup_error: Optional[str] = None
        self.redactor = redact.Redactor()
        self.harvester = capture.DiagnosticsHarvester(redactor=self.redactor)

    def start(self) -> Dict[str, Any]:
        """Start services, browser, and HTTP daemon."""
        if self.service_names:
            services.serve_up(self.repo_root, service_names=self.service_names)

        server_instance = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format_str: str, *args: Any) -> None:
                # Suppress normal HTTP logging
                pass

            def _authenticate(self) -> bool:
                auth = self.headers.get("Authorization", "")
                if auth == f"Bearer {server_instance.token}":
                    return True
                return False

            def _send_json(self, status_code: int, data: Dict[str, Any]) -> None:
                body = json.dumps(data, indent=2).encode("utf-8")
                self.send_response(status_code)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:
                server_instance.last_active_time = time.monotonic()
                if self.path in ("/status", "/health"):
                    if not self._authenticate():
                        self._send_json(401, {"ok": False, "error": "Unauthorized"})
                        return
                    self._send_json(200, {
                        "ok": True,
                        "alive": True,
                        "browser_ready": server_instance.page is not None,
                        "startup_error": server_instance.startup_error,
                        "issue": server_instance.issue_key,
                        "steps_count": len(server_instance.transcript),
                        "services": server_instance.service_names,
                    })
                    return
                self._send_json(404, {"ok": False, "error": "Not Found"})

            def do_POST(self) -> None:
                server_instance.last_active_time = time.monotonic()
                if not self._authenticate():
                    self._send_json(401, {"ok": False, "error": "Unauthorized"})
                    return

                length = int(self.headers.get("Content-Length", 0))
                raw_body = self.rfile.read(length).decode("utf-8") if length > 0 else "{}"
                try:
                    payload = json.loads(raw_body)
                except ValueError:
                    self._send_json(400, {"ok": False, "error": "Invalid JSON body"})
                    return

                if self.path == "/step":
                    step_obj = payload.get("step")
                    if not isinstance(step_obj, dict):
                        self._send_json(400, {"ok": False, "error": "Missing 'step' object"})
                        return
                    res = server_instance.execute_step(step_obj)
                    self._send_json(200, res)
                    return

                elif self.path == "/batch":
                    step_list = payload.get("steps")
                    if not isinstance(step_list, list):
                        self._send_json(400, {"ok": False, "error": "Missing 'steps' array"})
                        return
                    results_list = []
                    for stp in step_list:
                        if isinstance(stp, dict):
                            results_list.append(server_instance.execute_step(stp))
                    self._send_json(200, {
                        "ok": True,
                        "executed_count": len(results_list),
                        "transcript_count": len(server_instance.transcript),
                        "results": results_list,
                    })
                    return

                elif self.path == "/save":
                    out_path = payload.get("path") or "scenario.yaml"
                    issue_slug = payload.get("issue") or server_instance.issue_key
                    title = payload.get("title") or f"Recorded scenario for {issue_slug}"
                    saved_path = server_instance.save_transcript(out_path, issue_slug, title)
                    self._send_json(200, {
                        "ok": True,
                        "saved_to": saved_path,
                        "steps_count": len(server_instance.transcript),
                    })
                    return

                elif self.path == "/stop":
                    info_path = get_session_info_path(server_instance.repo_root)
                    if os.path.isfile(info_path):
                        try:
                            os.remove(info_path)
                        except OSError:
                            pass
                    self._send_json(200, {"ok": True, "message": "Stopping session"})
                    threading.Thread(target=server_instance.shutdown).start()
                    return

                self._send_json(404, {"ok": False, "error": "Not Found"})

        self.httpd = http.server.HTTPServer(("127.0.0.1", self.requested_port), Handler)
        bound_port = self.httpd.server_port
        self.is_running = True

        ready_event = threading.Event()

        def _worker_target() -> None:
            is_hermetic = os.environ.get("ALONG_WEBDEV_HERMETIC") == "1"
            if not is_hermetic:
                try:
                    b_proc, (pw, page) = session.create_browser_session(
                        self.repo_root,
                        headed=self.headed,
                    )
                    self.b_proc = b_proc
                    self.pw = pw
                    self.page = page
                    self.harvester.attach(page)
                except (RuntimeError, OSError, ValueError) as exc:
                    self.startup_error = str(exc)
                    print(f"[Error] Interactive browser launch failed: {exc}", file=sys.stderr)
            ready_event.set()
            if self.httpd:
                self.httpd.serve_forever()

            # Clean teardown on the same thread where Playwright was initialized
            if self.page:
                try:
                    self.page.close()
                except (RuntimeError, OSError, AttributeError):
                    pass
                self.page = None

            if self.pw:
                try:
                    self.pw.stop()
                except (RuntimeError, OSError, AttributeError):
                    pass
                self.pw = None

            if self.b_proc:
                try:
                    self.b_proc.close()
                except (RuntimeError, OSError, AttributeError):
                    pass
                self.b_proc = None


        self.server_thread = threading.Thread(target=_worker_target, daemon=True)
        self.server_thread.start()
        ready_event.wait(timeout=25.0)

        # Start idle watchdog
        self.watchdog_thread = threading.Thread(target=self._watchdog_loop, daemon=True)
        self.watchdog_thread.start()

        # Write session info file
        info_path = get_session_info_path(self.repo_root)
        os.makedirs(os.path.dirname(info_path), exist_ok=True)
        session_data = {
            "port": bound_port,
            "token": self.token,
            "pid": os.getpid(),
            "issue": self.issue_key,
            "services": self.service_names,
            "created_at": time.time(),
        }
        textio.write_text(info_path, json.dumps(session_data, indent=2))

        return session_data

    def execute_step(self, step_obj: Dict[str, Any]) -> Dict[str, Any]:
        """Execute a single step against active page and record into transcript."""
        try:
            steps.validate_step(step_obj)
        except ValueError as exc:
            return {"ok": False, "error": str(exc), "step": step_obj}

        is_hermetic = os.environ.get("ALONG_WEBDEV_HERMETIC") == "1"
        if not is_hermetic and self.page is None:
            return {
                "ok": False,
                "error": self.startup_error or "Browser page is not initialized for this session.",
                "step": step_obj,
            }

        if self.page:
            try:
                steps.execute_step(
                    self.page,
                    step_obj,
                    harvester=self.harvester,
                    redactor=self.redactor,
                    headed=self.headed,
                )
            except steps.step_execution_errors() as exc:
                return {"ok": False, "error": str(exc), "step": step_obj}

        self.transcript.append(step_obj)
        return {"ok": True, "step": step_obj, "transcript_index": len(self.transcript) - 1}

    def save_transcript(self, output_path: str, issue_slug: str, title: str) -> str:
        """Convert transcript steps into scenario YAML file."""
        cfg = config.load_config(self.repo_root)
        origins: List[str] = list(cfg.origins)
        for stp in self.transcript:
            nav_url = stp.get("url") or stp.get("goto") or stp.get("navigate")
            if isinstance(nav_url, str):
                orig = session.get_origin(nav_url)
                if orig and orig not in origins:
                    origins.append(orig)
        if not origins:
            origins = ["http://localhost:5173", "http://localhost:8000"]

        scenario_data: Dict[str, Any] = {
            "meta": {
                "issue": issue_slug,
                "title": title,
            },
            "services": self.service_names,
            "defaults": {
                "origins": origins,
                "viewport": cfg.defaults.get("viewport") or "desktop-1280x800",
                "theme": cfg.defaults.get("theme") or "light",
            },
            "checks": [
                {
                    "id": "C1",
                    "title": title,
                    "steps": list(self.transcript),
                }
            ],
        }

        abs_out = os.path.join(self.repo_root, output_path) if not os.path.isabs(output_path) else output_path
        os.makedirs(os.path.dirname(abs_out), exist_ok=True)

        yaml = ruamel.yaml.YAML()
        yaml.default_flow_style = False
        with open(abs_out, "w", encoding="utf-8") as f:
            yaml.dump(scenario_data, f)

        return abs_out

    def _watchdog_loop(self) -> None:
        """Monitor idle duration and auto-shutdown if idle timeout exceeded."""
        while self.is_running:
            time.sleep(5)
            if time.monotonic() - self.last_active_time > self.idle_timeout_seconds:
                self.shutdown()
                break

    def shutdown(self) -> None:
        """Shutdown HTTP daemon, triggering thread-local resource cleanup."""
        self.is_running = False

        if self.httpd:
            try:
                self.httpd.shutdown()
            except (RuntimeError, OSError, AttributeError):
                pass
            self.httpd = None

        info_path = get_session_info_path(self.repo_root)
        if os.path.isfile(info_path):
            try:
                os.remove(info_path)
            except OSError:
                pass


def _dispatch_request(
    repo_root: str,
    endpoint: str,
    method: str = "GET",
    payload: Optional[Dict[str, Any]] = None,
    timeout: float = 30.0,
) -> Dict[str, Any]:
    """Helper to dispatch request to running session daemon."""
    info = read_session_info(repo_root)
    if not info:
        raise RuntimeError("No active webdev session found. Run 'along webdev session start' first.")

    port = info["port"]
    token = info["token"]
    url = f"http://127.0.0.1:{port}{endpoint}"

    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }
    data_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None

    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            content = resp.read().decode("utf-8")
            return json.loads(content)
    except urllib.error.HTTPError as http_err:
        err_content = http_err.read().decode("utf-8")
        try:
            return json.loads(err_content)
        except ValueError:
            return {"ok": False, "error": f"HTTP {http_err.code}: {http_err.reason}"}
    except (urllib.error.URLError, ConnectionError, OSError) as net_err:
        raise RuntimeError(f"Failed to communicate with webdev session daemon: {net_err}") from net_err


def run_daemon_worker(
    repo_root: str,
    issue_key: str,
    services_list: Optional[List[str]] = None,
    headed: bool = False,
    idle_timeout: int = DEFAULT_IDLE_TIMEOUT_SECONDS,
) -> int:
    """Run interactive session server in the foreground until stopped or timed out."""
    server = InteractiveSessionServer(
        repo_root=repo_root,
        issue_key=issue_key,
        service_names=services_list,
        idle_timeout_seconds=idle_timeout,
        headed=headed,
    )
    server.start()
    try:
        while server.is_running:
            time.sleep(0.5)
    except (KeyboardInterrupt, SystemExit):
        server.shutdown()
        print("\n[Along WebDev] Session worker terminated.")
    return 0


def session_start(
    repo_root: str,
    issue_key: str,
    services_list: Optional[List[str]] = None,
    headed: bool = False,
    idle_timeout: int = DEFAULT_IDLE_TIMEOUT_SECONDS,
    spawn_process: bool = False,
) -> Dict[str, Any]:
    """Start interactive session daemon."""
    existing = read_session_info(repo_root)
    if existing:
        pid = existing.get("pid")
        from .services import is_pid_alive
        if pid and is_pid_alive(pid):
            try:
                _dispatch_request(repo_root, "/status", method="GET")
                return {"ok": True, "already_running": True, "session": existing}
            except (RuntimeError, OSError):
                pass
        session_stop(repo_root)

    if spawn_process:
        script_path = os.path.join(repo_root, "scripts", "along_webdev.py")
        if not os.path.isfile(script_path):
            script_path = sys.argv[0]
        cmd = [
            sys.executable,
            script_path,
            "session",
            "_worker",
            "--issue",
            issue_key,
        ]
        if headed:
            cmd.append("--headed")

        log_path = os.path.join(repo_root, ".along", ".session", "webdev_daemon.log")
        os.makedirs(os.path.dirname(log_path), exist_ok=True)
        log_handle = open(log_path, "w", encoding="utf-8")
        spawn_kwargs = proc.spawn_group_kwargs()
        p = subprocess.Popen(
            cmd,
            cwd=repo_root,
            stdin=subprocess.DEVNULL,
            stdout=log_handle,
            stderr=subprocess.STDOUT,
            **spawn_kwargs,
        )

        deadline = time.monotonic() + 15.0
        while time.monotonic() < deadline:
            time.sleep(0.2)
            if p.poll() is not None:
                log_handle.close()
                with open(log_path, "r", encoding="utf-8", errors="replace") as f:
                    err_text = f.read()
                raise RuntimeError(f"Daemon process exited prematurely (code {p.returncode}): {err_text}")
            info = read_session_info(repo_root)
            if info:
                try:
                    st = _dispatch_request(repo_root, "/status")
                    log_handle.close()
                    if st.get("startup_error"):
                        session_stop(repo_root)
                        raise RuntimeError(f"Interactive browser session failed to start: {st['startup_error']}")
                    return {"ok": True, "already_running": False, "session": info}
                except (ConnectionError, urllib.error.URLError, OSError):
                    pass
                except RuntimeError as exc:
                    if "Interactive browser session failed to start" in str(exc):
                        raise
                    pass
        log_handle.close()
        raise TimeoutError("Timed out waiting for session daemon to start.")

    daemon = InteractiveSessionServer(
        repo_root=repo_root,
        issue_key=issue_key,
        service_names=services_list,
        idle_timeout_seconds=idle_timeout,
        headed=headed,
    )
    session_data = daemon.start()
    return {"ok": True, "already_running": False, "session": session_data}


def session_step(repo_root: str, step_obj: Dict[str, Any]) -> Dict[str, Any]:
    """Execute single step in active session."""
    is_interactive = any(k in step_obj for k in ("wait_for_user", "pause")) or step_obj.get("action") in ("wait_for_user", "pause")
    req_timeout = 300.0 if is_interactive else 30.0
    return _dispatch_request(repo_root, "/step", method="POST", payload={"step": step_obj}, timeout=req_timeout)


def session_batch(repo_root: str, step_list: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Execute batch of steps in active session."""
    has_interactive = any(
        isinstance(s, dict) and (any(k in s for k in ("wait_for_user", "pause")) or s.get("action") in ("wait_for_user", "pause"))
        for s in step_list
    )
    req_timeout = 300.0 if has_interactive else 60.0
    return _dispatch_request(repo_root, "/batch", method="POST", payload={"steps": step_list}, timeout=req_timeout)


def session_save(
    repo_root: str,
    output_path: str,
    issue: Optional[str] = None,
    title: Optional[str] = None,
) -> Dict[str, Any]:
    """Save session transcript to scenario file."""
    payload = {"path": output_path}
    if issue:
        payload["issue"] = issue
    if title:
        payload["title"] = title
    return _dispatch_request(repo_root, "/save", method="POST", payload=payload)


def session_status(repo_root: str) -> Dict[str, Any]:
    """Check status of active session."""
    info = read_session_info(repo_root)
    if not info:
        return {"ok": True, "alive": False, "steps_count": 0}
    try:
        return _dispatch_request(repo_root, "/status", method="GET")
    except (RuntimeError, OSError):
        session_stop(repo_root)
        return {"ok": True, "alive": False, "steps_count": 0}


def session_stop(repo_root: str) -> Dict[str, Any]:
    """Stop active session."""
    info = read_session_info(repo_root)
    if not info:
        return {"ok": True, "already_stopped": True}

    res: Dict[str, Any] = {}
    try:
        res = _dispatch_request(repo_root, "/stop", method="POST")
    except (RuntimeError, OSError, ConnectionError, urllib.error.URLError):
        pass

    pid = info.get("pid")
    if pid and pid != os.getpid():
        from .services import is_pid_alive
        if is_pid_alive(pid):
            proc.kill_process_tree(pid, grace=2.0)

    info_path = get_session_info_path(repo_root)
    if os.path.isfile(info_path):
        try:
            os.remove(info_path)
        except OSError:
            pass

    return {"ok": True, "stopped": True, "dispatch_result": res}


def normalize_step_payload(raw: Any) -> Dict[str, Any]:
    """Parse step payload from string, list of tokens, @file reference, or shorthand."""
    if isinstance(raw, list):
        raw = " ".join(raw)
    if not isinstance(raw, str):
        if isinstance(raw, dict):
            steps.validate_step(raw)
            return raw
        raise ValueError(f"Invalid step payload type: {type(raw)}")

    raw = raw.strip()
    if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
        raw = raw[1:-1].strip()

    target_file = raw[1:] if raw.startswith("@") else raw
    if os.path.isfile(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            raw = f.read().strip()
        if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
            raw = raw[1:-1].strip()

    parsed_dict: Optional[Dict[str, Any]] = None
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            parsed_dict = parsed
    except ValueError:
        pass

    if parsed_dict is None:
        try:
            yaml = ruamel.yaml.YAML(typ="safe")
            parsed = yaml.load(raw)
            if isinstance(parsed, dict):
                parsed_dict = parsed
        except (ruamel.yaml.YAMLError, ValueError, TypeError):
            pass

    if parsed_dict is None and "=" in raw and "{" not in raw and "\n" not in raw:
        k, v = raw.split("=", 1)
        k, v = k.strip(), v.strip()
        if (v.startswith("'") and v.endswith("'")) or (v.startswith('"') and v.endswith('"')):
            v = v[1:-1]
        parsed_dict = {k: v}

    if parsed_dict is not None:
        steps.validate_step(parsed_dict)
        return parsed_dict

    raise ValueError(
        f"Could not parse step payload as a valid JSON/YAML step or key=value: {raw}. "
        "Examples: --goto http://127.0.0.1:8765, --screenshot out.png, goto=http://127.0.0.1:8765, "
        "or '{\"action\": \"goto\", \"url\": \"http://127.0.0.1:8765\"}'."
    )


def normalize_batch_payload(raw: Any) -> List[Dict[str, Any]]:
    """Parse batch steps payload from string, list of tokens, @file reference, or list."""
    if isinstance(raw, list):
        if all(isinstance(item, dict) for item in raw):
            return raw
        raw = " ".join(raw)
    if not isinstance(raw, str):
        raise ValueError(f"Invalid batch payload type: {type(raw)}")

    raw = raw.strip()
    if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
        raw = raw[1:-1].strip()

    target_file = raw[1:] if raw.startswith("@") else raw
    if os.path.isfile(target_file):
        with open(target_file, "r", encoding="utf-8") as f:
            raw = f.read().strip()
        if (raw.startswith("'") and raw.endswith("'")) or (raw.startswith('"') and raw.endswith('"')):
            raw = raw[1:-1].strip()

    try:
        parsed = json.loads(raw)
        if isinstance(parsed, list):
            return parsed
    except ValueError:
        pass

    try:
        yaml = ruamel.yaml.YAML(typ="safe")
        parsed = yaml.load(raw)
        if isinstance(parsed, list):
            return parsed
    except (ruamel.yaml.YAMLError, ValueError, TypeError):
        pass

    raise ValueError(f"Could not parse batch payload as JSON or YAML array: {raw}")


def handle_session_cli(args: Any) -> int:
    """CLI handler for 'along webdev session' (REQ-10)."""
    repo_root = repo.find_repo_root()
    action = args.action

    if action == "start":
        issue_key = getattr(args, "issue", None)
        if not issue_key:
            active, _ = entities.resolve_active_issue(repo_root)
            issue_key = active["slug"] if active else "scratch"
        try:
            res = session_start(repo_root, issue_key=issue_key, headed=getattr(args, "headed", False), spawn_process=True)
        except (RuntimeError, TimeoutError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1
        if getattr(args, "json", False):
            print(json.dumps(res, indent=2))
        else:
            print(f"Session started on port {res.get('session', {}).get('port')} (issue: {issue_key})")
        return 0

    elif action == "_worker":
        issue_key = getattr(args, "issue", None) or "scratch"
        return run_daemon_worker(repo_root, issue_key=issue_key, headed=getattr(args, "headed", False))

    elif action == "status":
        try:
            res = session_status(repo_root)
            if getattr(args, "json", False):
                print(json.dumps(res, indent=2))
            else:
                print(f"Session status: alive={res.get('alive')}, steps={res.get('steps_count')}")
            return 0
        except (RuntimeError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    elif action == "step":
        step_data = None
        if getattr(args, "goto", None):
            step_data = {"goto": args.goto}
        elif getattr(args, "click", None):
            step_data = {"click": args.click}
        elif getattr(args, "fill", None):
            step_data = {"fill": {"locator": args.fill[0], "text": args.fill[1]}}
        elif getattr(args, "screenshot", None) is not None:
            shot_path = args.screenshot.strip()
            step_data = {"screenshot": {"path": shot_path}} if shot_path else {"screenshot": True}
        elif getattr(args, "step", None):
            try:
                step_data = normalize_step_payload(args.step)
            except ValueError as err:
                print(f"[Error] {err}", file=sys.stderr)
                return 2
        else:
            print("[Error] Step specification required. Pass --goto, --click, --fill, --screenshot, or --step.", file=sys.stderr)
            return 2

        try:
            res = session_step(repo_root, step_data)
            if getattr(args, "json", False):
                print(json.dumps(res, indent=2))
            else:
                print(f"Step executed: ok={res.get('ok')}")
            return 0 if res.get("ok") else 1
        except (RuntimeError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    elif action == "batch":
        if not getattr(args, "batch", None):
            print("[Error] --batch argument required for 'session batch'.", file=sys.stderr)
            return 2
        try:
            batch_data = normalize_batch_payload(args.batch)
        except ValueError as err:
            print(f"[Error] {err}", file=sys.stderr)
            return 2
        try:
            res = session_batch(repo_root, batch_data)
            if getattr(args, "json", False):
                print(json.dumps(res, indent=2))
            else:
                print(f"Batch executed: count={res.get('executed_count')}")
            return 0 if res.get("ok") else 1
        except (RuntimeError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    elif action == "save":
        target_path = args.save_as or "scenario.yaml"
        issue_key = getattr(args, "issue", None)
        try:
            res = session_save(repo_root, target_path, issue=issue_key)
            if getattr(args, "json", False):
                print(json.dumps(res, indent=2))
            else:
                print(f"Session saved to {res.get('saved_to')} ({res.get('steps_count')} steps)")
            return 0
        except (RuntimeError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    elif action == "stop":
        try:
            res = session_stop(repo_root)
            if getattr(args, "json", False):
                print(json.dumps(res, indent=2))
            else:
                print("Session stopped.")
            return 0
        except (RuntimeError, OSError) as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 1

    return 2
