# Plan: along kb --help prints kb group usage

Issue: `bug--kb-help-runs-search`. Milestone: v5.1.0-language-ecosystem-expansion.
Execution Mode: Direct (one router branch, one test entry).

## 1. Facts (2026-12-23)
`scripts/along_exec.py` (the `if cmd == "kb":` branch): `sub = extra_args[0]`; `sync` -> `along_kb_sync.py`, else `along_kb_search.py` with `extra_args[1:]`. For `along kb --help` the `--help` is the dropped `sub`, so an empty search runs. `along kb sync --help` and `along kb search --help` already reach the engines' own help.

## 2. Steps
1. In the `kb` branch, before mapping: if `sub` is in `HELP_FLAGS`, print a short usage for the group (`along kb sync [...]`, `along kb search <query> [...]`, pointing at `along kb <sub> --help`) to stdout and `sys.exit(0)`.
2. `tests/test_skill_commands.py`: drop `kb` from `KNOWN_HELP_BUGS` (the dict stays, empty).
3. Unit test: `along_exec.py kb --help` exits 0, prints `usage`, and does not print the search banner.

## 3. Verification
`tests/test_skill_commands.py` and the new test green; full suite green.

## 4. Risks
- None beyond the branch; `along kb` with no args keeps defaulting to `sync`.
