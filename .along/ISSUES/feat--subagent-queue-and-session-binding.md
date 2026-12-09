---
protocol: along
protocol_version: "4.9.1"
slug: subagent-queue-and-session-binding
type: feat
status: open
priority: high
created: 2026-12-08
updated: 2026-12-08
agent: antigravity
tags: [subagent, queue, sessions, bindings, submodules, protocol, antigravity]
blocked_by: []
related: [feat--subagent-execution-discipline, feat--clean-turn-context-isolation-in-along-team, feat--plan-approve-batch, feat--session-hierarchy-and-submodule-automation, feat--orchestrator-delegated-subagents]
plan_status: approved
---

# Subagent queue execution contract, isolated session binding, and coordinator discipline

## Problem

Running either a sequential queue of independent issues ("each issue in a separate session") or an `along-team` step worker across runtimes that assign an isolated `conversationId` to each child subagent (such as Google Antigravity) exposes four architectural and protocol gaps:

1. **Inaccurate Sub-Agent Binding Prose and Join Downgrade Bug**:
   - `skills/along-init/protocol-reference.md` (`.along/PROTOCOL.md`) currently states that subagents share the parent session's issue binding via inherited environment variables (`ALONG_SESSION_KEY`) or `conversationId`.
   - In Google Antigravity, `invoke_subagent` assigns a distinct child `conversationId` (`ANTIGRAVITY_CONVERSATION_ID` in `run_command` and `conversationId` in hook payloads) without inheriting `ALONG_SESSION_KEY`.
   - Because `alongkit.session.bound_blackboard` and `record_event` look up only `.along/.session/bindings/<key>.json`, an unbound child subagent writes zero attribution entries to `.along/.session/<slug>/events.jsonl`, triggers `[gate: require-plan-approval]` denials under `enforce_unbound: true`, and fails to resolve `taken` slugs in `[gate: team-step-active]`.
   - Furthermore, when a child subagent runs `along start <slug>` to join an already `in-progress` issue whose plan was approved via carried `ExitPlanMode` (`bind_session`) or session-bound approval without a `.along/.session/plan-approvals.jsonl` entry, `handle_start_command` computes `approved = False` for the new child key and resets `state.json` to `phase: "planning"` and `plan_approved: false`.
2. **Missing Subagent vs Top-Level Conversation Primitive Rule**:
   - In Antigravity, agents with the `conversations` skill sometimes dispatch queued tasks via `ConversationService/CreateConversation` instead of `invoke_subagent` (`TypeName: "self"`, `Model: "inherit"`). `CreateConversation` defaults to `"model": "flash"`, lacks `"inherit"`, provides no `send_message` follow-up channel, and exposes only `runState` and `summary` in `GetConversation`.
   - Placing Antigravity-specific API names in `skills/along-init/protocol.md` (`AGENTS.md`) would violate the 6144-byte hard budget (`tests/test_context_budget.py`) and provider-agnostic core architecture (`ADR-2026-09-06--provider-agnostic-subagent-abstraction`). The provider-agnostic rule belongs in `.along/PROTOCOL.md`, while exact Antigravity tool mapping belongs in `skills/along-team/SKILL.md` and KB documentation.
3. **Unspecified Queue Coordinator, Wrap-Commit, and Submodule Ordering Contract**:
   - `.along/PROTOCOL.md` does not define how a queue coordinator and per-issue subagent divide responsibilities: coordinator non-binding and zero direct code edits, subagent `along start <slug>` -> `/along-test` -> `along wrap <slug>` (which auto-commits attributed deliverables by default, requiring `along commit -i <slug> --paths ...` only on `--no-commit` or failed auto-commit), structured completion receipts, inter-task clean-tree verification (required by the dirty-tree guard in `along start`), and two-phase `submodule -> root` gitlink ordering with opt-in push authorization.
4. **Unspecified Queue Behavior on Manual Operator Steps and Environment Failures**:
   - In multi-issue queue runs, encountering an external manual operator step (deployment, registry authentication, external infrastructure) or an environment/pre-existing test failure lacks an explicit non-blocking handoff contract (`along wrap <slug> --keep-open` for completed code phases vs returning `status: blocked` / `needs-input` without hanging or invoking `-n` / `--force-reason` without an explicit user reply).

## Requirements

- REQ-1: `skills/along-init/protocol-reference.md` (compiled into `.along/PROTOCOL.md` by `along init` and `along update`) MUST define a provider-agnostic subagent and sequential queue execution contract without adding provider-specific API names to `skills/along-init/protocol.md` or exceeding the 6144-byte `protocol.md` ceiling.
- REQ-2: The subagent session-binding contract in `skills/along-init/protocol-reference.md` MUST specify that when a runtime assigns a distinct `conversationId` or session key to a child subagent, a delegated queue subagent MUST execute `along start <slug>` (or `along -C <subproject> start <slug>`), `/along-test`, and `along wrap <slug>` (running `along commit -i <slug> --paths ...` only when `--no-commit` was passed or auto-commit failed), and MUST return a structured receipt (`status`, `issue`, `context`, `commit_sha`, `attributed_files`, `tests_run`, `open_external_steps`).
- REQ-3: `alongkit.session.bind_session` and `alongkit.commands.lifecycle.handle_start_command` MUST preserve `plan_approved: true` and `phase: "execution"` (and record `approve_issue_plan` when a carried `ExitPlanMode` plan binds to an issue ticket) when a child subagent with a distinct session key runs `along start <slug>` on an already `in-progress` issue that holds an active approved sibling session binding on the same machine.
- REQ-4: The sequential queue coordinator contract in `skills/along-init/protocol-reference.md` MUST prohibit direct coordinator source edits and coordinator `along start` bindings on queued issues, MUST require verifying clean `git status --porcelain`, `git log -n 1`, and `.along/ISSUES/done/` before dispatching the next queued issue, and MUST require committing submodule issues first (and running `git -C <submodule> push` only when remote push was explicitly authorized by the user) before updating gitlinks in paired root issues.
- REQ-5: The queue blocker and external-step contract in `skills/along-init/protocol-reference.md` MUST prohibit subagents from hanging, editing out-of-scope tests, or passing `-n` / `--no-verify` / `--force-reason` without an explicit user reply after failure, requiring `along wrap <slug> --keep-open` when a repository code phase completes ahead of a manual operator step or returning `status: blocked` / `needs-input` with exact failure output so the coordinator halts dependent queued issues.
- REQ-6: `skills/along-team/SKILL.md`, `docs/topic--parallel-sessions.md`, and `docs/topic--runtime-hooks-and-gates.md` MUST document Google Antigravity subagent delegation via `invoke_subagent` (`TypeName: "self"`, `Model: "inherit"`, `send_message`), MUST prohibit `ConversationService/CreateConversation` for tracked subagent task execution, and MUST require write-capable subagents with isolated `conversationId` values to bind via `along start <slug>`.

## Acceptance Criteria

- [ ] `alongkit.session` and `along start <slug>` preserve active approved blackboard state when a child subagent with its own session key joins an `in-progress` issue, and log carried `ExitPlanMode` ticket approvals.
- [ ] `skills/along-init/protocol-reference.md` and regenerated `.along/PROTOCOL.md` codify isolated subagent binding, sequential queue coordinator discipline, conditional submodule push + gitlink ordering, and external-step / failure `blocked` handoffs cleanly in provider-agnostic terms.
- [ ] `skills/along-init/protocol.md` and `AGENTS.md` remain within all `along context-budget --check` byte limits (`<= 6144 B` core block).
- [ ] `skills/along-team/SKILL.md`, `docs/topic--parallel-sessions.md`, and `docs/topic--runtime-hooks-and-gates.md` document `invoke_subagent` (`Model: "inherit"`, `send_message`) vs `ConversationService/CreateConversation` and per-subagent `along start <slug>` binding.
- [ ] Hermetic tests in `tests/test_session_bindings.py`, `tests/test_scaffold_profiles.py`, and `tests/test_docs.py` pass cleanly along with `along sanitize`, `along kb-sync --check --strict`, `along hook verify --strict`, and `along issue lint --strict`.

## Relation to Orchestrator-Owned Delegation (2026-12-09)

`ADR-2026-12-09--orchestrator-owned-write-delegation` keeps this issue's self-binding contract as the
interactive-mode and no-deny-hook fallback; in orchestrated and autonomous runs, write-capable delegation
moves to `along run spawn` (`feat--orchestrator-delegated-subagents`). Plan review notes:
- REQ-2's structured receipt is reused as the child-run receipt of `feat--orchestrator-delegated-subagents`;
  keep its field names stable.
- Step 1 (`has_approved_sibling_binding`) grants approval to any session joining an `in-progress` issue
  with an approved sibling; that matches the issue-level plan approval, but the sibling check should require
  a live binding (not a stale one past its TTL) to avoid inheriting approval from an abandoned session.
- Step 3 documents Antigravity `invoke_subagent`; add one line that orchestrated runs use
  `along run spawn` instead once `feat--orchestrator-delegated-subagents` ships.
