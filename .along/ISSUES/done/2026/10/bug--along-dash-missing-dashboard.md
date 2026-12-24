---
protocol: along
protocol_version: "4.4.12"
slug: along-dash-missing-dashboard
type: bug
status: done
completed: 2026-10-14
priority: high
created: 2026-10-14
updated: 2026-10-14
agent: antigravity
tags: [dashboard, install, cli]
blocked_by: []
related: []
---

# along dash fails with ModuleNotFoundError dashboard

`along dash` failed with `ModuleNotFoundError: No module named 'dashboard'` from a global install, because the installers never copied the `dashboard/` package into `~/.along/bin` and `scripts/along_dash.py` looked for it only next to the repo root. Fixed in a85b4e9f: the installers ship `dashboard/` and `along_dash.py` resolves it as a sibling or parent directory.

## Acceptance Criteria
- [x] `scripts/along_dash.py` finds the `dashboard` package next to the script (global install) or one level up (source repo) (evidence: scripts/along_dash.py lines 44-57, commit a85b4e9f)
- [x] Installers copy `dashboard/` into `~/.along/bin/dashboard` (evidence: install.ps1 lines 359-362, install.sh lines 292-293, scripts/alongkit/install.py lines 491-494)
