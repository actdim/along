---
protocol: along
slug: denial-ack-and-approve-settlement
type: decision
title: "Denial settlement: ack counts a reply after the denial, approve needs one"
date: 2026-12-23
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-23--denial-ack-and-approve-settlement - Denial settlement: ack counts a reply after the denial, approve needs one

- Date: 2026-12-23
- Status: accepted
- Context: ADR-2026-10-23 (gate-denials-are-ledger-events) counted an ack only when the user replied after the ack, so a decision the user gave before the agent ran ack was ignored and the agent had to ask twice. along gates approve was added later with no check at all and was missing from help and gate messages, so agents could not tell ack from approve. [bug--gates-ack-approve-confusion]
- Decision: 1. along gates ack <id> --note records that the agent told the user what was not done; it settles once the user's last message is newer than the denial, whether that reply came before or after the ack. 2. along gates approve <id> records that the user already accepted the denial and settles at once, but only when the user wrote after the denial; where the runtime records no user messages it is allowed as user-approval-unverified. 3. Help, closeout, wrap and Stop gate messages name both commands with this one-line meaning. Supersedes the ack-verification rule of ADR-2026-10-23; the rest of that ADR stands.
- Consequences: A reply given before the ack no longer forces a second question. approve is no longer an unchecked override: approving a denial newer than the user's last message is refused, so the user must see it first. Denials from before the user's last message can be approved without a new reply.
