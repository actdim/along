---
protocol: along
protocol_version: "4.9.1"
slug: dashboard-search-modal-input
type: bug
status: done
completed: 2026-12-08
priority: medium
created: 2026-12-06
updated: 2026-12-08
agent: antigravity
tags: [dashboard, ui, bug, webdev-found]
blocked_by: []
related: [feat--webdev-dashboard-visual-testing]
plan_status: approved
---

# SearchModal input and results do not re-render inside useDialog content callback

## Problem

Discovered by real Chrome for Testing visual verification (`tests/fixtures/webdev/webdev-dashboard-test.yaml`): when opening `SearchModal` (`packages/dashboard-ui/src/components/SearchModal.tsx`) via the header `Search KB...` button and typing into `input[placeholder="Search across Knowledge Base, Issues, ADR decisions..."]`, the dialog body remains frozen on `Type to start searching knowledge base topics, issues, decisions, and sessions.` and controlled input `value={m.query}` does not update visually.

Root cause: `SearchModal` passes `content: () => (...)` directly into `useDialog(...)` (`@actdim/dynstruct-mui/Dialog`). Mutations to `m.query` and `m.results` occur on `SearchModal`'s model rather than `Dialog`'s reactive props (`open`), so `Dialog` does not re-render `content` while `m.isOpen` remains `true`.

## Requirements
- REQ-1: `SearchModal` MUST wrap or bind its dialog body as a reactive Dynstruct child component so changes to `m.query`, `m.activeTypeFilter`, `m.loading`, and `m.results` re-render immediately inside the open dialog, and rebuild `dashboard/ui/dist`.

## Acceptance Criteria
- [x] Typing a search query in `SearchModal` updates the input value and renders matching KB/Issue/ADR results in real browser verification.
- [x] Dashboard UI bundle (`pnpm run build`) and automated tests pass.
