# Living Plan: feat--issue-bound-draft-plans

Issue: [feat--issue-bound-draft-plans](../feat--issue-bound-draft-plans.md)
Execution Mode: Role-Based (along-team)
Verify Policy: full repo test suite, hook verify, kb-sync --check --strict, sanitize, context-budget --check, gates check

## Revision 1 (2026-11-27, Coordinator / User Approved)

### Goals & Requirement Mapping
- **REQ-1**: `along plan draft [<slug>] [--plan-file <path>]` scaffolds or validates `.along/ISSUES/<key>/plan.md`, sets `plan_status: needs-approval` (reusing `PLAN_STATUSES`), and syncs the owning context's `ISSUES.md`.
- **REQ-2**: `along plan approve [<slug>]` approves `.along/ISSUES/<key>/plan.md` in place without requiring `--plan-file`; `[gate: require-plan-approval]` permits pre-approval writes to `.along/ISSUES/<key>/plan.md` (and `plan_status: needs-approval`) while blocking `plan_status: approved` forgery in `<key>.md`.
- **REQ-3**: `draft`, `approve`, `approve --from <dir>`, `revise`, `rework`, and `status` resolve issues across nested subprojects via `entities.resolve_issue_context` and read/write state, approvals, and board syncs in the owning context `ctx`.
- **REQ-4**: `skills/along-init/protocol.md`, `skills/along-init/protocol-reference.md`, regenerated `AGENTS.md` / `.along/PROTOCOL.md`, `skills/along-team/SKILL.md`, CLI help/error messages, and KB `docs/topic--*.md` guide agents to write plans directly into `.along/ISSUES/<key>/plan.md` (`needs-approval`), show that path to the user, approve in place after confirmation, and never keep plans in temp or scratch directories.

### Steps
1. Implement cross-context issue resolution (`REQ-3`)
   - Add `resolve_issue_context(repo_root, slug, include_done=False)` in `scripts/alongkit/entities/query.py` and export in `scripts/alongkit/entities/__init__.py`.
   - Wire context-aware resolution into `scripts/alongkit/commands/lifecycle.py` (`handle_plan_command`, `_require_plan_issue`, `_approve_ahead`, `_handle_batch_plan_approve`, `_validate_issue_verify_for_approval`, `_cli_approval_or_exit`), including active session resolution across subprojects via `session.resolve_bound` and per-context `sync_issues_board`.
   - Verify targeted tests (`test_multi_subproject_find.py`, `test_plan_approve_batch.py`, `test_issue_plans.py`).

2. Implement `along plan draft`, in-place `approve`, and gate checks (`REQ-1`, `REQ-2`)
   - Add `draft [<slug>] [--plan-file <path>]` handler and help entry in `scripts/alongkit/commands/lifecycle.py` (scaffolding or validating `<ctx>/.along/ISSUES/<key>/plan.md`, setting `plan_status: needs-approval`, rejecting missing/closed/stub tickets, syncing `<ctx>/.along/ISSUES.md`).
   - Make `--plan-file` optional for `along plan approve` (both active-session and approve-ahead) whenever `<ctx>/.along/ISSUES/<key>/plan.md` already has a non-scaffold plan.
   - Verify `[gate: require-plan-approval]` in `scripts/alongkit/hooks/predicates.py` permits pre-approval writes to `.along/ISSUES/<key>/plan.md` (root and nested subprojects) and `plan_status: needs-approval` while still blocking `plan_status: approved` forgery in `<key>.md`.

3. Update protocol templates, skills, CLI messages, and docs (`REQ-4`)
   - Update `skills/along-init/protocol.md`, `skills/along-init/protocol-reference.md`, and `skills/along-team/SKILL.md` to instruct writing drafts directly into `.along/ISSUES/<key>/plan.md`, showing that path, and approving in place without temp/scratch plans.
   - Regenerate `AGENTS.md` and `.along/PROTOCOL.md` via `along init .`.
   - Update CLI help/error wording in `scripts/along_exec.py`, `scripts/alongkit/commands/lifecycle.py`, `scripts/alongkit/commands/scratch.py`, `scripts/alongkit/lifecycle.py`, `scripts/alongkit/handoff.py`, and `scripts/alongkit/hooks/predicates.py`.
   - Update `docs/topic--cli-reference.md`, `docs/topic--session-lifecycle.md`, `docs/topic--setup-and-workflow.md`, `docs/topic--runtime-hooks-and-gates.md`, and `docs/topic--troubleshooting.md`, then run `along kb-sync` and `along context-budget --check`.

4. Add automated tests, run full verification, and wrap issue
   - Extend `tests/test_issue_plans.py`, `tests/test_plan_approve_batch.py`, `tests/test_multi_subproject_find.py`, and update `tests/test_subcommand_help.py` (`plan` subcommands).
   - Check off all 5 Acceptance Criteria in `.along/ISSUES/feat--issue-bound-draft-plans.md` after verification.
   - Run full repo verification suite (`test.py`, `hook verify --strict`, `kb-sync --check --strict`, `sanitize`, `context-budget --check`, `gates check`) and wrap cleanly with `along wrap issue-bound-draft-plans`.
