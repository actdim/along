# Plan: debt--unify-lifecycle-decisions

Execution Mode: Role-Based (crosses entities, session, closeout, wrap, commit, start, Stop-hook predicates and doctor; core lifecycle engine)

## Context
Four lifecycle questions are answered in several places with different rules: is the issue complete enough to close, is the plan approved, which dirty paths are someone's uncommitted leftovers, and does a bypass reason apply. Disagreements surface as "one command accepts, the next refuses" (see the five related bugs). This plan records the audit (REQ-1), puts each decision behind one function in one new module `scripts/alongkit/decisions.py` (REQ-2), carries a bypass through one operation (REQ-3), and adds cross-entry-point contract tests (REQ-4).

## Audit (REQ-1, as of fafebaa2)

### A. Issue completion / stub
| # | Site | Entry point | Rule applied | Differs |
|---|---|---|---|---|
| C1 | `entities/stubs.py` `validate_issue_completion` | (library) | stub + AC heading + >=1 ticked + no unchecked unless front matter `forced_close` | reference |
| C2 | `lifecycle.py` ~2010 | `along wrap` | C1; `--force-reason` waives only `completion_waivable` reasons and writes `forced_close` | reference |
| C3 | `along_commit.py` ~350-375 | `along commit` stub gate | C1 on staged `done/` tickets (honours `forced_close`); `is_issue_stub` on open tickets | waiver read from file only |
| C4 | `commands/issue.py` ~238 | `along issue done` | C1, no waiver: `--force-reason` is accepted for denials but NOT for unchecked criteria | yes, vs C2 |
| C5 | `commands/lifecycle.py` ~146 | `along start` | `is_issue_stub` only | by design (open issue) |
| C6 | `commands/lifecycle.py` ~399 `_validate_plan_issue_not_stub` | `along plan draft/approve` | `is_issue_stub` only | by design |
| C7 | `drafts.py` ~107 | drafts | `is_issue_stub` | by design |
| C8 | `stubs.py` `audit_stub_issues` | `along doctor` | stub + C1 for done issues; reasons union | none |

### B. Plan approval
| # | Site | Entry point | Rule applied | Differs |
|---|---|---|---|---|
| P1 | `session.py` `is_plan_approved` | PreToolUse plan gate, doc-manual lock, `along start`, `plan status`, plan restart | session-scoped: binding approval or owner's blackboard `plan_approved` | reference (edit) |
| P2 | `session.py` `plan_approved_for_close` | `along wrap`, `closeout` | any session: blackboard `plan_approved` or `issue_plan_state == ready` | reference (close) |
| P3 | `predicates.py` Stop branch ~1538 | Stop hook plan gate | P1 + phase + `PLAN_READY` + autonomous env | adds phase rules inline |
| P4 | `predicates.py` `_sets_plan_approved`, `_unlogged_plan_approvals` | PreToolUse / Stop forgery guard | text `plan_status: approved` vs approval log (`plan_approval_confirmed`) | different question (forgery), keep |
| P5 | `commands/issue.py` `issue done` | `along issue done` | no approval check at all | yes, vs P2 in wrap |

### C. Uncommitted leftovers (full detail in the background audit, summarised)
| # | Site | Entry point | Rule | Differs |
|---|---|---|---|---|
| L1 | `closeout.closeout_status` | `session list`, doctor, Stop hook, `session close`, wrap shared-file drop | live ledgers (all contexts, bindings, blackboards) claim first, then `done_leftovers` | reference |
| L2 | `commands/lifecycle.py` ~164-260 | `along start` | own claim set (`scan_issues(repo_root)` only, joined with repo_root), hierarchy exclusion, `all_belong_to_issue` substring heuristic, blocks on other active issues' dirty paths | D1 path base, D2 claim set, D3 heuristic, D4 |
| L3 | `predicates.py` `check_uncommitted_wrap_before_stop` | Stop hook | L1 + session split; completion tokens of non-done slugs counted without git | D5 false positive |
| L4 | `predicates.py` `_other_live_session_paths` | Stop plan gate | L1 items' all files, by session key | D6 (different question: excuse, keep but route via shared helper) |
| L5 | `lifecycle.py` `_warn_uncommitted_work`, `_auto_commit_wrapped_work`, new-root guard | `along wrap` | `resolve_attributed_paths` (binding_root then repo_root) + `_drop_shared_attributed` | D1 |
| L6 | `closeout.run_closeout` done-issue fallback | `along session close <done>` | dirty `files` with no closing-commit filter, no `entity_files`, no live-claim exclusion | D7 |
| L7 | `closeout.done_issues_attribution` | via L1/L2 | ledger joined with ctx, not binding_root | D1 |
| - | turn rule (`turnstate`), zero-byte audit, worktree/daemon porcelain, `affected_files` | | different questions (turn change, file health, worktree safety, test selection) | out of scope, see below |

### D. Bypass
| # | Site | Rule | Differs |
|---|---|---|---|
| B1 | `bypass.guard/authorize/record` | reason + user reply after failure; recorded once per call | reference |
| B2 | wrap `_force_allowed` | one guard per wrap run, then `forced_close` persisted | reference (REQ-3 shape) |
| B3 | commit stub gate | reads `forced_close` from file; no reason passed | consistent after fafebaa2 |
| B4 | `issue done --force-reason` | guards denials only; completion not waivable | yes, vs B2 |

## Target design: `scripts/alongkit/decisions.py`
One module, four public functions, each returning a small frozen `Decision` record (`ok: bool`, `reasons: list[str]`, `waivable: list[str]`, `waived_by: str`), plus one close-route rule:

0. `close_route(status)` - `done` is a delivery and closes only through `along wrap`; `superseded`, `duplicate`, `cancelled` close without delivery through `along issue done|cancel` (or wrap, when a session ran). `along issue done` requires an explicit `--status`, refuses `done` and prints the exact `along wrap <slug> --summary "..." (--decisions <ADR...> | --no-decisions)` command.
1. `issue_completion(content, status, waiver=None)` - owns stub + criteria + `forced_close` + waivability (moves logic from `stubs.py`; `validate_issue_completion`, `is_issue_stub`, `completion_waivable` stay as thin re-exports for compatibility). Callers: wrap, commit gate, start, plan draft/approve, drafts, doctor.
2. `plan_approval(repo_root, slug, purpose, key=None)` with `purpose in {"edit", "close"}` - `edit` is P1 (+ the Stop-branch phase rule moved out of predicates), `close` is P2. Callers: plan gate (PreToolUse + Stop), doc lock, start, `plan status`, wrap, closeout. Close rule for `done`: a recorded plan (`plan_recorded`) AND approved for close, whether or not a blackboard still exists; a plan approved ahead of the session (ADR-2026-10-23--issue-plans-approved-ahead) counts. Applies at close time only: doctor and the commit gate never re-check approval on tickets already in `done/` (290 historical tickets have no plan), and history reconstruction (`along-history-sync`) is an import, not a close.
3. `uncommitted_leftovers(repo_root, scope)` - `closeout_status` becomes the only implementation; `scope` selects the view (`repository`, `issue=<slug>` with hierarchy, `session=<key>`). Fixes: one path base (binding_root) for ledger and done attribution (D1); `along start` uses the shared claim set and hierarchy option, the substring heuristic is replaced by entity-file + projection rules (D2, D3); "other active issue dirty" becomes a field of the result that start reads (D4); Stop hook drops git-less token counting (D5); `run_closeout` fallback calls `done_leftovers` (D7); one projection list (D8).
4. `BypassGrant` + `bypass_for(repo_root, name, reason, slug)` - authorises and records once per operation; checks receive the grant instead of the raw reason; wrap's `--force-reason` (one grant per run) remains the only way past a failed `done` check, recorded once (B4 disappears with `close_route`: `issue done` no longer closes as `done`).

## Steps
- [x] 1. Characterisation tests: lock current behaviour of each entry point on shared fixtures (tests/test_lifecycle_decisions_contract.py), marking the known disagreements as expected-to-change.
- [x] 2. `decisions.py` with `Decision`, `close_route` + `issue_completion`; `along issue done` requires `--status`, refuses `done` with the wrap command; switch wrap, commit gate, start, plan, drafts, doctor; update skills/docs that tell agents to run `along issue done` for delivered work.
- [x] 3. `plan_approval(purpose)`; switch predicates (PreToolUse + Stop), start, plan status, wrap, closeout; wrap refuses `done` without a recorded, approved plan even when no blackboard exists.
- [x] 4. `uncommitted_leftovers`: path base fix, start rewired, Stop token fix, closeout fallback, single projection list.
- [x] 5. `BypassGrant`; rewire wrap `_force_allowed`, `issue done`, commit trailer (commit already records one `-n` bypass and one trailer per commit; left as is).
- [x] 6. Contract tests flipped to "all entry points agree" per decision (REQ-4); full suite green.
- [x] 7. `docs/topic--runtime-hooks-and-gates.md`: new section "Shared lifecycle decisions"; `docs/topic--cli-reference.md` for `issue done`; ADR via `along decision`: "done is a delivery: wrap only, recorded and approved plan required; issue done closes without delivery".

## Out of scope (file as separate issues if wanted)
- D9 shell-written files never reach the ledger (turn rule vs ledger rule).
- D10/D11 zero-byte audit edit-set source and porcelain flag variants in worktree/daemon/submodule code.
- `affected_files` joining porcelain paths with repo_root.

## Verify
- `python .along/scripts/test.py` (full suite) after each step; contract tests in step 6 must fail on HEAD for D1-D7/B4 and pass after.
- `along lint` and `along sanitize` clean.

## Decisions taken with the user
- `along start` substring heuristic (`/<slug>`, `--<slug>`) is replaced by exact rules: the issue's entity files (ticket, issue folder, session logs) plus projections (option b). Paths that merely contain the slug no longer count as the issue's own.
- `done` is a delivery and requires a recorded, approved plan plus met acceptance criteria; it closes only through `along wrap`. Every ticket has a plan, small ones included (an inline plan in the ticket is `feat--inline-issue-plan`, separate).
- `along issue done` closes only without delivery: `superseded` (`--superseded-by`), `duplicate` (`--duplicate-of`), `cancelled`; `--status` is mandatory; `done` is refused with the exact wrap command, not delegated (wrap needs `--decisions`/`--summary` that must not be defaulted, and it commits). Statuses stay as they are, `duplicate` included.

## Risks
- Behaviour changes in `along start` (heuristic removal) may block starts that passed before: covered by characterisation fixtures and called out in the wrap summary.
- Breaking CLI change: `along issue done <slug>` without `--status` (today defaults to `done`) now errors; skills, docs and tests calling it are updated in step 2.
- Wrap refusing `done` without a plan is stricter for sessions that never wrote one; `--force-reason` stays the user-decided way past it.

## Revision 2 (2026-12-24T15:41:22Z, along plan revise)

Reason: decisions.py is a facade over the owning modules (stubs, session, closeout, bypass) instead of moving their logic; same behaviour, smaller diff

# Plan: debt--unify-lifecycle-decisions

Execution Mode: Role-Based (crosses entities, session, closeout, wrap, commit, start, Stop-hook predicates and doctor; core lifecycle engine)

## Context
Four lifecycle questions are answered in several places with different rules: is the issue complete enough to close, is the plan approved, which dirty paths are someone's uncommitted leftovers, and does a bypass reason apply. Disagreements surface as "one command accepts, the next refuses" (see the five related bugs). This plan records the audit (REQ-1), puts each decision behind one function in one new module `scripts/alongkit/decisions.py` (REQ-2), carries a bypass through one operation (REQ-3), and adds cross-entry-point contract tests (REQ-4).

## Audit (REQ-1, as of fafebaa2)

### A. Issue completion / stub
| # | Site | Entry point | Rule applied | Differs |
|---|---|---|---|---|
| C1 | `entities/stubs.py` `validate_issue_completion` | (library) | stub + AC heading + >=1 ticked + no unchecked unless front matter `forced_close` | reference |
| C2 | `lifecycle.py` ~2010 | `along wrap` | C1; `--force-reason` waives only `completion_waivable` reasons and writes `forced_close` | reference |
| C3 | `along_commit.py` ~350-375 | `along commit` stub gate | C1 on staged `done/` tickets (honours `forced_close`); `is_issue_stub` on open tickets | waiver read from file only |
| C4 | `commands/issue.py` ~238 | `along issue done` | C1, no waiver: `--force-reason` is accepted for denials but NOT for unchecked criteria | yes, vs C2 |
| C5 | `commands/lifecycle.py` ~146 | `along start` | `is_issue_stub` only | by design (open issue) |
| C6 | `commands/lifecycle.py` ~399 `_validate_plan_issue_not_stub` | `along plan draft/approve` | `is_issue_stub` only | by design |
| C7 | `drafts.py` ~107 | drafts | `is_issue_stub` | by design |
| C8 | `stubs.py` `audit_stub_issues` | `along doctor` | stub + C1 for done issues; reasons union | none |

### B. Plan approval
| # | Site | Entry point | Rule applied | Differs |
|---|---|---|---|---|
| P1 | `session.py` `is_plan_approved` | PreToolUse plan gate, doc-manual lock, `along start`, `plan status`, plan restart | session-scoped: binding approval or owner's blackboard `plan_approved` | reference (edit) |
| P2 | `session.py` `plan_approved_for_close` | `along wrap`, `closeout` | any session: blackboard `plan_approved` or `issue_plan_state == ready` | reference (close) |
| P3 | `predicates.py` Stop branch ~1538 | Stop hook plan gate | P1 + phase + `PLAN_READY` + autonomous env | adds phase rules inline |
| P4 | `predicates.py` `_sets_plan_approved`, `_unlogged_plan_approvals` | PreToolUse / Stop forgery guard | text `plan_status: approved` vs approval log (`plan_approval_confirmed`) | different question (forgery), keep |
| P5 | `commands/issue.py` `issue done` | `along issue done` | no approval check at all | yes, vs P2 in wrap |

### C. Uncommitted leftovers (full detail in the background audit, summarised)
| # | Site | Entry point | Rule | Differs |
|---|---|---|---|---|
| L1 | `closeout.closeout_status` | `session list`, doctor, Stop hook, `session close`, wrap shared-file drop | live ledgers (all contexts, bindings, blackboards) claim first, then `done_leftovers` | reference |
| L2 | `commands/lifecycle.py` ~164-260 | `along start` | own claim set (`scan_issues(repo_root)` only, joined with repo_root), hierarchy exclusion, `all_belong_to_issue` substring heuristic, blocks on other active issues' dirty paths | D1 path base, D2 claim set, D3 heuristic, D4 |
| L3 | `predicates.py` `check_uncommitted_wrap_before_stop` | Stop hook | L1 + session split; completion tokens of non-done slugs counted without git | D5 false positive |
| L4 | `predicates.py` `_other_live_session_paths` | Stop plan gate | L1 items' all files, by session key | D6 (different question: excuse, keep but route via shared helper) |
| L5 | `lifecycle.py` `_warn_uncommitted_work`, `_auto_commit_wrapped_work`, new-root guard | `along wrap` | `resolve_attributed_paths` (binding_root then repo_root) + `_drop_shared_attributed` | D1 |
| L6 | `closeout.run_closeout` done-issue fallback | `along session close <done>` | dirty `files` with no closing-commit filter, no `entity_files`, no live-claim exclusion | D7 |
| L7 | `closeout.done_issues_attribution` | via L1/L2 | ledger joined with ctx, not binding_root | D1 |
| - | turn rule (`turnstate`), zero-byte audit, worktree/daemon porcelain, `affected_files` | | different questions (turn change, file health, worktree safety, test selection) | out of scope, see below |

### D. Bypass
| # | Site | Rule | Differs |
|---|---|---|---|
| B1 | `bypass.guard/authorize/record` | reason + user reply after failure; recorded once per call | reference |
| B2 | wrap `_force_allowed` | one guard per wrap run, then `forced_close` persisted | reference (REQ-3 shape) |
| B3 | commit stub gate | reads `forced_close` from file; no reason passed | consistent after fafebaa2 |
| B4 | `issue done --force-reason` | guards denials only; completion not waivable | yes, vs B2 |

## Target design: `scripts/alongkit/decisions.py`
One module, four public functions, each returning a small frozen `Decision` record (`ok: bool`, `reasons: list[str]`, `waivable: list[str]`, `waived_by: str`), plus one close-route rule:

0. `close_route(status)` - `done` is a delivery and closes only through `along wrap`; `superseded`, `duplicate`, `cancelled` close without delivery through `along issue done|cancel` (or wrap, when a session ran). `along issue done` requires an explicit `--status`, refuses `done` and prints the exact `along wrap <slug> --summary "..." (--decisions <ADR...> | --no-decisions)` command.
1. `issue_completion(content, status, waiver=None)` - owns stub + criteria + `forced_close` + waivability (Rev 2: the rules stay in `stubs.py`; `decisions` is the facade every entry point calls, so no logic moves and no re-exports are needed). Callers: wrap, commit gate, start, plan draft/approve, drafts, doctor.
2. `plan_approval(repo_root, slug, purpose, key=None)` with `purpose in {"edit", "close"}` - `edit` is P1 (+ the Stop-branch phase rule moved out of predicates), `close` is P2. Callers: plan gate (PreToolUse + Stop), doc lock, start, `plan status`, wrap, closeout. Close rule for `done`: a recorded plan (`plan_recorded`) AND approved for close, whether or not a blackboard still exists; a plan approved ahead of the session (ADR-2026-10-23--issue-plans-approved-ahead) counts. Applies at close time only: doctor and the commit gate never re-check approval on tickets already in `done/` (290 historical tickets have no plan), and history reconstruction (`along-history-sync`) is an import, not a close.
3. `uncommitted_leftovers(repo_root, scope)` - `closeout_status` becomes the only implementation; `scope` selects the view (`repository`, `issue=<slug>` with hierarchy, `session=<key>`). Fixes: one path base (binding_root) for ledger and done attribution (D1); `along start` uses the shared claim set and hierarchy option, the substring heuristic is replaced by entity-file + projection rules (D2, D3); "other active issue dirty" becomes a field of the result that start reads (D4); Stop hook drops git-less token counting (D5); `run_closeout` fallback calls `done_leftovers` (D7); one projection list (D8).
4. `BypassGrant` + `bypass_for(repo_root, name, reason, slug)` - authorises and records once per operation; checks receive the grant instead of the raw reason; wrap's `--force-reason` (one grant per run) remains the only way past a failed `done` check, recorded once (B4 disappears with `close_route`: `issue done` no longer closes as `done`).

## Steps
- [x] 1. Characterisation tests: lock current behaviour of each entry point on shared fixtures (tests/test_lifecycle_decisions_contract.py), marking the known disagreements as expected-to-change.
- [x] 2. `decisions.py` with `Decision`, `close_route` + `issue_completion`; `along issue done` requires `--status`, refuses `done` with the wrap command; switch wrap, commit gate, start, plan, drafts, doctor; update skills/docs that tell agents to run `along issue done` for delivered work.
- [x] 3. `plan_approval(purpose)`; switch predicates (PreToolUse + Stop), start, plan status, wrap, closeout; wrap refuses `done` without a recorded, approved plan even when no blackboard exists.
- [x] 4. `uncommitted_leftovers`: path base fix, start rewired, Stop token fix, closeout fallback, single projection list.
- [x] 5. `BypassGrant`; rewire wrap `_force_allowed`, `issue done`, commit trailer (commit already records one `-n` bypass and one trailer per commit; left as is).
- [x] 6. Contract tests flipped to "all entry points agree" per decision (REQ-4); full suite green.
- [x] 7. `docs/topic--runtime-hooks-and-gates.md`: new section "Shared lifecycle decisions"; `docs/topic--cli-reference.md` for `issue done`; ADR via `along decision`: "done is a delivery: wrap only, recorded and approved plan required; issue done closes without delivery".

## Out of scope (file as separate issues if wanted)
- D9 shell-written files never reach the ledger (turn rule vs ledger rule).
- D10/D11 zero-byte audit edit-set source and porcelain flag variants in worktree/daemon/submodule code.
- `affected_files` joining porcelain paths with repo_root.

## Verify
- `python .along/scripts/test.py` (full suite) after each step; contract tests in step 6 must fail on HEAD for D1-D7/B4 and pass after.
- `along lint` and `along sanitize` clean.

## Decisions taken with the user
- `along start` substring heuristic (`/<slug>`, `--<slug>`) is replaced by exact rules: the issue's entity files (ticket, issue folder, session logs) plus projections (option b). Paths that merely contain the slug no longer count as the issue's own.
- `done` is a delivery and requires a recorded, approved plan plus met acceptance criteria; it closes only through `along wrap`. Every ticket has a plan, small ones included (an inline plan in the ticket is `feat--inline-issue-plan`, separate).
- `along issue done` closes only without delivery: `superseded` (`--superseded-by`), `duplicate` (`--duplicate-of`), `cancelled`; `--status` is mandatory; `done` is refused with the exact wrap command, not delegated (wrap needs `--decisions`/`--summary` that must not be defaulted, and it commits). Statuses stay as they are, `duplicate` included.

## Risks
- Behaviour changes in `along start` (heuristic removal) may block starts that passed before: covered by characterisation fixtures and called out in the wrap summary.
- Breaking CLI change: `along issue done <slug>` without `--status` (today defaults to `done`) now errors; skills, docs and tests calling it are updated in step 2.
- Wrap refusing `done` without a plan is stricter for sessions that never wrote one; `--force-reason` stays the user-decided way past it.
