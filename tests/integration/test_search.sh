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

# Phase 2 (doc/18): small regular files read through the borrowed stack buffer.
# Cover the 16 KiB inline capacity boundary, inline LineStore boundary
# (63/64/65 lines) and borrowed BOM stripping.
python3 - "$MM_TMP" <<'PY'
import os, sys
d = sys.argv[1]
def w(name, data):
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
w("small_exact.txt", b"a" * (16384 - 7) + b"needle\n")
w("small_under.txt", b"a" * (16384 - 8) + b"needle\n")
w("small_over.txt", b"a" * (16384 - 6) + b"needle\n")
w("lines63.txt", b"".join(b"x\n" for _ in range(62)) + b"needle\n")
w("lines64.txt", b"".join(b"x\n" for _ in range(63)) + b"needle\n")
w("lines65.txt", b"".join(b"x\n" for _ in range(64)) + b"needle\n")
w("small_bom.txt", b"\xef\xbb\xbfneedle\nline\n")
w("small_utf16.txt", "\ufeffneedle\nline\n".encode("utf-16-le"))
w("small_nonl.txt", b"aa\nneedle")
PY
for mmflag in --no-mmap; do
    for f in small_exact.txt small_under.txt small_over.txt lines63.txt \
             lines64.txt lines65.txt small_bom.txt small_utf16.txt \
             small_nonl.txt; do
        compare_mm "borrowed search $f" "$mmflag" needle "$MM_TMP/$f"
        compare_mm "borrowed context $f" "$mmflag" -C1 -n needle "$MM_TMP/$f"
    done
done

# Phase 3 (doc/18): inline-to-heap spill boundaries for replacement intervals
# (>8 highlights per line), context groups (>32 groups), and multiline
# match/chunk containers (>16 matches and chunks), plus per-line scratch reuse.
python3 - "$MM_TMP" <<'PY'
import os, sys
d = sys.argv[1]
def w(name, data):
    with open(os.path.join(d, name), "wb") as f:
        f.write(data)
w("repl_many.txt", b"needle x " * 12 + b"\n" + b"needle y needle z\n")
w("ctx_many.txt", b"".join(b"needle\n\n\n\n" for _ in range(40)))
w("ml_many.txt", b"".join(b"alpha\nbeta\n" for _ in range(40)))
w("ml_many_ctx.txt", b"".join(b"alpha\nbeta\ngamma\n\ndelta\n" for _ in range(20)))
PY
for f in repl_many.txt; do
    compare_mm "repl color $f" --no-mmap --color=always -r FOO needle "$MM_TMP/$f"
    compare_mm "repl only $f" --no-mmap -o -r '[${0}]' needle "$MM_TMP/$f"
    compare_mm "repl vimgrep $f" --no-mmap --vimgrep -r FOO needle "$MM_TMP/$f"
done
for f in ctx_many.txt; do
    compare_mm "ctx plain $f" --no-mmap -C1 -n needle "$MM_TMP/$f"
    compare_mm "ctx regex $f" --no-mmap -C1 -n 'n[e]edle' "$MM_TMP/$f"
done
for f in ml_many.txt ml_many_ctx.txt; do
    compare_mm "ml plain $f" --no-mmap -U -n alpha "$MM_TMP/$f"
    compare_mm "ml repl $f" --no-mmap -U -r X alpha "$MM_TMP/$f"
    compare_mm "ml ctx $f" --no-mmap -U -C1 -n alpha "$MM_TMP/$f"
done
compare_mm "ml repl only" --no-mmap -U -o -r '[${0}]' alpha "$MM_TMP/ml_many.txt"
compare_mm "ml repl vimgrep" --no-mmap -U --vimgrep -r X alpha "$MM_TMP/ml_many.txt"

echo "PASS: test_search"
