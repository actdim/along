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
import signal
import sys
import threading
from typing import Any, Dict, List, Optional
import webbrowser

from alongkit import auth, daemon, daemon_runs, service_config
from alongkit.exceptions import CommandError, ValidationError
from .common import check_unknown_args


#: How long the web server waits for open requests at shutdown.
WEB_SHUTDOWN_SECONDS = 5
#: Time the daemon needs after its grace period to kill what is left.
SUPERVISOR_KILL_SECONDS = 10.0

DOCS_PAGE_URL = "https://github.com/actdim/along/blob/main/docs/topic--daemon-tasks.md"

DAEMON_HELP = f"""Usage: along daemon [--web [options]] | [start|stop|status|logs|run|runs] [options]
Subcommands:
  --web   [--host <ip>] [--port <n>] [--config <path>] [--concurrency <n>] [--worktree] [--poll-interval <sec>] [--dry-run] [--allow-insecure-bind] [--no-browser]
  start   [--poll-interval <sec>] [--concurrency <n>] [--worktree] [--dry-run] [--foreground] [--config <path>] [--web]
  stop    Stop the daemon; active runs become 'interrupted' and can be resumed
  status  [--json]
  logs    [-f] [--tail <n>]
  run     <slug> [--runtime <name>] [--model <id>] [--timeout <sec>] [--auto-approve-plan] [--follow] [--json]
  run     --pipeline <name|path> [--issue <slug>] [--set KEY=VAL ...] [--runtime <name>] [--model <id>] [--timeout <sec>] [--follow] [--json]
  run     --resume <run-id> [--follow] [--json]
  runs    [<run-id>] [--limit <n>] [--follow] [--json]

Ways to give the daemon a task:
  Terminal      along daemon run <slug> --follow
  Launch file   along daemon run --pipeline <name>    (.along/orchestration/<name>.yaml: prompt, runtime, model)
  REST API      POST /api/runs on 'along serve'       (operator signed in through Telegram)
  Telegram      /run <slug> or /task "<title>"        (bot token and operator id)
Without a daemon: along orchestrate <slug>
Exit codes of a followed or named run: 0 completed, 1 failed or stopped, 3 waits for you, 130 view ended with Ctrl+C.
Guide: {DOCS_PAGE_URL}"""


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
        usage="Usage: along daemon [--web [options]] | [start|stop|status|logs|run|runs] [options]",
        description=(
            "Runner daemon that executes issues and pipelines given to it from the terminal, "
            "the REST API or Telegram."
        ),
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

    # along daemon run
    p_run = sub.add_parser(
        "run",
        usage="along daemon run (<slug> | --pipeline <name|path> | --resume <run-id>) [options]",
        help="Give the running daemon an issue, a pipeline file or a paused run",
        allow_abbrev=False,
    )
    p_run.add_argument("slug", nargs="?", help="Issue to run")
    p_run.add_argument("--pipeline", default=None, help="Launch file: name in .along/orchestration/ or path")
    p_run.add_argument("--resume", default=None, metavar="RUN_ID", help="Continue a paused, interrupted or failed run")
    p_run.add_argument("--issue", default=None, help="Issue the pipeline works on")
    p_run.add_argument("--set", dest="set_vars", action="append", default=[], metavar="KEY=VAL",
                       help="Pipeline variable (repeatable)")
    p_run.add_argument("--runtime", default=None, help="Agent runtime for every stage, e.g. claude-code or codex")
    p_run.add_argument("--model", default=None, help="Model id for every stage")
    p_run.add_argument("--timeout", type=int, default=None, help="Seconds an agent may work on one stage")
    p_run.add_argument("--auto-approve-plan", action="store_true",
                       help="Approve the architect's plan for this run without showing it to you")
    p_run.add_argument("--follow", "-f", action="store_true", help="Show progress until the run ends or pauses")
    p_run.add_argument("--json", action="store_true", help="Print the run object as JSON")

    # along daemon runs
    p_runs = sub.add_parser(
        "runs",
        usage="along daemon runs [<run-id>] [--limit <n>] [--follow] [--json]",
        help="List runs, or show and follow one",
        allow_abbrev=False,
    )
    p_runs.add_argument("run_id", nargs="?", help="Run to show")
    p_runs.add_argument("--limit", type=int, default=20, help="Newest runs to list (default: 20)")
    p_runs.add_argument("--follow", "-f", action="store_true", help="Follow the named run")
    p_runs.add_argument("--json", action="store_true", help="Format output as JSON")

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

    # An open event stream (SSE) would otherwise hold the shutdown back for as long as it is read.
    uv_config = uvicorn.Config(
        app, host=cfg.host, port=cfg.port, log_level="warning",
        timeout_graceful_shutdown=WEB_SHUTDOWN_SECONDS,
    )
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

    # Uvicorn repeats the signal to the handler it found once it has shut down. With the default
    # handler that ends this process before the workers are stopped. [feat--daemon-run-and-follow]
    server_exit = getattr(server, "handle_exit", None)

    def _on_signal(signum: int, frame: Any) -> None:
        daemon_inst.request_stop()
        if callable(server_exit):
            server_exit(signum, frame)

    if callable(server_exit):
        server.handle_exit = _on_signal
    previous = {}
    for name in ("SIGTERM", "SIGINT"):
        signum = getattr(signal, name, None)
        try:
            previous[signum] = signal.signal(signum, _on_signal)
        except (TypeError, ValueError, OSError):
            continue  # not the main thread, or no such signal here

    daemon_thread.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass
    finally:
        daemon_inst.request_stop()
        daemon_thread.join(timeout=daemon_inst.stop_grace_seconds + SUPERVISOR_KILL_SECONDS)
        daemon.remove_pid(repo_root)
        for signum, handler in previous.items():
            signal.signal(signum, handler)

    return int(daemon_exit.get("code", 0))


def _active_run_label(run: Dict[str, Any]) -> str:
    where = run.get("stage") if run.get("status") == "running" else run.get("status")
    return (f"{run.get('run_id')} {run.get('target')}, {where or 'starting'}, "
            f"{daemon_runs.format_duration(run.get('elapsed_s'))}")


def _status_with_runs(repo_root: str) -> Dict[str, Any]:
    """Daemon status plus the runs that work now and the ones that wait for the user."""
    active, waiting = daemon_runs.active_and_waiting(repo_root)
    return {
        **daemon.get_daemon_status(repo_root),
        "active_runs": [
            {key: v[key] for key in ("run_id", "target", "status", "stage", "elapsed_s")} for v in active
        ],
        "waiting_runs": [{key: v[key] for key in ("run_id", "target", "reason", "next")} for v in waiting],
    }


def _parse_set_vars(items: List[str]) -> Dict[str, str]:
    values: Dict[str, str] = {}
    for item in items:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise ValidationError(f"along daemon run: --set expects KEY=VAL, got '{item}'.", exit_code=2)
        values[key.strip()] = value
    return values


def _run_overrides(parsed: argparse.Namespace) -> Dict[str, Any]:
    given = {"runtime": parsed.runtime, "model": parsed.model, "timeout": parsed.timeout}
    return {key: value for key, value in given.items() if value is not None}


def _handle_run(repo_root: str, parsed: argparse.Namespace) -> int:
    """`along daemon run`: queue a run for the daemon that is running, and follow it if asked."""
    prog = "along daemon run"
    chosen = [name for name, value in (
        ("<slug>", parsed.slug), ("--pipeline", parsed.pipeline), ("--resume", parsed.resume)) if value]
    if len(chosen) != 1:
        raise ValidationError(
            f"{prog}: give one of <slug>, --pipeline <name|path> or --resume <run-id>"
            + (f", not {' and '.join(chosen)}." if chosen else "."), exit_code=2)
    if not parsed.pipeline and (parsed.issue or parsed.set_vars):
        raise ValidationError(f"{prog}: --issue and --set belong to --pipeline.", exit_code=2)
    overrides = _run_overrides(parsed)
    if parsed.resume and (overrides or parsed.auto_approve_plan):
        raise ValidationError(f"{prog}: --resume continues the run with the settings it was started with.", exit_code=2)
    if parsed.pipeline and parsed.auto_approve_plan:
        raise ValidationError(f"{prog}: --auto-approve-plan belongs to an issue run.", exit_code=2)
    if parsed.timeout is not None and parsed.timeout < 1:
        raise ValidationError(f"{prog}: --timeout must be at least 1 second.", exit_code=2)
    set_vars = _parse_set_vars(parsed.set_vars)

    offset = 0
    try:
        daemon_runs.require_running_daemon(repo_root)
        if parsed.resume:
            old = daemon.load_run_record(repo_root, parsed.resume) or {}
            # The view of a resumed run starts after what it has already shown.
            _, offset = daemon.read_run_events(str(old.get("events_file") or ""), 0)
            rec = daemon_runs.submit_resume(repo_root, parsed.resume)
        elif parsed.pipeline:
            rec = daemon_runs.submit_run(
                repo_root, kind="pipeline", pipeline=parsed.pipeline, slug=parsed.issue,
                set_vars=set_vars, overrides=overrides, requested_by="cli",
            )
        else:
            rec = daemon_runs.submit_run(
                repo_root, kind="issue", slug=parsed.slug, overrides=overrides,
                auto_approve_plan=parsed.auto_approve_plan, requested_by="cli",
            )
    except (daemon_runs.DaemonNotRunningError, daemon.RunNotFoundError, ValueError) as exc:
        raise CommandError(str(exc), exit_code=1) from exc

    run_id = str(rec["run_id"])
    if not parsed.json:
        print(f"-> {run_id} queued: {rec['target']}", flush=True)
        if not parsed.follow:
            print(f"   follow: along daemon runs {run_id} --follow")
    elif not parsed.follow:
        print(json.dumps(daemon_runs.run_view(repo_root, rec), indent=2))
    if not parsed.follow:
        return 0
    return daemon_runs.follow_run(repo_root, run_id, offset=offset, as_json=parsed.json)


def _handle_runs(repo_root: str, parsed: argparse.Namespace) -> int:
    """`along daemon runs`: the list, one run, or one run as it goes on."""
    prog = "along daemon runs"
    if parsed.limit < 1:
        raise ValidationError(f"{prog}: --limit must be at least 1.", exit_code=2)
    if not parsed.run_id:
        if parsed.follow:
            raise ValidationError(f"{prog}: --follow needs a run id.", exit_code=2)
        views = [daemon_runs.run_view(repo_root, rec)
                 for rec in daemon.list_run_records(repo_root, limit=parsed.limit)]
        status = daemon.get_daemon_status(repo_root)
        running = bool(status.get("running"))
        if parsed.json:
            print(json.dumps({
                "schema": 1,
                "daemon": {"running": running, "pid": status.get("pid") if running else None},
                "runs": views,
            }, indent=2))
        else:
            print(daemon_runs.format_runs_table(views, daemon_running=running))
        return 0

    rec = daemon.load_run_record(repo_root, parsed.run_id)
    if rec is None:
        raise CommandError(f"Run '{parsed.run_id}' not found. See 'along daemon runs'.", exit_code=1)
    if parsed.follow:
        return daemon_runs.follow_run(repo_root, parsed.run_id, as_json=parsed.json)
    view = daemon_runs.run_view(repo_root, rec)
    print(json.dumps(view, indent=2) if parsed.json else daemon_runs.format_run(view))
    return daemon_runs.view_exit_code(view)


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

    active = status.get("active_runs") or []
    waiting = status.get("waiting_runs") or []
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
        "  Active Runs:         " + (f"{len(active)} ({'; '.join(_active_run_label(v) for v in active)})" if active else "0"),
        "  Waiting for you:     " + (f"{len(waiting)} (see: along daemon runs)" if waiting else "0"),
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
        print(DAEMON_HELP)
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
        ok, msg = daemon.stop_daemon(repo_root, notify=lambda text: print(f"-> {text}", flush=True))
        if ok:
            print(f"-> {msg}")
            return 0
        else:
            print(f"[Error] {msg}", file=sys.stderr)
            return 1

    elif subcmd == "status":
        status_info = _status_with_runs(repo_root)
        if parsed.json:
            print(json.dumps(status_info, indent=2))
        else:
            print(format_status_text(status_info))
        return 0 if status_info.get("running") else 1

    elif subcmd == "run":
        return _handle_run(repo_root, parsed)

    elif subcmd == "runs":
        return _handle_runs(repo_root, parsed)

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
