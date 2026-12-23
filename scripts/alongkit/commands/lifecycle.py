#!/usr/bin/env python3
"""
alongkit.commands.lifecycle - Start, plan approval, status, and history session operations.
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
import os
import re
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional

from .. import entities, frontmatter, history, lifecycle, repo, session, textio
from ..exceptions import CommandError, ValidationError
from .common import flag_value, require_entity_name


def _cli_approval_or_exit(repo_root: str, slug: str) -> str:
    """Hold a CLI plan approval of slug to the user's last message; its approved_via."""
    key = session.current_session_key()
    refusal, via = session.check_cli_approval(repo_root, key, session.plan_path(repo_root, slug))
    if refusal:
        raise ValidationError(f"Plan approval refused: {refusal}.", exit_code=2)
    session.append_trace(repo_root, slug, f"plan approved (along scratch; approved_via: {via})")
    return via


def _print_unsettled_denials(ctx: str, slug: str, key: Optional[str]) -> None:
    """The issue's unsettled gate denials, so the agent asks the user at the start of work,
    not at wrap. Gone targets are settled first. [feat--gate-denial-lifecycle] REQ-3"""
    session.settle_gone_targets(ctx, slug, key)
    items = [d for d in session.denial_status(ctx, slug) if d["state"] != session.DENIAL_RESOLVED]
    if not items:
        return
    print(f"-> {len(items)} unsettled gate denial(s) on this issue (they block wrap):")
    for d in items:
        target = str(d.get("target") or d.get("tool") or "")
        target = target if len(target) <= 80 else target[:77] + "..."
        waiting = ", acknowledged, awaiting the user's reply" if d["state"] == session.DENIAL_ACKED else ""
        print(f"   {d['id']} [{d.get('gate')}] {target}  ({session.denial_owner_text(d)}{waiting})")
    print(f"   Ask the user about them now. Settle each by a retry within the gate's rules, "
          f"or with {session.DENIAL_SETTLE_HINT}.")


def handle_start_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along start <slug> [--approved] [--worktree] [--profile <strict|standard|light>] [--read-root <path>]... [--allow-root <path>]... [--write-scope <path>]...")
        print("  Atomically marks issue in-progress, initializes session blackboard, binds this")
        print("  agent session to the issue, and optionally creates an isolated worktree.")
        print("  The plan stays unapproved until the user approves it; --approved is for scripted runs.")
        print("  --profile sets the gate strictness profile (strict, standard, light) for this session.")
        print("  --read-root (alias --allow-root) / --write-scope add to the issue's read_roots /")
        print("  write_scope frontmatter, read by [gate: workspace-containment].")
        return 0

    today = datetime.now().strftime("%Y-%m-%d")

    profile_arg = flag_value(args, "--profile")
    if profile_arg:
        try:
            from alongkit import profiles
            profile_val = profiles.validate_profile(profile_arg)
        except ValueError as exc:
            raise ValidationError(str(exc), exit_code=2)
        if profile_val == profiles.PROFILE_AUTONOMOUS:
            raise ValidationError("The autonomous profile is set by the operator environment (ALONG_PROFILE / ALONG_AUTONOMOUS).", exit_code=2)
    else:
        profile_val = None

    scope_flags: Dict[str, List[str]] = {"--read-root": [], "--allow-root": [], "--write-scope": []}
    i = 1
    while i < len(args):
        if args[i] in scope_flags:
            if i + 1 >= len(args) or args[i + 1].startswith("--"):
                raise ValidationError(f"{args[i]} requires a path.", exit_code=2)
            scope_flags[args[i]].append(args[i + 1])
            i += 2
            continue
        i += 1

    slug = require_entity_name(args[0].lower(), "along start <slug> [--approved] [--worktree] [--profile <profile>]")
    issue = entities.find_issue_by_slug(repo_root, slug)
    if not issue:
        from alongkit import drafts
        draft = drafts.find_draft(repo_root, slug)
        if draft:
            new_path = drafts.promote(repo_root, slug)
            print(f"-> Promoted draft to {repo.safe_relpath(new_path, repo_root)}")
            issue = entities.find_issue_by_slug(repo_root, slug)
    if not issue:
        matches = []
        try:
            contexts = repo.find_agent_contexts(repo_root)
            for ctx in contexts:
                if repo._same_path(ctx, repo_root):
                    continue
                found = entities.find_issue_by_slug(ctx, slug)
                if found:
                    matches.append((ctx, found))
        except (OSError, ValueError):
            pass

        if len(matches) == 1:
            sub_ctx, found_iss = matches[0]
            rel_sub = repo.canonical_relpath(sub_ctx, repo_root)
            k = entities.canonical_key(found_iss["type"], found_iss["slug"])
            raise CommandError(
                f"Issue '{slug}' was not found in the current context (.along/ISSUES/).\n"
                f"It belongs to subproject '{rel_sub}' ({k}).\n"
                f"To work on it, navigate to that subproject first:\n"
                f"    (cd {rel_sub} && along start {found_iss['slug']})",
                exit_code=1,
            )
        elif len(matches) > 1:
            lines = [f"Issue '{slug}' was not found in the current context, but exists in multiple subprojects:"]
            for sub_ctx, found_iss in matches:
                rel_sub = repo.canonical_relpath(sub_ctx, repo_root)
                k = entities.canonical_key(found_iss["type"], found_iss["slug"])
                lines.append(f"  - {rel_sub} ({k}) -> (cd {rel_sub} && along start {found_iss['slug']})")
            raise CommandError("\n".join(lines), exit_code=1)

        raise CommandError(f"Issue '{slug}' not found in .along/ISSUES/.", exit_code=1)

    issue_path = issue.get("file_path", "")
    is_closed = issue.get("done") or issue.get("status") in entities.CLOSED_ISSUE_STATUSES or "done" in os.path.normpath(issue_path).split(os.sep)
    if is_closed:
        raise CommandError(
            f"Cannot start work on issue '{slug}': issue is already closed in ISSUES/done/ (status: {issue.get('status')}).\n"
            f"To resume work on a closed issue, reopen it first:\n"
            f"    along issue reopen {slug}",
            exit_code=1,
        )

    if issue_path and os.path.isfile(issue_path):
        try:
            content = textio.read_text(issue_path, strict=False)
            is_stub, stub_reasons = entities.is_issue_stub(content)
            if is_stub:
                raise ValidationError(
                    f"Cannot start work on issue '{slug}': issue contains unfilled scaffold placeholders:\n"
                    + "\n".join(f"  - {r}" for r in stub_reasons)
                    + f"\nPopulate '{repo.safe_relpath(issue_path, repo_root)}' with actual requirements and context before starting work.",
                    exit_code=2,
                )
        except OSError:
            pass

    allow_dirty = "--allow-dirty" in args
    is_worktree = "--worktree" in args

    key_now = session.current_session_key()
    _bctx, bound_slug = session.bound_blackboard(repo_root, key_now)
    restart_own = issue.get("status") == "in-progress" and bound_slug == issue["slug"]

    if not is_worktree and not restart_own:
        from alongkit import closeout
        top = closeout.git_top(repo_root)
        if top:
            changes = closeout.git_changes(repo_root)
            if changes:
                target_fm = issue.get("frontmatter") or {}
                target_children = [entities.parse_key(entities._ref_key(c)[1])[1] for c in (target_fm.get("children") or [])]
                target_parent = entities.parse_key(entities._ref_key(target_fm.get("parent") or "")[1])[1] if target_fm.get("parent") else None

                def _is_hierarchy_member(c_slug: str, c_fm: Optional[Dict[str, Any]] = None) -> bool:
                    if c_slug == issue["slug"]:
                        return True
                    if c_slug in target_children:
                        return True
                    if target_parent and c_slug == target_parent:
                        return True
                    if c_fm:
                        c_ch = [entities.parse_key(entities._ref_key(c)[1])[1] for c in (c_fm.get("children") or [])]
                        if issue["slug"] in c_ch:
                            return True
                        c_p = entities.parse_key(entities._ref_key(c_fm.get("parent") or "")[1])[1] if c_fm.get("parent") else None
                        if c_p and c_p == issue["slug"]:
                            return True
                    return False

                in_progress = [i for i in entities.scan_issues(repo_root) if i.get("status") == "in-progress"]
                if issue.get("status") != "in-progress":
                    in_progress.append(issue)  # the issue being started may hold earlier edit events
                claimed = set()
                for ip in in_progress:
                    for p in session.attributed_files(repo_root, ip["slug"]):
                        claimed.add(closeout.path_key(repo.canonical_relpath(os.path.join(repo_root, p), top)))
                unattributed_candidates = [p for p in changes if closeout.path_key(p) not in claimed]

                # Check if all modifications in the working tree belong to the issue or its umbrella hierarchy [REQ-2]
                hierarchy_slugs = {issue["slug"]} | set(target_children)
                if target_parent:
                    hierarchy_slugs.add(target_parent)
                hierarchy_claimed = set()
                for h_slug in hierarchy_slugs:
                    for p in session.attributed_files(repo_root, h_slug):
                        hierarchy_claimed.add(closeout.path_key(repo.canonical_relpath(os.path.join(repo_root, p), top)))
                    for p in changes:
                        pk = closeout.path_key(p)
                        if f"/{h_slug}" in pk or f"--{h_slug}" in pk or pk.startswith(f".along/issues/{h_slug}"):
                            hierarchy_claimed.add(pk)
                for proj in closeout.PROJECTION_FILES:
                    hierarchy_claimed.add(closeout.path_key(proj))

                all_belong_to_issue = all(closeout.path_key(p) in hierarchy_claimed for p in changes)

                # 1. Hard block if uncommitted files from previously completed (wrapped) issues exist
                done_attr = closeout.done_issues_attribution(repo_root)
                wrapped_groups: Dict[str, List[str]] = {}
                for dkey, dinfo in done_attr.items():
                    if _is_hierarchy_member(dkey):
                        continue
                    all_dpaths = {closeout.path_key(p) for p in list(dinfo["files"].keys()) + dinfo["entity_files"]}
                    matched = [p for p in unattributed_candidates if closeout.path_key(p) in all_dpaths]
                    if matched:
                        wrapped_groups[dkey] = sorted(matched)
                if wrapped_groups and not allow_dirty and not all_belong_to_issue:
                    msg_lines = ["Working tree has uncommitted changes from completed (wrapped) issue(s):"]
                    for dkey, wpaths in sorted(wrapped_groups.items()):
                        msg_lines.append(f"  - {dkey}:")
                        for wp in wpaths[:5]:
                            msg_lines.append(f"      {wp}")
                        if len(wpaths) > 5:
                            msg_lines.append(f"      ... and {len(wpaths) - 5} more")
                    msg_lines.append("Commit them first ('along commit -i <slug> --paths ...' or 'along session close'),")
                    msg_lines.append(f"or pass --allow-dirty to override: along start {issue['slug']} --allow-dirty")
                    raise CommandError("\n".join(msg_lines), exit_code=1)

                # 2. Block if active in-progress issue exists with uncommitted working tree changes
                active_others = [i for i in in_progress if not _is_hierarchy_member(i.get("slug", ""), i.get("frontmatter"))]
                if active_others and not allow_dirty and not all_belong_to_issue:
                    changed_keys = {closeout.path_key(p): p for p in changes}
                    active_with_changes = []
                    for other in active_others:
                        other_slug = other["slug"]
                        attr_files = session.attributed_files(repo_root, other_slug)
                        other_top_paths = [repo.canonical_relpath(os.path.join(repo_root, p), top) for p in attr_files]
                        dirty_for_other = [changed_keys[closeout.path_key(p)] for p in other_top_paths if closeout.path_key(p) in changed_keys]
                        if dirty_for_other:
                            active_with_changes.append((other["slug"], dirty_for_other))

                    if active_with_changes:
                        msg_lines = ["Active in-progress issue(s) exist with uncommitted working tree changes:"]
                        for os_slug, os_paths in active_with_changes:
                            msg_lines.append(f"  - {os_slug}:")
                            for op in os_paths[:5]:
                                msg_lines.append(f"      {op}")
                            if len(os_paths) > 5:
                                msg_lines.append(f"      ... and {len(os_paths) - 5} more")
                        msg_lines.append(f"To work on '{issue['slug']}' in parallel without dirtying this tree, use:")
                        msg_lines.append(f"  along start {issue['slug']} --worktree")
                        msg_lines.append(f"Or commit the current changes first, or pass --allow-dirty to proceed anyway: along start {issue['slug']} --allow-dirty")
                        raise CommandError("\n".join(msg_lines), exit_code=1)

    updates: Dict[str, Any] = {"status": "in-progress", "updated": today}
    read_root_args = scope_flags["--read-root"] + scope_flags["--allow-root"]
    if read_root_args:
        fm_existing = issue.get("frontmatter") or {}
        current_rr = fm_existing.get("read_roots") or []
        current_rr = [current_rr] if isinstance(current_rr, str) else [str(p) for p in current_rr]
        updates["read_roots"] = current_rr + [p for p in read_root_args if p not in current_rr]
    if scope_flags["--write-scope"]:
        current_ws = (issue.get("frontmatter") or {}).get("write_scope") or []
        current_ws = [current_ws] if isinstance(current_ws, str) else [str(p) for p in current_ws]
        updates["write_scope"] = current_ws + [p for p in scope_flags["--write-scope"] if p not in current_ws]
    fpath, new_fm = entities.update_issue_frontmatter(repo_root, issue["slug"], updates)
    rel_path = repo.normalize_posix(repo.safe_relpath(fpath, repo_root))
    print(f"-> Marked issue in-progress: {rel_path}")

    entities.sync_issues_board(repo_root, recent_done_limit=entities.RECENT_DONE_LIMIT)

    title = new_fm.get("title", issue["slug"].replace("-", " ").capitalize())
    st = session.init_session(repo_root, issue["slug"], title=title, profile=profile_val)
    sdir = session.get_session_dir(repo_root, issue["slug"])
    key = session.current_session_key()

    if "--approved" in args:
        refusal, via = session.check_cli_approval(repo_root, key, session.plan_path(repo_root, issue["slug"]))
        if refusal:
            raise ValidationError(f"--approved refused: {refusal}.", exit_code=2)
    # A plan approved ahead (`along plan approve <slug>` before start) runs without a second
    # approval, when the approval was given on this machine. [feat--pre-approved-plans]
    plan_state = session.issue_plan_state(repo_root, issue["slug"])
    ready = plan_state == session.PLAN_READY
    binding = session.bind_session(repo_root, issue["slug"], key=key,
                                   approved=True if ("--approved" in args or ready) else None,
                                   profile=profile_val)
    if "--approved" in args:
        session.mark_approval(repo_root, key, via)
        session.append_trace(repo_root, issue["slug"], f"plan approved (along start --approved; approved_via: {via})")
    elif ready:
        session.mark_approval(repo_root, key, session.APPROVED_VIA_ISSUE_PLAN, session.read_plan(repo_root, issue["slug"]))
        session.append_trace(repo_root, issue["slug"],
                             f"plan approved (approved issue plan; approved_via: {session.APPROVED_VIA_ISSUE_PLAN})")
        session.append_event(repo_root, issue["slug"], key, "approve")
    approved = "--approved" in args or ready or session.is_plan_approved(repo_root, slug=issue["slug"], key=key)
    st = session.set_session_phase(repo_root, "execution" if approved else "planning",
                                   slug=issue["slug"], plan_approved=approved)
    print(f"-> Initialized session blackboard: {sdir} "
          f"(phase: {st.get('phase')}, plan_approved: {str(bool(st.get('plan_approved'))).lower()})")
    # Commits refuse when the checkout later sits on another branch. [feat--shared-checkout-branch-guard]
    start_branch = session.record_branch(repo_root, issue["slug"])
    if start_branch:
        print(f"-> Work starts on branch '{start_branch}'; commits for '{issue['slug']}' are refused on another branch.")
    if binding:
        print(f"-> Bound agent session {binding['key']} to '{issue['slug']}'.")
    else:
        print("-> No agent session id in the environment; gates fall back to the single in-progress issue.")
    if profile_val:
        print(f"-> Active profile set to '{profile_val}'.")
    plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(repo_root, issue["slug"]), repo_root))
    if ready:
        print(f"-> Using the approved plan in {plan_rel}; no further approval needed. Correct it as the work "
              f"requires ('along plan revise'); only a problem the ticket cannot absorb goes to the user "
              f"('along plan rework').")
    elif plan_state == session.PLAN_UNCONFIRMED and not approved:
        print(f"-> The ticket says plan_status: approved, but that approval is not confirmed on this machine "
              f"(approved elsewhere, or set by hand). Show {plan_rel} to the user and run "
              f"'along plan approve {issue['slug']}' after their yes.")
    elif plan_state == "needs-rework" and not approved:
        print(f"-> The plan in {plan_rel} needs rework (see its last 'Rework requested' note): revise it with the "
              f"user, then approve it.")
    if not approved:
        print(
            f"-> Edits unlock after the user approves the plan. Write the plan directly into {plan_rel} "
            f"(run 'along plan draft {issue['slug']}'), show that path, then run 'along plan approve {issue['slug']}' "
            "after the user's explicit yes (or EnterPlanMode / ExitPlanMode). Do not keep plans in temp/scratch dirs."
        )
    _print_unsettled_denials(repo_root, issue["slug"], key)

    if "--worktree" in args:
        from alongkit import worktree
        force_cross = "--force-cross-os" in args
        if not force_cross and worktree.is_cross_os_mount(repo_root):
            print("[Warning] Worktree unavailable on cross-OS mount; degrading to in-place mode.", file=sys.stderr)
            print(f"-> Ready to work on issue '{issue['slug']}'. Active issue bound.")
        else:
            try:
                info = worktree.create_worktree(repo_root, issue["slug"], force_cross_os=force_cross)
                print(f"-> Created isolated worktree: {info.path}")
                print("-> Ready to work in worktree. Run tests and edits there.")
            except RuntimeError as exc:
                if "cross-os" in str(exc).lower():
                    print(f"[Warning] Worktree unavailable on cross-OS mount: {exc}; degrading to in-place mode.", file=sys.stderr)
                    print(f"-> Ready to work on issue '{issue['slug']}'. Active issue bound.")
                else:
                    raise
    else:
        print(f"-> Ready to work on issue '{issue['slug']}'. Active issue bound.")

    return 0


def _resolve_plan_target(
    repo_root: str,
    raw_slug: str,
    allow_scratch_fallback: bool = False,
) -> Tuple[str, str, Optional[Dict[str, Any]]]:
    """Resolve `(ctx, slug, issue)` across root and nested subprojects.

    Converts ambiguous cross-context matches into a exit-code 2 `ValidationError`.
    When `allow_scratch_fallback` is True and no ticket matches, falls back to a local
    scratch blackboard under `repo_root` if present.
    """
    try:
        ctx, issue = entities.resolve_issue_context(repo_root, raw_slug.lower())
    except ValueError as exc:
        raise ValidationError(str(exc), exit_code=2)
    if ctx and issue:
        return ctx, str(issue["slug"]), issue

    _, clean_ref = entities._ref_key(raw_slug.lower())
    _, clean_slug = entities.parse_key(clean_ref)
    if allow_scratch_fallback and session.load_state(repo_root, clean_slug) is not None:
        return repo_root, clean_slug, None
    return repo_root, clean_slug, None


def _validate_plan_issue_not_stub(
    repo_root: str,
    issue: Optional[Dict[str, Any]],
    slug: str,
    action: str = "Plan approval",
) -> None:
    """Refuse plan actions on issues whose ticket still holds unfilled scaffold placeholders."""
    if not issue or not os.path.isfile(issue.get("file_path", "")):
        return
    try:
        iss_txt = textio.read_text(issue["file_path"], strict=False)
    except OSError:
        return
    is_stub, stub_reasons = entities.is_issue_stub(iss_txt)
    if is_stub:
        rel = repo.normalize_posix(repo.safe_relpath(issue["file_path"], repo_root))
        raise ValidationError(
            f"{action} refused: issue '{slug}' contains unfilled scaffold placeholders:\n"
            + "\n".join(f"  - {r}" for r in stub_reasons)
            + f"\n  Populate '{rel}' with actual requirements first.",
            exit_code=2,
        )


def _validate_issue_verify_for_approval(repo_root: str, slug: str) -> Optional[Dict[str, Any]]:
    from .. import entities, verify as verify_mod
    try:
        resolved_ctx, iss = entities.resolve_issue_context(repo_root, slug)
    except ValueError as exc:
        raise CommandError(f"Plan approval refused: {exc}", exit_code=1)
    ctx = resolved_ctx or entities.reference_context(repo_root, slug) or repo_root
    iss = iss or entities.find_issue_by_slug(ctx, slug)
    if not iss or not iss.get("frontmatter"):
        return None
    raw_verify = iss["frontmatter"].get("verify")
    if raw_verify is None:
        return None
    if not isinstance(raw_verify, dict):
        raise CommandError(f"Plan approval refused: verify in issue '{slug}' must be a mapping.", exit_code=1)
    verify_dict = dict(raw_verify)
    policy = verify_mod.policy_from_block(verify_dict, source="issue", issue=slug)
    itype = iss.get("type") or (iss.get("frontmatter") or {}).get("type")
    problems = verify_mod.policy_problems(ctx, policy, issue_type=itype)
    if problems:
        raise CommandError(
            f"Plan approval refused: invalid verify policy in issue '{slug}':\n"
            + "\n".join(f"  - {p}" for p in problems),
            exit_code=1,
        )
    return verify_dict


def _handle_batch_plan_approve(repo_root: str, from_dir: str, dry_run: bool, key: Optional[str]) -> None:
    if not os.path.isdir(from_dir):
        raise ValidationError(f"Plan directory does not exist: '{from_dir}'", exit_code=2)

    plan_files = sorted([
        os.path.join(from_dir, f) for f in os.listdir(from_dir)
        if f.endswith(".md") and not f.startswith(".") and os.path.isfile(os.path.join(from_dir, f))
    ])
    if not plan_files:
        raise ValidationError(f"No markdown plan files found in '{from_dir}'.", exit_code=2)

    candidates = []
    has_errors = False

    for p in plan_files:
        fname = os.path.basename(p)
        try:
            content = textio.read_text(p, strict=False)
        except OSError as exc:
            candidates.append({"file": fname, "path": p, "error": f"Cannot read file: {exc}"})
            has_errors = True
            continue

        is_draft = session.is_plan_draft(content)
        fm, _, _ = frontmatter.try_parse(content) if frontmatter else ({}, "", "")

        target_key = fm.get("issue") or fm.get("slug")
        if not target_key:
            m = re.match(r"^(?:\d+[-_]+)?(?P<type>feat|bug|debt|task|docs|spike)--(?P<slug>[a-z0-9_-]+)(?:\.plan)?\.md$", fname, re.IGNORECASE)
            if m:
                target_key = f"{m.group('type')}--{m.group('slug')}"
            else:
                m2 = re.match(r"^(?:\d+[-_]+)?(?P<slug>[a-z0-9_-]+)(?:\.plan)?\.md$", fname, re.IGNORECASE)
                if m2:
                    target_key = m2.group("slug")

        if not target_key:
            candidates.append({"file": fname, "path": p, "error": "Could not determine target issue (specify issue: in frontmatter or use NN--<key>.md)"})
            has_errors = True
            continue

        ref = str(target_key).lower()
        _, clean_ref = entities._ref_key(ref)
        _, clean_slug = entities.parse_key(clean_ref)
        try:
            cand_ctx, issue = entities.resolve_issue_context(repo_root, ref)
        except ValueError as exc:
            candidates.append({"file": fname, "path": p, "slug": clean_slug, "error": str(exc)})
            has_errors = True
            continue

        if not cand_ctx or not issue:
            candidates.append({"file": fname, "path": p, "slug": clean_slug, "error": f"Issue '{clean_slug}' not found in .along/ISSUES/"})
            has_errors = True
            continue

        if is_draft:
            candidates.append({"file": fname, "path": p, "slug": clean_slug, "error": "Plan is marked with status: draft"})
            has_errors = True
            continue

        resolved_slug = str(issue["slug"])
        try:
            _validate_issue_verify_for_approval(cand_ctx, resolved_slug)
        except CommandError as err:
            candidates.append({"file": fname, "path": p, "slug": resolved_slug, "error": str(err)})
            has_errors = True
            continue

        candidates.append({
            "file": fname,
            "path": p,
            "ctx": cand_ctx,
            "slug": resolved_slug,
            "content": content,
            "error": None,
        })

    if dry_run:
        print(f"Batch Plan Approval Preview (from '{from_dir}'):")
        for c in candidates:
            if c.get("error"):
                print(f"  - {c['file']} -> {c.get('slug', '?')} [REFUSED: {c['error']}]")
            else:
                print(f"  - {c['file']} -> {c['slug']} [READY]")
        return 0

    if has_errors:
        err_details = "\n".join(f"  - {c['file']}: {c['error']}" for c in candidates if c.get("error"))
        msg = (
            f"Batch plan approval aborted: {sum(1 for c in candidates if c.get('error'))} file(s) cannot be approved:\n"
            + err_details
            + "\nResolve draft status or missing issues, or use --dry-run to inspect."
        )
        raise ValidationError(msg, exit_code=2)

    approved_count = 0
    touched_contexts: List[str] = []
    for c in candidates:
        cand_ctx = c["ctx"]
        slug = c["slug"]
        text = c["content"]
        verify_block = _validate_issue_verify_for_approval(cand_ctx, slug)
        session.write_issue_plan(cand_ctx, slug, text, f"plan approve --from {from_dir}")
        session.approve_issue_plan(cand_ctx, slug, session.APPROVED_VIA_CLI, key=key, verify=verify_block)
        plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(cand_ctx, slug), repo_root))
        print(f"-> Approved plan for '{slug}' (kept in {plan_rel})")
        approved_count += 1
        if not any(repo._same_path(cand_ctx, existing) for existing in touched_contexts):
            touched_contexts.append(cand_ctx)

    for cand_ctx in touched_contexts:
        entities.sync_issues_board(cand_ctx, recent_done_limit=entities.RECENT_DONE_LIMIT)
    print(f"-> Successfully batch-approved plans for {approved_count} issue(s).")
    return 0


def handle_plan_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along plan draft [<slug>] [--plan-file <path>]")
        print("                                     Scaffold or validate .along/ISSUES/<key>/plan.md and mark")
        print("                                     plan_status: needs-approval before presenting to the user")
        print("       along plan approve [<slug>] [--plan-file <path>]")
        print("                                     Record the user's approval of .along/ISSUES/<key>/plan.md in place")
        print("                                     (run only after an explicit yes; --plan-file imports from a path).")
        print("                                     Before 'along start' it approves ahead: 'along start <slug>' runs it")
        print("       along plan approve --from <dir> [--dry-run]")
        print("                                     Batch-approve candidate plan files in <dir> into corresponding issues")
        print("       along plan revise <slug> --plan-file <path> --reason \"...\"")
        print("                                     Append a correction made during the work as the plan's next revision")
        print("       along plan rework <slug> --reason \"...\"")
        print("                                     The plan cannot be followed within the ticket: mark it needs-rework")
        print("       along plan approve --closeout <slug>... | --closeout --ready")
        print("                                     Record the user's approval to close these issues out (after an explicit yes)")
        print("       along plan status [<slug>]    Show this session's binding, phase and approval, and the issue plan")
        return 0
    sub = args[0].lower()
    key = session.current_session_key()
    if sub == "draft":
        raw_slug = args[1].lower() if len(args) > 1 and not args[1].startswith("-") else None
        plan_file = flag_value(args, "--plan-file")
        if "--plan-file" in args and not plan_file:
            raise ValidationError("--plan-file needs a path.", exit_code=2)
        usage = "along plan draft [<slug>] [--plan-file <path>]"
        if raw_slug:
            ctx, slug = _require_plan_issue(repo_root, ["draft", raw_slug], usage)
        else:
            bound = session.resolve_bound(repo_root, key)
            if bound:
                ctx, slug = _require_plan_issue(bound[0], ["draft", bound[1]], usage)
            else:
                active_slug = session.get_active_session_slug(repo_root, key)
                if not active_slug:
                    raise ValidationError(f"Usage: {usage}", exit_code=2)
                ctx, slug = _require_plan_issue(repo_root, ["draft", active_slug], usage)
        issue = entities.find_issue_by_slug(ctx, slug) or {}
        _validate_plan_issue_not_stub(repo_root, issue, slug, action="Plan draft")

        target_plan = session.plan_path(ctx, slug)
        plan_rel = repo.normalize_posix(repo.safe_relpath(target_plan, repo_root))
        draft_msg = (
            f"-> Draft plan ready in {plan_rel} (plan_status: needs-approval). "
            f"Show {plan_rel} to the user and run 'along plan approve {slug}' after their explicit yes."
        )
        if plan_file:
            try:
                text = textio.read_text(plan_file, strict=False)
            except OSError as exc:
                raise ValidationError(f"Cannot read --plan-file '{plan_file}': {exc}", exit_code=2)
            if session.is_plan_draft(text):
                raise ValidationError(
                    f"Plan in '{plan_file}' is marked with status: draft; finalize it before requesting approval.",
                    exit_code=2,
                )
            if not text.strip() or session.is_scaffold_plan(text):
                raise ValidationError(f"Plan in '{plan_file}' is empty or still the scaffold.", exit_code=2)
            _validate_issue_verify_for_approval(ctx, slug)
            session.write_issue_plan(ctx, slug, text, "along plan draft --plan-file")
        elif not os.path.isfile(target_plan) or not textio.read_text(target_plan, strict=False).strip():
            title = str((issue.get("frontmatter") or {}).get("title") or slug.replace("-", " ").capitalize())
            os.makedirs(os.path.dirname(target_plan), exist_ok=True)
            textio.write_text(target_plan, session.scaffold_plan_text(slug, title), newline="\n")
            draft_msg = (
                f"-> Scaffolded draft plan in {plan_rel} (plan_status: needs-approval). "
                f"Write the plan directly in {plan_rel}, show it to the user, and run 'along plan approve {slug}' after their yes."
            )
        else:
            existing = textio.read_text(target_plan, strict=False)
            if session.is_scaffold_plan(existing):
                draft_msg = (
                    f"-> Draft plan in {plan_rel} is still the scaffold (plan_status: needs-approval). "
                    f"Populate {plan_rel}, show it to the user, and run 'along plan approve {slug}' after their yes."
                )
            elif session.is_plan_draft(existing):
                raise ValidationError(
                    f"Plan in {plan_rel} is marked with status: draft; finalize it before requesting approval.",
                    exit_code=2,
                )
            else:
                _validate_issue_verify_for_approval(ctx, slug)

        session.set_plan_status(ctx, slug, "needs-approval")
        entities.sync_issues_board(ctx, recent_done_limit=entities.RECENT_DONE_LIMIT)
        if session.load_state(ctx, slug) is not None:
            session.set_session_phase(ctx, "planning", slug=slug, plan_approved=False)
        print(draft_msg)
        return 0
    if sub == "approve" and "--from" in args:
        from_dir = flag_value(args, "--from")
        if not from_dir:
            raise ValidationError("--from requires a directory path.", exit_code=2)
        return _handle_batch_plan_approve(repo_root, from_dir, dry_run="--dry-run" in args, key=key) or 0
    if sub == "approve" and "--closeout" in args:
        if not key:
            raise ValidationError("No agent session id in the environment: a closeout approval belongs to a session.", exit_code=2)
        if "--ready" in args:
            from alongkit import closeout
            slugs = [i["slug"] for i in closeout.closeout_status(repo_root)["items"] if i["verdict"] == "ready"]
        else:
            slugs = [entities.parse_key(a.lower())[1] for a in args[args.index("--closeout") + 1:]
                     if not a.startswith("-")]
        if not slugs:
            raise ValidationError(
                "Nothing to approve: name the issues ('--closeout <slug>...') or use '--ready' when 'along session list' shows ready issues.",
                exit_code=2,
            )
        session.record_closeout_approval(repo_root, key, slugs)
        print(f"-> Closeout approved for {', '.join(slugs)} (session: {key}). "
              "Next: 'along session close " + " ".join(slugs) + " [--push]'.")
        return 0
    if sub == "approve":
        raw_slug = args[1].lower() if len(args) > 1 and not args[1].startswith("-") else None
        plan_file = flag_value(args, "--plan-file")
        if "--plan-file" in args and not plan_file:
            raise ValidationError("--plan-file needs a path.", exit_code=2)
        ctx = repo_root
        slug: Optional[str] = None
        bound_issue: Optional[Dict[str, Any]] = None
        if raw_slug:
            ctx, slug, bound_issue = _resolve_plan_target(repo_root, raw_slug, allow_scratch_fallback=True)
        else:
            bound = session.resolve_bound(repo_root, key)
            if bound:
                ctx, slug = bound
                bound_issue = entities.find_issue_by_slug(ctx, slug)
            else:
                slug = session.get_active_session_slug(repo_root, key)
                if slug:
                    ctx = entities.reference_context(repo_root, slug) or repo_root
                    bound_issue = entities.find_issue_by_slug(ctx, slug)
        if plan_file and not slug:
            raise ValidationError("--plan-file needs an issue: 'along start <slug>' first, or pass <slug>.", exit_code=2)
        if slug and session.load_state(ctx, slug) is None:
            return _approve_ahead(repo_root, raw_slug or slug, key, plan_file, ctx=ctx if bound_issue else None) or 0
        if slug:
            plan_path = plan_file or session.plan_path(ctx, slug)
        else:
            plan_path = None
        refusal, via = session.check_cli_approval(ctx, key, plan_path)
        if refusal:
            target_hint = (
                repo.normalize_posix(repo.safe_relpath(session.plan_path(ctx, slug), repo_root))
                if slug else ".along/ISSUES/<key>/plan.md"
            )
            msg = (
                f"Plan approval refused: {refusal}.\n"
                f"  Write the plan directly into {target_hint} (run 'along plan draft {slug or '<slug>'}'), "
                "show that path to the user, and run 'along plan approve' in place after their explicit yes "
                "(or use EnterPlanMode / ExitPlanMode; never keep plans in temp or scratch directories)."
            )
            raise ValidationError(msg, exit_code=2)
        if slug:
            if plan_file:
                try:
                    plan_text = textio.read_text(plan_file, strict=False)
                except OSError as exc:
                    raise ValidationError(f"Cannot read --plan-file '{plan_file}': {exc}", exit_code=2)
                rev = session.record_plan(ctx, slug, plan_text, "plan approve --plan-file")
                if rev:
                    plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(ctx, slug), repo_root))
                    print(f"-> Recorded plan revision {rev} in {plan_rel}")
            if not session.plan_recorded(ctx, slug):
                plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(ctx, slug), repo_root))
                msg = (
                    f"No plan recorded for '{slug}': {plan_rel} is still the scaffold.\n"
                    f"  Write the plan directly into {plan_rel} (run 'along plan draft {slug}'), "
                    f"show that path to the user, then run 'along plan approve {slug}' after their yes."
                )
                raise ValidationError(msg, exit_code=2)
            bound_issue = bound_issue or entities.find_issue_by_slug(ctx, slug)
            _validate_plan_issue_not_stub(repo_root, bound_issue, slug, action="Plan approval")
            verify_block = _validate_issue_verify_for_approval(ctx, slug)
            session.set_session_phase(ctx, "execution", slug=slug, plan_approved=True)
            plan_now = session.read_plan(ctx, slug)
            session.mark_approval(ctx, key, via, plan_now)
            session.approve_issue_plan(ctx, slug, via, key=key, verify=verify_block)
            if bound_issue:
                entities.sync_issues_board(ctx, recent_done_limit=entities.RECENT_DONE_LIMIT)
            sha = session.plan_sha256(plan_now)
            trace_extra = f", plan_sha256: {sha[:12]}" if sha else ""
            session.append_trace(ctx, slug, f"plan approved (along plan approve) approved_via: {via}{trace_extra}")
            session.append_event(ctx, slug, key, "approve")
            print(f"-> Plan approved for '{slug}' (session: {key or 'none'}, via: {via}).")
        elif key:
            session.record_plan_approval(repo_root, key, via)
            print(f"-> Plan approved for session {key}; it applies to the next 'along start <slug>'.")
        else:
            raise CommandError("No issue bound and no agent session id; run 'along start <slug>' first.", exit_code=1)
        return 0
    if sub in ("revise", "rework"):
        ctx, slug = _require_plan_issue(repo_root, args, f"along plan {sub} <slug>")
        reason = (flag_value(args, "--reason") or "").strip()
        if not reason:
            raise ValidationError(f"--reason is required: say why the plan {'changed' if sub == 'revise' else 'cannot be followed'}.", exit_code=2)
        started = session.load_state(ctx, slug) is not None
        if sub == "revise":
            plan_file = flag_value(args, "--plan-file")
            if not plan_file:
                raise ValidationError("--plan-file is required: the corrected plan (or the part that changed).", exit_code=2)
            try:
                text = textio.read_text(plan_file, strict=False)
            except OSError as exc:
                raise ValidationError(f"Cannot read --plan-file '{plan_file}': {exc}", exit_code=2)
            if started:
                rev = session.record_plan(ctx, slug, text, "along plan revise", key=key, reason=reason)
            else:
                rev = session.write_issue_plan(ctx, slug, text, "along plan revise", reason=reason)
            if not rev:
                print("-> Plan unchanged: it already ends with this text.")
            else:
                print(f"-> Recorded plan revision {rev} for '{slug}' (status: {session.plan_status(ctx, slug) or 'none'}).")
            return 0
        session.request_plan_rework(ctx, slug, reason, key=key)
        entities.sync_issues_board(ctx, recent_done_limit=entities.RECENT_DONE_LIMIT)
        if started:
            session.set_session_phase(ctx, "planning", slug=slug, plan_approved=False)
            session.append_trace(ctx, slug, f"plan needs rework: {reason}")
        print(f"-> Plan of '{slug}' marked needs-rework. Stop and ask the user: the ticket cannot be met "
              "as planned. Revise the plan with them, then 'along plan approve' after their yes.")
        return 0
    if sub == "status":
        named = args[1].lower() if len(args) > 1 and not args[1].startswith("-") else None
        ctx = repo_root
        if named:
            ctx, slug, _iss = _resolve_plan_target(repo_root, named, allow_scratch_fallback=True)
            how = "named"
        else:
            bound = session.resolve_bound(repo_root, key)
            slug, how = session.resolve_active_session(repo_root, key)
            if how == "elsewhere" and bound:
                ctx, slug = bound
                how = "binding"
        print(f"Session key: {key or 'none (no session id in environment)'}")
        print(f"Issue:       {slug or '-'} ({how})")
        print(f"Phase:       {session.get_session_phase(ctx, slug=slug, key=key)}")
        print(f"Approved:    {str(session.is_plan_approved(ctx, slug=slug, key=key)).lower()}")
        if slug and session.issue_file(ctx, slug):
            state = session.issue_plan_state(ctx, slug)
            shown = {session.PLAN_READY: "approved (ready; confirmed on this machine)",
                     session.PLAN_UNCONFIRMED: "approved in the ticket, not confirmed on this machine"}.get(state, state)
            plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(ctx, slug), repo_root))
            print(f"Issue plan:  {shown or 'none'} ({plan_rel})")
        return 0
    raise ValidationError(f"Unknown plan subcommand '{sub}'. Use: draft, approve, revise, rework, status.", exit_code=2)


def _require_plan_issue(repo_root: str, args: List[str], usage: str) -> Tuple[str, str]:
    """The open issue named in args[1], as `(ctx, bare_slug)`; exits on missing, ambiguous, or closed issue."""
    if len(args) < 2 or args[1].startswith("-"):
        raise ValidationError(f"Usage: {usage}", exit_code=2)
    try:
        ctx, issue = entities.resolve_issue_context(repo_root, args[1].lower())
    except ValueError as exc:
        raise ValidationError(str(exc), exit_code=2)
    if not ctx or not issue:
        raise CommandError(f"Issue '{args[1]}' not found in .along/ISSUES/.", exit_code=1)
    if issue.get("done") or issue.get("status") in entities.CLOSED_ISSUE_STATUSES:
        raise CommandError(f"Issue '{issue['slug']}' is closed; reopen it first ('along issue reopen {issue['slug']}').", exit_code=1)
    return ctx, str(issue["slug"])


def _approve_ahead(
    repo_root: str,
    slug: str,
    key: Optional[str],
    plan_file: Optional[str],
    ctx: Optional[str] = None,
) -> None:
    """Approve the plan of an issue that has not started; the next `along start` runs it.

    The plan comes from --plan-file, from this session's plan-mode acceptance (ExitPlanMode
    before any issue was bound), or from the issue's own plan.md. The CLI approval is held to
    the user's last message exactly like a started issue's. No blackboard is created.
    [feat--pre-approved-plans]
    """
    target_root = ctx or repo_root
    target_ref = entities._ref_key(slug.lower())[1] if ctx else slug
    resolved_ctx, clean_slug = _require_plan_issue(target_root, ["approve", target_ref], "along plan approve <slug>")
    issue = entities.find_issue_by_slug(resolved_ctx, clean_slug) or {}
    _validate_plan_issue_not_stub(repo_root, issue, clean_slug, action="Plan approval")

    accepted = None if plan_file else session.pending_accepted_plan(resolved_ctx, key)
    if accepted:
        text, via, source = accepted, session.APPROVED_VIA_EXIT_PLAN_MODE, "ExitPlanMode"
    else:
        source_path = plan_file or session.issue_plan_file(resolved_ctx, clean_slug)
        refusal, via = session.check_cli_approval(resolved_ctx, key, source_path)
        if refusal:
            plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(resolved_ctx, clean_slug), repo_root))
            msg = (
                f"Plan approval refused: {refusal}.\n"
                f"  Write the plan directly into {plan_rel} (run 'along plan draft {clean_slug}'), "
                f"show that path to the user, and run 'along plan approve {clean_slug}' in place after their explicit yes."
            )
            raise ValidationError(msg, exit_code=2)
        text, source = None, "plan approve --plan-file"
        if plan_file:
            try:
                text = textio.read_text(plan_file, strict=False)
            except OSError as exc:
                raise ValidationError(f"Cannot read --plan-file '{plan_file}': {exc}", exit_code=2)
    verify_block = _validate_issue_verify_for_approval(resolved_ctx, clean_slug)
    if text:
        session.write_issue_plan(resolved_ctx, clean_slug, text, source)
    if not session.plan_recorded(resolved_ctx, clean_slug):
        plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(resolved_ctx, clean_slug), repo_root))
        raise ValidationError(f"No plan for '{clean_slug}': write {plan_rel} or pass '--plan-file <path>'.", exit_code=2)
    session.approve_issue_plan(resolved_ctx, clean_slug, via, key=key, verify=verify_block)
    if accepted:
        session.release_pending_plan(resolved_ctx, key)
    entities.sync_issues_board(resolved_ctx, recent_done_limit=entities.RECENT_DONE_LIMIT)
    plan_rel = repo.normalize_posix(repo.safe_relpath(session.plan_path(resolved_ctx, clean_slug), repo_root))
    print(f"-> Plan approved ahead for '{clean_slug}' (via: {via}); kept in {plan_rel}. "
          f"The next 'along start {clean_slug}' runs it without asking again.")
    return 0


def handle_status_command(repo_root: str, args: List[str]):
    if args and args[0] in ("-h", "--help", "help"):
        print("Usage: along status    Show repository root, active issues and Along state")
        return 0
    print("=== Along Repository Status ===")
    print(f"Repo Root: {repo_root}")
    along_dir = os.path.join(repo_root, ".along")
    if not os.path.exists(along_dir):
        print("[Notice] .along/ directory not found in repository.")
        return 0

    # Active issues
    issues_dir = os.path.join(along_dir, "ISSUES")
    active_issues = []
    if os.path.exists(issues_dir):
        for f in os.listdir(issues_dir):
            if f.endswith(".md") and os.path.isfile(os.path.join(issues_dir, f)):
                active_issues.append(f)
    print(f"\nActive Issues ({len(active_issues)}):")
    for iss in active_issues:
        print(f"  - {iss}")

    # Declared test policy
    from alongkit import verify
    print(f"\nVerify: {verify.load_policy(repo_root).describe()}")

    # Latest session
    sessions_dir = os.path.join(along_dir, "SESSIONS")
    latest_session = None
    if os.path.exists(sessions_dir):
        all_sessions = []
        for root, _, files in os.walk(sessions_dir):
            for f in files:
                if f.endswith(".md"):
                    all_sessions.append(os.path.join(root, f))
        if all_sessions:
            all_sessions.sort()
            latest_session = all_sessions[-1]

    if latest_session:
        print(f"\nLatest Session: {os.path.basename(latest_session)}")
        session_text = textio.read_text(latest_session, strict=False)
        lines = [l.strip() for l in session_text.splitlines() if l.strip().startswith("summary:")]
        if lines:
            print(f"  {lines[0]}")
    else:
        print("\nLatest Session: None recorded yet")

    # In-flight blackboards
    session_bb_dir = os.path.join(along_dir, ".session")
    if os.path.exists(session_bb_dir):
        bbs = [d for d in os.listdir(session_bb_dir)
               if os.path.isdir(os.path.join(session_bb_dir, d))
               and not d.startswith(".") and d not in session.RESERVED_SESSION_DIRS]
        if bbs:
            print(f"\nActive Blackboards ({len(bbs)}): {', '.join(bbs)}")
    print("\n===============================")
    return 0


def handle_history_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along history <append|changelog> [options]")
        print("  append <slug> [summary...] [--type <type>] [--agent <name>]  Append or update a typed entry in .along/HISTORY.md")
        print("  changelog [--check]  Regenerate the ALONG-HISTORY block in CHANGELOG.md from typed HISTORY lines (--check: exit 1 if stale, write nothing)")
        return 0

    subcmd = args[0].lower()
    if subcmd == "append":
        parser = argparse.ArgumentParser(prog="along history append", allow_abbrev=False)
        parser.add_argument("slug")
        parser.add_argument("summary", nargs="*")
        parser.add_argument("--type", dest="type", default=None, choices=history.HISTORY_TYPES)
        parser.add_argument("--agent", default=None)
        parsed = parser.parse_intermixed_args(args[1:])
        slug = require_entity_name(
            parsed.slug.lower(),
            "along history append <slug> [summary...] [--type <type>] [--agent <name>]",
        )
        summary = " ".join(parsed.summary).strip() or None
        res = lifecycle.append_history_entry(
            repo_root,
            slug,
            summary=summary,
            agent=parsed.agent,
            entry_type=parsed.type,
        )
        return res if isinstance(res, int) else 0
    elif subcmd == "changelog":
        parser = argparse.ArgumentParser(prog="along history changelog", allow_abbrev=False)
        parser.add_argument("--check", action="store_true")
        parsed = parser.parse_args(args[1:])
        return history.write_changelog(repo_root, check=parsed.check)
    else:
        raise CommandError(f"Unknown history subcommand '{subcmd}'. Run 'along history --help'.", exit_code=1)
