---
protocol: along
protocol_version: "4.9.1"
slug: multi-root-workspace-and-containment
type: feat
status: done
completed: 2026-12-15
priority: high
created: 2026-12-15
updated: 2026-12-15
agent: antigravity
tags: [gates, hooks, workspace-containment, multi-root]
blocked_by: []
related: [feat--host-local-inference-endpoint, feat--workspace-containment-and-path-scoping, debt--unified-host-config-yaml, bug--hook-activation-and-gate-deadlock]
plan_status: approved
---

# Multi-root workspace and writable containment roots

## Problem

`[gate: workspace-containment]` currently treats the workspace as a single folder (`self.root`) and assumes every write outside it (except temp, Antigravity brain artifacts, and Claude user project/plan dirs) is unauthorized:

1. **No setting for external writable directories**: `allowed_roots` (in `.along/rules/gates.yaml`, issue frontmatter, and `along start --allow-root`) grants read-only access; `write_scope` (`--write-scope`) only narrows subfolders inside `self.root`. Neither repo config, issue frontmatter, nor `~/.along/config.yaml` provides a way to authorize writing to an external folder (such as `D:\Tools\AiHost`).
2. **Harness multi-root folders are dropped**: Hook adapters (`adapters/antigravity.py`, `adapters/generic.py`) and `hookpreflight.py` extract only `workspacePaths[0]` / `workspace_roots[0]`, discarding all remaining workspace folders opened by the user in the IDE or harness.
3. **Hook root resolution misses secondary roots and harness configs**: When the first workspace folder is not an Along repo while another attached folder (or the tool target's folder) is, `find_hook_root` fails open. Runtime harness directory settings (`.claude/settings*.json` `permissions.additionalDirectories`, `.codex/config.toml` `sandbox_workspace_write.writable_roots`, `ALONG_EXTRA_WORKING_DIRS`) are also ignored for writes or omitted during resolution.

## Requirements

- REQ-1: `alongkit.hooks.models.HookEvent` and all hook adapters (`antigravity`, `generic`, `claude`, `codex`, `dsh`, `pi`, `opencode`) MUST extract all workspace and harness directory lists (`workspacePaths`, `workspace_roots`, `workspaceRoots`, `workspace_dirs`, `working_directories`, `additional_directories`, `additionalDirectories`) into `HookEvent.workspace_roots` while preserving `HookEvent.workspace_root`.
- REQ-2: `hookpreflight`, `along_hook.py`, `alongkit.repo.find_hook_root`, and `HookEngine` MUST resolve the active Along context across all harness workspace folders (plus `cwd`, `project_dir`, and the tool target path's enclosing Along context when multiple Along repos are attached), without regressing nested subproject isolation inside a single repo.
- REQ-3: `ContainmentPolicy` (`alongkit.hooks.containment`) and `default_gates.yaml` MUST support multi-folder read (`read_roots` canonical, `allowed_roots` backwards-compatible alias) and write (`write_roots`) settings with strict host/repo trust boundaries:
  - `.along/rules/gates.yaml` (`read_roots` / `allowed_roots` for read, `write_scope` for repo-internal write narrowing, `inherit_host` opt-out; `write_roots` in repo-tracked files ignored to prevent agent self-escalation),
  - issue frontmatter (`read_roots` / `allowed_roots`, `write_scope`) and CLI flags (`--read-root` canonical + `--allow-root` alias, `--write-scope` on `along start` and `along issue update`, plus `--clear-read-roots` / `--clear-write-scope` on `along issue update`),
  - host configuration (`~/.along/config.yaml` top-level `containment.read_roots` for machine-wide read-only roots and exact-canonical-path `repos.<path>.containment` for per-repo `read_roots`, `write_roots`, and `inherit_host`, accepting `allowed_roots` as alias, validated in `hostconfig.py` with relative paths rejected),
  - active harness workspace folders (`HookEvent.workspace_roots`, `ALONG_WRITE_ROOTS`, session `write_roots`, user-level Claude `~/.claude/settings.json` `permissions.additionalDirectories` when `runtime == "claude"`, user-level Codex `~/.codex/config.toml` `sandbox_workspace_write.writable_roots` when `runtime == "codex"`), while keeping `ALONG_READ_ROOTS` / `ALONG_ALLOWED_ROOTS` / `ALONG_EXTRA_WORKING_DIRS` / `extra_working_dirs` read-only.
- REQ-4: Credential stores (`SECRET_DIRS`), non-Along `~/.along/bin`, and `GLOBAL_READ_DIRS` write protection (`~/.claude/settings.json`, `~/.along/config.yaml`, etc.) MUST remain strictly enforced regardless of configured roots; `home`, its ancestors, and filesystem roots MUST be rejected from `write_roots`; and `write_scope` MUST continue narrowing paths inside `self.root` without allowing external bypasses.
- REQ-5: Gate denial hints in `check_workspace_containment` MUST explain how to authorize both reads (`read_roots` / `--read-root`) and external writes (`~/.along/config.yaml` `repos.<path>.containment.write_roots` / harness workspace).
- REQ-6: Existing `issue_scope()` callers, `allowed_roots` / `--allow-root` backwards compatibility, single-root behavior, fail-open behavior outside Along contexts, and `tests/test_alongkit.py` AST gates MUST remain compatible and green.

## Acceptance Criteria

- [x] Multi-root hook payloads (`workspacePaths[1:]`, `additionalDirectories`, `workspace_roots`) and user-level runtime harness config folders are preserved in `HookEvent.workspace_roots` and honored during `find_hook_root` resolution and `workspace_containment` evaluation.
- [x] Read (`read_roots`, with `allowed_roots` alias) and per-repo external write (`repos.<exact_path>.containment.write_roots`) settings are supported across `~/.along/config.yaml`, `.along/rules/gates.yaml`, and issue frontmatter + CLI (`along start` / `along issue update`).
- [x] Security invariants hold: `SECRET_DIRS`, `~/.along/bin` outside Along repo, `GLOBAL_READ_DIRS` write protection (`~/.claude/settings.json`, `~/.along/config.yaml`), home/root rejection in `write_roots`, repo-tracked `write_roots` non-escalation, `write_scope` repo-internal narrowing, and `read_roots` / `allowed_roots` / `extra_working_dirs` read-only semantics remain enforced.
- [x] Affected docs (`topic--declarative-gates-and-traceability.md`, `topic--cli-reference.md`) and host config schema/example (`along-host-config.schema.json`, `along-host-config.example.yaml`) updated cleanly.
- [x] Unit and integration tests cover multi-root preflight, target-based root resolution across multiple Along repos, host/per-repo `containment`, runtime-isolated user-level Claude/Codex configs, anti-self-escalation, and `along issue update` flags.
- [x] Automated test suite passing cleanly (`python .along/scripts/test.py -q`).
