---
protocol: along
protocol_version: "4.9.1"
slug: redactor-sk-pattern-mangles-slugs
type: bug
status: done
completed: 2026-12-23
priority: high
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [gates, redaction]
blocked_by: []
related: [feat--gate-denial-lifecycle]
plan_status: approved
---

# Audit redactor sk- key pattern cuts issue slugs out of denial targets

## Problem

Gate denial records show the denied path with part of the issue slug replaced, e.g.
`.along/ISSUES/task-[REDACTED]/plans/...` for the issue `task--app-core-extraction`. The same
mangled text appears in `along gates denials`, the ledger `deny` event and the session log
section "Disclosed Gate Denials". The user cannot tell which issue or file a denial is about.

## Cause

`scripts/alongkit/telemetry/redactor.py`, `RE_OPENAI_KEY = sk-(?!ant-)(?:proj-)?[a-zA-Z0-9_\-]{20,}`
has no left boundary. In `task--app-core-extraction` the substring `sk-` (end of `task`) is
followed by `-app-core-extraction` (20 chars), so the match replaces it with `sk-[REDACTED]`.
`RE_ANTHROPIC_KEY` has the same shape. Any `task--*` key whose slug is 19+ characters, and
any other word ending in `sk` followed by a long hyphenated run (`desk-...`, `disk-...`), is hit.

Reproduction (from `scripts/`):

```python
from alongkit.telemetry.redactor import Redactor
Redactor().sanitize_text(".along/ISSUES/task--app-core-extraction/plans/x.md")
# -> '.along/ISSUES/task-[REDACTED]/plans/x.md'
```

Callers: `hooks/predicates.py` `_record_denial_event` / `_record_stop_denial` (target, reason),
`hooks/config.py` audit log entries, `acp/events.py`.

## Requirements
- REQ-1: `Redactor.sanitize_text` MUST NOT change `sk-` / `sk-ant-` text that is preceded by a letter, digit or `_` (left word boundary on the key patterns).
- REQ-2: `Redactor.sanitize_text` MUST still redact real OpenAI (`sk-...`, `sk-proj-...`) and Anthropic (`sk-ant-...`) keys at the start of a string, after whitespace, `=`, `:` or quotes.
- REQ-3: Denial targets recorded by the gates MUST keep the full issue key for paths under `.along/ISSUES/<type>--<slug>/`.

## Acceptance Criteria
- [x] `task--app-core-extraction`, `desk-very-long-component-name` pass through unchanged
- [x] Existing secret-redaction tests still pass; new cases for REQ-1 and REQ-2 added
- [x] A recorded denial on `.along/ISSUES/task--<long-slug>/plan.md` shows the full path in `along gates denials`
- [x] Automated tests passing
