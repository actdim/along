---
protocol: along
protocol_version: "4.9.1"
slug: redactor-sk-word-in-slug
type: bug
status: done
completed: 2026-12-23
priority: low
created: 2026-12-23
updated: 2026-12-23
agent: claude-code
tags: [redaction]
blocked_by: []
related: [bug--redactor-sk-pattern-mangles-slugs]
plan_status: approved
---

# Audit redactor still cuts issue slugs that contain sk as a standalone word

The fix of `bug--redactor-sk-pattern-mangles-slugs` gave the `sk-` / `sk-ant-` key patterns a left word boundary, so words ending in `sk` (`desk-`, `disk-`, `task--`) now pass unchanged. A slug where `sk` is its own hyphen-separated word is still cut, because `-` is deliberately accepted before a key (to catch keys after `--`):

```text
>>> Redactor().sanitize_text("bug--sk-key-handling-in-the-redactor")
'bug--sk-[REDACTED]'
>>> Redactor().sanitize_text(".along/ISSUES/task--fix-sk-proj-key-leak-in-logs/plan.md")
'.along/ISSUES/task--fix-sk-[REDACTED]/plan.md'
```

(`scripts/alongkit/telemetry/redactor.py`.)

A second copy of the pattern lives in `scripts/alongkit/diagnostics.py` (`Redactor.SECRET_PATTERNS`, `sk-[a-zA-Z0-9_\-]{20,}` with no left boundary at all). It still has the original bug: `.along/ISSUES/task--app-core-extraction-long-slug/plan.md` becomes `.along/ISSUES/task-[REDACTED]/plan.md` and `desk-very-long-component-name-here` becomes `desk-[REDACTED]` in diagnostics incidents and feedback reports.

Denial targets, session logs and diagnostics then lose the issue key for such slugs, which is the symptom the earlier issue was about. Found while re-verifying the bugs fixed between 2026-12-09 and 2026-12-23.

## Requirements
- REQ-1: The redactor MUST leave an issue key or `.along/ISSUES/` path unchanged when its slug contains `sk` as a hyphen-separated word (for example `bug--sk-key-handling-in-the-redactor`).
- REQ-2: The redactor MUST still redact real `sk-` and `sk-ant-` keys at line start and after space, `=`, quotes, `:`, tab and `--`, as the existing tests pin.
- REQ-3: The diagnostics redactor (`alongkit/diagnostics.py`) MUST apply the same `sk-` / `sk-ant-` rules as the telemetry redactor, from one shared definition.

## Acceptance Criteria
- [x] Both examples above pass unchanged. Evidence: `test_sk_as_a_slug_word_passes_unchanged` (telemetry) and `test_01b_sanitizer_keeps_slugs_and_redacts_sk_keys` (diagnostics); both fail on the old code.
- [x] Existing redaction tests still pass. Evidence: `test_telemetry_redactor_offloader.py`, `test_feedback.py`, `test_hooks_audit_scrubbing.py` green; keys redacted after 13 prefixes (`test_keys_in_every_listed_context_are_still_redacted`).
- [x] Automated tests passing. Evidence: full suite in the commit gate.
