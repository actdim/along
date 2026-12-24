# Plan: explicit encoding on every capturing subprocess call

Issue: `bug--subprocess-text-without-encoding-regression`. Milestone: v5.0.0.
Execution Mode: Direct (mechanical change in 8 files plus one guard test).

## 1. Facts (checked 2026-12-22)
`grep text=True scripts/` gives 19 hits. Three are already correct and stay as they are:
- `scripts/alongkit/orchestrator.py:1410` (Popen with `encoding="utf-8", errors="replace"`);
- `scripts/alongkit/runner/base.py:581` (same);
- `scripts/alongkit/lifecycle.py:350` (`encoding="utf-8"`).

16 calls decode with the locale code page (cp1251/cp1252 on Windows):

| File | Lines | What it runs |
| --- | --- | --- |
| `scripts/along_graph_arch.py` | 168, 192, 205 | code-review-graph CLI |
| `scripts/along_graph_check.py` | 45, 119 | code-review-graph CLI |
| `scripts/along_graph_impact.py` | 54, 74, 215 | code-review-graph CLI |
| `scripts/along_graph_sync.py` | 243, 267 | `uvx code-review-graph build/status` |
| `scripts/alongkit/daemon.py` | 575 | `ps -o lstart=` (POSIX only) |
| `scripts/alongkit/devenv.py` | 66, 83, 88 | `python -m venv`, `pip install` |
| `scripts/alongkit/runner/deepseek.py` | 140 | DSH version probe |
| `scripts/alongkit/runner/opencode.py` | 99 | `opencode --version` |

`tests/conformance/acp_probe.py:802` is outside `scripts/` and is a manual conformance tool; it is in scope only if it has the same pattern (check, then fix the same way).

## 2. Approach
Smallest change that keeps behaviour: add `encoding="utf-8", errors="replace"` to each of the 16 calls. Do not rewrite them to `proc.run_capture`: several callers rely on `subprocess.TimeoutExpired` / `OSError` being raised (the graph engines catch them), and `run_capture` turns those into a Result. A rewrite would change error paths in code that has thin test coverage. The guard test (step 3) is what stops the next regression.

`errors="replace"` matches `proc.run_capture`: undecodable bytes become U+FFFD instead of `stdout=None`.

## 3. Steps
1. Add the two keyword arguments to the 16 calls listed above. No other edits in those functions.
2. Check `tests/conformance/acp_probe.py:802`; fix it the same way if it captures text without an encoding.
3. Guard test in `tests/test_alongkit.py::TestSubprocessConventions`: parse every `scripts/**/*.py` with `ast`, find calls to `subprocess.run`, `subprocess.Popen`, `subprocess.check_output` and `subprocess.check_call` that pass `text=True` or `universal_newlines=True`, and fail when `encoding` is missing. The failure message lists `file:line`. Pure static check: no process is started.
4. Run the targeted tests (`tests/test_alongkit.py`, graph engine tests, runner tests), then the full suite.

## 4. Verification
- `grep` / the guard test: zero offending calls in `scripts/`.
- Guard test fails on a temp file with a bare `subprocess.run(["x"], text=True)` (self-test inside the test, using a string passed to `ast.parse`, no file on disk needed).
- Full suite green after the last edit.

## 5. Risks
- `ps` output on POSIX and `--version` output are ASCII in practice; the change only matters for non-ASCII bytes, so it cannot break a passing case.
- The graph engines print child output; with `errors="replace"` a bad byte shows as U+FFFD in the console, which `along sanitize` does not scan (runtime output, not repo files).
