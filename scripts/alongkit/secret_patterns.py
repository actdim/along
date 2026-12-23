#!/usr/bin/env python3
"""
alongkit.secret_patterns - API key patterns shared by the telemetry and diagnostics redactors.

One definition for both: `alongkit.telemetry.redactor.Redactor` and
`alongkit.diagnostics.Redactor` apply these, so the two cannot drift apart. The module imports
only `re`: diagnostics must keep working when other modules are broken, so it must not load
the telemetry package. [bug--redactor-sk-word-in-slug] REQ-3
"""

from __future__ import annotations

if __name__ == "__main__":
    import os
    raise SystemExit(
        f"{os.path.basename(__file__)} is a library module, not a command.\n"
        "Run: along --help   (or: python scripts/along_exec.py --help)"
    )

import re

# A key is not preceded by a word character, by `<word>-` or by `<word>--`: `sk` that is a
# word of an issue slug (`bug--sk-key-handling-...`, `task--fix-sk-proj-...`) or the tail of a
# word (`desk-...`, `task--...`) is not a key [bug--redactor-sk-pattern-mangles-slugs],
# [bug--redactor-sk-word-in-slug]. A key still matches at line start and after whitespace,
# `=`, `:`, quotes, `/`, `(` and a bare `--` (`--sk-...`, `x --sk-...`). Accepted gap: a key
# glued to a word by hyphens (`token-sk-...`, `opt--sk-...`) is not redacted; keys are
# emitted after `=`, `:`, whitespace, quotes or flags.
KEY_LEFT_BOUNDARY = r"(?<![A-Za-z0-9_])(?<![A-Za-z0-9]-)(?<![A-Za-z0-9]--)"

#: Anthropic API keys; apply before RE_OPENAI_KEY.
RE_ANTHROPIC_KEY = re.compile(KEY_LEFT_BOUNDARY + r"sk-ant-(?:api03-)?[a-zA-Z0-9_\-]{20,}")

#: OpenAI API keys (not `sk-ant-`).
RE_OPENAI_KEY = re.compile(KEY_LEFT_BOUNDARY + r"sk-(?!ant-)(?:proj-)?[a-zA-Z0-9_\-]{20,}")

ANTHROPIC_PLACEHOLDER = "sk-ant-[REDACTED]"
OPENAI_PLACEHOLDER = "sk-[REDACTED]"

#: (pattern, placeholder) in the order they must be applied.
KEY_PATTERNS = ((RE_ANTHROPIC_KEY, ANTHROPIC_PLACEHOLDER), (RE_OPENAI_KEY, OPENAI_PLACEHOLDER))
