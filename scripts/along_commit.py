#!/usr/bin/env python3
"""
along_commit.py - Smart, ASCII-safe, and issue-linked Conventional Committer for Along.

Features:
- Checks for banned typography before committing (NBSP, ZWSP, curly quotes, etc.)
- Auto-extracts active issue from .along/ISSUES.md and appends issue reference
- Enforces or formats Conventional Commits (feat, fix, docs, refactor, test, chore)
- Supports optional --push flag

The typography gate reports and aborts; it does not rewrite the working tree on its
own. It used to: every commit triggered a repository-wide read-modify-write with a
lossy read, so a single non-UTF8 file lost its undecodable bytes and the same command
then staged and committed the damage. Passing --fix-typography opts back into the
rewrite, explicitly and per invocation. See
`[bug--typography-sanitizer-destroys-non-utf8-files]`.
"""

import argparse
import json
import os
import re
import sys
from typing import Dict, NoReturn, Optional

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from alongkit import bootstrap
bootstrap.ensure_deps()


from alongkit import attribution, bypass, decisions, enginefit, entities, gates, gitgates, proc, repo, session, textio, verify


# Both gates live in alongkit.gates, shared with the release engine, which used to
# carry its own copies that discarded the sanitizer's output.
typography_gate = gates.typography_gate


def get_active_issue(repo_root, explicit_slug=None, strict=False):
    """Resolve the active issue from SSOT entity files (.along/ISSUES/*.md)."""
    issue, _ = entities.resolve_active_issue(
        repo_root, explicit_slug=explicit_slug, strict=strict
    )
    return issue


_INDEX_SNAPSHOT: Optional[str] = None


def _restore_index(repo_root: str) -> None:
    """Restore the git index from `_INDEX_SNAPSHOT` when one was captured."""
    global _INDEX_SNAPSHOT
    tree = _INDEX_SNAPSHOT
    if not tree:
        return
    _INDEX_SNAPSHOT = None
    res = proc.git(["read-tree", tree], cwd=repo_root)
    if not res.ok:
        print(
            f"[Warning] Could not restore the index; restore it with: git read-tree {tree}",
            file=sys.stderr,
        )


def _exit_restoring(repo_root: str, code: int) -> NoReturn:
    sys.stdout.flush()
    _restore_index(repo_root)
    sys.exit(code)


def _paths_to_add(repo_root: str, paths) -> list:
    """The named paths `git add -A` must stage: a path gone from disk whose deletion is already
    staged is left out (git has no pathspec match for it); every other path is passed, so a
    misspelled one still fails in git. [debt--commit-deletions-dead-escalation]"""
    out = []
    for p in paths:
        if not os.path.lexists(os.path.join(repo_root, p)):
            res = proc.git(["diff", "--cached", "--name-only", "--diff-filter=D", "--", p], cwd=repo_root)
            if res.ok and (res.stdout or "").strip():
                continue
        out.append(p)
    return out


def _staged_renames(repo_root: str) -> Dict[str, str]:
    """{new path: old path} of the renames staged against HEAD (`/`-separated)."""
    res = proc.git(["diff", "--cached", "--name-status", "-M", "-z"], cwd=repo_root)
    fields = (res.stdout or "").split("\0") if res.ok else []
    renames: Dict[str, str] = {}
    i = 0
    while i < len(fields):
        status = fields[i]
        if status.startswith(("R", "C")) and i + 2 < len(fields):
            renames[fields[i + 2].replace("\\", "/")] = fields[i + 1].replace("\\", "/")
            i += 3
        elif status:
            i += 2
        else:
            i += 1
    return renames


def _judge_ticket(text: str, ticket_path: str):
    """One completion rule with wrap and doctor [debt--unify-lifecycle-decisions]: an archived
    ticket is judged as done (its forced_close waiver included), an open one only for scaffold
    placeholders."""
    from alongkit.entities import archive
    if archive.is_archived_path(ticket_path):
        return decisions.issue_completion(text, "done")
    return decisions.issue_stub(text)


def _ticket_problems(repo_root: str, path: str, content: str, old_path: Optional[str]) -> list:
    """Problems of a staged ticket. A moved ticket (archive partition, close, reopen) answers
    only for problems its HEAD version at `old_path` did not already have
    [debt--done-archive-month-partition]."""
    reasons = list(_judge_ticket(content, path).reasons)
    if reasons and old_path:
        before = proc.git(["show", f"HEAD:{old_path}"], cwd=repo_root)
        if before.ok:
            known = set(_judge_ticket(before.stdout or "", old_path).reasons)
            reasons = [r for r in reasons if r not in known]
    return reasons


def _abort(repo_root, message):
    """Abort the commit; the failure is what a later `-n --reason` bypass must follow."""
    bypass.record_failure(repo_root, bypass.PRE_COMMIT)
    sys.stdout.flush()
    _restore_index(repo_root)
    print(message, file=sys.stderr)
    sys.exit(1)


def _planned_commit_paths(repo_root, parsed):
    """Repo-relative paths this commit will contain (before staging), [] when git cannot say."""
    if parsed.all_files or parsed.paths:
        args = ["status", "--porcelain", "-z", "--untracked-files=all"]
        if parsed.paths:
            args += ["--", *parsed.paths]
        res = proc.git(args, cwd=repo_root)
        if not res.ok:
            return []
        paths = []
        entries = (res.stdout or "").split("\0")
        i = 0
        while i < len(entries):
            entry = entries[i]
            i += 1
            if len(entry) < 4:
                continue
            paths.append(entry[3:])
            if entry[0] in ("R", "C"):
                i += 1  # the rename source follows
        return paths
    res = proc.git(["diff", "--cached", "--name-only"], cwd=repo_root)
    return [p.strip() for p in (res.stdout or "").splitlines() if p.strip()] if res.ok else []


def _staged_or_worktree_diff(repo_root, path):
    """Diff of `path` against HEAD (staged and unstaged), '' when unavailable."""
    res = proc.git(["diff", "HEAD", "--", path], cwd=repo_root)
    return res.stdout if res.ok else ""


def format_commit_message(raw_msg, active_issue):
    msg = raw_msg.strip()
    # Check if already conventional commit (type(scope): message or type: message)
    conv_match = re.match(r'^(\w+)(?:\(([^)]+)\))?:\s*(.+)$', msg)
    if not conv_match and active_issue:
        itype = active_issue["type"]
        # Map Along issue types to Conventional Commits
        type_map = {"feat": "feat", "bug": "fix", "debt": "refactor", "task": "chore", "docs": "docs", "spike": "chore"}
        ctype = type_map.get(itype, "chore")
        msg = f"{ctype}: {msg}"

    # Append the binding unless the message already carries one of the two forms the
    # commit_issue_binding gate accepts; a slug named in prose is not a binding.
    # See [bug--along-commit-drops-issue-binding].
    if active_issue:
        slug = active_issue["slug"]
        bindings = (f"(refs #{slug})", f"[{active_issue.get('type', '')}--{slug}]")
        if not any(b in msg for b in bindings):
            msg = f"{msg} (refs #{slug})"

    return msg


def parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description="Along Smart Conventional Committer with quality and typography gates."
    )
    parser.add_argument("message", nargs="*", help="Commit message (positional)")
    parser.add_argument("-m", "--message-flag", dest="msg_flag", help="Commit message (-m \"...\")")
    parser.add_argument("-i", "--issue", dest="issue", help="Explicit issue slug to bind (refs #<slug>)")
    parser.add_argument("-a", "--all", dest="all_files", action="store_true", help="Stage all changes (git add -A) before committing")
    parser.add_argument("--paths", nargs="+", help="Specific paths to stage before committing")
    parser.add_argument("-p", "--push", action="store_true", help="Push to remote after successful commit")
    parser.add_argument("-n", "--no-verify", dest="skip_tests", action="store_true",
                        help="Skip pre-commit gates (needs --reason; recorded as an Along-Bypass trailer)")
    parser.add_argument("--reason", dest="bypass_reason", help="Why the user accepts skipping the gates (-n)")
    parser.add_argument("--fix-typography", action="store_true", help="Fix typography automatically before committing")
    parser.add_argument("--strict", action="store_true", help="Fail if active issue cannot be determined unambiguously")
    return parser.parse_args(argv)


def main(argv=None):
    global _INDEX_SNAPSHOT
    _INDEX_SNAPSHOT = None
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)
    parsed = parse_args(argv)
    repo_root = repo.find_repo_root()
    refused = enginefit.guard_script(repo_root, "commit")
    if refused is not None:
        sys.exit(refused)

    msg_parts = parsed.message
    raw_msg = (parsed.msg_flag or " ".join(msg_parts)).strip()

    if not raw_msg:
        print("Usage: python along_commit.py \"<commit message>\" [-i <slug>] "
              "[-a] [--paths <file>...] [--push] [--no-verify] [--fix-typography] [--strict]", file=sys.stderr)
        print("Example: python along_commit.py \"add cytoscape graph view\" -i feat--cytoscape-graph -a -p", file=sys.stderr)
        sys.exit(1)

    print("==================================================")
    print("-> Along Smart Committer")
    print(f"   Target: {repo_root}")
    print("==================================================")

    # A bypass is the user's decision, with a reason, and it is recorded
    # [feat--gate-friction-and-bypass-accountability] REQ-3.
    bypass_trailer = None
    if parsed.skip_tests:
        bypass_trailer = bypass.guard(repo_root, bypass.PRE_COMMIT, parsed.bypass_reason, slug=parsed.issue)
        if not bypass_trailer:
            sys.exit(2)

    # 1. Pre-Commit Syntax Gate
    if not parsed.skip_tests:
        if not gates.syntax_gate(repo_root, "Pre-Commit Quality Gate"):
            _abort(repo_root, "Commit aborted. Fix syntax errors before committing.")

    # 2. Pre-Commit Markdown Link Integrity Gate
    if not parsed.skip_tests:
        if not gates.link_integrity_gate(repo_root, "Pre-Commit Quality Gate", strict=parsed.strict):
            _abort(repo_root, "Commit aborted. Fix broken Markdown links before committing.")

    # 3. Mandatory Pre-Commit Tests, under the declared verify policy. A change of only
    # documentation / Along state skips them with a note [bug--test-gate-no-tests-policy].
    if not parsed.skip_tests:
        planned = _planned_commit_paths(repo_root, parsed)
        if planned and verify.docs_only_change(repo_root, planned, lambda p: _staged_or_worktree_diff(repo_root, p)):
            print("-> [Pre-Commit Quality Gate] Only documentation / Along state changes: tests skipped. tests: skipped (docs-only change)")
        else:
            outcome = gates.run_test_gate(repo_root, "Pre-Commit Quality Gate", slug=parsed.issue, files=planned)
            if outcome not in (gates.TESTS_PASSED, gates.TESTS_SKIPPED):
                _abort(repo_root, f"Commit aborted: {gates.test_gate_abort_reason(outcome)}.")

    # 4. Pre-commit typography check. Reports and aborts; --fix-typography rewrites.
    if not parsed.skip_tests:
        if not typography_gate(repo_root, "Pre-Commit Quality Gate",
                               allow_fix=parsed.fix_typography):
            _abort(repo_root, "Commit aborted. Clean the typography before committing.")

    # 3. Extract active issue context deterministically from SSOT
    try:
        active_issue, warnings = entities.resolve_active_issue(
            repo_root,
            explicit_slug=parsed.issue,
            strict=parsed.strict,
        )
    except ValueError as exc:
        print(f"[Error] {exc}", file=sys.stderr)
        sys.exit(1)

    for warn in warnings:
        print(f"[Warning] {warn}", file=sys.stderr)

    # The branch must still be the one the issue's work started on; a switch made by another
    # agent in a shared checkout would land this commit elsewhere. Not skipped by -n: it is no
    # quality gate. [feat--shared-checkout-branch-guard] REQ-6
    if active_issue and active_issue.get("slug"):
        drift = session.branch_drift(repo_root, active_issue["slug"])
        if drift:
            recorded, current = drift
            print(f"[Error] Branch drift [gate: head-switch-drift]: issue '{active_issue['slug']}' started on "
                  f"'{recorded}', the checkout is now on '{current}'. Switch back to '{recorded}', or run "
                  f"'along start {active_issue['slug']}' to accept '{current}'.", file=sys.stderr)
            sys.exit(2)

    if active_issue and active_issue.get("slug"):
        from alongkit import worktree
        wt_path = worktree.get_worktree_path(repo_root, active_issue["slug"])
        if os.path.isdir(wt_path) and not repo.is_within(wt_path, os.getcwd()):
            print(f"[Notice] Issue '{active_issue['slug']}' has a worktree (.along/worktrees/{active_issue['slug']}); this commit goes to the main tree.")

    # AI co-author trailers make GitHub list the vendor as a contributor.
    if not attribution.allow_ai_coauthor(repo_root):
        cleaned = attribution.strip_ai_coauthor_trailers(raw_msg).strip()
        if cleaned != raw_msg:
            print("-> Removed AI Co-Authored-By trailer(s) from the message.")
            raw_msg = cleaned

    final_msg = format_commit_message(raw_msg, active_issue)
    print(f"-> Commit message: \"{final_msg}\"")

    # 4. Stage changes according to explicit flags
    snap = proc.git(["write-tree"], cwd=repo_root)
    if snap.ok:
        _INDEX_SNAPSHOT = snap.out.strip()
    else:
        _INDEX_SNAPSHOT = None
        print("[Notice] The index has unmerged entries; it will not be restored if this commit aborts.")

    if parsed.all_files:
        print("-> Staging all working tree changes (--all)...")
        staged = proc.git(["add", "-A"], cwd=repo_root)
        if not staged.ok:
            sys.stdout.flush()
            print(f"[Error] Git staging failed: {staged.stderr.strip()}", file=sys.stderr)
            _exit_restoring(repo_root, 1)
    elif parsed.paths:
        print(f"-> Staging specified paths: {' '.join(parsed.paths)}...")
        to_add = _paths_to_add(repo_root, parsed.paths)
        staged = proc.git(["add", "-A", "--", *to_add], cwd=repo_root) if to_add else None
        if staged is not None and not staged.ok:
            sys.stdout.flush()
            print(f"[Error] Git staging failed: {staged.stderr.strip()}", file=sys.stderr)
            _exit_restoring(repo_root, 1)
        all_staged_res = proc.git(["diff", "--cached", "--name-only"], cwd=repo_root)
        named_staged_res = proc.git(["diff", "--cached", "--name-only", "--", *parsed.paths], cwd=repo_root)
        if not all_staged_res.ok or not named_staged_res.ok:
            err = (all_staged_res.stderr or named_staged_res.stderr).strip()
            _abort(repo_root, f"Commit aborted: could not inspect staged files: {err}")
        all_staged = {f.strip() for f in (all_staged_res.stdout or "").splitlines() if f.strip()}
        named_staged = {f.strip() for f in (named_staged_res.stdout or "").splitlines() if f.strip()}
        keep_staged = set()
        keep_raw = os.environ.get("ALONG_COMMIT_KEEP_STAGED", "").strip()
        if keep_raw:
            try:
                parsed_keep = json.loads(keep_raw)
            except json.JSONDecodeError:
                _abort(repo_root, "Commit aborted: invalid ALONG_COMMIT_KEEP_STAGED value.")
            if not isinstance(parsed_keep, list) or not all(isinstance(p, str) for p in parsed_keep):
                _abort(repo_root, "Commit aborted: invalid ALONG_COMMIT_KEEP_STAGED value.")
            for p in parsed_keep:
                norm = p.replace("\\", "/")
                while norm.startswith("./"):
                    norm = norm[2:]
                if norm:
                    keep_staged.add(norm)
        foreign = sorted(all_staged - named_staged - keep_staged)
        if foreign:
            _abort(
                repo_root,
                f"Commit aborted: files staged before this call are outside --paths: {', '.join(foreign)}. "
                "Unstage them or include them in --paths.",
            )

    # Inspect what is currently staged in the index
    staged_status = proc.git(["diff", "--cached", "--name-only"], cwd=repo_root)
    staged_files = [f.strip() for f in (staged_status.stdout or "").splitlines() if f.strip()]
    if not staged_files:
        sys.stdout.flush()
        print("[Error] No staged changes to commit.", file=sys.stderr)
        print("Stage files with 'git add <files>', pass '--paths <file>...', or pass '--all' / '-a' to stage all changes.", file=sys.stderr)
        _exit_restoring(repo_root, 1)

    if bypass_trailer:
        final_msg = f"{final_msg}\n\n{bypass_trailer}"

    # 5a. Index-scoped projection synchronization: recompile tracked .along/ boards
    # strictly from the Git index so dirty working-tree entities never leak into commits.
    # Intermediate deliverable commits inside `along session close` defer projections to
    # the final closeout projections commit. Runs under -n too: it is a correctness
    # transform (projection blobs built from the index), not a verification
    # [bug--wrap-commits-foreign-state-projections] REQ-2.
    defer_projections = os.environ.get("ALONG_CLOSEOUT_DEFER_PROJECTIONS") == "1"
    if not defer_projections:
        updated_projs = gitgates.sync_index_projections(repo_root, gitgates.along_roots(staged_files))
        if updated_projs:
            for p in updated_projs:
                print(f"-> [Pre-Commit Quality Gate] Synced index projection: {p}")
            staged_status = proc.git(["diff", "--cached", "--name-only"], cwd=repo_root)
            staged_files = [f.strip() for f in (staged_status.stdout or "").splitlines() if f.strip()]
            if not staged_files:
                # Every staged projection equalled HEAD once compiled from the index.
                print("[Notice] Nothing left to commit after the projection sync (already at HEAD).")
                sys.exit(0)

    # 5b. Issue stub and completion quality gate on staged .along/ISSUES/ files
    if not parsed.skip_tests:
        staged_issue_violations = []
        idx_read = gitgates._index_reader(repo_root)
        renamed_from = _staged_renames(repo_root)
        for path in staged_files:
            norm_p = path.replace("\\", "/")
            if "/.along/ISSUES/" in norm_p or norm_p.startswith(".along/ISSUES/"):
                # Files kept in an issue's folder (its plan) are not tickets.
                if not entities.is_issue_ticket_path(norm_p):
                    continue
                iss_content = idx_read(norm_p)
                if iss_content is None:
                    continue
                reasons = _ticket_problems(repo_root, norm_p, iss_content, renamed_from.get(norm_p))
                staged_issue_violations.extend((path, r) for r in reasons)
        if staged_issue_violations:
            sys.stdout.flush()
            print("[Error] [Pre-Commit Quality Gate: Issue Stub Detected]", file=sys.stderr)
            for p, reason in staged_issue_violations:
                print(f"  - {p}: {reason}", file=sys.stderr)
            _abort(repo_root, "Commit aborted. Populate issue with actual requirements and context before committing.")
        if any("/.along/ISSUES/" in p.replace("\\", "/") or p.replace("\\", "/").startswith(".along/ISSUES/") for p in staged_files):
            print("-> [Pre-Commit Quality Gate] Staged issues verified (no stubs, criteria valid).")

    # 6. Unified pre-commit & commit-message gate funnel (matches git hooks & CI).
    if not parsed.skip_tests:
        violations = (
            gitgates.check_pre_commit(repo_root, include_projections=not defer_projections)
            + gitgates.check_message(final_msg, repo_root, "git")
        )
        if violations:
            sys.stdout.flush()
            print(gitgates.format_report(violations, "Pre-Commit Quality Gate"), file=sys.stderr)
            _abort(repo_root, "Commit aborted due to pre-commit quality gate violations.")
        print("-> [Pre-Commit Quality Gate] Unified index and commit-message gates passed.")

    print(f"-> Committing {len(staged_files)} staged file(s):")
    for f in staged_files[:10]:
        print(f"   - {f}")
    if len(staged_files) > 10:
        print(f"   ... and {len(staged_files) - 10} more.")

    res = proc.git(["commit", "-m", final_msg], cwd=repo_root)
    if not res.ok:
        if "nothing to commit" in res.stdout or "nothing to commit" in res.stderr:
            print("-> [Notice] Nothing to commit, working tree clean.")
            sys.exit(0)
        sys.stdout.flush()
        print(f"[Error] Git commit failed:\n{res.stderr}", file=sys.stderr)
        _exit_restoring(repo_root, res.returncode)
    _INDEX_SNAPSHOT = None
    print("-> Git commit created successfully.")
    print(res.out)

    # The completion token `along wrap` left for this issue is used up by its commit.
    if active_issue and session.consume_completion_token(
            repo_root, session.current_session_key(), str(active_issue["slug"])):
        print(f"-> Completion token for '{active_issue['slug']}' used.")

    # 5. Optional Push
    if parsed.push:
        print("-> Pushing to remote repository...")
        res = proc.git(["push"], cwd=repo_root)
        if res.ok:
            print("-> Successfully pushed to remote.")
        else:
            print(f"[Error] Git push failed:\n{res.stderr}", file=sys.stderr)
            sys.exit(res.returncode if res.returncode != 0 else 1)


if __name__ == "__main__":
    main()

