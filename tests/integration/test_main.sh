#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"

BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"

OUT="$("$BIN")"
if [ "$OUT" != "ideka-rg 0.0.1" ]; then
    echo "FAIL: unexpected no-arg output: $OUT" >&2
    exit 1
fi

OUT="$("$BIN" foo bar)"
EXPECTED=$'ideka-rg 0.0.1\narg: foo\narg: bar'
if [ "$OUT" != "$EXPECTED" ]; then
    echo "FAIL: unexpected arg output:" >&2
    echo "$OUT" >&2
    exit 1
fi

echo "PASS: test_main"
