---
protocol: along
protocol_version: "4.0.0"
slug: pages-workflow-uv-dependencies
type: bug
status: done
completed: 2026-09-23
priority: high
created: 2026-09-23
updated: 2026-09-23
agent: antigravity
tags: []
blocked_by: []
related: []
milestone: v1.3.0-knowledge-base-and-graph
---

# Fix GitHub Pages workflow dependencies and uv runner setup

The GitHub Pages workflow ran the dashboard export with plain `python`, so the runner lacked the engine dependencies. Fixed in 2d0e748c: the workflow installs uv and runs the export through `uv run`.

## Acceptance Criteria
- [x] Pages workflow installs uv (evidence: .github/workflows/pages.yml lines 36-37 `astral-sh/setup-uv@v5`, added in 2d0e748c)
- [x] Dashboard export step runs through `uv run` instead of bare `python` (evidence: commit 2d0e748c, .github/workflows/pages.yml)
