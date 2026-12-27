---
protocol: along
protocol_version: "4.9.1"
slug: ast-str-lookup-in-gates
type: debt
status: open
priority: low
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [python, deprecation]
blocked_by: []
related: []
---

# gates.py looks up the deprecated ast.Str

## Problem
`scripts/alongkit/gates.py:451` evaluates `getattr(ast, "Str", ())`. On Python 3.12 and 3.13 the lookup emits a DeprecationWarning saying that `ast.Str` will be removed in Python 3.14. The default keeps the code working after the removal, so this is noise and not a failure. On the supported versions (3.11 and later) string literals are `ast.Constant`, and the lookup is not needed. It was noted during bug--ci-python-docker-tests-red and left in place.

## Requirements
- REQ-1: `gates.py` MUST NOT access `ast.Str`.

## Acceptance Criteria
- [ ] The full suite shows no `ast.Str` DeprecationWarning.
- [ ] Automated tests passing
