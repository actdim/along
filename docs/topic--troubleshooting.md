---
protocol: along
slug: troubleshooting
title: Troubleshooting & Developer Diagnostics Guide
type: guide
created: 2026-10-12
updated: 2026-10-17
tags: [troubleshooting, diagnostics, packaging, alongkit, uv, pep-723, api-discovery, anti-patterns]
---

# Troubleshooting & Developer Diagnostics Guide

Practical guide for diagnosing issues, discovering internal APIs, and understanding runtime isolation in Along repositories.

---

## 1. Internal Packaging Architecture

Along is architected as a lightweight, provider-agnostic protocol and agent toolkit. To avoid system pollution and package collisions, Along intentionally isolates its internal engines:

- **Internal Engine Package (`alongkit`)**: The core logic resides in `scripts/alongkit/`. It is **not** installed globally into the host operating system Python or user site-packages.
- **Script Wrappers & Entry Points (`scripts/`)**: User-facing and agent-facing commands (such as `scripts/along_commit.py`, `scripts/along_kb_sync.py`, and `scripts/along_exec.py`) reside in `scripts/`. They dynamically bootstrap access to `alongkit` via `scripts/alongkit/bootstrap.py` or the command router.
- **PEP 723 Inline Dependency Isolation**: Individual scripts declare their external dependencies inline using PEP 723 metadata blocks:
  ```python
  # /// script
  # requires-python = ">=3.11"
  # dependencies = [
  #     "ruamel.yaml>=0.18.0",
  # ]
  # ///
  ```
- **Hermetic `uv` Runner**: Along invokes scripts and test runners through `uv` (or `.along/scripts/test.py`), automatically resolving inline dependencies into isolated ephemeral environments without requiring global `pip install` modifications.

---

## 2. The Anti-Pattern: Ad-Hoc Shell Code Probing

When encountering a test regression or exploring internal functions, agents sometimes attempt exploratory one-liners in the shell:

```bash
# ANTI-PATTERN: DO NOT USE
python -c "import alongkit; print(dir(alongkit))"
python -c "from alongkit import rules; print(rules.__file__)"
```

### Why Exploratory `python -c` Fails

1. **Uninstalled Modules**: Because `alongkit` is not installed globally, standard Python invocations outside the project runner fail with `ModuleNotFoundError: No module named 'alongkit'`.
2. **Missing Inline Dependencies**: Standalone Python invocations bypass the PEP 723 / `uv` dependency wrapper, causing `ImportError` on third-party libraries (e.g. `ruamel.yaml`).
3. **Misleading Error Cascades**: The resulting error traces reflect the un-isolated execution environment rather than any actual codebase bug. This frequently misleads agents into attempting unnecessary package installations or corrupting local configurations.
4. **Content in strings**: Code carried in inline shell strings belongs in files. No gate reads the command to warn about it; it is a protocol rule.

### CLI Black-Box Invariance

Agents must treat the Along CLI and development tools as strict opaque black-box executables:
- **No Engine Code Probing in Consumer Repositories**: Reading Along engine source code (`.along/bin/*.py`, `~/.along/bin/`, `alongkit/**`, `along_*.py`) to inspect internals, arguments, or private data structures is strictly forbidden unless actively working on the Along repository itself.
- **Contract-Based Discovery**: Always use `along <command> --help` or official documentation in `docs/`.
- **Immediate Error Reporting**: If an Along command returns an error or fails validation, report the exact CLI error output to the user immediately. Do not attempt to reverse-engineer or debug the Along engine internals.

---

## 3. Recommended Workflows for API Discovery

Instead of ad-hoc shell probing, developers and agents should use the following structured workflows:

### A. Static File Inspection

Examine source files directly using agent file tools or standard text search:
- **Inspect Definitions**: Use `view_file` to read classes, function signatures, docstrings, and type hints directly in `scripts/alongkit/`.
- **Search Symbol References**: Use `grep_search` or `find_by_name` across `scripts/alongkit/` and `scripts/` to see how functions are called across the codebase.

### B. AST & Blast Radius Analysis

Use Along's built-in graph intelligence commands to inspect callers, callees, and dependencies:
```bash
# Determine callers, flows, and impact for a symbol or file
along graph-impact <symbol-or-file>

# Inspect architectural coupling hotspots and bridges
along graph-arch

# Update or synchronize code-review-graph AST database
along graph-sync
```

### C. Official CLI Subcommands & Help

Inspect supported commands, options, and arguments using the built-in router:
```bash
# Global router overview
along --help

# Subcommand-specific help
along issue --help
along session --help
along scratch --help
along worktree --help
```

### D. Dedicated Hermetic Unit Tests

To verify behavior, test assumptions, or reproduce an issue, write a test in `tests/` using the hermetic test fixture:
```python
from tests import hermetic
import unittest

class TestFeature(unittest.TestCase):
    def test_behavior(self):
        with hermetic.repo_fixture() as repo:
            # Test behavior against a clean, throwaway fixture
            pass
```

Run the tests through the canonical test runner:
```bash
python .along/scripts/test.py tests.test_my_feature
```

---

## 4. Diagnostics & Health Verification

Along provides dedicated diagnostic commands to inspect repository health and isolate failures:

- **`along doctor`**: Validates repository structure, `.gitattributes`, ADR headers, and entity DAG consistency. Run `along doctor --entities` to check entity relationships.
- **`along feedback`**: Inspects self-diagnostics, captures incident logs, and provides feedback channels.
- **`along gates stats`**: Reviews gate execution counts and recorded bypass reasons, and lists "Repeated blocks" (the same gate holding the same target >= 3 times in one conversation, a loop).
- **`along lint`**: Runs the commit-time checks (typography, anti-stub, code fences, links, filenames, secrets) on demand.

### Gate Messages

- **`PLAN_REQUIRED [gate: require-plan-approval]: this turn changed <files> ...`** at the end of a turn: the turn changed repository files (by a file tool or a shell command) while the bound issue has no approved plan. Fix: write the plan directly into `.along/ISSUES/<key>/plan.md` (`along plan draft <slug>`), show that path to the user, then either approve the plan (`EnterPlanMode` / `ExitPlanMode`, or `along plan approve <slug>` in place after the user's yes) or revert the listed files (`git checkout -- <files>`, delete new files). Files that were already dirty before the turn and unchanged are not listed.
  - **Compiled projections (`INDEX.md`, `ISSUES.md`, `DECISIONS.md`)**: Projections generated by `along kb-sync` or wrap pipelines at any workspace depth (including package-level index files such as `packages/<pkg>/docs/INDEX.md` carrying `protocol: along` and `type: index`) are compiled views and exempt from plan approval (`closeout.is_compiled_projection`). If a custom index file triggers `PLAN_REQUIRED`, ensure it carries standard front-matter metadata identifying it as a projection.
  - **Concurrent or external writes**: The Stop check isolates session-attributed writes (`turn_writes` from file tools or pending shell diff snapshots), preventing background processes or parallel sessions from causing false positives in the active turn.
  - **Acknowledging Stop denials**: Stop-time denials generate deterministic IDs (`d-stop-require-plan-approval-...`) recorded in the session activity trace. They can be inspected via `along gates denials` and acknowledged via `along gates ack <id> --note "..."` even after the issue session unbinds or wraps.
- **No prompt before `rm -rf` or `git reset --hard`**: Along no longer reads commands (the `destructive_command` gate was removed). The runtime's own permission prompts and the container bound such commands. An issue, ADR or milestone file deleted from the shell is refused at commit and in CI (`entity_deletion_protection`): restore it, or use `along issue supersede` / `along issue rename`. A removed gate id left in a config is reported by `along doctor` as `[WARN: removed-gate]`.

---

## 5. Related Topics

- [Setup & Developer Workflow](./topic--setup-and-workflow.md) - Installation and runner configuration
- [Along CLI Command Reference](./topic--cli-reference.md) - Complete CLI command reference
- [Runtime Lifecycle Hooks & Mechanical Gates](./topic--runtime-hooks-and-gates.md) - Gate enforcement and safety rules
