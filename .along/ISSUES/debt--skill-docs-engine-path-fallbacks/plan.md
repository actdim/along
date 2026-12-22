# Plan: skill docs point only at installed commands, and a test proves they run

Issue: `debt--skill-docs-engine-path-fallbacks`. Milestone: v5.0.0.
Execution Mode: Direct (three doc lines, one test module).

## 1. Facts (2026-12-22)
Repo-relative engine paths in `skills/*/SKILL.md` (they do not exist in a consumer repo):
- `skills/along-dash/SKILL.md:30` `python scripts/along_dash.py . --cli`
- `skills/along-kb-search/SKILL.md:27` `python scripts/along_exec.py kb-search ...` (line 25 already gives the right fallback `python ~/.along/bin/along_exec.py kb-search`)
- `skills/along-team/SKILL.md:291` `python scripts/along_exec.py <command> --help`

All other skills already use `python ~/.along/bin/along_exec.py <cmd>` as the fallback. The closest existing test, `tests/test_alongkit.py::test_an_engine_runs_from_a_flat_directory_copy`, runs only `along_exec.py status` from a flat copy.

## 2. Steps
1. Replace the three fallbacks with the installed form: `python ~/.along/bin/along_exec.py dash . --cli`, drop the kb-search "in repository root" line (the line above already covers it), `python ~/.along/bin/along_exec.py <command> --help`. Verify `along_exec.py dash` exists as a subcommand first; if `dash` is not routed through `along_exec.py`, use `python ~/.along/bin/along_dash.py . --cli` and check that file is installed by `install_manifest`.
2. Skills are installed copies: after the edit, `along update` / reinstall carries them; no generated files to touch.
3. New test `tests/test_skill_commands.py`:
   - static part: no `SKILL.md` contains `python scripts/along_` (regex over `skills/*/SKILL.md`);
   - run part: collect every `along <subcommand>` named in `skills/*/SKILL.md` code spans and fences, de-duplicate the first word after `along`, and run `along_exec.py <subcommand> --help` from a flat temp copy of `scripts/` (the same copy helper as `test_an_engine_runs_from_a_flat_directory_copy`) with cwd in a temp repo and an isolated `ALONG_HOME`. Each must exit 0. Subcommands that are skills, not CLI verbs, go in an explicit allow-list with a reason in the test.
4. Full suite.

## 3. Verification
Static check green; every collected subcommand prints help from the flat copy; full suite green.

## 4. Risks
- Some subcommands may not support `--help` cleanly (earlier finding: `python .along/scripts/test.py --help` starts a run). The test calls `along_exec.py`, not lifecycle scripts; any subcommand that still misbehaves on `--help` is reported as a separate bug, not hidden in the allow-list.
- Run time: one process per subcommand (about 40). Keep each call short (`--help` only), so the module stays within a few seconds.

## Revision 2 (2026-12-22, during implementation)
- The flat copy also needs `dashboard/`: the installers copy it next to the engines (`install.ps1` "dashboard" step, `~/.along/bin/dashboard`), and `along dash` fails with `No module named 'dashboard'` without it. Not a bug.
- `along kb --help` exits 0 but runs an empty search instead of printing help. Filed `bug--kb-help-runs-search`; the test keeps it in `KNOWN_HELP_BUGS` keyed to that issue and asserts it still misbehaves, so the fix forces the entry out.
- 37 documented subcommands; calls run in a thread pool, the module takes about 5 s.
