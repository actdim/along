---
protocol: along
protocol_version: "4.4.16"
slug: autonomous-multi-runtime-mvp
type: feat
status: in-progress
priority: high
created: 2026-10-17
updated: 2026-12-21
agent: claude-code
tags: [epic, vps, multi-runtime, autonomous, mvp]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: [bug--linux-container-acp-hook-gaps, debt--docker-config-and-env-file, bug--codex-acp-headless-gaps, feat--harness-config-only-routing, feat--acp-runtime-bridge, feat--agent-interactive-stdin-bridge, feat--agent-execution-gate-telegram]
related: [feat--agent-run-protocol-and-observability, feat--byoc-kubernetes-operator-and-private-sandboxes]
plan_status: approved
---

# Epic: autonomous multi-runtime mode on an isolated VPS (MVP)

## Goal

Run a mix of agent runtimes (Claude Code, Codex, OpenCode, and Antigravity or its replacement)
semi-autonomously on a dedicated Ubuntu VPS. Runtimes cooperate only through files in the
repository (`.along/` issues, ADRs, session blackboard), a strong model plans and reviews, a cheaper
model implements, and the operator observes and answers through Telegram. One command deploys an
isolated environment for a repository.

## Two Operating Modes

| | Interactive (Windows, human in the loop) | Autonomous (container on VPS) |
| --- | --- | --- |
| Isolation | none, at the operator's risk | Docker container + egress allowlist (ADR-2026-10-17--docker-isolation-now-gvisor-later) |
| Runtime permissions | normal, with prompts | no-confirmation modes inside the container |
| Gates | may ask | allow or deny only; escalation to Telegram for a short list |
| Plan approval | operator (plan mode) | architect or reviewer role, recorded in the issue file |

## Child Issues (MVP order)

1. `spike--headless-runtimes-on-linux` - what each runtime can do headless on Linux. Blocks everything else.
2. `debt--gate-simplification` - can start immediately; removes friction in interactive mode too.
3. `debt--entity-model-slimming` - can start immediately, in parallel with 2.
4. `feat--isolated-environment-docker` - `along env up`.
5. `feat--cross-runtime-handoff-entities` - run records, review verdicts, questions, claims, `along brief`.
6. `feat--cross-runtime-supervisor-orchestrator` - MVP: implementer + reviewer loop.
7. `feat--vps-runner-daemon` - MVP: long polling, one run per repository.
8. `feat--agent-execution-gate-telegram` - MVP: one chat, one operator, status card.
9. `feat--autonomous-gate-profile` - gates that never ask in autonomous mode.

Related but not on the MVP path: `feat--agent-runtime-adapters-claude-codex-opencode` (launch part
is in scope, OTel mapping is not), `feat--agent-interactive-stdin-bridge` (replaced by the file-based
question protocol), `feat--byoc-kubernetes-operator-and-private-sandboxes` (v6 vision).

## Runtime Transport Update (2026-12-09)

- Antigravity is back in scope: the `agy` CLI (1.5.x) has a print mode with JSON output and an ACP stdio
  server (`agy acp`), so the "GUI only" verdict of `spike--headless-runtimes-on-linux` no longer holds.
- `ADR-2026-12-09--acp-first-runtime-bridge`: runtimes move from one-shot CLI runs to an ACP client bridge
  (`feat--acp-runtime-bridge`, gated by `spike--acp-runtime-hook-parity`), after the runner defects of
  `bug--orchestration-runner-reliability` are fixed.
- `ADR-2026-12-09--orchestrator-owned-write-delegation`: in autonomous runs write-capable delegation goes
  through the orchestrator (`feat--orchestrator-delegated-subagents`).

## Out of Scope for the MVP

- OpenTelemetry / OpenInference export, OTLP sinks (the JSONL event log and the Telegram card are enough).
- Telegram Mini App, inline issue search, multi-room and forum-topic routing, operator roles.
- Webhook ingress, priority queues, more than one concurrent run per repository.
- gVisor, Kubernetes, micro-VMs.

## Acceptance Criteria
- [ ] One command brings up an isolated environment for a repository on a fresh Ubuntu VPS.
- [ ] An issue dispatched from Telegram is implemented by one runtime and reviewed by another, with handoff only through files.
- [ ] A failed review re-runs the implementer with the reviewer's defects, up to a retry limit.
- [ ] An agent question reaches the operator in Telegram and the answer reaches the next run.
- [ ] No gate in autonomous mode waits for an interactive answer.

## Status 2026-12-18

The child list above is the October plan. Current state (details and code references in this issue's `plan.md`):
- Closed: spike--headless-runtimes-on-linux, debt--gate-simplification, debt--entity-model-slimming,
  feat--isolated-environment-docker, feat--cross-runtime-handoff-entities,
  feat--cross-runtime-supervisor-orchestrator, feat--vps-runner-daemon, feat--autonomous-gate-profile.
- Open on the MVP path: feat--agent-execution-gate-telegram (approved plan from 2026-12-09, stale and unordered;
  proposed re-plan to its MVP scope), feat--agent-interactive-stdin-bridge (no plan; now carries the question CLI
  and brief contract, so it is on the MVP path again).
- Added prerequisites from the global order: bug--linux-container-acp-hook-gaps (17),
  debt--docker-config-and-env-file (17b), bug--codex-acp-headless-gaps (18), feat--harness-config-only-routing (19),
  feat--acp-runtime-bridge (23).
- Not on the MVP path but parented here: debt--gate-config-layers, task--gate-event-remeasure.
- Remaining gaps no ticket covers (daemon inside the environment container, git identity, local image build,
  Codex CLI in the image) are steps of this epic's plan; the epic runs last (Order 25) and ends with an
  end-to-end acceptance run on a Docker host.
- `.along/.session/autonomous-multi-runtime-mvp/state.json` shows `phase: planning` from the false revocation of
  bug--gate-approval-baseline-false-positive (2026-12-16); it carries no meaning.

## Open questions

- Re-plan feat--agent-execution-gate-telegram to its MVP scope (Order 23b) and move Mini App, inline search,
  `/issues`, room bindings and multi-operator races to a follow-up ticket? Default: yes.
- Plan feat--agent-interactive-stdin-bridge as Order 23a (REQ-1 to REQ-4; REQ-5 goes to 23b)? Default: yes.
- Drop the `parent:` link of debt--gate-config-layers and task--gate-event-remeasure so the epic can close
  without them? Default: yes.
- Build the image locally from an Along checkout (`--build-context`) instead of publishing it? Default: local build.
