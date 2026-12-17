---
protocol: along
protocol_version: "4.9.1"
slug: external-runtime-inspection-gaps
type: debt
status: open
priority: medium
created: 2026-12-17
updated: 2026-12-17
agent: antigravity
tags: [hooks, containment, doctor, security, runtimes]
milestone: v5.0.0-agent-run-protocol-and-observability
blocked_by: []
related: [bug--codex-hooks-not-enforced, spike--acp-runtime-hook-parity, bug--codex-acp-headless-gaps, bug--linux-container-acp-hook-gaps]
---

# Prevent agent reads of external package caches and runtime shims

## Problem

During `bug--codex-hooks-not-enforced` (`d-9afb28`) and `spike--acp-runtime-hook-parity` (`d-adb027`), agents attempted to inspect third-party runtime files outside the repository:
1. `read_file` on `~/AppData/Local/npm-cache/_npx/.../node_modules/@agentclientprotocol/codex-acp/dist/index.js` (`d-9afb28`), trying to reverse-engineer why `codex-acp` skipped `~/.codex/hooks.json` (`source === "sessionFlags"` filter).
2. `read_file` on `D:\Tools\pnpm\bin\opencode.ps1` (`d-adb027`), trying to inspect the installed Windows package name/version instead of querying `opencode --version` or package manager metadata.

Three gaps cause this pattern:
1. **Diagnostic blind spot**: `along doctor` and runtime docs do not surface installed runtime versions/package variants (e.g. `@opencode/cli` vs deprecated `opencode-ai`, `codex-acp` version/trust constraints) inside the workspace, tempting debugging agents to read external package directories.
2. **Asymmetric shell containment**: `[workspace_containment]` blocks `PATH_READ_TOOLS` (`read_file`, `view_file`) on external caches, but read-only `run_command` commands (`rg`, `Select-String`, `cat` against `~/.npm-cache/` or global `pnpm` paths) can still read those external files when `read_file` is denied.
3. **Misleading denial hint**: `[workspace_containment]` currently tells agents to add `read_roots` even for external package-manager caches and compiled JS bundles, rather than redirecting agents to safe CLI metadata queries (`--version`, `npm view`, `pnpm list`) or documentation.

## Requirements
- REQ-1: `along doctor` (or `along inference` / runtime preflight diagnostics) MUST inspect and report installed runtime CLI versions and package compatibility hints (`claude`, `codex`, `codex-acp` if cached, `opencode` package variant `@opencode/cli` vs `opencode-ai`, `pi`) without requiring agents to read external shims or `node_modules` bundles.
- REQ-2: `[workspace_containment]` MUST classify external package-manager caches (`npm-cache`, `_npx`, `pnpm/store`, `pnpm/bin`, `.codex/packages`) and reject reading them via both `PATH_READ_TOOLS` and read-only `run_command` paths, with a denial message directing agents to CLI `--version`/`--help`/registry queries instead of `read_roots`.
- REQ-3: Hermetic tests in `tests/test_workspace_containment.py` and doctor tests MUST cover external package-cache read denials across both file-read and shell tools plus runtime version reporting.

## Acceptance Criteria
- [ ] `along doctor` prints runtime package/version compatibility hints cleanly in JSON and text modes.
- [ ] `workspace_containment` blocks external package-cache/shim reads cleanly for both `read_file` and `run_command` (`rg`/`cat`/`Get-Content`) with clear CLI-query hints.
- [ ] Automated tests pass (`python .along/scripts/test.py -q`).
