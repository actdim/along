# Living Plan: bug--windows-dsh-cmd-case-test

Issue: [bug--windows-dsh-cmd-case-test](../bug--windows-dsh-cmd-case-test.md)
Execution Mode: Direct
Verify Policy: targeted tests (tests/test_runtime_adapters.py), full repo test suite, sanitize, gates check

## Goals & Requirement Mapping
- **REQ-1**: Normalize extension casing in `TestDeepSeekEnvironmentAndBinaryFallback.test_deepseek_binary_resolution` (`tests/test_runtime_adapters.py`) and isolate `PATH` cleanly so Windows `.CMD`/`.EXE` extensions from `PATHEXT` resolve deterministically with or without `dsh` installed on the host.

## Steps
1. Update `TestDeepSeekEnvironmentAndBinaryFallback.test_deepseek_binary_resolution` in `tests/test_runtime_adapters.py`
   - Normalize `resolved.lower()` (or `os.path.basename(resolved).lower()`) when asserting `dsh` / `dsh.cmd` binary resolution.
   - Add deterministic subtests isolating `PATH` and `LOCALAPPDATA` (with `shutil.which` returning uppercase `dsh.CMD` vs absent `dsh`) so coverage does not depend on host tool installation.
2. Verify targeted and full test runs
   - Run `python .along/scripts/test.py tests/test_runtime_adapters.py -q`.
   - Check off Acceptance Criteria in `.along/ISSUES/bug--windows-dsh-cmd-case-test.md` and verify via `along sanitize` and `along gates check`.
   - Wrap and commit via `along wrap windows-dsh-cmd-case-test` and `along commit`.
