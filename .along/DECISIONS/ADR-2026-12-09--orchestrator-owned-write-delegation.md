---
protocol: along
slug: orchestrator-owned-write-delegation
type: decision
title: "Write-capable delegation goes through the orchestrator; native subagents stay read-only"
date: 2026-12-09
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-09--orchestrator-owned-write-delegation - Write-capable delegation goes through the orchestrator; native subagents stay read-only

- Date: 2026-12-09
- Status: accepted
- Context: Runtimes start their own subagents (Claude Code Task/Agent, Antigravity invoke_subagent). A native child gets its own conversation or session id, is not bound to the issue, writes no attributed ledger events and is judged wrongly by gates; feat--subagent-queue-and-session-binding addresses this with a prose contract that the child must run along start itself. bb instead denies native subagent tools in PreToolUse and makes agents delegate through its own CLI (thread spawn, wait, output), so every child is a tracked run.
- Decision: In orchestrated and autonomous runs, write-capable delegation is done through the Along orchestrator (along run spawn / wait / output with a parent run id), which creates a child run already bound to the issue, with its own session, worktree policy and events. Native subagent tools stay allowed for read-only work (search, research). Where a runtime hook can deny a tool call, PreToolUse denies write-capable native subagents in those runs with a message pointing to along run spawn. In interactive mode and on runtimes without deny-capable hooks, the self-binding contract of feat--subagent-queue-and-session-binding remains the fallback.
- Consequences: Every write-capable child is visible, attributed and gated like a normal session; the conversationId binding problem disappears for orchestrated runs. Orchestrated children cost more than native ones (new process, cold context), so read-only native subagents are kept. Two mechanisms coexist (enforced delegation and the prose fallback) and both must be documented.
