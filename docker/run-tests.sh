#!/usr/bin/env bash
# Run the Along test suite on Linux from a mounted checkout, without touching the checkout.
#
# Meant for a throwaway container with bash, tar, Python 3.11+ and access to PyPI. A clean
# image is the closest to CI (no agent runtime CLIs, no uv, no Along install):
#
#   docker run --rm -v "<checkout>:/src:ro" python:3.12-slim bash /src/docker/run-tests.sh -q
#
# git is installed with apt-get when the image lacks it and the container runs as root.
#
# Arguments are passed to .along/scripts/test.py (test files, -q, -k <pattern>, ...).
#
# The checkout is copied to a scratch folder (no .git, node_modules, virtual environments,
# worktrees or session state), a throwaway git repository is made there, the test dependencies
# of CI (.github/workflows/tests.yml) go into a virtual environment, and the suite runs there.
#
# Environment:
#   ALONG_TEST_SRC   checkout to test (default: the parent folder of this script)
#   ALONG_TEST_KEEP  set to 1 to keep the scratch folder and print its path
set -euo pipefail

SRC="${ALONG_TEST_SRC:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}"
if [ ! -f "$SRC/.along/scripts/test.py" ]; then
    echo "run-tests.sh: no Along checkout at $SRC" >&2
    exit 2
fi

PYTHON="$(command -v python3 || command -v python || true)"
if [ -z "$PYTHON" ]; then
    echo "run-tests.sh: python3 not found" >&2
    exit 2
fi

if ! command -v git >/dev/null 2>&1; then
    # A bare Python image has no git; a throwaway container run as root may add it.
    if [ "$(id -u)" = "0" ] && command -v apt-get >/dev/null 2>&1; then
        echo "run-tests.sh: installing git" >&2
        apt-get update -qq >/dev/null
        DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends git >/dev/null 2>&1
    else
        echo "run-tests.sh: git not found" >&2
        exit 2
    fi
fi

WORK="$(mktemp -d "${TMPDIR:-/tmp}/along-linux-run-XXXXXX")"
cleanup() {
    if [ "${ALONG_TEST_KEEP:-}" = "1" ]; then
        echo "run-tests.sh: kept $WORK" >&2
    else
        rm -rf "$WORK"
    fi
}
trap cleanup EXIT

echo "run-tests.sh: copying $SRC" >&2
mkdir -p "$WORK/repo"
tar -C "$SRC" \
    --exclude=./.git \
    --exclude=node_modules \
    --exclude=.venv \
    --exclude=venv \
    --exclude=__pycache__ \
    --exclude=.pytest_cache \
    --exclude=./.along/worktrees \
    --exclude=./.along/.session \
    --exclude=./.along/.migration-backup \
    -cf - . | tar -C "$WORK/repo" -xf -

cd "$WORK/repo"
git init -q
git -c user.name=along-test -c user.email=along-test@localhost add -A
git -c user.name=along-test -c user.email=along-test@localhost commit -q -m "test snapshot"

echo "run-tests.sh: installing test dependencies" >&2
"$PYTHON" -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install --quiet --disable-pip-version-check \
    "ruamel.yaml>=0.18" "fastapi>=0.110.0" "uvicorn>=0.28.0" \
    "pydantic>=2.0.0" "rich>=13.0.0" \
    "pytest>=7.0.0" "pytest-xdist>=3.5.0"

echo "run-tests.sh: $("$WORK/venv/bin/python" --version), $(git --version)" >&2
export PYTHONUTF8=1
# As under `uv run` in CI: scripts the tests start (install.sh) find this interpreter first.
export VIRTUAL_ENV="$WORK/venv"
export PATH="$WORK/venv/bin:$PATH"
python .along/scripts/test.py "$@"
