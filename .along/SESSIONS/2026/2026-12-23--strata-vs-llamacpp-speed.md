---
protocol: along
protocol_version: "4.9.1"
date: 2026-12-23
slug: strata-vs-llamacpp-speed
agent: claude-code
branch: main
commit: 7c553102
summary: 'Strata vs llama.cpp on Muse-Glimmer UD-Q4_K_XL 32K: llama.cpp ~30 tok/s decode, ~1900 tok/s prefill; Strata ~2 and ~27 (VRAM spill). Strata removed from LLMHost; glimmer profile and start-glimmer-32k.cmd added with Ngl auto.'
issues_advanced: []
issues_completed: [spike--strata-vs-llamacpp-speed]
decisions: []
---

# Session: Strata vs llamacpp speed

## Summary
Strata vs llama.cpp on Muse-Glimmer UD-Q4_K_XL 32K: llama.cpp ~30 tok/s decode, ~1900 tok/s prefill; Strata ~2 and ~27 (VRAM spill). Strata removed from LLMHost; glimmer profile and start-glimmer-32k.cmd added with Ngl auto.

## Decisions
- None (confirmed at wrap: no architectural decisions).
