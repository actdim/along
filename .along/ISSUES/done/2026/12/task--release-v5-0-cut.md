---
protocol: along
protocol_version: "4.9.1"
slug: release-v5-0-cut
type: task
status: done
completed: 2026-12-26
priority: high
created: 2026-12-19
updated: 2026-12-26
agent: claude-code
tags: []
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: []
plan_status: approved
---

# Release v5.0.0: readiness gaps and cut plan

## Problem
Update 2026-12-25: the scope split is done. Every other target issue of the milestone is closed (including `bug--shell-snapshot-steals-foreign-writes`, fixed before the cut); this issue is the last one. What remains is release mechanics, see `plan.md`.

Original state (2026-12-19): Milestone `v5.0.0-agent-run-protocol-and-observability` is in progress. Its target set still has open items: the parent epic `feat--agent-run-protocol-and-observability`, `feat--agent-execution-gate-telegram`, `feat--agent-interactive-stdin-bridge`, `feat--acp-runtime-bridge`, `feat--operational-assets-and-playbooks`, `feat--system-invariants-and-health-probes`, `feat--run-telemetry-projection`, `feat--orchestrator-delegated-subagents`, `feat--autonomous-multi-runtime-mvp`, `feat--harness-config-only-routing`, `bug--codex-acp-headless-gaps`, `bug--linux-container-acp-hook-gaps`, `docs--operations-and-autonomous-systems-paradigm`, plus the new `feat--otlp-grpc-transport` and `feat--telegram-approval-callback-and-timeout`. The ASSETS/PLAYBOOKS and invariant-probe DoD items have no implementation. The current version is 4.9.5 (`pyproject.toml`, `package.json`), last tag v4.9.5.

## Requirements
- REQ-1: Each open target issue MUST be either closed with evidence or moved to a milestone (v5.1.0) by an explicit operator decision, before the cut.
- REQ-2: The version MUST be bumped to 5.0.0 through `/along-version-bump`, which updates CHANGELOG and creates the annotated tag `v5.0.0`.
- REQ-3: The cut MUST NOT happen while `python .along/scripts/test.py` fails or `along doctor` reports errors.

## Acceptance Criteria
- [x] Every v5.0.0 target issue is done or moved, and the milestone `target_issues` list matches (`along milestone show`: only this issue open).
- [x] Test suite green at the cut commit: full local suite 3113 passed; CI run 51859225384 on `0e683b0b` green on all Python legs (one Windows leg after a rerun of the known leak flake, `bug--subproc-pool-temp-leak-windows`).
- [x] `along doctor` reports 0 errors (28 warnings).
- [x] Operator approval of the cut: "сейчас выпусти релиз 5.0" (2026-12-25).

## Release
The CHANGELOG 5.0.0 section, the milestone's completed status and the annotated tag `v5.0.0` are written by `along version-bump 5.0.0 -c`, which refuses while this issue is open; it runs right after this wrap. Blockers fixed on the way: `bug--shell-snapshot-steals-foreign-writes`, `bug--installer-current-test-env-dependent`, `bug--ledger-vanished-dir-test-windows`, `bug--link-gate-append-only-conflict`.
