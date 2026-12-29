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

# Phase 17 mmap input: explicit --mmap/--no-mmap and auto-mmap files must match
# rg byte-for-byte, including BOM offsets, UTF-16 transcoding, binary files,
# empty files, directories and missing-path diagnostics.
ORACLE="${RG_ORACLE:-/usr/bin/rg}"
MM_TMP="$(mktemp -d)"
trap 'rm -rf "$MM_TMP"' EXIT
compare_mm() {
    local desc="$1"; shift
    local rs is
    set +e
    "$ORACLE" "$@" >"$MM_TMP/r.out" 2>"$MM_TMP/r.err"; rs=$?
    "$BIN" "$@" >"$MM_TMP/i.out" 2>"$MM_TMP/i.err"; is=$?
    set -e
    if [ "$rs" != "$is" ] || ! cmp -s "$MM_TMP/r.out" "$MM_TMP/i.out" || \
       ! cmp -s "$MM_TMP/r.err" "$MM_TMP/i.err"; then
        echo "FAIL: mmap case $desc (rc rg=$rs idk=$is)" >&2
        diff -u "$MM_TMP/r.out" "$MM_TMP/i.out" >&2 || true
        diff -u "$MM_TMP/r.err" "$MM_TMP/i.err" >&2 || true
        exit 1
    fi
}
for mmflag in --mmap --no-mmap; do
    compare_mm "bom $mmflag" "$mmflag" foo tests/corpus/encoding/utf8_bom.txt
    compare_mm "double bom $mmflag" "$mmflag" foo tests/corpus/encoding/utf8_double_bom.txt
    compare_mm "utf16 $mmflag" "$mmflag" foo tests/corpus/encoding/utf16le_bom.txt
    compare_mm "binary $mmflag" "$mmflag" match tests/corpus/buffer/binary_after.bin
    compare_mm "empty $mmflag" "$mmflag" foo tests/corpus/buffer/empty.txt
    compare_mm "dir $mmflag" "$mmflag" --sort path foo tests/corpus/search
    compare_mm "missing $mmflag" "$mmflag" foo tests/corpus/definitely_missing.txt
done

echo "PASS: test_search"
