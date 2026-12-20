---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-21
slug: agent-interactive-stdin-bridge
agent: antigravity
branch: main
commit: 7938be8c
summary: Add along question CLI, brief operator-question contract, --auto-approve-plan, and interactive TTY prompt-and-resume loop in orchestrate.
milestone: v5.0.0-agent-run-protocol-and-observability
issues_advanced: []
issues_completed: [feat--agent-interactive-stdin-bridge]
decisions: []
files: [.along/ISSUES/feat--agent-interactive-stdin-bridge.md, .along/ISSUES/feat--agent-interactive-stdin-bridge/plan.md, docs/topic--cli-reference.md, docs/topic--multi-runtime-orchestration.md, scripts/along_exec.py, scripts/alongkit/commands/__init__.py, scripts/alongkit/commands/orchestrator.py, scripts/alongkit/commands/question.py, scripts/alongkit/handoff.py, scripts/alongkit/orchestrator.py, tests/test_handoff_entities.py, tests/test_orchestrator.py, tests/test_question_cli.py, tests/test_subcommand_help.py]
---

# Session: Agent interactive stdin bridge

## Summary
Add along question CLI, brief operator-question contract, --auto-approve-plan, and interactive TTY prompt-and-resume loop in orchestrate.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: role-based; plan revision 1; approved: true.

| Step | Title | Status | Retries | Review |
| --- | --- | --- | --- | --- |
| 1 | Step 1 | passed | 0 | yes |
| 2 | Step 2 | passed | 0 | yes |
| 3 | Step 3 | passed | 0 | yes |
| 4 | Step 4 | passed | 0 | yes |
| 5 | Step 5 | passed | 0 | yes |

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: agent-interactive-stdin-bridge
- 2026-12-20T22:59:18Z plan approved (along start --approved; approved_via: cli-unverified)
- 2026-12-20T23:00:04Z step 1: pending -> in-progress
- 2026-12-20T23:00:28Z edit scripts/alongkit/commands/question.py
- 2026-12-20T23:00:29Z edit scripts/alongkit/commands/__init__.py
- 2026-12-20T23:00:30Z edit scripts/along_exec.py
- 2026-12-20T23:00:31Z edit tests/test_subcommand_help.py
- 2026-12-20T23:00:45Z edit tests/test_question_cli.py
- 2026-12-20T23:02:33Z step 1: in-progress -> passed
- 2026-12-20T23:02:39Z step 2: pending -> in-progress
- 2026-12-20T23:02:46Z edit scripts/alongkit/handoff.py
- 2026-12-20T23:02:47Z edit tests/test_handoff_entities.py
- 2026-12-20T23:03:04Z step 2: in-progress -> passed
- 2026-12-20T23:03:13Z step 3: pending -> in-progress
- 2026-12-20T23:03:23Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T23:03:25Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-20T23:03:26Z edit tests/test_orchestrator.py
- 2026-12-20T23:03:37Z edit scripts/alongkit/orchestrator.py
- 2026-12-20T23:03:38Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-20T23:06:09Z step 3: in-progress -> passed
- 2026-12-20T23:06:19Z step 4: pending -> in-progress
- 2026-12-20T23:06:31Z edit scripts/alongkit/commands/orchestrator.py
- 2026-12-20T23:06:38Z edit tests/test_orchestrator.py (x2)
- 2026-12-20T23:09:10Z step 4: in-progress -> passed
- 2026-12-20T23:09:20Z step 5: pending -> in-progress
- 2026-12-20T23:09:27Z edit docs/topic--cli-reference.md
- 2026-12-20T23:09:28Z edit docs/topic--multi-runtime-orchestration.md
- 2026-12-20T23:10:57Z edit .along/ISSUES/feat--agent-interactive-stdin-bridge.md
- 2026-12-20T23:10:58Z edit .along/ISSUES/feat--agent-interactive-stdin-bridge/plan.md
- 2026-12-20T23:11:01Z step 5: in-progress -> passed
- 2026-12-20T23:14:26Z test pass (Wrap Quality Gate)

### Review step-1

#### Step 1 Review: `along question` CLI (REQ-2)

VERDICT: PASS

##### Summary
- Created `scripts/alongkit/commands/question.py` with module execution guard copied from `commands/brief.py` (including `Run: python .along/scripts/test.py`), exact `USAGE`, `build_parser()`, `_resolve_slug()`, `_question_payload()`, and `handle_question_command()`.
- Exported `handle_question_command` in `scripts/alongkit/commands/__init__.py` (alphabetical).
- Wired `question` into `scripts/along_exec.py` (import, `_BOARD_COMMANDS`, `print_help`, `native_routers`).
- Added `"question": ["list", "show", "answer", "create"]` to `ROUTERS` in `tests/test_subcommand_help.py`.
- Created `tests/test_question_cli.py` using `hermetic.make_repo_fixture(..., test=self)` and `hermetic.along_home(self)` covering all 9 specified test cases.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_question_cli.py tests/test_subcommand_help.py tests/test_cli_argparse.py -q` -> `Ran 19 tests in 96.543s - OK`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_question_cli.py, test_subcommand_help.py, test_cli_argparse.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-2]
- Blast Radius: DEGRADED (PASS) [static search]
- Clean Typography: EXECUTED (PASS)

### Review step-2

#### Step 2 Review: Question contract in every brief (REQ-3)

VERDICT: PASS

##### Summary
- Added `_question_contract(slug)` next to `_plan_guidance()` in `scripts/alongkit/handoff.py` with the exact contract text specifying `along question create`, handoff note instruction, `needs-input` pause, and file fallback under `.along/.session/<slug>/questions/q-<N>.md`.
- Inserted `## Asking the Operator` in `generate_brief()` right after `## Plan` and before `## Current Step` so tail truncation preserves it for all roles in `SUPPORTED_BRIEF_ROLES`.
- Added `test_brief_contains_question_contract_for_every_role` and `test_question_contract_survives_truncation` (with a long handoff note that triggers truncation) in `tests/test_handoff_entities.py`.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_handoff_entities.py -q` -> `Ran 35 tests in 5.646s - OK`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_handoff_entities.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-3]
- Blast Radius: DEGRADED (PASS) [static search]
- Clean Typography: EXECUTED (PASS)

### Review step-3

#### Step 3 Review: `--auto-approve-plan` (REQ-4)

VERDICT: PASS

##### Summary
- Added `auto_approve_plan: bool = False` keyword to `CrossRuntimeOrchestrator.__init__` (stored as `self.auto_approve_plan`) and `run_orchestration()` in `scripts/alongkit/orchestrator.py`.
- Updated `run_architect_phase()` so `self_approve = self.auto_approve_plan or env_ok`, sets `approved_by = "operator (--auto-approve-plan)"` and logs `session.append_trace(..., "plan approved by the operator through --auto-approve-plan")` when `auto_approve_plan` is True.
- Left `run_issue_plan_phase()` and `PipelineOrchestrator` untouched (reverted accidental multi-match insertions in `PipelineOrchestrator` and `_handle_orchestrate_pipeline_command` before running tests).
- Added `--auto-approve-plan` flag to `handle_orchestrate_command()` in `scripts/alongkit/commands/orchestrator.py` and forwarded `auto_approve_plan=parsed.auto_approve_plan` to `orchestrator.run_orchestration()`.
- Added `test_architect_with_auto_approve_flag_advances`, `test_auto_approve_flag_does_not_approve_waiting_issue_plan`, and `test_cli_passes_auto_approve_plan` to `tests/test_orchestrator.py`.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_orchestrator.py -q` -> `Ran 35 tests in 140.375s - OK`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_orchestrator.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-4]
- Blast Radius: DEGRADED (PASS) [static search]
- Clean Typography: EXECUTED (PASS)

### Review step-4

#### Step 4 Review: Inline answers in a terminal (REQ-1)

VERDICT: PASS

##### Summary
- Added `MAX_INTERACTIVE_ROUNDS = 10`, `_stdio_is_tty()`, `_prompt_open_questions()` (writing prompts to `sys.stderr`, reading answers via `sys.stdin.readline()`, stopping on EOF/empty input, mapping 1-based numeric choice to option text, recording `answered_by="operator-cli"`), and `--no-interactive` in `scripts/alongkit/commands/orchestrator.py`.
- Minted `run_id = parsed.run_id or f"orch-{uuid.uuid4().hex[:12]}"` before the first `run_orchestration()` call and passed the same `run_id` with `resume=True` across interactive resume rounds.
- Paused without prompting when `needs-input` has no open questions, printing the `along plan approve` / `--auto-approve-plan` / `--resume` hint to `sys.stderr`.
- Added `TestCliInteractiveQuestions` (6 tests) in `tests/test_orchestrator.py` using `hermetic.make_repo_fixture(..., test=self)` and `hermetic.along_home(self)`.

##### Verification
- `$env:ALONG_TEST_MODE="affected"; python .along/scripts/test.py tests/test_orchestrator.py -q` -> `Ran 41 tests in 140.569s - OK`.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [test_orchestrator.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1]
- Blast Radius: DEGRADED (PASS) [static search]
- Clean Typography: EXECUTED (PASS)

### Review step-5

#### Step 5 Review: Docs, KB sync, and ticket reconciliation

VERDICT: PASS

##### Summary
- Updated `docs/topic--cli-reference.md`: documented `--auto-approve-plan`, `--no-interactive`, `--resume`, `--run-id`, and the terminal answer loop under `### along orchestrate`; added `### along question` after `### along brief` with subcommands, exit codes, and usage examples.
- Updated `docs/topic--multi-runtime-orchestration.md`: documented `--auto-approve-plan` alongside `ALONG_ARCHITECT_SELF_APPROVAL` and added the `Questions` item covering the brief contract, pause, `along question answer`, terminal loop, and Telegram (planned under `feat--agent-execution-gate-telegram`).
- Preserved the `REQ-5` re-scope line in `.along/ISSUES/feat--agent-interactive-stdin-bridge.md` and ticked all 5 Acceptance Criteria and all 6 Definition of Done checkboxes after automated checks passed.
- Ran `python scripts/along_kb_sync.py` (updated `llms-full.txt`; 839 links verified).

##### Verification
- `tests/test_question_cli.py`, `tests/test_subcommand_help.py`, `tests/test_cli_argparse.py` -> 19 passed (OK).
- `tests/test_handoff_entities.py` -> 35 passed (OK).
- `tests/test_orchestrator.py` -> 41 passed (OK).
- `tests/test_docs.py`, `tests/test_skills_and_scripts.py`, `tests/test_alongkit.py`, `tests/test_daemon.py`, `tests/test_pipeline_orchestrator.py`, `tests/test_zz_hermetic_suite.py` -> 241 passed, 1 skipped (OK).
- `tests/test_cli_argparse.py` (re-run after `docs/topic--cli-reference.md` edit) -> 4 passed (OK).
- `python scripts/along_exec.py lint <7 modified paths>` -> all checks passed.
- `python scripts/along_exec.py sanitize` -> 1736 files scanned, no banned characters.
- `python scripts/along_kb_sync.py --check` -> exit 0, 839 links verified.

Gate Execution Manifest:
- Workspace Isolation: EXECUTED (PASS) [mode: inherit (default)]
- File Integrity: EXECUTED (PASS)
- Automated Tests: EXECUTED (PASS) [commands 1-3 + test_zz_hermetic_suite.py]
- Diff Scope Audit: EXECUTED (PASS)
- Requirement Traceability: EXECUTED (PASS) [REQ-1, REQ-2, REQ-3, REQ-4]
- Blast Radius: DEGRADED (PASS) [static search]
- Documentation Parity: EXECUTED (PASS)
- Clean Typography: EXECUTED (PASS)
