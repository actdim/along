# Plan: accept-drift refuses ambiguous source names and matches suffixes on a / boundary

Issue: `bug--provenance-accept-basename-ambiguity`. Milestone: v5.1.0-language-ecosystem-expansion.
Execution Mode: Direct (one function, its caller, one test module).

## 1. Facts (2026-12-23)
`scripts/alongkit/provenance.py::accept` matches each tracked source against requested names by full path, basename, or `raw_norm.endswith(t)` (no `/` boundary). The only caller is `scripts/along_kb_sync.py::handle_accept_drift`, which catches `FileNotFoundError` only.

## 2. Steps
1. In `accept`, before any rewrite: for each requested name, collect tracked sources that match it - exact path, or `raw_norm.endswith("/" + t)` (a bare basename is the same rule with no folder). Requests are normalized (`\` -> `/`, leading `./` stripped).
2. If any request matches more than one tracked source, raise `ValueError` naming the request and the candidates (sorted); nothing is written. A request that matches none stays silent as today.
3. `handle_accept_drift` catches `ValueError`, prints `[Error] ...` to stderr, returns 1.
4. Tests in `tests/test_provenance.py`:
   - replace `test_accept_by_bare_basename_reports_every_match` with a test that `notes.md` raises, names both `a/notes.md` and `b/notes.md`, and leaves both hashes unchanged;
   - `a/notes.md` does not match a tracked `xa/notes.md` (nothing accepted);
   - a unique bare basename still works (`a/only.md` accepted via `only.md`).

## 3. Verification
`tests/test_provenance.py` green; full suite green.

## 4. Risks
- Behavior change for users who relied on a basename accepting several sources at once: they now pass the full paths. Intended by REQ-1.
