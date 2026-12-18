---
protocol: along
protocol_version: "4.9.1"
slug: along-command-permission-allowlist
type: feat
status: done
completed: 2026-12-18
priority: medium
created: 2026-12-17
updated: 2026-12-18
agent: claude-code
tags: [permissions, classifier, auto-mode, cli, protocol]
blocked_by: []
related: [feat--history-typed-entries, feat--plan-approval-denial-storm]
plan_status: approved
---

# Let along CLI commands run under auto mode without classifier false positives

## Problem

Under Claude Code auto mode, an automatic classifier blocks state-changing actions it judges unwanted. On 2026-12-16 it blocked
`along issue create` in this repository, even though the user had asked for the ticket explicitly. The block is a false positive
in that case, and it stops every along workflow that writes to `.along/` through the CLI: issue create/update, plan draft/approve,
session start, wrap, history append. The denial message gives only a category, not the reason. The user has no way to
pre-approve a single along command for the session, and the agent has no guidance in `AGENTS.md` on which along commands are
expected and safe to run.

Possible contributing causes (unverified): one shell call chained several state-changing commands (create, status update, `along start`);
the classifier does not see the user's explicit request in the conversation; `.along/` writes look like destructive changes.

## Requirements
- REQ-1: The project MUST document in `AGENTS.md` which `along` commands are expected and allowed under auto mode when the user has asked for the related work (issue create/update, plan draft, wrap, history append).
- REQ-2: Each state-changing along command MUST be invoked alone, not chained with other state-changing commands, in agent instructions and skills.
- REQ-3: A project allow rule for the along CLI MUST be proposed as a settings snippet for the user to review and apply; the agent MUST NOT edit security or permission settings itself.
- REQ-4: The reproduction (blocked `along issue create` with a user request in chat) MUST be captured as a test or fixture note so a regression is visible.
- REQ-5: The along CLI MUST expose a command or flag that tells the user which permission rules a given along command needs, so the allow list stays in sync with the CLI.

## Acceptance Criteria
- [x] AGENTS.md lists the along commands expected under auto mode and the rule for chained commands (REQ-1, REQ-2)
- [x] Skills that call state-changing along commands invoke them one per call (REQ-2)
- [x] Settings snippet for the along CLI allow list is drafted and reviewed by the user, not applied by the agent (REQ-3)
- [x] Reproduction note exists (REQ-4)
- [x] Allow list can be derived from the CLI (REQ-5), or the gap is recorded as a follow-up
- [x] `python .along/scripts/test.py` passes

## Reproduction (2026-12-16)

- Runtime: Claude Code, auto mode. The user asked in chat for a ticket for typed HISTORY entries.
- Call: `along issue create feat history-typed-entries --title "..."` in one shell call that also chained a status update and `along start`.
- Result: blocked by the auto mode classifier, category "Destructive or Unwanted Actions"; no reason given.
- Regression guard: `tests/test_permissions.py` `test_issue_create_is_allowed_repro_2026_12_16` keeps `along issue create` in the allow tier; the one-call rule is checked by `test_skills_and_protocol_never_chain_state_commands`.
