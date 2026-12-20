# Plan: Agent questions through files - `along question`, brief contract, TTY answers, `--auto-approve-plan`

Execution Mode: Role-Based (7 source files across CLI router, handoff and orchestrator, plus tests and docs)
Order: 23a (after 23 feat--acp-runtime-bridge, before 23b feat--agent-execution-gate-telegram and 24)
Depends on: feat--acp-runtime-bridge (23: edits `handoff.py`, `orchestrator.py` and `commands/orchestrator.py` first, and its Step 5 writes ACP agent questions into the same question files; rebase on it), debt--test-temp-dir-leak (10: `hermetic.make_repo_fixture(test=self)` used by the new tests). Not needed: anything Telegram (REQ-5 moved to 23b).
Touches: `scripts/alongkit/commands/question.py` (new), `scripts/alongkit/commands/__init__.py`, `scripts/along_exec.py`, `scripts/alongkit/handoff.py`, `scripts/alongkit/orchestrator.py`, `scripts/alongkit/commands/orchestrator.py`, `tests/test_question_cli.py` (new), `tests/test_handoff_entities.py`, `tests/test_orchestrator.py`, `tests/test_subcommand_help.py`, `docs/topic--cli-reference.md`, `docs/topic--multi-runtime-orchestration.md`

## Problem & Root Cause (verified in code, 2026-12-18)

The question entity exists, but nothing lets an agent raise one or an operator answer one without editing files:

- `scripts/alongkit/handoff.py`: `create_question` (line 460, writes `.along/.session/<slug>/questions/q-<N>.md`
  with front matter `id, status, question, options, recommended, answer, answered_by, created_at, answered_at`),
  `load_question` (498), `answer_question` (515), `list_questions` (546), `has_open_questions` (568). No CLI calls
  them except the daemon resume path (`daemon.py` `resume_run` 1954-1957) and the dashboard.
- `scripts/alongkit/commands/` has no `question.py`; `scripts/along_exec.py` `native_routers` (328-361) has no
  `question` key (REQ-2).
- `handoff.generate_brief` (982-1080) lists answered questions (`_extract_answered_questions` 928) but never tells a
  role how to ask one (REQ-3). The only "stop with needs-input" text is in `_plan_guidance` (970-979) for plan rework.
- The orchestrator already halts correctly when a question exists: every role phase checks
  `outcome == "needs-input" or handoff.has_open_questions(...)` (`orchestrator.py` 361, 419, 751, 843). So the
  agent's real signal is the open question file, not an outcome string; runners rarely set `outcome`
  (`runner/base.py` 643-648 takes it from `parse_output` only).
- `commands/orchestrator.py` `handle_orchestrate_command` (148-273) prints
  `-> [Orchestrator] Halted: waiting for operator input (status: needs-input).` (247) and exits
  `EXIT_NEEDS_INPUT`; there is no inline answer loop (REQ-1).
- Plan self-approval is only the env var: `CrossRuntimeOrchestrator.run_architect_phase` (396) reads
  `ALONG_ARCHITECT_SELF_APPROVAL` at 452-460; no CLI flag (REQ-4).
- Runner children already get `ALONG_ISSUE_SLUG` (`runner/base.py` `build_env` 317), and
  `session.resolve_active_session` (875) returns it first, so `along question create` without a slug works inside
  any run Along starts.

Ticket staleness: REQ-5 (Telegram cards) is moved to feat--agent-execution-gate-telegram (23b); the ticket says so
after this plan lands. Line numbers above are today's; Orders 19 and 23 edit `orchestrator.py` and
`commands/orchestrator.py` first, so locate code by function name.

## Design / Decisions

1. **One CLI module** `commands/question.py` over the existing `handoff` functions; no new storage, no new keys.
   Slug resolution: explicit `<slug>` (issue slug or key through `entities.find_issue_by_slug`, else an existing
   session directory), else `session.get_active_session_slug(repo_root)` (env `ALONG_ISSUE_SLUG` first).
2. **The brief tells every role how to ask**: a fixed `## Asking the Operator` section placed right after `## Plan`
   (before `## Current Step`), so tail truncation of the brief (1073-1078) never removes it.
3. **TTY loop lives in the CLI handler**, not in the orchestrator engine: the engine still returns `needs-input`;
   `handle_orchestrate_command` prompts, records answers with `answered_by: "operator-cli"`, and calls
   `run_orchestration(..., resume=True)` again with the same run id. Prompts go to stderr, answers are read with
   `sys.stdin.readline()` (CLI rule: stdout is data).
4. **`--auto-approve-plan`** is a constructor flag of `CrossRuntimeOrchestrator` that has exactly the effect of
   `ALONG_ARCHITECT_SELF_APPROVAL=1` in `run_architect_phase`, plus attribution `approved_by: "operator
   (--auto-approve-plan)"` and one trace line. It does not approve an issue plan that waits for the user
   (`run_issue_plan_phase` 474-510 unchanged).

## Steps

### Step 1: `along question` command (REQ-2)
**Files**: `scripts/alongkit/commands/question.py` (new), `scripts/alongkit/commands/__init__.py`,
`scripts/along_exec.py`, `tests/test_question_cli.py` (new), `tests/test_subcommand_help.py`

`commands/question.py` (module header and `__main__` guard copied from `commands/brief.py` 1-14, including the text
`Run: python .along/scripts/test.py`, which `tests/test_cli_argparse.py` 116-128 checks):

- `USAGE` (exact):

  ```text
  Usage: along question <subcommand> [args...]

  Subcommands:
    list    [<slug>] [--status open|answered] [--json]
    show    <slug> <qid> [--json]
    answer  <slug> <qid> --answer "<text>" [--by <name>]
    create  [<slug>] --question "<text>" [--options "a,b"] [--recommended <a>] [--body "<text>"]
  ```

- `def build_parser() -> argparse.ArgumentParser`: `prog="along question"`, subparsers `dest="sub"`:
  - `list`: `slug` (`nargs="?"`), `--status` (`choices=handoff.QUESTION_STATUSES`, default None), `--json`.
  - `show`: `slug`, `qid`, `--json`.
  - `answer`: `slug`, `qid`, `--answer` (required), `--by` (default `"operator-cli"`).
  - `create`: `slug` (`nargs="?"`), `--question` (required), `--options` (default None), `--recommended`
    (default None), `--body` (default `""`).
- `def _resolve_slug(repo_root: str, slug: Optional[str]) -> str`:
  - given: `iss = entities.find_issue_by_slug(repo_root, slug)` -> `str(iss["slug"])`; else if
    `os.path.isdir(session.get_session_dir(repo_root, slug))` -> `slug`; else raise
    `CommandError(f"No issue '{slug}' in this context. Run 'along issue find {slug}'.", exit_code=1)`.
  - omitted: `session.get_active_session_slug(repo_root)`; None -> `CommandError("No <slug> given and no active
    issue for this session; pass the issue slug.", exit_code=2)`.
- `def handle_question_command(repo_root: str, args: List[str]) -> int`:
  - no args or `args[0] in ("-h", "--help", "help")`: print `USAGE`, return 0.
  - unknown subcommand: print `[Error] Unknown question subcommand '<sub>'. Run 'along question --help'.` to
    stderr, return 2.
  - parse with `build_parser().parse_args(args)`; catch `CommandError` -> print `[Error] <msg>` to stderr, return
    its `exit_code`; catch `ValueError` from `handoff` (bad id) -> `[Error] <msg>`, return 2.
  - `list`: rows via `handoff.list_questions(repo_root, slug, status=...)`. Text: one line per question
    `f"{q['id']:<6} {q['status']:<9} {question_text}"` with the question cut to 80 chars; empty -> `No questions for
    '<slug>'.`. `--json`: `json.dumps({"slug": slug, "questions": [...]}, indent=2)` where each item is the front
    matter plus `"path"` (POSIX path relative to `repo_root`, from `file_path`), without `body` and `file_path`.
  - `show`: `handoff.load_question`; None -> `[Error] Question '<qid>' not found for '<slug>'.` return 1. Text:
    `id`, `status`, `question`, numbered `options` (mark `recommended` with ` (recommended)`), `answer`,
    `answered_by`, then the body. `--json`: same dict as `list` items plus `"body"`.
  - `answer`: load; None -> return 1 as in `show`; `status == "answered"` -> `[Error] Question '<qid>' is already
    answered by <answered_by>.` return 1; empty `--answer` after strip -> `[Error] --answer must not be empty.`
    return 2; else `handoff.answer_question(repo_root, slug, qid, answer, answered_by=by)`, print
    `-> Answered <qid> for '<slug>'.`, return 0.
  - `create`: `question.strip()` empty -> return 2 with `[Error] --question must not be empty.`; options =
    `[o.strip() for o in options.split(",") if o.strip()]` or `None`; `recommended` given and options given and
    `recommended not in options` -> `[Error] --recommended must be one of --options.` return 2; then
    `handoff.create_question(repo_root, slug, question, options=options, recommended=recommended, body=body)`;
    print `-> Created question <id> for '<slug>': <relative POSIX path>` and
    `   Stop this run now; the operator's answer appears in your next brief.`; return 0.
- `commands/__init__.py`: `from .question import handle_question_command` and add it to `__all__` (alphabetical).
- `along_exec.py`: import `handle_question_command` in the block at 21-50; add `"question"` to `_BOARD_COMMANDS`
  (101-104); add `"question": handle_question_command,` to `native_routers` after `"orchestrate"` (357); in
  `print_help` after the `brief` line (174) add
  `  question       Agent questions for the operator (list|show|answer|create)`.
- `tests/test_subcommand_help.py` `ROUTERS` (33-53): add `"question": ["list", "show", "answer", "create"],`.
- Tests `tests/test_question_cli.py` (guard header like `tests/test_orchestrator.py` 13-18; `import hermetic`;
  `self.repo = hermetic.make_repo_fixture(prefix="along-test-question-", test=self)`; slug `fixture-sample-task`
  with `session.init_session(self.repo, slug, title="Fixture Sample Task")`; call `handle_question_command`
  directly with `contextlib.redirect_stdout` / `redirect_stderr` into `io.StringIO`):
  - `test_create_then_list_shows_open_question`: create with `--options "RS256,HS256" --recommended RS256` -> 0;
    `list fixture-sample-task --json` -> one item, `status == "open"`, `options == ["RS256", "HS256"]`,
    `path` ends with `questions/q-1.md`.
  - `test_create_rejects_recommended_not_in_options`: `--options "a,b" --recommended c` -> 2, no file created.
  - `test_create_without_slug_uses_issue_slug_env`: `mock.patch.dict(os.environ, {"ALONG_ISSUE_SLUG":
    "fixture-sample-task"})`, `create --question "Q?"` -> 0 and `handoff.list_questions` has one item.
  - `test_create_without_slug_and_no_session_exits_2`: env without `ALONG_ISSUE_SLUG`, `session.get_active_session_slug`
    patched to return None -> 2.
  - `test_answer_records_attribution`: create, then `answer fixture-sample-task q-1 --answer RS256` -> 0;
    `handoff.load_question(...)["answered_by"] == "operator-cli"`, `answer == "RS256"`.
  - `test_answer_twice_is_refused`: second answer -> 1, answer unchanged.
  - `test_show_json_round_trip`: `show ... q-1 --json` parses, has `question`, `body`.
  - `test_unknown_slug_exits_1`: `list no-such-issue` -> 1, stderr contains `along issue find`.
  - `test_help_lists_subcommands`: `["--help"]` -> 0, stdout contains `Usage:` and all four subcommand names.

### Step 2: Question contract in every brief (REQ-3)
**Files**: `scripts/alongkit/handoff.py`, `tests/test_handoff_entities.py`

- New `def _question_contract(slug: str) -> str` next to `_plan_guidance` (970) returning exactly (ASCII):

  ```text
  If the ticket, the plan and the answers below do not decide something you need, do not guess. Ask the operator:
  `along question create <slug> --question "<one question>" --options "<a>,<b>" --recommended "<a>"`
  Then write one line in the handoff note saying what you asked, make no further edits, and end this run.
  The run pauses (needs-input); the answer appears under "Answered Questions" in your next brief.
  Without the `along` command, write `.along/.session/<slug>/questions/q-<N>.md` (next free N) with front matter
  `id: q-<N>`, `status: open`, `question`, `options` (list), `recommended`, `answer: null`, `answered_by: null`
  and the reason in the body.
  ```

  with `<slug>` replaced by the real slug (the other `<...>` stay literal).
- `generate_brief` (982): insert `"## Asking the Operator", _question_contract(slug), "",` into `sections` right
  after the `_plan_guidance(...)` entry and its blank line (today 1042-1044), before `"## Current Step"`. Same text
  for all four roles.
- Tests in `TestAlongBrief` (448):
  - `test_brief_contains_question_contract_for_every_role`: for each of `handoff.SUPPORTED_BRIEF_ROLES`, the brief
    contains `## Asking the Operator`, `along question create brief-task`, and the index of `## Asking the
    Operator` is lower than the index of `## Current Step`.
  - `test_question_contract_survives_truncation`: `generate_brief(..., max_bytes=2048)` still contains
    `along question create brief-task`.

### Step 3: `--auto-approve-plan` (REQ-4)
**Files**: `scripts/alongkit/orchestrator.py`, `scripts/alongkit/commands/orchestrator.py`, `tests/test_orchestrator.py`

- `CrossRuntimeOrchestrator.__init__` (159-207): new keyword `auto_approve_plan: bool = False` after `run_id`;
  store `self.auto_approve_plan = bool(auto_approve_plan)`.
- `run_architect_phase` (396), block at 451-472: `env_ok = os.environ.get(...)` as today;
  `self_approve = self.auto_approve_plan or env_ok`. After the existing `st["approved_by"] = "architect"` line, set
  `st["approved_by"] = "operator (--auto-approve-plan)"` when `self.auto_approve_plan` is True; after the state
  save, when the flag is set, call `session.append_trace(self.repo_root, self.slug, "plan approved by the operator
  through --auto-approve-plan")`.
- `run_orchestration` (2233-2265): new keyword `auto_approve_plan: bool = False` passed to the constructor.
- `commands/orchestrator.py` issue parser (153-179): `parser.add_argument("--auto-approve-plan",
  action="store_true", help="Approve the architect's plan for this run and continue to implementation")`; pass
  `auto_approve_plan=parsed.auto_approve_plan` to `run_orchestration` (217-232).
- Tests:
  - `TestArchitectSelfApprovalGate.test_architect_with_auto_approve_flag_advances` (pattern of 707-726, env cleared
    with `mock.patch.dict(os.environ, {}, clear=True)`, orchestrator built with `auto_approve_plan=True`): status
    `done`, `plan_approved` True, `approved_by == "operator (--auto-approve-plan)"`, phase `execution`.
  - `test_auto_approve_flag_does_not_approve_waiting_issue_plan`: issue front matter `plan_status: needs-approval`
    with a plan file (write via `session.set_plan_status` and `textio.write_text(session.plan_path(...))`),
    `run_issue_plan_phase()` with the flag -> `status == "needs-input"`.
  - `TestCliOrchestratorCommands.test_cli_passes_auto_approve_plan`: patch
    `alongkit.commands.orchestrator.orchestrator.run_orchestration` (return `{"status": "completed"}`), call
    `handle_orchestrate_command(self.repo, [slug, "--auto-approve-plan"])` -> 0 and the mock's kwargs have
    `auto_approve_plan=True`.

### Step 4: Inline answers in a terminal (REQ-1)
**Files**: `scripts/alongkit/commands/orchestrator.py`, `tests/test_orchestrator.py`

- Module level: `MAX_INTERACTIVE_ROUNDS = 10`; `def _stdio_is_tty() -> bool` returning
  `sys.stdin.isatty() and sys.stderr.isatty()` (False on `AttributeError` / `ValueError`).
- `def _prompt_open_questions(repo_root: str, slug: str) -> int` (number answered):
  - for each `q` in `handoff.list_questions(repo_root, slug, status="open")`: write to `sys.stderr`
    `f"\n[Question {q['id']}] {q['question']}\n"`, then each option as `f"  {i}) {opt}"` (1-based) plus
    ` (recommended)` when `opt == q.get("recommended")`, then the prompt
    `"Answer (option number or text; empty line stops): "`; flush; `line = sys.stdin.readline()`.
  - `line == ""` (EOF) or `line.strip() == ""` -> stop and return the count so far.
  - `line.strip()` is a digit in `1..len(options)` -> the option text; else the stripped text.
  - `handoff.answer_question(repo_root, slug, q["id"], answer, answered_by="operator-cli")`; count += 1.
- Issue parser: `parser.add_argument("--no-interactive", action="store_true", help="Never prompt; halt with
  needs-input as before")`.
- Before the first `run_orchestration` call: `run_id = parsed.run_id or f"orch-{uuid.uuid4().hex[:12]}"` (same
  format as `orchestrator.py` 190; `import uuid`) and pass `run_id=run_id` to every call.
- `interactive = _stdio_is_tty() and not (parsed.no_interactive or parsed.json or parsed.dry_run)`.
- After the first call (inside the same `try` that maps exceptions, 217-238): loop
  `rounds = 0; while result.get("status") == "needs-input" and interactive and rounds < MAX_INTERACTIVE_ROUNDS:`
  - no open questions (`handoff.has_open_questions` False, e.g. plan approval) -> print to stderr
    `-> [Orchestrator] Paused: <reason or "waiting for the user">. Approve with 'along plan approve <slug>' or
    rerun with --auto-approve-plan, then 'along orchestrate <slug> --resume'.` and `break`.
  - `answered = _prompt_open_questions(repo_root, target_slug)`; `answered == 0` -> `break`.
  - print `-> [Orchestrator] Resuming '<slug>' with <answered> answer(s)...` to stderr; `result =
    orchestrator.run_orchestration(<same arguments as the first call>, resume=True, run_id=run_id)`;
    `rounds += 1`.
- The existing status printing and exit mapping (240-273) then run on the final `result` unchanged.
- Tests (new class `TestCliInteractiveQuestions` in `tests/test_orchestrator.py`, fixture as in
  `TestCliOrchestratorCommands` 729-738 using `make_repo_fixture(..., test=self)`; patch
  `alongkit.commands.orchestrator._stdio_is_tty`, `sys.stdin` (an `io.StringIO`) and
  `alongkit.commands.orchestrator.orchestrator.run_orchestration` with a `side_effect` list):
  - `test_tty_prompt_answers_and_resumes`: first call creates question `q-1` (options `RS256`, `HS256`) and returns
    `{"status": "needs-input"}`, second returns `{"status": "completed"}`; stdin `"2\n"` -> exit 0; question
    answered `HS256` by `operator-cli`; second call kwargs `resume=True` and the same `run_id` as the first.
  - `test_non_tty_halts_without_prompt`: `_stdio_is_tty` False -> one call, exit `orchestrator.EXIT_NEEDS_INPUT`,
    question still open.
  - `test_no_interactive_flag_halts`: TTY True with `--no-interactive` -> one call, exit `EXIT_NEEDS_INPUT`.
  - `test_empty_input_stops`: stdin `"\n"` -> one call, exit `EXIT_NEEDS_INPUT`, question open.
  - `test_plan_wait_does_not_prompt`: needs-input without questions -> one call, stderr contains
    `along plan approve`, exit `EXIT_NEEDS_INPUT`.
  - `test_rounds_are_bounded`: every call returns needs-input after creating a new question; stdin has 20 answers
    -> exactly `1 + MAX_INTERACTIVE_ROUNDS` calls.

### Step 5: Docs, ticket note
**Files**: `docs/topic--cli-reference.md`, `docs/topic--multi-runtime-orchestration.md`,
`.along/ISSUES/feat--agent-interactive-stdin-bridge.md`

- `topic--cli-reference.md`: in `### along orchestrate` (760-780) add options `--auto-approve-plan`,
  `--no-interactive`, `--resume`, `--run-id` and one sentence on the terminal answer loop; new section
  `### along question` after `### along brief` (824-836) with the four subcommands, exit codes (0 ok, 1 not found or
  already answered, 2 usage) and a `bash` usage fence:

  ```bash
  along question list my-feature --status open
  along question answer my-feature q-1 --answer "RS256"
  along question create my-feature --question "Which token algorithm?" --options "RS256,HS256" --recommended RS256
  ```

- `topic--multi-runtime-orchestration.md` section 3.2 (135-145): after item 2 add one item "Questions": the
  brief's `## Asking the Operator` contract, the pause, answers via `along question answer`, the terminal loop,
  daemon runs answered from Telegram (23b), and `--auto-approve-plan` next to `ALONG_ARCHITECT_SELF_APPROVAL`.
- Run `along kb-sync`.
- Ticket: under REQ-5 the line `Moved to feat--agent-execution-gate-telegram (2026-12-18); not part of this ticket.`
  (already added by the plan author; keep it). Tick acceptance criteria only when their tests pass.

## Verification Plan / Commands (in order)
1. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_question_cli.py tests/test_handoff_entities.py tests/test_orchestrator.py -q` -> pass.
2. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_subcommand_help.py tests/test_cli_argparse.py tests/test_docs.py tests/test_skills_and_scripts.py tests/test_alongkit.py -q` -> pass (router help, library guard, documented commands).
3. `ALONG_TEST_MODE=affected python .along/scripts/test.py tests/test_daemon.py tests/test_pipeline_orchestrator.py -q` -> pass, no existing test edited (non-interactive behavior unchanged; daemon workers have `stdin=DEVNULL`, `daemon.py` 1547).
4. `along lint scripts/alongkit/commands/question.py scripts/alongkit/handoff.py scripts/alongkit/orchestrator.py scripts/alongkit/commands/orchestrator.py scripts/along_exec.py docs/topic--cli-reference.md docs/topic--multi-runtime-orchestration.md` -> clean.
5. `along sanitize` -> clean; `python scripts/along_kb_sync.py --check` -> exit 0.
6. Manual (operator, optional): in a terminal `along orchestrate <slug>` on an issue whose implementer asks; the prompt appears, the answer resumes the run.

## Requirement -> Step map
| Requirement | Steps |
| --- | --- |
| REQ-1 interactive TTY prompting, `operator-cli` attribution, resume without exiting, non-TTY / `--no-interactive` unchanged | 4 |
| REQ-2 `along question list/show/answer/create` | 1 |
| REQ-3 question contract in every role brief | 2 |
| REQ-4 `--auto-approve-plan` | 3 |
| REQ-5 Telegram projection | moved to feat--agent-execution-gate-telegram (23b) |

## Definition of done
- [x] AC "interactive TTY prompts and resumes without exiting": `test_tty_prompt_answers_and_resumes`, `test_rounds_are_bounded`.
- [x] AC "`along question list/show/answer` work from CLI": Step 1 tests and `tests/test_subcommand_help.py`.
- [x] AC "role briefs explain how to write question files": Step 2 tests.
- [x] AC "`--auto-approve-plan` moves from architect to implementer": Step 3 tests.
- [x] AC "existing non-interactive and dry-run tests stay green": commands 1-3 with no existing test edited.
- [x] Lint, sanitize, kb-sync check clean (commands 4-5).

## Risks & Edge Cases
- An agent that cannot run `along` (sandboxed shell): the brief gives the file fallback; `create_question` and a
  hand-written file share the front matter, and `list_questions` reads both.
- Question ids: `create_question` keeps `.last-id` (434-457); a hand-written `q-<N>` with a used N overwrites; the
  brief says "next free N" and the CLI path avoids it.
- A role that asks and keeps editing: the orchestrator still pauses after the run (has_open_questions); edits made
  after the question stay in the working tree for the next run to see.
- Windows consoles: prompts are ASCII; `sys.stdin.readline()` returns `""` on EOF (Ctrl+Z), handled as stop.
- Gates: `along question create` writes only under `.along/.session/` (blackboard), which `session.unrecorded_files`
  already treats as recorded; no projection is touched.

## Decisions taken
- REQ-5 moves to 23b; 23a stays file-only. (operator brief 2026-12-18)
- `create` takes an optional slug (env `ALONG_ISSUE_SLUG` / bound session) although the ticket shows it positional,
  so agents need no slug lookup. (default, operator may override)
- Empty input stops the terminal loop; it does not pick the recommended option. (default, operator may override)
- The terminal loop answers questions only; a pause for plan approval prints the approve / resume hint and exits
  `EXIT_NEEDS_INPUT`, and `--auto-approve-plan` never approves a waiting issue plan. (default, operator may override)
- At most 10 answer rounds per invocation (`MAX_INTERACTIVE_ROUNDS`). (default, operator may override)
- No rule is added to `permissions.RULES` (feat--along-command-permission-allowlist) for `along question`: agents
  that ask run under Along-launched harnesses, not under the interactive allowlist. A follow-up can add
  `question create/list/show` = allow and `question answer` = ask. (default, operator may override)

## Do not
- Do not change `handoff` storage, ids or front matter keys; do not add config keys.
- Do not add Telegram, daemon or dashboard code (23b owns REQ-5).
- Do not make the orchestrator engine prompt; only `commands/orchestrator.py` reads stdin.
- Do not approve issue plans from `--auto-approve-plan`; do not edit `run_issue_plan_phase`.
- Do not edit existing tests to make them pass; new tests use temp repos from `hermetic`, never this repo's
  `.along/` or the real `~/.along`.
- Do not hand-edit projections (`ISSUES.md`); do not touch other tickets' files.
