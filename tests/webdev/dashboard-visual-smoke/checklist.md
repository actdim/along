# Along Dashboard Visual & Interactive Verification Checklist

Natural-language verification requirements compiled via `along orchestrate pipeline pipeline.yaml` into a strictly validated `scenario.yaml`.

## Browser Verification

- [ ] C1: On desktop 1440x900 open the Dashboard at http://127.0.0.1:8765/, wait for initial requests (ignoring SSE /api/events) and all 5 navigation tabs to render without horizontal overflow, switch to "Issues & Kanban", scroll down and back to top, filter issues by "webdev", switch to "Knowledge Base", filter articles by "webdev" and scroll content, open the global Search Knowledge Base dialog and close it with Escape, and assert zero console or network errors (AC-1)
- [ ] C2: On mobile 375x812 open the Dashboard at http://127.0.0.1:8765/, wait for initial load without fixed sleeps, verify zero horizontal overflow and zero console errors, and capture a screenshot (AC-2)
