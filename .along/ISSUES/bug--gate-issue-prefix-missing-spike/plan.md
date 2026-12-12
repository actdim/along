# Plan: gates find spike issues

Execution Mode: Direct

## Scope & Architecture

One module, `scripts/alongkit/hooks/predicates.py`, plus one regression test. The two lookups that try a
hardcoded prefix tuple get one shared helper built from `entities.vocabulary.ISSUE_TYPES`, so a new issue
type cannot be forgotten again. No change to gate semantics.

## Steps

### Step 1: Shared prefix list
- **Changes**: in `hooks/predicates.py` add `_ISSUE_PREFIXES = tuple(f"{t}--" for t in ISSUE_TYPES) + ("",)`
  (import from `alongkit.entities.vocabulary`) and use it in the bound-issue check of
  `[gate: require-active-issue]` and in `_issue_frontmatter`.
- **Verification**: `grep` shows no other hardcoded `"feat--", "bug--"` tuple under `scripts/alongkit/hooks/`.

### Step 2: Regression test
- **Changes**: a test next to the existing require-active-issue tests (`tests/test_declarative_gates.py`):
  hermetic fixture repo, `spike--probe` issue, session bound to it; Write to a source file is allowed when the
  spike is `in-progress` and denied when it is `open`.
- **Verification**: `python .along/scripts/test.py tests/test_declarative_gates.py -q`.

### Step 3: Install
- Refresh the installed copy (`install.ps1 -Target all`) so runtime hooks in `~/.along/bin` use the fix;
  confirm with an edit under `spike--acp-runtime-hook-parity`.

## Verification Plan
- `python .along/scripts/test.py tests/test_declarative_gates.py -q`, then `python .along/scripts/test.py -q`.
- `along sanitize`.

## Risks
- Wider prefix set could match an unrelated file named `<type>--<slug>.md`; acceptable, it is the issue naming rule.
