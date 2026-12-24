---
protocol: along
protocol_version: "4.9.1"
slug: docker-test-endpoint-list-shape
type: bug
status: done
completed: 2026-12-24
priority: medium
created: 2026-12-24
updated: 2026-12-24
agent: claude-code
tags: [docker, tests]
blocked_by: []
related: [bug--dockerfile-version-check-fails]
plan_status: approved
---

# Container test expects along inference show --json endpoints as a map, the CLI prints a list

The opt-in container suite (`ALONG_DOCKER_TESTS=1`, `tests/test_docker_image_integration.py`) fails one test on a stock image:

```text
FAIL: test_config_mount_and_env_file_config_show (TestDockerImageRuntimes)
  File "tests/test_docker_image_integration.py", line 633
    self.assertIn("host-local", endpoints)
AssertionError: 'host-local' not found in [{'name': 'cloud-test', ...}, ..., {'name': 'host-local', 'base_url': 'http://10.20.30.40:9999', ...}]
```

The test reads `payload["endpoints"]` as a mapping keyed by endpoint name and then indexes `endpoints["host-local"]`. `along inference show --json` (`scripts/alongkit/commands/inference.py:191`) prints `endpoints` as a list of objects with a `name` field. The endpoint the test looks for is present, with the expected `base_url`; only the shape the test assumes is wrong.

The suite is opt-in and skips by default, so the mismatch went unnoticed. Until `bug--dockerfile-version-check-fails` the image did not build at all, so this test could not run. Found on 2026-12-24 while verifying that bug: the other 14 container tests pass, and 5 live-inference tests skip as designed.

Open question for the plan: fix the test (look endpoints up by `name`) or decide that the JSON contract should be a map. Other consumers of `inference show --json` decide which.

## Requirements
- REQ-1: `test_config_mount_and_env_file_config_show` MUST find the `host-local` endpoint and check its `base_url` with the shape `along inference show --json` actually prints.

## Acceptance Criteria
- [x] `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py` passes locally (live-inference class still skipped)
- [x] Automated tests passing

## Outcome (2026-12-24)
- The test now indexes the `endpoints` list by `name`; the CLI keeps the list shape that `tests/test_inference_cli.py` asserts.
- Container suite: 20 run, 15 passed, 5 live-inference skipped. Full suite: 2927 passed, 24 skipped.
