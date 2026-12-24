#!/usr/bin/env python3
"""
alongkit.entities.archive - The one place that knows where closed issues live.

Active issues stay flat in `.along/ISSUES/` (`<key>.md` + `<key>/`). A closed issue and its folder
live in `.along/ISSUES/done/<YYYY>/<MM>/`, by the issue's `completed` date. The legacy flat layout
(`ISSUES/done/<key>.md`) is still read, so a repository works before and after its migration.
Full-history scans go through an untracked front-matter index cache (`.along/.cache/`), validated
per file by mtime and size. [debt--done-archive-month-partition]
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )

import datetime
import glob
import json
import os
import re
import shutil
from typing import Any, Dict, Iterator, List, Optional, Tuple

ISSUES_DIRNAME = "ISSUES"
ARCHIVE_DIRNAME = "done"
CACHE_DIRNAME = ".cache"
INDEX_FILENAME = "issues-index.json"
INDEX_SCHEMA = 1

_YEAR_RE = re.compile(r"^\d{4}$")
_MONTH_RE = re.compile(r"^(0[1-9]|1[0-2])$")
_DATE_RE = re.compile(r"^\s*(\d{4})-(\d{2})-\d{2}")

# Number of front-matter parses `scan` performed in this process; tests assert on it.
parse_count = 0


# ---------------------------------------------------------------------------
# Layout
# ---------------------------------------------------------------------------

def issues_dir(state_dir: str) -> str:
    return os.path.join(state_dir, ISSUES_DIRNAME)


def archive_root(state_dir: str) -> str:
    """`<state>/ISSUES/done`: the archive root (legacy flat files live directly in it)."""
    return os.path.join(issues_dir(state_dir), ARCHIVE_DIRNAME)


def month_of(completed: Any) -> Optional[Tuple[str, str]]:
    """(`YYYY`, `MM`) of a date, datetime or `YYYY-MM-DD...` string; None when unparseable."""
    if isinstance(completed, (datetime.date, datetime.datetime)):
        return f"{completed.year:04d}", f"{completed.month:02d}"
    match = _DATE_RE.match(str(completed or ""))
    if not match or not _MONTH_RE.match(match.group(2)):
        return None
    return match.group(1), match.group(2)


def archive_dir(state_dir: str, completed: Any) -> str:
    """`<state>/ISSUES/done/<YYYY>/<MM>` for `completed` (today when it does not parse)."""
    month = month_of(completed) or month_of(datetime.date.today())
    return os.path.join(archive_root(state_dir), *month)


def archived_path(state_dir: str, key: str, completed: Any) -> str:
    return os.path.join(archive_dir(state_dir, completed), f"{key}.md")


def plan_dir_for(issue_path: str) -> str:
    """The folder that goes with a ticket: `<dir>/<key>.md` owns `<dir>/<key>/`."""
    return os.path.splitext(issue_path)[0]


def issues_dir_of(issue_path: str) -> str:
    """The `ISSUES/` directory an issue file (active or archived) belongs to."""
    current = os.path.dirname(os.path.abspath(issue_path))
    while os.path.basename(current) != ISSUES_DIRNAME:
        parent = os.path.dirname(current)
        if parent == current:
            return os.path.dirname(os.path.abspath(issue_path))
        current = parent
    return current


def _parts_after_issues(path: str) -> Optional[List[str]]:
    parts = path.replace("\\", "/").split("/")
    for idx in range(len(parts) - 2, -1, -1):
        if parts[idx] == ISSUES_DIRNAME and (idx == 0 or parts[idx - 1] in (".along", ".agents")):
            return parts[idx + 1:]
    return None


def _archive_prefix_len(rest: List[str]) -> int:
    """Length of the archive prefix of a path under ISSUES/: 0 (active), 1 (legacy `done/`),
    3 (`done/YYYY/MM/`); -1 when `rest` is not under ISSUES/ at all."""
    if not rest or rest[0] != ARCHIVE_DIRNAME:
        return 0
    if len(rest) >= 4 and _YEAR_RE.match(rest[1]) and _MONTH_RE.match(rest[2]):
        return 3
    return 1


def classify(path: str) -> Optional[Tuple[str, str, bool]]:
    """(`ticket` | `folder`, key, archived) for a path inside an issues directory, else None.

    Tickets: `ISSUES/<key>.md`, `ISSUES/done/<key>.md`, `ISSUES/done/YYYY/MM/<key>.md`.
    Folder files: anything below `<key>/` next to such a ticket.
    """
    rest = _parts_after_issues(path)
    if not rest:
        return None
    prefix = _archive_prefix_len(rest)
    tail = rest[prefix:]
    if not tail or (prefix == 0 and tail[0] == ARCHIVE_DIRNAME):
        return None
    if len(tail) == 1:
        return ("ticket", tail[0][:-3], prefix > 0) if tail[0].endswith(".md") else None
    if prefix == 1 and len(tail) >= 2 and _YEAR_RE.match(tail[0]):
        return None  # an incomplete partition path such as done/2026/<key>.md
    return "folder", tail[0], prefix > 0


def is_ticket_path(path: str) -> bool:
    found = classify(path)
    return bool(found) and found[0] == "ticket"


def is_archived_path(path: str) -> bool:
    rest = _parts_after_issues(path)
    return bool(rest) and rest[0] == ARCHIVE_DIRNAME


def iter_archived(state_dir: str) -> Iterator[str]:
    """Every closed issue file: partitioned `done/YYYY/MM/<key>.md`, then legacy `done/<key>.md`."""
    root = archive_root(state_dir)
    if not os.path.isdir(root):
        return
    for year in sorted(os.listdir(root)):
        ydir = os.path.join(root, year)
        if not _YEAR_RE.match(year) or not os.path.isdir(ydir):
            continue
        for month in sorted(os.listdir(ydir)):
            mdir = os.path.join(ydir, month)
            if not _MONTH_RE.match(month) or not os.path.isdir(mdir):
                continue
            for name in sorted(os.listdir(mdir)):
                path = os.path.join(mdir, name)
                if name.endswith(".md") and os.path.isfile(path):
                    yield path
    for name in sorted(os.listdir(root)):
        path = os.path.join(root, name)
        if name.endswith(".md") and os.path.isfile(path):
            yield path


def iter_active(state_dir: str) -> Iterator[str]:
    idir = issues_dir(state_dir)
    if not os.path.isdir(idir):
        return
    for name in sorted(os.listdir(idir)):
        path = os.path.join(idir, name)
        if name.endswith(".md") and os.path.isfile(path):
            yield path


def iter_issue_files(state_dir: str, include_done: bool = True) -> Iterator[Tuple[str, bool]]:
    """(path, archived) of every issue file, active first."""
    for path in iter_active(state_dir):
        yield path, False
    if include_done:
        for path in iter_archived(state_dir):
            yield path, True


def archived_dirs(state_dir: str) -> List[str]:
    """Directories that hold closed issue files: each `done/YYYY/MM/` and the legacy `done/`."""
    root = archive_root(state_dir)
    if not os.path.isdir(root):
        return []
    found = sorted({os.path.dirname(p) for p in iter_archived(state_dir)})
    return found or [root]


def locate(state_dir: str, key: str) -> Optional[str]:
    """Path of the ticket `<key>.md`, active or archived, without parsing other issue files.

    Order: active, cached index entry, legacy flat `done/`, then a glob of `done/*/*/`.
    """
    name = f"{key}.md"
    active = os.path.join(issues_dir(state_dir), name)
    if os.path.isfile(active):
        return active
    cached = (_read_index(state_dir).get("files") or {})
    for rel, entry in cached.items():
        if os.path.basename(rel) == name:
            path = os.path.join(state_dir, *rel.split("/"))
            if os.path.isfile(path):
                return path
    legacy = os.path.join(archive_root(state_dir), name)
    if os.path.isfile(legacy):
        return legacy
    for path in sorted(glob.glob(os.path.join(glob.escape(archive_root(state_dir)), "*", "*", glob.escape(name)))):
        if classify(path) == ("ticket", key, True):
            return path
    return None


def locate_by_slug(state_dir: str, slug: str) -> Optional[str]:
    """Like `locate`, for a bare slug (`<type>--<slug>.md` of any type)."""
    from .vocabulary import ISSUE_TYPES
    for itype in ISSUE_TYPES:
        found = locate(state_dir, f"{itype}--{slug}")
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# Moving
# ---------------------------------------------------------------------------

def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _mapped(absolute: str, moved: Dict[str, str]) -> str:
    """Where `absolute` lives after the moves in `moved` ({old abs: new abs}, files or folders)."""
    key = _norm(absolute)
    if key in moved:
        return moved[key]
    for old, new in moved.items():
        if key.startswith(old + os.sep):
            return new + absolute[len(old):]
    return absolute


def rel_posix(path: str, base: str) -> str:
    """`path` relative to `base`, `/`-separated (`repo.canonical_relpath`)."""
    from .. import repo
    return repo.canonical_relpath(path, base)


def _rel_parts(path: str, base: str) -> List[str]:
    rel = rel_posix(path, base)
    return [] if rel in ("", ".") else rel.split("/")


_rel_posix = rel_posix


def rebase_links(text: str, from_dir: str, to_dir: str, moved: Optional[Dict[str, str]] = None) -> Tuple[str, int]:
    """Relative Markdown links of a file moved from `from_dir` to `to_dir`, rewritten to resolve
    to the same targets (targets moved in the same operation follow via `moved`)."""
    from .. import markdown, repo

    moved = moved or {}

    def transform(link: "markdown.Link") -> Optional[str]:
        path_part = link.path_part
        if (not path_part or markdown.is_external(link.target) or markdown.is_placeholder(link.target)
                or link.target.startswith(("file://", "/"))):
            return None
        absolute = _mapped(os.path.normpath(os.path.join(from_dir, path_part)), moved)
        return repo.canonical_relpath(absolute, to_dir) + link.anchor

    return markdown.rewrite_links(text, transform)


def _protect(tx: Any, *paths: str) -> None:
    if tx is not None:
        for path in paths:
            tx.protect(path)


def move_issue(src: str, dest: str, content: Optional[str] = None, tx: Any = None) -> str:
    """Move a ticket and its folder from `src` to `dest`, writing `content` (default: the current
    text) with its relative links rebased, and rebasing the Markdown files of its folder.
    Files are protected in `tx` (a FileTransaction) when given. Returns `dest`."""
    from .. import textio

    if _norm(src) == _norm(dest):
        if content is not None:
            _protect(tx, src)
            textio.write_text(src, content, newline="\n", atomic=True)
        return src
    if os.path.exists(dest):
        raise ValueError(f"Cannot move '{src}': '{dest}' already exists.")
    src_dir, dest_dir = plan_dir_for(src), plan_dir_for(dest)
    if os.path.exists(dest_dir):
        raise ValueError(f"Cannot move '{src_dir}': '{dest_dir}' already exists.")
    moved = {_norm(src): os.path.abspath(dest)}
    has_folder = os.path.isdir(src_dir)
    if has_folder:
        moved[_norm(src_dir)] = os.path.abspath(dest_dir)
    text = textio.read_text(src) if content is None else content
    text, _ = rebase_links(text, os.path.dirname(os.path.abspath(src)), os.path.dirname(os.path.abspath(dest)), moved)
    _protect(tx, src, dest)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    textio.write_text(dest, text, newline="\n", atomic=True)
    os.remove(src)
    if has_folder:
        for root, _dirs, files in os.walk(src_dir):
            for name in files:
                path = os.path.join(root, name)
                target = os.path.join(dest_dir, *_rel_parts(path, src_dir))
                _protect(tx, path, target)
        os.makedirs(os.path.dirname(dest_dir), exist_ok=True)
        shutil.move(src_dir, dest_dir)
        for root, _dirs, files in os.walk(dest_dir):
            for name in files:
                if not name.lower().endswith(".md"):
                    continue
                path = os.path.join(root, name)
                old_dir = os.path.join(src_dir, *_rel_parts(root, dest_dir))
                body = textio.read_text(path)
                rebased, count = rebase_links(body, os.path.normpath(old_dir), root, moved)
                if count:
                    textio.write_text(path, rebased, newline="\n", atomic=True)
    _prune_empty_dirs(os.path.dirname(src))
    return dest


def move_to_archive(state_dir: str, src: str, completed: Any, content: Optional[str] = None, tx: Any = None) -> str:
    """Close: move the ticket (and folder) into `done/<YYYY>/<MM>/` by `completed`."""
    dest = archived_path(state_dir, os.path.basename(src)[:-3], completed)
    return move_issue(src, dest, content=content, tx=tx)


def move_to_active(state_dir: str, src: str, content: Optional[str] = None, tx: Any = None) -> str:
    """Reopen: move the ticket (and folder) back to `ISSUES/`."""
    dest = os.path.join(issues_dir(state_dir), os.path.basename(src))
    return move_issue(src, dest, content=content, tx=tx)


def _prune_empty_dirs(directory: str) -> None:
    """Remove empty `done/YYYY/MM` and `done/YYYY` folders left by a move (never `done/` itself)."""
    month_dir = os.path.abspath(directory)
    year_dir = os.path.dirname(month_dir)
    if not (_MONTH_RE.match(os.path.basename(month_dir)) and _YEAR_RE.match(os.path.basename(year_dir))
            and os.path.basename(os.path.dirname(year_dir)) == ARCHIVE_DIRNAME):
        return
    for current in (month_dir, year_dir):
        try:
            if os.listdir(current):
                return
            os.rmdir(current)
        except OSError:
            return


# ---------------------------------------------------------------------------
# Search scope
# ---------------------------------------------------------------------------

SEARCH_IGNORE_LINE = ".along/ISSUES/done/"
SEARCH_IGNORE_FILES = (".rgignore", ".code-review-graph-ignore")
_SEARCH_IGNORE_HEADER = "# Closed issues (search with --no-ignore / kb-search --archive) [Along]"


def ensure_search_ignores(repo_root: str, dry_run: bool = False) -> List[str]:
    """Keep closed issues out of default agent search: add `.along/ISSUES/done/` to `.rgignore`
    (created when missing) and to an existing `.code-review-graph-ignore`. Lines are only
    appended; user content stays. Returns the files that changed (or would). REQ-6."""
    changed: List[str] = []
    for name in SEARCH_IGNORE_FILES:
        path = os.path.join(repo_root, name)
        exists = os.path.isfile(path)
        if not exists and name != ".rgignore":
            continue
        try:
            from .. import textio
            text = textio.read_text(path) if exists else ""
        except (OSError, UnicodeDecodeError):
            continue
        if any(line.strip() == SEARCH_IGNORE_LINE for line in text.splitlines()):
            continue
        changed.append(path)
        if dry_run:
            continue
        prefix = "" if not text or text.endswith("\n") else "\n"
        sep = "\n" if text else ""
        with open(path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(f"{prefix}{sep}{_SEARCH_IGNORE_HEADER}\n{SEARCH_IGNORE_LINE}\n")
    return changed


# ---------------------------------------------------------------------------
# Migration of the legacy flat layout
# ---------------------------------------------------------------------------

_LINK_SCAN_SKIP = {".git", "node_modules", ".migration-backup", ".cache", "__pycache__", ".venv", "venv"}


def legacy_entries(state_dir: str) -> List[str]:
    """Tickets still in the flat legacy `done/<key>.md`."""
    root = archive_root(state_dir)
    if not os.path.isdir(root):
        return []
    return [os.path.join(root, n) for n in sorted(os.listdir(root))
            if n.endswith(".md") and os.path.isfile(os.path.join(root, n))]


def _git_capture(repo_root: str, *args: str):
    from .. import proc
    return proc.run_capture(["git", *args], cwd=repo_root, check=False)


def placement_date(repo_root: str, path: str) -> Tuple[str, str]:
    """(YYYY-MM-DD, source) placing a legacy ticket: its `completed`, else the date of its last
    commit, else its mtime. REQ-4."""
    fm = read_frontmatter(path)
    completed = str(fm.get("completed") or "")
    if month_of(completed):
        return completed[:10], "completed"
    res = _git_capture(repo_root, "log", "-1", "--format=%cs", "--", path)
    stamp = res.stdout.strip() if res.ok else ""
    if month_of(stamp):
        return stamp, "last commit"
    return datetime.date.fromtimestamp(os.path.getmtime(path)).isoformat(), "mtime"


def _is_tracked(repo_root: str, path: str) -> bool:
    return _git_capture(repo_root, "ls-files", "--error-unmatch", "--", path).ok


def _git_or_plain_move(repo_root: str, src: str, dest: str, use_git: bool) -> None:
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if use_git and _is_tracked(repo_root, src) and _git_capture(repo_root, "mv", "--", src, dest).ok:
        return
    shutil.move(src, dest)


def _iter_markdown(repo_root: str) -> Iterator[str]:
    for current, dirs, files in os.walk(repo_root):
        dirs[:] = [d for d in dirs if d not in _LINK_SCAN_SKIP]
        for name in files:
            if name.lower().endswith(".md"):
                yield os.path.join(current, name)


def partition_legacy(repo_root: str, state_dir: str, dry_run: bool = False, use_git: bool = True,
                     before_change: Any = None) -> Dict[str, Any]:
    """Move every legacy flat `done/<key>.md` (and its `<key>/` folder) into `done/YYYY/MM/`,
    rebase the moved files' links, and rewrite links elsewhere in the repository that pointed
    at the moved files. Idempotent: nothing in flat `done/` means nothing to do. REQ-3, REQ-4.

    `before_change` is called once before the first write (the migration's backup).
    Returns {"moves": [(src, dest, date, source)], "undated": [(path, date, source)],
             "links": count, "files": [rewritten paths], "collisions": [dest]}.
    """
    from .. import textio

    report: Dict[str, Any] = {"moves": [], "undated": [], "links": 0, "files": [], "collisions": []}
    moved: Dict[str, str] = {}
    plan: List[Tuple[str, str]] = []
    for src in legacy_entries(state_dir):
        date, source = placement_date(repo_root, src)
        dest = archived_path(state_dir, os.path.basename(src)[:-3], date)
        if os.path.exists(dest) or os.path.exists(plan_dir_for(dest)):
            report["collisions"].append(dest)
            continue
        report["moves"].append((src, dest, date, source))
        if source != "completed":
            report["undated"].append((src, date, source))
        moved[_norm(src)] = os.path.abspath(dest)
        if os.path.isdir(plan_dir_for(src)):
            moved[_norm(plan_dir_for(src))] = os.path.abspath(plan_dir_for(dest))
        plan.append((src, dest))
    if not plan:
        return report

    moved_files = {_norm(s) for s, _d in plan}
    moved_dirs = [_norm(plan_dir_for(s)) for s, _d in plan if os.path.isdir(plan_dir_for(s))]

    def inside_moved(path: str) -> bool:
        key = _norm(path)
        return key in moved_files or any(key.startswith(d + os.sep) for d in moved_dirs)

    # Links elsewhere that point at a moved file or folder (computed before anything moves).
    rewrites: List[Tuple[str, str]] = []
    for path in _iter_markdown(repo_root):
        if inside_moved(path) or not os.path.isfile(path):
            continue
        try:
            text = textio.read_text(path)
        except (OSError, UnicodeDecodeError):
            continue
        here = os.path.dirname(os.path.abspath(path))
        new_text, count = _rewrite_to_moved(text, here, moved)
        if count:
            rewrites.append((path, new_text))
            report["links"] += count
            report["files"].append(path)

    # Links inside the moved files, rebased to their new depth.
    inner: List[Tuple[str, str, str]] = []  # (old path, new path, new text)
    for src, dest in plan:
        files = [(src, dest)]
        if os.path.isdir(plan_dir_for(src)):
            for root, _dirs, names in os.walk(plan_dir_for(src)):
                for name in names:
                    if name.lower().endswith(".md"):
                        old = os.path.join(root, name)
                        files.append((old, os.path.join(plan_dir_for(dest), *_rel_parts(old, plan_dir_for(src)))))
        for old, new in files:
            try:
                text = textio.read_text(old)
            except (OSError, UnicodeDecodeError):
                continue
            rebased, count = rebase_links(text, os.path.dirname(os.path.abspath(old)),
                                          os.path.dirname(os.path.abspath(new)), moved)
            if count:
                inner.append((old, new, rebased))
                report["links"] += count

    if dry_run:
        return report
    if before_change is not None:
        before_change()
    for src, dest in plan:
        _git_or_plain_move(repo_root, src, dest, use_git)
        if os.path.isdir(plan_dir_for(src)):
            _git_or_plain_move(repo_root, plan_dir_for(src), plan_dir_for(dest), use_git)
    for _old, new, text in inner:
        textio.write_text(new, text, newline="\n")
    for path, text in rewrites:
        textio.write_text(path, text, newline="\n")
    return report


def _rewrite_to_moved(text: str, here: str, moved: Dict[str, str]) -> Tuple[str, int]:
    """Rewrite relative links of a file in `here` whose target is a moved path."""
    from .. import markdown, repo

    def transform(link: "markdown.Link") -> Optional[str]:
        path_part = link.path_part
        if (not path_part or markdown.is_external(link.target) or markdown.is_placeholder(link.target)
                or link.target.startswith(("file://", "/"))):
            return None
        absolute = os.path.normpath(os.path.join(here, path_part))
        target = _mapped(absolute, moved)
        if target == absolute:
            return None
        return repo.canonical_relpath(target, here) + link.anchor

    return markdown.rewrite_links(text, transform)


# ---------------------------------------------------------------------------
# Index cache
# ---------------------------------------------------------------------------

def index_path(state_dir: str) -> str:
    return os.path.join(state_dir, CACHE_DIRNAME, INDEX_FILENAME)


def _read_index(state_dir: str) -> Dict[str, Any]:
    path = index_path(state_dir)
    try:
        with open(path, "r", encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or data.get("schema") != INDEX_SCHEMA or not isinstance(data.get("files"), dict):
        return {}
    return data


def ensure_cache(state_dir: str) -> str:
    """Create `.along/.cache/` (ignoring itself, like `diagnostics/`), turning the index on."""
    cache_dir = os.path.join(state_dir, CACHE_DIRNAME)
    os.makedirs(cache_dir, exist_ok=True)
    ignore = os.path.join(cache_dir, ".gitignore")
    if not os.path.exists(ignore):
        with open(ignore, "w", encoding="utf-8", newline="\n") as handle:
            handle.write("*\n")
    return cache_dir


def _write_index(state_dir: str, files: Dict[str, Any]) -> None:
    """Write the cache atomically; a failure only costs the next run a re-parse.

    Only into an existing `.along/.cache/` (created by `ensure_cache`: `along init`, the
    protocol migration): a read never creates files, so dry runs and read-only commands stay
    read-only."""
    cache_dir = os.path.join(state_dir, CACHE_DIRNAME)
    if not os.path.isdir(cache_dir):
        return
    try:
        tmp = index_path(state_dir) + f".{os.getpid()}.tmp"
        with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
            json.dump({"schema": INDEX_SCHEMA, "files": files}, handle, sort_keys=True)
        os.replace(tmp, index_path(state_dir))
    except OSError:
        pass


def scan(state_dir: str, include_done: bool = True) -> List[Tuple[str, bool, Dict[str, Any]]]:
    """(path, archived, front matter) of every issue file, re-parsing only files whose
    (mtime_ns, size) changed since the cached entry. A corrupt or missing cache rebuilds."""
    global parse_count
    from .. import frontmatter, textio

    cached = _read_index(state_dir).get("files") or {}
    fresh: Dict[str, Any] = {}
    out: List[Tuple[str, bool, Dict[str, Any]]] = []
    changed = False
    if not include_done:
        # Active issues only: archived entries are kept as cached, not re-validated.
        fresh.update({rel: e for rel, e in cached.items() if rel.startswith(f"{ISSUES_DIRNAME}/{ARCHIVE_DIRNAME}/")})
    for path, archived in iter_issue_files(state_dir, include_done=include_done):
        rel = _rel_posix(path, state_dir)
        try:
            st = os.stat(path)
        except OSError:
            continue
        entry = cached.get(rel)
        if isinstance(entry, dict) and entry.get("mtime_ns") == st.st_mtime_ns and entry.get("size") == st.st_size:
            fm = entry.get("fm") or {}
        else:
            try:
                content = textio.read_text(path)
            except OSError:
                continue
            parse_count += 1
            fm, _, _ = frontmatter.try_parse(content, path=path)
            entry = {"mtime_ns": st.st_mtime_ns, "size": st.st_size, "fm": fm}
            changed = True
        fresh[rel] = entry
        if include_done or not archived:
            out.append((path, archived, fm))
    if changed or set(fresh) != set(cached):
        _write_index(state_dir, fresh)
    return out


def read_frontmatter(path: str) -> Dict[str, Any]:
    """Front matter of one issue file (one parse; used by key lookup)."""
    global parse_count
    from .. import frontmatter, textio

    try:
        content = textio.read_text(path)
    except OSError:
        return {}
    parse_count += 1
    fm, _, _ = frontmatter.try_parse(content, path=path)
    return fm
