# Plan: uninstall removes the runtime hooks it registered

Execution Mode: Role-Based
Order: 4
Depends on: none
Touches: `scripts/alongkit/hooks/config.py`, `scripts/alongkit/install.py`, `scripts/install_manifest.py`, `install.sh`, `install.ps1`, `tests/test_installers.py`, `docs/topic--runtime-hooks-and-gates.md`

## Problem & Root Cause (verified: `install.sh --target=all`, then `--uninstall`, in a throwaway home)
- `install.uninstall` works from the manifest's file list. All 638 recorded files were removed, but hook entries
  stayed in the Claude, Codex, Gemini and DSH configuration, and so did the OpenCode plugin and the Pi extension.
- The leftover command runs a missing script and Python exits 2, which Claude Code documents as "block".
- `install.ps1 -Uninstall` calls the same `install_manifest.py uninstall`, so it has the same defect.
- `purge_local_along_hooks` already strips these entries, but only for a repository, not for provider homes.

## Design / Decisions
- Unregister hooks FIRST, delete engine files SECOND. If a configuration file cannot be parsed or written, stop
  before deleting anything, name the file and exit 1. The user keeps a working install, never a blocked agent.
- Reuse `_strip_hooks_container` and `is_along_hook_entry`. Move the per-file cleaning out of
  `purge_local_along_hooks` into shared helpers, so local and global cleaning cannot drift apart.
- Remove an entry when its script lies in the engine folder being uninstalled, or no longer exists. Keep and
  report an entry that points to another existing engine (`ALONG_ENGINE_DIR` installs).
- Bridge files are deleted when their text equals the shipped template or the digest recorded at install time.
  A changed file is kept and reported; without an engine it is inactive.
- Commit attribution settings stay: they may be the user's own choice and do no harm. The output says so.
- A configuration file that becomes empty is left as `{}`, because Along cannot know who created it.
- Cursor hooks are opt-in, but Along writes them, so they are removed too.

## Steps

### Step 1: Failing tests
**Files**: `tests/test_installers.py`
- Extend the existing installer cases (`make_home`, `homes_for`): install the global hooks for every runtime
  plus Cursor, write the manifest, uninstall. No file under the home contains `along_hook.py`.
- A foreign `Stop` hook, a foreign key in the same settings file and a mixed entry (Along and foreign command in
  one `hooks` list) are unchanged afterwards.
- A foreign entry in `cordis.patch.yml` and a second DSH profile: the foreign entry stays, both profiles are clean.
- A user-edited OpenCode plugin is kept and reported.
- An unparseable `settings.json`: exit 1, the engine files are still there, the file is byte-identical.
- An entry pointing to another existing engine stays.
- `--dry-run` changes nothing and lists the entries it would remove.
- A second uninstall succeeds and changes nothing.
- One end-to-end run of the platform's installer (`install.sh` on Linux, `install.ps1` on Windows) with every home
  redirected to the temp folder and no user `PATH` change.

### Step 2: Unregister function
**Files**: `scripts/alongkit/hooks/config.py`
- Extract the per-file helpers from `purge_local_along_hooks`; its behaviour stays as it is.
- `uninstall_global_hooks(homes, engine_dir, dry_run=False)` returns `removed`, `kept` and `failed`. It covers
  Claude `settings.json`, Codex `hooks.json`, Gemini `hooks.json` (the `along-runtime-gates` key), Cursor
  `hooks.json`, every DSH profile (`along-hooks.json` and the bridge entry in `cordis.patch.yml`), the OpenCode
  plugin under both of its names, and the Pi extension.
- Parse and prepare every file before writing the first one, so a parse error changes nothing.
- Write through `os.path.realpath`, so a symlinked `settings.json` stays a link.

### Step 3: Wire it into the uninstall
**Files**: `scripts/alongkit/install.py`, `scripts/install_manifest.py`
- `install.uninstall` calls the unregister step first and adds `hooks_removed`, `hooks_kept` and `hooks_failed` to
  its report. Homes come from the manifest's `homes`, with the command-line homes as fallback.
- Import everything the run needs before deleting files: the uninstaller may run from the folder it deletes.
- `sync_manifest` records the digests of the two bridge files under a separate `hook_files` key. They must not
  enter `files`, whose pruning rules differ. A manifest without the key stays valid.
- When the manifest is missing, still unregister hooks for the default homes.

### Step 4: Installer scripts and messages
**Files**: `install.sh`, `install.ps1`, `docs/topic--runtime-hooks-and-gates.md`
- `install.ps1`: remove the `PATH` entry only after the uninstall succeeded.
- `install.sh`: `set -e` already stops on failure; print the recovery hint before exiting.
- Correct the message "removing exactly the files the install manifest records" in both scripts.
- Document what an uninstall removes and what it keeps.

## Windows and Linux
- Compare script paths with `install.same_path`: it handles letter case and 8.3 short names, which
  `_format_hook_script_path` writes when a path has spaces. Test a home with a space in its path.
- Keep PowerShell 5.1 syntax in `install.ps1` and bash 3.2 syntax in `install.sh`.
- Files are written with LF, as the installers write them.

## Verification
- `python .along/scripts/test.py tests/test_installers.py -q`, then the full suite.
- Manual on Linux: install and uninstall in a throwaway `HOME`, then
  `grep -r along_hook.py "$HOME"` prints nothing.
- Windows: the `python` CI job (`[ci: python]`).

## Out of scope
- Hooks installed inside repositories, and git hooks (`along hook install --git --uninstall` exists).

## Revision 2 (2026-12-29T18:39:28Z, along plan revise)

Reason: Cases found while writing the tests

Small additions to Steps 2 to 4, within the ticket's requirements:

- An entry that runs the hook of the checkout Along was installed from is removed as well, and so is one with a
  relative script path: Along wrote both, and a relative path is never a working global hook.
- The DSH bridge entry stays, and is reported, when `along-hooks.json` still holds foreign hooks: without the bridge
  they would stop working. An `along-hooks.json` that held only Along's hooks is deleted.
- A bridge file is also recognised by the template of the installed engine, not only by the template of the running
  code: the uninstall may be started from a newer checkout.
- A provider file that does not mention Along is never parsed, so a broken file without Along hooks does not stop the
  uninstall.
- Documentation: also `docs/topic--setup-and-workflow.md`, `docs/topic--architecture.md` and `README.md`, which said
  that the uninstall removes only the recorded files.

## Revision 3 (2026-12-29T20:28:31Z, along plan revise)

Reason: Windows CI: hooks registered under the 8.3 name of the script were not recognised

The first Windows run in CI failed: with a space in the home path the registered command names the script by its 8.3
name (`AL5D17~1.PY`), and no check recognised it as Along's hook. The uninstall left the entries, and a second install
added new ones beside them.

- `_format_hook_script_path` shortens the folders and keeps the name `along_hook.py`.
- `runs_along_hook` also recognises the short name together with `--runtime`, for entries that older versions wrote.
  The install, the uninstall and the Codex check use it.
- `install.uninstall` passes the homes in the platform's own form, so the report shows one kind of slash.
- Two tests that run on every platform: a command with a short name is replaced and removed, a foreign one stays; a
  shortened path keeps the script name.
