---
protocol: along
protocol_version: "4.9.1"
slug: portable-plan-approval
type: feat
status: open
priority: high
created: 2026-12-27
updated: 2026-12-27
agent: claude-code
tags: [plans, approval, security, cloud]
blocked_by: []
related: []
plan_status: needs-approval
---

# A plan approval travels between the user's machines

## Problem
A user approves a plan on one computer, pushes it and starts the issue on another. There `along start` reports that the approval is not confirmed on this machine and asks again; the orchestrator stops with `needs-input`. Approving ahead was meant to let such a run start without questions.

Cause: `plan_status: approved` in the ticket is trusted only together with an event in `.along/.session/plan-approvals.jsonl`, which is git-ignored (ADR-2026-10-23--issue-plans-approved-ahead). The status is plain text that an agent could write, so it cannot be trusted alone. The event is not tied to the plan text either: a plan edited after approval stays approved.

## Requirements
- REQ-1: `along start` and the orchestrator MUST run a plan without a second approval when the ticket carries an approval signed by a key that this machine trusts.
- REQ-2: Along MUST reject a signed approval when the approved plan text, the verify policy, the write scope or the issue key differs from the signed one.
- REQ-3: Along MUST take trusted keys only from the host configuration, never from the repository.
- REQ-4: Along MUST refuse to sign with a key that has neither a passphrase nor a hardware confirmation.
- REQ-5: `along plan revise` MUST keep a signed approval valid, and `along plan rework` MUST void it.
- REQ-6: An approval without a signature MUST keep working on the machine where it was given.
- REQ-7: Signing and verification MUST work on Windows and Linux without a new package dependency.

## Acceptance Criteria
- [ ] A plan approved and signed in one clone starts in a second clone with its own home without a question (test).
- [ ] An untrusted key, changed plan text and a status set by hand each lead to a new question (test).
- [ ] The manual check from Windows to a Linux cloud machine passes.
- [ ] Automated tests passing
