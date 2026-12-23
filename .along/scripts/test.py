#!/usr/bin/env python3
# Status: verified
"""
test.py - Automated Test Runner Hook for along repository.
Executes the comprehensive unit test suite via Python standard unittest.

This is the only supported entry point for this repository's suite: the tests refuse
raw `python -m unittest` / `pytest` because they need `ALONG_TEST_RUNNER`, the syntax
gate, and the resolved dependencies set up here. Pass `-q` / `--quiet` for dot output
(`npm run test:quiet`). See [bug--test-quiet-script-guard-conflict].
"""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from typing import Dict, List, Optional, Sequence, Set, Tuple

# The engines depend on ruamel.yaml. Resolve it before the suite imports them, so
# `python .along/scripts/test.py` works from a bare interpreter as documented.
sys.path.insert(0, os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "scripts"))
from alongkit import bootstrap, gates, repo, testenv, testruns

# The suite also needs the `dev` group (the dashboard stack), which the shared runtime
# environment `~/.along/venv` does not carry: run inside the project environment first.
# See [bug--test-hook-lacks-dashboard-deps].
bootstrap.ensure_project_env(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    ("ruamel.yaml", "fastapi", "pydantic"))
bootstrap.ensure_deps()


class TimingTestResult(unittest.TextTestResult):
    """Tracks per-test elapsed time [feat--test-gate-cost-reduction] REQ-3."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.durations = []
        self._test_start_times = {}

    def startTest(self, test):
        super().startTest(test)
        self._test_start_times[test.id()] = time.monotonic()

    def stopTest(self, test):
        super().stopTest(test)
        start = self._test_start_times.pop(test.id(), None)
        if start is not None:
            self.durations.append((time.monotonic() - start, test.id()))


class TimingTestRunner(unittest.TextTestRunner):
    resultclass = TimingTestResult


def _normalize_test_target(target: str) -> str:
    """Normalize test target argument into discoverable pattern or dotted name.

    Converts pytest-style paths (e.g. tests/test_x.py::Class::method or
    test_x.py:Class.method) into dotted names for loadTestsFromName.
    """
    raw = target.replace("\\", "/")
    if raw.startswith("tests/"):
        raw = raw[len("tests/"):]
    elif raw.startswith("./tests/"):
        raw = raw[len("./tests/"):]
    elif raw.startswith("./"):
        raw = raw[len("./"):]

    if "::" in raw:
        parts = raw.split("::")
        mod_part = parts[0]
        if mod_part.endswith(".py"):
            mod_part = mod_part[:-3]
        mod_part = os.path.basename(mod_part)
        return ".".join([mod_part] + [p for p in parts[1:] if p])
    elif ":" in raw:
        parts = raw.split(":", 1)
        mod_part = parts[0]
        if mod_part.endswith(".py"):
            mod_part = mod_part[:-3]
        mod_part = os.path.basename(mod_part)
        rest = parts[1].replace("::", ".")
        return f"{mod_part}.{rest}" if rest else mod_part
    return raw


def _filter_suite_by_pattern(suite: unittest.TestSuite, pattern: str) -> unittest.TestSuite:
    """Filter test suite to include only tests whose ID contains the pattern substring."""
    filtered = unittest.TestSuite()
    pattern_lower = pattern.lower()
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            sub = _filter_suite_by_pattern(test, pattern)
            if sub.countTestCases() > 0:
                filtered.addTest(sub)
        else:
            if type(test).__name__ == "_FailedTest":
                filtered.addTest(test)
                continue
            test_id = getattr(test, "id", None)
            if callable(test_id):
                test_id_str = test.id()
            else:
                test_id_str = str(test)
            if pattern in test_id_str or pattern_lower in test_id_str.lower():
                filtered.addTest(test)
    return filtered


def _filter_suite_exclude_integration(suite: unittest.TestSuite) -> unittest.TestSuite:
    """Filter test suite to exclude integration modules and individual integration tests."""
    from _integration import INTEGRATION_MODULES, INTEGRATION_TESTS

    filtered = unittest.TestSuite()
    for test in suite:
        if isinstance(test, unittest.TestSuite):
            sub = _filter_suite_exclude_integration(test)
            if sub.countTestCases() > 0:
                filtered.addTest(sub)
        else:
            if type(test).__name__ == "_FailedTest":
                filtered.addTest(test)
                continue
            mod = getattr(test, "__module__", "")
            if mod.startswith("tests."):
                mod = mod[len("tests."):]
            test_id = test.id() if callable(getattr(test, "id", None)) else str(test)
            if mod in INTEGRATION_MODULES or test_id in INTEGRATION_TESTS:
                continue
            filtered.addTest(test)
    return filtered


GUARD_TESTS: Tuple[str, ...] = (
    "tests/test_alongkit.py",
    "tests/test_zz_hermetic_suite.py",
)

UNMAPPED_TEST_HELPERS: frozenset = frozenset({
    "tests/conftest.py",
    "tests/_integration.py",
})

INERT_PROJECTIONS: frozenset = frozenset({
    "docs/INDEX.md",
    "docs/decisions/INDEX.md",
    "llms.txt",
    "llms-full.txt",
})

AFFECTED_XDIST_THRESHOLD: int = 8


def _worktree_rel_prefix(repo_root: str) -> str:
    """Return '.along/worktrees/<name>/' when repo_root is an Along worktree, else ''."""
    abs_root = os.path.abspath(repo_root)
    parent = os.path.dirname(abs_root)
    grandparent = os.path.dirname(parent)
    if os.path.basename(parent) == "worktrees" and os.path.basename(grandparent) == ".along":
        return f".along/worktrees/{os.path.basename(abs_root)}/"
    return ""


def _normalize_rel_path(path: str, worktree_prefix: str = "") -> str:
    """Normalize a repository-relative path to posix form without leading './'."""
    rel = path.strip().replace("\\", "/")
    while rel.startswith("./"):
        rel = rel[2:]
    if worktree_prefix and rel.startswith(worktree_prefix):
        rel = rel[len(worktree_prefix):]
    return rel


def _read_attributed_files(attr_path: str) -> Optional[List[str]]:
    """Read normalized relative paths from ALONG_ATTRIBUTED_FILES, or None if unreadable."""
    try:
        with open(attr_path, "r", encoding="utf-8") as handle:
            lines = handle.readlines()
    except OSError:
        return None
    seen: Set[str] = set()
    result: List[str] = []
    for raw in lines:
        norm = _normalize_rel_path(raw)
        if norm and norm not in seen:
            seen.add(norm)
            result.append(norm)
    return result


def _is_inert_state_path(rel: str, inert_globs: Sequence[str] = ()) -> bool:
    """True for Along tracking state (excluding .along/scripts/ and .along/rules/), projections, and test-inert paths."""
    if rel in INERT_PROJECTIONS:
        return True
    parts = rel.split("/")
    for idx, part in enumerate(parts):
        if part == ".along":
            if idx + 1 < len(parts) and parts[idx + 1] in ("scripts", "rules"):
                return False
            return True
    if inert_globs:
        from alongkit import verify
        if verify.is_test_inert_path(rel, inert_globs):
            return True
    return False


def _is_doc_path(rel: str) -> bool:
    """True for documentation and Markdown files covered by doc tests (excludes skills/ and rules/)."""
    if rel in ("README.md", "AGENTS.md", "CLAUDE.md"):
        return True
    if rel.startswith("docs/"):
        return True
    if rel.startswith("tests/") and rel.endswith(".md"):
        return True
    return False


def _script_path_to_module(rel: str) -> Optional[str]:
    """Convert a scripts/**/*.py relative path to its importable module name."""
    if not (rel.startswith("scripts/") and rel.endswith(".py")):
        return None
    inner = rel[len("scripts/"):-3]
    parts = [p for p in inner.split("/") if p]
    if not parts:
        return None
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts) if parts else None


def _add_module_with_prefixes(target: Set[str], mod_name: str) -> None:
    """Add mod_name and its parent package prefixes to target."""
    parts = [p for p in mod_name.split(".") if p]
    for i in range(1, len(parts) + 1):
        target.add(".".join(parts[:i]))


def _extract_imports_from_tree(
    tree: ast.AST,
    current_module: Optional[str] = None,
    is_package: bool = False,
) -> Set[str]:
    """Extract imported module names from a parsed AST."""
    imported: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name:
                    _add_module_with_prefixes(imported, alias.name)
        elif isinstance(node, ast.ImportFrom):
            base = ""
            if node.level > 0 and current_module:
                pkg_parts = current_module.split(".") if is_package else current_module.split(".")[:-1]
                up = node.level - 1
                if up > 0:
                    pkg_parts = pkg_parts[:max(0, len(pkg_parts) - up)]
                if node.module:
                    pkg_parts = pkg_parts + node.module.split(".")
                base = ".".join(p for p in pkg_parts if p)
            elif node.level == 0 and node.module:
                base = node.module

            if base:
                _add_module_with_prefixes(imported, base)
            for alias in node.names:
                if alias.name and alias.name != "*":
                    full = f"{base}.{alias.name}" if base else alias.name
                    imported.add(full)
    return imported


def _extract_imports(
    source: str,
    current_module: Optional[str] = None,
    is_package: bool = False,
) -> Set[str]:
    """Extract imported module names from Python source via ast.parse."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set()
    return _extract_imports_from_tree(tree, current_module=current_module, is_package=is_package)


def _extract_test_code_refs(source: str) -> Tuple[Set[str], Set[str]]:
    """Extract (imported_modules, non_docstring_string_literals) from a test file."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return set(), set()

    docstring_ids: Set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            if (
                node.body
                and isinstance(node.body[0], ast.Expr)
                and isinstance(node.body[0].value, ast.Constant)
                and isinstance(node.body[0].value.value, str)
            ):
                docstring_ids.add(id(node.body[0].value))

    string_literals: Set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstring_ids:
            string_literals.add(node.value)

    return _extract_imports_from_tree(tree), string_literals


def _string_refs_filename(value: str, filename: str) -> bool:
    """True when a non-docstring string literal references filename as a path or CLI arg."""
    if value == filename or value.endswith("/" + filename) or value.endswith("\\" + filename):
        return True
    if filename not in value:
        return False
    return re.search(
        r"""(?:^|[\s/\\'"`])""" + re.escape(filename) + r"""(?:$|[\s'"`:])""",
        value,
    ) is not None


def _build_scripts_import_graph(repo_root: str) -> Dict[str, Set[str]]:
    """Build reverse import graph {imported_module: {importing_script_modules}} for scripts/."""
    scripts_dir = os.path.join(repo_root, "scripts")
    reverse_graph: Dict[str, Set[str]] = {}
    if not os.path.isdir(scripts_dir):
        return reverse_graph

    for current, dirs, files in os.walk(scripts_dir):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        for fname in files:
            if not fname.endswith(".py"):
                continue
            fpath = os.path.join(current, fname)
            rel = repo.normalize_posix(repo.canonical_relpath(fpath, repo_root))
            mod = _script_path_to_module(rel)
            if not mod:
                continue
            try:
                with open(fpath, "r", encoding="utf-8", errors="replace") as handle:
                    src = handle.read()
            except OSError:
                continue
            is_pkg = fname == "__init__.py"
            for imp in _extract_imports(src, current_module=mod, is_package=is_pkg):
                reverse_graph.setdefault(imp, set()).add(mod)
    return reverse_graph


def _transitive_importers(reverse_graph: Dict[str, Set[str]], start_mod: str) -> Set[str]:
    """Return start_mod and all script modules that transitively import it."""
    visited: Set[str] = {start_mod}
    queue: List[str] = [start_mod]
    while queue:
        cur = queue.pop()
        for importer in reverse_graph.get(cur, ()):
            if importer not in visited:
                visited.add(importer)
                queue.append(importer)
    return visited


def _index_test_files(repo_root: str) -> Dict[str, Tuple[Set[str], Set[str]]]:
    """Index top-level tests/test_*.py files -> (imported_modules, non_docstring_strings)."""
    tests_dir = os.path.join(repo_root, "tests")
    index: Dict[str, Tuple[Set[str], Set[str]]] = {}
    if not os.path.isdir(tests_dir):
        return index
    try:
        entries = sorted(os.listdir(tests_dir))
    except OSError:
        return index
    for fname in entries:
        if not (fname.startswith("test_") and fname.endswith(".py")):
            continue
        fpath = os.path.join(tests_dir, fname)
        if not os.path.isfile(fpath):
            continue
        try:
            with open(fpath, "r", encoding="utf-8", errors="replace") as handle:
                text = handle.read()
        except OSError:
            continue
        rel = f"tests/{fname}"
        index[rel] = _extract_test_code_refs(text)
    return index


def _resolve_affected_tests(
    repo_root: str,
    attributed_files: Sequence[str],
) -> Tuple[Optional[List[str]], str]:
    """Map attributed files to affected test files plus whole-tree guard tests.

    Returns (sorted_test_paths, "") when every non-inert file maps to tests,
    or (None, reason) when affected mode must fall back to the full suite.
    """
    from alongkit import verify

    worktree_prefix = _worktree_rel_prefix(repo_root)
    normalized = []
    seen: Set[str] = set()
    for raw in attributed_files:
        norm = _normalize_rel_path(raw, worktree_prefix=worktree_prefix)
        if norm and norm not in seen:
            seen.add(norm)
            normalized.append(norm)

    if not normalized:
        return None, "ALONG_ATTRIBUTED_FILES is empty"

    inert_globs = verify.test_inert_globs(repo_root)
    mapped: Set[str] = set()
    unmapped: List[str] = []
    non_inert_count = 0

    reverse_graph: Optional[Dict[str, Set[str]]] = None
    test_index: Optional[Dict[str, Tuple[Set[str], Set[str]]]] = None

    def get_test_index() -> Dict[str, Tuple[Set[str], Set[str]]]:
        nonlocal test_index
        if test_index is None:
            test_index = _index_test_files(repo_root)
        return test_index

    def get_reverse_graph() -> Dict[str, Set[str]]:
        nonlocal reverse_graph
        if reverse_graph is None:
            reverse_graph = _build_scripts_import_graph(repo_root)
        return reverse_graph

    for rel in normalized:
        if _is_inert_state_path(rel, inert_globs=inert_globs):
            continue
        non_inert_count += 1

        # 1. Direct top-level test module: tests/test_*.py
        parts = rel.split("/")
        if len(parts) == 2 and parts[0] == "tests" and parts[1].startswith("test_") and parts[1].endswith(".py"):
            if os.path.isfile(os.path.join(repo_root, rel)):
                mapped.add(rel)
            continue

        # 2. Test runner hook itself
        if rel == ".along/scripts/test.py":
            runner_test = "tests/test_test_runner.py"
            if os.path.isfile(os.path.join(repo_root, runner_test)):
                mapped.add(runner_test)
            else:
                unmapped.append(rel)
            continue

        # 3. Documentation and Markdown files
        if _is_doc_path(rel):
            doc_found = []
            for target in gates.get_doc_tests(repo_root):
                norm_target = _normalize_test_target(target)
                if norm_target.endswith(".py"):
                    cand = f"tests/{os.path.basename(norm_target)}"
                    if os.path.isfile(os.path.join(repo_root, cand)):
                        doc_found.append(cand)
            if doc_found:
                mapped.update(doc_found)
            else:
                unmapped.append(rel)
            continue

        # 4. Python modules under scripts/
        if rel.startswith("scripts/") and rel.endswith(".py"):
            mod = _script_path_to_module(rel)
            if not mod:
                unmapped.append(rel)
                continue
            affected_mods = _transitive_importers(get_reverse_graph(), mod)
            script_filenames: Set[str] = set()
            base_name = os.path.basename(rel)
            if base_name != "__init__.py":
                script_filenames.add(base_name)
            for m in affected_mods:
                if "." not in m:
                    script_filenames.add(f"{m}.py")

            matched_tests = [
                test_rel
                for test_rel, (imports, strings) in get_test_index().items()
                if (imports & affected_mods)
                or any(_string_refs_filename(s, fn) for fn in script_filenames for s in strings)
            ]
            if matched_tests:
                mapped.update(matched_tests)
            else:
                unmapped.append(rel)
            continue

        # 5. Helper / probe Python files under tests/ (excluding global conftest/_integration)
        if rel.startswith("tests/") and rel.endswith(".py"):
            if rel in UNMAPPED_TEST_HELPERS:
                unmapped.append(rel)
                continue
            inner = rel[len("tests/"):-3]
            dotted = ".".join(p for p in inner.split("/") if p and p != "__init__")
            base_name = os.path.basename(rel)
            stem = os.path.splitext(base_name)[0]
            cand_mods: Set[str] = set()
            if dotted:
                cand_mods.add(dotted)
                cand_mods.add(f"tests.{dotted}")
            if stem and stem != "__init__":
                cand_mods.add(stem)

            matched_tests = [
                test_rel
                for test_rel, (imports, strings) in get_test_index().items()
                if (imports & cand_mods) or (base_name != "__init__.py" and base_name in strings)
            ]
            if matched_tests:
                mapped.update(matched_tests)
            else:
                unmapped.append(rel)
            continue

        # 6. Anything else cannot be mapped safely
        unmapped.append(rel)

    if unmapped:
        return None, f"unmapped file(s): {', '.join(unmapped)}"

    if non_inert_count == 0 or not mapped:
        return None, "no testable files mapped from ALONG_ATTRIBUTED_FILES"

    for guard in GUARD_TESTS:
        if os.path.isfile(os.path.join(repo_root, guard)):
            mapped.add(guard)

    return sorted(mapped), ""


def _load_targets_suite(
    loader: unittest.TestLoader,
    tests_dir: str,
    targets: Sequence[str],
) -> unittest.TestSuite:
    """Build a TestSuite from file paths, globs, or pytest/dotted test selectors."""
    suite = unittest.TestSuite()
    for target in targets:
        norm = _normalize_test_target(target)
        if norm.endswith(".py") or "*" in norm:
            suite.addTests(loader.discover(start_dir=tests_dir, pattern=os.path.basename(norm)))
        else:
            suite.addTests(loader.loadTestsFromName(norm))
    return suite


_BASE_TEMP_PREFIXES = (
    "along-test-",
    "along-test-run-",
    "along-pytest-",
    "along-home-",
    "along-fixture-",
    "along-closeout-git-",
    "along-closeout-scenario-",
    "along-closeout-remote-",
    "along-closeout-test-",
    "along-wt-test-",
    "along-nongit-",
    "along-nohead-",
    "along-ws-test-",
    "along-ws-child-",
    "along-wt-harden-",
    "along-destructive-",
    "along_entity_refs",
    "along-tlu-",
    "along-record-git-",
    "along-gitgates-",
    "along_wrap_engine",
    "along_retired_",
    "along-shell-result-",
)


def _collect_suite_temp_prefixes(repo_root: str) -> List[str]:
    """Collect suite temp-dir prefixes from tests/*.py plus migrated legacy prefixes."""
    prefixes: Set[str] = set(_BASE_TEMP_PREFIXES)
    tests_dir = os.path.join(repo_root, "tests")
    if os.path.isdir(tests_dir):
        temp_funcs = {
            "mkdtemp",
            "mkstemp",
            "TemporaryDirectory",
            "make_repo_fixture",
            "repo_fixture",
            "make_installer_checkout",
            "installer_checkout",
        }
        for name in sorted(os.listdir(tests_dir)):
            if not name.endswith(".py"):
                continue
            path = os.path.join(tests_dir, name)
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    tree = ast.parse(handle.read(), filename=path)
            except (OSError, SyntaxError):
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                func_name = ""
                if isinstance(node.func, ast.Name):
                    func_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    func_name = node.func.attr
                if func_name not in temp_funcs:
                    continue
                for kw in node.keywords:
                    if kw.arg == "prefix" and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                        val = kw.value.value
                        if val and val.strip() and val.strip() != "along":
                            prefixes.add(val)
    return sorted(prefixes)


def _dir_size_bytes(path: str) -> int:
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        dirs[:] = [d for d in dirs if not os.path.islink(os.path.join(root, d))]
        for name in files:
            fpath = os.path.join(root, name)
            if os.path.islink(fpath):
                continue
            try:
                total += os.lstat(fpath).st_size
            except OSError:
                continue
    return total


def _handle_clean_temp(repo_root: str, apply: bool) -> int:
    prefixes = _collect_suite_temp_prefixes(repo_root)
    candidates = testenv.legacy_temp_candidates(prefixes=prefixes, max_age_hours=24)
    total_bytes = sum(_dir_size_bytes(p) for p in candidates)
    size_mb = total_bytes / (1024 * 1024)
    noun = "directory" if len(candidates) == 1 else "directories"
    print(f"{len(candidates)} {noun}, {size_mb:.1f} MB")
    for path in candidates:
        print(path)
        if apply and not os.path.islink(path):
            testenv.rmtree_robust(path)
    return 0


def _leftover_prefix(name: str) -> str:
    for sep in ("-", "_"):
        idx = name.rfind(sep)
        if idx > 0:
            return name[:idx + 1]
    return name


def _report_leftovers(report: testenv.RunReport, exit_code: int) -> int:
    hermetic_left = [p for p in report.leftovers if os.path.basename(p).startswith("along-test-")]
    legacy_left = [p for p in report.leftovers if not os.path.basename(p).startswith("along-test-")]

    if hermetic_left:
        noun = "directory" if len(hermetic_left) == 1 else "directories"
        print(
            f"[Error] Leak check: {len(hermetic_left)} temp {noun} created through tests/hermetic.py were not removed:",
            file=sys.stderr,
        )
        for path in hermetic_left:
            print(f"  - {os.path.basename(path)}", file=sys.stderr)

    if legacy_left:
        noun = "directory" if len(legacy_left) == 1 else "directories"
        prefixes = ", ".join(sorted({_leftover_prefix(os.path.basename(p)) for p in legacy_left}))
        print(
            f"[Notice] {len(legacy_left)} legacy temp {noun} left by tests not yet using hermetic.temp_dir (removed with the run root): {prefixes}",
            file=sys.stderr,
        )

    if hermetic_left and exit_code == 0:
        return 1
    return exit_code


def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    if repo_root not in sys.path:
        sys.path.insert(0, repo_root)

    if "--clean-temp" in sys.argv[1:]:
        sys.exit(_handle_clean_temp(repo_root, apply="--yes" in sys.argv[1:]))

    quiet = any(arg in ("-q", "--quiet") for arg in sys.argv[1:])

    # Pre-Flight Syntax Gate: halt before test discovery if syntax errors exist
    if not gates.syntax_gate(repo_root, label="Pre-Flight Syntax Gate", quiet=quiet):
        print("[CRITICAL] Syntax validation failed before test discovery. Aborting.", file=sys.stderr)
        sys.exit(1)

    run = testenv.start_run()
    exit_code = 0
    report: Optional[testenv.RunReport] = None
    try:
        tests_dir = os.path.join(repo_root, "tests")
        if tests_dir not in sys.path:
            sys.path.insert(0, tests_dir)

        os.environ["ALONG_TEST_RUNNER"] = "1"
        # The suite must not see the agent session that launched it: gates bind per session id.
        from alongkit import session
        for var in session.SESSION_ENV_VARS:
            os.environ.pop(var, None)

        is_doc = any(arg in ("--doc", "--doc-tests") for arg in sys.argv[1:])

        # Parse CLI arguments for options (-q, --slowest, -k, --unit, --fast, -n) and test targets
        k_pattern = None
        is_unit = False
        xdist_workers = None
        positional_args = []
        i = 1
        while i < len(sys.argv):
            arg = sys.argv[i]
            if arg in ("-q", "--quiet", "--doc", "--doc-tests"):
                i += 1
                continue
            elif arg.startswith("--slowest="):
                i += 1
                continue
            elif arg in ("--unit", "--fast"):
                is_unit = True
                i += 1
                continue
            elif arg == "-n":
                if i + 1 < len(sys.argv):
                    xdist_workers = sys.argv[i + 1]
                    i += 2
                    continue
                else:
                    print("[Error] Option '-n' requires an argument (<count> or 'auto').", file=sys.stderr)
                    sys.exit(2)
            elif arg.startswith("-n="):
                xdist_workers = arg.split("=", 1)[1]
                i += 1
                continue
            elif arg.startswith("-n") and len(arg) > 2 and not arg.startswith("-no"):
                xdist_workers = arg[2:]
                i += 1
                continue
            elif arg == "-k":
                if i + 1 < len(sys.argv):
                    k_pattern = sys.argv[i + 1]
                    i += 2
                    continue
                else:
                    print("[Error] Option '-k' requires a pattern argument.", file=sys.stderr)
                    sys.exit(2)
            elif arg.startswith("-k="):
                k_pattern = arg.split("=", 1)[1]
                i += 1
                continue
            elif arg.startswith("-k") and len(arg) > 2:
                k_pattern = arg[2:]
                i += 1
                continue
            elif not arg.startswith("-"):
                positional_args.append(arg)
                i += 1
            else:
                i += 1

        if xdist_workers is not None and xdist_workers.strip().lower() in ("0", "none", "false"):
            xdist_workers = None
            force_sequential = True
        else:
            force_sequential = False

        # Affected mode: map ALONG_ATTRIBUTED_FILES to covered tests + guard tests, or fall back to full suite.
        env_test_mode = (os.environ.get("ALONG_TEST_MODE") or "").strip().lower()
        affected_targets: Optional[List[str]] = None
        effective_record_mode = env_test_mode or "full"
        if env_test_mode == "affected" and not positional_args and not is_doc and not k_pattern:
            attr_path = (os.environ.get("ALONG_ATTRIBUTED_FILES") or "").strip()
            if not attr_path:
                print("-> [affected] ALONG_ATTRIBUTED_FILES is not set; falling back to full suite.", flush=True)
                effective_record_mode = "full"
            else:
                attributed = _read_attributed_files(attr_path)
                if attributed is None:
                    print(
                        f"-> [affected] Could not read ALONG_ATTRIBUTED_FILES ({attr_path}); falling back to full suite.",
                        flush=True,
                    )
                    effective_record_mode = "full"
                else:
                    affected_targets, fallback_reason = _resolve_affected_tests(repo_root, attributed)
                    if affected_targets is None:
                        print(f"-> [affected] {fallback_reason}; falling back to full suite.", flush=True)
                        effective_record_mode = "full"
                    else:
                        print(
                            f"-> [affected] Running {len(affected_targets)} test file(s): {', '.join(affected_targets)}",
                            flush=True,
                        )
                        effective_record_mode = "affected"

        # Every run is recorded; the Stop gate reads the records, never command lines. A `--doc`
        # run records `doc`, a run of a target, `-k` or `--unit` records `targeted`: neither
        # stands for a run of the tree [debt--gates-drop-command-parsing].
        run_started = testruns.now_iso()
        if is_doc:
            record_mode, record_scope = testruns.MODE_DOC, ""
        elif positional_args or k_pattern or is_unit:
            record_mode, record_scope = testruns.MODE_TARGETED, ""
        else:
            record_mode = effective_record_mode
            record_scope = os.environ.get("ALONG_TEST_SCOPE", "") if record_mode == "scoped" else ""
        run_tree = testruns.tree_hash(repo_root)

        def _record(ok: bool) -> None:
            testruns.record_run(repo_root, ok, run_tree, "test.py", mode=record_mode, scope=record_scope,
                                started=run_started)

        use_xdist_auto = (
            xdist_workers is None
            and not force_sequential
            and not positional_args
            and not is_doc
            and not k_pattern
            and os.environ.get("ALONG_NO_XDIST") != "1"
            and (affected_targets is None or len(affected_targets) > AFFECTED_XDIST_THRESHOLD)
        )
        if use_xdist_auto:
            try:
                import xdist  # noqa: F401
                xdist_workers = "auto"
            except ImportError:
                pass

        if xdist_workers:
            try:
                import xdist  # noqa: F401
                has_xdist = True
            except ImportError:
                has_xdist = False

            if not has_xdist:
                print("[Notice] pytest-xdist is not installed; falling back to sequential test runner.", file=sys.stderr)
            else:
                from test_zz_hermetic_suite import (
                    TestSuiteLeavesTheRepositoryAlone,
                    classify_snapshot_changes,
                    porcelain_snapshot,
                )
                baseline = porcelain_snapshot(repo_root)
                pytest_tmp_root = os.path.join(run.root, "pytest")
                os.makedirs(pytest_tmp_root, exist_ok=True)
                pytest_cmd = [
                    sys.executable, "-m", "pytest",
                    f"-n={xdist_workers}",
                    "--dist=loadfile",
                    "-p", "no:cacheprovider",
                    f"--basetemp={os.path.join(pytest_tmp_root, 'basetemp')}",
                ]
                if quiet:
                    pytest_cmd.append("-q")
                if is_unit:
                    pytest_cmd.extend(["-m", "not integration"])
                if k_pattern:
                    pytest_cmd.extend(["-k", k_pattern])
                if positional_args:
                    pytest_cmd.extend(positional_args)
                elif affected_targets:
                    pytest_cmd.extend(affected_targets)

                env = dict(os.environ, ALONG_TEST_RUNNER="pytest")
                res = subprocess.run(pytest_cmd, cwd=repo_root, env=env)
                if res.returncode != 0:
                    _record(False)
                    sys.exit(res.returncode)

                # In full or affected runs, execute the hermetic test serially against the pre-run baseline
                if not is_unit and not positional_args and not k_pattern and not is_doc:
                    after = porcelain_snapshot(repo_root)
                    if after is not None and baseline is not None:
                        report = classify_snapshot_changes(baseline, after, repo_root)
                        if report:
                            print(
                                "[Error] Hermeticity violation after parallel run:\n" + "\n".join(report),
                                file=sys.stderr,
                            )
                            _record(False)
                            sys.exit(1)

                    meta_suite = unittest.TestSuite([
                        TestSuiteLeavesTheRepositoryAlone("test_02_no_test_targets_the_repository_root"),
                        TestSuiteLeavesTheRepositoryAlone("test_03_no_unapproved_derived_projections_are_tracked"),
                        TestSuiteLeavesTheRepositoryAlone("test_04_temp_cleanup_uses_hermetic_helper"),
                    ])
                    meta_res = unittest.TextTestRunner(verbosity=0 if quiet else 1).run(meta_suite)
                    if not meta_res.wasSuccessful():
                        _record(False)
                        sys.exit(1)

                _record(True)
                sys.exit(0)

        loader = unittest.TestLoader()
        normalized_args = [_normalize_test_target(a) for a in positional_args]

        if is_doc:
            suite = _load_targets_suite(loader, tests_dir, gates.get_doc_tests(repo_root))
        elif normalized_args:
            suite = _load_targets_suite(loader, tests_dir, normalized_args)
        elif affected_targets:
            suite = _load_targets_suite(loader, tests_dir, affected_targets)
        else:
            suite = loader.discover(start_dir=tests_dir, pattern="test_*.py")

        if is_unit:
            suite = _filter_suite_exclude_integration(suite)

        if k_pattern:
            suite = _filter_suite_by_pattern(suite, k_pattern)

        # Zero-Test Safeguard: reject runs that collected 0 tests
        if suite.countTestCases() == 0:
            print("[Error] No tests collected matching the specified arguments or pattern.", file=sys.stderr)
            sys.exit(1)

        runner = TimingTestRunner(verbosity=1 if quiet else 2)
        result = runner.run(suite)

        # Zero-Test Safeguard: reject runs that executed 0 tests
        if result.testsRun == 0:
            print("[Error] Zero tests were executed.", file=sys.stderr)
            sys.exit(1)

        durations = sorted(getattr(result, "durations", []), key=lambda x: x[0], reverse=True)
        slowest_limit = 5
        for a in sys.argv[1:]:
            if a.startswith("--slowest="):
                try:
                    slowest_limit = int(a.split("=")[1])
                except ValueError:
                    pass
        if not quiet and durations and slowest_limit > 0:
            top = durations[:slowest_limit]
            print(f"\nSlowest tests (top {len(top)}):")
            for dur, tid in top:
                print(f"  {dur:6.2f}s  {tid}")

        # [feat--test-gate-cost-reduction] REQ-1 & REQ-6, [feat--test-gate-scope] REQ-6: every run is
        # recorded; only full / affected / scoped records stand for a run of the tree.
        _record(result.wasSuccessful())

        if not result.wasSuccessful():
            note = testruns.baseline_note(repo_root)
            if note:
                print(note, file=sys.stderr)

        sys.exit(0 if result.wasSuccessful() else 1)
    except SystemExit as exc:
        code = exc.code
        exit_code = code if isinstance(code, int) else (1 if code else 0)
    finally:
        report = testenv.finish_run(run)

    if report is not None and report.leftovers:
        exit_code = _report_leftovers(report, exit_code)
    if run.owner and report is not None and not report.removed:
        print(f"[Notice] Could not fully remove test run root: {run.root}", file=sys.stderr)
    sys.exit(exit_code)

if __name__ == "__main__":
    main()
