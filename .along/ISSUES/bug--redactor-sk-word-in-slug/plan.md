# Plan: sk- key patterns skip hyphenated words, one definition for both redactors

Issue: `bug--redactor-sk-word-in-slug`.
Execution Mode: Direct (one concern, the `sk-` patterns: two source files and their tests).

## 1. Facts (2026-12-23)
- `alongkit/telemetry/redactor.py`: `_KEY_LEFT_BOUNDARY = r"(?<![A-Za-z0-9_])"` before `RE_ANTHROPIC_KEY` and `RE_OPENAI_KEY`. `-` is allowed before a key, so `bug--sk-key-handling-in-the-redactor` and `task--fix-sk-proj-key-leak-in-logs` are cut.
- `alongkit/diagnostics.py`: `Redactor.SECRET_PATTERNS` has `sk-[a-zA-Z0-9_\-]{20,}` with no boundary; `task--<long-slug>` and `desk-<long>` are still cut there (the original bug).
- Tests: `tests/test_telemetry_redactor_offloader.py` (slug and `desk-` cases near line 106), `tests/test_hooks_audit_scrubbing.py`.
- Checked in scratch: the boundary `(?<![A-Za-z0-9_])(?<![A-Za-z0-9]-)(?<![A-Za-z0-9]--)` leaves both slugs and `desk-...` unchanged, and still matches a key at line start, after space, `=`, `:`, a quote, `--key `, and a bare leading `--`.

## 2. Steps
1. `telemetry/redactor.py`: replace `_KEY_LEFT_BOUNDARY` with the three-lookbehind form above (a key is not preceded by a word character, by `<word>-` or by `<word>--`); keep `RE_ANTHROPIC_KEY` before `RE_OPENAI_KEY`; update the comment with the rule and this issue key.
2. `diagnostics.py`: drop its own `sk-` entry and apply `RE_ANTHROPIC_KEY` / `RE_OPENAI_KEY` from `alongkit.telemetry.redactor` (Anthropic first, placeholders `sk-ant-[REDACTED]` / `sk-[REDACTED]`). Check the import does not create a cycle (`telemetry.redactor` imports only `re` and `typing`).
3. Tests in `tests/test_telemetry_redactor_offloader.py`: both slugs above, `.along/ISSUES/bug--sk-key-handling-in-the-redactor/plan.md`, pass unchanged; real keys in every listed context are still redacted; keep the existing cases.
4. Tests for the diagnostics redactor (same file or `tests/test_feedback.py`, wherever `diagnostics.Redactor` is covered): `task--<long-slug>`, `desk-<long>`, the `sk` slugs pass; real keys are redacted.

## 3. Verification
- Redaction tests, `tests/test_hooks_audit_scrubbing.py`, `tests/test_feedback.py` green; full suite green.
- Real check: a recorded gate denial on `.along/ISSUES/bug--sk-key-handling-in-the-redactor/plan.md` shows the full path in `along gates denials`.

## 4. Risks
- A real key glued to a word by a hyphen (`token-sk-...`) is no longer redacted. Keys are emitted after `=`, `:`, whitespace, quotes or flags, so this is accepted; the comment states it.
- Diagnostics output for `sk-` keys changes from one placeholder form to the telemetry one only if they differ; both use `sk-[REDACTED]`.
