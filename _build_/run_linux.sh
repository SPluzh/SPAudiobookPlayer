#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"

if [ -d "$REPO_ROOT/.venv" ]; then
    # shellcheck disable=SC1091
    source "$REPO_ROOT/.venv/bin/activate"
fi

if [ -z "${DISPLAY:-}" ]; then
    for sock in /tmp/.X11-unix/X*; do
        if [ -S "$sock" ]; then
            DISPLAY=":${sock##*X}"
            break
        fi
    done
    export DISPLAY="${DISPLAY:-:1}"
else
    export DISPLAY
fi
cd "$REPO_ROOT"
exec python3 src/main.py "$@"
