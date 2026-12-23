"""
testruns.py - One test run per completion [feat--parallel-session-closeout] REQ-8.

A test run is recorded with a hash of the working tree it ran on. `along wrap`, `along commit`
and `along bump` reuse the last green run when the tree has not changed since, instead of
running the full suite again.

The hash is the git tree id of the working tree (tracked and untracked, not ignored files),
built in a throwaway index. Along state (`.along/`, except the lifecycle hooks in
`.along/scripts/`) and the Knowledge Base projections that `along wrap` regenerates are left
out: a wrap between the test run and the commit does not change anything the tests check.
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
import shutil
import tempfile
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from . import proc, repo, textio

TEST_RUNS_FILENAME: str = "test_runs.json"
#: Runs kept in the record.
MAX_RUNS: int = 20
#: Paths left out of the tree hash (git pathspecs).
EXCLUDED_PATHSPECS: tuple = (
    ":(glob)**/.along/**",
    ":(glob)**/docs/INDEX.md",
    ":(glob)**/docs/decisions/INDEX.md",
    "llms.txt",
    "llms-full.txt",
    # Bytecode the syntax gate writes is not source.
    ":(glob)**/__pycache__/**",
)


def _tree_git(top: str, args: List[str], env: Dict[str, str]) -> Optional[str]:
    result = proc.run_capture(["git", *args], cwd=top, env=env, check=False)
    return result.stdout.strip() if result.ok else None


def _inert_pathspecs(repo_root: str) -> List[str]:
    from . import verify
    globs = verify.test_inert_globs(repo_root)
    specs: List[str] = []
    for g in globs:
        if not g:
            continue
        norm = repo.normalize_posix(g).lstrip("/")
        if "/" not in norm:
            specs.append(f":(glob)**/{norm}")
        else:
            specs.append(f":(glob){norm}")
    return specs


def tree_hash(repo_root: str) -> Optional[str]:
    """Git tree id of the working tree without Along state and KB projections, or None
    outside a git repository."""
    top = _tree_git(repo_root, ["rev-parse", "--show-toplevel"], dict(os.environ))
    if not top:
        return None
    tmp = tempfile.mkdtemp(prefix="along-tree-")
    try:
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = os.path.join(tmp, "index")
        if _tree_git(top, ["rev-parse", "--verify", "-q", "HEAD"], env):
            if _tree_git(top, ["read-tree", "HEAD"], env) is None:
                return None
        if _tree_git(top, ["add", "-A", "--", "."], env) is None:
            return None
        inert_specs = _inert_pathspecs(repo_root)
        _tree_git(top, ["rm", "-r", "--cached", "-q", "--ignore-unmatch", "--", *EXCLUDED_PATHSPECS, *inert_specs], env)
        # The lifecycle hooks (.along/scripts/test.py, ...) decide what a test run is: they count.
        _tree_git(top, ["add", "-A", "--", ":(glob)**/.along/scripts/**", ":(exclude,glob)**/__pycache__/**"], env)
        return _tree_git(top, ["write-tree"], env) or None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def head_tree_hash(repo_root: str) -> Optional[str]:
    """Git tree id of HEAD with the same exclusions as tree_hash, or None outside git / without HEAD."""
    top = _tree_git(repo_root, ["rev-parse", "--show-toplevel"], dict(os.environ))
    if not top:
        return None
    tmp = tempfile.mkdtemp(prefix="along-head-tree-")
    try:
        env = dict(os.environ)
        env["GIT_INDEX_FILE"] = os.path.join(tmp, "index")
        if not _tree_git(top, ["rev-parse", "--verify", "-q", "HEAD"], env):
            return None
        if _tree_git(top, ["read-tree", "HEAD"], env) is None:
            return None
        inert_specs = _inert_pathspecs(repo_root)
        exclusions = [
            ":(glob)**/.along/**",
            ":(exclude,glob)**/.along/scripts/**",
            ":(glob)**/docs/INDEX.md",
            ":(glob)**/docs/decisions/INDEX.md",
            "llms.txt",
            "llms-full.txt",
            ":(glob)**/__pycache__/**",
            *inert_specs,
        ]
        _tree_git(top, ["rm", "-r", "--cached", "-q", "--ignore-unmatch", "--", *exclusions], env)
        return _tree_git(top, ["write-tree"], env) or None
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _runs_file(repo_root: str) -> str:
    return os.path.join(repo.diagnostics_dir(repo_root), TEST_RUNS_FILENAME)


def load_runs(repo_root: str) -> List[Dict[str, Any]]:
    """Recorded runs, oldest first."""
    path = _runs_file(repo_root)
    try:
        data = json.loads(textio.read_text(path, strict=False)) if os.path.isfile(path) else []
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    return [r for r in data if isinstance(r, dict)] if isinstance(data, list) else []


#: Runs that are recorded but never stand for a run of the tree: `--doc` runs and runs of a
#: target, `-k` or `--unit` [debt--gates-drop-command-parsing].
MODE_DOC: str = "doc"
MODE_TARGETED: str = "targeted"


def now_iso() -> str:
    """UTC time with microseconds, the format of `started` and of the activity trace."""
    return datetime.now(timezone.utc).isoformat()


def parse_time(value: Any) -> Optional[datetime]:
    """An ISO timestamp as an aware UTC datetime; None when absent or unreadable."""
    if not isinstance(value, str) or not value:
        return None
    text = value[:-1] + "+00:00" if value.endswith("Z") else value
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def run_started(run: Dict[str, Any]) -> Optional[datetime]:
    """When a recorded run started (older records carry only `ts`, taken at its end)."""
    return parse_time(run.get("started")) or parse_time(run.get("ts"))


def context_roots(*starts: str) -> List[str]:
    """Each start and the contexts above it: a delegated member run records in its own root."""
    roots: List[str] = []
    for start in starts:
        if not start:
            continue
        roots.append(start)
        found = repo.find_context(os.path.dirname(os.path.abspath(start)))
        hops = 0
        while found and hops < 8:
            roots.append(found[0])
            found = repo.find_context(os.path.dirname(found[0]))
            hops += 1
    return roots


def runs_since(roots: List[str], since: Optional[datetime]) -> List[Dict[str, Any]]:
    """Runs recorded in any of `roots` that started after `since`, oldest first.

    Strictly after: the clock may give a run and an edit the same reading (about 15 ms on
    Windows), and a run that may have started before the edit does not count.
    """
    seen: List[str] = []
    found: List[Dict[str, Any]] = []
    for root in roots:
        norm = os.path.normcase(os.path.abspath(root))
        if norm in seen:
            continue
        seen.append(norm)
        for run in load_runs(root):
            started = run_started(run)
            if started is not None and (since is None or started > since):
                found.append(run)
    found.sort(key=lambda r: run_started(r) or datetime.min.replace(tzinfo=timezone.utc))
    return found


def covers_run(run_mode: str, run_scope: str, req_mode: str, req_scope: str) -> bool:
    """True when a test run with run_mode/run_scope satisfies a request for req_mode/req_scope.

    A `doc` or `targeted` run never does: it is not a run of the tree.
    """
    if run_mode in (MODE_DOC, MODE_TARGETED):
        return False
    if run_mode == "full":
        return True
    if req_mode == "full":
        return False
    if req_mode == "scoped":
        return run_mode == "scoped" and run_scope == req_scope
    if req_mode == "affected":
        return run_mode == "affected"
    return False


def record_run(repo_root: str, ok: bool, tree: Optional[str], source: str,
               mode: str = "full", scope: str = "", started: Optional[str] = None) -> None:
    """Remember a test run and the tree it ran on (machine-local diagnostics).

    `started` is taken before the run, where the tree is hashed: the Stop gate compares it
    with the last edit.
    """
    runs = load_runs(repo_root)
    runs.append({
        "tree_hash": tree,
        "ok": bool(ok),
        "source": source,
        "mode": mode,
        "scope": scope,
        "started": started or now_iso(),
        "ts": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    })
    try:
        repo.ensure_diagnostics_dir(repo_root)
        textio.write_text(_runs_file(repo_root), json.dumps(runs[-MAX_RUNS:], indent=2) + "\n", newline="\n")
    except OSError:
        pass


def green_run_for(repo_root: str, tree: Optional[str],
                  mode: str = "full", scope: str = "") -> Optional[Dict[str, Any]]:
    """The last run satisfying coverage on this tree, when it was green; else None."""
    if not tree:
        return None
    runs = load_runs(repo_root)
    last = next(
        (
            r for r in reversed(runs)
            if r.get("tree_hash") == tree
            and covers_run(r.get("mode") or "full", r.get("scope") or "", mode, scope)
        ),
        None,
    )
    return last if last and last.get("ok") else None


def baseline_note(repo_root: str) -> str:
    """The HEAD test baseline message for a failing test run or gate."""
    head_tree = head_tree_hash(repo_root)
    if head_tree:
        runs = load_runs(repo_root)
        last_head_run = next((r for r in reversed(runs) if r.get("tree_hash") == head_tree), None)
        if last_head_run:
            ts = last_head_run.get("ts", "")
            source = last_head_run.get("source", "")
            meta = f"{ts}, {source}" if (ts and source) else (ts or source or "unknown")
            if not last_head_run.get("ok"):
                return (
                    f"[Baseline] The suite already failed at HEAD ({meta}): failures in code this "
                    "issue did not touch are pre-existing. Report them to the user and file an issue; do not "
                    "fix them under this issue; bypass (-n --reason) only after the user's reply."
                )
            else:
                return (
                    f"[Baseline] The suite passed at HEAD ({meta}): the failures come from the "
                    "working-tree changes."
                )
    return (
        "[Baseline] No recorded run at HEAD. If the failures are in code this issue did not touch, "
        "report them before changing anything; never edit tests to make them pass. Tip: run 'along test' "
        "on a clean tree before editing to get a baseline."
    )

