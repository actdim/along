# Implementation Plan: Multi-root workspace and writable containment roots

Execution Mode: Role-Based

## Goal

Support multi-folder read (`read_roots`, with `allowed_roots` preserved as a backwards-compatible alias) and external write (`write_roots`) containment configuration without allowing agent self-escalation from repo-tracked files: per-repo host config (`~/.along/config.yaml` -> `repos.<exact_path>.containment`), host-wide read-only roots (`containment.read_roots`), harness workspace settings (`workspacePaths`, `additional_directories`, user-level Claude `~/.claude/settings.json` `permissions.additionalDirectories`, user-level Codex `~/.codex/config.toml` `sandbox_workspace_write.writable_roots`), and multi-root hook context resolution across all attached harness folders.

## Architecture & Key Design Decisions

1. **Layered Scopes & Anti-Self-Escalation Boundary**:
   - `denied_roots` (`SECRET_DIRS`, `~/.along/bin` outside the Along repo) always overrides both read and write.
   - `GLOBAL_READ_DIRS` (`.gemini`, `.claude`, `.codex`, `.cursor`, `.along`) MUST remain read-only outside their explicit writable subdirectories (`brain/<conversation_id>`, `.claude/projects`, `.claude/plans`) regardless of any configured `write_roots` (so `~/.claude/settings.json`, `~/.along/config.yaml`, and global hook configs are never writable via file tools).
   - Safety floor on `write_roots`: reject/ignore entries that resolve to the user home directory, any ancestor of home, or a filesystem root.
   - `write_scope` continues restricting paths **inside** `self.root` (evaluated before `write_roots`, so `write_roots` cannot bypass repo-internal `write_scope`).
   - **Trust boundary for `write_roots` (operator/harness-owned only, never repo-tracked)**:
     - Mirroring `REPO_FORBIDDEN_SECURITY_KEYS` in `service_config.py`, files inside `self.root` are agent-writable and MUST NOT grant external `write_roots`. Specifically, `write_roots` in `.along/rules/gates.yaml`, issue frontmatter, or repo-local `.claude/settings*.json` / `.codex/config.toml` are NOT honored (ignored with a diagnostic warning if present in `gates.yaml`).
     - Trusted sources for `write_roots` (external directories outside `self.root`, subject to `denied_roots`, home/root safety floor, and `GLOBAL_READ_DIRS` write protection):
       1. `~/.along/config.yaml` -> `repos.<exact_canonical_path>.containment.write_roots` (per-repo only, matched strictly by exact canonical path, never by basename or wildcard; paths must be absolute or `~`-prefixed; not writable via `along config set`).
       2. Explicit env/session write overrides -> `ALONG_WRITE_ROOTS` and session binding/state `write_roots`.
       3. Active harness workspace roots -> `HookEvent.workspace_roots` (filtered by the home/root safety floor), plus runtime-scoped **user-level** settings:
          - when `event.runtime == "claude"`: `~/.claude/settings.json` (`permissions.additionalDirectories`);
          - when `event.runtime == "codex"`: `~/.codex/config.toml` (`sandbox_workspace_write.writable_roots`, parsed with stdlib `tomllib`; gracefully skipped if `tomllib` is unavailable prior to `task--require-python-311`).
   - **Read-only external roots (`read_roots` canonical, `allowed_roots` legacy alias)**:
     - `~/.along/config.yaml` -> top-level `containment.read_roots` (machine-wide read-only roots, absolute or `~`-prefixed) + per-repo `repos.<exact_canonical_path>.containment.read_roots` (with `allowed_roots` accepted as a backwards-compatible alias).
     - Optional `inherit_host: false` in `repos.<exact_canonical_path>.containment` or `.along/rules/gates.yaml` (`workspace_containment` options) opts an untrusted/isolated repository out of top-level host `containment.read_roots`.
     - `.along/rules/gates.yaml` (`read_roots` canonical + `allowed_roots` alias, `write_scope`, `inherit_host`, `on_violation`), issue frontmatter (`read_roots` canonical + `allowed_roots` alias, `write_scope`), and CLI (`--read-root` canonical + `--allow-root` alias, `--write-scope` on `along start` and `along issue update`).
     - Existing read-only env/session hooks (`ALONG_READ_ROOTS`, `ALONG_ALLOWED_ROOTS`, `ALONG_EXTRA_WORKING_DIRS`, session binding/state `read_roots` / `allowed_roots` / `extra_working_dirs` / `working_directories`) keep their read-only semantics.
   - Existing `containment.issue_scope()` keeps its `(read_roots, write_scope)` 2-tuple signature for backwards compatibility (merging both `read_roots` and `allowed_roots`).
   - Update `predicates._bound_scope_covers()` and `session.py` (`planscope` frontmatter read) to read both `read_roots` and `allowed_roots`. `planscope.py` / `session.py` (`along plan approve` auto-granting `write_scope`) remains repo-internal and out of scope for external `write_roots`.

2. **Multi-Root Hook Payload & Root Resolution**:
   - Add `workspace_roots: List[str] = field(default_factory=list)` to `HookEvent`.
   - Extract deduplicated workspace/harness folder lists consistently via a shared helper in `alongkit.hooks.adapters.normalize` across `antigravity`, `generic` (`opencode`), `claude`, `codex`, `dsh`, and `pi`.
   - Update `repo.find_hook_root`, `hookpreflight.py`, `along_hook.py`, and `HookEngine`:
     - Inspect all harness workspace folders (`project_dir`, `cwd`, `*workspace_roots`) to locate Along contexts rather than stopping at `workspacePaths[0]`.
     - Deterministic precedence:
       1. When a tool call carries a concrete `target_path` (relative paths resolved against `cwd` / primary `workspace_root`) and an Along context encloses it, route to that enclosing Along context (preserving `find_session_root` nested-subproject behavior inside a single repo).
       2. Otherwise (events without `target_path` such as `Stop` / `UserPromptSubmit`, or targets in non-Along folders), resolve in order: `project_dir` -> `cwd` -> first Along context in `workspace_roots`.
       3. Outside any Along context across all harness folders and `target_path`, continue to fail open.
     - Keep `hookpreflight.py` strictly stdlib-only (runs before `bootstrap.ensure_deps()`). Fast-read bypass applies only inside the resolved Along root outside `docs/` and `.along/`; reads targeting non-Along attached folders fall through to the full gate pipeline so `check_workspace_containment` enforces `SECRET_DIRS` and policy rules consistently.

3. **Schema & CLI Safety**:
   - Add top-level `containment` (`read_roots` canonical, `allowed_roots` optional alias; no global `write_roots` to prevent cross-repo write leakage) and per-repo `repos.<repo>.containment` (`read_roots`, `write_roots`, `inherit_host`, plus `allowed_roots` alias) to `hostconfig.py` (`ALLOWED_TOP_LEVEL_KEYS`, `DEFAULTS`, `_MAPPING_SECTIONS`, `_coerce_empty_sections`, `EXAMPLE_TEMPLATE`, `HostConfig`, `_validate_repos`), `config/along-host-config.schema.json`, and `config/along-host-config.example.yaml` (keeping `EXAMPLE_TEMPLATE` byte-identical to the example file).
   - `along start` accepts repeatable `--read-root` (canonical, writes `read_roots`), `--allow-root` (alias, writes `read_roots`), and `--write-scope`.
   - `along issue update` scope flags (`--read-root`, `--allow-root` alias, `--write-scope`) append deduplicated entries to existing frontmatter lists (matching `along start`), paired with `--clear-read-roots` (clearing both `read_roots` and `allowed_roots`) and `--clear-write-scope` to reset them.

## Steps

### Step 1: Multi-root extraction in `HookEvent`, hook adapters, `repo`, `hookpreflight`, and `along_hook`
- **Owner**: Core Hooks & Adapters (`scripts/alongkit/hooks/models.py`, `adapters/normalize.py`, `adapters/{antigravity,claude,codex,dsh,generic,pi}.py`, `repo.py`, `hookpreflight.py`, `along_hook.py`, `hooks/engine.py`).
- Extract primary `workspace_root` and full `workspace_roots` across all adapters via a single shared helper in `normalize.py`.
- Extend `repo.find_hook_root(...)` (preserving optional args compatibility) and add deterministic multi-root + target-path context routing in `hookpreflight.py` (stdlib-only), `along_hook.py`, and `HookEngine.evaluate`.
- Verify `hookpreflight` keeps fast-read governance intact across secondary Along repos (`docs/` / `.along/`) and routes non-Along folder reads through the full pipeline.

### Step 2: Host config `containment:` / `repos.<path>.containment`, schema, and `along start` / `along issue update` CLI flags
- **Owner**: Config & CLI (`scripts/alongkit/hostconfig.py`, `config/along-host-config.schema.json`, `config/along-host-config.example.yaml`, `scripts/alongkit/commands/lifecycle.py`, `scripts/alongkit/commands/issue.py`, `tests/test_hostconfig.py`).
- Add and validate top-level `containment.read_roots` (list of non-empty absolute or `~`-prefixed strings, accepting `allowed_roots` as alias) and per-repo `repos.<path>.containment` (`read_roots`, `write_roots`, `inherit_host`, `allowed_roots` alias) in `hostconfig.py` (including `_MAPPING_SECTIONS`, `_coerce_empty_sections`, `HostConfig`, `_validate_repos`) and the JSON Schema / example YAML.
- Add a helper in `hostconfig.py` (or `containment.py`) that matches `repos.<path>.containment` strictly by exact canonical path (never basename or wildcard).
- Add `--read-root` (canonical, with `--allow-root` alias) to `along start` in `lifecycle.py`, and add repeatable `--read-root`, `--allow-root` (alias), `--write-scope` (append, deduplicated) plus `--clear-read-roots`, `--clear-write-scope` to `along issue update` in `issue.py`.

### Step 3: Multi-folder containment policy, runtime-scoped user harness settings, and gate integration
- **Owner**: Containment Policy (`scripts/alongkit/hooks/containment.py`, `scripts/alongkit/hooks/default_gates.yaml`, `scripts/alongkit/hooks/predicates.py`, `scripts/alongkit/session.py`).
- Support `read_roots` (with `allowed_roots` merged as backwards-compatible alias) from host top-level `containment` (unless `inherit_host: false`), per-repo `repos.<exact_path>.containment`, `.along/rules/gates.yaml`, issue frontmatter, and read-only env/session (`ALONG_READ_ROOTS`, `ALONG_ALLOWED_ROOTS`, `ALONG_EXTRA_WORKING_DIRS`, `extra_working_dirs`).
- Update `default_gates.yaml` to declare `read_roots: []` (while continuing to merge legacy `allowed_roots` overrides), and update `predicates._bound_scope_covers` and `session.py` (`planscope` frontmatter inspection) to read both `read_roots` and `allowed_roots`.
- Support `write_roots` exclusively from trusted operator/harness sources: per-repo `repos.<exact_path>.containment.write_roots`, `ALONG_WRITE_ROOTS`, session binding/state `write_roots`, `HookEvent.workspace_roots`, and runtime-scoped user-level settings (Claude `~/.claude/settings.json` when `runtime == "claude"`, Codex `~/.codex/config.toml` via `tomllib` when `runtime == "codex"`). Ignore `write_roots` in repo-tracked files (`.along/rules/gates.yaml`, issue frontmatter, repo-local `.claude/` or `.codex/`).
- Enforce safety invariants: `SECRET_DIRS`, non-Along `~/.along/bin`, `GLOBAL_READ_DIRS` write protection (`~/.claude/settings.json`, `~/.along/config.yaml`, etc.), home/ancestor/root rejection for `write_roots`, `read_roots` / `allowed_roots` / `extra_working_dirs` read-only semantics, and repo-internal `write_scope`.
- Update `check_workspace_containment` error hints so operators/agents see both read (`read_roots` / `--read-root`) and external write (`~/.along/config.yaml` `repos.<path>.containment.write_roots` / harness workspace) options.

### Step 4: Tests, documentation, and verification
- **Owner**: Verification & Docs (`tests/test_workspace_containment.py`, `tests/test_hook_activation.py`, `tests/test_hostconfig.py`, `tests/test_cli_argparse.py`, `tests/test_hooks_core.py`, `docs/topic--declarative-gates-and-traceability.md`, `docs/topic--cli-reference.md`, `CHANGELOG.md`).
- Add comprehensive tests covering multi-root payloads (`workspacePaths[1:]`, disjoint Along repos, non-Along host folder first, deterministic fallback without `target_path`), host `containment` + exact-path-only `repos.<path>.containment` (including relative-path rejection, basename non-match, `inherit_host: false`), `read_roots` canonical + `allowed_roots` alias across config/gates/frontmatter/CLI (`along start` / `along issue update` append + clear), runtime-isolated user-level Claude & Codex harness configs, and security boundaries (`~` in `write_roots`, `~/.claude/settings.json` / `~/.along/config.yaml` write denial, repo-tracked `write_roots` ignored, `extra_working_dirs` read-only).
- Run targeted and full repository test suites, `along sanitize`, `along kb-sync`, and `along hook verify`.

## Verification Plan

- Automated tests:
  - Targeted unit/integration suites: `python .along/scripts/test.py -q tests/test_workspace_containment.py tests/test_hook_activation.py tests/test_hostconfig.py tests/test_hooks_core.py tests/test_hooks_tool_coverage.py tests/test_hook_manifest_coverage.py tests/test_wrap_atomicity.py tests/test_cli_argparse.py tests/test_subcommand_help.py tests/test_alongkit.py`
  - Full repository suite: `python .along/scripts/test.py -q`
- Protocol verification:
  - `along hook verify`
  - `along sanitize`
  - `along kb-sync`
- Post-verification host-local step (modifies global user hooks outside the repo):
  - Refresh global hooks (`powershell -NoProfile -ExecutionPolicy Bypass -File install.ps1 -Target all`) and verify `along doctor` passes cleanly so the host picks up multi-root support before unblocking `feat--host-local-inference-endpoint`.
