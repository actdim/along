#!/usr/bin/env python3
"""
alongkit.commands.daemon - Modular CLI command router for along daemon.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import argparse
import json
import os
from pathlib import Path
import sys
import threading
from typing import Any, Dict, List, Optional
import webbrowser

from alongkit import auth, daemon, service_config
from alongkit.exceptions import CommandError, ValidationError
from .common import check_unknown_args


def _add_service_runtime_flags(parser: argparse.ArgumentParser) -> None:
    """Attach shared runner/web-service flags cleanly to a parser."""
    parser.add_argument("--poll-interval", type=float, default=None, help="Polling interval in seconds (default: 5.0)")
    parser.add_argument("--concurrency", type=int, default=None, help="Max concurrent worker subprocesses (forces --worktree when > 1)")
    parser.add_argument("--worktree", action="store_true", help="Execute runs in isolated git worktrees")
    parser.add_argument("--dry-run", action="store_true", help="Simulate execution without modifying state")
    parser.add_argument("--config", dest="service_config_path", default=None, help="Path to host-external service config YAML/JSON")
    parser.add_argument("--host", default=None, help="Web server bind host (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=None, help="Web server port (default: 8787)")
    parser.add_argument("--allow-insecure-bind", action="store_true", help="Allow binding non-localhost interface without TLS proxy")
    parser.add_argument("--no-browser", action="store_true", help="Do not open browser automatically")


def build_parser() -> argparse.ArgumentParser:
    """Construct command-line parser for along daemon."""
    parser = argparse.ArgumentParser(
        prog="along daemon",
        usage="Usage: along daemon [--web [options]] | [start|stop|status|logs] [options]",
        description="VPS host runner daemon, unified web dashboard service, and Telegram ingress dispatcher.",
        allow_abbrev=False,
    )
    parser.add_argument("--web", action="store_true", help="Run unified daemon + authenticated web dashboard service in foreground")
    _add_service_runtime_flags(parser)

    sub = parser.add_subparsers(dest="subcmd")

    # along daemon start
    p_start = sub.add_parser(
        "start",
        usage="Usage: along daemon start [options]",
        help="Start runner daemon (optionally with --web dashboard service)",
    )
    p_start.add_argument("--web", action="store_true", help="Run unified daemon + authenticated web dashboard service in foreground")
    p_start.add_argument("--foreground", "-F", action="store_true", help="Run daemon in foreground (blocking)")
    _add_service_runtime_flags(p_start)

    # along daemon stop
    sub.add_parser("stop", help="Stop running background runner daemon")

    # along daemon status
    p_status = sub.add_parser("status", help="Show runner daemon status and active task")
    p_status.add_argument("--json", action="store_true", help="Format output as JSON")

    # along daemon logs
    p_logs = sub.add_parser("logs", help="View or tail daemon execution logs")
    p_logs.add_argument("-f", "--follow", action="store_true", help="Follow log output in real time")
    p_logs.add_argument("--tail", "-n", type=int, default=50, help="Number of trailing lines to view (default: 50)")

    return parser


def build_serve_parser() -> argparse.ArgumentParser:
    """Construct command-line parser for `along serve`."""
    parser = argparse.ArgumentParser(
        prog="along serve",
        usage="Usage: along serve [options]",
        description="Start unified Along daemon supervisor, Telegram ingress, and authenticated web dashboard service.",
        allow_abbrev=False,
    )
    _add_service_runtime_flags(parser)
    return parser


def validate_service_bind_config(cfg: service_config.ServiceConfig) -> None:
    """Refuse non-localhost plain HTTP binding unless explicitly opted in or behind HTTPS proxy."""
    if auth.is_localhost_bind_host(cfg.host):
        return
    if cfg.allow_insecure_bind:
        return
    pub = (cfg.public_url or "").strip().lower()
    if cfg.trusted_proxy and pub.startswith("https://"):
        return
    raise CommandError(
        f"Refusing to bind Along service to non-localhost address '{cfg.host}:{cfg.port}' over plain HTTP. "
        "Operator cookies and Telegram Login Widget auth require localhost or HTTPS. "
        "Keep default '127.0.0.1' with an SSH tunnel (ssh -N -L 8787:127.0.0.1:8787 <vps>) or Tailscale Serve, "
        "set 'trusted_proxy: true' + 'public_url: https://...' under 'service:' in ~/.along/config.yaml behind Caddy/Nginx, "
        "or pass '--allow-insecure-bind' explicitly if on an isolated private link.",
        exit_code=2,
    )


def _import_web_service_stack():
    """Lazy-import Uvicorn and dashboard FastAPI app, keeping headless CLI 100% FastAPI-free."""
    pkg_repo_root = str(Path(__file__).resolve().parents[3])
    if (Path(pkg_repo_root) / "dashboard").is_dir() and pkg_repo_root not in sys.path:
        sys.path.insert(0, pkg_repo_root)
    try:
        import uvicorn
        from dashboard.app import create_app, find_agents_dir
    except ImportError as exc:
        raise CommandError(
            "FastAPI/Uvicorn dashboard dependencies are not installed. "
            "Install with: pip install 'actdim-along[dash]' or run via 'uv run along serve'.",
            exit_code=1,
        ) from exc
    return uvicorn, create_app, find_agents_dir


def run_web_service(
    repo_root: str,
    *,
    host: Optional[str] = None,
    port: Optional[int] = None,
    service_config_path: Optional[str] = None,
    concurrency: Optional[int] = None,
    worktree: bool = False,
    poll_interval: Optional[float] = None,
    dry_run: bool = False,
    allow_insecure_bind: bool = False,
    open_browser: bool = False,
) -> int:
    """Start unified single-process RunnerDaemon + authenticated FastAPI/Uvicorn service."""
    cli_overrides: Dict[str, Any] = {}
    if host:
        cli_overrides["host"] = host
    if port is not None:
        cli_overrides["port"] = port
    if concurrency is not None:
        cli_overrides["concurrency"] = concurrency
    if worktree:
        cli_overrides["worktree"] = True
    if poll_interval is not None:
        cli_overrides["poll_interval"] = poll_interval
    if allow_insecure_bind:
        cli_overrides["allow_insecure_bind"] = True

    try:
        cfg = service_config.load_service_config(
            repo_root,
            service_config_path=service_config_path,
            cli_overrides=cli_overrides,
        )
    except (FileNotFoundError, ValueError) as exc:
        raise ValidationError(str(exc)) from exc

    service_config.log_config_warnings(cfg.warnings)
    validate_service_bind_config(cfg)

    if not dry_run:
        try:
            op = service_config.resolve_operational_defaults(
                repo_root,
                service_config_path=service_config_path,
            )
            service_config.preflight_runtime(op)
        except service_config.RuntimeNotConfiguredError as exc:
            print(f"[Warning] {exc}", file=sys.stderr)

    status = daemon.get_daemon_status(repo_root)
    if status.get("running"):
        pid = status.get("pid")
        raise CommandError(
            f"Runner daemon is already running for this repository (PID {pid}). Stop it first with 'along daemon stop'.",
            exit_code=1,
        )

    uvicorn, create_app, find_agents_dir = _import_web_service_stack()

    agents_dir = find_agents_dir(repo_root)
    if not agents_dir.exists():
        raise CommandError(
            f"No .along/ directory found in {repo_root} or parent directories.",
            exit_code=1,
        )

    if not daemon.acquire_pid_file(repo_root):
        existing_pid = daemon.read_pid(repo_root)
        raise CommandError(
            f"Could not acquire daemon PID lock (held by PID {existing_pid}).",
            exit_code=1,
        )

    daemon_inst = daemon.RunnerDaemon(
        repo_root=repo_root,
        poll_interval=cfg.poll_interval,
        use_worktree=cfg.worktree,
        dry_run=dry_run,
        log_to_stdout=True,
        service_config_path=service_config_path,
        concurrency=cfg.concurrency,
    )
    app = create_app(
        agents_dir,
        service_mode=True,
        supervisor=daemon_inst,
        auth_provider=daemon_inst.auth_provider,
    )

    uv_config = uvicorn.Config(app, host=cfg.host, port=cfg.port, log_level="warning")
    server = uvicorn.Server(uv_config)
    daemon_exit: Dict[str, int] = {"code": 0}

    def _run_supervisor_loop() -> None:
        try:
            daemon_exit["code"] = daemon_inst.run(setup_signals=False, acquire_pid=False)
        finally:
            server.should_exit = True

    daemon_thread = threading.Thread(
        target=_run_supervisor_loop,
        name="along-runner-daemon-loop",
        daemon=True,
    )

    bind_url = f"http://{cfg.host}:{cfg.port}"
    display_url = cfg.public_url or bind_url
    print(f"-> Starting Along Unified Daemon & Dashboard Service at {bind_url}")
    if cfg.public_url:
        print(f"   Public URL: {display_url}")
    print(f"   Concurrency: {cfg.concurrency} | Worktree isolation: {'Enabled' if cfg.worktree else 'Disabled'}")
    print(f"   OpenAPI Swagger Documentation: {display_url}/docs")
    print("   Press Ctrl+C to stop.")

    if open_browser and auth.is_localhost_bind_host(cfg.host):
        try:
            webbrowser.open(bind_url)
        except (webbrowser.Error, OSError):
            pass

    daemon_thread.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        daemon_inst.request_stop()
        daemon_thread.join(timeout=max(5.0, daemon_inst.stop_grace_seconds + 2.0))
        daemon.remove_pid(repo_root)

    return int(daemon_exit.get("code", 0))


def format_status_text(status: dict) -> str:
    """Format daemon status dict for human-readable terminal display."""
    running = status.get("running", False)
    pid = status.get("pid")
    status_str = status.get("status", "unknown")
    uptime = status.get("uptime_seconds")

    if uptime is not None:
        mins, secs = divmod(int(uptime), 60)
        hours, mins = divmod(mins, 60)
        if hours > 0:
            uptime_str = f"{hours}h {mins}m {secs}s"
        elif mins > 0:
            uptime_str = f"{mins}m {secs}s"
        else:
            uptime_str = f"{secs}s"
    else:
        uptime_str = "N/A"

    current_task = status.get("current_task") or "None (idle)"
    worktree_mode = "Enabled" if status.get("worktree") else "Disabled"
    poll_interval = f"{status.get('poll_interval', 5.0)}s"

    lines = [
        "Runner Daemon Status:",
        f"  Running:             {'Yes' if running else 'No'}",
        f"  PID:                 {pid if pid is not None else 'None'}",
        f"  Process State:       {status_str}",
        f"  Uptime:              {uptime_str}",
        f"  Active Task:         {current_task}",
        f"  Worktree Isolation:  {worktree_mode}",
        f"  Poll Interval:       {poll_interval}",
    ]
    if status.get("last_poll_at"):
        lines.append(f"  Last Polled At:      {status.get('last_poll_at')}")

    return "\n".join(lines)


def _reject_web_flags_without_web(parsed: argparse.Namespace, prog: str) -> None:
    """Reject --host/--port/--allow-insecure-bind/--no-browser unless --web is explicitly enabled."""
    if getattr(parsed, "host", None) is not None or getattr(parsed, "port", None) is not None or getattr(parsed, "allow_insecure_bind", False) or getattr(parsed, "no_browser", False):
        raise ValidationError(
            f"{prog}: web options (--host, --port, --allow-insecure-bind, --no-browser) require --web (or use 'along serve').",
            exit_code=2,
        )


def handle_daemon_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along daemon [subcmd] [options]`."""
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along daemon [--web [options]] | [start|stop|status|logs] [options]")
        print("Subcommands:")
        print("  --web   [--host <ip>] [--port <n>] [--config <path>] [--concurrency <n>] [--worktree] [--poll-interval <sec>] [--dry-run] [--allow-insecure-bind] [--no-browser]")
        print("  start   [--poll-interval <sec>] [--concurrency <n>] [--worktree] [--dry-run] [--foreground] [--config <path>] [--web]")
        print("  stop")
        print("  status  [--json]")
        print("  logs    [-f] [--tail <n>]")
        return 0

    parser = build_parser()
    parsed, extra = parser.parse_known_args(args)
    check_unknown_args(extra, f"along daemon {parsed.subcmd or ''}".strip())

    subcmd = parsed.subcmd

    if subcmd is None:
        if not parsed.web:
            _reject_web_flags_without_web(parsed, "along daemon")
            parser.print_help(sys.stderr)
            return 1
        return run_web_service(
            repo_root=repo_root,
            host=parsed.host,
            port=parsed.port,
            service_config_path=parsed.service_config_path,
            concurrency=parsed.concurrency,
            worktree=bool(parsed.worktree),
            poll_interval=parsed.poll_interval,
            dry_run=bool(parsed.dry_run),
            allow_insecure_bind=bool(parsed.allow_insecure_bind),
            open_browser=not bool(parsed.no_browser),
        )

    if subcmd == "start":
        if parsed.web:
            return run_web_service(
                repo_root=repo_root,
                host=parsed.host,
                port=parsed.port,
                service_config_path=parsed.service_config_path,
                concurrency=parsed.concurrency,
                worktree=bool(parsed.worktree),
                poll_interval=parsed.poll_interval,
                dry_run=bool(parsed.dry_run),
                allow_insecure_bind=bool(parsed.allow_insecure_bind),
                open_browser=not bool(parsed.no_browser),
            )
        _reject_web_flags_without_web(parsed, "along daemon start")
        return daemon.start_daemon(
            repo_root=repo_root,
            poll_interval=parsed.poll_interval,
            use_worktree=bool(parsed.worktree),
            dry_run=bool(parsed.dry_run),
            foreground=bool(parsed.foreground),
            concurrency=parsed.concurrency,
            service_config_path=parsed.service_config_path,
        )

    elif subcmd == "stop":
        ok, msg = daemon.stop_daemon(repo_root)
        if ok:
            print(f"-> {msg}")
            return 0
        else:
            print(f"[Error] {msg}", file=sys.stderr)
            return 1

    elif subcmd == "status":
        status_info = daemon.get_daemon_status(repo_root)
        if parsed.json:
            print(json.dumps(status_info, indent=2))
        else:
            print(format_status_text(status_info))
        return 0 if status_info.get("running") else 1

    elif subcmd == "logs":
        daemon.tail_daemon_logs(
            repo_root=repo_root,
            lines=parsed.tail,
            follow=parsed.follow,
        )
        return 0

    else:
        parser.print_help(sys.stderr)
        return 1


def handle_serve_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along serve [options]`."""
    parser = build_serve_parser()
    if args and args[0] in ("-h", "--help", "help"):
        parser.print_help(sys.stdout)
        return 0

    parsed, extra = parser.parse_known_args(args)
    check_unknown_args(extra, "along serve")

    return run_web_service(
        repo_root=repo_root,
        host=parsed.host,
        port=parsed.port,
        service_config_path=parsed.service_config_path,
        concurrency=parsed.concurrency,
        worktree=bool(parsed.worktree),
        poll_interval=parsed.poll_interval,
        dry_run=bool(parsed.dry_run),
        allow_insecure_bind=bool(parsed.allow_insecure_bind),
        open_browser=not bool(parsed.no_browser),
    )


__all__ = [
    "build_parser",
    "build_serve_parser",
    "format_status_text",
    "handle_daemon_command",
    "handle_serve_command",
    "run_web_service",
    "validate_service_bind_config",
]
