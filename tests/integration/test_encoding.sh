#!/usr/bin/env bash
# Step 11 encoding/BOM/binary integration tests (differential against rg 14.1.0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
export RG_BIN="$BIN"

cd "$ROOT"
python3 "$ROOT/tests/integration/encoding_diff.py"

# Unsupported encoding label must exit 2 with the exact diagnostic.
set +e
OUT="$("$BIN" -E bogus hello tests/corpus/encoding/utf8_bom.txt 2>&1)"
RC=$?
set -e
if [ "$RC" -ne 2 ]; then
    echo "FAIL: unsupported encoding exit code $RC" >&2
    exit 1
fi
if ! printf '%s\n' "$OUT" | grep -q "error parsing flag -E: grep config error: unknown encoding: bogus"; then
    echo "FAIL: unsupported encoding diagnostic: $OUT" >&2
    exit 1
fi

echo "PASS: test_encoding"
