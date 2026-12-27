---
protocol: along
protocol_version: "4.9.1"
slug: dashboard-tests-call-telegram
type: bug
status: open
priority: medium
created: 2026-12-27
updated: 2026-12-27
agent: unknown
tags: [tests, hermetic, telegram]
blocked_by: []
related: []
---

# Dashboard API tests send real requests to api.telegram.org

## Problem
`tests/test_dashboard_runs_api.py` opens connections to `api.telegram.org`. `_login_via_challenge` calls `daemon.process_update` (line 246), which reaches `_send_telegram` (`scripts/alongkit/daemon.py:1172`) and `urllib.request.urlopen` in `scripts/alongkit/telegram.py`. The calls were seen in the log of a network proxy during a full run.

The tests pass whether the host answers or not, because `_send_telegram` logs the failure and goes on. The suite is meant to be hermetic, and a slow network makes these tests wait.

## Requirements
- REQ-1: `tests/test_dashboard_runs_api.py` MUST replace the Telegram client's network call with a stub.
- REQ-2: The test run MUST fail when a test opens a connection to a non-loopback address.

## Acceptance Criteria
- [ ] A full run opens no connection outside loopback.
- [ ] A test proves that the guard fails a test that tries to.
- [ ] Automated tests passing
