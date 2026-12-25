---
protocol: along
protocol_version: "4.9.1"
slug: skill-trigger-eval-set
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [skills, quality, testing]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--skill-install-profiles]
---

# Trigger-query eval set for skill descriptions

Along ships 22 skills, and a runtime picks one by matching the user's words against each
`SKILL.md` `description`. The only check today is structural:
`tests/test_skills_and_scripts.py` asserts that `name` and `description` exist and are
non-empty. Nothing catches a description so vague that the agent calls `along-kb-sync` when
the user wanted `along-kb-search`, or a skill that never triggers at all.

Idea taken from agent-harness-next (`docs/skills-trigger-queries.md`): for each skill, a list
of queries that SHOULD trigger it and near-miss queries that should NOT, kept next to the
skill and checked in CI.

## Requirements
- REQ-1: Each skill MUST carry a trigger set (for example `skills/<name>/triggers.yaml`) with at least five `should` and three `should_not` queries, in English and Russian where the skill is used in both.
- REQ-2: A hermetic check MUST score every query against all skill descriptions with a deterministic matcher (TF-IDF, as `along kb-search` uses) and fail when a `should` query ranks another skill first or a `should_not` query ranks this skill first.
- REQ-3: An optional, non-CI mode MUST run the same set against a configured LLM runtime and report the confusion matrix.
- REQ-4: A new skill without a trigger set MUST fail the structural skill test.

## Acceptance Criteria
- [ ] Trigger sets exist for all skills in `skills/`.
- [ ] The deterministic check runs in `python .along/scripts/test.py` and fails on a planted ambiguous description.
- [ ] Descriptions that fail are rewritten as part of this issue.
- [ ] Automated tests passing.
