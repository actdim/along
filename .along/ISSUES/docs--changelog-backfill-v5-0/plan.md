# Plan: CHANGELOG and topic docs backfill for the week's fixes

Status: approved; decision A taken by the operator on 2026-12-20.
Issue: `docs--changelog-backfill-v5-0` (milestone v5.0.0, priority medium).

## 1. Current state (verified, 2026-12-19)
- `CHANGELOG.md` "Unreleased" has 4 feature or breaking bullets written by hand: host-local inference, multi-root containment, unified repo config, unified host config and explicit runtime config. None of the week's bug fixes appear.
- `.along/HISTORY.md` holds all the week's closed items (2026-12-12 to 2026-12-19). Lines 330-357 have no type (`date - slug - agent - summary`). Lines 358 onward have a type (`date - feat|fix|debt - slug - ...`).
- The engine for a generated CHANGELOG block exists: `scripts/alongkit/history.py` (`render_changelog_block`, `write_changelog`, check mode) and the CLI `along history changelog [--check]` in `scripts/alongkit/commands/lifecycle.py:943`. It renders only typed lines (`legacy_count` lines are listed only in HISTORY).
- `CHANGELOG.md` contains no `<!-- ALONG-HISTORY -->` block (grep count 0), so the generated section was never written. `along history changelog --check` through the repo entry point (`python scripts/along_exec.py history changelog --check`) reports stale. The installed global `along` on this machine answers "Unknown history subcommand 'changelog'". The installed copy is older than the repo. Confirm with `install.ps1` before relying on the global CLI.
- `docs/topic--runtime-hooks-and-gates.md` exists. It mentions Codex nested schema and apply_patch; it does not mention the Stop-loop break, the plan-approval hint, or the permission allowlist (`along permissions`, `alongkit/permissions.py`).

## 2. Decision (operator, 2026-12-20): A
The untyped week lines (330-357) will not appear in a generated changelog. Options were:
- A. Type them: add a type to each of the 28 untyped lines (feat or fix or debt). HISTORY is append-only by policy, so this must be an explicit edit approved by the operator, not a rewrite. Recommended: produces a complete generated changelog.
- B. Keep them untyped and hand-write the week's bullets in the "Unreleased" section above the generated block. Faster, but two sources of truth.

The operator chose A. The approval covers the type-token edit of lines 330-357 only; no other HISTORY line is rewritten.

## 3. Steps
1. Re-read the 28 closed items (`.along/ISSUES/done/` slugs, `HISTORY.md` lines 330-362). For each, confirm the summary matches the commit subject and the code. Do not copy a claim that the code does not show.
2. Apply decision A: add the type token to each untyped line. Run `along history changelog --check`; it must report only the expected diff.
3. Render the block: `along history changelog`. Confirm the block sits between `<!-- ALONG-HISTORY -->` and `<!-- END ALONG-HISTORY -->` and that the hand-written "Unreleased" content is preserved above it. Do not edit inside the block by hand.
4. Update `docs/topic--runtime-hooks-and-gates.md`:
   - Stop-loop break: Stop denials are excluded from `unresolved_gate_denial`; open Stop denials settle on a passing Stop (`stop-hook-denial-loop`).
   - Plan-approval hint: after three consecutive `require_plan_approval` holds, the hook prints the next step (`plan-approval-denial-storm`).
   - Permission allowlist: `along permissions list|rule`, the rule table in `alongkit/permissions.py`, and `config/claude-permissions.along.json` (`along-command-permission-allowlist`).
   Each claim must reference the code file it describes.
5. Check `docs/` for the doctor fixes (`doctor-hangs-on-submodules`: GitBudget, 5 s default, circuit breaker after 3 timeouts). Add a short note to the doctor section of the CLI reference if one exists; if none exists, record the gap in the issue instead of creating a new document.
6. Run `along kb sync --check` (docs index and links), `along sanitize` (ASCII typography) on every changed file, and the quiet test run `python .along/scripts/test.py`.
7. `along doctor`: confirm no new warnings from the edited files.

## 4. Risks
- Typed HISTORY lines change the generated block for all readers; review the diff before the commit.
- The global `along` was reinstalled from this repo on 2026-12-20 (`install.ps1 -Target all`) and now has `history changelog`. If a check gives a different result from the repo entry point (`python scripts/along_exec.py`), trust the repo entry point and note which binary was used.
- Docs describe behaviour as of each ticket. A later commit may have changed it; check the current code before writing, not the old session log.

## 5. Done when
CHANGELOG has a generated block that passes `along history changelog --check`, the runtime hooks topic covers the three behaviours with code references, `kb sync --check` and sanitize pass, tests are green.
