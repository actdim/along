# Plan: release 5.0.0 cut

Status: draft, awaiting operator decision on scope (step 1). No commit, tag or push until the operator approves each.
Issue: `task--release-v5-0-cut` (milestone v5.0.0, priority high).

## 1. Current state (2026-12-19, measured)
- Version: `pyproject.toml` and `package.json` both 4.9.5. Last tag: `v4.9.5`.
- Milestone `v5.0.0-agent-run-protocol-and-observability`: 36 target issues in the milestone file. 23 are done, 13 are open. The file's `progress_pct` is 56; the count gives 64 percent. Run `along milestone sync` to recompute before the cut and use its value.
- Open target issues (13): `feat--agent-run-protocol-and-observability` (epic), `feat--agent-execution-gate-telegram`, `feat--agent-interactive-stdin-bridge`, `feat--acp-runtime-bridge`, `feat--operational-assets-and-playbooks`, `feat--system-invariants-and-health-probes`, `feat--run-telemetry-projection`, `feat--orchestrator-delegated-subagents`, `feat--autonomous-multi-runtime-mvp`, `feat--harness-config-only-routing`, `bug--codex-acp-headless-gaps`, `bug--linux-container-acp-hook-gaps`, `docs--operations-and-autonomous-systems-paradigm`.
- Added to the milestone this session: `feat--otlp-grpc-transport`, `feat--telegram-approval-callback-and-timeout`, `docs--changelog-backfill-v5-0`, `debt--done-issue-acceptance-criteria-backfill`, `task--release-v5-0-cut`.
- Full test run (`python .along/scripts/test.py`, 400 s): 2597 passed, 22 skipped, 2 failed.
  - `tests/test_doctor_git_budget.py::DoctorGitBudgetTests::test_budget_circuit_breaker`: expected 3 marker lines, found 1.
  - `tests/test_init_hook_commands.py::TestInitAndHookCommands::test_along_init_on_consumer_repo_writes_no_relative_project_hooks_and_purges_stale`.
  - Both pass when run alone with `.venv/Scripts/python.exe -m pytest`, so the failure depends on load or ordering. The second test touches files with uncommitted changes.
- `along doctor`: 0 errors, 138 warnings. About 51 are missing Acceptance Criteria sections, 12 placeholder text, and 62 unchecked boxes in done issues.
- Uncommitted work in the tree (about 20 modified and 2 untracked files: `install.sh`, `docker/`, `scripts/alongkit/hooks/*`, `tests/...`) belongs to in-flight issues, mainly `bug--linux-container-acp-hook-gaps`. It must be committed under its own issue or reverted by its owner before the cut.

## 2. Verdict
NO-GO today. Two DoD items have no implementation: ASSETS/PLAYBOOKS and system invariant probes (only `scripts/alongkit/webdev/probes.py` exists, which is web-specific). Two are partial: OTLP gRPC transport (HTTP only) and Telegram approval callback (no `callback_query` handling, no production escalation handler). The week's fixes are missing from the CHANGELOG.

## 3. Steps
1. Operator decision on scope. Recommended split:
   - Stay in 5.0.0: AEP/ARP core (already done), `feat--otlp-grpc-transport` (if option A is chosen), `feat--telegram-approval-callback-and-timeout`, `docs--changelog-backfill-v5-0`.
   - Move to v5.1.0: `feat--operational-assets-and-playbooks`, `feat--system-invariants-and-health-probes`, `feat--acp-runtime-bridge`, `feat--agent-interactive-stdin-bridge`, `feat--autonomous-multi-runtime-mvp`, `feat--harness-config-only-routing`, `feat--orchestrator-delegated-subagents`, `feat--run-telemetry-projection`, the two `bug--*-acp-*` items, `docs--operations-and-autonomous-systems-paradigm`, `feat--agent-execution-gate-telegram` (if the approval callback issue covers it; otherwise keep it).
   - Each move: `along milestone` or `along issue update <slug> --milestone v5.1.0-...` (create the v5.1.0 milestone file first, or keep the item unassigned). Record the decision in the issue.
2. Finish the in-scope issues in their own plans (see their `plan.md`). Each runs its own tests; commit per issue with `/along-commit`.
3. Clear the two full-run failures before the cut. Diagnose first: run each under the same xdist settings used by `test.py`, check for timing sensitivity (`0.2 s` timeout in the circuit-breaker test) and for shared state. Do not edit the tests to make them pass. If a failure is real, fix the code under its own issue.
4. Resolve the in-flight uncommitted work: ask the owner of `bug--linux-container-acp-hook-gaps` to commit or stash it. The cut commit must not include unrelated files.
5. `along milestone sync v5.0.0-agent-run-protocol-and-observability`: recompute `target_issues`, `progress_pct`, `status`.
6. Doctor hygiene (`debt--done-issue-acceptance-criteria-backfill`): optional before the cut, mandatory before the milestone is marked completed if the operator wants 0 hygiene warnings.
7. Regenerate the CHANGELOG block (`docs--changelog-backfill-v5-0`), then run `/along-version-bump` to 5.0.0: pre-mutation gates, version bump in `pyproject.toml` and `package.json`, annotated tag `v5.0.0`. The tag is created only after the operator's explicit approval.
8. Post-bump checks: `python .along/scripts/test.py` green, `along doctor` 0 errors, `along milestone sync` shows completed.
9. Close the milestone (`status: completed`) and write the release notes from the CHANGELOG 5.0.0 section.

## 4. Gates (all must hold at the cut commit)
- Test suite green: `python .along/scripts/test.py`.
- `along doctor`: 0 errors.
- `along history changelog --check`: not stale.
- `along sanitize` clean on changed files.
- No unrelated uncommitted files in the working tree at tag time.
- Milestone `target_issues` matches reality; nothing listed as done that is still open.

## 5. Not in this plan
Commits, pushes, tags and release publication are operator actions. Nothing here runs them without an explicit yes.
