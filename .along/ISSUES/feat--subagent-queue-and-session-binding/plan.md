# Living Plan: subagent-queue-and-session-binding

Title: Subagent queue execution contract, isolated session binding, and coordinator discipline
Execution Mode: Role-Based

## Scope & Files to Change

- `scripts/alongkit/session.py`: Log `approve_issue_plan` when a carried/pending `ExitPlanMode` plan binds to a real issue ticket in `bind_session`, and expose a helper (`has_approved_sibling_binding`) checking whether an active sibling binding in the workspace already holds `plan_approved: true` for `slug`.
- `scripts/alongkit/commands/lifecycle.py`: In `handle_start_command`, when an issue is already `in-progress` and holds an active approved sibling binding (or `PLAN_READY`), bind the joining child subagent session as `approved=True` without downgrading `state.json` back to `phase: "planning"`.
- `skills/along-init/protocol-reference.md` (and regenerated `.along/PROTOCOL.md` via `along init . --no-hooks --no-migrate --no-rules --no-git`): Expand `Sub-Agents & Session Binding Across Runtimes` and add concise provider-agnostic `Sequential Issue Queue Orchestration` rules covering subagent primitive selection (inherited model + bidirectional messaging), subagent self-binding (`along start <slug>` -> `/along-test` -> `along wrap <slug>` -> structured receipt), coordinator non-binding and inter-task verification (`git status --porcelain`, `git log -n 1`, `.along/ISSUES/done/`), two-phase submodule -> root gitlink ordering with explicit push consent, and `blocked` / `needs-input` / `along wrap --keep-open` handling on manual operator steps or environment failures without unauthorized `-n`. Keep `skills/along-init/protocol.md` untouched (`<= 6144 B`).
- `skills/along-team/SKILL.md`: Update Provider Mapping Table and `Implementer` Phase 3 instructions for Google Antigravity (`invoke_subagent` with `TypeName: "self"`, `Model: "inherit"`, `send_message`; explicit ban on `ConversationService/CreateConversation` for subagent task execution; mandatory `along start <slug>` session join when subagent runs under its own `conversationId`).
- `docs/topic--parallel-sessions.md` and `docs/topic--runtime-hooks-and-gates.md` (plus compiled KB indexes via `along kb-sync`): Document sequential subagent queue orchestration vs parallel sessions, per-subagent `conversationId` binding mechanics, and Antigravity `invoke_subagent` vs `ConversationService` constraints.
- `tests/test_session_bindings.py`, `tests/test_scaffold_profiles.py`, `tests/test_docs.py`: Add hermetic unit tests covering child-subagent `along start` join without plan-approval downgrade, carried `ExitPlanMode` approval logging, `.along/PROTOCOL.md` rendering across `strict`/`standard`/`light` profiles, context budget compliance, and documentation invariants.

## Steps

- [ ] Step 1: Fix child subagent session join and carried ExitPlanMode approval logging in `scripts/alongkit/session.py` and `scripts/alongkit/commands/lifecycle.py`, and add regression tests in `tests/test_session_bindings.py`.
- [ ] Step 2: Update `skills/along-init/protocol-reference.md` with provider-agnostic isolated subagent binding, sequential queue coordinator, submodule ordering, and external-step/failure rules; regenerate `.along/PROTOCOL.md` and verify `tests/test_scaffold_profiles.py` and `tests/test_context_budget.py`.
- [ ] Step 3: Update `skills/along-team/SKILL.md`, `docs/topic--parallel-sessions.md`, and `docs/topic--runtime-hooks-and-gates.md` with Antigravity `invoke_subagent` (`Model: "inherit"`, `send_message`) vs `ConversationService/CreateConversation` rules and queue workflow reference; run `along kb-sync` and add checks in `tests/test_docs.py`.
- [ ] Step 4: Run full verification suite (`python .along/scripts/test.py -q`, `along sanitize`, `along kb-sync --check --strict`, `along hook verify --strict`, `along context-budget --check`, `along issue lint --strict`).

## Revision 2 (2026-12-09T16:36:11Z, along plan revise)

Reason: Align with ADR-2026-12-09 orchestrator-owned delegation: active-sibling approval rule, stable receipt fields, fallback pointer

# Living Plan: subagent-queue-and-session-binding

Title: Subagent queue execution contract, isolated session binding, and coordinator discipline
Execution Mode: Role-Based

## Scope & Files to Change

- `scripts/alongkit/session.py`: Log `approve_issue_plan` when a carried/pending `ExitPlanMode` plan binds to a real issue ticket in `bind_session`, and expose a helper (`has_approved_sibling_binding`) checking whether an active sibling binding in the workspace already holds `plan_approved: true` for `slug`. "Active" means: bound to the same slug, not wrapped, and younger than `BINDING_MAX_AGE_HOURS` (the same age rule `gc_bindings` uses), so a stale or abandoned binding never passes its approval to a joining session.
- `scripts/alongkit/commands/lifecycle.py`: In `handle_start_command`, when an issue is already `in-progress` and holds an active approved sibling binding (or `PLAN_READY`), bind the joining child subagent session as `approved=True` without downgrading `state.json` back to `phase: "planning"`.
- `skills/along-init/protocol-reference.md` (and regenerated `.along/PROTOCOL.md` via `along init . --no-hooks --no-migrate --no-rules --no-git`): Expand `Sub-Agents & Session Binding Across Runtimes` and add concise provider-agnostic `Sequential Issue Queue Orchestration` rules covering subagent primitive selection (inherited model + bidirectional messaging), subagent self-binding (`along start <slug>` -> `/along-test` -> `along wrap <slug>` -> structured receipt), coordinator non-binding and inter-task verification (`git status --porcelain`, `git log -n 1`, `.along/ISSUES/done/`), two-phase submodule -> root gitlink ordering with explicit push consent, and `blocked` / `needs-input` / `along wrap --keep-open` handling on manual operator steps or environment failures without unauthorized `-n`. The structured receipt field names (`status`, `issue`, `context`, `commit_sha`, `attributed_files`, `tests_run`, `open_external_steps`) are a stable contract: `feat--orchestrator-delegated-subagents` reuses them as the child-run receipt. One sentence notes that in orchestrated runs write-capable delegation goes through the orchestrator (`ADR-2026-12-09--orchestrator-owned-write-delegation`) and this self-binding contract is the fallback. Keep `skills/along-init/protocol.md` untouched (`<= 6144 B`).
- `skills/along-team/SKILL.md`: Update Provider Mapping Table and `Implementer` Phase 3 instructions for Google Antigravity (`invoke_subagent` with `TypeName: "self"`, `Model: "inherit"`, `send_message`; explicit ban on `ConversationService/CreateConversation` for subagent task execution; mandatory `along start <slug>` session join when subagent runs under its own `conversationId`).
- `docs/topic--parallel-sessions.md` and `docs/topic--runtime-hooks-and-gates.md` (plus compiled KB indexes via `along kb-sync`): Document sequential subagent queue orchestration vs parallel sessions, per-subagent `conversationId` binding mechanics, and Antigravity `invoke_subagent` vs `ConversationService` constraints; reference the orchestrator-owned delegation ADR as the planned path for orchestrated runs.
- `tests/test_session_bindings.py`, `tests/test_scaffold_profiles.py`, `tests/test_docs.py`: Add hermetic unit tests covering child-subagent `along start` join without plan-approval downgrade, no approval inheritance from a sibling binding older than `BINDING_MAX_AGE_HOURS` or already wrapped, carried `ExitPlanMode` approval logging, `.along/PROTOCOL.md` rendering across `strict`/`standard`/`light` profiles, context budget compliance, and documentation invariants.

## Steps

- [ ] Step 1: Fix child subagent session join (active-sibling rule above) and carried ExitPlanMode approval logging in `scripts/alongkit/session.py` and `scripts/alongkit/commands/lifecycle.py`, and add regression tests in `tests/test_session_bindings.py` (including the stale and wrapped sibling cases).
- [ ] Step 2: Update `skills/along-init/protocol-reference.md` with provider-agnostic isolated subagent binding, sequential queue coordinator, stable receipt fields, submodule ordering, external-step/failure rules, and the one-line pointer to orchestrator-owned delegation; regenerate `.along/PROTOCOL.md` and verify `tests/test_scaffold_profiles.py` and `tests/test_context_budget.py`.
- [ ] Step 3: Update `skills/along-team/SKILL.md`, `docs/topic--parallel-sessions.md`, and `docs/topic--runtime-hooks-and-gates.md` with Antigravity `invoke_subagent` (`Model: "inherit"`, `send_message`) vs `ConversationService/CreateConversation` rules, queue workflow reference, and the orchestrated-run pointer; run `along kb-sync` and add checks in `tests/test_docs.py`.
- [ ] Step 4: Run full verification suite (`python .along/scripts/test.py -q`, `along sanitize`, `along kb-sync --check --strict`, `along hook verify --strict`, `along context-budget --check`, `along issue lint --strict`).

## Revision 2 (2026-12-09)

- Approval inheritance restricted to active sibling bindings (same slug, not wrapped, within `BINDING_MAX_AGE_HOURS`), with tests.
- Receipt field names declared a stable contract for `feat--orchestrator-delegated-subagents`.
- Protocol reference and docs point to `ADR-2026-12-09--orchestrator-owned-write-delegation`; this issue's self-binding contract remains the fallback.
