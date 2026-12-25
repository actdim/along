---
protocol: along
protocol_version: "4.9.1"
slug: agent-refreshes-lagging-copy
type: debt
status: done
completed: 2026-12-25
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: []
blocked_by: []
related: []
plan_status: approved
---

# An agent refreshes the lagging installed copy itself after an engine commit

Since `debt--installed-engine-drift`, a committed engine change in the Along source
repository makes the installed copy lag, and `along start`, `along wrap`, `along issue done`
and `along version-bump` refuse there and in its worktrees until the copy is refreshed with
`along -C <source checkout> update --global`. The refresh is written down as the user's
command only (`enginefit.Verdict.message`, `skills/along-update/SKILL.md`,
`skills/along-init/protocol-reference.md`, `docs/topic--setup-and-workflow.md`).

Almost every issue in this repository changes `scripts/`, so every such commit stops the
work, in every session of the repository, until the user answers. Decided by the user on
2026-12-25: an agent may refresh the copy itself after an engine commit in the Along source
repository. The refusals stay as a guard against a forgotten refresh.

The other stops keep the user as the one who acts: a repository newer than the engine
(another repository, another machine state) and a tree engine run against its own
repository.

## Requirements
- REQ-1: The lagging-copy message MUST name the refresh as a step the agent runs itself when
  the engine folder of the source checkout has no uncommitted changes.
- REQ-2: The lagging-copy message MUST keep the refresh with the user when the engine folder
  has uncommitted changes, so that unfinished work of any session is never installed.
- REQ-3: The messages for a repository newer than the engine and for a tree engine on its
  own repository MUST stay the user's command.
- REQ-4: The skill, the protocol reference and the setup article MUST state the same rule.

## Acceptance Criteria
- [x] With a clean engine folder the refusal and the session notice tell the agent to run the refresh command and go on.
- [x] With uncommitted engine changes they tell the agent to stop and report to the user.
- [x] The two other stops still read as the user's command.
- [x] `skills/along-update/SKILL.md`, `skills/along-init/protocol-reference.md` (and the regenerated `.along/PROTOCOL.md`) and `docs/topic--setup-and-workflow.md` state the rule.
- [x] Automated tests passing
