#!/usr/bin/env python3
"""
alongkit.worktree - Git worktree workspace isolation and environment readiness engine.

Provides full lifecycle management for isolated development workspaces:
- Evaluates host runtime capability and environment readiness (fail-fast gate)
- Provisions isolated Git worktrees under `.along/worktrees/<slug>`
- Links dependency directories (node_modules, .venv) via NTFS junctions on Windows
  or symbolic links on POSIX without duplicating packages
- Propagates untracked configuration (.env, .env.local) to worktree
- Preserves session blackboard (.along/.session/<slug>) across worktree teardown
- Resilient teardown with junction pre-unlinking, exponential backoff, and
  deferred garbage collection to mitigate Windows NTFS file handle locks
"""

from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along worktree --help   (or: python scripts/along_exec.py worktree --help)"
    )

import json
import os
import shutil
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from . import proc, repo, textio
from .install import is_link
from .runtime import is_cross_os_mount

MANIFEST_FILENAME: str = ".along-worktree.json"
PENDING_TRASH_FILENAME: str = ".pending_worktrees.json"
#: Folders of installed packages that a worktree links instead of installing again.
DEPENDENCY_DIRS: Tuple[str, ...] = ("node_modules", ".venv", "venv", "env")


def _utc_now_iso() -> str:
    """ISO 8601 formatted UTC timestamp with trailing Z."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class WorktreeInfo:
    """Metadata describing an active isolated Along worktree."""
    slug: str
    path: str
    branch: str
    created_at: str
    linked_dirs: List[str] = field(default_factory=list)
    copied_files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def get_worktree_path(repo_root: str, slug: str) -> str:
    """Return the canonical filesystem path for a worktree given its slug."""
    clean_slug = slug.strip().replace(" ", "-")
    return os.path.join(repo.state_dir(repo_root), "worktrees", clean_slug)


def _status_entries(worktree_path: str, *extra: str) -> List[Tuple[str, str]]:
    """(status, path) of every `git status --porcelain -z` entry; `ProcessError` when git fails.

    With `-z` leading status spaces and quoted names survive. The source of a rename or copy,
    a token of its own, is dropped.
    """
    res = proc.git(["status", "--porcelain", "-z", *extra], cwd=worktree_path, check=True)
    entries: List[Tuple[str, str]] = []
    tokens = iter((res.stdout or "").split("\0"))
    for token in tokens:
        if len(token) < 4:
            continue
        if token[0] in "RC":
            next(tokens, None)
        entries.append((token[:2], token[3:]))
    return entries


def _created_links(worktree_path: str) -> List[str]:
    """Links Along made in this worktree and that are still links, `/`-separated.

    A file or folder the user put in place of one is theirs and is not listed.
    """
    try:
        data = json.loads(textio.read_text(os.path.join(worktree_path, MANIFEST_FILENAME)))
        names = data.get("linked_dirs") or []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, AttributeError):
        return []
    return [repo.normalize_posix(name) for name in names
            if isinstance(name, str) and is_link(os.path.join(worktree_path, name))]


def _is_created_link(status: str, rel: str, links: List[str]) -> bool:
    """True for an untracked entry that is one of `links` or lies behind it.

    A staged link still counts as a change: it holds an absolute path of this host and must
    not be committed. [bug--worktree-links-not-ignored-posix] REQ-2
    """
    path = rel.rstrip("/")
    return status == "??" and any(path == link or path.startswith(link + "/") for link in links)


def close_blockers(repo_root: str, slug: str) -> List[str]:
    """Blockers preventing wrap and teardown of `slug`'s worktree."""
    wpath = get_worktree_path(repo_root, slug)
    if not os.path.isdir(wpath):
        return []
    out = []
    links = _created_links(wpath)
    try:
        entries = _status_entries(wpath)
    except proc.ProcessError as exc:
        entries = []
        out.append(f"cannot read the state of {repo.safe_relpath(wpath, repo_root)}: {exc}")
    dirty = [rel for status, rel in entries
             if rel != MANIFEST_FILENAME and not rel.startswith(".along/.session")
             and not _is_created_link(status, rel, links)]
    if dirty:
        out.append(f"{len(dirty)} uncommitted change(s) in {repo.safe_relpath(wpath, repo_root)}")
    branch = f"along/{slug}"
    base = proc.git(["merge-base", "HEAD", branch], cwd=repo_root)
    if base.ok:
        changed = [l for l in proc.git(["diff", "--name-only", base.stdout.strip(), branch],
                                       cwd=repo_root).lines() if l.strip()]
        if changed and not proc.git(["diff", "--quiet", "HEAD", branch, "--", *changed],
                                    cwd=repo_root).ok:
            if proc.git(["diff", "--cached", "--quiet", branch, "--", *changed],
                        cwd=repo_root).ok:
                out.append(f"squash-merged changes of '{branch}' are staged but not committed: "
                           "commit them (/along-commit), then wrap")
            else:
                out.append(f"branch '{branch}' has changes not in HEAD "
                           f"(run 'along worktree merge {slug}' and commit)")
    return out


def inspect_git_dir(path: str) -> Dict[str, Any]:
    """Inspect Git metadata at `path` to determine repository topology."""
    git_entry = os.path.join(path, ".git")
    if os.path.isdir(git_entry):
        return {"kind": "repo", "git_dir": git_entry, "primary_repo": path}
    if not os.path.isfile(git_entry):
        return {"kind": "none", "git_dir": None, "primary_repo": None}

    try:
        content = textio.read_text(git_entry).strip()
    except (OSError, UnicodeDecodeError):
        return {"kind": "unknown", "git_entry": git_entry, "primary_repo": None}

    if not content.startswith("gitdir:"):
        return {"kind": "unknown", "git_entry": git_entry, "primary_repo": None}

    raw_target = content[len("gitdir:"):].strip()
    is_abs = os.path.isabs(raw_target) or raw_target.startswith(("/", "\\"))
    gitdir = raw_target if is_abs else os.path.normpath(os.path.join(path, raw_target))
    norm_gitdir = gitdir.replace("\\", "/")
    parts = [p for p in norm_gitdir.split("/") if p]

    commondir_file = os.path.join(gitdir, "commondir")
    has_commondir = os.path.isfile(commondir_file)
    has_worktrees_segment = "worktrees" in parts

    if has_commondir or has_worktrees_segment:
        primary_repo = None
        if has_commondir:
            try:
                c_content = textio.read_text(commondir_file).strip()
                c_is_abs = os.path.isabs(c_content) or c_content.startswith(("/", "\\"))
                c_dir = c_content if c_is_abs else os.path.normpath(os.path.join(gitdir, c_content))
                if os.path.basename(c_dir) == ".git":
                    primary_repo = os.path.dirname(c_dir)
                else:
                    primary_repo = c_dir
            except (OSError, UnicodeDecodeError):
                pass
        if not primary_repo and has_worktrees_segment:
            wt_marker = "/worktrees/"
            idx = norm_gitdir.rfind(wt_marker)
            if idx != -1:
                common_git = gitdir[:idx]
                primary_repo = os.path.dirname(common_git)
            else:
                idx = len(parts) - 1 - parts[::-1].index("worktrees")
                prefix = "/" if norm_gitdir.startswith("/") else ""
                common_git = prefix + "/".join(parts[:idx])
                primary_repo = os.path.dirname(common_git)

        return {
            "kind": "worktree",
            "git_entry": git_entry,
            "gitdir": gitdir,
            "has_commondir": has_commondir,
            "primary_repo": primary_repo,
        }

    if "modules" in parts:
        return {
            "kind": "submodule",
            "git_entry": git_entry,
            "gitdir": gitdir,
            "primary_repo": None,
        }

    return {
        "kind": "secondary",
        "git_entry": git_entry,
        "gitdir": gitdir,
        "primary_repo": None,
    }


def _find_git_top(path: str) -> Optional[str]:
    """Walk up from `path` to the first directory containing a `.git` entry (dir or file)."""
    cur = repo.canonical_path(path)
    if not cur:
        return None
    if os.path.isfile(cur):
        cur = os.path.dirname(cur)
    while True:
        if os.path.exists(os.path.join(cur, ".git")):
            return cur
        parent = os.path.dirname(cur)
        if parent == cur:
            return None
        cur = parent


def primary_of(path: str) -> Optional[str]:
    """Return the primary repository path when `path` is inside an Along worktree, else None."""
    top = _find_git_top(path)
    if not top:
        return None
    info = inspect_git_dir(top)
    if info.get("kind") != "worktree":
        return None
    primary = info.get("primary_repo")
    if not primary:
        return None
    wt_root = os.path.join(repo.state_dir(primary), "worktrees")
    if not repo.is_within(top, wt_root) or os.path.normcase(repo.canonical_path(top)) == os.path.normcase(repo.canonical_path(wt_root)):
        return None
    return repo.canonical_path(primary)


def is_worktree(path: str) -> bool:
    """Check if the given path is a Git worktree (not a submodule or normal repo)."""
    return inspect_git_dir(path).get("kind") == "worktree"


def is_submodule(path: str) -> bool:
    """Check if the given path is a Git submodule."""
    return inspect_git_dir(path).get("kind") == "submodule"


def link_directory(target_path: str, link_path: str) -> bool:
    """Create a directory link: NTFS junction on Windows, symlink on POSIX.

    Target must be an absolute path to an existing directory.
    Link must not exist prior to creation.
    """
    target_abs = os.path.abspath(target_path)
    link_abs = os.path.abspath(link_path)
    if not os.path.isdir(target_abs):
        return False
    if os.path.exists(link_abs) or is_link(link_abs):
        return False

    os.makedirs(os.path.dirname(link_abs), exist_ok=True)
    if os.name == "nt":
        # On Windows, try os.symlink first, then fall back to directory junction (mklink /J)
        try:
            os.symlink(target_abs, link_abs, target_is_directory=True)
            return True
        except OSError:
            pass
        res = proc.run_capture(["cmd.exe", "/c", "mklink", "/J", link_abs, target_abs])
        return res.ok and (os.path.exists(link_abs) or is_link(link_abs))
    else:
        try:
            os.symlink(target_abs, link_abs, target_is_directory=True)
            return True
        except OSError:
            return False


def unlink_directory(link_path: str) -> bool:
    """Safely unlink a directory link or junction without touching target contents.

    Uses os.rmdir or os.unlink. NEVER uses shutil.rmtree.
    """
    link_abs = os.path.abspath(link_path)
    if not (os.path.exists(link_abs) or is_link(link_abs)):
        return True

    # For directory junctions or directory symlinks
    if is_link(link_abs):
        try:
            os.rmdir(link_abs)
            return True
        except OSError:
            pass
        try:
            os.unlink(link_abs)
            return True
        except OSError:
            pass
    elif os.path.islink(link_abs):
        try:
            os.unlink(link_abs)
            return True
        except OSError:
            pass

    # Empty directory fallback
    try:
        os.rmdir(link_abs)
        return True
    except OSError:
        return False


def is_worktree_supported(repo_root: str, force_cross_os: bool = False) -> Tuple[bool, str]:
    """Verify if the host repository and filesystem support worktree isolation with environment readiness."""
    repo_root_abs = os.path.abspath(repo_root)

    # 1. Verify Git is available and inside a Git work tree
    res = proc.git(["rev-parse", "--is-inside-work-tree"], cwd=repo_root_abs)
    if not res.ok:
        return False, "Not inside a valid Git repository"

    # 2. Check cross-OS mount guard
    if not force_cross_os and is_cross_os_mount(repo_root_abs):
        return False, (
            "Cross-OS mounted repository detected (worktrees and symlinks are broken across OS boundaries). "
            "Run this command on the host OS or pass --force-cross-os to override."
        )

    # 3. Verify repository has at least one commit (HEAD resolves)
    res = proc.git(["rev-parse", "--verify", "HEAD"], cwd=repo_root_abs)
    if not res.ok:
        return False, "Git repository has no initial commit (HEAD cannot be resolved)"

    # 4. Test filesystem linking capability (NTFS junction or symlink)
    state_directory = repo.state_dir(repo_root_abs)
    test_dir = os.path.join(state_directory, ".link_test_src")
    test_link = os.path.join(state_directory, ".link_test_dst")
    try:
        os.makedirs(test_dir, exist_ok=True)
        if os.path.exists(test_link) or is_link(test_link):
            unlink_directory(test_link)
        ok = link_directory(test_dir, test_link)
        if not ok:
            return False, "Filesystem does not support NTFS junctions or symbolic links"
    except (OSError, RuntimeError) as exc:
        return False, f"Filesystem link test encountered error: {exc}"
    finally:
        if os.path.exists(test_link) or is_link(test_link):
            unlink_directory(test_link)
        if os.path.isdir(test_dir):
            try:
                os.rmdir(test_dir)
            except OSError:
                pass

    return True, "Worktree isolation and environment readiness supported"


def _is_dependency_folder(repo_root: str, name: str) -> bool:
    """True when the root folder `name` holds installed packages, not sources.

    `node_modules` and `.venv` always do. `venv` and `env` are also ordinary source names, so
    they must be ignored by git or be a real virtual environment.
    [bug--worktree-links-not-ignored-posix]
    """
    if name in ("node_modules", ".venv") or os.path.isfile(os.path.join(repo_root, name, "pyvenv.cfg")):
        return True
    return proc.git(["check-ignore", "-q", "--", name], cwd=repo_root).ok


def link_environment(repo_root: str, worktree_path: str, slug: str) -> Tuple[List[str], List[str]]:
    """Link dependencies, propagate configurations, and link session blackboard into worktree."""
    repo_root_abs = os.path.abspath(repo_root)
    worktree_abs = os.path.abspath(worktree_path)
    linked_dirs: List[str] = []
    copied_files: List[str] = []

    # 1. Root dependency folders
    for dep_name in DEPENDENCY_DIRS:
        dep_src = os.path.join(repo_root_abs, dep_name)
        if os.path.isdir(dep_src) and not is_link(dep_src):
            dep_dst = os.path.join(worktree_abs, dep_name)
            if not os.path.exists(dep_dst) and not is_link(dep_dst):
                if not _is_dependency_folder(repo_root_abs, dep_name):
                    print(f"[Note] {dep_name}/ is not linked into the worktree: git does not ignore it and it has "
                          "no pyvenv.cfg, so it looks like a source folder.", file=sys.stderr)
                    continue
                if link_directory(dep_src, dep_dst):
                    linked_dirs.append(dep_name)

    # 2. Subproject dependency folders (e.g. packages/*/node_modules)
    packages_dir = os.path.join(repo_root_abs, "packages")
    if os.path.isdir(packages_dir):
        for pkg in os.listdir(packages_dir):
            pkg_dep = os.path.join(packages_dir, pkg, "node_modules")
            if os.path.isdir(pkg_dep) and not is_link(pkg_dep):
                rel_dep = repo.canonical_relpath(pkg_dep, repo_root_abs)
                target_link = os.path.join(worktree_abs, rel_dep)
                if not os.path.exists(target_link) and not is_link(target_link):
                    if link_directory(pkg_dep, target_link):
                        linked_dirs.append(rel_dep)

    # 3. Propagate untracked local environment and configuration files
    for config_name in (".env", ".env.local", ".env.development", ".env.test", "local.settings.json"):
        cfg_src = os.path.join(repo_root_abs, config_name)
        if os.path.isfile(cfg_src) and not is_link(cfg_src):
            cfg_dst = os.path.join(worktree_abs, config_name)
            if not os.path.exists(cfg_dst):
                try:
                    shutil.copy2(cfg_src, cfg_dst)
                    copied_files.append(config_name)
                except OSError:
                    pass

    # 4. State preservation: link ephemeral session blackboard
    primary_session = os.path.join(repo.state_dir(repo_root_abs), ".session", slug)
    os.makedirs(primary_session, exist_ok=True)

    worktree_state = repo.state_dir(worktree_abs)
    worktree_session = os.path.join(worktree_state, ".session", slug)
    if not os.path.exists(worktree_session) and not is_link(worktree_session):
        os.makedirs(os.path.dirname(worktree_session), exist_ok=True)
        if link_directory(primary_session, worktree_session):
            rel_sess = repo.canonical_relpath(worktree_session, worktree_abs)
            linked_dirs.append(rel_sess)

    return linked_dirs, copied_files


def unlink_environment(worktree_path: str) -> None:
    """Read worktree manifest and safely unlink all linked directories."""
    worktree_abs = os.path.abspath(worktree_path)
    manifest_file = os.path.join(worktree_abs, MANIFEST_FILENAME)
    linked_dirs: List[str] = []

    if os.path.isfile(manifest_file):
        try:
            data = json.loads(textio.read_text(manifest_file))
            linked_dirs = data.get("linked_dirs", [])
        except (OSError, json.JSONDecodeError):
            pass

    # Unlink explicit entries from manifest
    for rel_path in linked_dirs:
        target = os.path.join(worktree_abs, rel_path)
        unlink_directory(target)

    # Fallback scan for common junction locations in worktree root
    for dep_name in DEPENDENCY_DIRS:
        target = os.path.join(worktree_abs, dep_name)
        if is_link(target):
            unlink_directory(target)


def _flush_session_state(repo_root: str, worktree_path: str, slug: str) -> None:
    """Ensure any session logs, reviews, or blackboard states are synchronized to the primary repo."""
    primary_session = os.path.join(repo.state_dir(repo_root), ".session", slug)
    worktree_session = os.path.join(repo.state_dir(worktree_path), ".session", slug)

    if not os.path.exists(worktree_session) or is_link(worktree_session):
        return

    # If worktree_session is an unlinked regular directory, copy all files back
    os.makedirs(primary_session, exist_ok=True)
    for root, _, files in os.walk(worktree_session):
        for f in files:
            src_file = os.path.join(root, f)
            rel_path = repo.safe_relpath(src_file, worktree_session)
            dst_file = os.path.join(primary_session, rel_path)
            os.makedirs(os.path.dirname(dst_file), exist_ok=True)
            try:
                shutil.copy2(src_file, dst_file)
            except OSError:
                pass


def carry_issue_files(repo_root: str, worktree_path: str, issue_path: str) -> List[str]:
    """Copy the ticket and its folder from the primary into a fresh worktree where they differ.

    A worktree is cut from a commit, so a ticket that is uncommitted (or changed by `along start`
    itself, `status: in-progress`) is missing or stale there. Returns the copied paths, relative
    to the checkout root. [bug--worktree-start-remove-gaps] REQ-1
    """
    repo_root_abs = os.path.abspath(repo_root)
    worktree_abs = os.path.abspath(worktree_path)
    sources: List[str] = []
    if os.path.isfile(issue_path):
        sources.append(os.path.abspath(issue_path))
    folder = os.path.splitext(issue_path)[0]
    if os.path.isdir(folder):
        for root, _dirs, files in os.walk(folder):
            sources.extend(os.path.join(root, name) for name in sorted(files))
    copied: List[str] = []
    for src in sources:
        rel = repo.safe_relpath(src, repo_root_abs)
        dst = os.path.join(worktree_abs, rel)
        try:
            with open(src, "rb") as handle:
                data = handle.read()
            if os.path.isfile(dst):
                with open(dst, "rb") as handle:
                    if handle.read() == data:
                        continue
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
            copied.append(repo.normalize_posix(rel))
        except OSError as exc:
            print(f"[Warning] Could not copy {rel} into the worktree: {exc}", file=sys.stderr)
    return copied


def _carry_approvals(repo_root: str, worktree_path: str) -> None:
    """Merge the worktree's plan-approval log into the primary and rebind sessions bound to it.

    [bug--worktree-remove-revokes-approval] REQ-1, REQ-3
    """
    from . import session
    try:
        session.merge_plan_approvals(worktree_path, repo_root)
    except OSError as exc:
        print(f"[Warning] Could not carry the worktree's plan approvals to the primary: {exc}", file=sys.stderr)
    try:
        session.rebind_context(repo_root, worktree_path, repo_root)
    except OSError as exc:
        print(f"[Warning] Could not rebind sessions from the worktree to the primary: {exc}", file=sys.stderr)


def _register_pending_trash(repo_root: str, trash_path: str) -> None:
    """Record a locked directory in .along/.pending_worktrees.json for deferred cleanup."""
    pending_file = os.path.join(repo.state_dir(repo_root), PENDING_TRASH_FILENAME)
    trash_abs = os.path.abspath(trash_path)
    paths: List[str] = []
    if os.path.isfile(pending_file):
        try:
            data = json.loads(textio.read_text(pending_file))
            paths = data.get("trash_paths", [])
        except (OSError, json.JSONDecodeError):
            paths = []
    if trash_abs not in paths:
        paths.append(trash_abs)
    try:
        textio.write_text(pending_file, json.dumps({"trash_paths": paths}, indent=2) + "\n")
    except OSError:
        pass


def _link_exclude_pattern(rel: str) -> str:
    """Anchored ignore pattern of one dependency link.

    Without a trailing slash: a pattern that ends with one matches directories only, and git
    lists a symlink as untracked in spite of `node_modules/`.
    """
    escaped = "".join("\\" + ch if ch in "\\*?[" else ch for ch in rel)
    if escaped.endswith(" "):
        escaped = escaped[:-1] + "\\ "
    return "/" + escaped


def _ensure_git_exclude(repo_root: str, links: Sequence[str] = ()) -> None:
    """Keep Along's own paths and the dependency `links` of a worktree out of Git status.

    The entries go to `info/exclude` of the common git folder, which every worktree and the
    primary read. [bug--worktree-links-not-ignored-posix] REQ-1
    """
    res = proc.git(["rev-parse", "--git-path", "info/exclude"], cwd=repo_root)
    if not res.ok or not res.stdout.strip():
        return
    exclude_file = os.path.join(os.path.abspath(repo_root), res.stdout.strip())
    try:
        os.makedirs(os.path.dirname(exclude_file), exist_ok=True)
        content = textio.read_text(exclude_file) if os.path.isfile(exclude_file) else ""
        present = set(content.splitlines())
        lines_to_add = [
            entry for entry in (
                ".along/worktrees/",
                ".along/.pending_worktrees.json",
                ".along-worktree.json",
                ".along/.session/",
                *(_link_exclude_pattern(link) for link in links),
            ) if entry not in present
        ]
        if lines_to_add:
            new_content = (content.rstrip("\r\n") + "\n" + "\n".join(lines_to_add) + "\n").lstrip("\n")
            textio.write_text(exclude_file, new_content)
    except (OSError, UnicodeDecodeError):
        pass


def create_worktree(
    repo_root: str,
    slug: str,
    branch: Optional[str] = None,
    base_ref: Optional[str] = None,
    force_cross_os: bool = False,
) -> WorktreeInfo:
    """Provision an isolated Git worktree, link environment, and write manifest."""
    repo_root_abs = os.path.abspath(repo_root)
    _ensure_git_exclude(repo_root_abs)
    supported, reason = is_worktree_supported(repo_root_abs, force_cross_os=force_cross_os)
    if not supported:
        raise RuntimeError(f"Worktree creation aborted by fail-fast check: {reason}")

    clean_slug = slug.strip().replace(" ", "-")
    target_branch = branch or f"along/{clean_slug}"
    worktree_path = get_worktree_path(repo_root_abs, clean_slug)

    if os.path.exists(worktree_path):
        manifest_path = os.path.join(worktree_path, MANIFEST_FILENAME)
        if os.path.isfile(manifest_path):
            try:
                data = json.loads(textio.read_text(manifest_path))
                return WorktreeInfo(
                    slug=clean_slug,
                    path=worktree_path,
                    branch=data.get("branch", target_branch),
                    created_at=data.get("created_at", _utc_now_iso()),
                    linked_dirs=data.get("linked_dirs", []),
                    copied_files=data.get("copied_files", []),
                )
            except (OSError, json.JSONDecodeError):
                pass
        raise RuntimeError(f"Target worktree path already exists: {worktree_path}")

    # Check if branch exists
    chk = proc.git(["rev-parse", "--verify", f"refs/heads/{target_branch}"], cwd=repo_root_abs)
    if chk.ok:
        res = proc.git(["worktree", "add", worktree_path, target_branch], cwd=repo_root_abs)
    else:
        start_point = base_ref or "HEAD"
        res = proc.git(["worktree", "add", "-b", target_branch, worktree_path, start_point], cwd=repo_root_abs)

    if not res.ok:
        raise RuntimeError(f"git worktree add failed: {res.stderr or res.stdout}")

    # Link environment and dependencies
    linked_dirs, copied_files = link_environment(repo_root_abs, worktree_path, clean_slug)
    # The session link needs no entry of its own: `.along/.session/` is excluded already.
    _ensure_git_exclude(repo_root_abs, [d for d in map(repo.normalize_posix, linked_dirs)
                                        if d.rsplit("/", 1)[-1] in DEPENDENCY_DIRS])

    info = WorktreeInfo(
        slug=clean_slug,
        path=worktree_path,
        branch=target_branch,
        created_at=_utc_now_iso(),
        linked_dirs=linked_dirs,
        copied_files=copied_files,
    )

    # Save manifest
    manifest_file = os.path.join(worktree_path, MANIFEST_FILENAME)
    try:
        textio.write_text(manifest_file, json.dumps(info.to_dict(), indent=2) + "\n")
    except OSError:
        pass

    return info


def remove_worktree(
    repo_root: str,
    slug: str,
    force: bool = True,
    delete_branch: bool = True,
) -> bool:
    """Safely tear down a worktree with junction pre-unlinking, backoff, and trash quarantine."""
    repo_root_abs = os.path.abspath(repo_root)
    clean_slug = slug.strip().replace(" ", "-")
    worktree_path = get_worktree_path(repo_root_abs, clean_slug)

    # 1. Reset CWD if current process is inside worktree
    try:
        cwd = os.getcwd()
        if os.path.abspath(cwd).startswith(os.path.abspath(worktree_path)):
            os.chdir(repo_root_abs)
    except OSError:
        try:
            os.chdir(repo_root_abs)
        except OSError:
            pass

    branch = f"along/{clean_slug}"
    if not os.path.exists(worktree_path):
        proc.git(["worktree", "prune"], cwd=repo_root_abs)
        if delete_branch:
            _delete_branch(repo_root_abs, branch, force=force)
        return True

    # 1a. Never drop uncommitted work silently. [bug--worktree-start-remove-gaps] REQ-4
    if not force:
        dirty = uncommitted_paths(worktree_path)
        if dirty:
            raise WorktreeDirtyError(worktree_path, dirty)

    # 2. Flush session blackboard back to primary repository
    _flush_session_state(repo_root_abs, worktree_path, clean_slug)
    # 2a. Keep the approval evidence: the worktree's approval log is not linked, and sessions
    # bound inside the worktree move to the primary. [bug--worktree-remove-revokes-approval]
    _carry_approvals(repo_root_abs, worktree_path)

    # 3. Unlink all junctions/symlinks
    unlink_environment(worktree_path)

    # 4. Remove worktree via Git with backoff retry loop. The dirty check above already ran, so
    # `--force` only covers what it allows (projections, Along runtime files, or --force itself).
    removed = False
    remove_cmd = ["worktree", "remove", "--force", worktree_path]
    for _ in range(4):
        res = proc.git(remove_cmd, cwd=repo_root_abs)
        if res.ok or not os.path.exists(worktree_path):
            removed = True
            break
        time.sleep(0.5)

    # 5. Handle directory leftovers or persistent Windows file handle locks
    if os.path.exists(worktree_path):
        try:
            shutil.rmtree(worktree_path)
            removed = True
        except OSError:
            # Unlock Git worktree tracking and quarantine directory
            proc.git(["worktree", "prune"], cwd=repo_root_abs)
            trash_name = f".trash_{clean_slug}_{int(time.time())}"
            trash_path = os.path.join(os.path.dirname(worktree_path), trash_name)
            try:
                os.rename(worktree_path, trash_path)
                _register_pending_trash(repo_root_abs, trash_path)
            except OSError:
                _register_pending_trash(repo_root_abs, worktree_path)

    # 5a. No registration left behind (a directory removed outside git stays 'prunable').
    # [bug--worktree-start-remove-gaps] REQ-3
    proc.git(["worktree", "prune"], cwd=repo_root_abs)

    # 6. Delete branch if requested
    if delete_branch:
        _delete_branch(repo_root_abs, branch, force=force)

    return removed


class WorktreeDirtyError(RuntimeError):
    """`remove_worktree` refused: the worktree has uncommitted changes outside projections."""

    def __init__(self, path: str, paths: List[str]):
        self.path = path
        self.paths = list(paths)
        super().__init__(f"worktree {path} has {len(paths)} uncommitted change(s)")


def _worktree_ignorable(rel: str) -> bool:
    """Along runtime files and compiled projections: recompiled, never work of their own."""
    from . import closeout
    norm = rel.replace("\\", "/").strip().strip('"')
    if norm == MANIFEST_FILENAME or norm.startswith((".along/.session/", ".agents/.session/")):
        return True
    projections = closeout.PROJECTION_FILES + (".along/DECISIONS.md", ".along/CONSTRAINTS.md")
    return norm in projections


def uncommitted_paths(worktree_path: str) -> List[str]:
    """Paths with uncommitted changes in `worktree_path`, minus projections and Along runtime files.

    Dependency links that Along made are not work either. [bug--worktree-start-remove-gaps] REQ-4
    """
    try:
        entries = _status_entries(worktree_path, "--untracked-files=all")
    except proc.ProcessError as exc:
        return [f"(git status failed: {(exc.result.stderr or exc.result.stdout).strip()})"]
    links = _created_links(worktree_path)
    return [rel for status, rel in entries
            if not _worktree_ignorable(rel) and not _is_created_link(status, rel, links)]


def _delete_branch(repo_root: str, branch: str, force: bool) -> None:
    """Delete `branch` once merged (`git branch -d`); keep an unmerged one unless `force`.

    [bug--worktree-start-remove-gaps] REQ-3
    """
    if not proc.git(["rev-parse", "--verify", "-q", f"refs/heads/{branch}"], cwd=repo_root).ok:
        return
    res = proc.git(["branch", "-d", branch], cwd=repo_root)
    if res.ok:
        print(f"-> Deleted merged branch '{branch}'.")
        return
    if force:
        forced = proc.git(["branch", "-D", branch], cwd=repo_root)
        if forced.ok:
            print(f"-> Deleted branch '{branch}' (--force; it was not merged).")
            return
        res = forced
    print(f"[Warning] Kept branch '{branch}': {(res.stderr or res.stdout).strip()} "
          f"Delete it with 'git branch -D {branch}' if its commits are not needed.", file=sys.stderr)


def merge_worktree(repo_root: str, slug: str, strategy: str = "squash") -> proc.Result:
    """Merge an isolated worktree branch into the primary working branch."""
    repo_root_abs = os.path.abspath(repo_root)
    clean_slug = slug.strip().replace(" ", "-")
    branch = f"along/{clean_slug}"

    chk = proc.git(["rev-parse", "--verify", f"refs/heads/{branch}"], cwd=repo_root_abs)
    if not chk.ok:
        return chk

    if strategy == "squash":
        return proc.git(["merge", "--squash", branch], cwd=repo_root_abs)
    return proc.git(["merge", "--ff-only", branch], cwd=repo_root_abs)


def list_worktrees(repo_root: str) -> List[Dict[str, Any]]:
    """List active Along worktrees and their environment readiness states."""
    repo_root_abs = os.path.abspath(repo_root)
    worktrees_dir = os.path.join(repo.state_dir(repo_root_abs), "worktrees")
    results: List[Dict[str, Any]] = []
    if not os.path.isdir(worktrees_dir):
        return results

    gw_res = proc.git(["worktree", "list", "--porcelain"], cwd=repo_root_abs)
    git_worktrees: Dict[str, Dict[str, str]] = {}
    current_entry: Dict[str, str] = {}
    for line in gw_res.lines():
        if line.startswith("worktree "):
            current_entry = {"path": line.split(" ", 1)[1].strip()}
        elif line.startswith("branch "):
            current_entry["branch"] = line.split(" ", 1)[1].strip()
            git_worktrees[os.path.normcase(repo.canonical_path(current_entry["path"]))] = current_entry
        elif not line:
            if "path" in current_entry:
                git_worktrees[os.path.normcase(repo.canonical_path(current_entry["path"]))] = current_entry
            current_entry = {}
    if "path" in current_entry:
        git_worktrees[os.path.normcase(repo.canonical_path(current_entry["path"]))] = current_entry

    for item in sorted(os.listdir(worktrees_dir)):
        if item.startswith(".") or item.startswith("_"):
            continue
        wpath = os.path.join(worktrees_dir, item)
        if not os.path.isdir(wpath):
            continue

        manifest_file = os.path.join(wpath, MANIFEST_FILENAME)
        manifest: Dict[str, Any] = {}
        if os.path.isfile(manifest_file):
            try:
                manifest = json.loads(textio.read_text(manifest_file))
            except (OSError, json.JSONDecodeError):
                pass

        norm_key = os.path.normcase(repo.canonical_path(wpath))
        git_info = git_worktrees.get(norm_key, {})
        branch = manifest.get("branch") or git_info.get("branch", f"along/{item}")
        if branch.startswith("refs/heads/"):
            branch = branch[len("refs/heads/"):]

        results.append({
            "slug": item,
            "path": wpath,
            "branch": branch,
            "created_at": manifest.get("created_at"),
            "linked_dirs": manifest.get("linked_dirs", []),
            "copied_files": manifest.get("copied_files", []),
            "is_git_registered": norm_key in git_worktrees,
        })

    return results


def gc_worktrees(repo_root: str) -> int:
    """Prune orphaned Git worktrees and clean deferred trash directories."""
    repo_root_abs = os.path.abspath(repo_root)
    proc.git(["worktree", "prune"], cwd=repo_root_abs)
    cleaned = 0

    pending_file = os.path.join(repo.state_dir(repo_root_abs), PENDING_TRASH_FILENAME)
    if os.path.isfile(pending_file):
        try:
            data = json.loads(textio.read_text(pending_file))
            remaining = []
            for path in data.get("trash_paths", []):
                if os.path.exists(path):
                    try:
                        shutil.rmtree(path)
                        cleaned += 1
                    except OSError:
                        remaining.append(path)
                else:
                    cleaned += 1
            if remaining:
                textio.write_text(pending_file, json.dumps({"trash_paths": remaining}, indent=2) + "\n")
            else:
                os.remove(pending_file)
        except (OSError, json.JSONDecodeError):
            pass

    worktrees_dir = os.path.join(repo.state_dir(repo_root_abs), "worktrees")
    if os.path.isdir(worktrees_dir):
        for item in os.listdir(worktrees_dir):
            if item.startswith(".trash_"):
                target = os.path.join(worktrees_dir, item)
                try:
                    shutil.rmtree(target)
                    cleaned += 1
                except OSError:
                    pass

    return cleaned


class WorktreeManager:
    """High-level object-oriented interface for Git worktree management."""

    def __init__(self, repo_root: str):
        self.repo_root = os.path.abspath(repo_root)

    def is_supported(self) -> Tuple[bool, str]:
        return is_worktree_supported(self.repo_root)

    def create(self, slug: str, branch: Optional[str] = None, base_ref: Optional[str] = None) -> WorktreeInfo:
        return create_worktree(self.repo_root, slug, branch=branch, base_ref=base_ref)

    def remove(self, slug: str, force: bool = True, delete_branch: bool = True) -> bool:
        return remove_worktree(self.repo_root, slug, force=force, delete_branch=delete_branch)

    def merge(self, slug: str, strategy: str = "squash") -> proc.Result:
        return merge_worktree(self.repo_root, slug, strategy=strategy)

    def list(self) -> List[Dict[str, Any]]:
        return list_worktrees(self.repo_root)

    def gc(self) -> int:
        return gc_worktrees(self.repo_root)
