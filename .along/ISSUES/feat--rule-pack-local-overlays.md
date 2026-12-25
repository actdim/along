---
protocol: along
protocol_version: "4.9.1"
slug: rule-pack-local-overlays
type: feat
status: open
priority: medium
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: [rules, ergonomics]
milestone: v5.2.0-external-harness-expansion
blocked_by: []
related: []
---

# Local overlays for rule packs with base hash drift detection

Rule packs under `.along/rules/**` are owned by `along rules attach`: each file carries a
managed header with the template name and its sha256 (`scripts/alongkit/rules.py`,
`parse_rule_header`, `_is_locally_modified`), and the `rule-pack-protection` gate forbids
hand edits. That keeps packs clean, but a project has no supported place to say "we use
Poetry, not uv" or "line length is 120 here". Today the only options are editing the pack
(blocked) or writing the exception into `AGENTS.md` prose, where it drifts from the rule it
overrides.

Idea taken from agent-harness-next (standards local overlays with `extend` and `base_sha256`):
an overlay names the pack it extends and the hash of the version it was written against;
when the pack is upgraded the hash no longer matches and the overlay is flagged for review.

## Requirements
- REQ-1: A project MUST be able to add an overlay file (for example `.along/rules.local/languages/python.md`) whose front matter names `extend: languages/python.md` and `base_sha256` of the pack it was written against.
- REQ-2: Overlays MUST NOT be touched by `along rules attach` or the `rule-pack-protection` gate.
- REQ-3: `AGENTS.md` project specifics MUST list each overlay next to the pack it extends, so agents read both.
- REQ-4: When the extended pack's hash differs from `base_sha256`, `along doctor` MUST report the overlay as stale, and `along rules attach` MUST print the same warning.
- REQ-5: `along rules overlay <pack>` (or equivalent) MUST scaffold an overlay with the current hash filled in.

## Acceptance Criteria
- [ ] Overlay scaffold, listing in `AGENTS.md` and stale detection covered by tests.
- [ ] The rule-pack gate still blocks edits under `.along/rules/**` and allows the overlay folder.
- [ ] `docs/` topic on rule packs documents overlays.
- [ ] Automated tests passing.
