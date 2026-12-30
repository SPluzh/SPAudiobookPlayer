#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../.." && pwd)"
OUT_PATH="$REPO_ROOT/src/resources/bin/linux/libsp_rnnoise_bridge.so"

mkdir -p "$(dirname "$OUT_PATH")"

gcc -O2 -Wall -Wextra -shared -fPIC \
    "$SCRIPT_DIR/sp_rnnoise_bridge.c" \
    -ldl \
    -o "$OUT_PATH"

echo "Built $OUT_PATH"
