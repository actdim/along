---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-22
slug: done-issue-acceptance-criteria-backfill
agent: claude-code
branch: main
commit: 5721e69f
summary: Backfilled acceptance criteria in 113 done issues with evidence per tick; doctor stub-issues 113 -> 0; unverifiable or missing work moved to 7 new v5.1 issues; four 5.1 issues paused; stray root pnpm-lock.yaml removed and filed as a bug.
issues_advanced: []
issues_completed: [debt--done-issue-acceptance-criteria-backfill]
decisions: []
files: [.along/ISSUES/bug--root-pnpm-lockfile-from-build.md, .along/ISSUES/bug--subprocess-text-without-encoding-regression.md, .along/ISSUES/debt--backfill-test-gaps.md, .along/ISSUES/debt--done-issue-acceptance-criteria-backfill.md, .along/ISSUES/debt--session-create-flag-standardization.md, .along/ISSUES/debt--session-start-token-target.md, .along/ISSUES/debt--skill-docs-engine-path-fallbacks.md, .along/ISSUES/done/bug--activity-trace-shared-across-sessions.md, .along/ISSUES/done/bug--along-commit-drops-issue-binding.md, .along/ISSUES/done/bug--along-dash-missing-dashboard.md, .along/ISSUES/done/bug--archive-drops-research-md.md, .along/ISSUES/done/bug--ci-linux-toolnature-and-secrets.md, .along/ISSUES/done/bug--claude-stop-loop-ask-mapping.md, .along/ISSUES/done/bug--cli-flag-collision-and-bootstrap.md, .along/ISSUES/done/bug--cli-safety-heredoc-gaps.md, .along/ISSUES/done/bug--cli-safety-inline-python-and-budget-ceiling.md, .along/ISSUES/done/bug--cli-safety-redirect-false-positive.md, .along/ISSUES/done/bug--cross-context-parent-dangling.md, .along/ISSUES/done/bug--handrolled-yaml-loses-block-lists.md, .along/ISSUES/done/bug--history-append-blocked-after-wrap.md, .along/ISSUES/done/bug--init-onboarding-regressions.md, .along/ISSUES/done/bug--installer-junction-fallback-and-dependencies.md, .along/ISSUES/done/bug--installer-path-configuration-and-cli-resolution.md, .along/ISSUES/done/bug--kb-sync-readme-alert-summary.md, .along/ISSUES/done/bug--mcp-installer-cleanup-serve-arg.md, .along/ISSUES/done/bug--mkdocs-root-index-404-and-version-drift.md, .along/ISSUES/done/bug--opencode-runtime-integration-defects.md, .along/ISSUES/done/bug--pages-workflow-uv-dependencies.md, .along/ISSUES/done/bug--plan-approval-self-and-lost.md, .along/ISSUES/done/bug--preserve-runtime-dirs-and-doc-version-sync.md, .along/ISSUES/done/bug--release-tags-not-pushed.md, .along/ISSUES/done/bug--skill-commands-reference-missing-script-paths.md, .along/ISSUES/done/bug--stop-hook-shadow-list-scope.md, .along/ISSUES/done/bug--subprocess-encoding-breaks-on-non-utf8-locale.md, .along/ISSUES/done/bug--subproject-boundary-cwd-context.md, .along/ISSUES/done/bug--test-gate-no-tests-policy.md, .along/ISSUES/done/bug--updater-regressions-and-sync-constraints.md, .along/ISSUES/done/bug--windows-hook-command-quote-escaping.md, .along/ISSUES/done/bug--windows-hook-fail-open.md, .along/ISSUES/done/bug--worktree-cross-os-mount-guard.md, .along/ISSUES/done/bug--wrap-docs-only-test-skip.md, .along/ISSUES/done/bug--wrap-not-transactional.md, .along/ISSUES/done/debt--agents-md-budget-project-specifics.md, .along/ISSUES/done/debt--agents-md-context-budget-pruning.md, .along/ISSUES/done/debt--always-on-context-budget-exceeds-claims.md, .along/ISSUES/done/debt--cached-runtime-venv.md, .along/ISSUES/done/debt--consolidate-version-ssot-and-repair-protocol-desync.md, .along/ISSUES/done/debt--constraints-superseded-adr-filtering.md, .along/ISSUES/done/debt--extract-shared-python-library.md, .along/ISSUES/done/debt--library-modules-runnable-as-scripts.md, .along/ISSUES/done/debt--migration-version-cleanup-and-kb-schema-decoupling.md, .along/ISSUES/done/debt--relocate-dashboard-ui-frontend-architecture-to-package.md, .along/ISSUES/done/debt--session-start-context-budget.md, .along/ISSUES/done/debt--team-skill-state-not-persisted.md, .along/ISSUES/done/docs--actdim-along-full-branding.md, .along/ISSUES/done/docs--anti-pattern-shell-code-probing.md, .along/ISSUES/done/docs--cli-reference-and-readme-showcase.md, .along/ISSUES/done/docs--entity-lifecycle-cli-documentation.md, .along/ISSUES/done/docs--ground-topic-based-docs.md, .along/ISSUES/done/docs--readme-header-and-project-blurb.md, .along/ISSUES/done/docs--readme-wiki-unified-search.md, .along/ISSUES/done/docs--state-centric-execution-and-skill-state-comparison.md, .along/ISSUES/done/docs--unverified-performance-claims.md, .along/ISSUES/done/docs--vision-md-refresh.md, .along/ISSUES/done/feat--agent-run-protocol-core.md, .along/ISSUES/done/feat--ai-dependencies-discovery-and-scan-deps-skill.md, .along/ISSUES/done/feat--along-update-auto-installs-runtime-hooks.md, .along/ISSUES/done/feat--antigravity-support-and-tasks-to-issues-migration.md, .along/ISSUES/done/feat--bounded-prompt-footprint-gate.md, .along/ISSUES/done/feat--bump-version-skill-and-typography-sanitizer.md, .along/ISSUES/done/feat--code-review-graph-user-skills.md, .along/ISSUES/done/feat--dashboard-architecture-graph-and-pages-publish.md, .along/ISSUES/done/feat--dashboard-kb-graph-visualization.md, .along/ISSUES/done/feat--declarative-gates-and-protocol-traceability.md, .along/ISSUES/done/feat--decouple-code-review-graph-from-mcp-to-direct-cli.md, .along/ISSUES/done/feat--deterministic-entity-cli-and-powershell-escaping-resilience.md, .along/ISSUES/done/feat--doc-taxonomy-and-write-policy.md, .along/ISSUES/done/feat--documentation-blast-radius-sync.md, .along/ISSUES/done/feat--dynamic-dashboard-and-kb-engine.md, .along/ISSUES/done/feat--engineering-provenance-and-dual-track-artifact-loop.md, .along/ISSUES/done/feat--entity-lifecycle-cli-orchestration.md, .along/ISSUES/done/feat--entity-relationships-and-dependency-graph.md, .along/ISSUES/done/feat--executable-along-wrap-engine.md, .along/ISSUES/done/feat--gate-friction-and-bypass-accountability.md, .along/ISSUES/done/feat--gate-strictness-profiles.md, .along/ISSUES/done/feat--graph-ignore-and-interactive-skills-refinement.md, .along/ISSUES/done/feat--initial-agent-protocol-and-core-skills.md, .along/ISSUES/done/feat--inquiry-read-only-and-plan-approval-gate.md, .along/ISSUES/done/feat--kb-search-deterministic-gate-and-skill-hardening.md, .along/ISSUES/done/feat--kb-source-provenance-and-reconstruction.md, .along/ISSUES/done/feat--link-rewriting-and-integrity-gate.md, .along/ISSUES/done/feat--llm-wiki-docs-architecture-and-skill-refactor.md, .along/ISSUES/done/feat--milestone-version-uniqueness-gate.md, .along/ISSUES/done/feat--modular-decisions-and-mkdocs-integration.md, .along/ISSUES/done/feat--oneliner-installer.md, .along/ISSUES/done/feat--platform-rule-packs.md, .along/ISSUES/done/feat--progressive-disclosure-and-context-scaling.md, .along/ISSUES/done/feat--protocol-v150-and-migrations-engine.md, .along/ISSUES/done/feat--rule-packs-local-extensions.md, .along/ISSUES/done/feat--runtime-enforcement-of-prose-rules.md, .along/ISSUES/done/feat--runtime-hooks-claude-code.md, .along/ISSUES/done/feat--runtime-hooks-codex.md, .along/ISSUES/done/feat--runtime-hooks-cursor-opencode.md, .along/ISSUES/done/feat--secret-scrubbing-in-hooks-and-diagnostics.md, .along/ISSUES/done/feat--self-diagnostics-and-feedback-subsystem.md, .along/ISSUES/done/feat--subproject-boundary-by-active-issue.md, .along/ISSUES/done/feat--subproject-scoped-dependencies.md, .along/ISSUES/done/feat--test-gate-cost-reduction.md, .along/ISSUES/done/feat--test-gated-code-merge-pipeline.md, .along/ISSUES/done/feat--unified-wrap-lifecycle-and-commit-skills.md, .along/ISSUES/done/feat--universal-project-version-bumping-and-along-scripts.md, .along/ISSUES/done/feat--update-agents-skill-and-automation.md, .along/ISSUES/done/feat--version-bump-automation-and-release-hardening.md, .along/ISSUES/done/feat--well-known-llms-and-context-discovery.md, .along/ISSUES/done/task--bump-minor-version-and-reconcile-protocol-references.md, .along/ISSUES/done/task--code-review-graph-windows-ignore-hardening.md, .along/ISSUES/done/task--extend-sanitizer-scope-to-docs-and-root.md, .along/ISSUES/done/task--field-report-fixes.md, .along/ISSUES/done/task--release-v4-4-10.md, .along/ISSUES/done/task--release-v4-4-5.md, .along/ISSUES/feat--hook-transcript-stream.md, .along/ISSUES/task--opencode-live-run-verification.md]
---

# Session: Done issue acceptance criteria backfill

## Summary
Backfilled acceptance criteria in 113 done issues with evidence per tick; doctor stub-issues 113 -> 0; unverifiable or missing work moved to 7 new v5.1 issues; four 5.1 issues paused; stray root pnpm-lock.yaml removed and filed as a bug.

## Decisions
- None (confirmed at wrap: no architectural decisions).

## Blackboard Record

Execution mode: direct; plan revision 1; approved: true.

Plan: kept with the issue (`plan/plan.md`, 1 revision(s)).

### Execution Trace

#### Execution Trace: done-issue-acceptance-criteria-backfill
- 2026-12-22T19:37:17Z plan approved (approved issue plan; approved_via: issue-plan)
- 2026-12-22T19:40:27Z edit .along/ISSUES/bug--root-pnpm-lockfile-from-build.md
- 2026-12-22T19:40:36Z edit .along/ISSUES/done/bug--stop-hook-shadow-list-scope.md
- 2026-12-22T19:40:45Z edit .along/ISSUES/done/debt--session-start-context-budget.md
- 2026-12-22T19:40:52Z edit .along/ISSUES/done/feat--gate-strictness-profiles.md
- 2026-12-22T19:41:22Z edit .along/ISSUES/done/bug--activity-trace-shared-across-sessions.md
- 2026-12-22T19:41:29Z edit .along/ISSUES/done/bug--along-commit-drops-issue-binding.md
- 2026-12-22T19:41:39Z edit .along/ISSUES/done/bug--subprocess-encoding-breaks-on-non-utf8-locale.md
- 2026-12-22T19:41:54Z edit .along/ISSUES/done/debt--team-skill-state-not-persisted.md
- 2026-12-22T19:41:59Z edit .along/ISSUES/done/bug--subproject-boundary-cwd-context.md
- 2026-12-22T19:42:07Z edit .along/ISSUES/done/bug--claude-stop-loop-ask-mapping.md
- 2026-12-22T19:42:21Z edit .along/ISSUES/done/bug--test-gate-no-tests-policy.md
- 2026-12-22T19:42:42Z edit .along/ISSUES/done/bug--cli-flag-collision-and-bootstrap.md
- 2026-12-22T19:42:49Z edit .along/ISSUES/done/bug--worktree-cross-os-mount-guard.md
- 2026-12-22T19:42:49Z edit .along/ISSUES/done/bug--cli-flag-collision-and-bootstrap.md
- 2026-12-22T19:42:51Z edit .along/ISSUES/done/docs--entity-lifecycle-cli-documentation.md
- 2026-12-22T19:43:00Z edit .along/ISSUES/done/bug--cli-flag-collision-and-bootstrap.md (x2)
- 2026-12-22T19:43:13Z edit .along/ISSUES/done/feat--kb-source-provenance-and-reconstruction.md
- 2026-12-22T19:43:17Z edit .along/ISSUES/done/bug--wrap-docs-only-test-skip.md
- 2026-12-22T19:43:20Z edit .along/ISSUES/done/feat--kb-source-provenance-and-reconstruction.md
- 2026-12-22T19:43:28Z edit .along/ISSUES/done/docs--readme-wiki-unified-search.md
- 2026-12-22T19:43:39Z edit .along/ISSUES/done/bug--wrap-not-transactional.md
- 2026-12-22T19:43:43Z edit .along/ISSUES/done/bug--cli-safety-heredoc-gaps.md
- 2026-12-22T19:43:51Z edit .along/ISSUES/done/bug--cli-safety-redirect-false-positive.md
- 2026-12-22T19:43:54Z edit .along/ISSUES/done/feat--milestone-version-uniqueness-gate.md
- 2026-12-22T19:43:57Z edit .along/ISSUES/done/bug--cross-context-parent-dangling.md
- 2026-12-22T19:44:12Z edit .along/ISSUES/done/docs--state-centric-execution-and-skill-state-comparison.md
- 2026-12-22T19:44:20Z edit .along/ISSUES/done/debt--agents-md-budget-project-specifics.md
- 2026-12-22T19:44:46Z edit .along/ISSUES/done/bug--handrolled-yaml-loses-block-lists.md
- 2026-12-22T19:45:21Z edit .along/ISSUES/done/debt--always-on-context-budget-exceeds-claims.md
- 2026-12-22T19:45:25Z edit .along/ISSUES/done/bug--history-append-blocked-after-wrap.md
- 2026-12-22T19:45:27Z edit .along/ISSUES/done/debt--always-on-context-budget-exceeds-claims.md
- 2026-12-22T19:45:35Z edit .along/ISSUES/done/docs--unverified-performance-claims.md
- 2026-12-22T19:45:58Z edit .along/ISSUES/done/feat--progressive-disclosure-and-context-scaling.md
- 2026-12-22T19:46:08Z edit .along/ISSUES/done/docs--vision-md-refresh.md
- 2026-12-22T19:46:37Z edit .along/ISSUES/done/debt--constraints-superseded-adr-filtering.md
- 2026-12-22T19:46:37Z edit .along/ISSUES/done/bug--plan-approval-self-and-lost.md
- 2026-12-22T19:46:45Z edit .along/ISSUES/done/feat--rule-packs-local-extensions.md
- 2026-12-22T19:46:54Z edit .along/ISSUES/done/feat--agent-run-protocol-core.md
- 2026-12-22T19:47:12Z edit .along/ISSUES/done/feat--subproject-boundary-by-active-issue.md
- 2026-12-22T19:47:36Z edit .along/ISSUES/done/feat--subproject-scoped-dependencies.md
- 2026-12-22T19:47:54Z edit .along/ISSUES/done/bug--skill-commands-reference-missing-script-paths.md
- 2026-12-22T19:48:12Z edit .along/ISSUES/done/feat--test-gate-cost-reduction.md
- 2026-12-22T19:48:26Z edit .along/ISSUES/done/feat--bounded-prompt-footprint-gate.md
- 2026-12-22T19:48:29Z edit .along/ISSUES/done/feat--test-gate-cost-reduction.md
- 2026-12-22T19:48:47Z edit .along/ISSUES/done/feat--code-review-graph-user-skills.md
- 2026-12-22T19:49:00Z edit .along/ISSUES/done/feat--test-gated-code-merge-pipeline.md
- 2026-12-22T19:49:22Z edit .along/ISSUES/done/task--field-report-fixes.md
- 2026-12-22T19:49:30Z edit .along/ISSUES/done/debt--library-modules-runnable-as-scripts.md
- 2026-12-22T19:49:42Z edit .along/ISSUES/done/feat--doc-taxonomy-and-write-policy.md
- 2026-12-22T19:50:23Z edit .along/ISSUES/done/feat--entity-lifecycle-cli-orchestration.md
- 2026-12-22T19:51:12Z edit .along/ISSUES/done/feat--gate-friction-and-bypass-accountability.md
- 2026-12-22T19:51:49Z edit .along/ISSUES/done/bug--cli-safety-inline-python-and-budget-ceiling.md
- 2026-12-22T19:51:53Z edit .along/ISSUES/done/bug--installer-junction-fallback-and-dependencies.md
- 2026-12-22T19:51:56Z edit .along/ISSUES/done/bug--installer-path-configuration-and-cli-resolution.md
- 2026-12-22T19:52:01Z edit .along/ISSUES/done/bug--kb-sync-readme-alert-summary.md
- 2026-12-22T19:52:05Z edit .along/ISSUES/done/bug--mcp-installer-cleanup-serve-arg.md
- 2026-12-22T19:52:09Z edit .along/ISSUES/done/bug--mkdocs-root-index-404-and-version-drift.md
- 2026-12-22T19:52:12Z edit .along/ISSUES/done/bug--preserve-runtime-dirs-and-doc-version-sync.md
- 2026-12-22T19:52:15Z edit .along/ISSUES/done/bug--updater-regressions-and-sync-constraints.md
- 2026-12-22T19:52:18Z edit .along/ISSUES/done/bug--windows-hook-command-quote-escaping.md
- 2026-12-22T19:52:22Z edit .along/ISSUES/done/debt--agents-md-context-budget-pruning.md
- 2026-12-22T19:53:01Z edit .along/ISSUES/done/debt--consolidate-version-ssot-and-repair-protocol-desync.md
- 2026-12-22T19:53:04Z edit .along/ISSUES/done/debt--migration-version-cleanup-and-kb-schema-decoupling.md
- 2026-12-22T19:53:09Z edit .along/ISSUES/done/debt--relocate-dashboard-ui-frontend-architecture-to-package.md
- 2026-12-22T19:53:13Z edit .along/ISSUES/done/docs--actdim-along-full-branding.md
- 2026-12-22T19:53:18Z edit .along/ISSUES/done/docs--anti-pattern-shell-code-probing.md
- 2026-12-22T19:53:21Z edit .along/ISSUES/done/docs--cli-reference-and-readme-showcase.md
- 2026-12-22T19:53:26Z edit .along/ISSUES/done/docs--readme-header-and-project-blurb.md
- 2026-12-22T19:53:34Z edit .along/ISSUES/done/feat--ai-dependencies-discovery-and-scan-deps-skill.md
- 2026-12-22T19:53:37Z edit .along/ISSUES/done/feat--along-update-auto-installs-runtime-hooks.md
- 2026-12-22T19:53:40Z edit .along/ISSUES/done/feat--antigravity-support-and-tasks-to-issues-migration.md
- 2026-12-22T19:53:44Z edit .along/ISSUES/done/feat--bump-version-skill-and-typography-sanitizer.md
- 2026-12-22T19:53:47Z edit .along/ISSUES/done/feat--dashboard-architecture-graph-and-pages-publish.md
- 2026-12-22T19:53:50Z edit .along/ISSUES/done/feat--dashboard-kb-graph-visualization.md
- 2026-12-22T19:54:27Z edit .along/ISSUES/done/feat--declarative-gates-and-protocol-traceability.md
- 2026-12-22T19:54:30Z edit .along/ISSUES/done/feat--decouple-code-review-graph-from-mcp-to-direct-cli.md
- 2026-12-22T19:54:34Z edit .along/ISSUES/done/feat--dynamic-dashboard-and-kb-engine.md
- 2026-12-22T19:54:37Z edit .along/ISSUES/done/feat--engineering-provenance-and-dual-track-artifact-loop.md
- 2026-12-22T19:54:41Z edit .along/ISSUES/done/feat--entity-relationships-and-dependency-graph.md
- 2026-12-22T19:54:44Z edit .along/ISSUES/done/feat--executable-along-wrap-engine.md
- 2026-12-22T19:54:47Z edit .along/ISSUES/done/feat--graph-ignore-and-interactive-skills-refinement.md
- 2026-12-22T19:54:50Z edit .along/ISSUES/done/feat--initial-agent-protocol-and-core-skills.md
- 2026-12-22T19:54:54Z edit .along/ISSUES/done/feat--inquiry-read-only-and-plan-approval-gate.md
- 2026-12-22T19:54:57Z edit .along/ISSUES/done/feat--link-rewriting-and-integrity-gate.md
- 2026-12-22T19:55:01Z edit .along/ISSUES/done/feat--llm-wiki-docs-architecture-and-skill-refactor.md
- 2026-12-22T19:55:04Z edit .along/ISSUES/done/feat--oneliner-installer.md
- 2026-12-22T19:55:07Z edit .along/ISSUES/done/feat--platform-rule-packs.md
- 2026-12-22T19:55:45Z edit .along/ISSUES/done/feat--protocol-v150-and-migrations-engine.md
- 2026-12-22T19:55:48Z edit .along/ISSUES/done/feat--runtime-hooks-claude-code.md
- 2026-12-22T19:55:51Z edit .along/ISSUES/done/feat--runtime-hooks-codex.md
- 2026-12-22T19:55:54Z edit .along/ISSUES/done/feat--runtime-hooks-cursor-opencode.md
- 2026-12-22T19:55:58Z edit .along/ISSUES/done/feat--unified-wrap-lifecycle-and-commit-skills.md
- 2026-12-22T19:56:01Z edit .along/ISSUES/done/feat--universal-project-version-bumping-and-along-scripts.md
- 2026-12-22T19:56:04Z edit .along/ISSUES/done/feat--update-agents-skill-and-automation.md
- 2026-12-22T19:56:07Z edit .along/ISSUES/done/feat--version-bump-automation-and-release-hardening.md
- 2026-12-22T19:56:11Z edit .along/ISSUES/done/feat--well-known-llms-and-context-discovery.md
- 2026-12-22T19:56:15Z edit .along/ISSUES/done/task--bump-minor-version-and-reconcile-protocol-references.md
- 2026-12-22T19:56:18Z edit .along/ISSUES/done/task--code-review-graph-windows-ignore-hardening.md
- 2026-12-22T19:56:21Z edit .along/ISSUES/done/task--extend-sanitizer-scope-to-docs-and-root.md
- 2026-12-22T19:57:16Z edit .along/ISSUES/done/feat--modular-decisions-and-mkdocs-integration.md (x2)
- 2026-12-22T19:57:59Z edit .along/ISSUES/done/feat--runtime-enforcement-of-prose-rules.md (x6)
- 2026-12-22T19:58:26Z edit .along/ISSUES/done/feat--secret-scrubbing-in-hooks-and-diagnostics.md
- 2026-12-22T19:59:06Z edit .along/ISSUES/done/bug--along-dash-missing-dashboard.md
- 2026-12-22T19:59:09Z edit .along/ISSUES/done/bug--archive-drops-research-md.md
- 2026-12-22T19:59:12Z edit .along/ISSUES/done/bug--ci-linux-toolnature-and-secrets.md
- 2026-12-22T19:59:15Z edit .along/ISSUES/done/bug--init-onboarding-regressions.md
- 2026-12-22T19:59:18Z edit .along/ISSUES/done/bug--pages-workflow-uv-dependencies.md
- 2026-12-22T19:59:21Z edit .along/ISSUES/done/bug--windows-hook-fail-open.md
- 2026-12-22T19:59:25Z edit .along/ISSUES/done/debt--cached-runtime-venv.md
- 2026-12-22T20:00:03Z edit .along/ISSUES/done/docs--ground-topic-based-docs.md
- 2026-12-22T20:00:06Z edit .along/ISSUES/done/feat--deterministic-entity-cli-and-powershell-escaping-resilience.md
- 2026-12-22T20:00:09Z edit .along/ISSUES/done/feat--documentation-blast-radius-sync.md
- 2026-12-22T20:00:12Z edit .along/ISSUES/done/feat--self-diagnostics-and-feedback-subsystem.md
- 2026-12-22T20:00:15Z edit .along/ISSUES/done/task--release-v4-4-10.md
- 2026-12-22T20:00:18Z edit .along/ISSUES/done/task--release-v4-4-5.md
- 2026-12-22T20:04:16Z edit .along/ISSUES/bug--subprocess-text-without-encoding-regression.md
- 2026-12-22T20:04:19Z edit .along/ISSUES/debt--session-create-flag-standardization.md
- 2026-12-22T20:04:22Z edit .along/ISSUES/task--opencode-live-run-verification.md
- 2026-12-22T20:04:25Z edit .along/ISSUES/debt--skill-docs-engine-path-fallbacks.md
- 2026-12-22T20:04:28Z edit .along/ISSUES/debt--session-start-token-target.md
- 2026-12-22T20:04:31Z edit .along/ISSUES/debt--backfill-test-gaps.md
- 2026-12-22T20:04:42Z edit .along/ISSUES/feat--hook-transcript-stream.md
- 2026-12-22T20:05:23Z edit .along/ISSUES/done/bug--cli-flag-collision-and-bootstrap.md
- 2026-12-22T20:05:27Z edit .along/ISSUES/done/bug--opencode-runtime-integration-defects.md
- 2026-12-22T20:05:30Z edit .along/ISSUES/done/bug--release-tags-not-pushed.md
- 2026-12-22T20:05:33Z edit .along/ISSUES/done/bug--skill-commands-reference-missing-script-paths.md
- 2026-12-22T20:05:36Z edit .along/ISSUES/done/bug--subprocess-encoding-breaks-on-non-utf8-locale.md
- 2026-12-22T20:05:39Z edit .along/ISSUES/done/debt--library-modules-runnable-as-scripts.md
- 2026-12-22T20:05:42Z edit .along/ISSUES/done/debt--session-start-context-budget.md
- 2026-12-22T20:05:45Z edit .along/ISSUES/done/feat--agent-run-protocol-core.md
- 2026-12-22T20:05:48Z edit .along/ISSUES/done/feat--gate-friction-and-bypass-accountability.md
- 2026-12-22T20:05:51Z edit .along/ISSUES/done/feat--kb-search-deterministic-gate-and-skill-hardening.md
- 2026-12-22T20:05:57Z edit .along/ISSUES/done/feat--kb-source-provenance-and-reconstruction.md (x2)
- 2026-12-22T20:06:00Z edit .along/ISSUES/done/feat--modular-decisions-and-mkdocs-integration.md
- 2026-12-22T20:06:12Z edit .along/ISSUES/done/feat--runtime-enforcement-of-prose-rules.md (x4)
- 2026-12-22T20:07:05Z edit .along/ISSUES/bug--root-pnpm-lockfile-from-build.md
- 2026-12-22T20:07:08Z edit .along/ISSUES/bug--subprocess-text-without-encoding-regression.md
- 2026-12-22T20:07:11Z edit .along/ISSUES/debt--backfill-test-gaps.md
- 2026-12-22T20:07:14Z edit .along/ISSUES/debt--session-create-flag-standardization.md
- 2026-12-22T20:07:17Z edit .along/ISSUES/debt--session-start-token-target.md
- 2026-12-22T20:07:20Z edit .along/ISSUES/debt--skill-docs-engine-path-fallbacks.md
- 2026-12-22T20:07:23Z edit .along/ISSUES/feat--hook-transcript-stream.md
- 2026-12-22T20:07:26Z edit .along/ISSUES/task--opencode-live-run-verification.md
- 2026-12-22T20:12:17Z edit .along/ISSUES/debt--done-issue-acceptance-criteria-backfill.md (x2)
