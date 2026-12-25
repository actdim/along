# Plan: release 5.0.0 cut

Status: ready for the cut once the gates in section 4 hold. No commit, tag, push or PyPI upload until the operator approves each.
Issue: `task--release-v5-0-cut` (milestone v5.0.0, priority high).

## 1. Current state (2026-12-25, measured)
- Version: `scripts/alongkit/version.py` `CURRENT_VERSION = "4.9.5"`, protocol `4.9.1`. Last tag: `v4.9.5`. 368 commits since the tag.
- Milestone `v5.0.0-agent-run-protocol-and-observability` (`along milestone show`): 37 target issues, 36 done, progress 97%. The only open item is this issue. The scope split from the 2026-12-19 draft is done: the items that were open then are closed or no longer in `target_issues`.
- `along doctor`: 0 errors, 27 warnings (mostly historical release-commit notices; none block the cut).
- `along history changelog --check`: stale. `CHANGELOG.md` has an `## Unreleased` block and no 5.0.0 section yet.
- PyPI: only `actdim-along 4.9.0` is published; 4.9.1 to 4.9.5 were never uploaded. No CI workflow publishes to PyPI (`.github/workflows/` has `pages.yml` and `tests.yml` only), so the upload is a manual operator step.
- Working tree is not clean: in-flight work of `bug--hook-otel-export-noop` (milestone v5.1.0, in-progress): `scripts/along_hook.py`, `scripts/alongkit/session.py`, `scripts/alongkit/telemetry/conventions.py`, `tests/test_hook_ledger_tool_events.py`, its issue files and `.along/ISSUES.md`.
- Full test run: not measured today.

## 2. Verdict
GO after the gates. No scope work is left in the milestone; what remains is release mechanics.

## 3. Steps
1. Clean tree: the owner of `bug--hook-otel-export-noop` commits it under its own issue or stashes it. The cut commit must not carry unrelated files. Since that issue targets v5.1.0, the operator decides whether it lands before the cut (it then ships in 5.0.0) or after.
2. Full test run: `python .along/scripts/test.py`. Any failure caused by code outside this issue is filed as its own issue and fixed there; tests are not edited to pass.
3. `along doctor`: confirm 0 errors.
4. Refresh the CHANGELOG journal: `along history changelog`, then `along history changelog --check` passes.
5. `along milestone sync v5.0.0-agent-run-protocol-and-observability`.
6. `/along-version-bump` to 5.0.0: `along version-bump 5.0.0` (or `major`) first without `-c` to review the mutation, then `along version-bump 5.0.0 -c` after the operator's explicit yes. Pre-mutation gates run; it rewrites `scripts/alongkit/version.py` and `package.json`, writes the 5.0.0 CHANGELOG section, and with `-c` creates the release commit and the annotated tag `v5.0.0`. Do not use `-p`: the push is step 10. Decide in the same step whether the protocol version also moves (`--protocol <type|X.Y.Z>`; it is decoupled from the toolchain version).
7. Post-bump checks: tests green, `along doctor` 0 errors.
8. Close this issue: `along wrap release-v5-0-cut --summary "..." --no-decisions`, then `along milestone sync` shows the milestone completed.
9. Build and check the distribution from the tagged commit:
   - `uv build` (hatchling; version comes from `scripts/alongkit/version.py`).
   - `uvx twine check dist/*`; `dist/` holds exactly `actdim_along-5.0.0-py3-none-any.whl` and `actdim-along-5.0.0.tar.gz`.
   - Optional dry run: `uv publish --publish-url https://test.pypi.org/legacy/`.
10. Operator actions, each after an explicit yes:
    - `git push origin main` and `git push origin v5.0.0`.
    - `uv publish` with the operator's PyPI token (`UV_PUBLISH_TOKEN` or `--token`), entered by the operator.
    - Smoke check: `uvx --from actdim-along==5.0.0 along --version` reports 5.0.0.
    - GitHub release notes from the CHANGELOG 5.0.0 section.

## 4. Gates (all must hold at the cut commit)
- Working tree clean apart from the release commit's own files.
- Test suite green: `python .along/scripts/test.py`.
- `along doctor`: 0 errors.
- `along history changelog --check`: not stale.
- `along sanitize` clean on changed files.
- Milestone `target_issues` matches reality (`along milestone sync`).

## 5. Not in this plan
Feature work of any kind; the in-flight v5.1.0 issues; adding a CI publish workflow (worth a separate issue if PyPI uploads should be automated). Commits, pushes, tags and the PyPI upload are operator actions.
