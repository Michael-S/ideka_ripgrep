#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"

OUT="$("$BIN" --version)"
case "$OUT" in
    *"ideka-rg"*) ;;
    *) echo "FAIL: --version output: $OUT" >&2; exit 1 ;;
esac

echo "PASS: test_main"
