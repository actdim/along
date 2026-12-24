# Plan: container test reads inference endpoints as a list

Issue: `bug--docker-test-endpoint-list-shape`.
Execution Mode: Direct (one test file, no engine change).

## 1. Facts (2026-12-24)
- `along inference show --json` prints `{"default", "source", "endpoints": [ {name, base_url, ...}, ... ]}` (`scripts/alongkit/commands/inference.py:186-194`).
- The list shape is the tested contract: `tests/test_inference_cli.py:89` (`empty_data["endpoints"] == []`) and `:112` (`payload["endpoints"][0]`).
- `tests/test_docker_image_integration.py:632-634` (`test_config_mount_and_env_file_config_show`) treats `endpoints` as a map keyed by name; that is the only consumer with this assumption. The other container call (`test_endpoint_is_docker_local`, line 296) reads only `default`.

## 2. Steps
1. In `test_config_mount_and_env_file_config_show`, index the list by `name` (`{ep["name"]: ep for ep in payload.get("endpoints") or []}`) and keep both assertions (`host-local` present, its `base_url` is `http://10.20.30.40:9999`).
2. No CLI change: the list stays the JSON contract.

## 3. Verification
- `ALONG_DOCKER_TESTS=1 python .along/scripts/test.py tests/test_docker_image_integration.py`: all non-live tests pass, the live-inference class stays skipped.
- Full suite `python .along/scripts/test.py` green.

## 4. Risks
- None beyond the test; the docker suite is opt-in and skips in the default run.
