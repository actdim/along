#!/usr/bin/env python3
"""
alongkit.commands.gates - Git merge driver setup and commit-time / CI gate pipeline CLI.
[debt--split-along-exec-and-entities]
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
import sys
from typing import List, Optional, Tuple

from .. import gitgates, merge, repo
from alongkit.exceptions import CommandError, ValidationError
from .common import flag_value


def handle_git_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along git [setup|status|sync] [args...]")
        print("  setup  [--uninstall] [--dry-run]  Register merge drivers and .gitattributes bindings")
        print("  status [--json]                   Report driver registration and pending resync")
        print("  sync                              After a merge: resolve unmerged markdown, recompile")
        print("                                    projections, run file gates on the result")
        return 0

    subcmd = args[0].lower()
    flags = set(args[1:])
    if not merge.git_dir(repo_root):
        raise CommandError(f"Not a git repository: {repo_root}")

    if subcmd == "setup":
        report = merge.setup(repo_root, uninstall="--uninstall" in flags, dry_run="--dry-run" in flags)
        verb = "Would change" if report["dry_run"] else "Changed"
        action = "removal" if report["uninstall"] else "registration"
        changed = report["config_changed"]
        if not changed and not report["gitattributes_changed"] and not report.get("info_attributes_changed"):
            print(f"-> Merge driver {action}: already up to date.")
        else:
            for key in changed:
                print(f"   {verb} .git/config: {key}")
            if report["gitattributes_changed"]:
                print(f"   {verb} .gitattributes (managed -merge protection block)")
            if report.get("info_attributes_changed"):
                print(f"   {verb} .git/info/attributes (merge driver bindings, this clone only)")
            print(f"-> Merge driver {action} " + ("planned (dry run, nothing written)." if report["dry_run"] else "complete."))
        return 0

    if subcmd == "status":
        info = merge.status(repo_root)
        if "--json" in flags:
            print(json.dumps(info, indent=2))
            return 0
        for key, state in info["config"].items():
            print(f"[{'OK' if state == 'ok' else 'WARN'}] {key}: {state}")
        print(f"[{'OK' if info['gitattributes'] else 'WARN'}] .gitattributes -merge protection: "
              f"{'present' if info['gitattributes'] else 'missing'}")
        print(f"[{'OK' if info['info_attributes'] else 'WARN'}] .git/info/attributes driver bindings: "
              f"{'present' if info['info_attributes'] else 'missing'}")
        if info["pending_resync"]:
            print("[WARN] Projections kept as 'ours' during a merge; run `along git sync`: "
                  + ", ".join(info["pending_resync"]))
        if not merge.is_configured(info):
            print("-> Run `along git setup` to register the merge drivers.")
        return 0

    if subcmd == "sync":
        return _git_sync(repo_root)

    raise CommandError(f"Unknown git subcommand: {subcmd}. Use setup, status, or sync.")


def _git_sync(repo_root: str) -> int:
    """Post-merge reconciliation [feat--git-automerge-protection-and-semantic-merge].

    1. resolve unmerged markdown (index stages for `-merge` conflicts, hunks otherwise);
    2. recompile projections from the merged entities;
    3. run the commit-time file gates on what was touched.
    Exit 1 while conflicts or gate violations remain.
    """
    from .. import proc, resolve

    unmerged = resolve.get_unmerged_docs(repo_root)
    resolved: List[str] = []
    left: List[str] = []
    for rel in unmerged:
        clean, notes = resolve.resolve_path(os.path.join(repo_root, rel), repo_root)
        for note in notes:
            print(f"      - {note}")
        print(f"   [{'OK' if clean else 'CONFLICT'}] {rel}")
        (resolved if clean else left).append(rel)

    kb_script = repo.resolve_tool_script("along_kb_sync.py", repo_root)
    done = merge.resync(repo_root, kb_script=kb_script)
    for path in done:
        print(f"   -> Recompiled {path}")
        if path in resolved:
            proc.run_capture(["git", "add", "--", path], cwd=repo_root, check=False)
    print("-> Projections synchronized.")

    touched = sorted({*resolved, *done})
    touched = [p for p in touched if os.path.isfile(os.path.join(repo_root, p))]
    violations = gitgates.check_files(repo_root, touched) if touched else []
    if violations:
        print(gitgates.format_report(violations, "merged files"), file=sys.stderr)
    if left:
        print("-> Unresolved conflicts remain (edit them, then `git add`): " + ", ".join(left))
    return 1 if (left or violations) else 0


def handle_lint_command(repo_root: str, args: List[str]):
    """`along lint`: the commit-time checks on demand (`along gates check`). [debt--gate-simplification]"""
    if args and args[0] in ("-h", "--help", "help"):
        print("Usage: along lint [--worktree] [--ci] [--range COMMIT_RANGE] [--no-links] [--json] [paths...]")
        print("  Commit-time checks (typography, code fences, links, filenames, secrets, stubs,")
        print("  rule packs, entities) on staged changes; same as 'along gates check'.")
        print("  Pass file paths or --worktree to check unstaged/uncommitted files directly.")
        return 0
    return handle_gates_command(repo_root, ["check", *args])


def handle_gates_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along gates check [--worktree] [--hook {pre-commit,commit-msg}] [--ci] [--range COMMIT_RANGE] [--no-links] [--json] [paths...]")
        print("  Run the commit-time gate subset outside agent runtimes (git hooks, CI).")
        print("       along gates stats [--since YYYY-MM-DD]")
        print("  Per-gate counts of blocks, shadow warnings and recorded bypasses, and repeated")
        print("  identical blocks per conversation (agent loops).")
        print("       along gates denials [--slug SLUG] [--json]")
        print("  Gate denials of the bound issue: open, resolved (retry / approve) and acknowledged.")
        print("       along gates ack (ID... | --all) --note \"...\" [--slug SLUG]")
        print("  You told the user what a denied tool call left undone. Settles once the user")
        print("  has replied after the denial (before or after the ack).")
        print("       along gates approve (ID... | --all) [--reason \"...\"] [--slug SLUG]")
        print("  The user already accepted the denial. Settles now; needs a user message after")
        print("  the denial (unverified where the runtime records no user messages).")
        return 0

    subcmd = args[0].lower()
    if subcmd == "stats":
        from alongkit import gatestats
        since = flag_value(args, "--since")
        print(gatestats.format_table(gatestats.collect(repo_root, since)))
        print()
        print(gatestats.format_loops(gatestats.loops(repo_root, since)))
        return 0
    if subcmd in ("denials", "ack", "approve"):
        return _handle_denials(repo_root, subcmd, args[1:])
    if subcmd != "check":
        raise ValidationError(f"Unknown gates subcommand: {subcmd}. Use check, stats, denials, ack or approve.")

    check_args = args[1:]
    parser = argparse.ArgumentParser(
        prog="along gates check",
        description="Run the commit-time gate subset outside agent runtimes (git hooks, CI).")
    parser.add_argument("--hook", choices=list(gitgates.HOOK_NAMES),
                        help="Run as the named git hook (installed by `along hooks install --git`)")
    parser.add_argument("hook_args", nargs="*", help="Arguments git passes to the hook, or paths to check")
    parser.add_argument("--worktree", action="store_true",
                        help="Check all uncommitted (modified and untracked) files in the working tree")
    parser.add_argument("--ci", action="store_true", help="Check a commit range, projections and links")
    parser.add_argument("--range", dest="commit_range", default=None,
                        help="Commit range for --ci (default: from GITHUB_BASE_REF / ALONG_CI_BEFORE, else HEAD^..HEAD)")
    parser.add_argument("--no-links", action="store_true", help="Skip the link integrity check in --ci")
    parser.add_argument("--json", action="store_true", help="Emit violations as JSON")
    opts = parser.parse_args(check_args)

    if not repo_root:
        raise ValidationError("Cannot locate repository root.")

    if opts.hook == "pre-commit":
        context, violations = "pre-commit", gitgates.check_pre_commit(repo_root)
    elif opts.hook == "commit-msg":
        if not opts.hook_args:
            raise ValidationError("commit-msg hook needs the message file argument.")
        context, violations = "commit-msg", gitgates.check_commit_msg(repo_root, opts.hook_args[0])
    elif opts.ci or opts.commit_range:
        kb_script = None if opts.no_links else repo.resolve_tool_script("along_kb_sync.py", repo_root)
        context = f"ci {opts.commit_range or gitgates.default_ci_range() or 'HEAD^..HEAD'}"
        violations = gitgates.check_ci(repo_root, opts.commit_range, links=not opts.no_links,
                                       kb_script=kb_script)
    elif opts.worktree:
        context = "working-tree files"
        paths = repo.working_tree_changes(repo_root) or []
        violations = gitgates.check_files(repo_root, paths)
    elif opts.hook_args:
        resolved_args = []
        missing = []
        for p in opts.hook_args:
            if os.path.isabs(p):
                if os.path.exists(p):
                    resolved_args.append(p)
                else:
                    missing.append(p)
            else:
                in_repo = os.path.join(repo_root, p)
                in_cwd = os.path.abspath(p)
                if os.path.exists(in_repo):
                    resolved_args.append(p)
                elif os.path.exists(in_cwd):
                    resolved_args.append(in_cwd)
                else:
                    missing.append(p)
        if missing:
            print(f"[Error] Path(s) not found: {', '.join(missing)}", file=sys.stderr)
            return 2
        context = f"{len(resolved_args)} specified path(s)"
        violations = gitgates.check_files(repo_root, resolved_args)
    else:
        context = "staged changes"
        violations = gitgates.check_pre_commit(repo_root)

    if opts.json:
        print(json.dumps([v.__dict__ for v in violations], indent=2))
    else:
        stream = sys.stderr if violations else sys.stdout
        print(gitgates.format_report(violations, context), file=stream)
    return 1 if violations else 0


def _denials_target(repo_root: str, slug: Optional[str]) -> Tuple[Optional[str], Optional[str]]:
    """(context, slug): the named issue's blackboard, else the one this session is bound to."""
    from .. import session
    key = session.current_session_key()
    ctx, bound = session.bound_blackboard(repo_root, key)
    if not slug:
        return ctx, bound
    slug = slug.split("--", 1)[1] if "--" in slug else slug
    if bound == slug and ctx:
        return ctx, slug
    return (repo_root, slug) if session.load_state(repo_root, slug) is not None else (None, slug)


def _handle_denials(repo_root: str, subcmd: str, args: List[str]) -> int:
    """`along gates denials` / `along gates ack` / `along gates approve`. [feat--anti-silent-fallback-gate]"""
    from .. import session
    parser = argparse.ArgumentParser(prog=f"along gates {subcmd}", allow_abbrev=False)
    parser.add_argument("--slug", "--issue", dest="slug", default=None, help="Issue slug (default: the issue this session is bound to)")
    if subcmd == "ack":
        parser.add_argument("ids", nargs="*", help="Denial ids (see 'along gates denials')")
        parser.add_argument("--all", action="store_true", help="Acknowledge every open denial")
        parser.add_argument("--note", default=None, help="What the user was told was not done, and why")
    elif subcmd == "approve":
        parser.add_argument("ids", nargs="*", help="Denial ids (see 'along gates denials')")
        parser.add_argument("--all", action="store_true", help="Approve every pending denial")
        parser.add_argument("--reason", default=None, help="Approval rationale (defaults to 'User approved')")
    else:
        parser.add_argument("--json", action="store_true", help="Emit the denials as JSON")
    opts = parser.parse_args(args)

    from ..hooks import predicates
    key = session.current_session_key()

    if subcmd == "denials":
        items = []
        if opts.slug:
            ctx, slug = _denials_target(repo_root, opts.slug)
            if not ctx or not slug:
                what = f"issue '{slug}' has no blackboard"
                print(f"[Error] No gate denials to read: {what} (along start <slug>, or --slug).", file=sys.stderr)
                return 2
            session.settle_gone_targets(ctx, slug, key)
            items = session.denial_status(ctx, slug)
        else:
            ctx, slug = _denials_target(repo_root, None)
            if ctx and slug:
                session.settle_gone_targets(ctx, slug, key)
                items = session.denial_status(ctx, slug)
            stop_items = predicates.stop_denials(repo_root, key)
            known_ids = {d["id"] for d in items}
            for sd in stop_items:
                if sd["id"] not in known_ids:
                    items.append(sd)
            if not items and not (ctx and slug):
                what = "this session is not bound to an issue"
                print(f"[Error] No gate denials to read: {what} (along start <slug>, or --slug).", file=sys.stderr)
                return 2

        if opts.json:
            print(json.dumps(items, indent=2))
            return 0
        if not items:
            target_slug = opts.slug or slug or "current session"
            print(f"No gate denials recorded for '{target_slug}'.")
            return 0
        for d in items:
            state = d["state"]
            if state == session.DENIAL_RESOLVED:
                state = f"resolved ({d['via']})"
            elif state == session.DENIAL_ACKED:
                state = {True: "acked", False: "acked, awaiting the user's reply",
                         None: "acked (unverified)"}.get(d.get("verified"), "acked")
            agent = d.get("subagent_role") or d.get("agent") or d.get("subagent")
            agent_str = f"  (subagent: {agent})" if agent else ""
            owner_str = f"  {session.denial_owner_text(d)}" if "owner_active" in d else ""
            print(f"{d['id']}  {str(d.get('ts', ''))[:19]}  [{d['gate']}]{agent_str}  {state}{owner_str}")
            print(f"    {d.get('target') or d.get('tool') or ''}")
            if d.get("note"):
                print(f"    note: {d['note']}")
        return 0

    if subcmd == "approve":
        reason = (opts.reason or "").strip() or "User approved"
        if opts.slug:
            ctx, slug = _denials_target(repo_root, opts.slug)
            if not ctx or not slug:
                what = f"issue '{slug}' has no blackboard" if slug else "this session is not bound to an issue"
                print(f"[Error] No gate denials to read: {what} (along start <slug>, or --slug).", file=sys.stderr)
                return 2
            items = session.denial_status(ctx, slug)
            for d in items:
                d["ctx"], d["slug"] = ctx, slug
        else:
            items = predicates.session_denials(repo_root, key)
            stop_items = predicates.stop_denials(repo_root, key)
            known_ids = {d["id"] for d in items}
            for sd in stop_items:
                if sd["id"] not in known_ids:
                    items.append(sd)
            cur_ctx, cur_slug = session.bound_blackboard(repo_root, key)
            if not cur_slug and not items:
                print("[Error] No gate denials to read: this session is not bound to an issue (along start <slug>, or --slug).", file=sys.stderr)
                return 2

        if opts.all:
            chosen = [d for d in items if d.get("state") != session.DENIAL_RESOLVED]
        else:
            known = {d["id"]: d for d in items}
            missing = [i for i in opts.ids if i not in known]
            if not opts.ids or missing:
                print(f"[Error] Name denial ids or pass --all; unknown: {', '.join(missing) or '(none given)'}. "
                      "See 'along gates denials'.", file=sys.stderr)
                return 2
            chosen = [known[i] for i in opts.ids if known[i].get("state") != session.DENIAL_RESOLVED]

        if not chosen:
            target_name = opts.slug or (cur_slug if 'cur_slug' in locals() and cur_slug else "current session")
            print(f"-> No pending gate denials to approve for '{target_name}'.")
            return 0

        # [bug--gates-ack-approve-confusion] approve records the user's decision, so the user
        # must have written after the denial; unverified where the runtime keeps no prompts.
        prompt = session.last_user_prompt_at(repo_root, key)
        via = "user-approval" if prompt is not None else "user-approval-unverified"
        if prompt is not None:
            p_at = session._iso_to_epoch(prompt)
            early = [d for d in chosen
                     if p_at is None or (session._iso_to_epoch(str(d.get("ts") or "")) or 0) >= p_at]
            if early:
                print(f"[Error] Not approved: {session.format_denials(early)} was raised after the user's last "
                      "message. Tell the user, wait for their reply, then approve; or record that you told "
                      "them with 'along gates ack <id> --note \"...\"'.", file=sys.stderr)
                return 2

        from collections import defaultdict
        by_slug = defaultdict(list)
        stop_ids = {d["id"] for d in predicates.stop_denials(repo_root, key)}
        for d in chosen:
            if d["id"] in stop_ids:
                predicates.approve_stop_denials(repo_root, key, [d["id"]], reason)
            else:
                d_ctx = d.get("ctx") or (ctx if 'ctx' in locals() else repo_root)
                d_slug = d.get("slug") or (slug if 'slug' in locals() else "")
                session.append_event(d_ctx, d_slug, key, "resolve", extra={"id": d["id"], "via": via, "note": reason})
            session.trace_event(repo_root, key, f"approved denial {d['id']} [{d['gate']}]: {reason}")
            d_slug = d.get("slug") or (slug if 'slug' in locals() else "") or "current session"
            by_slug[d_slug].append(d)

        for s, s_items in by_slug.items():
            print(f"-> Approved {len(s_items)} gate denial(s) of '{s}': {session.format_denials(s_items)}")
        return 0

    note = (opts.note or "").strip()
    if not note:
        print("[Error] along gates ack needs --note \"...\": what the user was told was not done, and why.",
              file=sys.stderr)
        return 2

    if opts.slug:
        ctx, slug = _denials_target(repo_root, opts.slug)
        if not ctx or not slug:
            what = f"issue '{slug}' has no blackboard" if slug else "this session is not bound to an issue"
            print(f"[Error] No gate denials to read: {what} (along start <slug>, or --slug).", file=sys.stderr)
            return 2
        items = session.denial_status(ctx, slug)
        for d in items:
            d["ctx"], d["slug"] = ctx, slug
    else:
        items = predicates.session_denials(repo_root, key)
        stop_items = predicates.stop_denials(repo_root, key)
        known_ids = {d["id"] for d in items}
        for sd in stop_items:
            if sd["id"] not in known_ids:
                items.append(sd)
        cur_ctx, cur_slug = session.bound_blackboard(repo_root, key)
        trace = predicates.load_activity_trace(repo_root, key)
        if not cur_slug and not (trace.get("open_denials") or []) and not items:
            print("[Error] No gate denials to read: this session is not bound to an issue (along start <slug>, or --slug).", file=sys.stderr)
            return 2

    open_items = [d for d in items if d["state"] == session.DENIAL_OPEN]
    if opts.all:
        chosen = open_items
    else:
        known = {d["id"]: d for d in items}
        missing = [i for i in opts.ids if i not in known]
        if not opts.ids or missing:
            print(f"[Error] Name denial ids or pass --all; unknown: {', '.join(missing) or '(none given)'}. "
                  "See 'along gates denials'.", file=sys.stderr)
            return 2
        chosen = [known[i] for i in opts.ids if known[i]["state"] != session.DENIAL_RESOLVED]
    if not chosen:
        target_name = opts.slug or (cur_slug if 'cur_slug' in locals() and cur_slug else "current session")
        print(f"-> No open gate denials for '{target_name}'.")
        return 0

    from collections import defaultdict
    by_slug = defaultdict(list)
    stop_ids = {d["id"] for d in predicates.stop_denials(repo_root, key)}
    for d in chosen:
        if d["id"] in stop_ids:
            predicates.ack_stop_denials(repo_root, key, [d["id"]], note)
        else:
            d_ctx = d.get("ctx") or (ctx if 'ctx' in locals() else repo_root)
            d_slug = d.get("slug") or (slug if 'slug' in locals() else "")
            session.append_event(d_ctx, d_slug, key, "ack", extra={"id": d["id"], "note": note})
        session.trace_event(repo_root, key, f"acknowledged denial {d['id']} [{d['gate']}]: {note}")
        d_slug = d.get("slug") or (slug if 'slug' in locals() else "") or "current session"
        by_slug[d_slug].append(d)

    for s, s_items in by_slug.items():
        print(f"-> Acknowledged {len(s_items)} gate denial(s) of '{s}': {session.format_denials(s_items)}")
    print("   The user must see this in your reply; closeout accepts it once they have replied.")
    return 0
