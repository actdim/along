---
protocol: along
protocol_version: "4.9.1"
slug: update-global-version-mismatch
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [update, versioning]
blocked_by: []
related: []
---

# along update --global compares the protocol version with the package tag

## Problem
In a consumer repository `along update --global` always finds an update. Right after a fresh install of 5.0.0 it prints `Remote version (v5.0.0) is newer than global (v4.9.1)` and goes on to reinstall. Checked with `--dry-run`.

Cause: `detect_remote_version` (`scripts/along_update.py:135`) returns the newest git tag, the toolchain version, while the global version is the protocol version. Line 588 compares the two. `--check-only` prints the same mixed numbers.

## Requirements
- REQ-1: `along update --global` MUST compare the installed toolchain version with the remote toolchain version.
- REQ-2: `along update --check-only` MUST label toolchain and protocol versions separately.

## Acceptance Criteria
- [ ] With the newest release installed, `along update --global --dry-run` reports that the installation is up to date (test).
- [ ] An older installed toolchain version is still updated (test).
- [ ] Automated tests passing
