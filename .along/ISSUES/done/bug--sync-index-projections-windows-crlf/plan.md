# Plan: Fix CRLF corruption in sync_index_projections on Windows

Execution Mode: Direct

## Scope
Fix Windows CRLF corruption in Git index projection synchronization (`scripts/alongkit/proc.py` and `scripts/alongkit/gitgates.py`), add regression tests (`tests/test_git_gate_enforcement.py`), and resynchronize `.along/ISSUES.md` to LF matching `.gitattributes`.

## Changes
1. **`scripts/alongkit/proc.py`**:
   - Extend `run_capture(...)` with `stdin_bytes: Optional[bytes] = None`.
   - Reject passing both `stdin_text` and `stdin_bytes` (`ValueError`).
   - When `stdin_bytes is not None`, spawn `subprocess.Popen(..., text=False)` and pipe `stdin_bytes` verbatim (bypassing Windows `os.linesep` translation), decoding captured `stdout`/`stderr` bytes as UTF-8 (`errors="replace"`) with universal-newline normalization (`\r\n -> \n`, `\r -> \n`) to preserve identical `Result` semantics.
2. **`scripts/alongkit/gitgates.py`**:
   - In `sync_index_projections`, inspect `git ls-files --eol` once for tracked `.along/` projection files so any pre-existing `i/crlf` blob on an LF-policy path (`textio.newline_for_path(rel_proj) == "\n"`) triggers re-staging even if normalized text matches.
   - Pass `["git", "hash-object", "-w", "--path", rel_proj, "--stdin"]` with `stdin_bytes=lf_text.encode("utf-8")` instead of `stdin_text=lf_text`, guaranteeing LF object storage on Windows and `.gitattributes` filter compliance.
3. **`tests/test_git_gate_enforcement.py`**:
   - Add regression tests proving `proc.run_capture(..., stdin_bytes=...)` preserves raw LF bytes on stdin and `gitgates.sync_index_projections()` stores pure-LF (`i/lf`) blobs in the index and repairs an existing `i/crlf` index projection.
4. **Repository state sync**:
   - Run `along issue sync` to rewrite working-copy `.along/ISSUES.md` with LF and verify via `git ls-files --eol`.

## Verification Plan
- `python .along/scripts/test.py tests/test_git_gate_enforcement.py tests/test_alongkit.py -q`
- `python scripts/along_exec.py sanitize`
- `python .along/scripts/test.py -q` (confirm `TestTextIO.test_tracked_files_match_gitattributes_newline_policy` passes on clean working-copy/index `.along/ISSUES.md`)
