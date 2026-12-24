---
protocol: along
slug: self-diagnostics-and-feedback-subsystem
type: feat
status: done
completed: 2026-08-31
priority: high
created: 2026-08-31
updated: 2026-08-31
agent: antigravity
tags: [diagnostics, feedback, telemetry, skills]
milestone: v2.1.0-along
blocked_by: []
related: []
---

# Self-Diagnostics and Multi-Transport Feedback Engine

A global self-diagnostics store in `~/.along/diagnostics/` with secret/PII redaction, plus the `/along-feedback` skill and `scripts/along_feedback.py`, which sends incident reports over Telegram, Webhook or local File transports. Added in 39fe3c94.

## Acceptance Criteria
- [x] Incidents are recorded and listed with secrets and paths redacted (evidence: scripts/alongkit/diagnostics.py; tests/test_feedback.py::test_01_sanitizer_redacts_secrets_and_paths, ::test_02_record_and_list_incidents)
- [x] Feedback is sent over Telegram, Webhook and File transports (evidence: scripts/along_feedback.py TelegramTransport; tests/test_feedback.py::test_03_file_transport_export, ::test_04_telegram_transport_mock, ::test_05_webhook_transport_mock)
- [x] `/along-feedback` skill ships (evidence: skills/along-feedback/SKILL.md, added in 39fe3c94)
- [x] Automated tests passing (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
