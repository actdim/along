"""
alongkit.gitgates - runtime-agnostic gate enforcement through git hooks and CI.

Runtime gates (PreToolUse/Stop) only exist inside agent runtimes that load Along's
hooks. Humans, CI bots, Cowork, Cursor and every other runtime bypass them. This module
runs the commit-time subset of the catalogue - every gate declaring `git` or `ci` in its
`enforcement` list (`default_gates.yaml`) - against what git is about to record:

- `pre-commit`   staged diff: typography, conflict markers, anti-stub on added lines;
                 projection freshness of staged `.along/` boards.
- `commit-msg`   message file: issue binding, AI co-author trailers.
- `--ci`         a commit range: both of the above per commit / per range diff, plus
                 projection freshness of the checked-out tree and link integrity.
- both           entity reference integrity (`validate_entities` on the staged / checked-out
                 `.along/` against HEAD / the range base; only newly introduced problems
                 block) whenever the change touches an entity file;
                 repository-state gates (`alongkit.repochecks`: filenames, exports, code
                 fences, portable links, stable entry point, secrets) over the staged
                 files (pre-commit) or every tracked file (CI);
                 rule pack integrity (`.along/rules/**/*.md` matches its managed header hash).

Patterns come from the gate catalogue so runtime, git and CI can never disagree.
Checks are read-only: projections are recompiled in a throwaway snapshot, never in the
working tree. Git hooks are installed only by `along hooks install --git`, never by
default (ADR-2026-09-29--opt-in-git-hooks-supersede-zero-git-hooks).
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along gates check --help   (or: python scripts/along_exec.py gates check --help)"
    )

import os
import re
import shutil
import stat
import sys
import tempfile
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from . import proc, repo

HOOK_NAMES: Tuple[str, ...] = ("pre-commit", "commit-msg")
HOOK_MARKER = "# along-git-hook:"
CHAINED_SUFFIX = ".pre-along"

#: Commit subjects that never carry an issue binding.
EXEMPT_SUBJECT_RE = re.compile(r"^(release: |Merge |Revert \"|fixup! |squash! |amend! |chore\(along\):)")

_HUNK_RE = re.compile(r"^@@ -\d+(?:,\d+)? \+(\d+)(?:,\d+)? @@")


@dataclass(frozen=True)
class Violation:
    gate: str        # canonical catalogue id, e.g. "typography"
    location: str    # "path:line", "commit <sha>", "message"
    message: str

    def render(self) -> str:
        return f"[gate: {self.gate.replace('_', '-')}] {self.location}: {self.message}"


# ---------------------------------------------------------------------------
# Catalogue access
# ---------------------------------------------------------------------------

def _definitions(layer: str):
    from .hooks.declarative import DEFAULT_GATES_FILE, load_gate_definitions
    return {d.id: d for d in load_gate_definitions(DEFAULT_GATES_FILE) if layer in d.enforcement}


def _rule_pattern(definitions, gate_id: str) -> Optional[re.Pattern]:
    defn = definitions.get(gate_id)
    if not defn:
        return None
    return next((r.pattern for r in defn.rules if r.pattern is not None), None)


def enforcement_matrix() -> Dict[str, List[str]]:
    """`{gate id: [layers]}` for every catalogue gate (for `along hook verify`)."""
    from .hooks.declarative import DEFAULT_GATES_FILE, load_gate_definitions
    return {d.id: list(d.enforcement) for d in load_gate_definitions(DEFAULT_GATES_FILE)}


# ---------------------------------------------------------------------------
# Diff parsing
# ---------------------------------------------------------------------------

def added_lines(diff_text: str) -> Dict[str, List[Tuple[int, str]]]:
    """`{path: [(new line number, text)]}` for every line a unified diff adds."""
    result: Dict[str, List[Tuple[int, str]]] = {}
    current: Optional[str] = None
    lineno = 0
    for line in diff_text.splitlines():
        if line.startswith("+++ "):
            target = line[4:].strip()
            current = None if target == "/dev/null" else (target[2:] if target.startswith("b/") else target)
            continue
        if line.startswith("--- ") or line.startswith("diff --git"):
            continue
        hunk = _HUNK_RE.match(line)
        if hunk:
            lineno = int(hunk.group(1))
            continue
        if current is None:
            continue
        if line.startswith("+"):
            result.setdefault(current, []).append((lineno, line[1:]))
            lineno += 1
        elif line.startswith(" "):
            lineno += 1
    return result


def _typography_governed(path: str, ignore_patterns: Sequence[str]) -> bool:
    from . import sanitizer
    norm = path.replace("\\", "/")
    if any(seg in sanitizer.LOCALIZED_DIRS for seg in norm.split("/")):
        return False
    if not norm.lower().endswith(sanitizer.DEFAULT_SUFFIXES):
        return False
    return not sanitizer.matches_exclude(norm, ignore_patterns)


def check_diff(diff_text: str, repo_root: str, layer: str = "git") -> List[Violation]:
    """Typography, conflict markers and anti-stub on the lines a diff ADDS.

    Only added lines count, so pre-existing debt elsewhere in a file never blocks a commit.
    """
    from . import sanitizer, typography
    from .hooks.predicates import find_added_conflict_markers

    definitions = _definitions(layer)
    violations: List[Violation] = []

    if "commit_no_conflict_markers" in definitions:
        for hit in find_added_conflict_markers(diff_text):
            path, _, marker = hit.partition(": ")
            violations.append(Violation("commit_no_conflict_markers", path,
                                        f"unresolved conflict marker '{marker}'"))

    added = added_lines(diff_text)
    stub_re = _rule_pattern(definitions, "anti_stub_injection")
    ignore = sanitizer.load_ignore_patterns(repo_root) if repo_root else []
    for path, lines in sorted(added.items()):
        for lineno, text in lines:
            if stub_re is not None and stub_re.search(text):
                violations.append(Violation("anti_stub_injection", f"{path}:{lineno}",
                                            "truncation placeholder / code skeleton stub"))
        if "typography" in definitions and _typography_governed(path, ignore):
            for lineno, text in lines:
                hits = typography.findings(text)
                if hits:
                    names = sorted({typography.name_of(ch) for _, _, ch in hits})
                    violations.append(Violation("typography", f"{path}:{lineno}",
                                                "forbidden non-ASCII typography: " + ", ".join(names)))
    return violations


# ---------------------------------------------------------------------------
# Commit messages
# ---------------------------------------------------------------------------

def _message_body(text: str) -> str:
    """Drop git's comment lines (the commit template) from a message file."""
    return "\n".join(line for line in text.splitlines() if not line.startswith("#")).strip()


def check_message(text: str, repo_root: Optional[str], layer: str = "git",
                  location: str = "message") -> List[Violation]:
    from . import attribution

    definitions = _definitions(layer)
    body = _message_body(text)
    violations: List[Violation] = []
    if not body:
        return violations
    subject = body.splitlines()[0]

    binding = _rule_pattern(definitions, "commit_issue_binding")
    if binding is not None and not EXEMPT_SUBJECT_RE.match(subject) and not binding.search(body):
        violations.append(Violation(
            "commit_issue_binding", location,
            "message does not bind an issue: add '(refs #<slug>)' or '[<type>--<slug>]' (use /along-commit)"))

    if "commit_no_ai_coauthor" in definitions and not attribution.allow_ai_coauthor(repo_root):
        trailer = attribution.find_ai_coauthor(body)
        if trailer:
            violations.append(Violation("commit_no_ai_coauthor", location,
                                        f"AI co-author trailer '{trailer[:80]}'"))
    return violations


# ---------------------------------------------------------------------------
# Projection freshness
# ---------------------------------------------------------------------------

_SNAPSHOT_IGNORE = shutil.ignore_patterns(".session", "worktrees", ".migration-backup",
                                          "diagnostics", "*.lock")


def along_roots(paths: Iterable[str]) -> List[str]:
    """Context roots (relative, "" for the repo root) of every `.along/` in `paths`."""
    roots = set()
    for path in paths:
        parts = path.replace("\\", "/").split("/")
        if ".along" in parts:
            roots.add("/".join(parts[:parts.index(".along")]))
    return sorted(roots)


def _is_along_under_roots(path: str, roots: Sequence[str]) -> bool:
    """True when `path` is inside a `.along/` directory at or nested below any root in `roots`."""
    norm = path.replace("\\", "/")
    if not (norm.startswith(".along/") or "/.along/" in norm):
        return False
    for root in roots:
        r = root.replace("\\", "/").strip("/")
        if not r:
            return True
        if norm.startswith(f"{r}/.along/") or (norm.startswith(f"{r}/") and "/.along/" in norm[len(r):]):
            return True
    return False


def _nested_repo_contexts(repo_root: str, roots: Sequence[str]) -> List[str]:
    """POSIX repo-relative agent contexts inside a nested git repo under `roots`."""
    repo_abs = os.path.abspath(repo_root)
    repo_norm = os.path.normcase(repo_abs)
    found: set[str] = set()
    for root in roots:
        norm_root = root.replace("\\", "/").strip("/")
        if norm_root == ".":
            norm_root = ""
        base_dir = os.path.join(repo_abs, *norm_root.split("/")) if norm_root else repo_abs
        if not os.path.isdir(base_dir):
            continue
        for ctx in repo.find_agent_contexts(base_dir):
            ctx_abs = os.path.abspath(ctx)
            cur = ctx_abs
            in_nested = False
            while os.path.normcase(cur) != repo_norm:
                if os.path.exists(os.path.join(cur, ".git")):
                    in_nested = True
                    break
                parent = os.path.dirname(cur)
                if parent == cur:
                    break
                cur = parent
            if in_nested:
                rel = repo.canonical_relpath(ctx_abs, repo_abs)
                if rel and rel != ".":
                    found.add(rel.replace("\\", "/").strip("/"))
    return sorted(found)


def _overlay_nested_issue_trees(repo_root: str, roots: Sequence[str], dest: str) -> None:
    """Copy `.along/ISSUES` from nested git repo contexts into an index snapshot."""
    for ctx in _nested_repo_contexts(repo_root, roots):
        rel_parts = ctx.split("/")
        src = os.path.join(repo_root, *rel_parts, ".along", "ISSUES")
        dst_along = os.path.join(dest, *rel_parts, ".along")
        if os.path.isdir(src) and not os.path.exists(dst_along):
            shutil.copytree(src, os.path.join(dst_along, "ISSUES"), ignore=_SNAPSHOT_IGNORE)


def _snapshot_from_index(repo_root: str, roots: Sequence[str], dest: str) -> None:
    if not roots:
        return
    listing = proc.run_capture(["git", "ls-files", "-z"], cwd=repo_root, check=False)
    files = [f for f in listing.stdout.split("\0") if f and _is_along_under_roots(f, roots)]
    if not files:
        return
    prefix = dest.replace("\\", "/").rstrip("/") + "/"
    proc.run_capture(["git", "checkout-index", "--stdin", "-z", "-f", f"--prefix={prefix}"],
                     cwd=repo_root, stdin_text="\0".join(files) + "\0", check=False)
    _overlay_nested_issue_trees(repo_root, roots, dest)


def sync_index_projections(repo_root: str, roots: Sequence[str]) -> List[str]:
    """Recompile tracked `.along/` projections inside a clean index snapshot and stage updated blobs.

    Never reads or mutates untracked or unstaged working-tree files.
    """
    if not roots:
        return []
    from . import entities

    listing = proc.run_capture(["git", "ls-files", "-z"], cwd=repo_root, check=False)
    along_files = [
        f for f in listing.stdout.split("\0")
        if f and (f.startswith(".along/") or "/.along/" in f)
    ]
    if not along_files:
        return []

    updated: List[str] = []
    idx_read = _index_reader(repo_root)
    tmp = tempfile.mkdtemp(prefix="along-idx-sync-")
    try:
        prefix = tmp.replace("\\", "/").rstrip("/") + "/"
        proc.run_capture(
            ["git", "checkout-index", "--stdin", "-z", "-f", f"--prefix={prefix}"],
            cwd=repo_root,
            stdin_text="\0".join(along_files) + "\0",
            check=False,
        )
        _overlay_nested_issue_trees(repo_root, roots, tmp)
        for root in roots:
            ctx = os.path.join(tmp, root) if root else tmp
            sdir = os.path.join(ctx, ".along")
            if not os.path.isdir(sdir):
                continue
            rel_prefix = (root + "/" if root else "") + ".along/"
            targets: List[str] = []
            if os.path.isdir(os.path.join(sdir, "ISSUES")) and os.path.isfile(os.path.join(sdir, "ISSUES.md")):
                targets.append("ISSUES.md")
            if os.path.isdir(os.path.join(sdir, "DECISIONS")):
                if os.path.isfile(os.path.join(sdir, "DECISIONS.md")):
                    targets.append("DECISIONS.md")
                if os.path.isfile(os.path.join(sdir, "CONSTRAINTS.md")):
                    targets.append("CONSTRAINTS.md")
            if not targets:
                continue

            if "ISSUES.md" in targets:
                entities.sync_issues_board(ctx)
            if "DECISIONS.md" in targets or "CONSTRAINTS.md" in targets:
                entities.compile_decisions_board(ctx)
                entities.sync_constraints(ctx)

            for name in targets:
                rel_proj = rel_prefix + name
                current_idx = idx_read(rel_proj)
                fresh_text = _read_or_empty(os.path.join(sdir, name))
                if current_idx is None or fresh_text is None:
                    continue
                idx_has_crlf = _index_has_crlf(repo_root, rel_proj)
                if _norm(current_idx) != _norm(fresh_text) or idx_has_crlf:
                    lf_text = fresh_text.replace("\r\n", "\n")
                    hashed = proc.run_capture(
                        ["git", "hash-object", "-w", "--path", rel_proj, "--stdin"],
                        cwd=repo_root,
                        stdin_bytes=lf_text.encode("utf-8"),
                        check=True,
                    )
                    blob_sha = hashed.out.strip()
                    proc.run_capture(
                        ["git", "update-index", "--add", "--cacheinfo", f"100644,{blob_sha},{rel_proj}"],
                        cwd=repo_root,
                        check=True,
                    )
                    updated.append(rel_proj)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return updated


def _snapshot_from_tree(repo_root: str, roots: Sequence[str], dest: str) -> None:
    seen = set()
    for root in roots:
        norm_root = root.replace("\\", "/").strip("/")
        if norm_root == ".":
            norm_root = ""
        base_dir = os.path.join(repo_root, norm_root) if norm_root else repo_root
        candidates = [norm_root]
        if os.path.isdir(base_dir):
            for ctx in repo.find_agent_contexts(base_dir):
                rel = repo.canonical_relpath(ctx, repo_root)
                rel = "" if rel == "." else rel.replace("\\", "/").strip("/")
                candidates.append(rel)
        for rel in candidates:
            if rel in seen:
                continue
            seen.add(rel)
            src = os.path.join(repo_root, rel, ".along") if rel else os.path.join(repo_root, ".along")
            dst = os.path.join(dest, rel, ".along") if rel else os.path.join(dest, ".along")
            if os.path.isdir(src) and not os.path.exists(dst):
                shutil.copytree(src, dst, ignore=_SNAPSHOT_IGNORE)


def _index_has_crlf(repo_root: str, rel_path: str) -> bool:
    """Return True when an LF-policy index entry currently holds a CRLF blob (`i/crlf`)."""
    from . import textio
    if textio.newline_for_path(rel_path) != "\n":
        return False
    res = proc.run_capture(["git", "ls-files", "--eol", "--", rel_path], cwd=repo_root, check=False)
    if not res.ok:
        return False
    for line in (res.stdout or "").splitlines():
        if "\t" not in line:
            continue
        meta = line.split("\t", 1)[0].split()
        if meta and meta[0] == "i/crlf":
            return True
    return False


def _norm(text: str) -> str:
    return text.replace("\r\n", "\n").strip()


def _read_or_empty(path: str) -> Optional[str]:
    from . import textio
    return textio.read_text(path, strict=False) if os.path.isfile(path) else None


def stale_projections(snapshot_root: str, roots: Sequence[str]) -> List[str]:
    """Recompile boards inside `snapshot_root` and list those that differed (relative)."""
    from . import entities

    stale: List[str] = []
    for root in roots:
        ctx = os.path.join(snapshot_root, root)
        sdir = os.path.join(ctx, ".along")
        if not os.path.isdir(sdir):
            continue
        rel = (root + "/" if root else "") + ".along/"
        targets = ["ISSUES.md"] if os.path.isdir(os.path.join(sdir, "ISSUES")) else []
        if os.path.isdir(os.path.join(sdir, "DECISIONS")):
            targets += ["DECISIONS.md", "CONSTRAINTS.md"]
        before = {name: _read_or_empty(os.path.join(sdir, name)) for name in targets}
        if "ISSUES.md" in targets:
            entities.sync_issues_board(ctx)
        if "DECISIONS.md" in targets:
            entities.compile_decisions_board(ctx)
            entities.sync_constraints(ctx)
        for name in targets:
            after = _read_or_empty(os.path.join(sdir, name))
            if before[name] is not None and _norm(before[name]) != _norm(after or ""):
                stale.append(rel + name)
    return stale


def check_projections(repo_root: str, roots: Sequence[str], source: str) -> List[Violation]:
    """`source` is "index" (pre-commit) or "tree" (CI checkout)."""
    if not roots or "projection_protection" not in _definitions("git" if source == "index" else "ci"):
        return []
    tmp = tempfile.mkdtemp(prefix="along-gates-")
    try:
        if source == "index":
            _snapshot_from_index(repo_root, roots, tmp)
        else:
            _snapshot_from_tree(repo_root, roots, tmp)
        stale = stale_projections(tmp, roots)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [Violation("projection_protection", path,
                      "projection does not match a fresh compile of its entity files; run "
                      "`along issue sync` / `along decision sync` (or `along git sync`) and stage it")
            for path in stale]


# ---------------------------------------------------------------------------
# Entry points
# ---------------------------------------------------------------------------

def _git_out(repo_root: str, *args: str) -> str:
    result = proc.run_capture(["git", *args], cwd=repo_root, check=False)
    return result.stdout if result.ok else ""


REPO_CHECK_PREFIX = "alongkit.repochecks."


def _tree_reader(repo_root: str):
    def read(path: str) -> Optional[str]:
        try:
            with open(os.path.join(repo_root, path), "r", encoding="utf-8", errors="replace") as fh:
                return fh.read()
        except OSError:
            return None
    return read


def _index_reader(repo_root: str):
    def read(path: str) -> Optional[str]:
        result = proc.run_capture(["git", "show", f":{path}"], cwd=repo_root, check=False)
        return result.stdout if result.ok else None
    return read


def check_repo_state(repo_root: str, paths: Sequence[str], layer: str, read) -> List[Violation]:
    """Run every `alongkit.repochecks` gate enforced at `layer` over `paths`."""
    from . import repochecks
    violations: List[Violation] = []
    paths = [p.replace("\\", "/") for p in paths if p]
    for gate_id, defn in _definitions(layer).items():
        for rule in defn.rules:
            handler = rule.handler_name or ""
            if not handler.startswith(REPO_CHECK_PREFIX):
                continue
            check = getattr(repochecks, handler[len(REPO_CHECK_PREFIX):])
            for location, message in check(paths, read, defn.options):
                violations.append(Violation(gate_id, location, message))
    return violations


RULE_PACK_GATE = "rule_pack_protection"


def check_rule_packs(paths: Sequence[str], layer: str, read) -> List[Violation]:
    """[gate: rule-pack-protection] at git / ci: rule packs in `paths` are pristine.

    The gate's catalogue rule is the runtime predicate, so `check_repo_state` does not pick
    it up; the commit-time check is `repochecks.check_rule_pack_integrity`.
    """
    from . import repochecks
    defn = _definitions(layer).get(RULE_PACK_GATE)
    if defn is None:
        return []
    paths = [p.replace("\\", "/") for p in paths if p]
    return [Violation(RULE_PACK_GATE, location, message)
            for location, message in repochecks.check_rule_pack_integrity(paths, read, defn.options)]


DOC_ROUTING_GATE = "doc_routing_compliance"


def check_doc_routing(paths: Sequence[str], layer: str, read) -> List[Violation]:
    """[gate: doc-routing-compliance] at git / ci: README.md overview, AGENTS.md links to docs/."""
    from . import repochecks
    defn = _definitions(layer).get(DOC_ROUTING_GATE)
    if defn is None:
        return []
    paths = [p.replace("\\", "/") for p in paths if p]
    return [Violation(DOC_ROUTING_GATE, location, message)
            for location, message in repochecks.check_doc_routing_compliance(paths, read, defn.options)]


PROVENANCE_DRIFT_GATE = "provenance_drift"


def check_provenance(repo_root: str, changed: Sequence[str], layer: str, read) -> List[Violation]:
    """[gate: provenance-drift] at git / ci: staged edits to tracked sources match topic hashes."""
    defn = _definitions(layer).get(PROVENANCE_DRIFT_GATE)
    if defn is None:
        return []
    from . import provenance
    drifted = provenance.drift_for(repo_root, changed, read=read)
    violations: List[Violation] = []
    for topic_rel, src_rel, rec_hash, actual_hash in drifted:
        actual_str = actual_hash[:8] if actual_hash else "deleted"
        rec_str = rec_hash[:8] if rec_hash else "none"
        violations.append(Violation(
            PROVENANCE_DRIFT_GATE,
            topic_rel,
            f"tracked source '{src_rel}' content changed (recorded {rec_str}, actual {actual_str}). "
            f"Settle with: along kb-sync --accept-drift {topic_rel} {src_rel} --reviewed "
            f"(or --no-doc-impact \"<reason>\")",
        ))
    return violations


ENTITY_GATE = "entity_reference_integrity"
ENTITY_SUBDIRS: Tuple[str, ...] = ("ISSUES", "MILESTONES", "DECISIONS", "SESSIONS")


def touches_entities(paths: Iterable[str]) -> bool:
    """True when any path is a canonical entity file under some `.along/<entity dir>/`."""
    from .entities.vocabulary import is_canonical_entity_path
    for path in paths:
        if is_canonical_entity_path(path):
            return True
    return False


def _snapshot_from_commit(repo_root: str, commit: str, roots: Sequence[str], dest: str,
                          specs: Optional[Sequence[str]] = None) -> None:
    import tarfile
    specs = list(specs) if specs is not None else [f"{r}/.along" if r else ".along" for r in roots]
    if not specs:
        return
    archive = os.path.join(dest, ".along-snapshot.tar")
    result = proc.run_capture(["git", "archive", "--format=tar", "-o", archive, commit, "--", *specs],
                              cwd=repo_root, check=False)
    if not result.ok or not os.path.isfile(archive):
        return
    with tarfile.open(archive) as tar:
        members = [m for m in tar.getmembers() if m.isfile() or m.isdir()]
        safe = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        tar.extractall(dest, members=members, **safe)
    os.remove(archive)


def outer_context_keys(repo_top: str) -> Tuple[set, Optional[set]]:
    """(keys, outermost keys) of the working-tree contexts enclosing the git top `repo_top`.

    A snapshot holds only the repository's own `.along/` dirs; a submodule's umbrella issue
    lives above it, so its keys come from the working tree. (set(), None) without one.
    [bug--cross-context-parent-dangling]
    """
    from . import entities
    keys: set = set()
    outer = entities.ancestor_contexts(repo_top)
    for _owner, sdir in outer:
        entities._context_entity_keys(sdir, keys)
    root_keys: Optional[set] = None
    if outer:
        root_keys = set()
        entities._context_entity_keys(outer[-1][1], root_keys)
    return keys, root_keys


def entity_problems(snapshot_root: str, roots: Sequence[str], outer: Optional[Tuple[set, Optional[set]]] = None) -> set:
    """{(location, message)} from `validate_entities` over every context in a snapshot.

    `outer` is `outer_context_keys` of the real repository: contexts above the git top.
    """
    from . import entities
    outer_keys, outer_root = outer if outer else (set(), None)
    problems = set()
    for root in roots:
        ctx = os.path.join(snapshot_root, root)
        if not os.path.isdir(os.path.join(ctx, ".along")):
            continue
        prefix = root + "/" if root else ""
        result = entities.validate_entities(ctx, outer_keys=outer_keys, outer_root_keys=outer_root)
        for rel, message in result["errors"]:
            if entities.is_integrity_error(message):
                problems.add((prefix + rel.replace("\\", "/"), message))
    return problems


def _entity_snapshot(repo_root: str, roots: Sequence[str], source: str) -> set:
    tmp = tempfile.mkdtemp(prefix="along-entities-")
    try:
        # A `.git` marker bounds the ancestor-context walk to the snapshot.
        os.makedirs(os.path.join(tmp, ".git"), exist_ok=True)
        if source == "index":
            _snapshot_from_index(repo_root, roots, tmp)
        elif source == "tree":
            _snapshot_from_tree(repo_root, roots, tmp)
        elif source:
            _snapshot_from_commit(repo_root, source, roots, tmp)
        top = _git_out(repo_root, "rev-parse", "--show-toplevel").strip() or repo_root
        return entity_problems(tmp, roots, outer_context_keys(os.path.abspath(top)))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _entity_dirs_at(repo_root: str, commit: str) -> Optional[List[str]]:
    """Every `<ctx>/.along/<entity dir>` tracked at `commit` (None when git cannot say)."""
    result = proc.run_capture(["git", "ls-tree", "-r", "--name-only", "-z", commit], cwd=repo_root,
                              check=False)
    if not result.ok:
        return None
    dirs = set()
    for path in result.stdout.split("\0"):
        parts = path.split("/")
        if ".along" in parts:
            idx = parts.index(".along")
            if len(parts) > idx + 2 and parts[idx + 1] in ENTITY_SUBDIRS:
                dirs.add("/".join(parts[:idx + 2]))
    return sorted(dirs)


def tracked_diagnostics(repo_root: str) -> List[str]:
    """Tracked files under any `.along/diagnostics/` below `repo_root`, relative POSIX paths.

    Empty outside git. Per-machine runtime state that only lingers in the index because it
    was committed before the directory ignored itself. See [bug--diagnostics-files-stay-tracked].
    """
    from .repochecks import is_diagnostics_path
    listing = _git_out(repo_root, "ls-files", "-z")
    return sorted(p for p in listing.split("\0") if p and is_diagnostics_path(p))


def untrack_diagnostics(repo_root: str, dry_run: bool = False) -> List[str]:
    """Remove tracked diagnostics from the index (`git rm --cached`); files stay on disk.

    Returns the paths untracked (or that would be, with `dry_run`). Idempotent: a second
    run finds nothing. The removal is staged, so the next commit records it.
    """
    paths = tracked_diagnostics(repo_root)
    if paths and not dry_run:
        result = proc.run_capture(["git", "rm", "--cached", "-q", "--", *paths], cwd=repo_root,
                                  check=False)
        if not result.ok:
            return []
    return paths


def baseline_entity_problems(repo_root: str, base: str = "HEAD") -> Optional[set]:
    """Integrity problems of the `repo_root` context at commit `base`, as {(location, message)}.

    Locations are POSIX paths relative to `repo_root`, the shape `gates.entity_integrity_errors`
    prints. The snapshot holds the entity dirs of every `.along/` in the commit, so ancestor
    and nested contexts resolve as they do on disk. None when `base` does not resolve (no
    commit yet) or git is unavailable. [bug--entity-gate-blocks-preexisting-problems]
    """
    from . import entities
    real_root = os.path.realpath(os.path.abspath(repo_root))
    top = _git_out(real_root, "rev-parse", "--show-toplevel").strip()
    if not top or not _git_out(real_root, "rev-parse", "--verify", "-q", base).strip():
        return None
    real_top = os.path.realpath(os.path.abspath(top))
    prefix = repo.canonical_relpath(real_root, real_top)
    prefix = "" if prefix == "." else prefix
    dirs = _entity_dirs_at(real_top, base)
    if dirs is None:
        return None
    tmp = tempfile.mkdtemp(prefix="along-entities-base-")
    try:
        os.makedirs(os.path.join(tmp, ".git"), exist_ok=True)
        _snapshot_from_commit(real_top, base, [], tmp, specs=dirs)
        ctx = os.path.join(tmp, prefix) if prefix else tmp
        if not os.path.isdir(os.path.join(ctx, ".along")):
            return set()
        outer_keys, outer_root = outer_context_keys(real_top)
        result = entities.validate_entities(ctx, outer_keys=outer_keys, outer_root_keys=outer_root)
        return {(rel.replace("\\", "/"), message)
                for rel, message in result["errors"]
                if entities.is_integrity_error(message)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _entity_exists_on_disk(repo_root: str, ref: str) -> bool:
    """Check if an entity referenced by `ref` exists as a file on physical disk."""
    if not ref:
        return False
    from . import entities, repo
    qualifier, clean = entities._ref_key(ref)

    search_dirs = []
    if qualifier == entities.ROOT_QUALIFIER:
        root_dir = repo.find_repo_root(repo_root) or repo_root
        along_d = os.path.join(root_dir, ".along")
        if os.path.isdir(along_d):
            search_dirs.append(along_d)
    elif qualifier:
        sub_dir = os.path.join(repo_root, qualifier, ".along")
        if os.path.isdir(sub_dir):
            search_dirs.append(sub_dir)
    else:
        along_d = os.path.join(repo_root, ".along")
        if os.path.isdir(along_d):
            search_dirs.append(along_d)
        for anc in entities.ancestor_contexts(repo_root):
            search_dirs.append(os.path.join(anc, ".along"))
        for desc in repo.find_agent_contexts(repo_root):
            if os.path.abspath(desc) != os.path.abspath(repo_root):
                search_dirs.append(os.path.join(desc, ".along"))

    keys: set = set()
    for ad in search_dirs:
        entities._context_entity_keys(ad, keys)

    if clean in keys:
        return True
    _, slug = entities.parse_key(clean)
    if slug in keys:
        return True
    return False


def check_entity_references(repo_root: str, changed: Sequence[str], layer: str, source: str,
                            base: Optional[str]) -> List[Violation]:
    """[gate: entity-reference-integrity] problems the change introduces.

    Validates the entity graph of `source` ("index" or "tree") and of the `base` commit;
    only problems absent at `base` block. Pre-existing ones are printed as a notice so an
    old defect elsewhere never blocks an unrelated commit. Runs only when `changed`
    touches an entity file (deleting one counts).
    """
    if not touches_entities(changed) or ENTITY_GATE not in _definitions(layer):
        return []
    listing = (_git_out(repo_root, "ls-files", "-z").split("\0") if source == "index"
               else [p for p in changed if p])
    roots = sorted(set(along_roots(listing)) | set(along_roots(changed))
                   | ({""} if os.path.isdir(os.path.join(repo_root, ".along")) else set()))
    after = _entity_snapshot(repo_root, roots, source)
    before = _entity_snapshot(repo_root, roots, base) if base else set()
    old = sorted(after & before)
    if old:
        print(f"[Along gates] entity-reference-integrity: {len(old)} pre-existing problem(s), "
              "not blocking:", file=sys.stderr)
        for location, message in old[:10]:
            print(f"  {location}: {message}", file=sys.stderr)

    violations = []
    for location, message in sorted(after - before):
        m = re.search(r"dangling (?:[a-zA-Z0-9_.]+\s+)?reference:\s*'([^']+)'", message)
        if m:
            ref = m.group(1)
            if _entity_exists_on_disk(repo_root, ref):
                violations.append(Violation(
                    ENTITY_GATE,
                    location,
                    f"Entity '{ref}' exists on disk but is not staged/tracked in git. Stage it via 'git add' in this commit.",
                ))
                continue
        violations.append(Violation(
            ENTITY_GATE,
            location,
            message + " (fix it, or use `along issue rename` / `along issue supersede` "
                      "instead of deleting a referenced entity)",
        ))
    return violations


SESSION_RECORD_GATE = "session_record_append_only"
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,\d+)? @@")


def record_line_numbers(text: str) -> set:
    """1-based line numbers inside `## Blackboard Record` sections of a session log.

    A record runs from its heading to the next level-2 heading that is not another record;
    headings inside code fences do not end it.
    """
    inside, fence, lines = False, False, set()
    for number, line in enumerate(text.splitlines(), start=1):
        if inside and line.lstrip().startswith(("```", "~~~")):
            fence = not fence
        if not fence and line.startswith("## "):
            inside = line.startswith("## Blackboard Record")
        if inside:
            lines.add(number)
    return lines


def removed_line_numbers(diff_text: str) -> List[int]:
    """Old-side line numbers a `-U0` diff of one file removes or rewrites."""
    removed: List[int] = []
    for line in diff_text.splitlines():
        m = _HUNK.match(line)
        if m:
            start, count = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            removed.extend(range(start, start + count))
    return removed


_SESSION_BYPASS_GATES = ("pre-commit", "session_record_append_only", "session_deletion", "all")


def _is_session_change_authorized(repo_root: str, base: str, target: str, path: str) -> bool:
    """True when a commit modifying `path` in `base..target` carries an authorized Along-Bypass."""
    return _is_change_authorized(repo_root, base, target, path, _SESSION_BYPASS_GATES)


def _is_change_authorized(repo_root: str, base: str, target: str, path: str,
                          gates: Sequence[str]) -> bool:
    """True when a commit touching `path` in `base..target` carries an Along-Bypass for one of
    `gates`, or names a consolidation / migration (subproject moves)."""
    log_out = _git_out(repo_root, "log", f"{base}..{target}", "--format=%B%x00", "--", path)
    for msg in log_out.split("\0"):
        if not msg.strip():
            continue
        for line in msg.splitlines():
            line_str = line.strip()
            if line_str.startswith("Along-Bypass:"):
                payload = line_str[len("Along-Bypass:"):].strip()
                parts = [p.strip() for p in payload.split(";")]
                gate = parts[0] if parts else ""
                reason = parts[2] if len(parts) > 2 else (parts[1] if len(parts) > 1 else "")
                if gate in gates:
                    return True
                if any(w in reason.lower() for w in ("consolidate", "subproject", "migration", "retire")):
                    return True
        subj = msg.strip().splitlines()[0]
        if "consolidate" in subj.lower() and "subproject" in subj.lower():
            return True
    return False


def check_session_records(repo_root: str, changed: Sequence[str], layer: str, base: Optional[str],
                          target: Optional[str] = None) -> List[Violation]:
    """[gate: session-record-append-only] a change never removes Blackboard Record lines.

    Compares each changed `.along/SESSIONS/**.md` that exists at `base` with the index
    (`target` None, pre-commit) or the `target` commit (CI). Summary and other sections stay
    editable. See [bug--session-records-not-captured] REQ-7.
    """
    if not base or SESSION_RECORD_GATE not in _definitions(layer):
        return []

    candidate_paths = sorted({
        p.replace("\\", "/") for p in changed
        if p and p.endswith(".md") and ".along" in p.split("/")
        and "SESSIONS" in p.split("/")[p.split("/").index(".along"):]
    })
    if not candidate_paths:
        return []

    # Detect renames (-M) and status of changed paths
    status_args = ["diff", "-M", "--name-status", "-z"]
    status_args += ["--cached", base] if target is None else [base, target]
    raw_status = _git_out(repo_root, *status_args).split("\0")

    renames: Dict[str, str] = {}
    deleted: set = set()
    idx = 0
    while idx < len(raw_status):
        token = raw_status[idx].strip()
        if not token:
            idx += 1
            continue
        if token.startswith(("R", "C")):
            if idx + 2 < len(raw_status):
                old_p = raw_status[idx + 1].replace("\\", "/")
                new_p = raw_status[idx + 2].replace("\\", "/")
                if token.startswith("R"):
                    renames[old_p] = new_p
                idx += 3
                continue
        elif token.startswith("D"):
            if idx + 1 < len(raw_status):
                deleted.add(raw_status[idx + 1].replace("\\", "/"))
                idx += 2
                continue
        idx += 2

    violations: List[Violation] = []
    processed_renames: set = set()

    for path in candidate_paths:
        if path in processed_renames:
            continue

        before = _git_out(repo_root, "show", f"{base}:{path}")
        protected = record_line_numbers(before) if before else set()
        if not protected:
            continue

        before_lines = before.splitlines()

        # Case 1: File renamed
        if path in renames:
            new_path = renames[path]
            processed_renames.add(new_path)
            args = ["diff", "-U0", "-M", "--no-color", "--no-ext-diff"]
            args += ["--cached", base] if target is None else [base, target]
            diff = _git_out(repo_root, *args, "--", path, new_path)
            rename_violations: List[Violation] = []
            for number in removed_line_numbers(diff):
                if number in protected and number <= len(before_lines):
                    rename_violations.append(Violation(
                        SESSION_RECORD_GATE, f"{new_path}:{number}",
                        f"removes a Blackboard Record line (append-only): {before_lines[number - 1][:120]!r}. "
                        "Edit the Summary instead; a record is only ever appended to."))
            if rename_violations:
                if target is not None and _is_session_change_authorized(repo_root, base, target, path):
                    continue
                violations.extend(rename_violations)
            continue

        # Case 2: File deleted
        is_deleted = path in deleted
        if not is_deleted:
            if target is None:
                if not _git_out(repo_root, "show", f":{path}").strip():
                    is_deleted = True
            else:
                if not _git_out(repo_root, "show", f"{target}:{path}").strip():
                    is_deleted = True

        if is_deleted:
            if target is not None and _is_session_change_authorized(repo_root, base, target, path):
                continue
            violations.append(Violation(
                SESSION_RECORD_GATE, path,
                "session log was deleted (append-only policy forbids deleting committed session records "
                "without explicit bypass or consolidation metadata)."))
            continue

        # Case 3: In-place file modification
        args = ["diff", "-U0", "--no-color", "--no-ext-diff"]
        args += ["--cached", base] if target is None else [base, target]
        diff = _git_out(repo_root, *args, "--", path)
        line_violations: List[Violation] = []
        for number in removed_line_numbers(diff):
            if number in protected and number <= len(before_lines):
                line_violations.append(Violation(
                    SESSION_RECORD_GATE, f"{path}:{number}",
                    f"removes a Blackboard Record line (append-only): {before_lines[number - 1][:120]!r}. "
                    "Edit the Summary instead; a record is only ever appended to."))

        if line_violations:
            if target is not None and _is_session_change_authorized(repo_root, base, target, path):
                continue
            violations.extend(line_violations)

    return violations


def _range_base(repo_root: str, commit_range: Optional[str]) -> Optional[str]:
    if not commit_range:
        return None
    if "..." in commit_range:
        left, right = commit_range.split("...", 1)
        return _git_out(repo_root, "merge-base", left, right or "HEAD").strip() or None
    if ".." in commit_range:
        return commit_range.split("..", 1)[0] or None
    return None


ENTITY_DELETION_GATE = "entity_deletion_protection"
_ENTITY_BYPASS_GATES = ("pre-commit", ENTITY_DELETION_GATE, "entity_deletion", "all")
ENTITY_DELETION_MESSAGE = ("Deleting an issue, ADR or milestone record is forbidden. Use 'along issue supersede' / "
                           "'along issue rename' (split: supersede into several keys).")


def _entity_record(path: str) -> Optional[Tuple[str, str, str]]:
    """(context prefix, category, file name) for a protected record: an issue ticket
    (`ISSUES/<key>.md`, `ISSUES/done/YYYY/MM/<key>.md`, legacy `ISSUES/done/<key>.md`), an ADR or a milestone record. Files kept in an
    issue's folder (`plan.md`) and session logs are not records here."""
    from .entities import is_canonical_entity_path, is_issue_ticket_path
    norm = path.replace("\\", "/")
    if not is_canonical_entity_path(norm):
        return None
    parts = norm.split("/")
    for idx in range(len(parts) - 1, -1, -1):
        if parts[idx] in (".along", ".agents"):
            prefix, rest = "/".join(parts[:idx + 1]), parts[idx + 1:]
            break
    else:
        return None
    if rest[0] == "ISSUES" and is_issue_ticket_path(norm):
        return prefix, "ISSUES", rest[-1]
    if rest[0] in ("DECISIONS", "MILESTONES") and len(rest) == 2:
        return prefix, rest[0], rest[1]
    return None


def _record_body(text: Optional[str]) -> Optional[str]:
    """The Markdown body below the front matter, normalised for comparison."""
    if text is None:
        return None
    from . import frontmatter
    block = frontmatter.split(text)
    body = block.body if block is not None else text
    return body.replace("\r\n", "\n").strip()


def check_entity_deletions(repo_root: str, layer: str, base: Optional[str],
                           target: Optional[str] = None) -> List[Violation]:
    """[gate: entity-deletion-protection] no issue, ADR or milestone record leaves the tree.

    Judged from the diff (`--cached` against `base` at pre-commit, `base..target` in CI), not from
    commands. A deleted ticket passes when its key lives on (`ISSUES/` <-> `ISSUES/done/`: issue
    done, reopen, supersede), when an added ticket of the same context carries the same body
    (`along issue rename`), or when no commit up to `base` mentions its slug (`along issue delete`
    refuses otherwise). In CI an `Along-Bypass:` trailer for this gate authorises.
    [debt--gates-drop-command-parsing] REQ-5
    """
    if not base or ENTITY_DELETION_GATE not in _definitions(layer):
        return []
    from .entities import parse_key
    range_args = ["--cached", base] if target is None else [base, target]
    names = lambda flt: [p for p in _git_out(repo_root, "diff", "--name-only", "-z", "--no-renames",
                                             f"--diff-filter={flt}", *range_args).split("\0") if p]
    deleted = [p for p in names("D") if _entity_record(p)]
    if not deleted:
        return []
    added = [p for p in names("A") if _entity_record(p)]
    if target is None:
        present = set(_git_out(repo_root, "ls-files", "-z").split("\0"))
        read_new = _index_reader(repo_root)
    else:
        present = set(_git_out(repo_root, "ls-tree", "-r", "--name-only", "-z", target).split("\0"))
        read_new = lambda p: (lambda r: r.stdout if r.ok else None)(
            proc.run_capture(["git", "show", f"{target}:{p}"], cwd=repo_root, check=False))
    read_old = lambda p: (lambda r: r.stdout if r.ok else None)(
        proc.run_capture(["git", "show", f"{base}:{p}"], cwd=repo_root, check=False))

    violations: List[Violation] = []
    live_tickets: Optional[set] = None
    for path in deleted:
        prefix, cat, name = _entity_record(path)  # type: ignore[misc]
        if cat == "ISSUES":
            if live_tickets is None:
                # Tickets present anywhere under ISSUES/ (active, done/YYYY/MM/, legacy done/).
                live_tickets = {(r[0], r[2]) for r in map(_entity_record, (p for p in present if "/ISSUES/" in p))
                                if r and r[1] == "ISSUES"}
            if (prefix, name) in live_tickets:
                continue
            old_body = _record_body(read_old(path))
            renamed = any(
                _entity_record(a)[:2] == (prefix, "ISSUES") and _record_body(read_new(a)) == old_body
                for a in added) if old_body else False
            if renamed:
                continue
            # `along issue delete`: no commit mentions the slug and nothing tracked names the key.
            key, slug = name[:-3], parse_key(name[:-3])[1]
            grep = (["grep", "--cached", "-l", "-F", key] if target is None
                    else ["grep", "-l", "-F", key, target])
            if slug and not _git_out(repo_root, "log", base, "-F", f"--grep={slug}", "-n", "1", "--format=%h").strip() \
                    and not _git_out(repo_root, *grep, "--", ":(glob)**/.along/**").strip():
                continue
        if target is not None and _is_change_authorized(repo_root, base, target, path, _ENTITY_BYPASS_GATES):
            continue
        violations.append(Violation(ENTITY_DELETION_GATE, path, ENTITY_DELETION_MESSAGE))
    return violations


def check_pre_commit(repo_root: str, *, include_projections: bool = True) -> List[Violation]:
    diff = _git_out(repo_root, "diff", "--cached", "-U0", "--no-color", "--no-ext-diff")
    staged = _git_out(repo_root, "diff", "--cached", "--name-only").splitlines()
    added = _git_out(repo_root, "diff", "--cached", "--name-only", "-z", "--diff-filter=ACMR").split("\0")
    head = "HEAD" if _git_out(repo_root, "rev-parse", "--verify", "-q", "HEAD") else None
    violations = check_diff(diff, repo_root, "git")
    if include_projections:
        violations += check_projections(repo_root, along_roots(staged), "index")
    violations += (
        check_repo_state(repo_root, added, "git", _index_reader(repo_root))
        + check_rule_packs(added, "git", _index_reader(repo_root))
        + check_doc_routing(added, "git", _index_reader(repo_root))
    )
    if include_projections:
        violations += check_provenance(repo_root, staged, "git", _index_reader(repo_root))
    violations += (
        check_entity_references(repo_root, staged, "git", "index", head)
        + check_session_records(repo_root, staged, "git", head)
        + check_entity_deletions(repo_root, "git", head)
    )
    from . import gates
    for pv in gates.check_canonical_paths(repo_root):
        violations.append(Violation("canonical_paths", f"{pv.path}:{pv.line}", pv.message))
    return violations


def _disk_reader(repo_root: str):
    def read(path: str) -> Optional[str]:
        full = os.path.normpath(os.path.join(repo_root, path)) if not os.path.isabs(path) else os.path.normpath(path)
        if not os.path.isfile(full):
            return None
        try:
            with open(full, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return None
    return read


def check_files(repo_root: str, paths: Sequence[str]) -> List[Violation]:
    """Run content-level quality gates directly on specified files on disk.

    Checks typography, code fence languages, portable links, secrets,
    stubs, doc routing compliance, rule pack integrity, and safe filenames.
    Does not require staging or git index state.
    """
    from . import repo, sanitizer, typography

    norm_paths: List[str] = []
    for p in paths:
        if not p:
            continue
        full = os.path.normpath(os.path.join(repo_root, p)) if not os.path.isabs(p) else os.path.normpath(p)
        if os.path.isdir(full):
            for root, dirs, files in os.walk(full):
                dirs[:] = [d for d in dirs if d not in repo.IGNORED_DIRS and d not in repo.PROVIDER_DIRS and not d.startswith(".")]
                for fname in files:
                    fpath = os.path.join(root, fname)
                    rel = repo.canonical_relpath(fpath, repo_root)
                    norm_paths.append(rel)
        elif os.path.isfile(full):
            rel = repo.canonical_relpath(full, repo_root)
            norm_paths.append(rel)

    norm_paths = sorted(set(norm_paths))
    if not norm_paths:
        return []

    definitions = _definitions("git")
    violations: List[Violation] = []
    reader = _disk_reader(repo_root)

    # 1. repochecks (portable links, code fence languages, secrets, windows filenames, etc.)
    violations += check_repo_state(repo_root, norm_paths, "git", reader)
    violations += check_rule_packs(norm_paths, "git", reader)
    violations += check_doc_routing(norm_paths, "git", reader)

    # 2. Disk content checks: typography, conflict markers, anti-stub
    stub_re = _rule_pattern(definitions, "anti_stub_injection")
    ignore = sanitizer.load_ignore_patterns(repo_root) if repo_root else []

    for rel_path in norm_paths:
        content = reader(rel_path)
        if content is None:
            continue

        # Conflict markers
        if "commit_no_conflict_markers" in definitions:
            for lineno, line in enumerate(content.splitlines(), 1):
                if line.startswith("<<<<<<< ") or line.startswith(">>>>>>> ") or line == "=======":
                    violations.append(Violation("commit_no_conflict_markers", f"{rel_path}:{lineno}",
                                                f"unresolved conflict marker '{line[:7]}'"))

        # Anti-stub injection
        if stub_re is not None:
            for lineno, line in enumerate(content.splitlines(), 1):
                if stub_re.search(line):
                    violations.append(Violation("anti_stub_injection", f"{rel_path}:{lineno}",
                                                "truncation placeholder / code skeleton stub"))

        # Typography
        if "typography" in definitions and _typography_governed(rel_path, ignore):
            for lineno, line in enumerate(content.splitlines(), 1):
                hits = typography.findings(line)
                if hits:
                    names = sorted({typography.name_of(ch) for _, _, ch in hits})
                    violations.append(Violation("typography", f"{rel_path}:{lineno}",
                                                "forbidden non-ASCII typography: " + ", ".join(names)))

    return violations


def check_commit_msg(repo_root: str, message_file: str) -> List[Violation]:
    from . import textio
    if not os.path.isfile(message_file):
        return []
    text = textio.read_text(message_file, strict=False)
    return check_message(text, repo_root, "git") + check_branch_drift(text, repo_root)


_MESSAGE_SLUG_RE = re.compile(r"\(refs #([a-z0-9-]+)\)|\[[a-z]+--([a-z0-9-]+)\]")


def check_branch_drift(message: str, repo_root: str) -> List[Violation]:
    """A commit whose issue started on another branch than the one checked out (local git
    layer only: CI has no session state). [feat--shared-checkout-branch-guard] REQ-6"""
    from . import session
    if "head_switch_drift" not in _definitions("git"):
        return []
    violations: List[Violation] = []
    for match in _MESSAGE_SLUG_RE.finditer(_message_body(message)):
        slug = match.group(1) or match.group(2)
        drift = session.branch_drift(repo_root, slug)
        if drift:
            recorded, current = drift
            violations.append(Violation(
                "head_switch_drift", "message",
                f"issue '{slug}' started on '{recorded}', the checkout is now on '{current}': switch back, "
                f"or run 'along start {slug}' to accept '{current}'"))
    return violations


def default_ci_range() -> Optional[str]:
    """Commit range from the CI environment: GitHub PR base, else push `before`."""
    base = os.environ.get("GITHUB_BASE_REF")
    if base:
        return f"origin/{base}...HEAD"
    before = os.environ.get("ALONG_CI_BEFORE") or ""
    if before and set(before) != {"0"}:
        return f"{before}..HEAD"
    return None


def check_ci(repo_root: str, commit_range: Optional[str] = None, links: bool = True,
             kb_script: Optional[str] = None) -> List[Violation]:
    violations: List[Violation] = []
    commit_range = commit_range or default_ci_range()
    if not commit_range and _git_out(repo_root, "rev-parse", "--verify", "-q", "HEAD^"):
        commit_range = "HEAD^..HEAD"

    changed: List[str] = []
    if commit_range:
        for sha in _git_out(repo_root, "rev-list", "--no-merges", commit_range).split():
            message = _git_out(repo_root, "log", "-1", "--format=%B", sha)
            violations += check_message(message, repo_root, "ci", location=f"commit {sha[:10]}")
        diff = _git_out(repo_root, "diff", "-U0", "--no-color", "--no-ext-diff", commit_range)
        violations += check_diff(diff, repo_root, "ci")
        changed = _git_out(repo_root, "diff", "--name-only", commit_range).splitlines()

    roots = sorted(set(along_roots(changed)) | ({""} if os.path.isdir(os.path.join(repo_root, ".along")) else set()))
    violations += check_projections(repo_root, roots, "tree")
    violations += check_entity_references(repo_root, changed, "ci", "tree",
                                          _range_base(repo_root, commit_range))
    violations += check_session_records(repo_root, changed, "ci", _range_base(repo_root, commit_range),
                                        target="HEAD")
    violations += check_entity_deletions(repo_root, "ci", _range_base(repo_root, commit_range), target="HEAD")
    tracked = _git_out(repo_root, "ls-files", "-z").split("\0")
    violations += check_repo_state(repo_root, tracked, "ci", _tree_reader(repo_root))
    violations += check_rule_packs(tracked, "ci", _tree_reader(repo_root))
    violations += check_doc_routing(tracked, "ci", _tree_reader(repo_root))
    violations += check_provenance(repo_root, changed, "ci", _tree_reader(repo_root))

    if links and kb_script and os.path.isdir(os.path.join(repo_root, "docs")):
        result = proc.run_capture([sys.executable, kb_script, "--check"], cwd=repo_root,
                                  check=False)
        if not result.ok:
            tail = (result.stdout + result.stderr).strip().splitlines()[-5:]
            violations.append(Violation("link_integrity", "docs/",
                                        "along kb-sync --check failed: " + " | ".join(tail)))
    from . import gates
    for pv in gates.check_canonical_paths(repo_root):
        violations.append(Violation("canonical_paths", f"{pv.path}:{pv.line}", pv.message))
    return violations


def format_report(violations: Sequence[Violation], context: str) -> str:
    if not violations:
        return f"[Along gates] {context}: all checks passed."
    lines = [f"[Along gates] {context}: {len(violations)} violation(s)"]
    lines += ["  " + v.render() for v in violations]
    lines.append("Fix the violations, or bypass once with `git commit --no-verify` "
                 "(CI will still enforce them).")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Hook installation (`along hooks install --git`)
# ---------------------------------------------------------------------------

def hooks_dir(repo_root: str) -> Tuple[Optional[str], bool]:
    """(hooks directory, managed_by_core_hooksPath)."""
    custom = _git_out(repo_root, "config", "--get", "core.hooksPath").strip()
    path = _git_out(repo_root, "rev-parse", "--git-path", "hooks").strip()
    if not path:
        return None, bool(custom)
    if not os.path.isabs(path):
        path = os.path.join(repo_root, path)
    return os.path.normpath(path), bool(custom)


def hook_script(name: str, python: Optional[str] = None, engine: Optional[str] = None) -> str:
    """POSIX-sh shim git runs on every platform (Git for Windows ships sh). All logic is
    in Python; the shim only chains a pre-existing hook and execs the checker."""
    from . import install
    python = (python or sys.executable).replace("\\", "/")
    engine = (engine or install.engine_script("along_exec.py")).replace("\\", "/")
    return (
        "#!/bin/sh\n"
        f"{HOOK_MARKER} {name} (managed by `along hooks install --git`; do not edit)\n"
        f'if [ -x "$0{CHAINED_SUFFIX}" ]; then "$0{CHAINED_SUFFIX}" "$@" || exit $?; fi\n'
        f'exec "{python}" "{engine}" gates check --hook {name} "$@"\n'
    )


def _is_ours(path: str) -> bool:
    from . import textio
    return os.path.isfile(path) and HOOK_MARKER in textio.read_text(path, strict=False)[:400]


def install_hooks(repo_root: str, uninstall: bool = False, dry_run: bool = False) -> Dict[str, str]:
    """Install (or remove) the Along git hooks. Returns `{hook: status}`.

    A pre-existing foreign hook is moved to `<hook>.pre-along` and chained first, and
    restored on uninstall. When `core.hooksPath` points at a hook manager's directory
    (husky, lefthook), nothing is written: the report tells the user which command to
    add to their manager instead.
    """
    from . import textio

    directory, custom = hooks_dir(repo_root)
    if directory is None:
        return {name: "not-a-git-repo" for name in HOOK_NAMES}
    if custom and not uninstall:
        return {name: "skipped-core-hooksPath" for name in HOOK_NAMES}

    report: Dict[str, str] = {}
    for name in HOOK_NAMES:
        path = os.path.join(directory, name)
        chained = path + CHAINED_SUFFIX
        if uninstall:
            if not _is_ours(path):
                report[name] = "absent"
                continue
            report[name] = "removed"
            if not dry_run:
                os.remove(path)
                if os.path.isfile(chained):
                    os.replace(chained, path)
                    report[name] = "removed-restored-previous"
            continue

        wanted = hook_script(name)
        if _is_ours(path):
            if textio.read_text(path, strict=False) == wanted:
                report[name] = "present"
                continue
            report[name] = "updated"
        elif os.path.isfile(path):
            report[name] = "installed-chained-previous"
            if not dry_run:
                os.replace(path, chained)
        else:
            report[name] = "installed"
        if not dry_run:
            os.makedirs(directory, exist_ok=True)
            textio.write_text(path, wanted, newline="\n")
            mode = os.stat(path).st_mode
            os.chmod(path, mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return report


def hooks_status(repo_root: str) -> Dict[str, bool]:
    directory, _ = hooks_dir(repo_root)
    if directory is None:
        return {name: False for name in HOOK_NAMES}
    return {name: _is_ours(os.path.join(directory, name)) for name in HOOK_NAMES}


__all__: Sequence[str] = (
    "Violation", "added_lines", "check_diff", "check_message", "check_projections",
    "sync_index_projections", "check_pre_commit", "check_files", "check_commit_msg", "check_ci",
    "default_ci_range", "enforcement_matrix", "format_report", "hook_script", "install_hooks",
    "hooks_status", "hooks_dir", "along_roots", "stale_projections", "check_entity_references",
    "entity_problems", "touches_entities",
)
