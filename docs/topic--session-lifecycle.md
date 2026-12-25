---
protocol: along
slug: session-lifecycle
title: Session & Blackboard Lifecycle Guide
type: guide
created: 2026-10-06
updated: 2026-12-25
tags: [session, blackboard, plan, trace, wrap, purge, issue-done, session-log, gates]
---

# Session & Blackboard Lifecycle Guide

How the working record of an issue is kept from `along start` to the committed session log, and
which commands and gates keep it from being lost. Command details are in the
[CLI Reference](./topic--cli-reference.md); the gates are in
[Runtime Hooks & Gates](./topic--runtime-hooks-and-gates.md).

## 1. The blackboard

Each issue in progress has a blackboard in `.along/.session/<slug>/` (not tracked by git):

| File | Content | Written by |
| --- | --- | --- |
| `state.json` | phase, approval, execution mode, steps, retries | `along start`, `along scratch`, approval |
| `plan.md` | the plan (`## Revision N`); stored in `.along/ISSUES/<key>/plan.md` for issues (only unbound blackboards keep `.along/.session/<slug>/plan.md`) | `along plan draft`, `ExitPlanMode`, `along plan approve` |
| `research.md` | findings (role-based work) | the agent |
| `execution_trace.md` | edits, test runs and results, gate denials, approvals, phase and step changes | hooks and Along commands |
| `events.jsonl` | the event ledger: one record per edit, test run, plan, approval and gate denial (with its resolve / ack), used for attribution and closeout; in orchestrated runs (`ALONG_RUN_ID`) also one `tool` record per allowed tool call (tool, phase, runtime, decision, run id, exit code and duration when known) for the telemetry exporter, dropped first when the ledger is compacted ([bug--hook-otel-export-noop]) | hooks and Along commands |
| `reviews/step-N.md` | step verdicts (role-based work) | the agent |

`along start` creates a `direct` blackboard, `along scratch init` a `role-based` one (held to the
along-team step loop). Both are recorded the same way; `direct` only means "no step loop".

## 2. Recording the plan

The plan the user approved is part of the record:

- **Claude Code**: accepting a plan with `ExitPlanMode` stores its text in `.along/ISSUES/<key>/plan.md` of the bound
  issue. A plan accepted before `along start` waits in the session binding and goes to the first
  issue started; an accepted plan also carries to a newly started slug until the user's next
  message (the plan is recorded under the new slug).
- **Elsewhere**: write the draft plan directly into `.along/ISSUES/<key>/plan.md` (never in temp or
  scratch directories), run `along plan draft <slug>` to scaffold/validate it and mark `plan_status:
  needs-approval`, show that path to the user, and after their explicit yes run
  `along plan approve <slug>` in place (`--plan-file <path>` is optional for external imports).
- Approval is refused while `.along/ISSUES/<key>/plan.md` is missing or still a scaffold.
- Where user messages are recorded (Claude Code `UserPromptSubmit` hook, in
  `.along/.session/prompts/<key>.json`), a CLI approval is refused when the plan file changed
  after the user's last message: show the plan and wait for a reply. With no recorded message
  it passes as `approved_via: cli-unverified`. The binding records `approved_via`
  (`exit-plan-mode`, `cli`, `cli-unverified`), `approved_at` and `plan_sha256`.
- A revised plan is appended as the next `## Revision N`; earlier revisions stay.

```bash
along start token-refresh
along plan draft token-refresh
along plan approve token-refresh
```

## 3. The execution trace

The trace of the issue the session is bound to is written automatically:

- every repository edit made with the agent's file tools (repeated edits of one file collapse to
  `(xN)`); the blackboard and diagnostics themselves are left out;
- `along test` runs and the test gates of `along wrap` / `along commit`, with pass or FAIL;
- gate denials (gate id and the first line of the reason);
- plan recorded and approved; phase, step-status and retry changes.

Raw test runners (`pytest`, `npm test` called directly) are not traced; use `along test`. A
session that is not bound to an issue writes no trace. The newest 400 entries are kept.

## 4. Closing an issue

Every way a blackboard leaves the repository writes it into the issue's session log
`.along/SESSIONS/<YYYY>/<date>--<slug>.md` first, as a `## Blackboard Record` section:

| Command | Session log | Blackboard |
| --- | --- | --- |
| `along wrap <slug> --no-decisions -m "..."` | record, `issues_completed`, decisions | purged after the wrap committed |
| `along issue done <slug> --status superseded\|duplicate\|cancelled` | record (if any); `done` is refused (wrap only) | purged after the move committed |
| `along scratch purge <slug> [--force --reason "..."]` | record, with the reason when forced | purged after the log is written |
| `along session gc` | record, for unbound blackboards whose issue is closed | purged after the log is written |

- `along wrap` refuses a blackboard whose plan was never recorded, unless
  `--force-reason "..."` says why; the reason is kept in the trace and the session log.
- `along wrap` runs every check before its first write, so a failed wrap leaves the tree unchanged:
  - Role-based steps (no open steps or missing reviews);
  - Approved living plan recorded (not a scaffold);
  - Issue and plan checklists: verifies that all `- [ ]` checklist items in the issue's `## Acceptance Criteria` and in the living plan `plan.md` are completed (`- [x]`); open checklist items abort wrap unless `--force-reason` is passed;
  - Pre-flight automated tests (or green test run reuse);
  - Zero-byte audit across the working tree;
  - Entity reference integrity (`--force-reason` passes the check).
  KB sync runs after the transaction commits and only warns when it fails.
- The log keeps its front matter, `## Summary`, `## Decisions` and the `## Blackboard Record`
  (step table, `### Research` if edited, `### Execution Trace`, `### Notes`, reviews, structured
  working context). The approved plan is not copied into the log (git and the plan gate hold it),
  and template placeholders (empty research headings, the generic step list) are not written.
- Attributed paths go to the front-matter list `files:` (merged on a same-day second record), not
  to a table. `along session close`, `along start`, `along doctor` and the stop gate read `files:`,
  and still read the legacy `### Attributed Files` table of older logs.
- Purge operations refuse across all commands (`along wrap`, `along scratch purge`, `along issue done`,
  `along session close`) if an unknown non-scaffold file is present in the blackboard.
- A second record of the same issue on the same day is appended as
  `## Blackboard Record (<n>, <timestamp>)`.

## 5. Checks that keep the record

- **wrap-before-stop** (end of turn): every issue closed as `done` today must be listed in
  `issues_completed` of a session log of today. Fix a gap with `along wrap <slug> --no-decisions`,
  which also works for an issue already in `done/`.
- **session-record-append-only** (`along commit`, `along gates check`, CI): a change may not
  remove or rewrite lines inside a `## Blackboard Record` of a committed session log. The Summary
  and Decisions sections stay editable.
- **`along doctor`**: warns about orphan blackboards (no session bound, issue closed or missing)
  and suggests `along session gc` or `along scratch purge <slug>`. `along session gc` archives into
  the session log and removes unbound blackboards whose issue is already closed (blackboards of
  missing issues are only reported); `along scratch purge <slug>` archives and removes one. Run
  `along doctor issues` to audit scaffold stubs.

## 6. Committing wrapped work

- **Pre-flight typography validation**: Before mutating entity state, `along wrap` validates ASCII typography across all wrap-consumed inputs (the issue file, `plan.md`, `.along/.session/<slug>/{research.md,notes.md,execution_trace.md,handoff.md,blackboard.json,reviews/*,questions/*}`, `--summary`, and rendered blackboard markdown) and, when auto-committing without `--no-verify`, runs `gates.typography_gate` repo-wide so typography violations abort cleanly with zero mutated state. `along session close` likewise checks deliverable typography before wrapping ready issues.
- **Atomic wrap auto-commit**: By default, `along wrap` automatically creates an atomic Git commit linked to the wrapped issue slug (`<type>: <summary> (refs #<slug>)`), bundling all session-attributed deliverables (resolved against `session.binding_root`, with session-log `files:` fallback on re-wraps), the moved issue file in `done/`, today's session log, and state/engine projections (`.along/ISSUES.md`, `.along/HISTORY.md`, `.along/PROTOCOL.md`, plus managed-only `AGENTS.md` changes). Compiled KB/ADR projections (`docs/INDEX.md`, `docs/decisions/INDEX.md`, `llms.txt`, `llms-full.txt`) ride along only when modified by the wrap (or belonging to `--decisions` / session-owned ADRs) and free of dangling links to uncommitted new files outside the commit set (`closeout.filter_safe_projections`). If auto-commit fails, `[OK] Successfully wrapped up` is suppressed and the emitted `next: along commit -i <slug> --paths ...` command carries the exact scoped deliverable and projection paths. `along session close` applies the same projection-safety and ADR-ownership filtering.
Other sessions' work stays out of the wrap commit: `.along/PROTOCOL.md` is left out while its tracked source
`skills/along-init/protocol-reference.md` is uncommitted (`closeout.protocol_reference_safe`), `.along/HISTORY.md` is
staged as HEAD plus this wrap's lines only (`closeout.stage_own_history`; the working file keeps the other lines),
and a file also attributed to another open issue is left out with a `[Notice]` (`closeout.foreign_owners`, the same
rule `along session close` uses to hold files back). `along commit` syncs the `.along/` boards from the index also
under `--no-verify`, so a board row for another session's untracked ticket never reaches HEAD.
- **Opting out with `--no-commit`**: When `--no-commit` is passed, `along wrap` leaves changes uncommitted. The wrap purge removes the session's binding but preserves a completion token, so a subsequent manual `along commit -i <slug> --paths ...` passes the plan gate without a new approval and consumes the token.
- **Parallel closeout**: Several issues finished in parallel are closed in one step with `along session close`; the log of each one then also lists its attributed files in `files:`. See [Parallel Sessions](./topic--parallel-sessions.md).

## 7. Session Scope Across Subprojects

A session bound to one issue can also declare a session-level scope stored in its binding (`.along/.session/bindings/<key>.json` at `session.binding_root`) as `scope: {issues: ["<ctx>:<type>--<slug>"], paths: ["<posix path>"]}`, both relative to `binding_root`:

- **Session scope vs issue `write_scope`**: Issue `write_scope` (set with `along start --write-scope`) lives on one issue's front matter, so switching the active issue with `along start <other>` switches to that issue's scope. Session scope belongs to the agent session itself and survives switching the active issue. Wrapping the bound issue removes its binding file, ending that session scope.
- **Session scope vs umbrella issues**: An umbrella issue covers children linked by `parent:` or `children:` from any bound context (not only root). Session scope covers unrelated or sibling contexts explicitly via `along session scope add <ctx>:<key>` (marking an open issue `in-progress` without rebinding, keeping it governed by the bound issue's approved plan and trace) or path-only scope via `along session scope add <path>`.
- **Gate boundaries**: A scope issue covers its own `.along/` context for both `require-active-issue` and `subproject-boundary` only while `in-progress` (closed or missing issues cover nothing). A scope path covers `require-active-issue` only; editing inside a subproject still requires an in-progress issue of that context (bound, scope issue, or umbrella). In containment, session scope extends an already-declared `write_scope` and never narrows an empty one.
- **Commands**: `along session scope add <ctx>:<key> | <path>`, `remove <entry>`, `show`, and `clear`. See [CLI Reference](./topic--cli-reference.md).
