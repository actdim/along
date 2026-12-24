---
protocol: along
protocol_version: "4.9.1"
slug: sync-index-projections-windows-crlf
type: bug
status: done
completed: 2026-12-09
priority: high
created: 2026-12-09
updated: 2026-12-09
agent: antigravity
tags: [git, windows, eol, projections]
blocked_by: []
related: []
plan_status: approved
---

# Fix CRLF corruption in sync_index_projections on Windows

Describe the bug: On Windows, `along commit` invokes `alongkit.gitgates.sync_index_projections()`, which hashes compiled `.along/` projection files (such as `.along/ISSUES.md`) via `proc.run_capture(["git", "hash-object", "-w", "--stdin"], stdin_text=lf_text)`. Because `proc.run_capture()` opens `subprocess.Popen(..., text=True)`, Windows Python translates every `\n` in `stdin` to `\r\n` (`os.linesep`) before piping bytes to `git hash-object`. This commits CRLF blobs into the Git index (`i/crlf`) despite `.gitattributes` declaring `eol=lf`, causing `w/crlf` working-copy mismatches and failing `tests/test_alongkit.py::TestTextIO::test_tracked_files_match_gitattributes_newline_policy` on `.along/ISSUES.md`.

## Requirements
- REQ-1: `alongkit.proc.run_capture` MUST support `stdin_bytes: Optional[bytes] = None` (piped verbatim without Windows `\n` to `\r\n` text-mode translation) while decoding captured `stdout`/`stderr` consistently as UTF-8 strings.
- REQ-2: `alongkit.gitgates.sync_index_projections` MUST pass exact UTF-8 LF bytes via `stdin_bytes` with `--path <rel_proj>` to `git hash-object -w --stdin`, so `.along/` projection blobs staged in the Git index always honor `.gitattributes` `eol=lf` on Windows.
- REQ-3: `alongkit.gitgates.sync_index_projections` MUST detect and repair existing `i/crlf` index projection blobs when `.gitattributes` (via `textio.newline_for_path`) expects LF, even when normalized text matches.
- REQ-4: Tracked `.along/ISSUES.md` in the repository MUST be resynchronized with LF line endings and verified clean against `TestTextIO.test_tracked_files_match_gitattributes_newline_policy` and new regression tests in `tests/test_git_gate_enforcement.py`.

## Acceptance Criteria
- [x] `proc.run_capture` accepts `stdin_bytes` and transmits LF bytes unaltered on Windows.
- [x] `gitgates.sync_index_projections` stages pure-LF (`i/lf`) blobs in temporary Windows/Unix git repo tests, including healing pre-existing `i/crlf` projection entries.
- [x] `.along/ISSUES.md` has LF line endings (`i/lf`, `w/lf`) and `python .along/scripts/test.py -q` passes with zero CRLF failures in `test_tracked_files_match_gitattributes_newline_policy`.
