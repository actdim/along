---
protocol: along
protocol_version: "4.9.1"
slug: require-python-311
type: task
status: done
completed: 2026-12-22
priority: medium
created: 2026-12-15
updated: 2026-12-22
agent: antigravity
tags: [python, tooling, ci]
blocked_by: []
related: [feat--multi-root-workspace-and-containment]
milestone: v5.0.0-agent-run-protocol-and-observability
plan_status: approved
---

# Require Python 3.11+ and drop Python 3.10 support

## Problem

Python 3.10 reached End-Of-Life in October 2026, yet Along still declares `requires-python = ">=3.10"` and tests Python 3.10 in CI. Keeping 3.10 compatibility blocks direct use of Python 3.11 stdlib features (such as `tomllib` for parsing `.codex/config.toml` in `feat--multi-root-workspace-and-containment`, `datetime.UTC`, and `StrEnum`) and forces unnecessary fallback parsers or extra CI matrix legs.

## Requirements

- REQ-1: `pyproject.toml` and `scripts/along_dash.py` PEP 723 metadata MUST declare `requires-python = ">=3.11"`.
- REQ-2: `.github/workflows/tests.yml` MUST drop `'3.10'` from the Python test matrix (testing 3.11+).
- REQ-3: `scripts/alongkit/commands/doctor.py` (and any runtime floor helper/test) MUST enforce and report Python 3.11 as the minimum supported version.
- REQ-4: `README.md` and affected `docs/topic--*.md` files (`topic--cli-reference.md`, `topic--runtime-hooks-and-gates.md`, `topic--setup-and-workflow.md`, `topic--system-comparisons.md`, `topic--troubleshooting.md`) MUST reflect Python 3.11+ as the minimum supported version.

## Acceptance Criteria

- [x] `pyproject.toml`, `scripts/along_dash.py`, and `.github/workflows/tests.yml` updated to Python 3.11+. Evidence: also `.along/scripts/dev.py` PEP 723 header, both `schema.jsonld`, `uv.lock` (`uv lock`: only `requires-python`, `exceptiongroup`/`tomli` and cp310 wheels removed, no version moves); `containment.py` imports `tomllib` directly.
- [x] `along doctor` reports Python 3.11 as the minimum supported version and its tests pass. Evidence: `python scripts/along_exec.py doctor` prints "Python 3.12.16 is supported (>= 3.11)"; `runtime.python_supported` floor (3, 11); `tests/test_runtime_detection.py::test_python_floor` asserts 3.10 unsupported.
- [x] `README.md` and `docs/topic--*.md` updated cleanly (`along kb-sync` and `along sanitize` pass). Evidence: README badge text and the five topic articles; `along kb sync` (852 links OK, `llms-full.txt` regenerated); `along sanitize`: no banned characters. CHANGELOG Breaking entry under Unreleased.
- [x] Full automated test suite passes (`python .along/scripts/test.py -q`). Evidence: 2853 passed, 24 skipped.
