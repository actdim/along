#!/usr/bin/env python3
"""
alongkit.commands.issue - Modular CLI command router for along issue.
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
import re
import sys
from typing import Any, Dict, List

from alongkit import decisions, entities, frontmatter, gates, lifecycle, repo, session, textio, transaction
from alongkit.exceptions import CommandError, ValidationError
from alongkit.version import CURRENT_PROTOCOL_VERSION
from .common import check_unknown_args, require_entity_name

_ISSUE_DONE_USAGE = ("Usage: along issue done <slug> --status superseded|duplicate|cancelled "
                     "[--superseded-by <key>] [--duplicate-of <key>] [--force-reason \"...\"]")

RECENT_DONE_LIMIT = entities.RECENT_DONE_LIMIT
BACKLOG_BOARD_LIMIT = entities.BACKLOG_BOARD_LIMIT


def _report_rewritten(repo_root: str, paths: List[str]):
    if not paths:
        print("-> No inbound references to rewrite.")
        return
    print(f"-> Rewrote inbound references in {len(paths)} file(s):")
    for path in paths:
        print(f"   - {repo.normalize_posix(repo.safe_relpath(path, repo_root))}")


def _issue_create(repo_root: str, args: List[str], issues_dir: str, today: str):
    if len(args) < 3:
        raise CommandError("Usage: along_exec.py issue create <type> <slug> --title \"Title\" [--priority high|medium|low] [--tags \"tag1,tag2\"] [--agent <name>] [--milestone <name>]", exit_code=1)
    itype = args[1].lower()
    if itype not in entities.ISSUE_TYPES:
        raise CommandError(f"Invalid issue type '{itype}'. Allowed types: {', '.join(entities.ISSUE_TYPES)}", exit_code=1)

    require_entity_name(args[2].lower(), "along issue create <type> <slug> --title \"Title\"")

    parser = argparse.ArgumentParser(prog="along issue create", allow_abbrev=False)
    parser.add_argument("type")
    parser.add_argument("slug")
    parser.add_argument("--title", "-t", default=None)
    parser.add_argument("--priority", "-p", default="medium")
    parser.add_argument("--tags", default=None)
    parser.add_argument("--agent", "-a", default=None)
    parser.add_argument("--milestone", "-m", default=None)
    parser.add_argument("--no-milestone", action="store_true")
    parser.add_argument("--draft", action="store_true", help="Create as untracked draft in .along/.drafts/")
    parser.add_argument("--verify-tests", default=None)
    parser.add_argument("--verify-scope", default=None)
    parser.add_argument("--verify-reason", default=None)
    parser.add_argument("--verify-tracked-by", default=None)
    parser.add_argument("--verify-checks", default=None)
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue create")

    islug = parsed.slug.lower()
    if not entities.is_valid_slug(islug):
        raise CommandError(f"Invalid issue slug '{islug}'. Slug must be 2-5 lowercase kebab-case words (e.g. my-feature-name).", exit_code=1)

    verify_block = None
    if any(v is not None for v in (parsed.verify_tests, parsed.verify_scope, parsed.verify_reason, parsed.verify_tracked_by, parsed.verify_checks)):
        from alongkit import verify as verify_mod
        verify_block = {
            "tests": (parsed.verify_tests or "required").strip().lower(),
            "scope": (parsed.verify_scope or "").strip(),
            "reason": (parsed.verify_reason or "").strip(),
            "tracked_by": (parsed.verify_tracked_by or "").strip(),
            "checks": [c.strip().lower() for c in parsed.verify_checks.split(",") if c.strip()] if parsed.verify_checks else [],
        }
        policy = verify_mod.policy_from_block(verify_block, source="issue", issue=islug)
        problems = verify_mod.policy_problems(repo_root, policy, issue_type=itype)
        if problems:
            raise CommandError(
                f"Invalid verify block for issue '{islug}':\n" + "\n".join(f"  - {p}" for p in problems),
                exit_code=2,
            )

    existing_issue = entities.find_issue_by_slug(repo_root, islug)
    if existing_issue:
        rel_existing = repo.safe_relpath(existing_issue["file_path"], repo_root)
        raise CommandError(f"An issue with slug '{islug}' already exists: {rel_existing}", exit_code=1)

    from alongkit import drafts
    existing_draft = drafts.find_draft(repo_root, islug)
    if existing_draft:
        rel_draft = repo.safe_relpath(existing_draft, repo_root)
        raise CommandError(f"A draft with slug '{islug}' already exists: {rel_draft}", exit_code=1)

    title = parsed.title or islug.replace("-", " ").capitalize()
    priority = parsed.priority.lower()
    if priority not in entities.PRIORITIES:
        raise CommandError(f"Invalid priority '{priority}'. Allowed priorities: {', '.join(entities.PRIORITIES)}", exit_code=1)

    tags = [t.strip() for t in parsed.tags.split(",") if t.strip()] if parsed.tags else []
    agent = entities.detect_agent(parsed.agent)

    milestone = None
    if parsed.no_milestone:
        milestone = None
    elif parsed.milestone:
        if parsed.milestone.lower() in ("none", "null", "~", ""):
            milestone = None
        else:
            clean_m = parsed.milestone[:-3] if parsed.milestone.endswith(".md") else parsed.milestone
            m_path = os.path.join(repo_root, ".along", "MILESTONES", f"{clean_m}.md")
            if not os.path.exists(m_path):
                raise CommandError(f"Milestone '{parsed.milestone}' does not exist in .along/MILESTONES/.", exit_code=1)
            milestone = clean_m
    else:
        milestone = entities.resolve_in_progress_milestone(repo_root)

    inferred = entities.infer_issue_type(f"{islug} {title}")
    if itype == "feat" and inferred in ("bug", "debt"):
        print(f"-> [Notice] Title/slug matches {inferred} keywords. Consider using type '{inferred}' instead of 'feat'.")

    milestone_line = f"milestone: {milestone}\n" if milestone else ""
    target_dir = drafts.drafts_dir(repo_root) if parsed.draft else issues_dir
    target_file = os.path.join(target_dir, f"{itype}--{islug}.md")
    tags_str = f"[{', '.join(tags)}]" if tags else "[]"
    if itype == "spike":
        # A spike concludes with what was learned; `## Outcome` is filled before it is wrapped.
        body = ("Describe the spike: the question, the hypothesis and the timebox.\n\n"
                "## Acceptance Criteria\n- [ ] Task requirement 1\n- [ ] Outcome recorded\n\n"
                "## Outcome\n")
    else:
        body = ("Describe the problem, goals, and background context here.\n\n"
                "## Requirements\n- REQ-1: [Subject] MUST [one verifiable action] [object] [condition].\n\n"
                "## Acceptance Criteria\n- [ ] Task requirement 1\n- [ ] Automated tests passing\n")
    content = f"""---
protocol: along
protocol_version: "{CURRENT_PROTOCOL_VERSION}"
slug: {islug}
type: {itype}
status: open
priority: {priority}
created: {today}
updated: {today}
agent: {agent}
tags: {tags_str}
{milestone_line}blocked_by: []
related: []
---

# {title}

{body}"""
    textio.write_text(target_file, content, newline="\n", atomic=True)
    if verify_block:
        if parsed.draft:
            fcontent = textio.read_text(target_file)
            from alongkit import frontmatter
            textio.write_text(target_file, frontmatter.update(fcontent, {"verify": verify_block}, path=target_file), newline="\n", atomic=True)
        else:
            entities.update_issue_frontmatter(repo_root, islug, {"verify": verify_block})
    if parsed.draft:
        print(f"-> Created draft: {target_file}")
        return 0

    print(f"-> Created issue: {target_file}")

    if milestone:
        try:
            entities.sync_milestones(repo_root, milestone)
            print(f"-> Synchronized milestone {milestone}.")
        except ValueError:
            pass

    issues_board = os.path.join(repo_root, ".along", "ISSUES.md")
    if os.path.exists(issues_board):
        entities.sync_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT)
        print("-> Updated .along/ISSUES.md")
    return 0


def _issue_done(repo_root: str, args: List[str], issues_dir: str, done_dir: str, today: str):
    if len(args) < 2:
        raise CommandError(_ISSUE_DONE_USAGE, exit_code=1)
    require_entity_name(args[1].lower(), "along issue done|cancel <slug> --status superseded|duplicate|cancelled")

    parser = argparse.ArgumentParser(prog="along issue done", allow_abbrev=False)
    parser.add_argument("slug")
    parser.add_argument("--status", "-s", default=None)
    parser.add_argument("--superseded-by", default=None)
    parser.add_argument("--duplicate-of", default=None)
    parser.add_argument("--force-reason", default=None)
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue done")

    islug = parsed.slug.lower()
    if not parsed.status:
        raise CommandError("along issue done needs an explicit --status (superseded, duplicate or cancelled).\n"
                           + _ISSUE_DONE_USAGE + "\n  Delivered work closes as done with: "
                           + decisions.wrap_command(entities.parse_key(islug)[1]), exit_code=1)
    target_status = parsed.status.lower()
    superseded_by = parsed.superseded_by.strip() if parsed.superseded_by else None
    duplicate_of = parsed.duplicate_of.strip() if parsed.duplicate_of else None

    if target_status not in entities.CLOSED_ISSUE_STATUSES:
        raise CommandError(f"Invalid closing status '{target_status}'. Allowed statuses: {', '.join(entities.CLOSED_ISSUE_STATUSES)}", exit_code=1)
    # [debt--unify-lifecycle-decisions] done is a delivery: it closes only through along wrap,
    # which records the summary, the decisions answer and the commit, and checks the plan.
    if decisions.close_route(target_status) == decisions.ROUTE_WRAP:
        raise ValidationError(
            f"Closing '{islug}' as {target_status} is a delivery: use\n"
            f"  {decisions.wrap_command(entities.parse_key(islug)[1])}\n"
            "  Work done under another ticket closes with --status superseded --superseded-by <key> "
            "(or duplicate --duplicate-of <key>); dropped work with --status cancelled.",
            exit_code=2,
        )

    found_file = None
    for f in os.listdir(issues_dir):
        if f.endswith(f"--{islug}.md") and os.path.isfile(os.path.join(issues_dir, f)):
            found_file = os.path.join(issues_dir, f)
            break

    if not found_file:
        raise CommandError(f"Issue '{islug}' not found in {issues_dir}", exit_code=1)

    filename = os.path.basename(found_file)
    dest_file = os.path.join(done_dir, filename)
    content = textio.read_text(found_file)

    if not frontmatter.has_frontmatter(content):
        raise CommandError(
            f"{filename} has no parseable YAML front-matter. "
            "Refusing to close it silently: fix the entity header, then retry.",
            exit_code=1,
        )

    if content.startswith("\ufeff"):
        content = content.lstrip("\ufeff")
        print(
            f"-> [Notice] Normalized a UTF-8 BOM in {filename}. "
            "The protocol requires BOM-free UTF-8. To avoid producing one: PowerShell 7+ "
            "has -Encoding utf8NoBOM; Windows PowerShell 5.1 has no such value, so use "
            "[IO.File]::WriteAllText(path, text, (New-Object System.Text.UTF8Encoding($false)))."
        )

    completion = decisions.issue_completion(content, target_status)
    if not completion.ok:
        raise ValidationError(
            f"Cannot close issue '{islug}' as {target_status}:\n"
            + "\n".join(f"  - {r}" for r in completion.reasons)
            + f"\n  Update '{repo.safe_relpath(found_file, repo_root)}' first, "
            + "or cancel with '--status cancelled'.",
            exit_code=2,
        )

    updates = {"status": target_status, "updated": today, "completed": today}
    if superseded_by:
        updates["superseded_by"] = superseded_by
    if duplicate_of:
        updates["duplicate_of"] = duplicate_of

    content = frontmatter.update(
        content,
        updates,
        place_after={"completed": "status"},
    )

    block = frontmatter.split(content)
    if block:
        sibling_link_re = re.compile(
            r'(\[[^\]]+\]\()(?:\./)?(?<!\.\./)(' + entities.ISSUE_TYPE_ALTERNATION + r'--[a-z0-9-]+\.md\b)'
        )
        body_lines = block.body.splitlines(keepends=True)
        adjusted_body_lines = []
        in_fence = False
        for line in body_lines:
            stripped = line.strip()
            if stripped.startswith("```") or stripped.startswith("~~~"):
                in_fence = not in_fence
                adjusted_body_lines.append(line)
                continue
            if in_fence:
                adjusted_body_lines.append(line)
                continue
            adjusted_body_lines.append(sibling_link_re.sub(r'\1../\2', line))
        content = block.open_delim + block.raw + block.close_delim + "".join(adjusted_body_lines)

    _itype, bare_slug = entities.parse_key(filename[:-3])
    has_blackboard = session.load_state(repo_root, bare_slug) is not None
    if has_blackboard:
        unrecorded = session.unrecorded_files(repo_root, bare_slug)
        if unrecorded:
            details = "\n".join(f"  - {f}" for f in unrecorded)
            raise ValidationError(f"issue done failed: blackboard '{bare_slug}' contains unknown non-scaffold file(s):\n{details}", exit_code=2)
    # [feat--anti-silent-fallback-gate]: a denied tool call is redone or disclosed to the user;
    # --force-reason passes under the bypass rules (reason, the user's reply after the failure).
    # `superseded` claims the work is done elsewhere, so it is held like a delivery (as the CLI
    # reference documents); `done` itself closes only through wrap. cancelled / duplicate are not held.
    if has_blackboard and target_status in ("done", "superseded"):
        denial_reasons = session.denial_blockers(repo_root, bare_slug)
        if denial_reasons:
            from alongkit import bypass
            grant = decisions.bypass_for(repo_root, bypass.WRAP_CHECKS, parsed.force_reason, slug=bare_slug)
            if not grant:
                grant.failed()
                raise ValidationError(
                    f"Cannot close issue '{islug}' as {target_status}: gate denials are not settled:\n"
                    + "\n".join(f"  - {r}" for r in denial_reasons)
                    + "\n  See 'along gates denials', or pass --force-reason \"...\".",
                    exit_code=2,
                )
            if not grant.use():
                raise ValidationError("Bypass authorization refused.", exit_code=2)
    tx = transaction.FileTransaction(repo_root, label=f"issue-done-{bare_slug}")
    try:
        tx.protect(found_file)
        tx.protect(dest_file)
        textio.write_text(dest_file, content, newline="\n", atomic=True)
        os.remove(found_file)
        entities.move_issue_folder(found_file, dest_file, tx)
        print(f"-> Moved issue to done: {dest_file}")

        if has_blackboard:
            session.append_trace(repo_root, bare_slug, "archived by issue done")
        if has_blackboard or target_status == "done":
            log_path = lifecycle.write_session_record(
                repo_root, tx, bare_slug, today=today, completed=(target_status == "done"))
            print(f"-> Recorded in session log: {repo.safe_relpath(log_path, repo_root)}")

        issues_board = os.path.join(repo_root, ".along", "ISSUES.md")
        if os.path.exists(issues_board):
            tx.protect(issues_board)
            entities.sync_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT)
            print("-> Updated .along/ISSUES.md")
        tx.commit()
    except (OSError, ValueError, frontmatter.FrontmatterError) as exc:
        tx.rollback()
        raise CommandError(f"issue done failed: {exc}", exit_code=1)
    if has_blackboard and lifecycle.purge_archived(repo_root, bare_slug, complete=True):
        print(f"-> Purged session blackboard: .along/.session/{bare_slug}")
    return 0


def _issue_reopen(repo_root: str, args: List[str], issues_dir: str, done_dir: str, today: str):
    if len(args) < 2 or args[1].startswith("-"):
        raise CommandError("Usage: along issue reopen <slug>", exit_code=1)
    parser = argparse.ArgumentParser(prog="along issue reopen", allow_abbrev=False)
    parser.add_argument("slug")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue reopen")

    _itype, islug = entities.parse_key(parsed.slug.lower())
    if any(f.endswith(f"--{islug}.md") for f in os.listdir(issues_dir) if os.path.isfile(os.path.join(issues_dir, f))):
        raise CommandError(f"Issue '{islug}' is already open in {issues_dir}.", exit_code=1)
    found = next((os.path.join(done_dir, f) for f in sorted(os.listdir(done_dir))
                  if f.endswith(f"--{islug}.md")), None) if os.path.isdir(done_dir) else None
    if not found:
        raise CommandError(f"Issue '{islug}' not found in {done_dir}", exit_code=1)
    dest = os.path.join(issues_dir, os.path.basename(found))
    content = textio.read_text(found)
    if not frontmatter.has_frontmatter(content):
        raise CommandError(f"{os.path.basename(found)} has no parseable YAML front-matter.", exit_code=1)
    content = frontmatter.update(content, {"status": "open", "updated": today},
                                 remove=("completed", "superseded_by", "duplicate_of"))
    block = frontmatter.split(content)
    if block:
        back = re.compile(r'(\[[^\]]+\]\()\.\./(' + entities.ISSUE_TYPE_ALTERNATION + r'--[a-z0-9-]+\.md\b)')
        body, in_fence = [], False
        for line in block.body.splitlines(keepends=True):
            if line.strip().startswith(("```", "~~~")):
                in_fence = not in_fence
            body.append(line if in_fence else back.sub(r"\1\2", line))
        content = block.bom + block.open_delim + block.raw + block.close_delim + "".join(body)
    tx = transaction.FileTransaction(repo_root, label=f"issue-reopen-{islug}")
    try:
        tx.protect(found)
        tx.protect(dest)
        textio.write_text(dest, content, newline="\n", atomic=True)
        os.remove(found)
        entities.move_issue_folder(found, dest, tx)
        board = os.path.join(repo.state_dir(repo_root), "ISSUES.md")
        if os.path.exists(board):
            tx.protect(board)
            entities.sync_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT)
        tx.commit()
    except (OSError, ValueError, frontmatter.FrontmatterError) as exc:
        tx.rollback()
        raise CommandError(f"issue reopen failed: {exc}", exit_code=1)
    print(f"-> Reopened {repo.safe_relpath(dest, repo_root)} (status: open). Resume with 'along start {islug}'.")
    return 0


def _issue_sync(repo_root: str, args: List[str]):
    parser = argparse.ArgumentParser(prog="along issue sync", allow_abbrev=False)
    _parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue sync")

    entities.sync_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT)
    print(f"-> Recompiled .along/ISSUES.md projection (backlog capped to {BACKLOG_BOARD_LIMIT}, {RECENT_DONE_LIMIT} recent completed issues).")
    for key, parent, owner in entities.cross_context_parents(repo_root):
        print(f"   {key}: parent {parent} (found in {repo.safe_relpath(owner, repo_root) or owner})")
    if not gates.entity_integrity_gate(repo_root, "Issue Sync"):
        raise CommandError("Issue sync failed integrity gate check.", exit_code=1)
    return 0


def _issue_rename(repo_root: str, args: List[str]):
    if len(args) < 3:
        raise CommandError("Usage: along issue rename <old-key> <new-key>", exit_code=1)
    for name in args[1:3]:
        require_entity_name(name, "along issue rename <old-key> <new-key>")
    parser = argparse.ArgumentParser(prog="along issue rename", allow_abbrev=False)
    parser.add_argument("old_key")
    parser.add_argument("new_key")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue rename")

    try:
        result = entities.rename_issue(repo_root, parsed.old_key.lower(), parsed.new_key.lower())
    except ValueError as exc:
        raise CommandError(str(exc), exit_code=1)
    print(f"-> Renamed {result['old_key']} -> {result['new_key']}: "
          f"{repo.normalize_posix(repo.safe_relpath(result['file_path'], repo_root))}")
    _report_rewritten(repo_root, result["rewritten"])
    return 0


def _issue_supersede(repo_root: str, args: List[str]):
    if len(args) < 2 or args[1].startswith("-"):
        raise CommandError("Usage: along issue supersede <old-key> --by <new-key>[,<new-key>...]", exit_code=1)
    require_entity_name(args[1].lower(), "along issue supersede <old-key> --by <new-key>[,<new-key>...]")

    parser = argparse.ArgumentParser(prog="along issue supersede", allow_abbrev=False)
    parser.add_argument("old_key")
    parser.add_argument("--by", default=None)
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue supersede")

    if not parsed.by:
        raise CommandError("Usage: along issue supersede <old-key> --by <new-key>[,<new-key>...]", exit_code=1)

    try:
        by_keys = [k.strip() for k in parsed.by.lower().split(",") if k.strip()]
        result = entities.supersede_issue(repo_root, parsed.old_key.lower(), by_keys if len(by_keys) > 1 else parsed.by.lower())
    except ValueError as exc:
        raise CommandError(str(exc), exit_code=1)
    by_display = ", ".join(result["new_key"]) if isinstance(result["new_key"], list) else result["new_key"]
    print(f"-> Superseded {result['old_key']} by {by_display}: "
          f"{repo.normalize_posix(repo.safe_relpath(result['file_path'], repo_root))}")
    _report_rewritten(repo_root, result["rewritten"])
    return 0


def _issue_delete(repo_root: str, args: List[str]):
    if len(args) < 2:
        raise CommandError("Usage: along issue delete <slug>", exit_code=1)
    slug = require_entity_name(args[1].lower(), "along issue delete <slug>")
    parser = argparse.ArgumentParser(prog="along issue delete", allow_abbrev=False)
    parser.add_argument("slug")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue delete")

    try:
        result = entities.delete_issue(repo_root, parsed.slug.lower())
    except ValueError as exc:
        raise CommandError(str(exc), exit_code=1)
    print(f"-> Deleted {result['key']}: {repo.normalize_posix(repo.safe_relpath(result['file_path'], repo_root))}")
    _report_rewritten(repo_root, result["rewritten"])
    return 0


def _issue_list(repo_root: str, issues_dir: str, args: List[str]):
    parser = argparse.ArgumentParser(prog="along issue list", allow_abbrev=False)
    parser.add_argument("--compact", "-c", action="store_true")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue list")

    if parsed.compact:
        issues = sorted(entities.scan_issues(repo_root), key=lambda x: (x.get("status") != "in-progress", x["slug"]))
        print(f"=== Active Backlog Digest ({len(issues)} open/in-progress issues) ===")
        for iss in issues:
            key = entities.canonical_key(iss["type"], iss["slug"])
            status = iss.get("status", "open")
            prio = iss.get("priority", "medium")
            title = (iss.get("frontmatter") or {}).get("title") or iss["slug"].replace("-", " ").capitalize()
            print(f"- {key} [{status}|{prio}] {title}")
        return 0
    print(f"-> Active issues in {issues_dir}:")
    count = 0
    for f in os.listdir(issues_dir):
        if f.endswith(".md") and os.path.isfile(os.path.join(issues_dir, f)):
            print(f"   - {f}")
            count += 1
    print(f"Total active issues: {count}")
    return 0


def _issue_update(repo_root: str, args: List[str], today: str):
    if len(args) < 2:
        raise CommandError("Usage: along issue update <slug> [--milestone <name>] [--priority <high|medium|low>] [--status <status>] [--tags <t1,t2>] [--title <title>]", exit_code=1)
    require_entity_name(args[1].lower(), "along issue update <slug> [--milestone <name>] [--priority <high|medium|low>] [--status <status>] [--tags <t1,t2>] [--title <title>]")

    parser = argparse.ArgumentParser(prog="along issue update", allow_abbrev=False)
    parser.add_argument("slug")
    parser.add_argument("--milestone", "-m", default=None)
    parser.add_argument("--priority", "-p", default=None)
    parser.add_argument("--status", "-s", default=None)
    parser.add_argument("--tags", default=None)
    parser.add_argument("--title", "-t", default=None)
    parser.add_argument("--verify-tests", default=None)
    parser.add_argument("--verify-scope", default=None)
    parser.add_argument("--verify-reason", default=None)
    parser.add_argument("--verify-tracked-by", default=None)
    parser.add_argument("--verify-checks", default=None)
    parser.add_argument("--verify-clear", action="store_true")
    parser.add_argument("--read-root", action="append", default=[])
    parser.add_argument("--allow-root", action="append", default=[])
    parser.add_argument("--write-scope", action="append", default=[])
    parser.add_argument("--clear-read-roots", action="store_true")
    parser.add_argument("--clear-write-scope", action="store_true")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue update")

    raw_slug = parsed.slug.lower()
    issue = entities.find_issue_by_slug(repo_root, raw_slug)
    if not issue:
        raise CommandError(f"Issue '{raw_slug}' not found in .along/ISSUES/.", exit_code=1)

    updates: Dict[str, Any] = {"updated": today}
    milestone_updated = False
    target_milestone_slug = None

    if parsed.milestone is not None:
        val = parsed.milestone
        if val in ("~", "none", "null", ""):
            updates["milestone"] = None
        else:
            m_resolved = entities.resolve_milestone_by_query(repo_root, val)
            if not m_resolved:
                raise CommandError(f"Milestone '{val}' not found or ambiguous in .along/MILESTONES/.", exit_code=1)
            updates["milestone"] = m_resolved["slug"]
            target_milestone_slug = m_resolved["slug"]
        milestone_updated = True

    if parsed.priority is not None:
        pval = parsed.priority.lower()
        if pval not in entities.PRIORITIES:
            raise CommandError(f"Invalid priority '{pval}'. Allowed: {', '.join(entities.PRIORITIES)}", exit_code=1)
        updates["priority"] = pval

    if parsed.status is not None:
        sval = parsed.status.lower()
        if sval not in entities.ISSUE_STATUSES:
            raise CommandError(f"Invalid status '{sval}'. Allowed: {', '.join(entities.ISSUE_STATUSES)}", exit_code=1)
        updates["status"] = sval

    if parsed.tags is not None:
        updates["tags"] = [t.strip() for t in parsed.tags.split(",") if t.strip()]

    if parsed.title is not None:
        updates["title"] = parsed.title

    if parsed.verify_clear:
        updates["verify"] = None
    elif any(v is not None for v in (parsed.verify_tests, parsed.verify_scope, parsed.verify_reason, parsed.verify_tracked_by, parsed.verify_checks)):
        from alongkit import verify as verify_mod
        current_verify = dict(issue["frontmatter"].get("verify") or {}) if isinstance(issue["frontmatter"].get("verify"), dict) else {}
        if parsed.verify_tests is not None:
            current_verify["tests"] = parsed.verify_tests.strip().lower()
        if parsed.verify_scope is not None:
            current_verify["scope"] = parsed.verify_scope.strip()
        if parsed.verify_reason is not None:
            current_verify["reason"] = parsed.verify_reason.strip()
        if parsed.verify_tracked_by is not None:
            current_verify["tracked_by"] = parsed.verify_tracked_by.strip()
        if parsed.verify_checks is not None:
            current_verify["checks"] = [c.strip().lower() for c in parsed.verify_checks.split(",") if c.strip()]
        policy = verify_mod.policy_from_block(current_verify, source="issue", issue=issue["slug"])
        itype = issue.get("type") or (issue.get("frontmatter") or {}).get("type")
        problems = verify_mod.policy_problems(repo_root, policy, issue_type=itype)
        if problems:
            raise CommandError(
                f"Invalid verify block for issue '{issue['slug']}':\n" + "\n".join(f"  - {p}" for p in problems),
                exit_code=2,
            )
        updates["verify"] = current_verify

    fm_existing = issue.get("frontmatter") or {}
    if parsed.clear_read_roots:
        updates["read_roots"] = None
        if "allowed_roots" in fm_existing:
            updates["allowed_roots"] = None
    else:
        add_read_roots = [p for p in (parsed.read_root + parsed.allow_root) if p and str(p).strip()]
        if add_read_roots:
            cur_rr = fm_existing.get("read_roots") or []
            cur_rr = [cur_rr] if isinstance(cur_rr, str) else [str(p) for p in cur_rr]
            updates["read_roots"] = cur_rr + [p for p in add_read_roots if p not in cur_rr]

    if parsed.clear_write_scope:
        updates["write_scope"] = None
    else:
        add_write_scope = [p for p in parsed.write_scope if p and str(p).strip()]
        if add_write_scope:
            cur_ws = fm_existing.get("write_scope") or []
            cur_ws = [cur_ws] if isinstance(cur_ws, str) else [str(p) for p in cur_ws]
            updates["write_scope"] = cur_ws + [p for p in add_write_scope if p not in cur_ws]

    fpath, new_fm = entities.update_issue_frontmatter(repo_root, issue["slug"], updates)
    rel_path = repo.normalize_posix(repo.safe_relpath(fpath, repo_root))
    print(f"-> Updated issue {issue['slug']}: {rel_path}")
    for k, v in updates.items():
        if k != "updated":
            print(f"   {k}: {v}")

    if milestone_updated:
        old_m = issue["frontmatter"].get("milestone")
        if old_m and old_m != target_milestone_slug:
            try:
                entities.sync_milestones(repo_root, old_m)
            except ValueError:
                pass
        if target_milestone_slug:
            try:
                entities.sync_milestones(repo_root, target_milestone_slug)
            except ValueError:
                pass
        print("-> Synchronized affected milestone(s).")

    entities.sync_issues_board(repo_root, recent_done_limit=RECENT_DONE_LIMIT)
    return 0


def _issue_show(repo_root: str, args: List[str]):
    if len(args) < 2:
        raise CommandError("Usage: along issue show <slug> [--json]", exit_code=1)
    parser = argparse.ArgumentParser(prog="along issue show", allow_abbrev=False)
    parser.add_argument("slug")
    parser.add_argument("--json", action="store_true")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue show")

    raw_slug = parsed.slug.lower()
    summary = entities.get_issue_summary(repo_root, raw_slug)
    if not summary:
        raise CommandError(f"Issue '{raw_slug}' not found in .along/ISSUES/.", exit_code=1)

    if parsed.json:
        print(json.dumps(summary, indent=2))
    else:
        print(f"=== Issue: {summary['slug']} ({summary['type']}) ===")
        print(f"Title:     {summary['title']}")
        print(f"Status:    {summary['status']}")
        print(f"Priority:  {summary['priority']}")
        print(f"Milestone: {summary.get('milestone') or 'none'}")
        print(f"Agent:     {summary.get('agent') or 'unknown'}")
        print(f"Tags:      {', '.join(summary.get('tags') or [])}")
        requires = summary.get("requires")
        if requires:
            if isinstance(requires, dict):
                req_parts = []
                for d in requires.get("decisions", []) or []:
                    req_parts.append(f"ADR:{d}")
                for doc in requires.get("docs", []) or []:
                    req_parts.append(f"docs:{doc}")
                print(f"Requires:  {', '.join(req_parts)}")
            else:
                print(f"Requires:  {requires}")
        if summary.get("verify_effective"):
            print(f"Verify:    {summary['verify_effective']}")
        print(f"Path:      {summary['file_path']}")
        if summary.get("body"):
            print("\n--- Summary / Body ---")
            lines = summary["body"].splitlines()
            preview = lines[:25]
            print("\n".join(preview))
            if len(lines) > 25:
                print(f"... ({len(lines) - 25} more lines)")
    return 0


def _issue_lint(repo_root: str, args: List[str]):
    parser = argparse.ArgumentParser(prog="along issue lint", allow_abbrev=False)
    parser.add_argument("--strict", action="store_true")
    parsed, extra = parser.parse_known_args(args[1:])
    check_unknown_args(extra, "along issue lint")

    strict = parsed.strict
    report = entities.lint_issues(repo_root, strict=strict)
    print(f"=== Along Issue Structural Section Lint ({report['scanned']} issues scanned) ===")
    if report["clean"]:
        print("[OK] All active issues satisfy structural section contracts (Problem, Requirements/Architecture, Acceptance Criteria).")
        return 0
    print(f"[WARN] Found {len(report['findings'])} issue(s) with missing mandatory sections:")
    for item in report["findings"]:
        print(f"  - {item['path']}: missing {', '.join(item['missing'])}")
    return 1 if strict else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="along issue",
        description="Issue lifecycle management.",
        allow_abbrev=False,
    )
    sub = parser.add_subparsers(dest="subcmd")

    p_create = sub.add_parser("create", help="Create a new issue")
    p_create.add_argument("type", choices=list(entities.ISSUE_TYPES), help="Issue type")
    p_create.add_argument("slug", help="Issue slug (kebab-case)")
    p_create.add_argument("--title", "-t", default=None, help="Issue title")
    p_create.add_argument("--priority", "-p", default="medium", choices=list(entities.PRIORITIES), help="Issue priority")
    p_create.add_argument("--tags", default=None, help="Comma-separated tags")
    p_create.add_argument("--agent", "-a", default=None, help="Assigned agent")
    p_create.add_argument("--milestone", "-m", default=None, help="Assigned milestone")
    p_create.add_argument("--no-milestone", action="store_true", help="Explicitly assign no milestone")
    p_create.add_argument("--draft", action="store_true", help="Create as untracked draft in .along/.drafts/")

    p_promote = sub.add_parser("promote", help="Promote a draft into an active issue")
    p_promote.add_argument("slug", help="Draft slug to promote")

    for name in ("done", "close"):
        p_done = sub.add_parser(name, help="Close an issue")
        p_done.add_argument("slug", help="Issue slug")
        p_done.add_argument("--status", "-s", default="done", choices=list(entities.CLOSED_ISSUE_STATUSES))
        p_done.add_argument("--superseded-by", default=None)
        p_done.add_argument("--duplicate-of", default=None)

    p_cancel = sub.add_parser("cancel", help="Cancel an issue")
    p_cancel.add_argument("slug", help="Issue slug")
    p_cancel.add_argument("--superseded-by", default=None)
    p_cancel.add_argument("--duplicate-of", default=None)

    p_del = sub.add_parser("delete", help="Delete an issue created by mistake")
    p_del.add_argument("slug", help="Issue slug")

    p_reopen = sub.add_parser("reopen", help="Reopen a closed issue")
    p_reopen.add_argument("slug", help="Issue slug")

    sub.add_parser("sync", help="Recompile .along/ISSUES.md projection board")

    for name in ("list", "export"):
        p_list = sub.add_parser(name, help="List active issues")
        p_list.add_argument("--compact", "-c", action="store_true", help="Compact digest")

    for name in ("update", "edit"):
        p_up = sub.add_parser(name, help="Update an issue")
        p_up.add_argument("slug", help="Issue slug")
        p_up.add_argument("--milestone", "-m", default=None)
        p_up.add_argument("--priority", "-p", default=None)
        p_up.add_argument("--status", "-s", default=None)
        p_up.add_argument("--tags", default=None)
        p_up.add_argument("--title", "-t", default=None)

    for name in ("show", "get"):
        p_sh = sub.add_parser(name, help="Show issue details")
        p_sh.add_argument("slug", help="Issue slug")
        p_sh.add_argument("--json", action="store_true", help="Format as JSON")

    p_find = sub.add_parser("find", help="Search repository root and all nested subprojects for an issue")
    p_find.add_argument("query", help="Issue slug or canonical key")
    p_find.add_argument("--json", action="store_true", help="Format as JSON")

    p_lint = sub.add_parser("lint", help="Audit issue section contracts")
    p_lint.add_argument("--strict", action="store_true")

    p_ren = sub.add_parser("rename", help="Rename an issue key")
    p_ren.add_argument("old_key", help="Old canonical key")
    p_ren.add_argument("new_key", help="New canonical key")

    p_sup = sub.add_parser("supersede", help="Supersede an issue key")
    p_sup.add_argument("old_key", help="Old canonical key")
    p_sup.add_argument("--by", required=True, help="New canonical key(s)")

    return parser


def _issue_promote(repo_root: str, args: List[str]):
    if len(args) < 2:
        raise ValidationError("Usage: along issue promote <slug>")
    slug = args[1].lower()
    from alongkit import drafts
    target_path = drafts.promote(repo_root, slug)
    rel_path = repo.safe_relpath(target_path, repo_root)
    print(f"-> Promoted draft to {rel_path}")
    return 0


def _issue_find(repo_root: str, args: List[str]) -> int:
    if len(args) < 2 or args[1] in ("-h", "--help", "help") or args[1].startswith("-"):
        print("Usage: along issue find <slug_or_key> [--json]")
        print("  Search repository root and all nested subproject contexts for an issue.")
        return 0

    query = args[1].strip()
    is_json = "--json" in args

    clean_type, clean_slug = entities.parse_key(query)
    target_slug = clean_slug if clean_slug else query
    target_type = clean_type

    contexts = repo.find_agent_contexts(repo_root)
    matches: List[Dict[str, Any]] = []

    for ctx in contexts:
        rel_ctx = repo.canonical_relpath(ctx, repo_root) or "."
        for iss in entities.scan_issues(ctx, include_done=True):
            itype = iss["type"]
            islug = iss["slug"]
            ckey = entities.canonical_key(itype, islug)

            matched = False
            if query.lower() in (ckey.lower(), islug.lower()):
                matched = True
            elif target_slug.lower() == islug.lower():
                if not target_type or target_type.lower() == itype.lower():
                    matched = True

            if matched:
                fm = iss.get("frontmatter") or {}
                plan_st = str(fm.get("plan_status") or "none").strip()
                title = str(fm.get("title") or iss.get("title") or "").strip()
                if not title and iss.get("file_path"):
                    try:
                        raw_issue = textio.read_text(iss["file_path"], strict=False)
                        _, body_text, _ = frontmatter.try_parse(raw_issue)
                        for b_line in (body_text or raw_issue).splitlines():
                            s_line = b_line.strip()
                            if s_line.startswith("# "):
                                title = s_line[2:].strip()
                                break
                    except OSError:
                        pass
                matches.append({
                    "context": rel_ctx,
                    "key": ckey,
                    "type": itype,
                    "slug": islug,
                    "title": title,
                    "status": iss.get("status") or "open",
                    "plan_status": plan_st,
                    "file_path": repo.canonical_relpath(iss["file_path"], repo_root),
                    "done": bool(iss.get("done")),
                })

    if is_json:
        print(json.dumps(matches, indent=2))
        return 0

    if not matches:
        print(f"No issue matching '{query}' found across {len(contexts)} context(s).")
        return 1

    print(f"Found {len(matches)} match(es) for '{query}':\n")
    for m in matches:
        ctx_display = "root" if m["context"] == "." else m["context"]
        start_cmd = f"along start {m['slug']}" if m["context"] == "." else f"(cd {m['context']} && along start {m['slug']})"
        done_tag = " [closed]" if m["done"] else ""
        print(f"  Key:         {m['key']}{done_tag}")
        print(f"  Title:       {m['title']}")
        print(f"  Subproject:  {ctx_display}")
        print(f"  Status:      {m['status']}")
        print(f"  Plan Status: {m['plan_status']}")
        print(f"  File:        {m['file_path']}")
        print(f"  To start:    {start_cmd}")
        print()
    return 0


def handle_issue_command(repo_root: str, args: List[str]):
    if not args or args[0] in ("-h", "--help", "help"):
        print("Usage: along_exec.py issue [create|update|done|cancel|delete|reopen|sync|list|show|find|rename|supersede|lint|promote] [args...]")
        print("  create <type> <slug> --title \"Title\" [--draft] [--priority high|medium|low] [--tags \"t1,t2\"] [--agent <name>] [--milestone <name>|--no-milestone] [--verify-tests <mode>] [--verify-scope <name>] [--verify-reason \"...\"] [--verify-tracked-by <key>] [--verify-checks <a,b>]")
        print("  promote <slug>            Promote a draft from .along/.drafts/ to .along/ISSUES/")
        print("  update <slug> [--milestone <name>] [--priority <high|medium|low>] [--status <status>] [--tags <t1,t2>] [--title <title>] [--verify-tests <mode>] [--verify-scope <name>] [--verify-reason \"...\"] [--verify-tracked-by <key>] [--verify-checks <a,b>] [--verify-clear]")
        print("  done   <slug> [--status done|superseded|cancelled|duplicate] [--superseded-by <key>] [--duplicate-of <key>]")
        print("                            [--force-reason \"...\"]  (past unsettled gate denials, after the user's reply)")
        print("  cancel <slug>             Close as cancelled (moved to done/)")
        print("  delete <slug>             Remove an issue created by mistake (refused once sessions, commits")
        print("                            or parent/superseded_by/duplicate_of references name it)")
        print("  reopen <slug>")
        print("  sync                      Recompile the .along/ISSUES.md board")
        print("  list   [--compact]        List active issues (or compact backlog digest)")
        print("  show   <slug> [--json]")
        print("  find   <slug_or_key> [--json]    Search root and all nested subprojects for an issue")
        print("  lint   [--strict]         Audit active issues against mandatory section contracts")
        print("  rename <old-key> <new-key>")
        print("  supersede <old-key> --by <new-key>")
        return 0

    subcmd = args[0].lower()
    issues_dir = os.path.join(repo_root, ".along", "ISSUES")
    done_dir = os.path.join(issues_dir, "done")
    os.makedirs(issues_dir, exist_ok=True)
    os.makedirs(done_dir, exist_ok=True)
    today = datetime.now().strftime("%Y-%m-%d")

    dispatch = {
        "create": lambda: _issue_create(repo_root, args, issues_dir, today),
        "done": lambda: _issue_done(repo_root, args, issues_dir, done_dir, today),
        "close": lambda: _issue_done(repo_root, args, issues_dir, done_dir, today),
        "cancel": lambda: _issue_done(repo_root, args[:2] + ["--status", "cancelled"] + args[2:],
                                      issues_dir, done_dir, today),
        "delete": lambda: _issue_delete(repo_root, args),
        "reopen": lambda: _issue_reopen(repo_root, args, issues_dir, done_dir, today),
        "sync": lambda: _issue_sync(repo_root, args),
        "list": lambda: _issue_list(repo_root, issues_dir, args),
        "export": lambda: _issue_list(repo_root, issues_dir, args),
        "lint": lambda: _issue_lint(repo_root, args),
        "update": lambda: _issue_update(repo_root, args, today),
        "edit": lambda: _issue_update(repo_root, args, today),
        "show": lambda: _issue_show(repo_root, args),
        "get": lambda: _issue_show(repo_root, args),
        "find": lambda: _issue_find(repo_root, args),
        "rename": lambda: _issue_rename(repo_root, args),
        "supersede": lambda: _issue_supersede(repo_root, args),
        "promote": lambda: _issue_promote(repo_root, args),
    }

    handler = dispatch.get(subcmd)
    if not handler:
        raise CommandError(f"Unknown issue subcommand '{subcmd}'. Run 'along issue --help'.", exit_code=1)
    return handler() or 0
