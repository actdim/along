# Plan: debt--session-start-token-target

Execution Mode: Direct

## Decision (user, 2026-12-23)
Keep `.along/CONSTRAINTS.md` as a mandatory read but slim it; revise the target from 3k to 4,500 tokens in an ADR. The 3k goal is unreachable while CONSTRAINTS stays mandatory: AGENTS.md (~2,085) + ISSUES.md (~963) already total ~3,050.

## Measured options for the CONSTRAINTS line format (62 active ADRs)
| Line format | CONSTRAINTS size | Mandatory total |
| :--- | :--- | :--- |
| Today: linked title + 160-char excerpt | 19,495 B (~5,130 tok) | ~8,180 tok |
| Title + ADR key | ~8,200 B (~2,160 tok) | ~5,210 tok (over 4.5k) |
| Title only | ~5,300 B (~1,400 tok) | ~4,450 tok (no headroom) |
| ADR key only | ~3,600 B (~950 tok) | ~4,000 tok |

Chosen: ADR key only (`- ADR-2026-09-01--shared-engine-package`). Keys are the protocol's reference form, the slug is descriptive, and the record is one `along kb-search` / file open away. Leaves ~500 tokens of headroom for new ADRs (~15 tokens each).

## Steps
1. `scripts/alongkit/entities/decisions.py` `sync_constraints`: emit one `- <ADR key>` line per active ADR (key = file name without `.md`; legacy `DECISIONS.md` entries use `adr_key(date, slug)`), plus a one-line header saying how to open a record. Recompile `.along/CONSTRAINTS.md` via `along decision sync`.
2. `scripts/alongkit/budget.py`: replace the `mandatory_session_bytes` check with `mandatory_session_tokens` (limit 4,500, fails above it); lower `constraints_md_bytes` to 6,144 B; the text report prints tokens for token checks. Old `mandatory_session_bytes` overrides in `.along/config.yaml` stay accepted by validation and are ignored (note in docstring).
3. Check `handoff._extract_adr_constraints` and other CONSTRAINTS readers still work with the new lines (they take `- ` lines; no change expected).
4. Tests (`tests/test_context_budget.py`, `tests/test_modular_decisions.py`, `tests/test_alongkit.py`): the token check fails a fixture whose mandatory reads exceed 4,500 tokens and passes one under it; CONSTRAINTS lines are ADR keys; live repo passes.
5. ADR `session-start-token-target-4500` (supersedes nothing; records why 3k was dropped) via `along decision create`.
6. Docs: update the CONSTRAINTS description in `skills/along-init/protocol-reference.md`, `skills/along-decision-sync/SKILL.md` and the budget mention in `docs/topic--cli-reference.md` if it names the byte check.

## Verify
- `along context-budget --check`: mandatory reads <= 4,500 tokens, exit 0.
- `python .along/scripts/test.py` (verify policy: affected; full suite before wrap).
