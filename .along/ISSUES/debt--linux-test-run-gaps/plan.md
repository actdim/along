# Plan: the suite does not depend on the host, and runs on Linux locally

Issue: `debt--linux-test-run-gaps`.
Execution Mode: Direct (the test harness and one helper script; no engine behaviour changes).

## 1. Findings
- `testenv.start_run` is the one setup both runners go through (`.along/scripts/test.py` and
  `tests/conftest.py`). It redirects `ALONG_HOME` and temp, and nothing else.
- Host variables that select an engine reach the tests: `ALONG_ENGINE_DIR`,
  `ALONG_HOOK_SCRIPT`, `ALONG_CONTAINER` (all three are set by `docker/Dockerfile`).
- `along doctor` runs `uvx code-review-graph==<pin> --help` on the host
  (`scripts/along_graph_check.py`). Tests that assert doctor's exit code therefore need `uvx`
  on PATH, the network on first use, and an answer within 7 seconds.
- The image has no `pytest`; CI gets its test dependencies through
  `uv run --no-project --with ...` (`.github/workflows/tests.yml`).

## 2. Steps
1. `scripts/alongkit/testenv.py`: `start_run` removes the host's engine-selecting variables
   (`HOST_ENGINE_ENV_VARS`) and puts a folder of stand-ins first on `PATH` (`HOST_STUBS`:
   `uvx`, as a shell script and a `.cmd`, answering every call with exit code 0 and no
   output). A test that needs a missing or failing `uvx` keeps patching it as today.
2. Tests (`tests/test_testenv.py` or the existing testenv test file): the variables are gone
   after `start_run`; `shutil.which("uvx")` resolves into the run root and the stand-in runs;
   `along doctor` in a fresh fixture exits 0 with the real `uvx` unreachable.
3. `docker/run-tests.sh`: run inside any Linux container with Python 3.11+, git and network
   access to PyPI. It copies the mounted checkout to a scratch folder (without `.git`,
   `node_modules`, virtual environments, worktrees), makes a throwaway git repository there,
   installs the test dependencies of CI into a virtual environment and runs
   `.along/scripts/test.py` with the arguments it was given.
4. Run it: the full suite on Linux in a container, and the full suite on Windows.
   Failures that are Linux-specific and not caused by this issue are reported and filed, not
   fixed here.
5. Docs: `docs/topic--setup-and-workflow.md` (testing section): the Linux command and what
   the harness isolates; `CHANGELOG.md`.
6. Verify (`along lint`, `along sanitize`), commit via `/along-commit`, refresh the installed
   engine (`scripts/alongkit/testenv.py` is an engine file), wrap.

## 3. Requirements coverage
- REQ-1: step 1, test of step 2.
- REQ-2: step 1, test of step 2, step 4 without `uvx` in the container.
- REQ-3: steps 3, 4, 5.

## 4. Not in this plan
- Whether a missing `uvx` should be a doctor failure at all.
- Adding `pytest` to the `along-autonomous` image.
