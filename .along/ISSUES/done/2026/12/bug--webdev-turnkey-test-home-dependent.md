---
protocol: along
protocol_version: "4.9.1"
slug: webdev-turnkey-test-home-dependent
type: bug
status: done
completed: 2026-12-23
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [tests, flaky]
blocked_by: []
related: [bug--destructive-test-home-dependent, debt--commit-deletions-dead-escalation]
plan_status: approved
---

# test_turnkey_webdev depends on a globally installed along-webdev skill

## Problem

`tests/test_webdev_scenarios.py::TestScenarioValidatorAndTurnkeyFolders::test_turnkey_webdev_folders_validate_strictly_and_run_hermetically`
dry-runs `tests/webdev/dashboard-visual-smoke/pipeline.yaml` in an empty temp repo. Its agent
stage needs the `along-webdev` skill; `orchestrator._resolve_skill_path` looks in
`<repo>/skills/`, the config dir, `~/.along/skills/` and the tool skill dirs under `~`. The temp
repo has no `skills/`, so the test passes only when the machine has `along-webdev` installed
globally and the test sees the real home. With an empty home it fails every time
(`HOME=<tmp> USERPROFILE=<tmp> pytest -k turnkey_webdev`: "Skill 'along-webdev' SKILL.md not
found in repository or global skills"); in the full suite it failed twice on 2026-12-23 and
blocked commits of `debt--commit-deletions-dead-escalation`.

## Requirements
- REQ-1: The test MUST put the repository's `skills/along-webdev/SKILL.md` into its temp repo before the pipeline dry run, so the skill resolves from the repo whatever the home directory holds.
- REQ-2: The test MUST pass with `HOME` and `USERPROFILE` pointing at an empty temp directory.

## Acceptance Criteria
- [x] The test passes with HOME / USERPROFILE set to an empty temp directory
- [x] The test passes in the full suite (`python .along/scripts/test.py`)
- [x] Automated tests passing
