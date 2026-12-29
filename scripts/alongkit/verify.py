"""
alongkit/verify.py - The repository's declared verification policy.

`.along/config.yaml`:

    {"verify": {"tests": "required" | "none", "reason": "", "tracked_by": "", "checks": []}}

`tests: "required"` (the default) means tests must actually run. `tests: "none"` is an
explicit, visible decision: it needs a `reason` and a `tracked_by` issue key (so the missing
tests stay on the board as debt) and runs the declared `checks` (`build`, `lint`,
`typecheck` lifecycle hooks) instead. A test hook that cannot run (missing npm script,
runner not found) is reported as misconfigured, never as failing tests.
[bug--test-gate-no-tests-policy]
"""

from __future__ import annotations

import fnmatch
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

if __name__ == "__main__":
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along test   (or: along doctor to see the verify policy)"
    )

from . import bootstrap, proc, repo, textio

TESTS_REQUIRED = "required"
TESTS_AFFECTED = "affected"
TESTS_SCOPED = "scoped"
TESTS_NONE = "none"
TEST_POLICIES = (TESTS_REQUIRED, TESTS_NONE)
ISSUE_TEST_POLICIES = (TESTS_REQUIRED, TESTS_AFFECTED, TESTS_SCOPED, TESTS_NONE)
#: Lifecycle hooks a `tests: none` policy may run instead of tests.
CHECK_NAMES = ("build", "lint", "typecheck", "webdev")


@dataclass
class VerifyPolicy:
    tests: str = TESTS_REQUIRED
    reason: str = ""
    tracked_by: str = ""
    checks: List[str] = field(default_factory=list)
    declared: bool = False
    scope: str = ""
    source: str = "default"
    issue: str = ""

    def describe(self) -> str:
        if self.source == "issue":
            issue_tag = f" (issue {self.issue})" if self.issue else ""
            if self.tests == TESTS_SCOPED:
                reason = f" - {self.reason}" if self.reason else ""
                checks = f"; checks: {', '.join(self.checks)}" if self.checks else ""
                return f"tests: scoped ({self.scope}){reason}{issue_tag}{checks}"
            if self.tests == TESTS_AFFECTED:
                reason = f" - {self.reason}" if self.reason else ""
                checks = f"; checks: {', '.join(self.checks)}" if self.checks else ""
                return f"tests: affected{reason}{issue_tag}{checks}"
            if self.tests == TESTS_NONE:
                reason = f" - {self.reason}" if self.reason else ""
                tracked = f" ({self.tracked_by})" if self.tracked_by else ""
                checks = f"; checks: {', '.join(self.checks)}" if self.checks else ""
                return f"tests: none{reason}{tracked}{issue_tag}{checks}"
            return f"tests: required{issue_tag}"
        if self.tests == TESTS_NONE:
            checks = f"; checks: {', '.join(self.checks)}" if self.checks else ""
            return f"tests: none - {self.reason} ({self.tracked_by}){checks}"
        return "tests: required" + ("" if self.declared else " (default)")

    def hook_mode(self) -> str:
        if self.tests == TESTS_REQUIRED:
            return "full"
        if self.tests == TESTS_AFFECTED:
            return "affected"
        if self.tests == TESTS_SCOPED:
            return "scoped"
        return self.tests


def load_scopes(repo_root: str) -> Dict[str, List[str]]:
    """Declared test scopes in .along/config.yaml under `verify.scopes`."""
    from . import repoconfig
    try:
        verify_block = repoconfig.load_repo_config(repo_root).verify
    except (OSError, ValueError):
        return {}
    if not isinstance(verify_block, dict):
        return {}
    scopes = verify_block.get("scopes")
    if not isinstance(scopes, dict):
        return {}
    res: Dict[str, List[str]] = {}
    for k, v in scopes.items():
        if isinstance(k, str) and k.strip():
            if isinstance(v, list):
                res[k.strip()] = [str(x) for x in v if str(x).strip()]
            elif isinstance(v, str) and v.strip():
                res[k.strip()] = [v.strip()]
    return res


def policy_from_block(block: Optional[Dict[str, Any]], source: str = "default", issue: str = "") -> VerifyPolicy:
    """Parse a verify policy from a dictionary block."""
    if not isinstance(block, dict):
        return VerifyPolicy(source=source, issue=issue)
    checks = block.get("checks") or []
    checks_list = [str(c).strip().lower() for c in checks if str(c).strip()] if isinstance(checks, list) else []
    return VerifyPolicy(
        tests=str(block.get("tests") or TESTS_REQUIRED).strip().lower(),
        reason=str(block.get("reason") or "").strip(),
        tracked_by=str(block.get("tracked_by") or "").strip(),
        checks=checks_list,
        declared=True,
        scope=str(block.get("scope") or "").strip(),
        source=source,
        issue=issue,
    )


def load_policy(repo_root: str) -> VerifyPolicy:
    """The `verify` block of `.along/config.yaml`; the default policy when absent or unreadable."""
    from . import repoconfig
    try:
        block = repoconfig.load_repo_config(repo_root).verify
    except (OSError, ValueError):
        return VerifyPolicy()
    if not isinstance(block, dict) or not block:
        return VerifyPolicy()
    return policy_from_block(block, source="repo")


def policy_problems(repo_root: str, policy: VerifyPolicy, issue_type: Optional[str] = None) -> List[str]:
    """Why `policy` is not a valid declaration (empty when it is)."""
    problems: List[str] = []
    if policy.source == "issue":
        if policy.tests not in ISSUE_TEST_POLICIES:
            problems.append(f"verify.tests must be one of {', '.join(ISSUE_TEST_POLICIES)} (got '{policy.tests}')")
            return problems
        if policy.tests != TESTS_REQUIRED and not policy.reason:
            problems.append(f"verify.tests = \"{policy.tests}\" needs a non-empty verify.reason")
        if policy.tests == TESTS_NONE:
            if issue_type != "spike":
                if not policy.tracked_by:
                    problems.append("verify.tests = \"none\" needs verify.tracked_by (the issue key that tracks the missing tests)")
                elif not _issue_exists(repo_root, policy.tracked_by):
                    problems.append(f"verify.tracked_by '{policy.tracked_by}' names no issue in this or an enclosing context")
        elif policy.tests == TESTS_SCOPED:
            if not policy.scope:
                problems.append("verify.tests = \"scoped\" needs verify.scope")
            else:
                scopes = load_scopes(repo_root)
                if policy.scope not in scopes:
                    problems.append(f"verify.scope '{policy.scope}' is not declared in verify.scopes in .along/config.yaml")
    else:
        if policy.tests not in TEST_POLICIES:
            problems.append(f"verify.tests must be one of {', '.join(TEST_POLICIES)} (got '{policy.tests}')")
            return problems
        if policy.tests == TESTS_NONE:
            if not policy.reason:
                problems.append("verify.tests = \"none\" needs a non-empty verify.reason")
            if not policy.tracked_by:
                problems.append("verify.tests = \"none\" needs verify.tracked_by (the issue key that tracks the missing tests)")
            elif not _issue_exists(repo_root, policy.tracked_by):
                problems.append(f"verify.tracked_by '{policy.tracked_by}' names no issue in this or an enclosing context")
    for name in policy.checks:
        if name not in CHECK_NAMES:
            problems.append(f"verify.checks: unknown check '{name}' (allowed: {', '.join(CHECK_NAMES)})")
    return problems


def load_effective_policy(repo_root: str, slug: Optional[str] = None) -> VerifyPolicy:
    """Load the approved issue verify policy snapshot if slug is given, otherwise repository policy."""
    if slug:
        from . import entities, session
        ctx = entities.reference_context(repo_root, slug) or repo_root
        snapshot = session.approved_verify_snapshot(ctx, slug)
        if snapshot is not None and isinstance(snapshot, dict):
            iss = entities.find_issue_by_slug(ctx, slug)
            if iss and iss.get("frontmatter"):
                fm_verify = iss["frontmatter"].get("verify")
                if fm_verify is not None:
                    norm_fm = {k: v for k, v in dict(fm_verify).items() if v is not None} if isinstance(fm_verify, dict) else {}
                    norm_snap = {k: v for k, v in snapshot.items() if v is not None}
                    if norm_fm != norm_snap:
                        print(
                            "[Warning] verify changed after plan approval; using the approved policy; "
                            "re-approve the plan to apply it.",
                            file=sys.stderr,
                        )
            return policy_from_block(snapshot, source="issue", issue=slug)
    return load_policy(repo_root)


def _issue_exists(repo_root: str, key: str) -> bool:
    from . import entities
    return entities.reference_context(repo_root, key) is not None


# ---------------------------------------------------------------------------
# Hook misconfiguration
# ---------------------------------------------------------------------------

_MISCONFIG_RES: Tuple[Tuple[re.Pattern, str], ...] = (
    (re.compile(r"Missing script:?\s*\"?([\w:.-]+)\"?", re.IGNORECASE), 'npm script "{0}" not found'),
    (re.compile(r"Command \"?([\w:.-]+)\"? not found", re.IGNORECASE), 'package script "{0}" not found'),
    (re.compile(r"^(?:.*: )?([\w.-]+): (?:command )?not found$", re.MULTILINE), "runner '{0}' not found"),
    (re.compile(r"'([\w.-]+)' is not recognized as an internal or external command", re.IGNORECASE),
     "runner '{0}' not found"),
    (re.compile(r"Could not start ([^:\s]+)", re.IGNORECASE), "runner '{0}' did not start"),
    # The two messages of `lifecycle.runner_problem` and the generated test hook.
    (re.compile(r"cannot import '([\w.]+)', the test runner of this project"),
     "test runner '{0}' is missing from the project's Python"),
    (re.compile(r"\[Error\] no (Python) interpreter found for the tests"), "no {0} interpreter found"),
    (re.compile(r"(?:Could not find|Cannot find|ENOENT)[^\n]*?((?:vitest|jest|pytest|tsconfig|vite)[\w.-]*\.(?:config\.)?(?:[jt]s|json|ini|toml|cfg))",
                re.IGNORECASE), "runner config '{0}' not found"),
)
#: Exit codes of a shell that could not find or execute the command.
_NOT_FOUND_EXIT_CODES = (126, 127, 9009)


def misconfiguration(output: str, exit_code: int) -> Optional[str]:
    """A short description when a failed test command could not run at all, else None."""
    if exit_code == 0:
        return None
    text = output or ""
    for rx, template in _MISCONFIG_RES:
        match = rx.search(text)
        if match:
            return template.format(match.group(1))
    if exit_code in _NOT_FOUND_EXIT_CODES:
        return f"the test command could not be started (exit {exit_code})"
    return None


def misconfiguration_message(detail: str) -> str:
    return (f"Test hook misconfigured: {detail}. Fix .along/scripts/test.py or set "
            "verify.tests = \"none\" (with verify.reason and verify.tracked_by) in .along/config.yaml.")


# ---------------------------------------------------------------------------
# Checks run instead of tests
# ---------------------------------------------------------------------------

def check_command(repo_root: str, name: str) -> Optional[List[str]]:
    """Command of check `name`: its `.along/scripts/<name>` hook, or for `build` the detected one."""
    import shlex

    from . import gates, lifecycle

    script = lifecycle.get_lifecycle_script_path(repo_root, name)
    if os.path.isfile(script) and not gates.is_unconfigured_hook(script):
        return lifecycle.build_interpreter_cmd(script, [])
    if name == "build":
        cmd, _verified = lifecycle.detect_lifecycle_action(repo_root, "build")
        if cmd:
            return shlex.split(cmd)
    return None


def run_checks(repo_root: str, checks: Sequence[str], label: str) -> bool:
    """Run each declared check; True when all passed. A check without a command fails."""
    ok = True
    for name in checks:
        cmd = check_command(repo_root, name)
        if not cmd:
            print(f"[Error] {label}: check '{name}' has no command (add .along/scripts/{name}.py).",
                  file=sys.stderr)
            ok = False
            continue
        print(f"-> [{label}] Running check '{name}': {' '.join(cmd)}")
        res = proc.run_capture(cmd, cwd=repo_root)
        if res.ok:
            print(f"-> [{label}] Check '{name}' passed.")
            continue
        ok = False
        detail = misconfiguration(res.stdout + "\n" + res.stderr, res.returncode)
        print(f"[Error] {label}: check '{name}' failed" + (f" ({detail})" if detail else "") + ".",
              file=sys.stderr)
        for stream in (res.stdout, res.stderr):
            if stream:
                print(stream, file=sys.stderr)
    return ok


# ---------------------------------------------------------------------------
# Change-aware skip
# ---------------------------------------------------------------------------

_DOC_SUFFIXES = (".md", ".rst")
_DOC_FILES = ("llms.txt", "llms-full.txt", "readme.md", "changelog.md", "license.md", "license", "authors.md", "contributing.md")
_CODE_SUFFIXES = (".py", ".ts", ".js", ".mjs", ".cjs", ".sh", ".bash", ".ps1", ".bat", ".cmd", ".rs", ".go", ".c", ".cpp", ".cs", ".java")
_VERSION_LINE = re.compile(r'^[+-]\s*"version"\s*:\s*"[^"]*",?\s*$')


def is_doc_only_path(rel: str) -> bool:
    """Documentation or Along state, never code: `*.md` (outside code/skills/rules), `docs/**`, `.along/**` (not scripts/rules), llms*.txt."""
    path = rel.replace("\\", "/")
    while path.startswith("./"):
        path = path[2:]
    parts = [p for p in path.split("/") if p]
    if not parts:
        return False

    norm = path.lower()
    base = parts[-1].lower()

    # Skills and protocol core specifications under skills/ are code/governance, not documentation:
    if "skills" in parts or norm.startswith("skills/") or base == "protocol.md":
        return False

    # Executable code files are NEVER documentation regardless of directory:
    if any(norm.endswith(sfx) for sfx in _CODE_SUFFIXES):
        return False

    for i, part in enumerate(parts):
        if part == ".along":
            # Lifecycle scripts and managed rule packs under .along/ are code/governance, not doc/state:
            if i + 1 < len(parts) and parts[i + 1] in ("scripts", "rules"):
                return False
            return True

    # Docs directories (root docs/ or subpackage pkg/docs/): non-code assets and markdown are docs
    if "docs" in parts[:-1] or path.startswith("docs/"):
        return True

    # Source, package, script, skill, and test directories are code, never doc-only:
    if any(p in ("packages", "src", "scripts", "skills", "tests") for p in parts[:-1]):
        return False

    if base in _DOC_FILES or (base.startswith("llms") and base.endswith(".txt")):
        return True

    if any(norm.endswith(sfx) for sfx in _DOC_SUFFIXES):
        return True

    return False


def version_only_manifest_change(diff_text: str) -> bool:
    """True when a package.json diff changes nothing but the `version` field."""
    changed = [line for line in (diff_text or "").splitlines()
               if line.startswith(("+", "-")) and not line.startswith(("+++", "---"))]
    return bool(changed) and all(_VERSION_LINE.match(line) for line in changed)


# ---------------------------------------------------------------------------
# Test-inert paths
# ---------------------------------------------------------------------------

TEST_INERT_GLOBS: Tuple[str, ...] = (
    ".vscode/**",
    ".idea/**",
    "*.code-workspace",
    ".editorconfig",
    ".claude/**",
    ".codex/**",
    ".cursor/**",
    ".pi/**",
)


def test_gate_option(repo_root: str, key: str, default=None):
    """Read `key` of the `test_before_stop` entry in `.along/rules/gates.yaml`.

    Returns `default` on a missing file, parse error, or when `key` is absent.
    """
    gates_file = os.path.join(repo.state_dir(repo_root), "rules", "gates.yaml")
    if os.path.isfile(gates_file):
        try:
            ruamel = bootstrap.require("ruamel.yaml")
            yaml = ruamel.YAML(typ="safe")
            content = textio.read_text(gates_file, strict=False)
            data = yaml.load(content)
            if isinstance(data, dict):
                for g in data.get("gates", []):
                    if isinstance(g, dict) and g.get("id") == "test_before_stop":
                        val = g.get(key)
                        if val is not None:
                            return val
        except (OSError, ValueError, KeyError, AttributeError):
            pass
    return default


def test_inert_globs(repo_root: str) -> List[str]:
    """Test-inert glob patterns: built-ins plus `ignore_paths` from gates.yaml."""
    globs = list(TEST_INERT_GLOBS)
    raw = test_gate_option(repo_root, "ignore_paths", default=[])
    if isinstance(raw, list):
        for item in raw:
            if isinstance(item, str):
                cleaned = item.strip()
                if cleaned:
                    globs.append(cleaned)
    return globs


def is_test_inert_path(rel: str, globs: Sequence[str]) -> bool:
    """True when `rel` matches one of the test-inert path globs.

    A glob without a `/` matches against the file's basename in any directory.
    A glob ending with `/**` matches the directory itself and anything within it.
    """
    if not rel:
        return False
    norm = repo.normalize_posix(rel)
    while norm.startswith("./"):
        norm = norm[2:]
    norm = norm.lstrip("/")
    base = os.path.basename(norm)
    for pat in globs:
        if not pat or not isinstance(pat, str):
            continue
        pat_norm = repo.normalize_posix(pat)
        while pat_norm.startswith("./"):
            pat_norm = pat_norm[2:]
        pat_norm = pat_norm.lstrip("/")
        if "/" not in pat_norm:
            if fnmatch.fnmatch(base, pat_norm):
                return True
        else:
            if fnmatch.fnmatch(norm, pat_norm):
                return True
            if pat_norm.endswith("/**"):
                prefix = pat_norm[:-3]
                if norm == prefix or norm.startswith(prefix + "/"):
                    return True
    return False


def docs_only_change(repo_root: str, paths: Sequence[str], diff_for=None) -> bool:
    """True when every changed path is documentation/state, test-inert, or a version-only package.json.

    `diff_for(path)` returns the staged diff of one path (for package.json).
    """
    paths = [p for p in paths if p]
    if not paths:
        return False
    inert = test_inert_globs(repo_root)
    for path in paths:
        if is_doc_only_path(path):
            continue
        if is_test_inert_path(path, inert):
            continue
        if os.path.basename(path) == "package.json" and diff_for is not None \
                and version_only_manifest_change(diff_for(path)):
            continue
        return False
    return True
