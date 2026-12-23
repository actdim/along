# Plan: sk- key patterns skip hyphenated words, one definition for both redactors

Issue: `bug--redactor-sk-word-in-slug`.
Execution Mode: Direct (one concern, the `sk-` patterns: one new tiny module, two redactors and their tests).

## 1. Facts (2026-12-23)
- `alongkit/telemetry/redactor.py`: `_KEY_LEFT_BOUNDARY = r"(?<![A-Za-z0-9_])"` before `RE_ANTHROPIC_KEY` and `RE_OPENAI_KEY`. `-` is allowed before a key, so `bug--sk-key-handling-in-the-redactor` and `task--fix-sk-proj-key-leak-in-logs` are cut.
- `alongkit/diagnostics.py`: `Redactor.SECRET_PATTERNS` has `sk-[a-zA-Z0-9_\-]{20,}` with no boundary; `task--<long-slug>` and `desk-<long>` are still cut there (the original bug).
- Tests: `tests/test_telemetry_redactor_offloader.py` (slug and `desk-` cases near line 106), `tests/test_hooks_audit_scrubbing.py`.
- `alongkit/telemetry/__init__.py` imports `offloader`, `otlp`, `spool`, `tracer`, so importing
  `alongkit.telemetry.redactor` loads the whole telemetry package. No cycle (nothing in `telemetry/`
  imports `diagnostics`), but diagnostics must keep working when other modules are broken.
- `diagnostics.Redactor` is covered by `tests/test_feedback.py:52` (`test_01_sanitizer_redacts_secrets_and_paths`,
  via `along_feedback.Redactor`).
- Checked in scratch (re-checked 2026-12-23 on 22 strings): the boundary `(?<![A-Za-z0-9_])(?<![A-Za-z0-9]-)(?<![A-Za-z0-9]--)` leaves both slugs and `desk-...` unchanged, and still matches a key at line start, after space, `=`, `:`, a quote, `--key `, and a bare leading `--`.

## 2. Steps
1. New `alongkit/secret_patterns.py` (imports only `re`): `KEY_LEFT_BOUNDARY` in the three-lookbehind form above (a key is not preceded by a word character, by `<word>-` or by `<word>--`), `RE_ANTHROPIC_KEY`, `RE_OPENAI_KEY`, a comment with the rule, the accepted gap and this issue key. Library-module guard like the other `alongkit` modules.
2. `telemetry/redactor.py`: drop its own `_KEY_LEFT_BOUNDARY` and the two key regexes, import them from `alongkit.secret_patterns`; keep the names `RE_ANTHROPIC_KEY` / `RE_OPENAI_KEY` available from `telemetry.redactor` (re-export) so existing imports keep working; Anthropic still applied before OpenAI.
3. `diagnostics.py`: drop its own `sk-` entry from `SECRET_PATTERNS`; insert the two shared patterns from `alongkit.secret_patterns` (Anthropic first, placeholders `sk-ant-[REDACTED]` / `sk-[REDACTED]`). No import of `alongkit.telemetry`.
4. Tests in `tests/test_telemetry_redactor_offloader.py`: both slugs above, `.along/ISSUES/bug--sk-key-handling-in-the-redactor/plan.md`, pass unchanged; real keys in every listed context are still redacted; keep the existing cases.
5. Tests in `tests/test_feedback.py` (next to `test_01_sanitizer_redacts_secrets_and_paths`): `task--<long-slug>`, `desk-<long>`, the `sk` slugs pass unchanged; real `sk-` and `sk-ant-` keys are redacted (`sk-ant-[REDACTED]` for Anthropic).
6. A test that `alongkit.diagnostics` imports without loading `alongkit.telemetry` (fresh interpreter, check `sys.modules`).

## 3. Verification
- Redaction tests, `tests/test_hooks_audit_scrubbing.py`, `tests/test_feedback.py` green; full suite green.
- Real check: a recorded gate denial on `.along/ISSUES/bug--sk-key-handling-in-the-redactor/plan.md` shows the full path in `along gates denials`.

## 4. Risks
- A real key glued to a word by a hyphen (`token-sk-...`) is no longer redacted. Keys are emitted after `=`, `:`, whitespace, quotes or flags, so this is accepted; the comment states it.
- Diagnostics output for `sk-` keys changes from one placeholder form to the telemetry one only if they differ; both use `sk-[REDACTED]`. New: Anthropic keys in diagnostics become `sk-ant-[REDACTED]` instead of `sk-[REDACTED]`.
- `alongkit/secret_patterns.py` is a new helper module in `scripts/alongkit/`, where helpers belong (`tests/test_alongkit.py` checks placement).

## Revision 2 (2026-12-23T18:18:31Z, along plan revise)

Reason: diagnostics already loads telemetry through telegram.py; the import-isolation test is out of scope

Correction made during the work (2026-12-23):

Step 6 (test that `alongkit.diagnostics` imports without loading `alongkit.telemetry`) is dropped.
`alongkit/telegram.py:31` already imports `alongkit.telemetry.redactor`, and `diagnostics` imports
`telegram`, so the telemetry package was loaded before this issue and still is. Changing
`telegram.py` is outside this issue. The shared `alongkit/secret_patterns.py` still keeps
`diagnostics` from depending on `telemetry` directly; the transitive load through `telegram` is
reported to the user and not fixed here.
