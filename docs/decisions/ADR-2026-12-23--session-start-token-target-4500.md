---
protocol: along
slug: session-start-token-target-4500
type: decision
title: "Session-start reads are budgeted at 4,500 tokens; CONSTRAINTS.md lists ADR keys only"
date: 2026-12-23
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-23--session-start-token-target-4500 - Session-start reads are budgeted at 4,500 tokens; CONSTRAINTS.md lists ADR keys only

- Date: 2026-12-23
- Status: accepted
- Context: debt--session-start-context-budget set a 3k-token goal for the mandatory session-start reads, but the check measured bytes (36,864 B) and passed at ~8,180 tokens. AGENTS.md (~2,085) and ISSUES.md (~985) alone are ~3,070 tokens, so 3k cannot hold while CONSTRAINTS.md stays a mandatory read; CONSTRAINTS.md carried a linked title and a 160-char excerpt per ADR (~5,130 tokens for 62 ADRs).
- Decision: The target is 4,500 estimated tokens (3.8 chars/token) for AGENTS.md + .along/ISSUES.md + .along/CONSTRAINTS.md, checked in tokens by budget.mandatory_session_tokens, which replaces mandatory_session_bytes. CONSTRAINTS.md stays mandatory but lists one ADR key per active ADR (no title, excerpt or link); constraints_md_bytes drops to 6,144 B. Measured after the change: ~4,080 tokens.
- Consequences: Agents see which ADRs are active from their descriptive keys and open a record via along kb-search or .along/DECISIONS/<key>.md when work touches its area; the one-line excerpt is gone from the always-read set. Each new ADR costs ~15 tokens, leaving room for ~25 more before the limit. Title-only lines (~4,450 tokens) and title plus key (~5,200) were rejected as too close to or over the limit; dropping CONSTRAINTS.md from the mandatory reads was rejected as losing the always-on ADR list.
