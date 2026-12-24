# Plan: sk- key patterns need a left word boundary

## Execution Mode
Direct

One source file and one test file.

## Facts verified in code
- `scripts/alongkit/telemetry/redactor.py`
  - `RE_ANTHROPIC_KEY = sk-ant-(?:api03-)?[a-zA-Z0-9_\-]{20,}` and
    `RE_OPENAI_KEY = sk-(?!ant-)(?:proj-)?[a-zA-Z0-9_\-]{20,}`: no left boundary.
  - Reproduced: `Redactor().sanitize_text(".along/ISSUES/task--app-core-extraction/plans/x.md")`
    returns `.along/ISSUES/task-[REDACTED]/plans/x.md` (`ta` + `sk-` + 20 chars).
  - `RE_GITHUB_TOKEN` (`gh[pousr]_...`) and `RE_AWS_KEY` (`AKIA...`) have the same shape, but
    their prefixes do not occur inside ordinary words or slugs (`_` and upper-case runs);
    left as they are, out of scope.
- Callers that store the result: `hooks/predicates.py` `_record_denial_event` and
  `_record_stop_denial` (denial `target`, `reason`), `hooks/config.py` `record_audit_entry`,
  `acp/events.py`, `hooks/escalation.py`. All go through `Redactor.sanitize_text`, so one fix
  covers them. Records already written stay mangled (no migration).
- Existing tests: `tests/test_telemetry_redactor_offloader.py`, `tests/test_hooks_audit_scrubbing.py`.

## Steps

### Step 1: add the boundary (`redactor.py`)
Prefix both patterns with a negative lookbehind for a key-body character:

```python
RE_ANTHROPIC_KEY = re.compile(r"(?<![A-Za-z0-9_])sk-ant-(?:api03-)?[a-zA-Z0-9_\-]{20,}")
RE_OPENAI_KEY = re.compile(r"(?<![A-Za-z0-9_])sk-(?!ant-)(?:proj-)?[a-zA-Z0-9_\-]{20,}")
```

`-` is deliberately not in the lookbehind: `KEY=sk-...` and `--key sk-...` must still match;
`task--x` is protected by the `a` before `sk`, not by the dash.

### Step 2: tests (`tests/test_telemetry_redactor_offloader.py`)
Add one test class `TestKeyPatternBoundary`:
- unchanged: `.along/ISSUES/task--app-core-extraction/plans/x.md`,
  `desk-very-long-component-name-here`, `disk-0123456789abcdefghij`;
- still redacted: `sk-` + 24 chars at string start, after a space, after `=`, after `"`,
  after `:`; `sk-proj-...`; `sk-ant-api03-...` (expect `sk-ant-[REDACTED]`).

### Step 3: denial target end to end (`tests/test_anti_silent_fallback.py`)
One test: record a denial (existing helper in that file) on
`.along/ISSUES/task--app-core-extraction/plan.md`; `session.denial_status(...)[0]["target"]`
contains `task--app-core-extraction`.

### Step 4: verify
`python .along/scripts/test.py` (full suite; the redactor is used by audit and ACP tests).

## Out of scope
- Rewriting already recorded denials/audit lines.
- Other redactor patterns.
