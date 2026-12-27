---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-27
slug: hooks-fail-open-in-subfolders
agent: unknown
branch: fix/hooks-fail-open-in-subfolders-pp1xxs
commit: e0d278c
summary: 'Runtime hooks enforce the gates from any subfolder when the system Python has no ruamel.yaml: a standard-library answer covers the default host config, otherwise the hook bootstraps and resolves the root again; along doctor calls every registered hook and fails when the gates do not answer. [ci: python]'
issues_advanced: []
issues_completed: [bug--hooks-fail-open-in-subfolders]
decisions: []
---

# Session: Hooks fail open in subfolders

## Summary
Runtime hooks enforce the gates from any subfolder when the system Python has no ruamel.yaml: a standard-library answer covers the default host config, otherwise the hook bootstraps and resolves the root again; along doctor calls every registered hook and fails when the gates do not answer. [ci: python]

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 2; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: hooks-fail-open-in-subfolders
- 2026-12-27T16:36:40Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-27T16:37:08Z step 1: pending -> in-progress
- 2026-12-27T16:39:00Z step 1: in-progress -> passed
- 2026-12-27T16:39:01Z step 2: pending -> in-progress
- 2026-12-27T16:40:12Z step 2: in-progress -> passed
- 2026-12-27T16:40:12Z step 3: pending -> in-progress
- 2026-12-27T16:55:15Z plan recorded: revision 2 (along plan revise): Independent review of the doctor probe: it must not run repository code and must not depend on the caller's environment
- 2026-12-27T16:55:16Z step 3: in-progress -> passed
- 2026-12-27T16:55:16Z step 4: pending -> in-progress
- 2026-12-27T16:59:11Z test pass (along test)
- 2026-12-27T16:59:25Z step 4: in-progress -> passed

### Review step-1

#### Step 1 review: failing tests under a bare interpreter

- Files: `tests/hermetic.py` (`bare_interpreter`, `cached_runtime`), `tests/test_hook_bare_interpreter.py`.
- Run before the fix: 8 tests, 11 failed subtests. Every case with `cwd` in a subfolder, the root declared in
  `context_roots` and the call outside any context fail with `Internal error (fail-open)`; every case with `cwd`
  at the root passes. This is the defect of the ticket.
- The bare interpreter is checked to lack `ruamel.yaml`; the stand-in runtime needs no network.

VERDICT: PASS

### Review step-2

#### Step 2 review: resolution fix

- Files: `scripts/alongkit/repo.py`, `scripts/along_hook.py`, tests in `tests/test_hook_bare_interpreter.py`.
- After the fix: 13 tests pass, among them the 8 that had 11 failed subtests before it.
- `MissingDependency` is not swallowed: a root declared only in `context_roots` keeps its gates (tested with `cwd`
  at the workspace and below it).
- The fast answer agrees with the full parser on every form it calls certain (LF, CRLF, BOM); quoted, tagged,
  explicit, flow, indented and multi-document forms go to the parser.
- `tests/test_hook_activation.py`: 33 passed.

VERDICT: PASS

### Review step-3

#### Step 3 review: live probe in `along doctor`

- Files: `scripts/alongkit/runtime.py`, `scripts/alongkit/commands/doctor.py`, tests; fixtures of
  `tests/test_hooks_codex.py` and `tests/test_runtime_detection.py`.
- A separate read-only review found that the probe ran a script named by the repository's own manifest, that the
  `context_roots` test did not catch the "return []" fix, that an activated environment gave a false OK, that a
  first call could be cut off while it built `~/.along/venv`, and one YAML form with an unusual line break that the
  fast answer got wrong. All five are fixed, each with a test except the longer first-call limit.
- Three mutations were tried on copies: "return []" on a missing package, no fast answer, probe with `cwd` at the
  root. Each one now fails exactly one test.
- Fresh `install.sh --target=all` on Linux in a throwaway home: the probe passes for all six registered runtimes, and
  the same probe against the 5.0.0 hook fails.
- Not run: Windows.

VERDICT: PASS

### Review step-4

#### Step 4 review: documentation and full verification

- `docs/topic--runtime-hooks-and-gates.md`: order of preflight and bootstrap, doctor probe.
  `docs/topic--cli-reference.md`: runtime section of `along doctor`. Knowledge Base recompiled.
- Full suite on Linux, Python 3.13: 3129 passed, 33 skipped (3104 passed before this issue).
- Ticket reproduction on a fresh `install.sh --target=all` in a throwaway home: from a subfolder the projection write,
  the source edit without an issue and the credential read were allowed by 5.0.0 and are denied now, for the Claude
  Code and Codex adapters; a call outside any Along repository prints nothing.
- Not run: the Windows CI job.

VERDICT: PASS
