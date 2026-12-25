# Plan: telemetry spool directory ignores itself and the commit gate refuses it

Issue: `bug--telemetry-spool-not-gitignored` (priority high).
Execution Mode: Role-Based (along-team, single-agent sequential): 6 files across the telemetry engine, `along init`, the commit-time gate, tests and docs.

## 1. Current state (checked 2026-12-25)
- `git check-ignore .along/telemetry/spool/x.wal` exits 1 in this repo: nothing ignores `.along/telemetry/`.
- `scripts/alongkit/telemetry/spool.py::Spooler.append_span` creates `.along/telemetry/spool/` with `os.makedirs` and writes `<run_id>.wal`; no ignore file.
- Existing pattern for per-machine state: the directory ignores itself, so the user's `.gitignore` is never edited. `repo.ensure_diagnostics_dir` writes `.along/diagnostics/.gitignore` (`*`); `along_init.py::scaffold_state_dir` writes the same for `diagnostics/` and `*` + `!.gitignore` for `artifacts/`; `migration.backup_root` does it for `.migration-backup/`.
- Commit-time gate `untracked_exports` (`repochecks.check_untracked_exports`, run by `gitgates` in pre-commit / `along lint` / CI) refuses tracked dashboards, `.along/diagnostics/` (regex at any depth) and `.along/artifacts/`, not `.along/telemetry/`.

## 2. Change
1. `scripts/alongkit/repo.py`: `telemetry_dir(repo_root)` and `ensure_telemetry_dir(repo_root)`, the twin of `ensure_diagnostics_dir`: creates `.along/telemetry/` with a `.gitignore` holding `*` (REQ-1).
2. `scripts/alongkit/telemetry/spool.py`: `Spooler.append_span` calls `repo.ensure_telemetry_dir` before creating `spool/`, so a repository that never ran `along init` is covered the first time a span is spooled (REQ-1).
3. `scripts/along_init.py::scaffold_state_dir`: creates `.along/telemetry/` and writes its `.gitignore` with `write_if_missing`, next to `diagnostics/` and `artifacts/`; fresh scaffolds and refreshes both get it (REQ-1).
4. This repo: add `.along/telemetry/` to the root `.gitignore` next to `.along/diagnostics/` (belt and braces for the source repo, whose spool may be written before any init refresh) (REQ-1).
5. `scripts/alongkit/repochecks.py::check_untracked_exports`: refuse any staged or tracked path under `.along/telemetry/` at any depth (same regex style as diagnostics), message: telemetry spool must not be tracked, `git rm --cached` it, the directory ignores itself. Update the module docstring line (REQ-2).

## 3. Verification
- Tests:
  - `Spooler(root, run).append_span(...)` in a temp git repo: `.along/telemetry/.gitignore` exists and `git check-ignore .along/telemetry/spool/<run>.wal` succeeds (REQ-1).
  - `along_init.scaffold_state_dir` on a fresh temp git repo: `git check-ignore .along/telemetry/spool/x.wal` succeeds (REQ-1).
  - `repochecks.check_untracked_exports([".along/telemetry/spool/r.wal", "sub/.along/telemetry/x"], ...)` returns two findings; an unrelated path returns none (REQ-2).
  - In this repo: `git check-ignore .along/telemetry/spool/x.wal` exits 0.
- `python .along/scripts/test.py -q`; failures not caused by this change are reported and filed, not fixed here.

## 4. Docs
- `docs/topic--agent-run-protocol.md` (spool section): the spool directory ignores itself and the commit gate refuses it.
- `docs/topic--declarative-gates-and-traceability.md` (`untracked_exports` row): add `.along/telemetry/`.

## 5. Close
- Commit via `along commit` on `main` (refs #telemetry-spool-not-gitignored), then `along wrap telemetry-spool-not-gitignored --summary "..." --no-decisions`; push after the user's yes.
