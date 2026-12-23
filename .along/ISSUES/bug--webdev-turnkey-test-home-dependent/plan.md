# Plan: the turnkey webdev test brings its own skill

## Execution Mode
Direct

One test file; no engine change.

## Steps

### Step 1: copy the skill into the temp repo (`tests/test_webdev_scenarios.py`)
Before `orchestrator.run_pipeline_orchestration(...)` in
`test_turnkey_webdev_folders_validate_strictly_and_run_hermetically`, copy
`<repo>/skills/along-webdev/SKILL.md` to `<temp_repo>/skills/along-webdev/SKILL.md`. The
skill then resolves from the first candidate (`<repo_root>/skills/<name>/SKILL.md`), and no
global install or home directory is read.

### Step 2: verify
Run the test with `HOME` / `USERPROFILE` set to an empty temp dir (it fails today), then the
full suite via `python .along/scripts/test.py`; commit via `along commit`.

## Out of scope
- Changing the skill lookup order in `orchestrator._resolve_skill_path`.
