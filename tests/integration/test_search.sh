#!/usr/bin/env bash
# Step 09 search pipeline integration tests (differential against rg 14.1.0).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
export RG_BIN="$BIN"

cd "$ROOT"
python3 "$ROOT/tests/integration/search_diff.py"

# Basic CLI smoke checks that do not need the oracle.
"$BIN" foo tests/corpus/search/basic/a.txt >/dev/null || {
    echo "FAIL: basic match did not exit 0" >&2; exit 1; }
if "$BIN" zzz tests/corpus/search/basic/a.txt >/dev/null; then
    echo "FAIL: no-match search exited 0" >&2; exit 1
fi
if "$BIN" </dev/null >/dev/null 2>"$ROOT/build/search_cli.err"; then
    echo "FAIL: missing pattern exited 0" >&2; exit 1
fi
grep -q "requires at least one pattern" "$ROOT/build/search_cli.err" || {
    echo "FAIL: missing pattern diagnostic" >&2; exit 1; }

echo "PASS: test_search"
