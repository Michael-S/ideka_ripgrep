#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "== unit =="
UNIT_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/smoke_test.idk" | tail -n 1)"
"$UNIT_BIN"

echo "== integration =="
bash "$ROOT/tests/integration/test_main.sh"

echo "All tests passed."
