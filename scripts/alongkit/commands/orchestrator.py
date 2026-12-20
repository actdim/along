#!/usr/bin/env python3
"""
alongkit.commands.orchestrator - CLI command router for along orchestrate and along team.

Provides command-line dispatch for cross-runtime multi-agent supervisor loops.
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
import re
import sys
from typing import Any, Dict, List, Optional
import uuid

from .. import handoff, orchestration_profiles, orchestrator, repo, session

_RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
MAX_INTERACTIVE_ROUNDS = 10


def _stdio_is_tty() -> bool:
    """Return True when both stdin and stderr are attached to a terminal."""
    try:
        return bool(sys.stdin.isatty() and sys.stderr.isatty())
    except (AttributeError, ValueError):
        return False


def _prompt_open_questions(repo_root: str, slug: str) -> int:
    """Prompt the operator on stderr for each open question and persist answers."""
    answered = 0
    for q in handoff.list_questions(repo_root, slug, status="open"):
        options = q.get("options") or []
        rec = q.get("recommended")
        sys.stderr.write(f"\n[Question {q['id']}] {q['question']}\n")
        for idx, opt in enumerate(options, 1):
            marker = " (recommended)" if rec is not None and opt == rec else ""
            sys.stderr.write(f"  {idx}) {opt}{marker}\n")
        sys.stderr.write("Answer (option number or text; empty line stops): ")
        sys.stderr.flush()
        line = sys.stdin.readline()
        if line == "" or line.strip() == "":
            break
        raw = line.strip()
        if raw.isdigit() and 1 <= int(raw) <= len(options):
            answer = options[int(raw) - 1]
        else:
            answer = raw
        handoff.answer_question(repo_root, slug, q["id"], answer, answered_by="operator-cli")
        answered += 1
    return answered


def _handle_orchestrate_pipeline_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along orchestrate pipeline <config_or_template> [options]`."""
    parser = argparse.ArgumentParser(
        prog="along orchestrate pipeline",
        description="Execute a declarative YAML/JSON stages: pipeline across CLI runtimes and shell stages.",
    )
    parser.add_argument(
        "config",
        nargs="?",
        help="Path to pipeline YAML/JSON file, .along/orchestration/<name> template, or built-in template (webdev-verify, team-loop)",
    )
    parser.add_argument("--list", action="store_true", help="List built-in and repository pipeline templates")
    parser.add_argument("--runtime", type=str, default=None, choices=orchestration_profiles.VALID_RUNTIMES, help="Override agent runtime")
    parser.add_argument("--transport", type=str, default=None, choices=("acp", "oneshot"), help="Select runtime transport (acp or oneshot)")
    parser.add_argument("--model", type=str, default=None, help="Override agent model identifier")
    parser.add_argument("--effort", type=str, default=None, help="Override reasoning effort level")
    parser.add_argument("--timeout", type=int, default=None, help="Override per-stage timeout in seconds")
    parser.add_argument("--set", dest="set_vars", action="append", default=[], metavar="KEY=VAL", help="Set template variable")
    parser.add_argument("--events-file", type=str, default=None, help="Append structured JSONL progress events to path")
    parser.add_argument("--issue", "-i", type=str, default=None, help="Optional issue slug to bind pipeline run records")
    parser.add_argument("--from-stage", type=str, default=None, help="Resume pipeline execution starting at <stage_id>")
    parser.add_argument("--checkpoint-file", type=str, default=None, help="Path to write/read resumable needs-input checkpoint JSON")
    parser.add_argument("--resume", action="store_true", help="Resume a paused pipeline run from --checkpoint-file")
    parser.add_argument("--run-id", type=str, default=None, help="Use this run id instead of minting one (set by the daemon)")
    parser.add_argument("--dry-run", action="store_true", help="Preview resolved stages, commands, and briefs without running")
    parser.add_argument("--json", action="store_true", help="Output execution result as JSON")

    if not args or args[0] in ("-h", "--help", "help"):
        parser.print_help()
        return 0

    parsed = parser.parse_args(args)
    if parsed.list:
        names = orchestration_profiles.list_pipeline_names(repo_root)
        if parsed.json:
            print(json.dumps({"pipelines": names}, indent=2))
        else:
            for pname in names:
                print(pname)
        return 0
    if not parsed.config and not (parsed.resume and (parsed.checkpoint_file or parsed.issue)):
        parser.print_usage(file=sys.stderr)
        print("[Error] Missing pipeline config path or template name.", file=sys.stderr)
        return 2

    if parsed.run_id is not None and not _RUN_ID_RE.match(parsed.run_id):
        print(f"[Error] Invalid --run-id '{parsed.run_id}'.", file=sys.stderr)
        return 2

    set_vars: Dict[str, str] = {}
    for item in parsed.set_vars:
        if "=" not in item:
            print(f"[Error] Invalid --set argument '{item}'. Expected KEY=VAL.", file=sys.stderr)
            return 2
        k, v = item.split("=", 1)
        clean_k = k.strip()
        if not clean_k:
            print(f"[Error] Empty variable name in --set '{item}'.", file=sys.stderr)
            return 2
        set_vars[clean_k] = v

    overrides: Dict[str, Any] = {}
    if parsed.runtime:
        overrides["runtime"] = parsed.runtime
    if parsed.transport:
        overrides["transport"] = parsed.transport
    if parsed.model:
        overrides["model"] = parsed.model
    if parsed.effort:
        overrides["effort"] = parsed.effort
    if parsed.timeout is not None:
        overrides["timeout"] = parsed.timeout

    try:
        result = orchestrator.run_pipeline_orchestration(
            pipeline=parsed.config,
            repo_root=repo_root,
            overrides=overrides or None,
            set_vars=set_vars or None,
            issue_slug=parsed.issue,
            dry_run=parsed.dry_run,
            events_file=parsed.events_file,
            timeout=parsed.timeout,
            checkpoint_file=parsed.checkpoint_file,
            from_stage=parsed.from_stage,
            resume=parsed.resume,
            run_id=parsed.run_id,
            transport=parsed.transport,
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        return 1

    if parsed.json:
        print(json.dumps(result, indent=2))
    else:
        status = result.get("status", "unknown")
        name = result.get("pipeline", "pipeline")
        if status == "completed":
            print(f"-> [Pipeline] '{name}' completed successfully ({len(result.get('stages', []))} stage record(s)).")
        elif status == "dry-run":
            print(f"-> [Pipeline] Dry run for '{name}' ({len(result.get('stages', []))} stage(s)):")
            for stg in result.get("stages", []):
                info = f"{stg.get('kind')}"
                if stg.get("kind") == "agent":
                    info += f" ({stg.get('runtime')}, model={stg.get('model')}, effort={stg.get('effort')}, brief={stg.get('brief_bytes')} bytes)"
                else:
                    info += f" (cmd={stg.get('command')})"
                print(f"   - {stg.get('id')}: {info}")
        elif status == "needs-input":
            print(f"-> [Pipeline] '{name}' paused: {result.get('reason')}")
            if result.get("checkpoint_file"):
                print(f"   Checkpoint: {result.get('checkpoint_file')}")
        else:
            print(f"-> [Pipeline] '{name}' {status}: {result.get('reason', 'stage failed')}", file=sys.stderr)

    status = result.get("status")
    if status in ("completed", "dry-run"):
        return 0
    if status == "needs-input":
        return orchestrator.EXIT_NEEDS_INPUT
    return 1


def handle_orchestrate_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along orchestrate <slug> [options]` and `along orchestrate pipeline ...`."""
    if args and args[0].lower() == "pipeline":
        return _handle_orchestrate_pipeline_command(repo_root, args[1:])

    parser = argparse.ArgumentParser(
        prog="along orchestrate",
        description="Cross-runtime multi-agent supervisor orchestrator for tiered model workflows.",
        epilog=(
            "Subcommands:\n"
            "  along orchestrate pipeline <config_or_template.yaml> [options]  Execute declarative stages YAML pipeline"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("slug", nargs="?", help="Target issue slug (defaults to active session or in-progress issue)")
    parser.add_argument("--dry-run", action="store_true", help="Preview prompt payloads and simulated runs")
    parser.add_argument("--max-retries", type=int, default=orchestrator.DEFAULT_MAX_RETRIES, help="Maximum retry attempts per step (default: 3)")
    parser.add_argument("--timeout", type=int, default=None, help="Process timeout per role execution in seconds")
    parser.add_argument("--scout", type=str, default=None, choices=orchestrator.ORCHESTRATOR_RUNTIMES, help="Runtime adapter for scout role (e.g. claude-code, opencode)")
    parser.add_argument("--architect", type=str, default=None, choices=orchestrator.ORCHESTRATOR_RUNTIMES, help="Runtime adapter for architect role")
    parser.add_argument("--implementer", type=str, default=None, choices=orchestrator.ORCHESTRATOR_RUNTIMES, help="Runtime adapter for implementer role")
    parser.add_argument("--reviewer", type=str, default=None, choices=orchestrator.ORCHESTRATOR_RUNTIMES, help="Runtime adapter for reviewer role")
    parser.add_argument("--profile", type=str, default=None, help="Named orchestration profile (e.g. direct, cross-tiered)")
    parser.add_argument("--transport", type=str, default=None, choices=("acp", "oneshot"), help="Select runtime transport (acp or oneshot)")
    parser.add_argument("--model", type=str, default=None, help="Default model override across roles")
    parser.add_argument("--effort", type=str, default=None, help="Default reasoning effort override across roles")
    parser.add_argument("--skip-scout", action="store_true", help="Skip scout research phase")
    parser.add_argument("--skip-architect", action="store_true", help="Skip architect living plan phase")
    parser.add_argument("--force", action="store_true", help="Force claim acquisition or execution restart")
    parser.add_argument("--events-file", type=str, default=None, help="Append structured JSONL progress events to path")
    parser.add_argument("--resume", action="store_true", help="Resume a paused needs-input issue orchestration from saved blackboard state")
    parser.add_argument("--run-id", type=str, default=None, help="Use this run id instead of minting one (set by the daemon)")
    parser.add_argument("--auto-approve-plan", action="store_true", help="Approve the architect's plan for this run and continue to implementation")
    parser.add_argument("--no-interactive", action="store_true", help="Never prompt; halt with needs-input as before")
    parser.add_argument("--json", action="store_true", help="Output execution results as JSON")

    if args and args[0] in ("-h", "--help", "help"):
        parser.print_help()
        return 0

    parsed = parser.parse_args(args)

    if parsed.run_id is not None and not _RUN_ID_RE.match(parsed.run_id):
        print(f"[Error] Invalid --run-id '{parsed.run_id}'.", file=sys.stderr)
        return 2

    try:
        target_slug = orchestrator.resolve_orchestrator_issue(repo_root, parsed.slug)
    except ValueError as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        parser.print_usage(file=sys.stderr)
        return 1

    overrides = {}
    if parsed.scout:
        overrides["scout"] = parsed.scout
    if parsed.architect:
        overrides["architect"] = parsed.architect
    if parsed.implementer:
        overrides["implementer"] = parsed.implementer
    if parsed.reviewer:
        overrides["reviewer"] = parsed.reviewer
    if parsed.model:
        overrides["model"] = parsed.model
    if parsed.effort:
        overrides["effort"] = parsed.effort
    if parsed.timeout:
        overrides["timeout"] = parsed.timeout

    if not parsed.json:
        print(f"-> [Orchestrator] Dispatching multi-agent loop for issue '{target_slug}'...")

    run_id = parsed.run_id or f"orch-{uuid.uuid4().hex[:12]}"
    interactive = _stdio_is_tty() and not (parsed.no_interactive or parsed.json or parsed.dry_run)

    try:
        result = orchestrator.run_orchestration(
            repo_root=repo_root,
            slug=target_slug,
            overrides=overrides,
            max_retries=parsed.max_retries,
            timeout=parsed.timeout,
            dry_run=parsed.dry_run,
            force=parsed.force,
            skip_scout=parsed.skip_scout,
            skip_architect=parsed.skip_architect,
            profile=parsed.profile,
            events_file=parsed.events_file,
            resume=parsed.resume,
            run_id=run_id,
            auto_approve_plan=parsed.auto_approve_plan,
            transport=parsed.transport,
        )
        rounds = 0
        while result.get("status") == "needs-input" and interactive and rounds < MAX_INTERACTIVE_ROUNDS:
            if not handoff.has_open_questions(repo_root, target_slug):
                reason = result.get("reason") or "waiting for the user"
                print(
                    f"-> [Orchestrator] Paused: {reason}. Approve with 'along plan approve {target_slug}' "
                    f"or rerun with --auto-approve-plan, then 'along orchestrate {target_slug} --resume'.",
                    file=sys.stderr,
                )
                break
            answered = _prompt_open_questions(repo_root, target_slug)
            if answered == 0:
                break
            print(
                f"-> [Orchestrator] Resuming '{target_slug}' with {answered} answer(s)...",
                file=sys.stderr,
            )
            result = orchestrator.run_orchestration(
                repo_root=repo_root,
                slug=target_slug,
                overrides=overrides,
                max_retries=parsed.max_retries,
                timeout=parsed.timeout,
                dry_run=parsed.dry_run,
                force=parsed.force,
                skip_scout=parsed.skip_scout,
                skip_architect=parsed.skip_architect,
                profile=parsed.profile,
                events_file=parsed.events_file,
                resume=True,
                run_id=run_id,
                auto_approve_plan=parsed.auto_approve_plan,
                transport=parsed.transport,
            )
            rounds += 1
    except (FileNotFoundError, ValueError, OSError) as exc:
        if parsed.json:
            print(json.dumps({"status": "failed", "slug": target_slug, "reason": str(exc)}, indent=2))
        else:
            print(f"[Error] {exc}", file=sys.stderr)
        return 1

    if parsed.json:
        print(json.dumps(result, indent=2))
    else:
        status = result.get("status", "unknown")
        if status == "completed":
            print(f"-> [Orchestrator] Orchestration completed successfully for '{target_slug}'.")
        elif status == "needs-input":
            print(f"-> [Orchestrator] Halted: waiting for operator input (status: needs-input).")
        elif status == "blocked":
            print(f"-> [Orchestrator] Blocked: {result.get('reason')}", file=sys.stderr)
        elif status == "timeout":
            print(f"-> [Orchestrator] Timed out during {result.get('phase', 'execution')}.", file=sys.stderr)
        elif status == "failed":
            print(f"-> [Orchestrator] Orchestration failed: {result.get('reason', 'step failed')}", file=sys.stderr)
        elif status == "dry-run":
            print(f"-> [Orchestrator] Dry run for '{target_slug}': nothing was run or changed.")
            for ph in result.get("phases", []):
                where = f" step {ph['step']}" if "step" in ph else ""
                if "role" in ph:
                    brief = ph.get("brief_bytes")
                    rt_label = ph.get("runtime") or "unset"
                    detail = f"{rt_label}, timeout {ph['timeout']}s" + (f", brief {brief} bytes" if brief else "")
                    print(f"   - {ph['phase']}{where}: {detail}")
                else:
                    print(f"   - {ph['phase']}: {ph.get('source', '')}")
        else:
            print(f"-> [Orchestrator] Finished with status '{status}'.")

    status = result.get("status")
    if status in ("completed", "dry-run"):
        return 0
    if status == "needs-input":
        return orchestrator.EXIT_NEEDS_INPUT
    return 1


def handle_team_command(repo_root: str, args: List[str]) -> int:
    """CLI handler for `along team <subcommand> [args...]`."""
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along team <subcommand> [args...]")
        print("")
        print("Subcommands:")
        print("  orchestrate [<slug>] [options]   Execute cross-runtime multi-agent loop")
        print("  status      [<slug>]             Show team session status")
        return 0

    sub = args[0].lower().strip()
    if sub == "orchestrate":
        return handle_orchestrate_command(repo_root, args[1:])
    elif sub == "status":
        slug = args[1] if len(args) > 1 else None
        target_slug = slug
        if not target_slug:
            target_slug = session.get_active_session_slug(repo_root)
        if target_slug:
            st = session.load_state(repo_root, target_slug)
            if st:
                print(f"Team Session: {st.get('slug')}")
                print(f"Phase: {st.get('phase')}")
                print(f"Status: {st.get('status')}")
                print(f"Current Step: {st.get('current_step')} / {st.get('total_steps')}")
                print(f"Plan Approved: {st.get('plan_approved')}")
                return 0
        print("[Notice] No active team session found.", file=sys.stderr)
        return 1
    else:
        print(f"[Error] Unknown team subcommand '{sub}'. Expected 'orchestrate' or 'status'.", file=sys.stderr)
        return 1


__all__ = [
    "handle_orchestrate_command",
    "handle_team_command",
]
