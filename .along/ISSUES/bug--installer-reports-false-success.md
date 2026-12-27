---
protocol: along
protocol_version: "4.9.1"
slug: installer-reports-false-success
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [installer, linux]
blocked_by: []
related: []
---

# Installer reports Done with exit 0 when hooks and manifest failed

## Problem
On a machine without `uv` and without `ruamel.yaml`, `install.sh` prints the missing-package error for the MCP cleanup, the hook registration and the manifest, then ends with `Done.` and exit code 0.

Result: skills and engine files are in place, no runtime hook is registered, and there is no `install-manifest.json`, so `--uninstall` has no record to work from. Only the text in the middle of the output shows it.

Cause: these steps end in `|| true` in `install.sh`.

## Requirements
- REQ-1: `install.sh` MUST exit with a non-zero code when hook registration or the manifest write failed.
- REQ-2: `install.sh` MUST list the failed steps and the command that repairs them as its last output.

## Acceptance Criteria
- [ ] Install under a `PATH` without `uv` and an interpreter without `ruamel.yaml` exits non-zero and names the failed steps (test).
- [ ] A complete install still exits 0 (test).
- [ ] Automated tests passing
