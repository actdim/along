---
protocol: along
slug: done-is-a-wrap-delivery-with-shared-decisions
type: decision
title: "Done is a delivery closed only by wrap; lifecycle decisions live in one module"
date: 2026-12-24
status: accepted
tags: [adr, architecture, decision]
---

# ADR-2026-12-24--done-is-a-wrap-delivery-with-shared-decisions - Done is a delivery closed only by wrap; lifecycle decisions live in one module

- Date: 2026-12-24
- Status: accepted
- Context: Wrap, issue done, commit, start, session list/close, the Stop hook, PreToolUse gates and doctor each answered completion, plan approval, uncommitted leftovers and bypass on their own, so one command accepted a step the next refused (bug--start-stale-done-leftovers, bug--stop-hook-uncommitted-false-positives, bug--wrap-ignores-plan-approval, bug--wrap-force-commit-silent-fail). along issue done closed issues as done with almost none of wrap's checks, and wrap closed done without any plan when no blackboard existed.
- Decision: alongkit.decisions holds one function per decision (close_route, issue_completion/issue_stub, plan_approval with purposes edit/session/close, uncommitted_leftovers, BypassGrant); every entry point calls it, the rules stay in the modules owning the data. done is a delivery: it closes only through along wrap and needs a recorded plan approved through a recorded approval (any session, approved ahead included) plus complete acceptance criteria; --force-reason passes under the bypass rules, authorised and recorded once per operation. along issue done closes without delivery only (superseded, duplicate, cancelled) and requires --status. A path is the starting issue's own work only by its ledger, entity files or projections, never by containing the slug. The close rule is read at close time; tickets already in done/ are not re-judged.
- Consequences: One answer per question across commands, held by tests/test_lifecycle_decisions_contract.py. Breaking CLI change: along issue done without --status, or with done, now errors. Every delivered ticket needs a plan, small ones included (feat--inline-issue-plan would lower that cost). along start may block on leftovers its old substring heuristic let through.
