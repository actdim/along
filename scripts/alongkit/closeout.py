"""
closeout.py - Readiness of parallel work for one-step closeout.

[feat--parallel-session-closeout] REQ-3, REQ-4. Pure functions over the session bindings, the
per-issue event ledgers (`.along/.session/<slug>/events.jsonl`), the blackboards, the issue
files and one `git status`. `along session list` prints the result; `along session close`
acts on it.

Paths are POSIX, relative to the git top, so ledger attribution and `git status` compare
directly. On Windows the comparison ignores case.
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import json
import os
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import entities, frontmatter, history, markdown, proc, repo, sanitizer, session, textio
from .entities import archive

#: Merge-like operations during which nothing may be closed.
_OPERATION_MARKERS: Tuple[Tuple[str, str], ...] = (
    ("MERGE_HEAD", "merge"), ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"),
    ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert"),
)
_UNMERGED_CODES = frozenset({"DD", "AU", "UD", "UA", "DU", "AA", "UU"})
_MARKER_LINE = re.compile(r"^(<{7}( |$)|={7}$|>{7}( |$))")
_MARKER_SCAN_LIMIT = 2_000_000


def _git_text(cwd: str, *args: str) -> Optional[str]:
    result = proc.run_capture(["git", *args], cwd=cwd, check=False)
    return result.stdout if result.ok else None


def git_top(repo_root: str) -> Optional[str]:
    root = os.path.realpath(os.path.abspath(repo_root))
    out = _git_text(root, "rev-parse", "--show-toplevel")
    return os.path.realpath(out.strip()) if out and out.strip() else None


def path_key(path: str) -> str:
    """Comparison key of a top-relative path (case-insensitive on Windows)."""
    path = repo.normalize_posix(path).lstrip("/")
    return path.lower() if sys.platform == "win32" else path


def git_changes(repo_root: str) -> Dict[str, str]:
    """{top-relative path: two-letter status} of every changed, untracked or deleted path
    (`git status --porcelain -z -uall`); a rename reports both its old and new path."""
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root)
    out = _git_text(top or real_root, "status", "--porcelain", "-z", "-uall") if top else None
    changes: Dict[str, str] = {}
    if not out:
        return changes
    entries = out.split("\0")
    i = 0
    while i < len(entries):
        entry = entries[i]
        i += 1
        if len(entry) < 4:
            continue
        code, path = entry[:2], entry[3:]
        changes[repo.normalize_posix(path)] = code
        if code[0] in "RC" and i < len(entries):
            changes[repo.normalize_posix(entries[i])] = "D "
            i += 1
    return changes


def operation_in_progress(repo_root: str) -> Optional[str]:
    """'merge', 'rebase', 'cherry-pick' or 'revert' when one is in progress, else None."""
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root) or real_root
    for marker, name in _OPERATION_MARKERS:
        path = _git_text(real_root, "rev-parse", "--git-path", marker)
        if path and path.strip():
            candidate = path.strip()
            if not os.path.isabs(candidate):
                candidate = os.path.join(top, candidate)
            if os.path.exists(candidate):
                return name
    return None


def conflicted_paths(top: str, changes: Dict[str, str]) -> List[str]:
    """Unmerged paths and changed text files that carry conflict markers."""
    real_top = os.path.realpath(os.path.abspath(top))
    found: List[str] = []
    for path, code in sorted(changes.items()):
        if code in _UNMERGED_CODES:
            found.append(path)
            continue
        full = os.path.join(real_top, *path.split("/"))
        try:
            if not os.path.isfile(full) or os.path.getsize(full) > _MARKER_SCAN_LIMIT:
                continue
            text = textio.read_text(full, strict=False)
        except (OSError, UnicodeDecodeError):
            continue
        in_fence = False
        for line in text.splitlines():
            if line.lstrip().startswith(("```", "~~~")):
                in_fence = not in_fence
            if not in_fence and _MARKER_LINE.match(line):
                found.append(path)
                break
    return found


def _contexts(repo_root: str) -> List[str]:
    """The repository context and every `.along/` context a binding points at."""
    real_root = os.path.realpath(os.path.abspath(repo_root))
    roots = [real_root]
    for binding in session.list_bindings(real_root):
        ctx = session.binding_context(real_root, binding)
        if ctx:
            real_ctx = os.path.realpath(os.path.abspath(ctx))
            if os.path.isdir(real_ctx) and all(not session._same_dir(real_ctx, r) for r in roots):
                roots.append(real_ctx)
    return roots


def _blackboard_slugs(ctx: str) -> List[str]:
    s_root = os.path.join(repo.state_dir(ctx), ".session")
    if not os.path.isdir(s_root):
        return []
    return sorted(e.name for e in os.scandir(s_root)
                  if e.is_dir() and not e.name.startswith(".") and e.name not in session.RESERVED_SESSION_DIRS)


def _issue_body(issue: Dict[str, Any]) -> str:
    try:
        content = textio.read_text(issue["file_path"], strict=False)
    except (OSError, UnicodeDecodeError, KeyError):
        return ""
    block = frontmatter.split(content)
    return block.body if block else content


def _to_top(path: str, prefix: str) -> str:
    return path if prefix in ("", ".") else f"{prefix}/{path}"


def _session_log_files(content: str) -> Dict[str, Dict[str, Any]]:
    """Attributed paths of a session log: the `files:` front matter, else the legacy table.

    Logs written before [debt--entity-model-slimming] carry a `### Attributed Files`
    table instead of the front-matter list.
    """
    parsed, _body, _err = frontmatter.try_parse(content)
    listed = (parsed or {}).get("files")
    if isinstance(listed, (list, tuple)) and listed:
        return {str(p): {"path_kind": session.path_kind(str(p))} for p in listed if p}
    return _parse_attributed_files_table(content)


def _parse_attributed_files_table(content: str) -> Dict[str, Dict[str, Any]]:
    files: Dict[str, Dict[str, Any]] = {}
    lines = content.splitlines()
    in_table = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### Attributed Files"):
            in_table = True
            continue
        if in_table:
            if stripped.startswith("### ") or (stripped.startswith("## ") and not stripped.startswith("### ")):
                break
            if not stripped.startswith("|"):
                continue
            cells = [c.strip() for c in stripped.split("|")[1:-1]]
            if len(cells) >= 2:
                raw_path = cells[0].strip("` ")
                if raw_path.lower() in ("path", "---") or raw_path.startswith("---"):
                    continue
                kind = cells[1].strip() if len(cells) > 1 else "source"
                files[raw_path] = {"path_kind": kind}
    return files


#: Context-relative projections besides PROJECTION_FILES: compiled boards nobody owns, so they
#: never make a closed issue look unfinished. [bug--stop-hook-uncommitted-false-positives] REQ-2
_STATE_PROJECTIONS_EXTRA: Tuple[str, ...] = (".along/DECISIONS.md", ".along/CONSTRAINTS.md")


def _is_projection_path(top_rel: str, ctx_prefix: str) -> bool:
    """`top_rel` (top-relative) is a projection of the context at `ctx_prefix`."""
    key = path_key(top_rel)
    for name in PROJECTION_FILES + _STATE_PROJECTIONS_EXTRA:
        if key == path_key(_to_top(name, ctx_prefix)):
            return True
    return False


def done_issues_attribution(repo_root: str) -> Dict[str, Dict[str, Any]]:
    """{done_issue_key: {"slug": slug, "session_log": log_path, "files": {path: info}, "entity_files": [paths]}}

    Reads the `files:` front matter (or the legacy `### Attributed Files` table) of the
    session logs of the issues in .along/ISSUES/done/. Projections (`ISSUES.md`, `HISTORY.md`,
    `DECISIONS.md`, `CONSTRAINTS.md`, compiled indexes) are left out: dozens of logs name them.
    [bug--wrapped-work-left-uncommitted] REQ-2, [bug--stop-hook-uncommitted-false-positives] REQ-2.
    """
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root) or real_root
    res: Dict[str, Dict[str, Any]] = {}

    for ctx in _contexts(real_root):
        sdir = repo.state_dir(ctx)
        if not os.path.isdir(archive.archive_root(sdir)):
            continue
        ctx_prefix = repo.canonical_relpath(ctx, top)
        ctx_prefix = "" if ctx_prefix in ("", ".") else ctx_prefix
        # Ledger paths and a log's `files:` are workspace paths, relative to the binding root,
        # as `_item` reads them [debt--unify-lifecycle-decisions] D1.
        ws_root = os.path.realpath(os.path.abspath(session.binding_root(ctx)))

        sessions_dir = os.path.join(sdir, "SESSIONS")
        logs_by_slug: Dict[str, List[str]] = {}
        if os.path.isdir(sessions_dir):
            for yentry in os.scandir(sessions_dir):
                if yentry.is_dir() and not yentry.name.startswith("."):
                    for lentry in os.scandir(yentry.path):
                        if lentry.is_file() and lentry.name.endswith(".md"):
                            parts = lentry.name[:-3].split("--", 1)
                            if len(parts) == 2:
                                logs_by_slug.setdefault(parts[1], []).append(lentry.path)

        for entry_path, archived, parsed in archive.scan(sdir, include_done=True):
            if not archived or not parsed:
                continue
            entry_name = os.path.basename(entry_path)
            slug = str(parsed.get("slug") or "")
            if not slug:
                continue
            itype = str(parsed.get("type") or "task")
            key = entities.canonical_key(itype, slug)

            files: Dict[str, Dict[str, Any]] = {}
            if session.load_state(ctx, slug) is not None:
                for p, info in session.attributed_files(ctx, slug).items():
                    top_p = repo.canonical_relpath(os.path.join(ws_root, p), top)
                    files[top_p] = info

            log_files = sorted(logs_by_slug.get(slug, []), reverse=True)
            for lpath in log_files:
                try:
                    ltext = textio.read_text(lpath, strict=False)
                except (OSError, UnicodeDecodeError):
                    continue
                parsed_files = _session_log_files(ltext)
                for p, info in parsed_files.items():
                    top_p = repo.canonical_relpath(os.path.join(ws_root, p), top)
                    if top_p not in files:
                        files[top_p] = info

            entity_files: List[str] = [
                repo.canonical_relpath(entry_path, top),
                repo.canonical_relpath(os.path.join(sdir, "ISSUES", entry_name), top),
            ]
            entity_files += [repo.canonical_relpath(p, top)
                             for p in issue_folder_files(os.path.join(sdir, "ISSUES"), entry_name)]
            for lpath in log_files:
                entity_files.append(repo.canonical_relpath(lpath, top))
            files = {p: info for p, info in files.items() if not _is_projection_path(p, ctx_prefix)}

            res[key] = {
                "key": key,
                "slug": slug,
                "context": ctx,
                "session_log": log_files[0] if log_files else None,
                "files": files,
                "entity_files": sorted(dict.fromkeys(entity_files)),
            }

    return res


def closing_commit(top: str, slug: str, done_file: Optional[str]) -> Optional[str]:
    """Newest commit that closed the issue: one bound to it (`(refs #<slug>)`, the binding
    `along commit` writes) or the one that added its `ISSUES/done/` file. None when neither
    exists. [bug--stop-hook-uncommitted-false-positives] REQ-1
    """
    found: List[str] = []
    out = _git_text(top, "log", "-1", "--format=%H", "-F", f"--grep=(refs #{slug})", "HEAD")
    if out and out.strip():
        found.append(out.strip())
    if done_file:
        out = _git_text(top, "log", "-1", "--format=%H", "--diff-filter=A", "HEAD", "--", done_file)
        if out and out.strip() and out.strip() not in found:
            found.append(out.strip())
    if len(found) == 2 and _is_ancestor(top, found[1], found[0]):
        return found[0]
    return found[-1] if found else None


def _is_ancestor(top: str, older: str, newer: str) -> bool:
    """`older` is `newer` or one of its ancestors."""
    return proc.run_capture(["git", "merge-base", "--is-ancestor", older, newer], cwd=top, check=False).ok


def done_leftovers(repo_root: str, done_attr: Dict[str, Dict[str, Any]],
                   candidates: Sequence[str]) -> Dict[str, List[str]]:
    """{done issue key: changed paths that are still that issue's unfinished work}.

    A candidate path (top-relative, changed now) belongs to a done issue when the issue's
    attribution names it, unless the path was committed at or after the issue's closing
    commit: then the current change is someone's later work, not a leftover. An issue
    without a closing commit keeps every match (a real leftover must not hide).
    [bug--wrapped-work-left-uncommitted] REQ-2, [bug--stop-hook-uncommitted-false-positives] REQ-1
    """
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root) or real_root
    by_key = {path_key(p): p for p in candidates}
    last_commit: Dict[str, Optional[str]] = {}
    res: Dict[str, List[str]] = {}
    for dkey, dinfo in done_attr.items():
        dpaths = {path_key(p) for p in list(dinfo["files"].keys()) + dinfo["entity_files"]}
        matched = sorted(by_key[k] for k in dpaths if k in by_key)
        if not matched:
            continue
        done_file = next((p for p in dinfo.get("entity_files") or []
                          if archive.is_ticket_path(p) and archive.is_archived_path(p)
                          and os.path.exists(os.path.join(top, p))), None)
        closing = closing_commit(top, str(dinfo["slug"]), done_file)
        if closing:
            kept = []
            for path in matched:
                if path not in last_commit:
                    out = _git_text(top, "log", "-1", "--format=%H", "HEAD", "--", path)
                    last_commit[path] = out.strip() if out and out.strip() else None
                last = last_commit[path]
                if not (last and _is_ancestor(top, closing, last)):
                    kept.append(path)
            matched = kept
        if matched:
            res[dkey] = matched
    return res


def closeout_status(repo_root: str,
                    done_attr: Optional[Dict[str, Dict[str, Any]]] = None) -> Dict[str, Any]:
    """Readiness of every in-progress issue, every bound issue and every blackboard.

    Returns {"repository": {...}, "items": [...]}. An item: key, slug, context, status,
    sessions (key, last event), files {path: {path_kind, edits, last, shared_with}},
    changed_files (attributed and still changed), last_edit, last_test {ts, ok},
    criteria [ticked, total], plan_recorded, ledger_errors, verdict ('ready' | 'blocked'),
    reasons. The repository part lists changed, unattributed and staged paths, an operation
    in progress and conflicted paths.
    """
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root) or real_root
    changes = git_changes(real_root)
    changed_keys = {path_key(p): p for p in changes}
    b_root = os.path.realpath(os.path.abspath(session.binding_root(real_root)))
    prefix = repo.canonical_relpath(b_root, top)
    prefix = "" if prefix in ("", ".") else prefix
    bindings = session.list_bindings(real_root)

    items: List[Dict[str, Any]] = []
    for ctx in _contexts(real_root):
        slugs = {i["slug"] for i in entities.scan_issues(ctx) if i.get("status") == "in-progress"}
        slugs |= {str(b["slug"]) for b in bindings
                  if b.get("slug") and session._same_dir(session.binding_context(real_root, b) or real_root, ctx)}
        slugs |= set(_blackboard_slugs(ctx))
        for slug in sorted(slugs):
            items.append(_item(ctx, slug, bindings, prefix, changed_keys))

    # Shared files: attributed to more than one issue.
    owners: Dict[str, List[str]] = {}
    for item in items:
        for path in item["files"]:
            owners.setdefault(path_key(path), []).append(item["key"])
    for item in items:
        for path, info in item["files"].items():
            info["shared_with"] = [k for k in owners.get(path_key(path), []) if k != item["key"]]

    attributed = set(owners)
    unattributed_candidates = [p for p in changes if path_key(p) not in attributed]

    if done_attr is None:
        done_attr = done_issues_attribution(real_root)
    wrapped_owners: Dict[str, str] = {}
    wrapped_groups = done_leftovers(real_root, done_attr, unattributed_candidates)
    for dkey, matched in wrapped_groups.items():
        for m in matched:
            wrapped_owners[path_key(m)] = dkey

    really_unattributed = sorted(p for p in unattributed_candidates if path_key(p) not in wrapped_owners)

    staged = sorted(p for p, code in changes.items() if code[0] not in " ?")
    repository = {
        "top": repo.normalize_posix(top),
        "changed": sorted(changes),
        "unattributed": really_unattributed,
        "wrapped": wrapped_groups,
        "staged": staged,
        "operation": operation_in_progress(real_root),
        "conflicts": conflicted_paths(top, changes),
    }
    return {"repository": repository, "items": items}


def done_issue_item(repo_root: str, name: str, status: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """A closed issue named for `along session close`, as a ready item whose changed files
    are exactly its leftovers in `status` (the `closeout_status` snapshot): paths no live item
    claims and not committed since the issue's closing commit. None when `name` is no done
    issue. [bug--wrapped-work-left-uncommitted] REQ-3, [debt--unify-lifecycle-decisions] D7
    """
    real_root = os.path.realpath(os.path.abspath(repo_root))
    _clean_type, clean_slug = entities.parse_key(name)
    slug_candidate = clean_slug or name
    done_item = next((dinfo for dkey, dinfo in done_issues_attribution(real_root).items()
                      if dkey == name or dinfo["slug"] == slug_candidate), None)
    if not done_item:
        return None
    changed_files = sorted((status["repository"].get("wrapped") or {}).get(done_item["key"], []))
    return {
        "key": done_item["key"],
        "slug": done_item["slug"],
        "context": done_item["context"],
        "status": "done",
        "sessions": [],
        "files": done_item["files"],
        "changed_files": changed_files,
        "last_edit": None,
        "last_test": {"ts": "carried-over", "ok": True},
        "criteria": [1, 1],
        "plan_recorded": True,
        "ledger_errors": None,
        "verdict": "ready",
        "reasons": [],
    }


def _item(ctx: str, slug: str, bindings: List[Dict[str, Any]], prefix: str,
          changed_keys: Dict[str, str]) -> Dict[str, Any]:
    issue = entities.find_issue_by_slug(ctx, slug)
    has_blackboard = session.load_state(ctx, slug) is not None
    events = session.load_events(ctx, slug) if has_blackboard else []
    files = {_to_top(p, prefix): info for p, info in session.attributed_files(ctx, slug).items()} \
        if has_blackboard else {}
    last_seen: Dict[str, str] = {}
    for event in events:
        if event.get("session"):
            last_seen[str(event["session"])] = str(event.get("ts"))
    sessions = [{"key": str(b.get("key")), "last_event": last_seen.get(str(b.get("key")))}
                for b in bindings if b.get("slug") == slug]
    sessions += [{"key": k, "last_event": ts, "unbound": True}
                 for k, ts in last_seen.items() if k not in {s["key"] for s in sessions}]
    # Ledger order (append order) decides "after"; timestamps have one-second resolution.
    edit_at = max((n for n, e in enumerate(events) if e.get("kind") == "edit"), default=-1)
    test_at = max((n for n, e in enumerate(events) if e.get("kind") == "test"), default=-1)
    last_edit = str(events[edit_at]["ts"]) if edit_at >= 0 else None
    last_test = {"ts": str(events[test_at]["ts"]), "ok": bool(events[test_at].get("ok"))} if test_at >= 0 else None
    criteria = entities.acceptance_criteria(_issue_body(issue)) if issue else (0, 0)
    plan = has_blackboard and session.plan_recorded(ctx, slug)
    from . import decisions
    plan_approved = bool(plan) and decisions.plan_approval(ctx, slug, decisions.PURPOSE_CLOSE).ok
    ledger_error = session.ledger_errors(ctx).get(slug)

    reasons: List[str] = []
    if not issue:
        reasons.append("issue missing (archive the blackboard: along scratch purge)")
    elif issue.get("status") in entities.CLOSED_ISSUE_STATUSES:
        reasons.append(f"issue is {issue.get('status')} (archive the blackboard: along scratch purge)")
    elif issue.get("status") != "in-progress":
        reasons.append(f"issue is {issue.get('status')}, not in progress (along start {slug} to resume, "
                       "or along scratch purge)")
    if not has_blackboard:
        reasons.append("no blackboard: nothing was recorded (along start)")
    elif not plan:
        reasons.append("no plan recorded")
    elif not plan_approved:
        reasons.append("plan not approved")
    if edit_at > test_at:
        reasons.append("no test run after the last edit")
    elif last_test and not last_test["ok"]:
        reasons.append("last test run failed")
    if criteria[1] and criteria[0] < criteria[1]:
        reasons.append(f"acceptance criteria {criteria[0]}/{criteria[1]} ticked")
    if ledger_error:
        reasons.append(f"event ledger write failed {ledger_error.get('count')} time(s): attribution incomplete")
    if has_blackboard:
        reasons.extend(session.denial_blockers(ctx, slug))

    key = entities.canonical_key(issue["type"], issue["slug"]) if issue else slug
    return {
        "key": key, "slug": slug, "context": repo.normalize_posix(ctx), "status": issue.get("status") if issue else None,
        "sessions": sessions, "files": files,
        "changed_files": sorted(changed_keys[path_key(p)] for p in files if path_key(p) in changed_keys),
        "last_edit": last_edit, "last_test": last_test, "criteria": list(criteria),
        "plan_recorded": plan, "plan_approved": plan_approved, "ledger_errors": ledger_error,
        "verdict": "blocked" if reasons else "ready", "reasons": reasons,
    }


# ---------------------------------------------------------------------------
# `along session close` [feat--parallel-session-closeout] REQ-5
# ---------------------------------------------------------------------------

RUN_FILENAME: str = ".closeout.json"
RUN_SCHEMA: int = 1
#: Projections a wrap regenerates; they go into the last commit of a closeout.
#: `.along/PROTOCOL.md` is engine-managed (`along init` / `along update`) and has
#: no edit events, so it rides with the projections [bug--wrap-misses-engine-writes].
PROJECTION_FILES: Tuple[str, ...] = (".along/ISSUES.md", ".along/HISTORY.md", "docs/INDEX.md",
                                     "docs/decisions/INDEX.md", "llms.txt", "llms-full.txt",
                                     ".along/PROTOCOL.md")

#: State/protocol projections every wrap or closeout updates unconditionally.
#: Compiled KB/ADR indexes (`docs/INDEX.md`, `docs/decisions/INDEX.md`, `llms*.txt`)
#: are included only when written by the current wrap/closeout and free of dangling links.
WRAP_STATE_PROJECTION_FILES: Tuple[str, ...] = (
    ".along/ISSUES.md",
    ".along/HISTORY.md",
    ".along/PROTOCOL.md",
)

#: `path_key` forms of HISTORY.md and PROTOCOL.md for suffix checks. Built with `path_key`, not
#: lowercased by hand: keys keep their case off Windows. [bug--ci-python-docker-tests-red]
HISTORY_KEY_SUFFIX: str = path_key(".along/HISTORY.md")
PROTOCOL_KEY_SUFFIX: str = path_key(".along/PROTOCOL.md")

#: File names `along kb-sync` / `along decision sync` compile at any level (root,
#: subproject, package doc root). [bug--stop-gate-false-positives] REQ-1
COMPILED_PROJECTION_NAMES: Tuple[str, ...] = ("llms.txt", "llms-full.txt")


def is_compiled_projection(rel: str, base: str) -> bool:
    """`rel` (POSIX, relative to `base`) is an index or llms file the KB engines compile.

    - `<any>/docs/INDEX.md` or `<any>/docs/decisions/INDEX.md` whose front matter on disk
      says `protocol: along` and `type: index`;
    - `<any>/llms.txt`, `<any>/llms-full.txt` (also under `.well-known/`) when the owning
      directory has a `docs/` folder.
    A missing file is not a projection (a deletion stays plan-governed).
    """
    path = os.path.join(base, rel)
    if not os.path.isfile(path):
        return False

    norm = repo.normalize_posix(rel).lstrip("/")
    parts = norm.split("/")
    if not parts:
        return False

    if parts[-1] == "INDEX.md" and (parts[-2:-1] == ["docs"] or parts[-3:-1] == ["docs", "decisions"]):
        try:
            text = textio.read_text(path, strict=False)
            mapping, _body, _err = frontmatter.try_parse(text)
            return mapping.get("protocol") == "along" and str(mapping.get("type")) == "index"
        except (OSError, UnicodeDecodeError, ValueError):
            return False

    if parts[-1] in COMPILED_PROJECTION_NAMES:
        if len(parts) >= 2 and parts[-2] == ".well-known":
            owner_rel = "/".join(parts[:-2])
        else:
            owner_rel = "/".join(parts[:-1])
        owner_abs = os.path.join(base, owner_rel) if owner_rel else base
        return os.path.isfile(path) and os.path.isdir(os.path.join(owner_abs, "docs"))

    return False


_RULES_BLOCK_RE = re.compile(r"<!-- BEGIN ALONG-RULES -->.*?<!-- END ALONG-RULES -->", re.DOTALL)


def _without_managed_blocks(text: str) -> str:
    from .scaffold import MANAGED_BLOCK_RE
    text = text.replace("\r\n", "\n")
    return _RULES_BLOCK_RE.sub("", MANAGED_BLOCK_RE.sub("", text))


def managed_only_agents_changes(repo_root: str, changes: Optional[Dict[str, str]] = None) -> List[str]:
    """Changed tracked `AGENTS.md` files (top-relative) whose only change against `HEAD` lies
    inside the managed blocks (`ALONG-PROTOCOL`, `ALONG-RULES`).

    The engine rewrites those blocks (`along init` / `along update` / `along rules attach`)
    without recording edit events; a file whose text outside the blocks also changed is
    hand-edited and left to attribution. [bug--wrap-misses-engine-writes]
    """
    top = git_top(repo_root)
    if not top:
        return []
    if changes is None:
        changes = git_changes(repo_root)
    found: List[str] = []
    for path, status in changes.items():
        if repo.normalize_posix(path).split("/")[-1] != "AGENTS.md" or "?" in status or "D" in status:
            continue
        head = _git_text(top, "show", f"HEAD:{repo.normalize_posix(path)}")
        work_path = os.path.join(top, *repo.normalize_posix(path).split("/"))
        if head is None or not os.path.isfile(work_path):
            continue
        try:
            work = textio.read_text(work_path, strict=False)
        except (OSError, UnicodeDecodeError):
            continue
        if _without_managed_blocks(head) == _without_managed_blocks(work):
            found.append(path)
    return sorted(found)
_COMMIT_TYPES = {"feat": "feat", "bug": "fix", "debt": "refactor", "task": "chore", "docs": "docs", "spike": "chore"}


def run_file(repo_root: str) -> str:
    real_root = os.path.realpath(os.path.abspath(repo_root))
    return os.path.join(repo.state_dir(real_root), ".session", RUN_FILENAME)


def load_run(repo_root: str) -> Optional[Dict[str, Any]]:
    import json
    path = run_file(repo_root)
    try:
        data = json.loads(textio.read_text(path, strict=False)) if os.path.isfile(path) else None
    except (OSError, UnicodeDecodeError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _save_run(repo_root: str, run: Dict[str, Any]) -> None:
    import json
    os.makedirs(os.path.dirname(run_file(repo_root)), exist_ok=True)
    textio.write_text(run_file(repo_root), json.dumps(run, indent=2) + "\n", newline="\n")


def foreign_owners(status: Dict[str, Any], keys: Sequence[str]) -> Dict[str, List[str]]:
    """Changed files of `keys` that another issue (not in `keys`) also has changed.

    Returns `{path_key(path): [other issue keys]}`, from a `closeout_status` snapshot.
    """
    chosen = set(keys)
    owners: Dict[str, List[str]] = {}
    for item in status["items"]:
        for path in item["changed_files"]:
            owners.setdefault(path_key(path), []).append(item["key"])
    result: Dict[str, List[str]] = {}
    for item in status["items"]:
        if item["key"] not in chosen:
            continue
        for path in item["changed_files"]:
            others = sorted({h for h in owners[path_key(path)] if h not in chosen})
            if others:
                result[path_key(path)] = others
    return result


def plan_closeout(status: Dict[str, Any], selected: List[str]) -> Dict[str, Any]:
    """Commit groups for the selected issue keys, from a `closeout_status` snapshot.

    A changed file attributed only to selected issues goes into the group of exactly those
    issues (one issue: its own commit; several: one combined commit). A file also attributed
    to an issue that is not closed now is held back; unattributed changes are never
    committed. Every selected issue gets its own group (for its entity files), even if empty.
    """
    chosen = set(selected)
    foreign = foreign_owners(status, selected)
    owners: Dict[str, List[str]] = {}
    for item in status["items"]:
        for path in item["changed_files"]:
            owners.setdefault(path_key(path), []).append(item["key"])
    groups: Dict[Tuple[str, ...], List[str]] = {(k,): [] for k in sorted(chosen)}
    held: List[Dict[str, Any]] = []
    for item in status["items"]:
        if item["key"] not in chosen:
            continue
        for path in item["changed_files"]:
            holders = tuple(sorted(set(owners[path_key(path)])))
            if path_key(path) in foreign:
                held.append({"path": path, "with": foreign[path_key(path)]})
                continue
            if path not in groups.setdefault(holders, []):
                groups[holders].append(path)
    ordered = sorted(groups.items(), key=lambda kv: (len(kv[0]), kv[0]))
    return {
        "groups": [{"keys": list(keys), "files": sorted(files), "done": False} for keys, files in ordered],
        "held": sorted({h["path"]: h for h in held}.values(), key=lambda h: h["path"]),
        "unattributed": status["repository"]["unattributed"],
    }


def _commit_message(keys: List[str], titles: Dict[str, str], projections: bool = False) -> str:
    refs = " ".join(f"(refs #{entities.parse_key(k)[1]})" for k in keys)
    if projections:
        return f"chore(along): projections after closing out {', '.join(keys)} {refs}"
    if len(keys) == 1:
        itype, _slug = entities.parse_key(keys[0])
        return f"{_COMMIT_TYPES.get(itype or 'task', 'chore')}: {titles.get(keys[0], keys[0])} {refs}"
    return f"chore: changes shared by {', '.join(keys)} {refs}"


def _commit(repo_root: str, top: str, message: str, key: str, files: List[str],
            *, defer_projections: bool = False, keep_staged: Sequence[str] = ()) -> int:
    real_root = os.path.realpath(os.path.abspath(repo_root))
    real_top = os.path.realpath(os.path.abspath(top))
    script = repo.resolve_tool_script("along_commit.py", real_root)
    if not script:
        print("[Error] along_commit.py not found.", file=sys.stderr)
        return 1
    paths = [os.path.join(real_top, *p.split("/")) for p in files]
    env = dict(os.environ) if (defer_projections or keep_staged) else None
    if defer_projections and env is not None:
        env["ALONG_CLOSEOUT_DEFER_PROJECTIONS"] = "1"
    if keep_staged and env is not None:
        env["ALONG_COMMIT_KEEP_STAGED"] = json.dumps(list(keep_staged))
    cmd = [sys.executable, script, message, "-i", key]
    if paths:
        cmd += ["--paths", *paths]
    result = proc.run_capture(cmd,
                              cwd=real_root, env=env, check=False)
    print(result.stdout.rstrip())
    if not result.ok:
        print(result.stderr.rstrip(), file=sys.stderr)
    return result.returncode


def content_fingerprint(top: str, paths: List[str]) -> Dict[str, Optional[str]]:
    """{path: blob id} of top-relative paths (None for a missing file), one `git hash-object`."""
    real_top = os.path.realpath(os.path.abspath(top))
    existing = [p for p in paths if os.path.isfile(os.path.join(real_top, *p.split("/")))]
    out: Dict[str, Optional[str]] = {p: None for p in paths}
    if existing:
        ids = (_git_text(real_top, "hash-object", "--", *existing) or "").split()
        if len(ids) == len(existing):
            out.update(dict(zip(existing, ids)))
    return out


def _is_wrap_byproduct(path: str) -> bool:
    """Along state, docs and KB projections: what `along wrap` writes besides the issue."""
    name = path.rsplit("/", 1)[-1]
    return session.path_kind(path) in ("state", "docs") or name in ("llms.txt", "llms-full.txt")


def resolve_attributed_paths(
    repo_root: str,
    top: str,
    attributed_map: Dict[str, Any],
    changed_keys: Dict[str, str],
    log_path: Optional[str] = None,
) -> List[str]:
    """Resolve session-attributed deliverables to dirty git-top-relative paths.

    Edit events record paths relative to `session.binding_root(repo_root)` (the workspace
    root rather than a nested subproject). Falls back to `repo_root` when needed, and reads
    `files:` from `log_path` when the ledger was already purged (e.g. already-done re-wrap).
    """
    source_map = attributed_map
    if not source_map and log_path and os.path.isfile(log_path):
        try:
            source_map = _session_log_files(textio.read_text(log_path, strict=False))
        except OSError:
            source_map = {}

    bind_root = session.binding_root(repo_root)
    roots = (bind_root,) if repo._same_path(bind_root, repo_root) else (bind_root, repo_root)
    resolved: List[str] = []
    for raw_path in source_map:
        for base in roots:
            top_rel = repo.canonical_relpath(os.path.join(base, raw_path), top)
            pk = path_key(top_rel)
            if pk in changed_keys:
                resolved.append(changed_keys[pk])
                break
    return list(dict.fromkeys(resolved))


def _is_adr_doc_path(path: str) -> bool:
    """True when `path` is an ADR markdown file under `.along/DECISIONS/` or `docs/decisions/`."""
    norm = path_key(path).lstrip("/")
    if not norm.endswith(".md"):
        return False
    fname = norm.rsplit("/", 1)[-1]
    if fname in ("index.md", "decisions.md"):
        return False
    return (
        norm.startswith(".along/decisions/")
        or "/.along/decisions/" in norm
        or norm.startswith("docs/decisions/")
        or "/docs/decisions/" in norm
    )


def has_session_adr(paths: Sequence[str], decisions: Sequence[str] = ()) -> bool:
    """True when the commit set or `--decisions` owns at least one ADR document."""
    if any(str(d or "").strip() for d in decisions):
        return True
    return any(_is_adr_doc_path(p) for p in paths)


def _match_decision_filenames(repo_root: str, decision_slugs: Sequence[str]) -> set:
    """Collect canonical `ADR-*.md` filenames referenced by `decision_slugs`."""
    names = set()
    wanted = [str(s).strip() for s in decision_slugs if str(s or "").strip()]
    if not wanted:
        return names
    for item in entities.scan_decisions(repo_root):
        fname = str(item.get("filename") or "")
        slug = str(item.get("slug") or "")
        stem = fname[:-3] if fname.endswith(".md") else fname
        for w in wanted:
            w_clean = w[:-3] if w.endswith(".md") else w
            if w_clean in (slug, stem) or stem.endswith(f"--{w_clean}"):
                if fname:
                    names.add(fname)
    return names


def session_decision_docs(
    repo_root: str,
    top: str,
    changes: Dict[str, str],
    *,
    decision_slugs: Sequence[str] = (),
    attributed_paths: Sequence[str] = (),
) -> List[str]:
    """Return dirty `.along/DECISIONS/ADR-*.md` and exported `docs/decisions/ADR-*.md` owned by the session."""
    owned_names = _match_decision_filenames(repo_root, decision_slugs)
    for p in attributed_paths:
        if _is_adr_doc_path(p):
            owned_names.add(repo.normalize_posix(p).rsplit("/", 1)[-1])
    if not owned_names:
        return []

    changed_keys = {path_key(p): p for p in changes}
    owned_files: List[str] = []
    root_rel = repo.canonical_relpath(repo_root, top)
    root_prefix = "" if root_rel in ("", ".") else root_rel
    state_rel = repo.canonical_relpath(os.path.realpath(repo.state_dir(repo_root)), top)
    state_prefix = "" if state_rel in ("", ".") else state_rel

    for fname in sorted(owned_names):
        for rel in (
            f"{state_prefix}/DECISIONS/{fname}".lstrip("/"),
            f"{root_prefix}/docs/decisions/{fname}".lstrip("/") if root_prefix else f"docs/decisions/{fname}",
        ):
            pk = path_key(rel)
            if pk in changed_keys:
                owned_files.append(changed_keys[pk])
    return list(dict.fromkeys(owned_files))


def _is_decision_index_path(path: str) -> bool:
    norm = path_key(path).lstrip("/")
    return norm == "docs/decisions/index.md" or norm.endswith("/docs/decisions/index.md")


def _index_links_to_absent_target(
    top: str,
    rel_path: str,
    commit_set: set,
    changes: Dict[str, str],
) -> bool:
    """True if markdown projection `rel_path` links to an uncommitted new file outside `commit_set`."""
    norm_p = repo.normalize_posix(rel_path).lstrip("/")
    file_abs = os.path.join(top, *norm_p.split("/"))
    if not os.path.isfile(file_abs):
        return False
    try:
        text = textio.read_text(file_abs, strict=False)
    except OSError:
        return False

    change_keys = {path_key(p): code for p, code in changes.items()}
    file_dir = os.path.dirname(file_abs)
    for link in markdown.find_links(text, skip_external=True):
        target_rel = link.target.split("#", 1)[0].strip()
        if not target_rel or markdown.is_placeholder(target_rel):
            continue
        abs_target = os.path.normpath(os.path.join(file_dir, target_rel))
        if not repo.is_within(abs_target, top):
            continue
        target_pk = path_key(repo.canonical_relpath(abs_target, top))
        status = change_keys.get(target_pk, "")
        # Untracked (`??`) or staged-new (`A`) files are absent on clean checkout unless committed together.
        is_new = status == "??" or (len(status) >= 2 and (status[0] == "A" or status[1] == "A"))
        if is_new and target_pk not in commit_set:
            return True
    return False


def filter_safe_projections(
    top: str,
    candidates: Sequence[str],
    commit_base_paths: Sequence[str],
    changes: Dict[str, str],
    *,
    allow_decision_index: bool,
) -> Tuple[List[str], List[Tuple[str, str]]]:
    """Exclude decision indexes without session ADR ownership and indexes with dangling links."""
    remaining = list(dict.fromkeys(candidates))
    excluded: List[Tuple[str, str]] = []

    if not allow_decision_index:
        kept_step1: List[str] = []
        for p in remaining:
            if _is_decision_index_path(p):
                excluded.append((p, "no ADR in this commit owns docs/decisions/INDEX.md"))
            else:
                kept_step1.append(p)
        remaining = kept_step1

    base_set = {path_key(p) for p in commit_base_paths}
    # Iterate until fixed point in case dropping an untracked index makes another index dangle.
    while True:
        current_set = base_set | {path_key(p) for p in remaining}
        dropped_any = False
        next_remaining: List[str] = []
        for p in remaining:
            if p.lower().endswith(".md") and is_compiled_projection(p, top):
                if _index_links_to_absent_target(top, p, current_set, changes):
                    excluded.append((p, "links to uncommitted file(s) outside this commit"))
                    dropped_any = True
                    continue
            next_remaining.append(p)
        remaining = next_remaining
        if not dropped_any:
            break

    return remaining, excluded


def _archived_tickets(issues_dir: str, stem: str) -> List[str]:
    """Archived places of ticket `<stem>.md`: legacy `done/<stem>.md` and, when the ticket is
    archived, its `done/YYYY/MM/<stem>.md`. [debt--done-archive-month-partition]"""
    sdir = os.path.dirname(issues_dir)
    places = [os.path.join(archive.archive_root(sdir), f"{stem}.md")]
    found = archive.locate(sdir, stem)
    if found and archive.is_archived_path(found) and found not in places:
        places.append(found)
    return places


def issue_folder_files(issues_dir: str, ticket_name: str) -> List[str]:
    """Files of a ticket's folder (its plan) at both places a wrap touches: the open folder
    (deleted by the move) and the folder in done/. [feat--pre-approved-plans]"""
    stem = ticket_name[:-3] if ticket_name.endswith(".md") else ticket_name
    folders = [os.path.join(issues_dir, stem)] + [archive.plan_dir_for(p) for p in _archived_tickets(issues_dir, stem)]
    names: List[str] = []
    for folder in folders:
        if os.path.isdir(folder):
            for root, _dirs, files in os.walk(folder):
                names += [repo.canonical_relpath(os.path.join(root, f), folder) for f in files]
    return [os.path.join(folder, *n.split("/")) for folder in folders for n in dict.fromkeys(names)]


def _entity_files(repo_root: str, top: str, key: str, today: str) -> List[str]:
    """Top-relative paths of an issue's entity files a wrap touched: the issue file at both
    places (the move) and today's session log."""
    from . import lifecycle
    real_root = os.path.realpath(os.path.abspath(repo_root))
    real_top = os.path.realpath(os.path.abspath(top))
    issue = entities.find_issue_by_slug(real_root, key)
    if not issue:
        return []
    name = os.path.basename(issue["file_path"])
    issues_dir = os.path.join(repo.state_dir(real_root), "ISSUES")
    paths = ([os.path.join(issues_dir, name)] + _archived_tickets(issues_dir, name[:-3])
             + [lifecycle.session_log_path(real_root, issue["slug"], today)])
    paths += issue_folder_files(issues_dir, name)
    sessions_dir = os.path.join(repo.state_dir(real_root), "SESSIONS")
    if os.path.isdir(sessions_dir):
        for yentry in os.scandir(sessions_dir):
            if yentry.is_dir() and not yentry.name.startswith("."):
                for lentry in os.scandir(yentry.path):
                    if lentry.is_file() and lentry.name.endswith(f"--{issue['slug']}.md"):
                        paths.append(lentry.path)
    return [repo.canonical_relpath(p, real_top) for p in dict.fromkeys(paths)]


#: Tracked source the rendered `.along/PROTOCOL.md` is built from in this repo.
PROTOCOL_REFERENCE_SOURCE: str = "skills/along-init/protocol-reference.md"


def protocol_reference_safe(repo_root: str, top: str, changes: Dict[str, str],
                            commit_set: Sequence[str] = ()) -> Tuple[bool, str]:
    """May `.along/PROTOCOL.md` ride in this commit? [bug--wrap-commits-foreign-state-projections] REQ-1

    Wrap never writes it (`along init` / `along update` do). Staged while its tracked source
    is dirty and not in the commit, it lands at HEAD ahead of that source.
    """
    abs_src = os.path.join(os.path.realpath(os.path.abspath(repo_root)), *PROTOCOL_REFERENCE_SOURCE.split("/"))
    src_rel = repo.canonical_relpath(abs_src, top)
    tracked = _git_text(top, "ls-files", "--", src_rel)
    if not tracked or not tracked.strip():
        return True, ""
    key = path_key(src_rel)
    if any(path_key(p) == key for p in changes) and key not in {path_key(p) for p in commit_set}:
        return False, f"its source {src_rel} is uncommitted"
    return True, ""


def _history_slug(line: str) -> str:
    entry = history.parse_line(line)
    return entry.slug if entry else ""


def stage_own_history(top: str, rel: str, own_slugs: Sequence[str],
                      dry_run: bool = False) -> Optional[str]:
    """Stage `rel` (HISTORY.md) so that only lines of `own_slugs` are added to HEAD's content.

    [bug--wrap-commits-foreign-state-projections] D3. Returns `rel` when nothing foreign was
    added (the caller stages the file as is), or None when an index blob holding HEAD plus this
    wrap's lines was staged instead (the caller must not `git add` the working file over it).
    The working file is never rewritten.
    """
    abs_path = os.path.join(top, *rel.split("/"))
    head = _git_text(top, "show", f"HEAD:{rel}")
    if head is None or not os.path.isfile(abs_path):
        return rel
    head_lines = head.replace("\r\n", "\n").splitlines()
    work_lines = textio.read_text(abs_path).replace("\r\n", "\n").splitlines()
    head_set = set(head_lines)
    added = [l for l in work_lines if l not in head_set]
    own_set = {s for s in own_slugs}
    own = [l for l in added if _history_slug(l) in own_set]
    if len(own) == len(added):
        return rel
    merged = list(head_lines)
    for line in own:
        slug = _history_slug(line)
        idx = next(
            (
                i for i, l in enumerate(merged)
                if (entry := history.parse_line(l)) and entry.typed and entry.slug == slug
            ),
            -1,
        )
        if idx >= 0:
            merged[idx] = line
        else:
            merged.append(line)
    print(f"[Notice] Staged only this wrap's lines of '{rel}'; other sessions' lines stay unstaged.")
    if dry_run:
        return None
    hashed = proc.run_capture(["git", "hash-object", "-w", "--path", rel, "--stdin"], cwd=top,
                              stdin_bytes=("\n".join(merged) + "\n").encode("utf-8"), check=True)
    proc.run_capture(["git", "update-index", "--add", "--cacheinfo",
                      f"100644,{hashed.out.strip()},{rel}"], cwd=top, check=True)
    return None


def run_closeout(repo_root: str, keys: Optional[List[str]] = None, ready: bool = False,
                 dry_run: bool = False, push: bool = False, session_key: Optional[str] = None) -> int:
    """Close out finished parallel work: tests once, wrap each issue, commit by attribution,
    push once. Idempotent: an interrupted run continues from `.along/.session/.closeout.json`.
    Returns the exit code.
    """
    from . import gates, lifecycle

    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = git_top(real_root)
    if not top:
        print("[Error] along session close needs a git repository.", file=sys.stderr)
        return 2
    key = session_key if session_key is not None else session.current_session_key()
    run = load_run(real_root)
    if run and not dry_run:
        print(f"-> Resuming the closeout started {run.get('created')} for {', '.join(run['keys'])}.")
    else:
        status = closeout_status(real_root)
        rep = status["repository"]
        if rep["operation"]:
            print(f"[Error] A {rep['operation']} is in progress: finish or abort it first.", file=sys.stderr)
            return 2
        if rep["conflicts"]:
            print("[Error] Conflicts in: " + ", ".join(rep["conflicts"]) + ". Resolve them first.", file=sys.stderr)
            return 2
        by_slug = {i["slug"]: i for i in status["items"]}
        by_key = {i["key"]: i for i in status["items"]}
        if ready:
            wanted = [i for i in status["items"] if i["verdict"] == "ready"]
        else:
            wanted = []
            for name in keys or []:
                item = by_key.get(name) or by_slug.get(entities.parse_key(name)[1])
                if not item:
                    # A wrapped/done issue [bug--wrapped-work-left-uncommitted] REQ-3, with the
                    # same leftover rule as session list [debt--unify-lifecycle-decisions] D7.
                    item = done_issue_item(real_root, name, status)
                    if item:
                        status["items"].append(item)
                    else:
                        print(f"[Error] '{name}' is not in progress, bound or on a blackboard here.", file=sys.stderr)
                        return 2
                wanted.append(item)
        not_ready = [i for i in wanted if i["verdict"] != "ready"]
        for item in not_ready:
            print(f"-> Not closing {item['key']} (left untouched): {'; '.join(item['reasons'])}")
        chosen = [i for i in wanted if i["verdict"] == "ready"]
        for item in status["items"]:
            if ready and item["verdict"] != "ready":
                print(f"-> Not ready, left untouched: {item['key']}: {'; '.join(item['reasons'])}")
        if not chosen:
            print("[Error] No ready issue to close out. See 'along session list'.", file=sys.stderr)
            return 1
        if rep["staged"]:
            print("[Error] Files are already staged (" + ", ".join(rep["staged"][:5])
                  + "): a closeout commits by attribution only. Unstage them first (git restore --staged).",
                  file=sys.stderr)
            return 2
        plan = plan_closeout(status, [i["key"] for i in chosen])
        print("-> Closeout plan:")
        for group in plan["groups"]:
            print(f"   commit [{', '.join(group['keys'])}]: {len(group['files'])} attributed file(s)"
                  + (" + issue file and session log" if len(group["keys"]) == 1 else ""))
        print("   commit [projections]: " + ", ".join(PROJECTION_FILES))
        for held in plan["held"]:
            print(f"   held back: {held['path']} (also attributed to {', '.join(held['with'])})")
        for path in plan["unattributed"]:
            print(f"   not committed (unattributed): {path}")
        if dry_run:
            return 0
        approved = set(session.closeout_approved(real_root, key)) | set(session.completion_tokens(real_root, key))
        missing = [i["slug"] for i in chosen if i["slug"] not in approved]
        if missing:
            print(f"[Error] Closeout not approved for: {', '.join(missing)}. After the user's explicit yes, run "
                  f"'along plan approve --closeout {' '.join(missing)}' in this session.", file=sys.stderr)
            return 2
        titles = {}
        for item in chosen:
            issue = entities.find_issue_by_slug(real_root, item["slug"]) or {}
            titles[item["key"]] = str((issue.get("frontmatter") or {}).get("title") or item["slug"])
        run = {"schema": RUN_SCHEMA, "created": session._utc_now_iso(), "session": key,
               "keys": [i["key"] for i in chosen], "titles": titles, "groups": plan["groups"],
               "tested": False, "wrapped": [], "entity_files": {}, "projections_done": False,
               "pushed": False, "today": entities.today_iso()}
        _save_run(real_root, run)

    # Tests and deliverable typography once before anything is wrapped.
    if not run["tested"]:
        typo_bad: List[str] = []
        for group in run["groups"]:
            for rel in group.get("files", []):
                abs_p = os.path.join(top, *repo.normalize_posix(rel).split("/"))
                ext = os.path.splitext(abs_p)[1].lower()
                if ext not in sanitizer.DEFAULT_SUFFIXES or not os.path.isfile(abs_p):
                    continue
                finding, skipped = sanitizer.inspect_file(abs_p, real_root)
                if finding or skipped:
                    typo_bad.append(rel)
        if typo_bad:
            print(
                "[Error] Closeout aborted: banned typography or unreadable UTF-8 in deliverable(s):\n"
                + "\n".join(f"  - {p}" for p in sorted(set(typo_bad)))
                + "\n  Nothing was wrapped or committed.",
                file=sys.stderr,
            )
            return 1

        outcome = gates.run_test_gate(real_root, "Closeout Quality Gate")
        if outcome not in (gates.TESTS_PASSED, gates.TESTS_SKIPPED):
            print(f"[Error] Test gate failed ({gates.test_gate_abort_reason(outcome)}): nothing was "
                  "wrapped or committed. Fix it and re-run 'along session close' (it resumes).", file=sys.stderr)
            return 1
        run["tested"] = True
        _save_run(real_root, run)

    # Fingerprint before the first wrap: what the wraps change is told apart from the work.
    if "pre_wrap" not in run:
        run["pre_wrap"] = content_fingerprint(top, sorted(git_changes(real_root)))
        _save_run(real_root, run)

    # Wrap each issue: archive with attribution, issue done, session log, HISTORY.
    for ikey in run["keys"]:
        if ikey in run["wrapped"]:
            continue
        issue = entities.find_issue_by_slug(real_root, ikey)
        if issue and issue.get("status") not in entities.CLOSED_ISSUE_STATUSES:
            code = lifecycle.execute_wrap(real_root, ikey, no_verify=True, decisions=[],
                                          summary=f"Closed out ({run['titles'].get(ikey, ikey)})",
                                          no_commit=True)
            if code != 0:
                _save_run(real_root, run)
                print(f"[Error] Wrap of {ikey} failed; re-run 'along session close' to continue.", file=sys.stderr)
                return code
        run["wrapped"].append(ikey)
        run["entity_files"][ikey] = _entity_files(real_root, top, ikey, run["today"])
        _save_run(real_root, run)

    # What the wraps changed (KB provenance, indexes, logs). When that is all Along state,
    # docs and projections, the green run carries over to the wrapped tree; anything else
    # (a parallel edit during the closeout) makes the commits run the tests again.
    if "byproducts" not in run:
        pre = run["pre_wrap"]
        post = content_fingerprint(top, sorted(set(git_changes(real_root)) | set(pre)))
        changed = sorted(p for p, blob in post.items() if pre.get(p, "absent") != blob)
        entity = {path_key(p) for files in run["entity_files"].values() for p in files}
        run["byproducts"] = [p for p in changed if path_key(p) not in entity]
        if all(_is_wrap_byproduct(p) for p in run["byproducts"]):
            from . import testruns
            testruns.record_run(real_root, True, testruns.tree_hash(real_root),
                                "Closeout Quality Gate (carried over its wraps)",
                                mode="full", scope="")
        _save_run(real_root, run)

    # Commits: one per issue, then the shared ones, then the projections.
    for group in run["groups"]:
        if group["done"]:
            continue
        files = list(group["files"])
        if len(group["keys"]) == 1:
            files += run["entity_files"].get(group["keys"][0], [])
        changed = {path_key(p) for p in git_changes(real_root)}
        files = [f for f in dict.fromkeys(files) if path_key(f) in changed]
        if files:
            code = _commit(real_root, top, _commit_message(group["keys"], run["titles"]),
                           entities.parse_key(group["keys"][0])[1], files,
                           defer_projections=True)
            if code != 0:
                _save_run(real_root, run)
                print("[Error] Commit failed; re-run 'along session close' to continue.", file=sys.stderr)
                return code
        group["done"] = True
        _save_run(real_root, run)
    if not run["projections_done"]:
        state_real = os.path.realpath(repo.state_dir(real_root))
        state_rel = repo.canonical_relpath(state_real, top)
        state_prefix = "" if state_rel in ("", ".") else state_rel
        root_rel = repo.canonical_relpath(real_root, top)
        root_prefix = "" if root_rel in ("", ".") else root_rel
        state_projs = [((f"{state_prefix}/{p[len('.along/'):]}".lstrip("/")) if p.startswith(".along/")
                        else (f"{root_prefix}/{p}".lstrip("/") if root_prefix else p)) for p in WRAP_STATE_PROJECTION_FILES]
        committed_base = [
            f for g in run.get("groups", []) for f in g.get("files", [])
        ] + [
            f for ef in run.get("entity_files", {}).values() for f in ef
        ]
        allow_dec_index = has_session_adr(committed_base)
        owned_adr_names = {
            repo.normalize_posix(p).rsplit("/", 1)[-1]
            for p in committed_base
            if _is_adr_doc_path(p)
        }
        # Docs and state the wraps rewrote (KB provenance) go with the projections,
        # excluding ADR exports not owned by any wrapped issue in this closeout.
        byproducts = [
            p for p in run.get("byproducts", [])
            if _is_wrap_byproduct(p)
            and (not _is_adr_doc_path(p) or repo.normalize_posix(p).rsplit("/", 1)[-1] in owned_adr_names)
        ]
        current_changes = git_changes(real_root)
        dirty_managed = managed_only_agents_changes(real_root, current_changes)
        changed_keys = {path_key(p): p for p in current_changes}
        state_candidates = [changed_keys[path_key(p)] for p in state_projs + dirty_managed if path_key(p) in changed_keys]
        # HISTORY.md and PROTOCOL.md are decided below, not as wrap byproducts.
        kb_candidates = [changed_keys[path_key(p)] for p in byproducts if path_key(p) in changed_keys
                         and not path_key(p).endswith((HISTORY_KEY_SUFFIX, PROTOCOL_KEY_SUFFIX))]
        safe_state: List[str] = []
        history_rel: Optional[str] = None
        for cand in state_candidates:
            ck = path_key(cand)
            if ck.endswith(PROTOCOL_KEY_SUFFIX):
                ok, why = protocol_reference_safe(real_root, top, current_changes, committed_base + state_candidates)
                if not ok:
                    print(f"[Notice] Excluded '{cand}' from wrap commit: {why}.")
                    continue
            if ck.endswith(HISTORY_KEY_SUFFIX):
                history_rel = cand
                continue
            safe_state.append(cand)
        if history_rel:
            own_slugs = [entities.parse_key(k)[1] for k in run["keys"]]
            if stage_own_history(top, history_rel, own_slugs) == history_rel:
                safe_state.append(history_rel)
        state_candidates = safe_state
        safe_kb, _excluded = filter_safe_projections(
            top, kb_candidates, committed_base + state_candidates, current_changes,
            allow_decision_index=allow_dec_index,
        )
        projections = list(dict.fromkeys(state_candidates + safe_kb))
        history_blob = bool(history_rel) and history_rel not in projections
        if projections or history_blob:
            keep = [history_rel] if history_blob and history_rel else ()
            code = _commit(real_root, top, _commit_message(run["keys"], run["titles"], projections=True),
                           entities.parse_key(run["keys"][0])[1], projections,
                           keep_staged=keep)
            if code != 0:
                _save_run(real_root, run)
                return code
        run["projections_done"] = True
        _save_run(real_root, run)

    if push and not run["pushed"]:
        result = proc.run_capture(["git", "push"], cwd=top, check=False)
        if not result.ok:
            _save_run(real_root, run)
            print(f"[Error] git push failed:\n{result.stderr}", file=sys.stderr)
            return 1
        run["pushed"] = True
        print("-> Pushed.")

    session.consume_closeout_approval(real_root, run.get("session"), [entities.parse_key(k)[1] for k in run["keys"]])
    for k in run["keys"]:
        session.consume_completion_token(real_root, run.get("session"), entities.parse_key(k)[1])
    try:
        os.remove(run_file(real_root))
    except OSError:
        pass
    print(f"-> [OK] Closed out {', '.join(run['keys'])}.")
    return 0


def format_closeout_status(status: Dict[str, Any]) -> str:
    """Human-readable `along session list`."""
    rep = status["repository"]
    lines = [f"Repository {rep['top']}: {len(rep['changed'])} changed path(s), "
             f"{len(rep['unattributed'])} unattributed, {len(rep['staged'])} staged"
             + (f", {rep['operation']} in progress" if rep["operation"] else "")
             + (f", {len(rep['conflicts'])} with conflict markers" if rep["conflicts"] else "")]
    if not status["items"]:
        lines.append("No issue in progress, no session bound, no blackboard.")
    for item in status["items"]:
        shared = sorted({k for f in item["files"].values() for k in f.get("shared_with", [])})
        exclusive = [p for p, f in item["files"].items() if not f.get("shared_with")]
        test = item["last_test"]
        lines.append(f"- {item['key']} [{item['verdict']}]")
        lines.append("    sessions: " + (", ".join(f"{s['key']} (last {s['last_event'] or '-'})"
                                                   for s in item["sessions"]) or "none bound"))
        lines.append(f"    files: {len(exclusive)} exclusive, {len(item['files']) - len(exclusive)} shared"
                     + (f" (with {', '.join(shared)})" if shared else "")
                     + f"; {len(item['changed_files'])} still uncommitted")
        lines.append(f"    tests: " + (f"{'pass' if test['ok'] else 'FAIL'} at {test['ts']}" if test else "none")
                     + f"; last edit {item['last_edit'] or '-'}; criteria {item['criteria'][0]}/{item['criteria'][1]}"
                     + f"; plan {'recorded' if item['plan_recorded'] else 'missing'}")
        for reason in item["reasons"]:
            lines.append(f"    blocked: {reason}")
    if rep.get("wrapped"):
        lines.append("Uncommitted changes from wrapped issue(s):")
        for dkey, wpaths in sorted(rep["wrapped"].items()):
            lines.append(f"  - {dkey}:")
            for wp in wpaths:
                lines.append(f"      {wp}")
    if rep["unattributed"]:
        lines.append("Unattributed changes (never committed by a closeout):")
        lines.extend(f"  {p}" for p in rep["unattributed"])
    for path in rep["conflicts"]:
        lines.append(f"Conflict: {path}")
    return "\n".join(lines)
