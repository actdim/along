---
protocol: along
protocol_version: "4.9.1"
slug: webdev-windows-fixes
type: bug
status: done
completed: 2026-12-04
priority: high
created: 2026-12-04
updated: 2026-12-04
agent: antigravity
tags: [webdev, windows, bugfix]
blocked_by: []
related: []
plan_status: approved
---

# Fix along webdev Windows bugs and add dashboard browser test example

Multiple defects prevent `along webdev` from working end-to-end on Windows (and cross-platform):

1. `along webdev shot` / `run` / `session` fail with "Playwright is not installed in the active environment. Run via 'along webdev' to auto-bootstrap runtime dependencies" even though `bootstrap.ensure_runtime()` exists and CfT is cached. Additionally `shot` omits `defaults.origins` (causing origin guard to abort navigation) and fails to write the requested `--out` screenshot path, while `nl --run` constructs an incomplete `argparse.Namespace`.
2. `session start/step/save` swallows browser startup failure (`self.page = None`), accepts malformed step payloads (`goto:http://...`, `screenshot:test.png`) returning `ok: true` without executing anything, and saves unrunnable YAML steps.
3. `checklist compile` emits empty `steps: []` for actionable checklist items and ignores project origins configured in `.along/webdev.yaml`.
4. `nl --dry-run` drops viewport hints (`at 375x812`), layout checks (`check layout`), and trailing `and screenshot` directives.
5. `.along/.session/webdev` created by `alongkit.webdev.services` is not in `session.RESERVED_SESSION_DIRS`, causing `along doctor` to report an orphan blackboard.
6. Provide a working example browser test for the Along dashboard (`along dash --web`) that stores per-session screenshots in a gitignored `testing/` directory at the repository root.

## Requirements
- REQ-1: `scripts/along_webdev.py` MUST auto-bootstrap the isolated `webdev` runtime venv (with `playwright`) via `bootstrap.ensure_runtime()` before running Playwright-dependent commands (`run`, `shot`, `session start/_worker`, `nl --run`, `mcp`) when not in hermetic mode.
- REQ-2: `along webdev shot` MUST allow the target URL origin and save the screenshot to the exact `--out` path; `along webdev nl --run` MUST pass all required runner arguments.
- REQ-3: `along webdev session` MUST fail fast when browser launch fails (non-hermetic), reject invalid/unknown step payloads with `ok: false` and non-zero exit code, implement `wait_for` and `viewport` steps, and save canonical runnable YAML scenarios with project origins.
- REQ-4: `along webdev checklist compile` MUST load project origins/defaults from `.along/webdev.yaml` and compile actionable checklist items into runnable steps while preserving `steps: []` (`NOT RUN: not-compiled`) for non-actionable prose items.
- REQ-5: `along webdev nl` MUST parse viewport specifications (`at WxH`), conjunction-separated directives (`, check ... and screenshot`), layout checks (`check layout`), and `screenshot` steps.
- REQ-6: `alongkit.session.RESERVED_SESSION_DIRS` MUST include `"webdev"` so `along doctor` does not report `.along/.session/webdev` as an orphan blackboard.
- REQ-7: Root `.gitignore` MUST ignore `testing/`, and a working Along dashboard browser test example MUST run end-to-end via `along webdev` saving per-session screenshots into `testing/<session-id>/`.

## Acceptance Criteria
- [x] `along webdev run`, `shot`, `session`, and `nl --run` auto-bootstrap Playwright into `~/.along/runtimes/webdev-venv` and execute against cached CfT on Windows.
- [x] `along webdev session step` rejects malformed step strings (`goto:http://...`, `screenshot:test.png`) with `ok: false` and non-zero exit; valid steps execute in the browser and `session save` produces a runnable scenario.
- [x] `along webdev checklist compile` uses `.along/webdev.yaml` origins and emits runnable steps for actionable items.
- [x] `along webdev nl --url http://localhost:35173 --dry-run "Open /inbox at 375x812, check layout and screenshot"` emits `mobile-375x812` viewport, `goto`, layout check, and `screenshot` steps.
- [x] `along doctor` reports no `webdev` orphan blackboard when `.along/.session/webdev` exists.
- [x] `testing/` is ignored by Git and a real dashboard browser test run saves session screenshots into `testing/<session-id>/`.
- [x] Automated test suite (`python .along/scripts/test.py`) passes cleanly.
