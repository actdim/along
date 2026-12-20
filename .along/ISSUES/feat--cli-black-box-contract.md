---
protocol: along
protocol_version: "4.9.1"
slug: cli-black-box-contract
type: feat
status: open
priority: medium
created: 2026-12-20
updated: 2026-12-20
agent: claude-code
tags: [gates, cli, hooks, docs]
blocked_by: []
related: [debt--canonical-path-gate-expansion, debt--gate-config-layers, task--gate-event-remeasure]
verify: {tests: required, scope: '', reason: 'Changes production hook, CLI error and JSON output code plus tests and docs', tracked_by: '', checks: []}
---

# Make the along CLI a black box for agents: engine-read gate, actionable refusals, stable JSON output

## Problem
The engine is about 84k lines of readable Python (`scripts/`, installed to `~/.along/bin/`). When a
command refuses, or an agent meets a case it does not know how to handle, the agent often opens the engine
source, infers internals and builds a workaround (hand-edits `.along/` state, calls raw `git`, guesses
undocumented flags) instead of stopping and asking the user. `AGENTS.md` already says "treat the `along`
CLI as a black box", but that line is advice, and three gaps make it easy to ignore:

1. **Engine-read gate is partial.** `alongkit/hooks/containment.py` denies `~/.along/bin`, `<repo>/.along/bin`
   and `$ALONG_ENGINE_DIR/bin` outside the Along repo. It is not verified against every channel (shell
   `cat`/`grep`/`rg`/`Get-Content`, `python -c "import alongkit; inspect..."`, `__pycache__`, the engine
   venv under `~/.along/venv`), and the Along repo itself is fully exempt,
   so an agent that works here as a *user* of the CLI reads `scripts/` freely.
2. **Refusals do not say what to do next.** `CommandError` carries only `message`, `exit_code` and `usage`.
   There is no stable error code, no machine-readable "what is allowed now", and no explicit "stop and ask
   the user" signal. Exit codes `1` and `2` are overloaded (`docs/topic--cli-reference.md` section 5: `1` is
   both failure and gate denial, `2` is both usage error and hook denial).
3. **JSON output is uneven.** About 44 `--json` flags exist across about 69 subparsers. Coverage, shape,
   stdout purity and error behaviour under `--json` are not specified or tested as a contract, so agents fall
   back to parsing prose or reading the code that prints it.

Decision context (2026-12-20, maintainer discussion): a rewrite to Go/Rust and an MCP facade were both
considered and rejected for now. A compiled binary hides the source but does not remove the cause (unclear
refusals); a remote MCP server cannot see the local repository or run hooks, and a local one still needs the
engine installed. Closing the read channel and fixing the contract gives the same effect at a fraction of the
cost. Stable `--json` plus exit codes keep a thin facade cheap if a real consumer appears later.

## Goals
- An agent in a consumer repository cannot read engine source through any tool channel, and the denial tells
  it what to do instead.
- Every refusal is self-sufficient: the agent never needs the source to learn why it was refused, what it may
  do next, or that it must hand the decision to the user.
- Every command an agent calls has a documented, tested, stable JSON form.

## Non-goals
- Rewriting the engine or the hooks in a compiled language (see Follow-ups).
- An MCP facade or any second API surface.
- Obfuscating or encrypting the engine. The source stays open on GitHub; the gate is about agent behaviour
  during a session, not secrecy.

## Requirements

### A. Engine-read gate
- REQ-1: The containment gate MUST deny reads of installed engine source in a non-Along repository through
  every tool channel the hooks see: file tools (Read, Grep, Glob), and shell commands whose arguments resolve
  into a denied engine root (`cat`, `type`, `head`, `tail`, `less`, `grep`, `rg`, `findstr`, `Get-Content`,
  `Select-String`, `sed`, `awk`, editors, `python`/`node` one-liners that open the path).
- REQ-2: The denied set MUST cover every location that holds engine code on a host: `~/.along/bin`,
  `<repo>/.along/bin`, `$ALONG_ENGINE_DIR`, their `__pycache__`, and `alongkit` inside the engine venv
  (`~/.along/venv`). Skill instructions (`SKILL.md`, `protocol.md`, `protocol-reference.md`), rule packs and
  `.along/scripts/` lifecycle scripts owned by the consumer project MUST stay readable.
- REQ-3: The gate MUST deny shell introspection of the engine by import (`python -c "import alongkit"`,
  `inspect.getsource`, `python -m alongkit` with `-i`, `pydoc alongkit`) when run by an agent tool call in a
  non-Along repository. Running `along <cmd>` itself MUST stay allowed.
- REQ-4: The denial message MUST name the gate, state that the CLI is a black box, and list the allowed
  alternatives in this order: `along <cmd> --help`, `along explain <code>` (REQ-9), `/along-kb-search`, ask
  the user, `/along-feedback` for a suspected engine bug.
- REQ-5: An unexpected exception MUST keep its Python traceback on stderr (nothing is hidden: the source is
  public and the traceback is needed for bug reports). The CLI MUST add, as the last stderr lines after the
  traceback, the stable code `internal.unexpected` and `next: report` (file `/along-feedback`, do not retry
  with guessed flags, do not patch state by hand), so the agent's next step does not depend on reading the
  traceback.
- REQ-6: The gate MUST stay off in the Along repository (reads of `scripts/`, `skills/`, `hooks/`, `tests/`
  are allowed). A read of `scripts/alongkit/**` or `scripts/along_*.py` that follows a CLI refusal or gate
  denial in the same turn MUST be recorded as an `engine-read-after-refusal` event for `along gates stats`
  (REQ-20). No denial here in this issue; a deny rule is reconsidered from those numbers.

### B. Refusal contract
- REQ-7: Every refusal (gate denial, validation error, lifecycle refusal, precondition failure) MUST carry a
  stable machine-readable slug code `<area>.<reason>` (for example `gate.plan-not-approved`,
  `issue.not-found`, `usage.unknown-flag`), a one-sentence cause, and a `next`
  field with exactly one of: `retry_with` (a concrete command), `ask_user` (the question to put to the user),
  `report` (file feedback, do not retry). Codes MUST NOT be reused or renumbered once released.
- REQ-8: `CommandError` MUST carry `code` and `next`; one central formatter MUST render them for both prose
  (stderr) and `--json` (REQ-13). No command may print a refusal by hand, bypassing the formatter.
- REQ-9: `along explain <code>` MUST print the cause, the allowed next steps and the related gate or doc
  section for any released code, and MUST support `--json`. `along explain --list` MUST list all codes.
- REQ-10: A refusal that needs a human decision (bypass flags `-n`, `--force-reason`, `scratch fallback`, plan
  approval, scope widening) MUST say so with `next: ask_user` and MUST state that inventing a workaround is a
  protocol violation. The message MUST NOT show the bypass flag as a ready-to-paste command.
- REQ-11: Exit codes MUST be split so a caller can tell the classes apart without parsing text: `0` success,
  `1` generic failure (legacy, not yet classified), `2` usage error, then one decade per class, ordered by how
  far the agent may go alone and aligned with `next`: `10-19` agent can fix and retry (`retry_with`), `20-29`
  gate denial (`retry_with` or `ask_user`), `30-39` human decision only (`ask_user`), `40-49` report, do not
  retry (`report`; includes `internal.unexpected`). `126-255` stay reserved for the shell (`130` interrupt).
  Each class starts with its first number only (`10`, `20`, `30`, `40`); the other nine are reserved for
  later subclasses, and a new number MUST NOT change the class of an existing slug code. Exit code is the
  class, the slug code (REQ-7) is the exact reason. The change
  ships in 5.0 with no compatibility switch; in-repo hooks, CI workflows, lifecycle scripts and tests that
  branch on `1`/`2` MUST be updated in the same change, and the changelog MUST list it as breaking. Hook exit
  codes fixed by a runtime (for example Codex `2`) keep their runtime meaning; the mapping MUST be documented.
- REQ-12: `along <cmd> --help` MUST be complete for every command and subcommand: every flag, every positional,
  allowed values, exit codes that command can return, and one example. A test MUST fail when a parser accepts
  a flag that `--help` does not show.

### C. JSON output
- REQ-13: Every command that an agent calls to read or change state MUST support `--json`. The audit in
  Phase 1 produces the list; a command is exempt only with a written reason (interactive, streaming, launcher).
- REQ-14: With `--json`, stdout MUST contain exactly one JSON document and nothing else (no banners, progress
  lines, ANSI codes, BOM); all human text goes to stderr. Encoding MUST be UTF-8 on Windows and Linux
  regardless of console code page.
- REQ-15: Every JSON document MUST use one envelope, introduced for all commands at once in 5.0 (the
  dashboard API client, `along-dash`, tests and CI consumers are updated in the same change): `{"ok": bool, "schema": "<command>/<version>", "data":
  {...}}` on success and `{"ok": false, "schema": ..., "error": {"code", "message", "next"}}` on refusal. A
  refusal under `--json` MUST still exit non-zero.
- REQ-16: Each JSON shape MUST have a JSON Schema file under `config/` (next to
  `along-host-config.schema.json`), and a test MUST validate real command output against it. Field removal or
  type change MUST bump the schema version; additions are backward compatible.
- REQ-17: JSON output MUST be deterministic: stable key order, sorted collections where order has no meaning,
  ISO 8601 timestamps, forward-slash repo-relative paths, no absolute host paths unless the field is
  explicitly an absolute path.

### D. Protocol and docs
- REQ-18: `AGENTS.md` (managed block), `skills/along-init/protocol.md` and `.along/PROTOCOL.md` MUST state the
  black-box rule as a new gate `[gate: engine-black-box]`, separate from `workspace-containment`, with its own
  denial message and its own `along gates stats` line, and
  MUST describe the refusal contract in one short paragraph: read `code` and `next`, never read the engine.
- REQ-19: `docs/topic--cli-reference.md` MUST document the envelope, the exit codes and the code catalogue;
  `docs/topic--runtime-hooks-and-gates.md` MUST document the engine-read gate and its exemptions;
  `docs/topic--troubleshooting.md` MUST replace "read the script" advice, if any, with `along explain`.
  Check `doc-manual-lock` and `doc-routing-compliance` before editing.
- REQ-20: `along gates stats` MUST count engine-read denials and refusals by code, so the effect of this issue
  is measurable (how often agents reach for the source, which codes are hit most).

## Phases
1. **Audit (no behaviour change).** Inventory: (a) every engine location on Windows and Linux installs and in
   the Docker image; (b) every refusal site (`CommandError`, `ValidationError`, direct `print("[Error]...")` +
   `return 1`, hook denials) with its current text and exit code; (c) every command with its `--json` status,
   stdout purity and shape. Output: tables in `plan.md`.
2. **Engine-read gate** (REQ-1..REQ-6) with hermetic tests per channel and per platform.
3. **Refusal contract** (REQ-7..REQ-12): formatter and code catalogue first, then migrate refusal sites
   subsystem by subsystem.
4. **JSON contract** (REQ-13..REQ-17): envelope helper, schemas, then migrate commands.
5. **Protocol, docs, stats** (REQ-18..REQ-20).

Scope is well over 3 files and crosses hooks, CLI and docs, so execution goes through `along-team`
(`Execution Mode: Role-Based`). Phases 2, 3 and 4 may become child issues with `parent:` set to this one if
the audit shows they are large; decide after Phase 1.

## Decisions (maintainer, 2026-12-20)
- **D1 (Along repository itself)**: the gate stays off here; an engine read that follows a refusal in the same
  turn is counted in `along gates stats` (REQ-6, REQ-20). A deny rule scoped to the active issue is
  reconsidered later from those numbers.
- **D2 (Refusal code format)**: text slug codes `<area>.<reason>`, no numeric registry (REQ-7).
- **D3 (Exit codes)**: process exit codes are a separate, numeric layer that names only the class. Decades
  ordered by how far the agent may go alone (`10` retry, `20` gate, `30` human only, `40` report), nine
  spare numbers per class. Ships in 5.0 at once, no legacy switch (REQ-11).
- **D4 (Gate name)**: a new gate `engine-black-box`, separate from `workspace-containment` (REQ-18).
- **D5 (JSON shapes)**: one envelope for all commands at once in 5.0, consumers updated in the same change
  (REQ-15).
- **D6 (Tracebacks)**: not hidden. The source is public; the traceback stays on stderr and the CLI appends
  the code and `next: report` after it (REQ-5).

## Risks
- Over-blocking: a shell command that merely mentions `~/.along/bin/along` to *run* it must not be denied.
  Mitigation: tests for run vs read per shell, reuse of the canonical-path logic
  (`debt--canonical-path-gate-expansion`).
- Exit-code change breaks hooks, CI and user scripts. There is no compatibility switch (D3).
  Mitigation: Phase 1 inventory of every in-repo consumer of exit codes, same-change update, a breaking-change
  entry in the changelog and in `docs/topic--cli-reference.md`.
- JSON envelope breaks the dashboard and tests. Mitigation: schema tests, same-change client update (D5).
- A blocked agent with a weak refusal message is worse than today. Mitigation: ship Phase 3 for the gates
  first, and do not release Phase 2 without REQ-4.

## Follow-ups (separate issues, not in scope)
- Spike: measure hook latency per tool call (Python start plus imports) on Windows and Linux; if it is
  material, evaluate a small native binary for the hook entry point only.
- Revisit an MCP facade only when a concrete consumer without a shell appears.

## Acceptance Criteria
- [ ] Phase 1 audit tables are in `plan.md` (engine locations, refusal sites, `--json` status, exit-code
      consumers).
- [ ] REQ-1..REQ-6: in a non-Along fixture repository, every listed read channel is denied on Windows and
      Linux with the REQ-4 message, `along <cmd>` still runs; an unexpected exception keeps its traceback and
      ends with the code and `next: report`; an engine read after a refusal in the Along repo is counted.
- [ ] REQ-7..REQ-12: no refusal site bypasses the central formatter (enforced by a test), every released code
      resolves in `along explain`, exit codes match the documented table, `--help` completeness test passes.
- [ ] REQ-13..REQ-17: every non-exempt command passes the stdout-purity test and validates against its schema
      on Windows and Linux; refusals under `--json` return the error envelope and a non-zero exit.
- [ ] REQ-18..REQ-20: protocol text, the three docs and `along gates stats` are updated and match the code.
- [ ] `along lint` and `along sanitize` clean; `python .along/scripts/test.py -q` green.
