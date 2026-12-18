# Implementation order (2026-12-18)

Global order for the open tickets planned on 2026-12-18. Every plan states `Order`, `Depends on` and `Touches`.
Run top to bottom; tickets in the same group with no shared files may run in parallel.

| Order | Ticket | Why here |
| --- | --- | --- |
| 1 | debt--issues-md-budget-overflow | ISSUES.md over budget blocks commits |
| 2 | bug--gate-approval-baseline-false-positive | false plan revocation |
| 3 | bug--containment-grep-regex-as-path | Grep regex read as path |
| 4 | bug--projection-protection-false-positive-staged | staged false positive, `along commit` output order and index restore |
| 5 | bug--stop-hook-denial-loop | Stop denial recursion |
| 6 | feat--plan-approval-denial-storm | denial hints |
| 6a | feat--along-command-permission-allowlist | auto mode friction for all later tickets |
| 7 | debt--compose-style-env-references | `${VAR}` syntax |
| 8 | debt--unified-repo-config-yaml | repo `config.yaml` + `.along/.env` |
| 9 | bug--test-runs-pollute-global-diagnostics | child of 10 |
| 10 | debt--test-temp-dir-leak | parent of 9, hermetic helpers |
| 11 | bug--nested-subproject-test-run | needs 8 |
| 12 | bug--worktree-lifecycle-context-gaps | wrap paths |
| 12a | feat--history-typed-entries | after 12, same `execute_wrap` |
| 13 | bug--ledger-missing-events-dir | |
| 14 | bug--doctor-hangs-on-submodules | |
| 15 | debt--external-runtime-inspection-gaps | rebases on 14 |
| 16 | feat--repo-test-along-home | test config level |
| 17 | bug--linux-container-acp-hook-gaps | image and hooks |
| 17b | debt--docker-config-and-env-file | Docker layout |
| 18 | bug--codex-acp-headless-gaps | introduces `_runtime_home_env` |
| 19A | feat--harness-config-only-routing (Phase A) | routing, scrub |
| 20 | feat--pi-custom-endpoint-support | `along run pi` broken between 19A and 20 |
| 21 | feat--interactive-harness-inference-launch | |
| 19B | feat--harness-config-only-routing (Phase B) | |
| 22 | task--orchestration-runner-reliability-followup | |
| 23 | feat--acp-runtime-bridge | ACP, run events, escalation channel |
| 23a | feat--agent-interactive-stdin-bridge | `along question` |
| 23b | feat--agent-execution-gate-telegram | Telegram MVP |
| 24 | feat--multi-subproject-scope | |
| 25 | feat--autonomous-multi-runtime-mvp | epic: remaining gaps, VPS acceptance, closes last |

Already done (no work): bug--init-relative-hook-command, bug--codex-hooks-not-enforced.
