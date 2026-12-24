# Plan: feat--hook-transcript-stream

Execution Mode: Direct

## Decisions per piece (user, 2026-12-23)
| Piece | Decision | Reason |
| :--- | :--- | :--- |
| Transcript stream (`--transcript`, `hooks.record_transcript`) | Build | The config key is validated and documented but does nothing. The stream fills a gap: `hooks_audit.jsonl` keeps only non-allow decisions, the session ledger only edits/denials/approvals, ACP run transcripts only `along run` sessions. None records every tool call with its decision across runtimes. |
| `along transcript view` / `stats` | Build | Offline reading of the stream. |
| Runtime E2E runner (`scripts/along_test_runtime_e2e.py`) | Drop | Needs installed, signed-in runtimes and real model calls (cost, nondeterminism); in CI it would almost always skip. Payload-format drift is the one thing it would catch; fixture tests cover the adapters and `along doctor` probes runtimes. |
| Trade-offs section in `docs/topic--runtime-hooks-and-gates.md` | Build | Cheap; also fixes section 5.1, which describes the stream as if it existed. |

## Steps
1. `scripts/alongkit/hooks/transcript.py` (new): `enabled(config, flag)`, `transcript_path(repo_root, slug)` -> `.along/diagnostics/transcripts/<slug>.jsonl` (`_unbound.jsonl` when no issue is bound), `record(repo_root, event, result, mode, duration_ms)` appending one redacted line: `schema, ts, runtime, session, event, tool, target (audit_target, redacted), decision (warn in shadow), gate, reason (cut to 300 chars), duration_ms, subagent`. Fail-open: any OSError/ValueError is swallowed with a debug log; `testenv.refuses_repo_write` respected. Size guard: past 5 MB the file rotates to `<slug>.1.jsonl` (one generation kept).
2. `scripts/along_hook.py`: `--transcript` flag; after `evaluate_event`, record when the flag, `hooks.record_transcript: true`, or `ALONG_HOOK_TRANSCRIPT=1` is set. Records every decision (allow, deny, warn), timed around `evaluate_event`. Slug from `session.resolve_bound` with the event's session key.
3. `along transcript view [<slug>] [--limit N] [--json]` and `along transcript stats [<slug>] [--json]` in a new `scripts/alongkit/commands/transcript.py`, wired in `scripts/along_exec.py` and its help. Slug defaults to the bound issue; with none, `view` lists the available transcripts. `stats`: calls per tool, per event, per decision, per gate, deny rate, p50/p95 hook time.
4. Tests `tests/test_hooks_transcript.py` (hermetic): off by default -> no file; config on -> one line per call with redacted secret in a command; shadow -> `warn`; deny recorded; unbound -> `_unbound.jsonl`; write failure does not change the hook answer; rotation; `view`/`stats` text and JSON on a fixture stream.
5. Docs: `docs/topic--runtime-hooks-and-gates.md` section 5.1 matches the implementation, new trade-offs section (shadow vs enforce, fail-open vs fail-closed, hook latency, transcript cost and privacy, fixture tests vs E2E); `docs/topic--cli-reference.md` entries for `along transcript` and `along_hook.py --transcript`.
6. Issue file: record the per-piece decisions above; tick acceptance criteria with evidence.

## Verify
- `python .along/scripts/test.py` (full suite).
- Manual: enable `hooks.record_transcript` in a temp repo fixture, pipe a Claude PreToolUse payload into `along_hook.py`, read `along transcript stats`.
