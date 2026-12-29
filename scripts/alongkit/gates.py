#!/usr/bin/env python3
"""
alongkit.gates - Pre-commit and pre-release quality gates.

`along_commit.py` and `along_version_bump.py` each carried their own copy of
`run_precommit_tests` and `sanitize_typography`, differing only in the label they print.
The consequence is not hypothetical: the release engine's copy discarded the sanitizer's
output entirely, so a release could not report what it had rewritten, while the commit
engine detected changes by string-matching the tool's own stdout.

Whether the sanitizer may rewrite unattended is settled by
ADR-2026-09-01--typography-rule-scope and `[bug--typography-sanitizer-destroys-non-utf8-files]`:
it may not. `typography_gate` runs in check mode, reports what it found, and returns
False; the caller aborts and the human decides. Rewriting requires an explicit
`allow_fix`, which the engines expose as `--fix-typography`.

Gates run BEFORE the mutations they guard. The release engine used to bump the version,
rewrite the tree, and flip milestone files first, then run the tests, then print
"Release aborted" over a half-released tree with no way back. A gate that reports after
the fact is not a gate. See
`[bug--release-engine-mutates-before-tests-and-reinstalls-globals]` and
`alongkit.transaction`, which supplies the rollback for the mutations themselves.
"""


from __future__ import annotations
if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: python .along/scripts/test.py"
    )


import ast
from dataclasses import dataclass
import json
import os
import sys
import tempfile
from typing import List, Optional, Sequence, Tuple

from . import bootstrap, proc, repo, sanitizer, session, testruns, textio


def detect_test_command(repo_root: str) -> Optional[List[str]]:
    """The first resolved command that runs this repository's tests, or None when there are none."""
    from . import lifecycle

    runner = lifecycle.resolve_test_runner(repo_root)
    return runner.commands[0] if runner.commands else None


#: Outcomes of `run_test_gate`.
TESTS_PASSED = "passed"
TESTS_FAILED = "failed"
TESTS_MISCONFIGURED = "misconfigured"
TESTS_NONE_EXECUTED = "no-tests"
TESTS_POLICY_INVALID = "policy-invalid"
TESTS_SKIPPED = "skipped"
_GATE_OK = (TESTS_PASSED, TESTS_SKIPPED)


UNCONFIGURED_MARKER = "# Status: unconfigured"


def is_unconfigured_hook(path: str) -> bool:
    """True when `path` is a lifecycle hook still rendered from the unconfigured template."""
    if not path.endswith(".py") or not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as handle:
            return UNCONFIGURED_MARKER in handle.read(500)
    except OSError:
        return False


def run_repository_tests(repo_root: str, label: str = "Quality Gate") -> bool:
    """Run the repository's tests, printing the outcome. True when the gate passes."""
    return run_test_gate(repo_root, label) in _GATE_OK


def test_gate_abort_reason(outcome: str) -> str:
    """One line for a caller that aborts on `outcome` (commit, wrap, closeout, bump)."""
    return {
        TESTS_MISCONFIGURED: "the test hook is misconfigured (see above)",
        TESTS_NONE_EXECUTED: "the test run executed no tests (see above)",
        TESTS_POLICY_INVALID: "the verify policy in .along/config.yaml is invalid (see above)",
    }.get(outcome, "automated tests failed")


def run_test_gate(repo_root: str, label: str = "Quality Gate",
                  slug: Optional[str] = None,
                  files: Optional[Sequence[str]] = None) -> str:
    """Run the repository's test gate under its verify policy; one of the TESTS_* outcomes.

    `verify.tests = "none"` runs the declared checks instead. Under `required` (default) a
    run that exits 0 without executing tests fails, and a hook that cannot run at all is
    reported as misconfigured, not as failing tests. [bug--test-gate-no-tests-policy]
    """
    from . import entities, lifecycle, verify

    policy = verify.load_effective_policy(repo_root, slug)
    issue_type = None
    if slug:
        from . import entities
        iss = entities.find_issue_by_slug(repo_root, slug)
        if iss:
            issue_type = iss.get("type") or (iss.get("frontmatter") or {}).get("type")
    problems = verify.policy_problems(repo_root, policy, issue_type=issue_type)
    if problems:
        source_desc = f"issue {slug}" if policy.source == "issue" else ".along/config.yaml"
        print(f"[Error] {label}: invalid verify policy in {source_desc}:\n"
              + "\n".join(f"  - {p}" for p in problems), file=sys.stderr)
        return TESTS_POLICY_INVALID
    if policy.tests == verify.TESTS_NONE:
        print(f"-> [{label}] {policy.describe()}")
        return TESTS_PASSED if verify.run_checks(repo_root, policy.checks, label) else TESTS_FAILED

    if files and verify.docs_only_change(repo_root, files):
        print(f"-> [{label}] Only documentation / Along state changes: tests skipped. tests: skipped (docs-only change)")
        return TESTS_SKIPPED

    print(f"-> [{label}] {policy.describe()}")
    mode = policy.hook_mode()
    scope = policy.scope if mode == "scoped" else ""
    if mode == "affected" and not files:
        mode = "full"
        print(f"-> [{label}] affected mode has no attributed files; falling back to full suite.")

    runner = lifecycle.resolve_test_runner(repo_root)
    if runner.note:
        print(runner.note)
    if runner.source == "workspace-skip":
        return TESTS_SKIPPED
    cmd = runner.commands[0] if runner.commands else None
    if not cmd:
        if policy.declared:
            if repo.is_intentional_subproject(repo_root) or entities.ancestor_contexts(repo_root):
                print(f"-> [{label}] tests: none (subproject has no tests)")
                return TESTS_SKIPPED
            print(f"[Error] {label}: verify.tests is \"required\" but no test command was found. "
                  "Add .along/scripts/test.py, or set verify.tests = \"none\".", file=sys.stderr)
            return TESTS_MISCONFIGURED
        return TESTS_SKIPPED
    if is_unconfigured_hook(cmd[-1]):
        # [bug--unconfigured-test-hook-reports-pass]: the placeholder exits 0 without
        # running anything, which must not read as a pass.
        if policy.declared:
            print(f"[Error] {label}: .along/scripts/test.py is the unconfigured placeholder while "
                  "verify.tests is \"required\".", file=sys.stderr)
            return TESTS_MISCONFIGURED
        print(f"[Warning] {label}: tests are not configured (.along/scripts/test.py is the "
              "unconfigured placeholder); nothing was verified. Declare verify.tests in "
              ".along/config.yaml.", file=sys.stderr)
        return TESTS_SKIPPED

    # [feat--parallel-session-closeout] REQ-8: one run per completion; a green run on the
    # same tree (Along state and KB projections aside) is reused.
    started = testruns.now_iso()
    tree = testruns.tree_hash(repo_root)
    reused = testruns.green_run_for(repo_root, tree, mode=mode, scope=scope)
    if reused:
        print(f"-> [{label}] Tests passed on this tree at {reused.get('ts')} ({reused.get('source')}); "
              "not running them again.")
        return TESTS_PASSED

    tmp_files_path = None
    try:
        extra_env = {
            "ALONG_TEST_MODE": mode,
            "ALONG_TEST_SCOPE": scope,
            "ALONG_ATTRIBUTED_FILES": "",
        }
        if mode == "affected" and files:
            fd, tmp_files_path = tempfile.mkstemp(prefix="along-attributed-", suffix=".txt")
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as h:
                rel_prefix = (
                    repo.normalize_posix(repo.canonical_relpath(repo_root, runner.root)).rstrip("/")
                    if runner.root != repo_root and repo.is_within(repo_root, runner.root)
                    else ""
                )
                for p in files:
                    if os.path.isabs(p):
                        abs_p = p
                    else:
                        cand_repo = os.path.join(repo_root, p)
                        cand_runner = os.path.join(runner.root, p)
                        norm_p = repo.normalize_posix(p).lstrip("./")
                        if (
                            rel_prefix not in ("", ".")
                            and not os.path.exists(cand_repo)
                            and (norm_p.startswith(rel_prefix + "/") or os.path.exists(cand_runner))
                        ):
                            abs_p = cand_runner
                        else:
                            abs_p = cand_repo
                    if not repo.is_within(abs_p, runner.root):
                        continue
                    h.write(repo.normalize_posix(repo.canonical_relpath(abs_p, runner.root)) + "\n")
            extra_env["ALONG_ATTRIBUTED_FILES"] = tmp_files_path

        hook_env = proc.child_env(extra=extra_env)
        candidates = runner.commands if runner.source == "detected" else [cmd]
        res = None
        output = ""
        executed = None
        for idx, candidate in enumerate(candidates):
            cmd = candidate
            problem = lifecycle.runner_problem(cmd, runner.root)
            if problem:
                print(f"[Error] {label}: {problem}.", file=sys.stderr)
                return TESTS_MISCONFIGURED
            print(f"-> [{label}] Running automated tests: {' '.join(cmd)}")
            # No anomaly classification: a failing suite prints fixture signatures such as
            # "bad signature" [bug--breaker-trips-on-test-output].
            res = proc.run_capture(cmd, cwd=runner.root, env=hook_env)
            output = res.stdout + "\n" + res.stderr
            executed = lifecycle.tests_ran(cmd, output, runner.root) if res.ok else None
            if res.ok and executed == 0 and idx + 1 < len(candidates):
                next_cmd = candidates[idx + 1]
                print(f"-> [{label}] {' '.join(cmd)}: 0 tests discovered; trying {' '.join(next_cmd)}")
                continue
            break
        passed = res.ok and executed != 0
        testruns.record_run(repo_root, passed, tree, label, mode=mode, scope=scope, started=started)
        session.trace_test_run(repo_root, passed, label)
        if passed:
            print(f"-> [{label}] All tests passed successfully.")
            return TESTS_PASSED

        if res.ok:
            if repo.is_intentional_subproject(repo_root) or entities.ancestor_contexts(repo_root):
                print(f"-> [{label}] tests: none (subproject has no tests)")
                return TESTS_SKIPPED
            print(f"[Error] {label}: {' '.join(cmd)} exited 0 but executed no tests: nothing is verified. "
                  "Point .along/scripts/test.py at the tests, or set verify.tests = \"none\".", file=sys.stderr)
            return TESTS_NONE_EXECUTED
        detail = verify.misconfiguration(output, res.returncode)
        if detail:
            print(f"[Error] {label}: {verify.misconfiguration_message(detail)}", file=sys.stderr)
        else:
            print(f"[Error] {label}: automated tests failed.\n", file=sys.stderr)
            note = testruns.baseline_note(repo_root)
            if note:
                print(note, file=sys.stderr)
        if res.stdout:
            print(res.stdout, file=sys.stderr)
        if res.stderr:
            print(res.stderr, file=sys.stderr)
        return TESTS_MISCONFIGURED if detail else TESTS_FAILED
    finally:
        if tmp_files_path and os.path.exists(tmp_files_path):
            try:
                os.unlink(tmp_files_path)
            except OSError:
                pass


def link_integrity_gate(repo_root: str, label: str = "Quality Gate", strict: bool = True) -> bool:
    """Verify that every relative Markdown link resolves. True when the caller may proceed.

    Delegates to the Knowledge Base engine in `--check` mode (`--strict` by default), which walks the
    whole tree, resolves links against disk, and exits non-zero on a broken one. `--check`
    is the engine's read-only mode: nothing is rewritten, no index is recompiled, so this
    is safe to run before a release has mutated anything.

    A repository without the engine (a consumer project with only the skills installed)
    passes: there is nothing to check with, and a missing optional tool must not block a
    release.
    """
    engine = repo.resolve_tool_script("along_kb_sync.py", repo_root)
    if not engine:
        return True

    print(f"-> [{label}] Verifying Markdown link integrity...")
    cmd = [engine, repo_root, "--check"]
    if strict:
        cmd.append("--strict")
    res = proc.run_python(cmd, cwd=repo_root)
    if res.ok:
        print(f"-> [{label}] Link integrity verified.")
        return True

    print(f"[Error] {label}: link integrity check failed.\n", file=sys.stderr)
    for stream in (res.stdout, res.stderr):
        if stream:
            print(stream, file=sys.stderr)
    return False


def run_sanitizer(repo_root: str, verbose: bool = True,
                  mode: str = sanitizer.Mode.CHECK,
                  **options) -> sanitizer.Report:
    """Inspect `repo_root` for banned typography and return the structured report.

    Runs in-process rather than shelling out to `sanitize_typography.py`: the policy
    lives in `alongkit.sanitizer`, so there is nothing a subprocess adds except a
    stdout string to parse. That string is exactly what the commit engine used to
    grep (`"Total files sanitized: 0" not in res.stdout`), and it is what
    `[bug--typography-sanitizer-destroys-non-utf8-files]` REQ-5 removes.

    Defaults to check mode, so calling this never modifies a file by accident.
    """
    report = sanitizer.run(repo_root, mode=mode, **options)
    if verbose and not report.clean:
        print(f"-> [Typography] {sanitizer.format_report(report)}")
    return report


def typography_gate(repo_root: str, label: str = "Quality Gate",
                    allow_fix: bool = False, **options) -> bool:
    """The pre-commit and pre-release typography gate. True when the caller may proceed.

    With `allow_fix` the banned characters are replaced and the gate passes; without
    it nothing is written and a finding fails the gate. An automated path must never
    rewrite a user's files without being told to: the previous behaviour was a
    repository-wide rewrite before every commit, with a lossy read that deleted the
    contents of any file that was not valid UTF-8.

    Files that could not be decoded are always reported, in both outcomes: they are
    the ones the old tool destroyed silently, so their names belong in the log even
    when the run is otherwise clean.
    """
    mode = sanitizer.Mode.WRITE if allow_fix else sanitizer.Mode.CHECK
    report = run_sanitizer(repo_root, verbose=False, mode=mode, **options)

    for skipped in report.skipped:
        print(f"-> [{label}] typography: skipped {skipped.path} ({skipped.reason})")

    if report.clean:
        print(f"-> [{label}] Typography clean ({report.files_scanned} files scanned).")
        return True

    if allow_fix:
        print(f"-> [{label}] Typography repaired:\n{sanitizer.format_report(report)}")
        return True

    print(f"[Error] {label}: banned typography found.\n"
          f"{sanitizer.format_report(report)}\n"
          "Re-run with --fix-typography to apply these replacements, or fix them by hand.",
          file=sys.stderr)
    return False


@dataclass(frozen=True)
class ExceptionViolation:
    """A violation of the exception-handling quality gate."""
    path: str
    line: int
    message: str


@dataclass(frozen=True)
class PathViolation:
    """A violation of the canonical path quality gate."""
    path: str
    line: int
    message: str


ENTITY_INTEGRITY_GATE = "entity_reference_integrity"


def entity_integrity_errors(repo_root: str) -> List[str]:
    """Dangling references and enum violations as "path: message" lines (empty when clean).

    The other `validate_entities` findings (missing dates, slug/filename drift) stay with
    `along doctor --entities`; this gate owns what the graph and the enums need.
    """
    from . import entities
    report = entities.validate_entities(repo_root)
    return [f"{repo.normalize_posix(rel)}: {msg}" for rel, msg in report["errors"]
            if entities.is_integrity_error(msg)]


def split_entity_integrity_errors(repo_root: str) -> Tuple[List[str], List[str]]:
    """`entity_integrity_errors` split into (new, pre-existing) against `HEAD`.

    A problem already present at `HEAD` is pre-existing: it was not introduced by the
    current change, so the gates report it without blocking. Without a `HEAD` every
    problem is new. [bug--entity-gate-blocks-preexisting-problems]
    """
    from . import gitgates
    problems = entity_integrity_errors(repo_root)
    if not problems:
        return [], []
    baseline = gitgates.baseline_entity_problems(repo_root)
    if not baseline:
        return problems, []
    known = {f"{location}: {message}" for location, message in baseline}
    return ([p for p in problems if p not in known], [p for p in problems if p in known])


def report_preexisting_entity_problems(old: List[str], label: str, limit: int = 10) -> None:
    """Print pre-existing entity problems as a non-blocking warning."""
    if not old:
        return
    print(f"[Warning] {label}: {len(old)} pre-existing entity graph problem(s) at HEAD, "
          "not blocking [gate: entity-reference-integrity]:", file=sys.stderr)
    for line in old[:limit]:
        print(f"   - {line}", file=sys.stderr)
    if len(old) > limit:
        print(f"   ... {len(old) - limit} more", file=sys.stderr)
    print("   Inspect them with `along doctor --entities` (`--fix` drops dangling milestone "
          "fields).", file=sys.stderr)


def entity_integrity_gate(repo_root: str, label: str = "Quality Gate") -> bool:
    """[gate: entity-reference-integrity] for the wrap and projection-sync stages.

    Dangling references and schema / enum violations the current change introduces fail
    the gate in `enforce` mode; in `shadow` mode (`.along/config.yaml` hooks mode or gate
    override) they are reported and the caller proceeds. Problems already present at
    `HEAD` are printed as a warning and never fail it. True when the caller may proceed.
    """
    from .hooks import config as hook_config

    problems, old = split_entity_integrity_errors(repo_root)
    report_preexisting_entity_problems(old, label)
    if not problems:
        return True
    enforcing = hook_config.load_config(repo_root).is_enforcing(ENTITY_INTEGRITY_GATE)
    level = "Error" if enforcing else "Warning"
    print(f"[{level}] {label}: entity graph has {len(problems)} new problem(s) "
          "[gate: entity-reference-integrity]:", file=sys.stderr)
    for line in problems:
        print(f"   - {line}", file=sys.stderr)
    print("   Fix the references, or use `along issue rename` / `along issue supersede` "
          "instead of deleting a referenced entity.", file=sys.stderr)
    return not enforcing


def _catches_generic_exception(node_type: Optional[ast.AST]) -> bool:
    if node_type is None:
        return False
    if isinstance(node_type, ast.Name) and node_type.id in ("Exception", "BaseException"):
        return True
    if isinstance(node_type, ast.Tuple):
        return any(_catches_generic_exception(elt) for elt in node_type.elts)
    return False


def find_exception_violations_in_code(source: str, filename: str = "<unknown>") -> List[ExceptionViolation]:
    """Parse Python source and detect banned exception handling patterns:
    - Bare 'except:' clauses without exception types
    - Swallowed generic 'except Exception:' or 'except BaseException:' with pass/continue or no re-raise
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    violations: List[ExceptionViolation] = []
    str_types = (ast.Constant, getattr(ast, "Str", ()))
    for node in ast.walk(tree):
        if isinstance(node, ast.ExceptHandler):
            # Check 1: bare except:
            if node.type is None:
                violations.append(
                    ExceptionViolation(
                        path=filename,
                        line=node.lineno,
                        message="bare 'except:' clause is forbidden; specify narrow exception types",
                    )
                )
            # Check 2: catch generic Exception / BaseException
            elif _catches_generic_exception(node.type):
                has_raise = any(isinstance(child, ast.Raise) for child in ast.walk(node))
                if not has_raise:
                    is_swallowed = all(
                        isinstance(stmt, (ast.Pass, ast.Continue)) or
                        (isinstance(stmt, ast.Expr) and isinstance(getattr(stmt, "value", None), str_types))
                        for stmt in node.body
                    )
                    reason = (
                        "swallowed generic exception (pass/continue)"
                        if is_swallowed
                        else "generic Exception caught without re-raising"
                    )
                    violations.append(
                        ExceptionViolation(
                            path=filename,
                            line=node.lineno,
                            message=f"{reason}; narrow to specific exceptions or re-raise",
                        )
                    )
    violations.sort(key=lambda v: v.line)
    return violations


def check_exception_handling(repo_root: str,
                             target_dirs: Optional[List[str]] = None) -> List[ExceptionViolation]:
    """Inspect Python files in target directories for banned exception handling.

    Defaults to scanning `scripts/` and `dashboard/`.
    """
    if target_dirs is None:
        target_dirs = ["scripts", "dashboard"]

    violations: List[ExceptionViolation] = []
    for target in target_dirs:
        target_path = os.path.join(repo_root, target)
        if not os.path.exists(target_path):
            continue
        if os.path.isfile(target_path) and target_path.endswith(".py"):
            rel_path = repo.safe_relpath(target_path, repo_root).replace("\\", "/")
            try:
                with open(target_path, "r", encoding="utf-8", errors="replace") as f:
                    code = f.read()
                violations.extend(find_exception_violations_in_code(code, rel_path))
            except (OSError, UnicodeDecodeError):
                pass
            continue

        for root, dirs, files in os.walk(target_path):
            dirs[:] = [d for d in dirs if d not in repo.IGNORED_DIRS and d != "__pycache__"]
            for file in sorted(files):
                if not file.endswith(".py"):
                    continue
                file_path = os.path.join(root, file)
                rel_path = repo.safe_relpath(file_path, repo_root).replace("\\", "/")
                try:
                    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                        code = f.read()
                    violations.extend(find_exception_violations_in_code(code, rel_path))
                except (OSError, UnicodeDecodeError):
                    pass

    return violations


def exception_handling_gate(repo_root: str, label: str = "Quality Gate") -> bool:
    """Quality gate enforcing clean exception handling across scripts/ and dashboard/."""
    violations = check_exception_handling(repo_root)
    if not violations:
        print(f"-> [{label}] Exception handling clean (zero swallowed generic exceptions).")
        return True

    print(f"[Error] {label}: banned exception handling detected ({len(violations)} violation(s)):", file=sys.stderr)
    for v in violations:
        print(f"   - {v.path}:{v.line}: {v.message}", file=sys.stderr)
    return False


def find_relpath_violations_in_code(source: str, filename: str = "<unknown>") -> List[PathViolation]:
    """Parse Python source and detect raw os.path.relpath calls.

    Repository engines must use repo.canonical_relpath or repo.safe_relpath
    to avoid 8.3 short name and symlink mismatches on Windows.
    """
    try:
        tree = ast.parse(source, filename=filename)
    except SyntaxError:
        return []

    lines = source.splitlines()
    violations: List[PathViolation] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        is_relpath = False
        if (isinstance(func, ast.Attribute) and func.attr == "relpath" and
            isinstance(func.value, ast.Attribute) and func.value.attr == "path" and
            isinstance(func.value.value, ast.Name) and func.value.value.id == "os"):
            is_relpath = True
        elif isinstance(func, ast.Name) and func.id == "relpath":
            is_relpath = True

        if is_relpath:
            line_idx = getattr(node, "lineno", 1) - 1
            if line_idx < len(lines) and "along: allow-relpath" in lines[line_idx]:
                continue
            violations.append(
                PathViolation(
                    path=filename,
                    line=node.lineno,
                    message="raw os.path.relpath is forbidden; use repo.canonical_relpath or repo.safe_relpath",
                )
            )
    violations.sort(key=lambda v: v.line)
    return violations


def check_canonical_paths(repo_root: str,
                          target_dirs: Optional[List[str]] = None) -> List[PathViolation]:
    """Inspect Python files in target directories for raw os.path.relpath calls.

    Defaults to scanning scripts/alongkit/ (excluding repo.py which defines the primitives).
    """
    if target_dirs is None:
        target_dirs = [os.path.join("scripts", "alongkit")]

    violations: List[PathViolation] = []
    for target in target_dirs:
        target_path = os.path.join(repo_root, target)
        if not os.path.exists(target_path):
            continue
        for root, dirs, files in os.walk(target_path):
            dirs[:] = [d for d in dirs if d not in repo.IGNORED_DIRS and d != "__pycache__"]
            for file in sorted(files):
                if not file.endswith(".py") or file == "repo.py":
                    continue
                file_path = os.path.join(root, file)
                rel_path = repo.safe_relpath(file_path, repo_root).replace("\\", "/")
                try:
                    with open(file_path, "r", encoding="utf-8", errors="replace") as f:
                        code = f.read()
                    violations.extend(find_relpath_violations_in_code(code, rel_path))
                except (OSError, UnicodeDecodeError):
                    pass

    return violations


def canonical_path_gate(repo_root: str, label: str = "Quality Gate") -> bool:
    """Quality gate enforcing canonical path usage across scripts/alongkit/."""
    violations = check_canonical_paths(repo_root)
    if not violations:
        print(f"-> [{label}] Canonical path usage clean (zero raw os.path.relpath calls).")
        return True

    print(f"[Error] {label}: raw os.path.relpath detected ({len(violations)} violation(s)):", file=sys.stderr)
    for v in violations:
        print(f"   - {v.path}:{v.line}: {v.message}", file=sys.stderr)
    return False


def syntax_gate(repo_root: str, label: str = "Quality Gate",
                target_dirs: Optional[List[str]] = None,
                quiet: bool = False) -> bool:
    """Pre-flight syntax validation gate.

    Compiles Python source files across target directories using compileall and halts
    if any syntax or indentation error is detected. Emits human- and agent-readable
    diagnostic output naming the exact file, line number, and error message.
    """
    if target_dirs is None:
        target_dirs = ["scripts", "tests", ".along/scripts"]

    dirs_to_check = [
        d for d in target_dirs
        if os.path.exists(os.path.join(repo_root, d))
    ]
    if not dirs_to_check:
        return True

    if not quiet:
        print(f"-> [{label}] Verifying Python syntax integrity across {', '.join(dirs_to_check)}...")
    cmd = [sys.executable, "-m", "compileall", "-q"] + dirs_to_check
    res = proc.run_capture(cmd, cwd=repo_root)
    if res.ok:
        if not quiet:
            print(f"-> [{label}] Python syntax clean across {len(dirs_to_check)} target directory(ies).")
        return True

    print(f"[Error] {label}: Python syntax compilation failed.\n", file=sys.stderr)
    output = (res.stderr or "") + (res.stdout or "")
    if output.strip():
        print(output.strip(), file=sys.stderr)
    return False


def session_edited_files(repo_root: str) -> set:
    """Repository-relative POSIX paths the agent sessions recorded as edited.

    Union of `edited_files` over the shared and per-session activity traces in
    `.along/diagnostics/`.
    """
    diag = repo.diagnostics_dir(repo_root)
    traces = [os.path.join(diag, "activity_trace.json")]
    activity = os.path.join(diag, "activity")
    if os.path.isdir(activity):
        traces += [os.path.join(activity, f) for f in os.listdir(activity) if f.endswith(".json")]
    edited = set()
    for path in traces:
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict):
            edited.update(repo.normalize_posix(str(p)) for p in data.get("edited_files") or [])
    return edited


def _empty_changed_files(repo_root: str) -> Tuple[List[str], Optional[str]]:
    """0-byte modified or untracked files under `repo_root` (relative POSIX), and the git top.

    The git top is None when git cannot list changes; the whole tree is walked then.
    """
    def empty(path: str) -> bool:
        try:
            return os.path.isfile(path) and os.path.getsize(path) == 0
        except OSError:
            return False

    root = os.path.realpath(os.path.abspath(repo_root))
    res = proc.git(["status", "--porcelain", "-u", "--", "."], cwd=root)
    top_res = proc.git(["rev-parse", "--show-toplevel"], cwd=root) if res.ok else None
    top = os.path.realpath(top_res.out.strip()) if top_res is not None and top_res.ok else ""
    if not res.ok or not top:
        found = []
        for current, _, files in os.walk(root):
            if any(part in repo.IGNORED_DIRS for part in current.split(os.sep)):
                continue
            for f in files:
                p = os.path.join(current, f)
                if f != ".gitkeep" and empty(p):
                    found.append(repo.safe_relpath(p, root).replace("\\", "/"))
        return sorted(found), None

    found = []
    # Raw stdout: `out` strips the leading status column of the first line.
    for line in res.stdout.splitlines():
        if not line.strip():
            continue
        payload = line[3:].strip()
        if " -> " in payload:
            payload = payload.split(" -> ", 1)[1].strip()
        if payload.startswith('"') and payload.endswith('"'):
            payload = payload[1:-1]
        if os.path.basename(payload) == ".gitkeep":
            continue
        # Porcelain paths are relative to the git top, not to a subproject context.
        full_path = os.path.normpath(os.path.join(top, payload))
        rel = repo.canonical_relpath(full_path, root)
        if rel.startswith("../") or not empty(full_path):
            continue
        found.append(rel)
    return sorted(found), top


def zero_byte_working_tree_audit(repo_root: str) -> Tuple[List[str], List[str]]:
    """0-byte changed files as (blocking, warnings), relative POSIX paths.

    Blocking means likely corruption: a tracked file that was non-empty at `HEAD` and is
    now empty, or an empty file an agent session edited. Any other empty file (a
    placeholder elsewhere in the tree, an empty `__init__.py`) only warns.
    [bug--wrap-zero-byte-audit-unscoped]
    """
    found, top = _empty_changed_files(repo_root)
    if not found:
        return [], []
    edited = session_edited_files(repo_root)
    blocking, warnings = [], []
    root = os.path.realpath(repo_root)
    for rel in found:
        truncated = False
        if top:
            top_rel = repo.canonical_relpath(os.path.join(root, rel), top)
            size = proc.git(["cat-file", "-s", f"HEAD:{top_rel}"], cwd=root)
            truncated = size.ok and size.out.strip().isdigit() and int(size.out.strip()) > 0
        (blocking if truncated or rel in edited else warnings).append(rel)
    return blocking, warnings


DEFAULT_DOC_TESTS: Tuple[str, ...] = (
    "test_context_budget.py",
    "test_sanitizer.py",
    "test_kb_sync.py",
    "test_kb_search.py",
    "test_skills_and_scripts.py",
)


def get_doc_tests(repo_root: str) -> List[str]:
    """Return declared doc_tests from .along/rules/gates.yaml (under test_before_stop),
    or the default Markdown-facing test set if none declared.
    [feat--test-gate-cost-reduction] REQ-2.
    """
    from . import verify
    declared = verify.test_gate_option(repo_root, "doc_tests", default=None)
    if isinstance(declared, list) and declared:
        return [str(t).strip() for t in declared if str(t).strip()]
    return list(DEFAULT_DOC_TESTS)


