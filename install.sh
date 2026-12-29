#!/usr/bin/env bash
# install.sh - install the ALONG skills into Claude Code, Codex, OpenCode, Antigravity, DSH, Cursor and/or Pi.
# For Linux / macOS (and Git Bash on Windows).
#
# Claude, Codex, Antigravity, DSH, Cursor & Pi use the same <agent-dir>/skills/<name>/SKILL.md format -> the skill folders are copied verbatim.
# OpenCode uses flat ~/.config/opencode/commands/<name>.md commands -> generated from the same SKILL.md bodies;
#   along-init's helper files (protocol.md, along_update.py, migrate_protocol.py) are placed in ~/.config/opencode/actdim-along/.
# The ALONG-PROTOCOL itself is picked up natively via each repo's AGENTS.md (and .cursor/rules/along.mdc for Cursor).
#
# Usage:
#   ./install.sh                        # all (default), copy
#   ./install.sh --target=claude        # claude | codex | opencode | antigravity | dsh | cursor | pi | both (claude+codex) | all
#   ./install.sh --symlink              # symlink skill folders (claude/codex/antigravity/dsh/cursor/pi); opencode commands are always generated
#   ./install.sh --migrate              # also migrate this repository's .along/ structure
#   ./install.sh --register-mcp         # opt in to code-review-graph MCP registration (default: CLI only)
#   ./install.sh --uninstall            # remove Along's runtime hooks and exactly what the install manifest records
#   ./install.sh --claude-home=DIR --codex-home=DIR --opencode-home=DIR --antigravity-home=DIR --dsh-home=DIR --cursor-home=DIR --pi-home=DIR
set -euo pipefail

TARGET=all
SYMLINK=0
INSTALL_DEPS=0
MIGRATE=0
UNINSTALL=0
REGISTER_MCP=0
INCLUDE_UNVERIFIED_MCP=0
ALONG_HOME="${ALONG_HOME:-$HOME/.along}"
ALONG_ENGINE_DIR="${ALONG_ENGINE_DIR:-}"
CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"
CODEX_HOME="${CODEX_HOME:-$HOME/.codex}"
OPENCODE_HOME="${OPENCODE_HOME:-$HOME/.config/opencode}"
ANTIGRAVITY_HOME="${ANTIGRAVITY_HOME:-$HOME/.gemini/config}"
DSH_HOME="${DSH_HOME:-$HOME/.dsh}"
CURSOR_HOME="${CURSOR_HOME:-$HOME/.cursor}"
PI_HOME="${PI_HOME:-${PI_CODING_AGENT_DIR:-$HOME/.pi/agent}}"
CACHE_DIR="${ALONG_CACHE_DIR:-$HOME/.cache/actdim-along/repo}"

# Un-namespaced OpenCode commands from before the /along-* prefix. Kept at parity with
# $shortAliases in install.ps1; tests/test_skills_and_scripts.py compares the two.
SHORT_ALIASES=(
  "build" "commit" "context-sync" "dash" "decision-sync" "dep-scan" "dev"
  "graph-check" "history-sync" "init" "issue-sync" "kb-search" "kb-sync"
  "test" "update" "version-bump" "wrap"
)

LEGACY_SKILLS=(
  "init-agents" "update-agents" "dashboard" "repo-dashboard"
  "bump-version" "check-graph" "wrap-session" "wrap-stage"
  "sync-context" "sync-issues" "sync-tasks" "sync-decisions"
  "sync-history" "init-kb" "sync-kb" "sync-wiki" "search-kb" "search-wiki"
  "along-wrap-session" "along-wrap-stage"
  "along-sync-issues" "along-sync-context" "along-sync-decisions" "along-sync-history"
  "along-check-graph" "along-scan-deps" "along-bump-version"
  "along-init-kb" "along-sync-kb" "along-search-kb" "along-context-sync"
)

_prev_flag=""
for arg in "$@"; do
  if [ -n "$_prev_flag" ]; then
    case "$_prev_flag" in
      --target)           TARGET="$arg" ;;
      --along-home)       ALONG_HOME="$arg" ;;
      --engine-dir)       ALONG_ENGINE_DIR="$arg" ;;
      --claude-home)      CLAUDE_HOME="$arg" ;;
      --codex-home)       CODEX_HOME="$arg" ;;
      --opencode-home)    OPENCODE_HOME="$arg" ;;
      --antigravity-home) ANTIGRAVITY_HOME="$arg" ;;
      --dsh-home)         DSH_HOME="$arg" ;;
      --cursor-home)      CURSOR_HOME="$arg" ;;
      --pi-home)          PI_HOME="$arg" ;;
      --cache-dir)        CACHE_DIR="$arg" ;;
    esac
    _prev_flag=""
    continue
  fi
  case "$arg" in
    --target=*)           TARGET="${arg#*=}" ;;
    --target)             _prev_flag="--target" ;;
    --symlink)            SYMLINK=1 ;;
    --install-deps)       INSTALL_DEPS=1 ;;
    --migrate)            MIGRATE=1 ;;
    --uninstall)          UNINSTALL=1 ;;
    --register-mcp)       REGISTER_MCP=1 ;;
    --include-unverified-mcp) INCLUDE_UNVERIFIED_MCP=1 ;;
    --no-path-update)     NO_PATH_UPDATE=1 ;;
    --along-home=*)       ALONG_HOME="${arg#*=}" ;;
    --along-home)         _prev_flag="--along-home" ;;
    --engine-dir=*)       ALONG_ENGINE_DIR="${arg#*=}" ;;
    --engine-dir)         _prev_flag="--engine-dir" ;;
    --claude-home=*)      CLAUDE_HOME="${arg#*=}" ;;
    --claude-home)        _prev_flag="--claude-home" ;;
    --codex-home=*)       CODEX_HOME="${arg#*=}" ;;
    --codex-home)         _prev_flag="--codex-home" ;;
    --opencode-home=*)    OPENCODE_HOME="${arg#*=}" ;;
    --opencode-home)      _prev_flag="--opencode-home" ;;
    --antigravity-home=*) ANTIGRAVITY_HOME="${arg#*=}" ;;
    --antigravity-home)   _prev_flag="--antigravity-home" ;;
    --dsh-home=*)         DSH_HOME="${arg#*=}" ;;
    --dsh-home)           _prev_flag="--dsh-home" ;;
    --cursor-home=*)      CURSOR_HOME="${arg#*=}" ;;
    --cursor-home)        _prev_flag="--cursor-home" ;;
    --pi-home=*)          PI_HOME="${arg#*=}" ;;
    --pi-home)            _prev_flag="--pi-home" ;;
    --cache-dir=*)        CACHE_DIR="${arg#*=}" ;;
    --cache-dir)          _prev_flag="--cache-dir" ;;
    *) echo "unknown arg: $arg" >&2; exit 1 ;;
  esac
done
if [ -n "$_prev_flag" ]; then
  echo "$_prev_flag needs a value" >&2
  exit 1
fi

SCRIPT_DIR="$(cd "$(dirname "$0")" 2>/dev/null && pwd || echo "")"

if [ -z "$SCRIPT_DIR" ] || [ ! -d "$SCRIPT_DIR/skills" ] || [ ! -d "$SCRIPT_DIR/scripts" ]; then
  echo "-> Along: standalone/remote installer detected. Bootstrapping repository..."
  REPO_URL="https://github.com/actdim/along.git"
  ARCHIVE_URL="https://github.com/actdim/along/archive/refs/heads/main.tar.gz"
  BOOTSTRAPPED=0

  if [ -d "$CACHE_DIR/skills" ] && [ -d "$CACHE_DIR/scripts" ]; then
    BOOTSTRAPPED=1
  fi

  if command -v git >/dev/null 2>&1; then
    if [ -d "$CACHE_DIR/.git" ]; then
      echo "-> Updating cached Along repository in $CACHE_DIR..."
      if git -C "$CACHE_DIR" fetch --all --tags --quiet && git -C "$CACHE_DIR" reset --hard origin/main --quiet; then
        BOOTSTRAPPED=1
      fi
    elif [ "$BOOTSTRAPPED" -eq 0 ]; then
      echo "-> Cloning Along repository into $CACHE_DIR..."
      mkdir -p "$(dirname "$CACHE_DIR")"
      rm -rf "$CACHE_DIR"
      if git clone --depth 1 "$REPO_URL" "$CACHE_DIR" --quiet; then
        BOOTSTRAPPED=1
      fi
    fi
  fi

  if [ "$BOOTSTRAPPED" -eq 0 ]; then
    echo "-> Fetching Along archive from GitHub ($ARCHIVE_URL)..."
    mkdir -p "$CACHE_DIR"
    TEMP_TAR="$(mktemp 2>/dev/null || echo "/tmp/along-bootstrap.$$.tar.gz")"
    if curl -fsSL "$ARCHIVE_URL" -o "$TEMP_TAR" 2>/dev/null || wget -qO "$TEMP_TAR" "$ARCHIVE_URL" 2>/dev/null; then
      tar -xzf "$TEMP_TAR" --strip-components=1 -C "$CACHE_DIR"
      rm -f "$TEMP_TAR"
      BOOTSTRAPPED=1
    else
      rm -f "$TEMP_TAR"
      echo "-> [Error] Failed to download Along archive." >&2
      exit 1
    fi
  fi

  TARGET_SCRIPT="$CACHE_DIR/install.sh"
  if [ ! -f "$TARGET_SCRIPT" ]; then
    echo "-> [Error] Bootstrapped install script not found at $TARGET_SCRIPT" >&2
    exit 1
  fi

  exec bash "$TARGET_SCRIPT" "$@"
fi

# The engines this installer delegates to. Everything that has to decide something -
# which MCP configuration file a provider really reads, what a previous install put on
# disk - lives in scripts/, not in a string passed to `python3 -c`. See
# [bug--installer-parity-and-destructive-rules-overwrite].
# `command -v` is not enough on Windows: Git Bash finds the Microsoft Store stub
# `python3.exe`, which is on PATH, is not Python, and exits 49 with an advertisement.
# The candidate has to answer `-V` before it counts as an interpreter.
PYTHON=""
for candidate in python3 python; do
  if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -V >/dev/null 2>&1; then
    PYTHON="$candidate"
    break
  fi
done

# Passed to both engines so a run never has to guess where a provider was installed,
# and so a test can point the whole installer at a throwaway directory. A plain array,
# not `mapfile`: macOS still ships bash 3.2, which has no `mapfile`.
if [ -n "$ALONG_ENGINE_DIR" ]; then
  export ALONG_ENGINE_DIR
fi
HOME_ARGS=(
  --user-home "$(dirname "$CLAUDE_HOME")"
  --along-home "$ALONG_HOME"
  --claude-home "$CLAUDE_HOME"
  --codex-home "$CODEX_HOME"
  --opencode-home "$OPENCODE_HOME"
  --antigravity-home "$ANTIGRAVITY_HOME"
  --dsh-home "$DSH_HOME"
  --cursor-home "$CURSOR_HOME"
  --pi-home "$PI_HOME"
)

if [ "$UNINSTALL" -eq 1 ]; then
  echo "-> Uninstalling Along: removing its runtime hooks from the provider settings, then the files the install manifest records."
  if [ -z "$PYTHON" ]; then
    echo "-> [Error] python3 not found; cannot read the install manifest." >&2
    exit 1
  fi
  if ! "$PYTHON" "$SCRIPT_DIR/scripts/install_manifest.py" uninstall "${HOME_ARGS[@]}"; then
    echo "-> [Error] The uninstall is not complete; see the message above. It is safe to run it again." >&2
    exit 1
  fi
  echo "Done. Your own files in the provider homes were left untouched."
  exit 0
fi

if ! command -v uv >/dev/null 2>&1; then
  if [ "$INSTALL_DEPS" -eq 1 ]; then
    echo "-> Installing 'uv' package & Python version manager..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
  else
    echo "-> [Note] 'uv' is recommended for automatic Python/MCP tool management."
    echo "   Install uv:  curl -LsSf https://astral.sh/uv/install.sh | sh"
    echo "   Or run with: ./install.sh --install-deps"
    echo "   Or use mise: mise install"
  fi
else
  echo "-> 'uv' detected: $(command -v uv)"
fi

src="$SCRIPT_DIR/skills"
[ -d "$src" ] || { echo "Source skills folder not found: $src" >&2; exit 1; }

do_claude=0; do_codex=0; do_opencode=0; do_antigravity=0; do_dsh=0; do_cursor=0; do_pi=0
case "$TARGET" in
  claude)      do_claude=1 ;;
  codex)       do_codex=1 ;;
  opencode)    do_opencode=1 ;;
  antigravity) do_antigravity=1 ;;
  dsh)         do_dsh=1 ;;
  cursor)      do_cursor=1 ;;
  pi)          do_pi=1 ;;
  both)        do_claude=1; do_codex=1 ;;
  all)         do_claude=1; do_codex=1; do_opencode=1; do_antigravity=1; do_dsh=1; do_cursor=1; do_pi=1 ;;
  *) echo "invalid --target: $TARGET (claude|codex|opencode|antigravity|dsh|cursor|pi|both|all)" >&2; exit 1 ;;
esac

purge_legacy_skills() {
  local dst="$1/skills"
  if [ -d "$dst" ]; then
    for leg in "${LEGACY_SKILLS[@]}"; do
      rm -rf "$dst/$leg"
    done
  fi
}

install_skillfolders() {  # $1 = tool home dir; installs SKILL.md folders verbatim
  local dst="$1/skills"
  mkdir -p "$dst"
  purge_legacy_skills "$1"
  echo "-> $dst"
  local d name target
  for d in "$src"/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"; target="$dst/$name"; rm -rf "$target"
    if [ "$SYMLINK" -eq 1 ]; then
      ln -s "$(cd "$d" && pwd)" "$target"; echo "   linked  $name"
    else
      cp -r "${d%/}" "$target"; echo "   copied  $name"
    fi
  done
}

install_rulefolders() {
  local rules_src="$SCRIPT_DIR/rules"
  [ -d "$rules_src" ] || return 0
  local dst="${ALONG_ENGINE_DIR:-$ALONG_HOME}/rules"
  mkdir -p "$dst"
  # Copied over, not replaced
  cp -r "$rules_src"/. "$dst/"
  echo "   rules copied -> $dst"
}

install_along_scripts() {
  local along_home="$ALONG_HOME"
  local along_bin="$along_home/bin"
  if [ -n "$ALONG_ENGINE_DIR" ]; then
    along_bin="$ALONG_ENGINE_DIR/bin"
  fi
  mkdir -p "$along_bin"
  local scripts_src="$SCRIPT_DIR/scripts"
  if [ -d "$scripts_src" ]; then
    cp -r "$scripts_src"/*.py "$along_bin/" 2>/dev/null || true
    cp -f "$scripts_src"/along "$scripts_src"/along.cmd "$scripts_src"/along.ps1 "$along_bin/" 2>/dev/null || true
    rm -rf "$along_bin/alongkit"
    cp -r "$scripts_src/alongkit" "$along_bin/alongkit" 2>/dev/null || true
    find "$along_bin" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
    chmod +x "$along_bin/along" 2>/dev/null || true
    local dashboard_src="$SCRIPT_DIR/dashboard"
    if [ -d "$dashboard_src" ]; then
      rm -rf "$along_bin/dashboard"
      cp -r "$dashboard_src" "$along_bin/dashboard" 2>/dev/null || true
      find "$along_bin/dashboard" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
    fi
    echo "-> Along tools installed -> $along_bin"
    case ":$PATH:" in
      *":$along_bin:"*) ;;
      *)
        echo "-> [Note] To run 'along' from anywhere, ensure $along_bin is in your PATH:"
        echo "   export PATH=\"$along_bin:\$PATH\""
        ;;
    esac
  fi
  local cfg_file="$along_home/config.yaml"
  local legacy_cfg="$along_home/config.json"
  local example_cfg="$SCRIPT_DIR/config/along-host-config.example.yaml"
  if [ ! -f "$cfg_file" ] && [ ! -f "$legacy_cfg" ] && [ -f "$example_cfg" ]; then
    cp "$example_cfg" "$cfg_file"
    echo "-> Initialized default Along configuration: $cfg_file"
  fi
}

install_opencode() {  # generate flat commands + place along-init helper
  local cmddir="$OPENCODE_HOME/commands"
  local helper="$OPENCODE_HOME/actdim-along"
  local old_helper="$OPENCODE_HOME/actdim-agents"
  mkdir -p "$cmddir" "$helper"
  rm -rf "$old_helper"

  # Clean legacy commands and the un-namespaced short aliases
  for leg in "${LEGACY_SKILLS[@]}"; do
    rm -f "$cmddir/$leg.md"
  done
  for short in "${SHORT_ALIASES[@]}"; do
    rm -f "$cmddir/$short.md"
  done

  local scripts_src="$SCRIPT_DIR/scripts"
  if [ -d "$scripts_src" ]; then
    cp -r "$scripts_src"/*.py "$helper/" 2>/dev/null || true
    cp -f "$scripts_src"/along "$scripts_src"/along.cmd "$scripts_src"/along.ps1 "$helper/" 2>/dev/null || true
    rm -rf "$helper/alongkit"
    cp -r "$scripts_src/alongkit" "$helper/alongkit" 2>/dev/null || true
    find "$helper/alongkit" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
  fi
  local dashboard_src="$SCRIPT_DIR/dashboard"
  if [ -d "$dashboard_src" ]; then
    rm -rf "$helper/dashboard"
    cp -r "$dashboard_src" "$helper/dashboard" 2>/dev/null || true
    find "$helper/dashboard" -name "__pycache__" -type d -prune -exec rm -rf {} + 2>/dev/null || true
  fi
  [ -f "$src/along-init/protocol.md" ] && cp -f "$src/along-init/protocol.md" "$helper/protocol.md"
  [ -f "$src/along-init/protocol-reference.md" ] && cp -f "$src/along-init/protocol-reference.md" "$helper/protocol-reference.md"

  local d name sk desc out
  for d in "$src"/*/; do
    [ -d "$d" ] || continue
    name="$(basename "$d")"; sk="$d/SKILL.md"; out="$cmddir/$name.md"
    desc="$(awk 'NR==1&&/^---/{f=1;next} f&&/^---/{exit} f&&/^description:/{sub(/^description:[ ]*/,"");print;exit}' "$sk")"
    {
      echo '---'
      printf 'description: "%s"\n' "$desc"
      echo '---'
      echo
      if [ "$name" = "along-init" ]; then
        echo "> OpenCode: helper files live at \`$helper\`. Where the steps below say \"this skill's folder\", use \`$helper\`."
        echo
      fi
      awk 'c>=2{print} /^---[[:space:]]*$/{c++}' "$sk"
    } > "$out"
    echo "   command $name.md"

  done
}

install_along_scripts
install_rulefolders

PROVIDER_ARGS=()
if [ "$do_claude" -eq 1 ]; then
  install_skillfolders "$CLAUDE_HOME"
  PROVIDER_ARGS+=(claude)
fi
if [ "$do_codex" -eq 1 ]; then
  install_skillfolders "$CODEX_HOME"
  PROVIDER_ARGS+=(codex)
fi
if [ "$do_opencode" -eq 1 ]; then
  install_opencode
  PROVIDER_ARGS+=(opencode)
fi
if [ "$do_antigravity" -eq 1 ]; then
  install_skillfolders "$ANTIGRAVITY_HOME"
  PROVIDER_ARGS+=(antigravity)
fi
if [ "$do_dsh" -eq 1 ]; then
  install_skillfolders "$DSH_HOME"
  PROVIDER_ARGS+=(dsh)
fi
if [ "$do_cursor" -eq 1 ]; then
  install_skillfolders "$CURSOR_HOME"
  PROVIDER_ARGS+=(cursor)
fi
if [ "$do_pi" -eq 1 ]; then
  install_skillfolders "$PI_HOME"
  PROVIDER_ARGS+=(pi)
fi

# --- MCP cleanup / optional registration ---
# By default, code-review-graph executes directly as a CLI engine via uvx (ADR-2026-09-27)
# and is not registered as an MCP server. Stale MCP entries are cleaned up by default.
# Passing --register-mcp explicitly opts in to MCP server registration.
if [ -n "$PYTHON" ]; then
  mcp_args=()
  for provider in "${PROVIDER_ARGS[@]}"; do mcp_args+=(--provider "$provider"); done
  if [ "$INCLUDE_UNVERIFIED_MCP" -eq 1 ]; then mcp_args+=(--include-unverified); fi
  if [ "$REGISTER_MCP" -eq 1 ]; then
    echo "-> code-review-graph MCP registration:"
    "$PYTHON" "$SCRIPT_DIR/scripts/configure_mcp.py" "${mcp_args[@]}" \
      --user-home "$(dirname "$CLAUDE_HOME")" --claude-home "$CLAUDE_HOME" \
      --codex-home "$CODEX_HOME" --opencode-home "$OPENCODE_HOME" \
      --antigravity-home "$ANTIGRAVITY_HOME" --dsh-home "$DSH_HOME" \
      --cursor-home "$CURSOR_HOME" --pi-home "$PI_HOME" || true
  else
    echo "-> code-review-graph MCP cleanup (CLI is default):"
    "$PYTHON" "$SCRIPT_DIR/scripts/configure_mcp.py" --clean "${mcp_args[@]}" \
      --user-home "$(dirname "$CLAUDE_HOME")" --claude-home "$CLAUDE_HOME" \
      --codex-home "$CODEX_HOME" --opencode-home "$OPENCODE_HOME" \
      --antigravity-home "$ANTIGRAVITY_HOME" --dsh-home "$DSH_HOME" \
      --cursor-home "$CURSOR_HOME" --pi-home "$PI_HOME" || true
  fi
else
  echo "   (skipped: python3 not found, so no provider configuration was touched)"
fi

# --- Runtime lifecycle hooks, registered globally in the installed providers ---
if [ -n "$PYTHON" ] && [ -f "$SCRIPT_DIR/scripts/along_hook.py" ]; then
  echo "-> Registering global runtime lifecycle hooks..."
  for provider in "${PROVIDER_ARGS[@]}"; do
    target_home=""
    case "$provider" in
      claude)      target_home="$CLAUDE_HOME" ;;
      codex)       target_home="$CODEX_HOME" ;;
      opencode)    target_home="$OPENCODE_HOME" ;;
      antigravity) target_home="$ANTIGRAVITY_HOME" ;;
      dsh)         target_home="$DSH_HOME" ;;
      pi)          target_home="$PI_HOME" ;;
    esac
    if [ -n "$target_home" ]; then
      "$PYTHON" "$SCRIPT_DIR/scripts/along_hook.py" install --runtime "$provider" --global --target-home "$target_home" || true
    fi
  done
  # Global Cursor hooks stay opt-in (along hook install --runtime cursor --global).
  # Only an existing Cursor home is touched here, and only commit attribution is written.
  "$PYTHON" "$SCRIPT_DIR/scripts/along_hook.py" attribution --runtime cursor --cursor-home "$CURSOR_HOME" || true
fi

# --- Install manifest: what was written, and what a previous install left behind ---

# Nothing here deletes a directory. The manifest names the files Along itself wrote, so
# a superseded one can be removed by name and a file the user wrote is never a candidate.
# It is also what `--uninstall` reads.
if [ -n "$PYTHON" ]; then
  manifest_args=(sync --source "$SCRIPT_DIR")
  for provider in "${PROVIDER_ARGS[@]}"; do manifest_args+=(--target "$provider"); done
  "$PYTHON" "$SCRIPT_DIR/scripts/install_manifest.py" "${manifest_args[@]}" \
    "${HOME_ARGS[@]}" || true
else
  echo "-> [Note] python3 not found; no install manifest was written."
  echo "   Run later:  python3 scripts/install_manifest.py sync --source ."
fi

# Migrate this repository's protocol structure, only when asked (--migrate). Installing
# used to migrate whatever repository the installer happened to sit in, and the migration
# engine rewrites front-matter, moves entities and deletes legacy directories. See
# [bug--migration-deletes-destination-without-backup].
if [ -d "$SCRIPT_DIR/.along" ] || [ -d "$SCRIPT_DIR/.agents" ]; then
  if [ -z "$PYTHON" ]; then
    echo "-> [Note] python3 not found; skipping the protocol migration."
  elif [ "$MIGRATE" -eq 1 ]; then
    echo "-> Running the Along protocol migration for this repository..."
    "$PYTHON" "$SCRIPT_DIR/scripts/migrate_protocol.py" "$SCRIPT_DIR" --apply
  else
    echo "-> [Note] This repository carries Along state. Installing does not migrate it."
    echo "   Preview:  python3 scripts/migrate_protocol.py . --dry-run"
    echo "   Apply:    python3 scripts/migrate_protocol.py . --apply   (or re-run the installer with --migrate)"
  fi
fi

echo "Done. Claude/Codex/Antigravity/DSH/Cursor/Pi skills register next session as /along-* (/along-init, /along-update, /along-dash, etc.); OpenCode picks up /commands, and all read AGENTS.md natively."
echo "     MCP cleanup is reported per provider above (CLI execution via uvx is default; --register-mcp to opt in)."
echo "     To remove Along again: ./install.sh --uninstall  (removes its runtime hooks and only what the manifest records)."
