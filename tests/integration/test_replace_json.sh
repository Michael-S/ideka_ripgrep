#!/usr/bin/env bash
# Step 13 replacement and JSON integration tests (differential against rg 14.1.0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
export RG_BIN="$BIN"

cd "$ROOT"
python3 "$ROOT/tests/integration/replace_diff.py"
python3 "$ROOT/tests/integration/json_diff.py"

echo "PASS: test_replace_json"
