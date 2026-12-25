# Plan: an agent refreshes the lagging installed copy itself

Issue: `debt--agent-refreshes-lagging-copy`.
Execution Mode: Direct (one verdict in `enginefit.py`, its tests, three documents).

## 1. Findings
- `enginefit.copy_state` returns `Verdict(COPY_BEHIND, stops=True, actor=USER, ...)`.
  `Verdict.message` adds for `actor == USER`: "Refreshing the global install is the user's
  command: an agent stops here and reports this, it does not reinstall on its own."
- `enginefit.session_notice` ends with "Tell the user now."
- `source_facts` already computes whether the engine folder is dirty
  (`git status --porcelain -- scripts`).
- The same `USER` actor is used by `TREE_ENGINE_MIX`, `REPO_NEWER` and `LAYOUT_NEWER`; those
  do not change.
- No refusal is removed and no command starts refreshing on its own: the agent runs the
  printed command as an ordinary step.

## 2. Steps
1. `scripts/alongkit/enginefit.py`:
   - a third actor value `AGENT` with its own closing line in `Verdict.message` ("run the
     command above, then repeat this one");
   - `copy_state` returns `actor=AGENT` when the engine folder of the source checkout has no
     uncommitted changes, `actor=USER` otherwise, with the reason in the text (unfinished
     engine changes would be installed);
   - `session_notice` ends with the instruction that matches the actor.
2. Tests in `tests/test_enginefit.py`: clean engine folder -> agent wording in the verdict,
   in `lagging_copy_refusal` and in `session_notice`; dirty engine folder -> user wording;
   `TREE_ENGINE_MIX`, `REPO_NEWER`, `LAYOUT_NEWER` keep the user wording.
3. Documents: `skills/along-update/SKILL.md`, `skills/along-init/protocol-reference.md`
   (then `along update` to regenerate `.along/PROTOCOL.md`),
   `docs/topic--setup-and-workflow.md` ("One Installed Engine" and the order of a change to
   the engine's own contract), `CHANGELOG.md`.
4. Verify: full suite, `along lint`, `along sanitize`; commit via `/along-commit`; refresh the
   installed copy; wrap.

## 3. Requirements coverage
- REQ-1, REQ-2: steps 1 and 2.
- REQ-3: step 2 (the three unchanged stops).
- REQ-4: step 3.

## 4. Not in this plan
- Refreshing automatically inside `along commit` or `along wrap`.
- Removing any of the four refusals.
