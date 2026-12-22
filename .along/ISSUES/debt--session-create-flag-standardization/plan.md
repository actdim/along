# Plan: one meaning per short flag in `along session`

Issue: `debt--session-create-flag-standardization`. Milestone: v5.0.0 (breaking CLI change, so it belongs in the major release).
Execution Mode: Direct (two parsers in one module, tests, docs).

## 1. Facts (2026-12-22)
Short flags in the CLI today:
- `-m` = `--milestone` in `issue create`, `issue update` (`scripts/alongkit/commands/issue.py:57,495,705,739`) and `session create` (`session.py:146,420`).
- `-s` = `--status` in `issue done/update`, `milestone list/update`, `session wrap` (`session.py:151,484`) and `along wrap` (`scripts/along_wrap.py:42`).
- `-m` = `--summary` in `session wrap` (`session.py:152,485`) and `along wrap` (`along_wrap.py:49`), pinned by `tests/test_lifecycle_wrap.py::test_11_session_wrap_short_flag_parity`.
- `-s` = `--summary` only in `session create` (`session.py:142,415`). This is the one real collision: everywhere else `-s` is status.

No doc, skill or test uses `session create -s` or `session create -m` (grep over `scripts/`, `skills/`, `docs/`, `tests/`, `hooks/`, README, AGENTS.md, PROTOCOL.md).

## 2. Decision needed (recommendation first)
- **A (recommended): drop `-s` from `session create --summary`.** `-s` then means status everywhere it exists; `--summary` stays a long flag in `create`. Old `-s "text"` fails loudly (`check_unknown_args`), it is never silently reinterpreted. `-m` keeps its two existing meanings: milestone on create commands, summary on wrap commands (the commit-message habit). Smallest break.
- B: the original wording "`-m` = summary, `-s` = status wherever both appear": `session create -m` would switch from milestone to summary. An old `-m v5.0.0` call would then write "v5.0.0" as the summary without any error. Not recommended for that reason.

## 3. Steps (option A)
1. `session.py:142` and `:415`: remove `"-s"` from `--summary` in both parsers (argparse sub-parser and the dispatch parser).
2. Usage strings and `--help` text: no change needed (they already show `--summary`).
3. Tests in `tests/test_session_create.py`: `session create <slug> -s "x"` exits non-zero with an unknown-argument message; `--summary` still works; `-m` still sets milestone. Keep `test_11_session_wrap_short_flag_parity` unchanged.
4. Docs: the `along session` rows in `docs/topic--cli-reference.md`; add a short "Short flags" note (`-s` = status, `-m` = milestone on create, summary on wrap).
5. CHANGELOG under v5.0.0, Breaking: "`along session create` no longer accepts `-s` for `--summary`".
6. Full suite.

## 4. Verification
- New tests pass; full suite green.
- `along session create --help` shows no `-s`.
- Close `bug--cli-flag-collision-and-bootstrap`'s moved item by reference in this issue's AC.

## 5. Risks
- Scripts outside this repo that call `session create -s`: they fail with a clear error, which is the intended outcome of a breaking change listed in CHANGELOG.
