# Plan: tests for three behaviours that work but are not tested

Issue: `debt--backfill-test-gaps`. Milestone: v5.0.0.
Execution Mode: Direct (tests only; no production code changes).

## 1. Facts (2026-12-22)
- `python -m alongkit --version`: works when run from `scripts/` (prints "along 4.9.5 (protocol v4.9.1)"). `tests/test_rules.py::test_alongkit_cli_entry_point` runs `scripts/alongkit/cli.py` directly and never goes through `scripts/alongkit/__main__.py`.
- Graph-impact skips `write_policy: manual` docs: `scripts/along_graph_impact.py:141-144` (`kb.is_manual_write_policy(fm)` -> `continue`). No test.
- Provenance with two sources of the same basename: `scripts/alongkit/provenance.py::accept` (lines 168-239) matches a requested source by full path, by basename, or by suffix (`:210-215`). `tests/test_provenance.py` covers round-trip and drift, not two sources that share a basename.

## 2. Steps
1. `tests/test_rules.py`: add `test_alongkit_module_entry_point` - run `[sys.executable, "-m", "alongkit", "--version"]` with `cwd=scripts/` (or `PYTHONPATH=scripts`) via `proc.run_capture`; assert exit 0 and "along " in stdout.
2. `tests/test_graph_impact*.py` (or a new `tests/test_graph_impact_write_policy.py`): temp repo with two docs that mention the same target, one with `write_policy: manual` in front matter; call the doc-matching function directly (find the function around `along_graph_impact.py:130-146`); assert only the non-manual doc is returned. No code-review-graph binary needed.
3. `tests/test_provenance.py::TestProvenanceCore`: topic with sources `a/notes.md` and `b/notes.md`, both drifted:
   - `accept(..., sources=["a/notes.md"])` updates only `a/notes.md`;
   - `drift_for` reports the two sources as separate entries;
   - `accept(..., sources=["notes.md"])` (bare basename): record what it does today. If it updates both, keep the assertion that both are reported in the return value (so the caller sees it) and file a separate bug for the ambiguity; this issue only adds tests.
4. Full suite.

## 3. Verification
The new tests pass on the current code (they describe existing behaviour); full suite green.

## 4. Risks
- If a test shows the behaviour is actually broken (for example bare-basename accept silently picks one file), do not fix it here: open a bug and mark the test with that issue key.
