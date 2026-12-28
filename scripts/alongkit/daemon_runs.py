#!/usr/bin/env python3
"""
alongkit.daemon_runs - Hand a run to the runner daemon and follow it from any process.

The daemon's queue is a folder of JSON records (`.along/.daemon/runs/`), so another process can
submit a run by writing one and can watch it by reading. This module is the single submit path
for `along daemon run`, the REST API and Telegram, and the single view for text and JSON output.
It needs only the core package. [feat--daemon-run-and-follow]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along daemon --help   (or: python scripts/along_exec.py daemon --help)"
    )

import contextlib
from datetime import datetime, timezone
import json
import os
import re
import sys
import time
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple, Union
import uuid

from . import daemon, entities, handoff, orchestration_profiles, orchestrator, service_config, session, textio, worktree

SUBMIT_LOCK_NAME = ".submit.lock"
SUBMIT_LOCK_TIMEOUT_SECONDS = 10.0
#: How often `follow_run` reads the record and the event stream.
FOLLOW_POLL_SECONDS = 0.5
#: One `still running` line after this long without news.
FOLLOW_HEARTBEAT_SECONDS = 60.0
#: A daemon that stops settles its runs first; a dead one is reported after this long.
FOLLOW_DAEMON_GONE_SECONDS = 2.0
EXIT_INTERRUPTED = 130

RESUMABLE_STATUSES = frozenset({"needs-input", "interrupted", "failed"})
_OVERRIDE_KEYS = ("runtime", "model", "effort", "timeout")
_SAFE_SLUG_RE = re.compile(r"^[a-zA-Z0-9_-]+$")
#: The orchestrator names the approval command in its reason; `next` holds the full one.
_APPROVE_HINT_RE = re.compile(r"\s*\(along plan approve [^)]*\)$")
_RETRY_LIMIT_PREFIX = "Retry limit ("


class UnknownIssueError(ValueError):
    """Raised when an issue run names an issue that has no ticket in the main checkout."""


class DaemonNotRunningError(RuntimeError):
    """Raised when a run is submitted from outside while no daemon would pick it up."""


# ---------------------------------------------------------------------------
# Submit
# ---------------------------------------------------------------------------

@contextlib.contextmanager
def records_lock(repo_root: str) -> Iterator[None]:
    """Hold the queue's cross-process lock around a check and the write that depends on it."""
    lock = textio.file_lock(
        os.path.join(daemon.get_runs_dir(repo_root), SUBMIT_LOCK_NAME),
        timeout=SUBMIT_LOCK_TIMEOUT_SECONDS,
    )
    try:
        lock.__enter__()
    except TimeoutError as exc:
        raise daemon.RunConflictError(f"The run queue is busy, try again: {exc}") from exc
    try:
        yield
    finally:
        lock.__exit__(None, None, None)


def merge_run_fields(repo_root: str, run_id: str, fields: Mapping[str, Any]) -> None:
    """Set `fields` on the record as it is on disk now, keeping what another process wrote."""
    with records_lock(repo_root):
        rec = daemon.load_run_record(repo_root, run_id)
        if rec is not None:
            rec.update(fields)
            daemon.save_run_record(repo_root, rec)


def require_running_daemon(repo_root: str) -> Dict[str, Any]:
    """Daemon status, or `DaemonNotRunningError`: a forgotten task must not start days later."""
    status = daemon.get_daemon_status(repo_root)
    if not status.get("running"):
        raise DaemonNotRunningError(
            "The runner daemon is not running for this repository, so nothing was queued. "
            "Start it with 'along daemon start' (or 'along serve')."
        )
    return status


def active_run_conflict(repo_root: str, slug: Optional[str], exclude_run_id: Optional[str] = None) -> Optional[str]:
    """Conflict description when a queued or running run already holds `slug`."""
    if not slug:
        return None
    for rec in daemon.list_run_records(repo_root):
        rid = str(rec.get("run_id") or "")
        if exclude_run_id and rid == exclude_run_id:
            continue
        if rec.get("status") not in daemon.ACTIVE_RUN_STATUSES:
            continue
        if rec.get("slug") == slug or rec.get("worktree_slug") == slug:
            return f"Issue '{slug}' is already {rec.get('status')} under run '{rid}'."
    return None


def preflight_run(
    repo_root: str,
    *,
    kind: str,
    pipeline: Optional[str],
    set_vars: Mapping[str, str],
    overrides: Mapping[str, Any],
    from_stage: Optional[str],
    global_dir: Optional[str] = None,
    service_config_path: Optional[str] = None,
) -> None:
    """Fail fast before queueing when an LLM run has an unset runtime or missing binary."""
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
            repo_root=repo_root,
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
                    repo_root,
                    role=r_name,
                    global_dir=global_dir,
                    service_config_path=service_config_path,
                    cli_overrides=overrides or None,
                )
            service_config.preflight_runtime(resolved)
        return

    if kind == "pipeline" and pipeline:
        cfg = orchestration_profiles.resolve_pipeline_config(
            pipeline,
            repo_root=repo_root,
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
            if not rt and (global_dir is not None or service_config_path is not None):
                resolved = service_config.resolve_operational_defaults(
                    repo_root,
                    role=st.get("role"),
                    global_dir=global_dir,
                    service_config_path=service_config_path,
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


def require_issue(repo_root: str, slug: str) -> str:
    """The bare slug of the ticket `slug` (or `<type>--<slug>`) names, else `UnknownIssueError`.

    An issue created from Telegram lives only in its own worktree until it is merged.
    """
    issue = entities.find_issue_by_slug(repo_root, slug)
    if issue is None:
        own_tree = worktree.get_worktree_path(repo_root, slug.split("--", 1)[-1])
        if os.path.isdir(own_tree):
            issue = entities.find_issue_by_slug(own_tree, slug)
    if issue is None:
        raise UnknownIssueError(f"No issue '{slug}' in {repo_root}. See 'along issue list'.")
    return str(issue.get("slug") or slug)


def submit_run(
    repo_root: str,
    *,
    kind: str,
    slug: Optional[str] = None,
    pipeline: Optional[str] = None,
    set_vars: Optional[Mapping[str, Any]] = None,
    overrides: Optional[Mapping[str, Any]] = None,
    from_stage: Optional[str] = None,
    dry_run: Optional[bool] = None,
    use_worktree: bool = False,
    chat_id: Optional[Union[int, str]] = None,
    requested_by: Optional[str] = None,
    auto_approve_plan: bool = False,
    seed_issue: Optional[Mapping[str, str]] = None,
    global_dir: Optional[str] = None,
    service_config_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Check a run request and write its `queued` record; the daemon picks it up from disk.

    `dry_run=None`, `chat_id=None` and `use_worktree=False` leave each to the daemon that starts the run.
    Raises `ValueError` for a bad request (`UnknownIssueError` among them), `RunConflictError`
    when the issue is taken, `RuntimeNotConfiguredError` when no agent could run it.
    """
    clean_kind = str(kind or "").strip().lower()
    if clean_kind not in ("issue", "pipeline"):
        raise ValueError(f"Invalid run kind '{kind}'; expected 'issue' or 'pipeline'.")

    clean_slug: Optional[str] = None
    if slug is not None and str(slug).strip():
        clean_slug = str(slug).strip()
        if not _SAFE_SLUG_RE.match(clean_slug):
            raise ValueError(f"Invalid slug '{clean_slug}'. Use only alphanumeric characters, hyphens, and underscores.")
        # A Telegram task brings its own ticket; every other issue must exist already.
        if not seed_issue:
            clean_slug = require_issue(repo_root, clean_slug)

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
        elif os.path.isfile(os.path.join(repo_root, raw_pipe)):
            clean_pipeline = os.path.abspath(os.path.join(repo_root, raw_pipe))
        else:
            clean_pipeline = raw_pipe
        target_label = raw_pipe

    run_id = f"run-{int(time.time())}-{uuid.uuid4().hex[:8]}"
    wt_slug = (clean_slug if clean_slug else f"run-{run_id}") if use_worktree else None
    clean_vars = {str(k): "" if v is None else str(v) for k, v in (set_vars or {}).items()}
    clean_overrides: Dict[str, Any] = {}
    for ok_key in _OVERRIDE_KEYS:
        value = (overrides or {}).get(ok_key)
        if value is not None and str(value).strip() != "":
            clean_overrides[ok_key] = value

    if not dry_run:
        try:
            preflight_run(
                repo_root,
                kind=clean_kind,
                pipeline=clean_pipeline,
                set_vars=clean_vars,
                overrides=clean_overrides,
                from_stage=from_stage,
                global_dir=global_dir,
                service_config_path=service_config_path,
            )
        except FileNotFoundError as exc:
            raise ValueError(str(exc)) from exc

    with records_lock(repo_root):
        conflict = active_run_conflict(repo_root, clean_slug)
        if conflict:
            raise daemon.RunConflictError(conflict)
        if clean_slug and not dry_run and handoff.is_claim_active(repo_root, clean_slug):
            claim_info = handoff.get_claim(repo_root, clean_slug)
            owner = claim_info.get("run_id") if claim_info else "another process"
            raise daemon.RunConflictError(f"Issue '{clean_slug}' is claimed in state.json by {owner}.")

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
            "worktree": bool(use_worktree),
            "worktree_slug": wt_slug,
            "worktree_path": None,
            "worktree_branch": None,
            "pid": None,
            "pid_token": None,
            "requested_by": str(requested_by) if requested_by is not None else None,
            "telegram_message_id": None,
            "events_file": daemon.get_run_events_path(repo_root, run_id),
            "checkpoint_file": (
                daemon.get_run_checkpoint_path(repo_root, run_id) if clean_kind == "pipeline" else None
            ),
            "log_file": daemon.get_run_log_path(repo_root, run_id),
            "created_at": _utc_now_iso(),
            "started_at": None,
            "finished_at": None,
            "exit_code": None,
            "current_stage": None,
            "stages": [],
            "reason": None,
        }
        # Absent means "as the daemon decides": it fills these fields when it starts the run.
        if dry_run is not None:
            record["dry_run"] = bool(dry_run)
        if chat_id is not None:
            record["chat_id"] = str(chat_id)
        daemon.save_run_record(repo_root, record)
    return record


def submit_resume(
    repo_root: str,
    run_id: str,
    *,
    from_stage: Optional[str] = None,
    answer: Optional[str] = None,
    set_vars: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Queue a paused `needs-input` (or `interrupted`/`failed`) run again; finished stages are kept."""
    with records_lock(repo_root):
        rec = daemon.load_run_record(repo_root, run_id)
        if rec is None:
            raise daemon.RunNotFoundError(f"Run '{run_id}' not found")

        cur_status = str(rec.get("status") or "")
        if cur_status not in RESUMABLE_STATUSES:
            raise daemon.RunConflictError(f"Run '{run_id}' is '{cur_status}' and cannot be resumed.")
        cp_path = missing_checkpoint(repo_root, rec)
        if cp_path:
            raise daemon.RunConflictError(
                f"Run '{run_id}' ({cur_status}) cannot be resumed: its checkpoint file '{cp_path}' "
                "is missing. Start a new run instead."
            )

        slug = rec.get("slug")
        conflict = active_run_conflict(repo_root, slug, exclude_run_id=run_id)
        if conflict:
            raise daemon.RunConflictError(conflict)

        if answer and slug:
            target_root = run_context_root(repo_root, rec)
            for q in handoff.list_questions(target_root, str(slug), status="open"):
                handoff.answer_question(target_root, str(slug), str(q["id"]), str(answer), answered_by="operator")

        if set_vars:
            merged_vars = dict(rec.get("set_vars") or {})
            for k, v in set_vars.items():
                merged_vars[str(k)] = "" if v is None else str(v)
            rec["set_vars"] = merged_vars

        if from_stage and str(from_stage).strip():
            rec["from_stage"] = str(from_stage).strip()
        rec["active_before_s"] = run_elapsed_seconds(rec)
        rec["active_since"] = None
        rec["active_until"] = None
        rec["resume"] = True
        rec["status"] = "queued"
        rec["finished_at"] = None
        rec["exit_code"] = None
        rec["pid"] = None
        rec["pid_token"] = None
        rec["reason"] = None
        daemon.save_run_record(repo_root, rec)
    return rec


# ---------------------------------------------------------------------------
# View
# ---------------------------------------------------------------------------

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_time(value: Any) -> Optional[float]:
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp() if value else None
    except ValueError:
        return None


def run_elapsed_seconds(rec: Mapping[str, Any]) -> int:
    """Seconds the run has worked: time in the queue and in a pause is not counted."""
    before = rec.get("active_before_s")
    total = float(before) if isinstance(before, (int, float)) else 0.0
    # Records written before `active_since` existed have only the first start.
    since = _parse_time(rec.get("active_since") if "active_since" in rec else rec.get("started_at"))
    if since is not None:
        until = _parse_time(rec.get("active_until")) or _parse_time(rec.get("finished_at"))
        if until is None and rec.get("status") == "running" and not daemon.is_daemon_process(
                rec.get("pid"), rec.get("pid_token")):
            until = _parse_time(rec.get("updated_at"))
        total += max(0.0, (until if until is not None else time.time()) - since)
    return int(total)


def run_context_root(repo_root: str, rec: Mapping[str, Any]) -> str:
    """The working root of a run: its worktree while that exists, else the repository."""
    wt_path = rec.get("worktree_path")
    return str(wt_path) if wt_path and os.path.isdir(str(wt_path)) else repo_root


def missing_checkpoint(repo_root: str, rec: Mapping[str, Any]) -> Optional[str]:
    """Path of the checkpoint a stopped pipeline needs to resume, when it is not there."""
    if str(rec.get("kind") or "") != "pipeline" or rec.get("status") not in ("interrupted", "failed"):
        return None
    path = str(rec.get("checkpoint_file") or daemon.get_run_checkpoint_path(repo_root, str(rec.get("run_id"))))
    return None if os.path.isfile(path) else path


def _next_commands(repo_root: str, rec: Mapping[str, Any]) -> List[str]:
    """What the user can type to move a paused or stopped run on."""
    status = str(rec.get("status") or "")
    slug = str(rec.get("slug") or "")
    if rec.get("kind") == "issue" and status == "timeout":
        return [f"along daemon run {slug} --timeout <sec>"]
    if status not in RESUMABLE_STATUSES or missing_checkpoint(repo_root, rec):
        return []
    # A resumed run would stop at once: the retries of the step stay used up until a new run.
    if status == "failed" and str(rec.get("reason") or "").startswith(_RETRY_LIMIT_PREFIX):
        return [f"along daemon run {slug}"]
    commands: List[str] = []
    if status == "needs-input" and slug:
        root = run_context_root(repo_root, rec)
        along = "along" if root == repo_root else f'along -C "{root}"'
        questions = handoff.list_questions(root, slug, status="open")
        if questions:
            commands += [f'{along} question answer {slug} {q.get("id")} --answer "<text>"' for q in questions]
        elif rec.get("kind") == "issue" and session.issue_plan_state(root, slug) not in (None, session.PLAN_READY):
            commands.append(f"{along} plan approve {slug}")
    commands.append(f"along daemon run --resume {rec.get('run_id')}")
    return commands


def _clean_detail(text: Any) -> str:
    return _APPROVE_HINT_RE.sub("", orchestrator.one_line_cause(text))


def run_view(repo_root: str, record: Mapping[str, Any]) -> Dict[str, Any]:
    """The run object behind every text and JSON output of `along daemon run` and `runs`."""
    rec = daemon.with_closed_stages(record)
    status = str(rec.get("status") or "")
    overrides = rec.get("overrides") if isinstance(rec.get("overrides"), Mapping) else {}
    stages = [
        {
            "id": st.get("id"),
            "status": st.get("status"),
            "attempt": st.get("attempt"),
            "runtime": st.get("runtime"),
            "model": st.get("model"),
            "duration_ms": st.get("duration_ms"),
            "detail": _clean_detail(st.get("detail")) or None,
        }
        for st in rec.get("stages") or [] if isinstance(st, Mapping)
    ]
    current = str(rec.get("current_stage") or "") or None
    by_id = {st["id"]: st for st in stages}
    # A plan stage has no agent of its own; the last stage that had one still says who worked.
    agent_stage = by_id.get(current) or {}
    if not agent_stage.get("runtime") and status not in daemon.ACTIVE_RUN_STATUSES:
        agent_stage = next((st for st in reversed(stages) if st["runtime"]), agent_stage)
    reason = _clean_detail(rec.get("reason")) or None
    return {
        "run_id": rec.get("run_id"),
        "kind": rec.get("kind"),
        "target": rec.get("target"),
        "slug": rec.get("slug"),
        "status": status,
        "stage": current,
        "runtime": agent_stage.get("runtime") or overrides.get("runtime") or None,
        "model": agent_stage.get("model") or overrides.get("model") or None,
        "stages": stages,
        "created_at": rec.get("created_at"),
        "started_at": rec.get("started_at"),
        "finished_at": rec.get("finished_at"),
        "elapsed_s": run_elapsed_seconds(rec),
        "reason": reason,
        "next": _next_commands(repo_root, rec),
        "worker_alive": (
            daemon.is_daemon_process(rec.get("pid"), rec.get("pid_token")) if status == "running" else None
        ),
        "worktree_path": rec.get("worktree_path"),
        "events_file": rec.get("events_file"),
        "log_file": rec.get("log_file"),
    }


def active_and_waiting(repo_root: str) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """Views of the queued and running runs, and of the paused ones that still wait for the user."""
    active: List[Dict[str, Any]] = []
    waiting: List[Dict[str, Any]] = []
    seen: set = set()
    for rec in daemon.list_run_records(repo_root):
        # A newer run of the same issue replaces a paused one.
        superseded = bool(rec.get("slug")) and rec.get("slug") in seen
        seen.add(rec.get("slug"))
        if rec.get("status") in daemon.ACTIVE_RUN_STATUSES:
            active.append(run_view(repo_root, rec))
        elif rec.get("status") == "needs-input" and not superseded:
            waiting.append(run_view(repo_root, rec))
    return active, waiting


def view_exit_code(view: Mapping[str, Any], following: bool = False) -> int:
    """Exit code of `runs <run-id>` and of a followed run."""
    status = view.get("status")
    if status in ("completed", "dry-run"):
        return 0
    if status == "needs-input":
        return orchestrator.EXIT_NEEDS_INPUT
    if status in daemon.ACTIVE_RUN_STATUSES:
        return 1 if following else 0
    return 1


# ---------------------------------------------------------------------------
# Text
# ---------------------------------------------------------------------------

def format_duration(seconds: Any) -> str:
    """`9s`, `3m 5s`, `2h 0m`."""
    total = max(0, int(seconds or 0))
    if total < 60:
        return f"{total}s"
    if total < 3600:
        return f"{total // 60}m {total % 60}s"
    return f"{total // 3600}h {total % 3600 // 60}m"


def _clock(seconds: float) -> str:
    total = max(0, int(seconds))
    hours, rest = divmod(total, 3600)
    return (f"{hours}:" if hours else "") + f"{rest // 60:02d}:{rest % 60:02d}"


def _agent_label(entry: Mapping[str, Any]) -> str:
    runtime = str(entry.get("runtime") or "")
    model = str(entry.get("model") or "")
    return f"{runtime}/{model}" if runtime and model else runtime


def _table(rows: List[List[str]]) -> List[str]:
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    return ["  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip() for row in rows]


def format_next(view: Mapping[str, Any]) -> List[str]:
    """The `next:` block, one command per line."""
    return [f"{'   next: ' if i == 0 else '         '}{cmd}" for i, cmd in enumerate(view.get("next") or [])]


def _status_label(view: Mapping[str, Any]) -> str:
    return f"{view.get('status')} (worker gone)" if view.get("worker_alive") is False else str(view.get("status"))


def format_runs_table(views: List[Dict[str, Any]], daemon_running: bool) -> str:
    """The table of `along daemon runs`."""
    lines: List[str] = []
    if views:
        rows = [["RUN", "TARGET", "STATUS", "STAGE", "TIME", "REASON"]]
        for v in views:
            rows.append([
                str(v["run_id"]), str(v["target"]), _status_label(v), str(v["stage"] or "-"),
                format_duration(v["elapsed_s"]), str(v["reason"] or ""),
            ])
        lines += _table(rows)
    else:
        lines.append("No runs yet. Start one with: along daemon run <slug>")
    if not daemon_running:
        queued = any(v["status"] == "queued" for v in views)
        lines.append("Daemon is not running."
                     + (" Queued runs start with the next 'along daemon start'." if queued else ""))
    return "\n".join(lines)


def format_run(view: Mapping[str, Any]) -> str:
    """The detail of `along daemon runs <run-id>`."""
    lines = [
        f"Run:       {view['run_id']}",
        f"Target:    {view['target']} ({view['kind']})",
        f"Status:    {_status_label(view)}, {format_duration(view['elapsed_s'])}",
    ]
    if view.get("reason"):
        lines.append(f"Reason:    {view['reason']}")
    if view.get("worktree_path"):
        lines.append(f"Worktree:  {view['worktree_path']}")
    lines += [f"Events:    {view['events_file']}", f"Log:       {view['log_file']}"]
    if view.get("stages"):
        rows = [["STAGE", "STATUS", "ATTEMPT", "AGENT", "TIME", "DETAIL"]]
        for st in view["stages"]:
            duration = st.get("duration_ms")
            rows.append([
                str(st["id"]), str(st["status"]), str(st.get("attempt") or 1), _agent_label(st) or "-",
                format_duration(duration / 1000.0) if duration else "-",
                "" if st.get("detail") == st.get("status") else str(st.get("detail") or ""),
            ])
        lines += ["", *_table(rows)]
    if view.get("next"):
        lines += ["", *format_next(view)]
    return "\n".join(lines)


def format_end(view: Mapping[str, Any], shown: str = "") -> str:
    """The last lines of a followed run; `shown` is the detail already printed above them."""
    head = f"-> {view['status']} after {format_duration(view['elapsed_s'])}"
    reason = str(view.get("reason") or "")
    if reason and reason != shown:
        head += f": {reason}"
    return "\n".join([head, *format_next(view)])


# ---------------------------------------------------------------------------
# Follow
# ---------------------------------------------------------------------------

class _TextFollower:
    """Turns run events into `MM:SS  stage  status  detail` lines."""

    def __init__(self, out: Callable[[str], None], heartbeat: float) -> None:
        self.out = out
        self.heartbeat = heartbeat
        self.base = time.time()
        self.last_line_at = time.time()
        self.stage = ""
        self.shown = ""
        self.started = False

    def _line(self, at: float, stage: str, status: str, detail: str = "") -> None:
        self.out(f"{_clock(at - self.base)}  {stage:<10} {status:<12} {detail}".rstrip())
        self.last_line_at = time.time()

    def event(self, ev: Mapping[str, Any]) -> None:
        from .acp import events as acp_events

        name = acp_events.legacy_event_name(dict(ev))
        data = ev.get("data") if isinstance(ev.get("data"), Mapping) else {}

        def field(key: str) -> Any:
            return ev.get(key) if ev.get(key) is not None else data.get(key)

        at = _parse_time(ev.get("ts")) or time.time()
        detail = _clean_detail(field("detail"))
        if name == "run_started":
            self.base = at
            if self.started:
                self._line(at, "run", "resumed")
            self.started = True
            return
        stage = field("stage_id")
        # An agent's own events carry no stage id: they are the inside of a stage.
        if not stage or name not in (
            "stage_started", "stage_retry", "stage_finished", "stage_skipped", "needs_input",
        ):
            return
        status = str(field("status") or "")
        if name == "stage_started":
            status = status or "running"
            attempt = field("attempt") or 1
            detail = _agent_label({"runtime": field("runtime"), "model": field("model")}) or detail
            if int(attempt) > 1:
                detail = f"{detail} (attempt {attempt})".strip()
        else:
            status = {"stage_retry": "retry", "stage_skipped": "skipped", "needs_input": "needs-input"}.get(
                name, status or "passed")
            self.shown = detail
            if detail == status:
                detail = ""
        self.stage = str(stage) if name in ("stage_started", "stage_retry") else ""
        self._line(at, str(stage), status, detail)

    def tick(self, view: Mapping[str, Any]) -> None:
        if time.time() - self.last_line_at < self.heartbeat:
            return
        if view.get("status") == "queued":
            self._line(time.time(), "-", "still queued")
        else:
            self._line(time.time(), self.stage or str(view.get("stage") or "-"), "still running")


def follow_run(
    repo_root: str,
    run_id: str,
    *,
    offset: int = 0,
    as_json: bool = False,
    out: Optional[Callable[[str], None]] = None,
    err: Optional[Callable[[str], None]] = None,
    poll: float = FOLLOW_POLL_SECONDS,
    heartbeat: float = FOLLOW_HEARTBEAT_SECONDS,
    daemon_gone_after: float = FOLLOW_DAEMON_GONE_SECONDS,
) -> int:
    """Print a run's progress until it ends, pauses or loses its daemon; return the exit code.

    `offset` is where this view starts in the event file, so that a resumed run does not show its
    old stages again. Ctrl+C ends the view and leaves the run alone.
    """
    emit = out or (lambda line: print(line, flush=True))
    warn = err or (lambda line: print(line, file=sys.stderr, flush=True))
    follower = _TextFollower(emit, heartbeat)
    last_json: Optional[Dict[str, Any]] = None
    daemon_gone_since: Optional[float] = None

    def show(view: Dict[str, Any]) -> None:
        nonlocal last_json
        comparable = {k: v for k, v in view.items() if k != "elapsed_s"}
        if as_json and comparable != last_json:
            last_json = comparable
            emit(json.dumps(view))

    try:
        while True:
            rec = daemon.load_run_record(repo_root, run_id)
            if rec is None:
                warn(f"[Error] The record of run '{run_id}' is gone or cannot be read.")
                return 1
            # The record is read first: once it says the run is over, all its events are on disk.
            events, offset = daemon.read_run_events(str(rec.get("events_file") or ""), offset)
            if not as_json:
                for ev in events:
                    follower.event(ev)
            view = run_view(repo_root, rec)
            show(view)
            if view["status"] not in daemon.ACTIVE_RUN_STATUSES:
                if not as_json:
                    emit(format_end(view, follower.shown))
                return view_exit_code(view, following=True)

            if daemon.get_daemon_status(repo_root).get("running"):
                daemon_gone_since = None
            elif daemon_gone_since is None:
                daemon_gone_since = time.monotonic()
            elif time.monotonic() - daemon_gone_since >= daemon_gone_after:
                if view["worker_alive"]:
                    state = "is still working without it. The next 'along daemon start' takes it over"
                elif view["status"] == "queued":
                    state = "is still queued. It starts with the next 'along daemon start'"
                else:
                    state = f"lost its worker. After 'along daemon start': along daemon run --resume {run_id}"
                warn(f"[Error] The runner daemon stopped; run '{run_id}' {state}.")
                return 1
            if not as_json:
                follower.tick(view)
            time.sleep(poll)
    except KeyboardInterrupt:
        warn(f"-> The view ended, the run goes on. Follow it again: along daemon runs {run_id} --follow")
        return EXIT_INTERRUPTED


__all__ = [
    "DaemonNotRunningError",
    "UnknownIssueError",
    "active_and_waiting",
    "active_run_conflict",
    "follow_run",
    "format_duration",
    "format_end",
    "format_next",
    "format_run",
    "format_runs_table",
    "merge_run_fields",
    "preflight_run",
    "records_lock",
    "require_issue",
    "require_running_daemon",
    "run_context_root",
    "run_elapsed_seconds",
    "run_view",
    "submit_resume",
    "submit_run",
    "view_exit_code",
]
