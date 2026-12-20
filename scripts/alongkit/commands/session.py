#!/usr/bin/env python3
"""
alongkit.commands.session - Modular CLI command router for along session.
[debt--along-exec-argparse-migration]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import argparse
from datetime import datetime
import json
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from alongkit import entities, frontmatter, history, lifecycle, proc, repo, session, textio
from alongkit.exceptions import CommandError, ValidationError
from alongkit.version import CURRENT_PROTOCOL_VERSION
from .common import check_unknown_args, require_entity_name


def _git_head_facts(repo_root: str) -> Tuple[Optional[str], Optional[str]]:
    branch = None
    commit = None
    res = proc.git(["rev-parse", "--abbrev-ref", "HEAD"], cwd=repo_root)
    if res.ok and res.stdout.strip():
        branch = res.stdout.strip()
    res = proc.git(["rev-parse", "--short", "HEAD"], cwd=repo_root)
    if res.ok and res.stdout.strip():
        commit = res.stdout.strip()
    return branch, commit


def _tests_evidence_line(repo_root: str) -> str:
    from alongkit import testruns
    roots = [repo_root]
    found = repo.find_context(os.path.dirname(os.path.abspath(repo_root)))
    while found and len(roots) < 8:
        roots.append(found[0])
        found = repo.find_context(os.path.dirname(found[0]))
    tree = testruns.tree_hash(repo_root)
    for root in roots:
        run = testruns.green_run_for(root, tree) if tree else None
        if run:
            mode_desc = ""
            run_mode = run.get("mode") or "full"
            run_scope = run.get("scope", "")
            if run_mode != "full":
                mode_desc = f" [{run_mode}: {run_scope}]" if run_scope else f" [{run_mode}]"
            return (f"- Tests: a passing `along test` run{mode_desc} was recorded for this working tree at "
                    f"{run.get('ts', '?')}; state the command here.")
    try:
        from alongkit.hooks.predicates import load_activity_trace
        trace = load_activity_trace(repo_root, session.current_session_key())
    except (ImportError, OSError, ValueError):
        trace = {}
    test_time = trace.get("last_test_time")
    edit_time = trace.get("last_edit_time")
    if test_time and (not edit_time or test_time >= edit_time):
        return (f"- Tests: a test run was recorded by the runtime hooks at {test_time}, "
                "after the last recorded edit; state the command and its result here.")
    return "- Tests: no test run recorded for this session; state the command and its result here."


def _work_completed_lines(repo_root: str, keys: List[str]) -> str:
    lines = []
    for key in keys:
        iss = entities.find_issue_by_slug(repo_root, key)
        if not iss:
            lines.append(f"- `{key}` (not found in .along/ISSUES/)")
            continue
        title = iss["frontmatter"].get("title")
        if not title:
            try:
                _fm, body = frontmatter.parse(textio.read_text(iss["file_path"]), path=iss["file_path"])
            except (OSError, UnicodeDecodeError, ValueError):
                body = ""
            title = next((ln[2:].strip() for ln in body.splitlines() if ln.startswith("# ")), iss["slug"])
        lines.append(f"- `{key}`: {title} ({iss['status']})")
    return "\n".join(lines) or "- No issue named (`--issues`); describe the work here."


def _render_session_log(repo_root: str, *, today: str, slug: str, agent: str, summary: str,
                        milestone: Optional[str], issues: List[str], decisions: List[str],
                        commit: Optional[str] = None) -> str:
    advanced: List[str] = []
    completed: List[str] = []
    for ref in issues:
        iss = entities.find_issue_by_slug(repo_root, ref)
        if not iss:
            advanced.append(ref)
            continue
        key = entities.canonical_key(iss["type"], iss["slug"])
        closed = iss["done"] or iss["status"] in entities.CLOSED_ISSUE_STATUSES
        (completed if closed else advanced).append(key)
    branch, head = _git_head_facts(repo_root)
    fm: Dict[str, Any] = {
        "protocol": "along",
        "protocol_version": frontmatter.quoted(CURRENT_PROTOCOL_VERSION),
        "date": today,
        "slug": slug,
        "agent": agent,
    }
    if branch:
        fm["branch"] = branch
    if commit or head:
        fm["commit"] = commit or head
    fm["summary"] = summary
    if milestone:
        fm["milestone"] = milestone
    fm.update({
        "issues_advanced": advanced,
        "issues_completed": completed,
        "decisions": list(decisions),
    })
    body = (
        f"# Session: {slug.replace('-', ' ').capitalize()}\n\n"
        f"## Summary\n{summary}\n\n"
        f"## Work Completed\n{_work_completed_lines(repo_root, completed + advanced)}\n\n"
        "## Code Review & Blast Radius\n"
        f"{_tests_evidence_line(repo_root)}\n"
    )
    return frontmatter.render(fm, body)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="along session",
        description="Session log and agent-session lifecycle management.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="subcmd")

    p_create = sub.add_parser("create", help="Create a session log")
    p_create.add_argument("slug", help="Session slug")
    p_create.add_argument("--summary", "-s", default="Work session", help="Summary text")
    p_create.add_argument("--issues", "-i", default=None, help="Comma-separated issue slugs")
    p_create.add_argument("--decisions", "-d", default=None, help="Comma-separated ADR slugs")
    p_create.add_argument("--agent", "-a", default=None, help="Agent identity")
    p_create.add_argument("--milestone", "-m", default=None, help="Milestone slug")
    p_create.add_argument("--commit", default=None, help="Commit SHA")

    p_wrap = sub.add_parser("wrap", help="Wrap session and archive blackboard")
    p_wrap.add_argument("slug", help="Session slug")
    p_wrap.add_argument("--status", "-s", default="done", help="Session status")
    p_wrap.add_argument("--summary", "-m", default=None, help="Summary text")
    p_wrap.add_argument("--dry-run", action="store_true", help="Dry run without writing")
    p_wrap.add_argument("-n", "--no-verify", dest="no_verify", action="store_true", help="Skip test verification")
    p_wrap.add_argument("--agent", "-a", default=None, help="Agent identity")
    p_wrap.add_argument("--decisions", "-d", default=None, help="Comma-separated ADR slugs")
    p_wrap.add_argument("--no-decisions", action="store_true", help="Explicitly declare no decisions")
    p_wrap.add_argument("--force-reason", default=None, help="Force reason")
    p_wrap.add_argument("--reason", default=None, help="Bypass reason")

    sub.add_parser("bindings", help="List agent-session bindings")

    p_gc = sub.add_parser("gc", help="Garbage collect stale bindings and blackboards of closed issues")
    p_gc.add_argument("--dry-run", action="store_true", help="Simulate without removing")

    p_list = sub.add_parser("list", help="List closeout readiness")
    p_list.add_argument("--json", action="store_true", help="Format as JSON")

    p_close = sub.add_parser("close", help="Close out finished work")
    p_close.add_argument("slugs", nargs="*", help="Issue slugs to close")
    p_close.add_argument("--ready", action="store_true", help="Close all ready issues")
    p_close.add_argument("--dry-run", action="store_true", help="Simulate closeout")
    p_close.add_argument("--push", action="store_true", help="Push after closeout commit")

    p_scope = sub.add_parser("scope", help="Manage session scope across subprojects and paths")
    scope_sub = p_scope.add_subparsers(dest="scope_action")
    p_scope_add = scope_sub.add_parser("add", help="Add an issue ref (<ctx>:<key>) or path to session scope")
    p_scope_add.add_argument("entry", help="Issue ref (<ctx>:<type>--<slug>) or workspace path")
    p_scope_rm = scope_sub.add_parser("remove", help="Remove an entry from session scope")
    p_scope_rm.add_argument("entry", help="Issue ref or path to remove")
    scope_sub.add_parser("show", help="Show the bound issue and session scope entries")
    scope_sub.add_parser("clear", help="Clear all entries from session scope")

    return parser


def _print_scope_usage() -> None:
    print("Usage: along_exec.py session scope add <ctx>:<key> | <path>")
    print("       along_exec.py session scope remove <entry>")
    print("       along_exec.py session scope show")
    print("       along_exec.py session scope clear")


def _handle_scope(repo_root: str, sub_args: List[str]) -> int:
    if not sub_args or sub_args[0] in ("-h", "--help", "help"):
        _print_scope_usage()
        return 0 if sub_args else 2

    key = session.current_session_key()
    if not key:
        print(
            "[Error] along session scope needs an agent session id "
            "(ALONG_SESSION_ID or the runtime's session variable).",
            file=sys.stderr,
        )
        return 2

    action = sub_args[0].lower()
    action_args = sub_args[1:]
    broot = session.binding_root(repo_root)
    bctx, bslug = session.resolve_bound(repo_root, key)

    if action == "add":
        parser = argparse.ArgumentParser(prog="along session scope add", allow_abbrev=False)
        parser.add_argument("entry")
        parsed, extra = parser.parse_known_args(action_args)
        check_unknown_args(extra, "along session scope add")
        try:
            kind, abs_target, rel_posix, normalized = session.classify_scope_entry(repo_root, parsed.entry)
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        if kind == "issue":
            issue_key = normalized.rsplit(":", 1)[1]
            if not os.path.isdir(abs_target) or not repo.is_installed(abs_target):
                print(
                    f"[Error] '{rel_posix}' is not an Along context (no .along/ directory).",
                    file=sys.stderr,
                )
                return 2
            iss = entities.find_issue_by_slug(abs_target, issue_key)
            if not iss:
                print(
                    f"[Error] Issue '{issue_key}' not found in '{rel_posix}/.along/ISSUES/'.",
                    file=sys.stderr,
                )
                return 2
            if iss.get("done"):
                print(
                    f"[Error] Issue '{issue_key}' in '{rel_posix}' is closed "
                    f"({iss.get('status')}); reopen it first.",
                    file=sys.stderr,
                )
                return 2
            if iss.get("status") != "in-progress":
                entities.update_issue_frontmatter(abs_target, iss["slug"], {"status": "in-progress"})
                entities.sync_issues_board(abs_target)
        try:
            session.add_session_scope(repo_root, key, parsed.entry)
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        if bslug:
            session.append_trace(bctx, bslug, f"session scope add {normalized}")
        print(f"-> Added to session scope: {normalized}")
        return 0

    if action == "remove":
        parser = argparse.ArgumentParser(prog="along session scope remove", allow_abbrev=False)
        parser.add_argument("entry")
        parsed, extra = parser.parse_known_args(action_args)
        check_unknown_args(extra, "along session scope remove")
        try:
            removed = session.remove_session_scope(repo_root, key, parsed.entry)
        except ValueError as exc:
            print(f"[Error] {exc}", file=sys.stderr)
            return 2
        entry_label = parsed.entry.strip()
        if removed:
            if bslug:
                session.append_trace(bctx, bslug, f"session scope remove {entry_label}")
            print(f"-> Removed from session scope: {entry_label}")
        else:
            print(f"-> Not in session scope: {entry_label}")
        return 0

    if action == "show":
        parser = argparse.ArgumentParser(prog="along session scope show", allow_abbrev=False)
        _parsed, extra = parser.parse_known_args(action_args)
        check_unknown_args(extra, "along session scope show")
        if bslug:
            print(f"bound: {repo.canonical_relpath(bctx, broot)}:{bslug}")
        else:
            print("bound: -")
        scope = session.load_session_scope(repo_root, key)
        for ref in scope.issues:
            ctx_rel, issue_key = ref.rsplit(":", 1)
            ctx_abs = os.path.realpath(os.path.normpath(os.path.join(broot, ctx_rel)))
            iss = (
                entities.find_issue_by_slug(ctx_abs, issue_key)
                if os.path.isdir(ctx_abs) and os.path.isdir(repo.state_dir(ctx_abs))
                else None
            )
            if not iss:
                state = "missing"
            elif iss.get("done") or iss.get("status") in entities.CLOSED_ISSUE_STATUSES:
                state = "closed"
            elif iss.get("status") == "in-progress":
                state = "in-progress"
            else:
                state = str(iss.get("status") or "open")
            print(f"issue {ref} {state}")
        for p in scope.paths:
            abs_p = os.path.normpath(os.path.join(broot, p))
            print(f"path {p} {'exists' if os.path.exists(abs_p) else 'missing'}")
        return 0

    if action == "clear":
        parser = argparse.ArgumentParser(prog="along session scope clear", allow_abbrev=False)
        _parsed, extra = parser.parse_known_args(action_args)
        check_unknown_args(extra, "along session scope clear")
        count = session.clear_session_scope(repo_root, key)
        if count and bslug:
            session.append_trace(bctx, bslug, f"session scope clear ({count})")
        print(f"-> Cleared {count} session scope entry(s).")
        return 0

    print(
        f"[Error] Unknown session scope action '{action}'. Use add, remove, show, or clear.",
        file=sys.stderr,
    )
    return 2


def handle_session_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along_exec.py session create <slug> --summary \"Summary text\" [--issues \"slug1,slug2\"] [--decisions \"ADR-slug\"]")
        print("       along_exec.py session bindings          List agent-session bindings")
        print("       along_exec.py session gc [--dry-run]    Remove stale bindings; archive blackboards of closed issues")
        print("       along_exec.py session list [--json]     Readiness of every issue in progress, binding and blackboard")
        print("       along_exec.py session close <slug>... | --ready [--dry-run] [--push]")
        print("                                               Close out finished work: tests once, wrap, commit by attribution,")
        print("                                               push once (needs 'along plan approve --closeout' after the user's yes)")
        print("       along_exec.py session scope add <ctx>:<key> | <path>")
        print("       along_exec.py session scope remove <entry>")
        print("       along_exec.py session scope show")
        print("       along_exec.py session scope clear")
        return 0

    subcmd = args[0].lower()
    sub_args = args[1:]

    if subcmd == "scope":
        return _handle_scope(repo_root, sub_args)

    if subcmd == "bindings":
        parser = argparse.ArgumentParser(prog="along session bindings", allow_abbrev=False)
        _parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session bindings")

        rows = session.list_bindings(repo_root)
        if not rows:
            print("No agent-session bindings.")
        for b in rows:
            print(f"{b.get('key')}: {b.get('slug') or '-'} (approved: "
                  f"{str(bool(b.get('plan_approved'))).lower()}, updated: {b.get('updated')})")
        return 0

    if subcmd == "gc":
        parser = argparse.ArgumentParser(prog="along session gc", allow_abbrev=False)
        parser.add_argument("--dry-run", action="store_true")
        parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session gc")

        removed = session.gc_bindings(repo_root, dry_run=parsed.dry_run)
        verb = "Would remove" if parsed.dry_run else "Removed"
        print(f"-> {verb} {len(removed)} stale binding(s){': ' + ', '.join(removed) if removed else ''}.")
        boards = lifecycle.gc_closed_blackboards(repo_root, dry_run=parsed.dry_run)
        verb = "Would archive and remove" if parsed.dry_run else "Archived and removed"
        print(f"-> {verb} {len(boards)} blackboard(s) of closed issues"
              f"{': ' + ', '.join(boards) if boards else ''}.")
        return 0

    if subcmd == "list":
        parser = argparse.ArgumentParser(prog="along session list", allow_abbrev=False)
        parser.add_argument("--json", action="store_true")
        parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session list")

        from alongkit import closeout
        status = closeout.closeout_status(repo_root)
        if parsed.json:
            print(json.dumps(status, indent=2))
        else:
            print(closeout.format_closeout_status(status))
        return 0

    if subcmd == "close":
        parser = argparse.ArgumentParser(prog="along session close", allow_abbrev=False)
        parser.add_argument("slugs", nargs="*")
        parser.add_argument("--ready", action="store_true")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--push", action="store_true")
        parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session close")

        from alongkit import closeout
        names = [a for a in parsed.slugs if not a.startswith("-")]
        if not names and not parsed.ready and not closeout.load_run(repo_root):
            raise ValidationError("Usage: along session close <slug>... | --ready [--dry-run] [--push]")
        return closeout.run_closeout(repo_root, keys=names, ready=parsed.ready,
                                     dry_run=parsed.dry_run, push=parsed.push)

    today = datetime.now().strftime("%Y-%m-%d")
    year = datetime.now().strftime("%Y")
    sessions_dir = os.path.join(repo_root, ".along", "SESSIONS", year)

    if subcmd == "create":
        if not sub_args:
            raise CommandError("Usage: along_exec.py session create <slug> --summary \"Summary\"")
        require_entity_name(sub_args[0].lower(), "along session create <slug> --summary \"Summary\"")

        parser = argparse.ArgumentParser(prog="along session create", allow_abbrev=False)
        parser.add_argument("slug")
        parser.add_argument("--summary", "-s", default="Work session")
        parser.add_argument("--commit", default=None)
        parser.add_argument("--issues", "-i", default=None)
        parser.add_argument("--decisions", "-d", default=None)
        parser.add_argument("--agent", "-a", default=None)
        parser.add_argument("--milestone", "-m", default=None)
        parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session create")

        slug = parsed.slug.lower()
        # Only after the name is valid: a rejected name leaves no directory behind.
        os.makedirs(sessions_dir, exist_ok=True)
        summary = parsed.summary
        issues = [iss.strip() for iss in parsed.issues.split(",") if iss.strip()] if parsed.issues else []
        decisions = [d.strip() for d in parsed.decisions.split(",") if d.strip()] if parsed.decisions else []
        agent = entities.detect_agent(parsed.agent)

        milestone = None
        if parsed.milestone:
            clean_m = parsed.milestone[:-3] if parsed.milestone.endswith(".md") else parsed.milestone
            m_path = os.path.join(repo_root, ".along", "MILESTONES", f"{clean_m}.md")
            if not os.path.exists(m_path):
                raise CommandError(f"Milestone '{parsed.milestone}' does not exist in .along/MILESTONES/.")
            milestone = clean_m
        else:
            milestone = entities.resolve_in_progress_milestone(repo_root)

        target_file = os.path.join(sessions_dir, f"{today}--{slug}.md")
        content = _render_session_log(
            repo_root, today=today, slug=slug, agent=agent, summary=summary,
            milestone=milestone, issues=issues, decisions=decisions, commit=parsed.commit,
        )
        textio.write_text(target_file, content, newline="\n", atomic=True)
        print(f"-> Created session log: {target_file}")

        # HISTORY.md: one line per slug, through the same writer as wrap
        # [debt--entity-model-slimming].
        if os.path.exists(os.path.join(repo_root, ".along", "HISTORY.md")):
            matched_issue = entities.find_issue_by_slug(repo_root, slug)
            if not matched_issue:
                for ref in issues:
                    matched_issue = entities.find_issue_by_slug(repo_root, ref)
                    if matched_issue:
                        break
            if matched_issue:
                matched_key = entities.canonical_key(matched_issue["type"], matched_issue["slug"])
                lifecycle.append_history_entry(
                    repo_root,
                    slug,
                    summary=summary,
                    agent=agent,
                    today=today,
                    session_log_path=target_file,
                    issue_key=matched_key,
                )
            else:
                print(
                    f"[Notice] HISTORY line skipped: session '{slug}' names no existing issue "
                    "(pass --issues <key>)."
                )
        return 0

    elif subcmd == "wrap":
        if not sub_args:
            raise CommandError("Usage: along session wrap <slug> [--status done|superseded|cancelled|duplicate] [--summary \"Summary\"] [--dry-run] [-n]")
        require_entity_name(sub_args[0], "along session wrap <slug> [--status ...] [--summary \"Summary\"]")

        parser = argparse.ArgumentParser(prog="along session wrap", allow_abbrev=False)
        parser.add_argument("slug")
        parser.add_argument("--status", "-s", default="done")
        parser.add_argument("--summary", "-m", default=None)
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("-n", "--no-verify", dest="no_verify", action="store_true")
        parser.add_argument("--agent", "-a", default=None)
        parser.add_argument("--decisions", "-d", default=None)
        parser.add_argument("--no-decisions", action="store_true")
        parser.add_argument("--force-reason", default=None)
        parser.add_argument("--reason", default=None)
        parser.add_argument("--no-commit", action="store_true", help="Skip automatic git commit on wrap")
        parser.add_argument("--keep-open", action="store_true", help="Keep issue in-progress after session wrap")
        parser.add_argument("--phase", default=None, help="Tick the specified phase checkbox in the issue body")
        parser.add_argument(
            "--history-type",
            default=None,
            choices=history.HISTORY_TYPES,
            help="HISTORY line type (default: from the issue type)",
        )
        parsed, extra = parser.parse_known_args(sub_args)
        check_unknown_args(extra, "along session wrap")

        # Same contract as `along wrap` [feat--wrap-session-log-from-blackboard].
        if (parsed.decisions is None) == (not parsed.no_decisions):
            raise ValidationError("Answer whether architectural decisions were made: --decisions ADR-a,ADR-b or --no-decisions (exactly one).")
        decisions = [] if parsed.decisions is None else [d.strip() for d in parsed.decisions.split(",") if d.strip()]

        code = lifecycle.execute_wrap(
            repo_root=repo_root,
            slug=parsed.slug,
            status=parsed.status.lower(),
            summary=parsed.summary,
            dry_run=parsed.dry_run,
            no_verify=parsed.no_verify,
            agent=parsed.agent,
            decisions=decisions,
            force_reason=parsed.force_reason,
            guard_bypass=True,
            bypass_reason=parsed.reason,
            no_commit=parsed.no_commit,
            keep_open=parsed.keep_open,
            phase=parsed.phase,
            history_type=parsed.history_type,
        )
        return code

    else:
        raise CommandError(f"Unknown session subcommand '{subcmd}'. Run 'along session --help'.")
