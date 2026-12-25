---
protocol: along
protocol_version: "4.9.1"
slug: gate-profile-floor
type: feat
status: open
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [gates, profiles, security]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: [feat--gate-strictness-profiles]
---

# Escalation-only floor for gate strictness profiles

Gate strictness profiles already exist (`feat--gate-strictness-profiles`, closed):
`strict`, `standard`, `light` in `scripts/alongkit/profiles.py`, with per-gate modes in
`default_gates.yaml` and a set of core integrity gates that stay `block` in every profile.
The active profile resolves by priority: session binding (`along start --profile`), then
`ALONG_PROFILE`, then `.along/config.yaml`, then `standard`.

The gap: a session or an environment variable can pick a LOWER profile than the one the
repository (or the organization's global config) asked for. An agent can set
`ALONG_PROFILE=light` and silently relax gates the team chose to enforce.

Idea taken from agent-harness-next (hook profiles minimal/standard/strict where an override
can only escalate): the tracked config sets a floor, and overrides may only go stricter.

## Requirements
- REQ-1: The repository config (and the global config, where set) MUST be able to declare a minimum profile (`profile_floor`).
- REQ-2: Profile resolution MUST clamp any session or environment choice below the floor up to the floor, and report the clamp once per session.
- REQ-3: Lowering the floor MUST be possible only by editing tracked config (visible in Git), never through a session flag or environment variable.
- REQ-4: `along doctor` and `along config show` MUST show the requested profile, the floor and the effective profile with their sources.

## Acceptance Criteria
- [ ] `ALONG_PROFILE=light` with `profile_floor: standard` resolves to `standard`; covered by a test.
- [ ] `along start --profile strict` above the floor still works.
- [ ] Doctor and config show print requested, floor and effective profile.
- [ ] `docs/` topic on gate profiles updated.
- [ ] Automated tests passing.
