# Plan: Along CLI commands under auto mode without classifier false positives

## Prerequisite

- Reproduction is known: on 2026-12-16 `along issue create feat history-typed-entries ...` was blocked by the auto mode classifier (category "Destructive or Unwanted Actions") although the user asked for the ticket.
- Permission settings are the user's to change. The agent drafts, the user applies.

## Scope & Architecture

The classifier is outside this repo, so the fix lives in what along controls:

1. Agent guidance in `AGENTS.md`: which along state commands are expected under auto mode when the user asked for the work, and that each state-changing command is run alone.
2. Skills that call state-changing along commands (`along-issue-sync`, `along-wrap`, `along-decision-sync`, `along-commit`) follow the same one-command-per-call rule.
3. A settings snippet (allow rules for `along issue`, `along plan`, `along wrap`, `along history`) drafted into the repo as a reviewed file, not applied.
4. CLI support for listing the permission rule an along command needs, so the snippet can be generated and kept in sync.

Non-goals: changing the classifier, editing user or global permission settings, disabling auto mode.

## Steps

### Step 1: Reproduction note
- Record the blocked call, its category and the user request in an issue note (no secrets, no personal data).

### Step 2: AGENTS.md guidance
- Add a short section: expected along state commands under auto mode, one command per call, `along start` run separately, no chaining of state writes.

### Step 3: Skill wording
- Update the state-writing skills so each state-changing along command is a separate call.

### Step 4: Allow-list snippet
- Draft the allow rules for the along CLI as a file the user reviews. The agent does not write it into settings.

### Step 5: CLI rule listing
- Add `along permissions list` (or a flag on existing commands) printing the rule each along command needs. Hermetic test on the output format.

### Step 6: Tests
- Hermetic tests for the listing output. No test touches the user's settings.

## Verification Plan

- `python .along/scripts/test.py` passes.
- Reviewed snippet matches the output of the listing command.
- Manual check by the user in a new auto mode session: `along issue create` runs without a block.

## Requirement -> Step map

| Requirement | Step |
| --- | --- |
| REQ-1 AGENTS.md guidance | 2 |
| REQ-2 one command per call | 2, 3 |
| REQ-3 snippet, user applies | 4 |
| REQ-4 reproduction captured | 1 |
| REQ-5 CLI lists rules | 5, 6 |

## Risks & Edge Cases

- The classifier may still block even with guidance: the issue records this and the follow-up is the user's settings and the classifier configuration.
- Allow rules that are too broad would hide real destructive actions: the snippet covers only the along CLI subcommands listed above, not `rm` or raw git.

## Open questions for the user

1. Which along subcommands should the allow snippet include?
2. Should `along start` be allowed too, or kept behind a confirmation?
