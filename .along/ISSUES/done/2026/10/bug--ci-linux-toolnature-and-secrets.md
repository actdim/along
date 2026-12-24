---
protocol: along
protocol_version: "4.4.13"
slug: ci-linux-toolnature-and-secrets
type: bug
status: done
completed: 2026-10-14
priority: high
created: 2026-10-14
updated: 2026-10-14
agent: antigravity
tags: []
blocked_by: []
related: []
---

# Fix CI Linux toolnature cross-os paths and secrets false positive

On Linux CI, `toolnature.py` did not classify Windows drive-letter paths (`C:...`) as destructive targets, and the CI gates flagged a code fence without a language tag and a test fixture token as a tracked secret. Fixed in 56370b42: drive-letter targets on non-Windows hosts are classified DESTRUCTIVE, the fence got a tag and the fixture a secret pragma.

## Acceptance Criteria
- [x] Fix CI gates code-fence-language and no-tracked-secrets false positive
- [x] Fix cross-OS destructive path classification in toolnature.py
- [x] Automated tests passing
