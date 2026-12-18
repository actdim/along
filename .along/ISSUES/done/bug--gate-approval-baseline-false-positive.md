---
protocol: along
protocol_version: "4.9.1"
slug: gate-approval-baseline-false-positive
type: bug
status: done
completed: 2026-12-18
priority: high
created: 2026-12-17
updated: 2026-12-18
agent: claude-code
tags: [gates, plan-approval, hooks]
blocked_by: []
related: [task--llmhost-concurrency-lock-and-scoping]
plan_status: approved
---

# Stop gate revokes a valid plan approval when the baseline slug differs

## Problem
The Stop gate `require_plan_approval` (`scripts/alongkit/hooks/predicates.py`, around lines 1840-1860) treats a plan approval as forged when the binding's `plan_approved` flag flips to `true` without a new `approve` event in the ledger of the slug stored in the turn's `approval_baseline`. The baseline slug is the issue that was bound when the turn started. A legitimate `along plan approve <other-slug>` in the same session therefore looks forged and is revoked.

Observed on 2026-12-16 (session `claude--209dd1c3-6595-42e0-aa4a-ddbc9e84050c`):
- The session was bound to `autonomous-multi-runtime-mvp` in an earlier turn, so the baseline slug was that issue.
- `along plan approve llmhost-concurrency-lock-and-scoping` ran at 23:13:00Z, correctly, via the CLI. It wrote the approval to the llmhost ledger and set `plan_approved: true` on the binding.
- At 23:13:15Z the Stop hook logged `deny` / `require_plan_approval` / `forged plan approval revoked` in the **autonomous** ledger, reset the binding to `plan_approved: false`, and printed `PLAN_REQUIRED ... the plan for 'autonomous-multi-runtime-mvp' was marked approved this turn without 'along plan approve'`.
- No approval existed for autonomous-multi-runtime-mvp. The message is a false positive.

The same false positive appears earlier in the autonomous ledger: `2026-12-09T16:06:24Z`, session `claude--71e9c7d3-808b-44ea-9f43-914613ea4b03`, same gate, same reason. This suggests a recurring defect, not a one-off.

Side effect: the revocation also marked the autonomous issue's `state.json` as `phase: planning`, `plan_approved: false`.

## Requirements
- REQ-1: The Stop gate MUST accept a binding approval as legitimate when the `approve` event for the approved slug (`approved_slug` / `binding.slug`) exists in that slug's ledger, regardless of the turn's `approval_baseline` slug.
- REQ-2: The Stop gate MUST revoke a forged approval only when no `approve` event exists for the approved slug in its ledger since the turn started.
- REQ-3: Changing the bound issue within a turn MUST reset or re-key `approval_baseline` so a legitimate switch is not reported as forgery.
- REQ-4: The revocation message MUST name the slug whose approval was actually revoked, not the baseline slug, when they differ.
- REQ-5: The revocation MUST NOT modify the state of an issue whose approval it did not revoke (here: `autonomous-multi-runtime-mvp`).

## Acceptance Criteria
- [x] Repro test: baseline bound to slug A, then `along plan approve B` in the same turn, then Stop. No denial, binding stays approved for B.
- [x] Repro test: baseline bound to slug A, binding flag flipped to approved for B with no `approve` event anywhere, then Stop. Denial names B and revokes only B.
- [x] Existing forged-approval tests still pass (`bug--autonomous-gate-residual-holes` REQ-2 behaviour kept).
- [x] Repository tests pass (`python .along/scripts/test.py -q`).

## Notes
- Discovered while executing `task--llmhost-concurrency-lock-and-scoping`. Workaround used: `along start llmhost-concurrency-lock-and-scoping` rebinds the session (plan approval is kept for the new binding).
- Source of truth: `scripts/alongkit/hooks/predicates.py` in this repository. The installed copy under `~/.along/bin` is generated from it and must be reinstalled after the fix.
