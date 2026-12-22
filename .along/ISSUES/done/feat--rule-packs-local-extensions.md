---
protocol: along
protocol_version: "4.4.1"
slug: rule-packs-local-extensions
type: feat
status: done
completed: 2026-10-01
priority: high
created: 2026-09-30
updated: 2026-10-01
agent: antigravity
tags: [rules, platform-packs, integrity, dep-scan, migration]
milestone: v4.5.0-multi-user-merge-automation
blocked_by: []
related: []
---

# Rule Packs Integrity, Clean Archetypes, and Docs-First Invariants

## Problem
Standard rule packs in `.along/rules/` are general-purpose conventions managed by Along.
When repositories have stack-specific rules (such as `@actdim/dynstruct`), agents mistakenly write them directly into `.along/rules/platforms/web.md`.
Subsequent `/along-update` or `/along-init` invocations silently overwrite those modifications and destructively prune repository files like `gates.yaml`.

Project-specific architectural invariants and framework guidelines do NOT belong in `.along/rules/`. They belong in the repository documentation (`docs/` LLM-Wiki), `AGENTS.md` ("Project specifics"), and package-exported invariants indexed via `along-dep-scan` into `docs/topic--dependencies.md`.

## Solution
1. Mark `.along/rules/*.md` files with a clear header comment:
   `<!-- managed by along: do not edit. Project guidelines belong in docs/ and AGENTS.md -->`
   `<!-- template: <rule> sha256:<hash> -->`
2. Track template SHA-256 hashes and abort silent overwrites in `attach_rules` when unmanaged modifications are detected.
3. Protect `.along/rules/gates.yaml` and dirty files from destructive pruning.
4. Provide `along rules status`, `along rules diff`, and `along rules restore` CLI commands.
5. Ensure generic platform archetypes (`rules/platforms/web.md`) are 100% clean of proprietary/framework dependencies.
6. Consumer repositories that put framework rules into a rule pack move them into `docs/topic--<slug>.md` and `AGENTS.md`, then restore the pristine pack with `along rules restore`.

## Acceptance Criteria
- [x] Rule templates copied to `.along/rules/` carry header comment and SHA-256 hash. (evidence: scripts/alongkit/rules.py::format_rule_header, compute_rule_hash; tests/test_rules.py::test_rule_header_and_hashing)
- [x] `attach_rules` detects modified files, refuses silent overwrites, and logs warnings. (evidence: scripts/alongkit/rules.py::attach_rules prints [WARN] and preserves dirty packs; tests/test_rules.py::test_attach_rules_preserves_modified_rule, tests/test_rules.py::test_attach_rules_conflict_strategies)
- [x] `attach_rules` never deletes `.along/rules/gates.yaml` or dirty files during pruning. (evidence: tests/test_rules.py::test_attach_rules_preserves_gates_yaml_during_prune, tests/test_rules.py::test_attach_rules_retains_modified_headerless_obsolete_rule)
- [x] `along rules status|diff|restore` CLI works reliably. (evidence: scripts/alongkit/rules.py::audit_rules, diff_rule, restore_rule; tests/test_rules.py::test_rules_audit_status_diff_restore, tests/test_rules.py::test_cli_rules_subcommands)
- [x] Generic `rules/platforms/web.md` contains zero proprietary framework references. (evidence: grep for actdim, dynstruct, msgmesh, nswag, mobx in rules/platforms/web.md finds nothing on 2026-12-22)
- [x] Consumer migration path documented (`docs/` + `AGENTS.md`, then `along rules restore`). (evidence: docs/topic--declarative-gates-and-traceability.md rule_pack_protection entry; docs/topic--cli-reference.md `along rules` section)
- [x] All automated tests pass hermetically. (evidence: full suite green 2026-12-22 at 95be4290, 2851 passed)
