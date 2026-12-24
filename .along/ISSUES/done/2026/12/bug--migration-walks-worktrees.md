---
protocol: along
protocol_version: "4.9.1"
slug: migration-walks-worktrees
type: bug
status: done
completed: 2026-12-25
priority: high
created: 2026-12-25
updated: 2026-12-25
agent: claude-code
tags: []
blocked_by: []
related: []
plan_status: approved
---

# Migration walks .along/worktrees and node_modules, and crashes on a long path

Found on 2026-12-25: `along update --global` and `along migrate --apply` in the Along
repository end with exit code 1 ("Update completed with errors").

```text
-> Step 4 [v1.5 -> v2.0]: Migrating to .along/ directory & injecting protocol: along metadata...
  File "migrate_protocol.py", line 397, in _v2_0_inject_protocol_frontmatter
    content = textio.read_text(fpath)
FileNotFoundError: [Errno 2] No such file or directory:
'D:\Src\my\actdim\public\along\.along\worktrees\worktree-remove-revokes-approval\packages\
dashboard-ui\node_modules\.pnpm\@actdim+dynstruct-mui@1.12._dbfecc25c230812454a35b7fc03c90af\
node_modules\@actdim\dynstruct\docs\decisions\ADR-2026-10-11--params-initial-value-semantics.md'
```

Three faults meet here:

1. `_v2_0_inject_protocol_frontmatter` walks the whole `.along/` with `os.walk` and skips only
   the backup folder. `.along/worktrees/<slug>/` is a full checkout of another branch, with
   its `node_modules`. The step reads every `.md` there and would write `protocol: along`
   into any of them that has other front matter: files of another worktree and of
   third-party packages.
2. The path above is longer than 260 characters, so opening it fails on Windows, and the
   error is not caught (only `UnicodeDecodeError` is).
3. In this repository the whole version chain runs on every update, although the recorded
   state equals the target: `_should_run_migrations` returns true whenever `.agents/` exists,
   and here it holds one file that is not Along's (`keep: .agents (1 file(s) not owned by
   Along)`).

The same walk happens in two more places of `scripts/migrate_protocol.py`:
`_v2_0_update_agents_protocol_markers` globs `<repo>/**/AGENTS.md` (it rewrites the
`AGENTS.md` of a worktree, of a nested repository and of anything under `node_modules`),
and `step_repair_legacy_frontmatter_colons` walks the state directory the same way as
item 1. `repo.py` already lists `worktrees` among the folders that are not Along state.

Effect on `debt--installed-engine-drift`: the migration never reaches its end, so
`.along/.layout-revision` is not written here. Nothing stops because of it (a missing
revision means "work goes on"); the file appears with the first migration that completes.

Checked after the two failed runs: the backup folder of the run is empty and the worktree
`worktree-remove-revokes-approval` has no changes, so nothing was rewritten.

## Requirements
- REQ-1: Migration steps MUST NOT read or write inside `.along/worktrees/`, `node_modules`
  or any other folder that is not this context's own state.
- REQ-2: A file that cannot be opened MUST be reported as skipped and MUST NOT abort the
  migration with a traceback.
- REQ-3: A repository at the current recorded state MUST NOT re-run the whole version chain
  only because `.agents/` holds files that are not Along's.

## Acceptance Criteria
- [x] A test with a worktree folder and a `node_modules` folder under `.along/` shows that the
      migration leaves their files untouched.
- [x] `along migrate --apply` in the Along repository exits 0 and writes
      `.along/.layout-revision`.
- [x] Automated tests passing
