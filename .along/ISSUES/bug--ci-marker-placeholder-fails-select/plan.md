# Plan: ci marker placeholders are ignored, typos still fail

Issue: `bug--ci-marker-placeholder-fails-select`.
Execution Mode: Direct (one regex in one workflow step, one doc paragraph).

## 1. Facts (2026-12-23)
- `.github/workflows/tests.yml`, job `select`, step `Resolve job set`: markers are found with
  `re.findall(r"\[ci:([^\]]*)\]", message, flags=re.IGNORECASE)`, so any bracket content counts.
- Run 51395722645 (commit `297eda08`) failed on the placeholder `<names>`; the jobs were skipped.
- `docs/topic--setup-and-workflow.md` "Job selection" describes the marker but not its allowed characters.

## 2. Steps
1. `tests.yml`: find candidate spans with `\[ci:([^\]]*)\]`; a span is a marker only if its content
   matches `[A-Za-z0-9,\s-]*`; for the others print `::notice::Ignored ci marker-like text: ...`.
   Everything after that (unknown-name check, `all`, outputs) is unchanged.
2. `docs/topic--setup-and-workflow.md`: one sentence: a marker holds only job names, commas and
   spaces; text such as a placeholder in angle brackets or an ellipsis is ignored, a misspelt name fails.
3. Header comment of `tests.yml`: the same rule in one line.

## 3. Verification
- Scratchpad harness (extracts the step from the parsed YAML): the 13 earlier cases, plus
  `x [ci: <names>]` -> no jobs, exit 0, notice; `x [ci: ...]` -> same; `[ci: <names>] [ci: docker]` ->
  docker only; `[ci: pyhton]` -> exit 2.
- `along lint`; test suite via `along test` (the commit gate also runs it).
- GitHub: the push of this fix carries the marker for `gates`; `select` and `gates` should run, the
  other jobs skip (checked through the public API).

## 4. Risks
- A real marker with an unexpected character (`[ci: python; gates]`) is now ignored instead of
  failing: the job log notice names it, and with no other marker nothing runs (visible as a run
  with all jobs skipped).
