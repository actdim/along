---
protocol: along
slug: feat--bump-version-skill-and-typography-sanitizer
type: feat
status: done
priority: medium
created: 2026-08-27
updated: 2026-08-27
completed: 2026-08-27
agent: antigravity
tags: [skills, release, typography, versioning]
milestone: v1.5.0-dashboard-and-analytics
blocked_by: []
related: []
---

# Bump Version Skill & Comprehensive Typography Sanitizer

Implemented `/along-bump-version` release automation skill and expanded `sanitize_typography.py` to strip all non-ASCII typography and invisible characters.

## Changes Made
- Created `scripts/sanitize_typography.py` replacing `sanitize_emdash.py` with full support for em-dash, en-dash, math minus, curly quotes, guillemets, ellipsis, NBSP, and ZWSP.
- Upgraded `scripts/along-bump-version.py` with auto-increment calculation (`patch`, `minor`, `major`, or custom version).
- Created `skills/along-bump-version/SKILL.md` for one-command release automation.
- Expanded global Antigravity/Gemini and protocol formatting guidelines.

## Acceptance Criteria
- [x] Legacy record, closed before the acceptance-criteria convention. Delivered in 71ea4a45 (feat(typography): add sanitize_typography.py, expand forbidden chars), aac58f55 (feat(skills): add bump-version skill and auto-increment support), 4b24df70 (bump(version): v1.5.3 - Add bump-version skill and sanitize_typography).
