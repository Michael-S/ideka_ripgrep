#!/usr/bin/env bash
# Integration tests for step 06: streaming line reader, binary detection
# (compared with rg 14.1.0) and bounded-memory repeated scans.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DRIVER="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/buffer_scan_driver.idk" | tail -n 1)"
ORACLE="${RG_ORACLE:-/usr/bin/rg}"
FIXTURE="$ROOT/tests/corpus/buffer"
TMPDIR_LOCAL="$(mktemp -d)"
trap 'chmod -R u+rwx "$TMPDIR_LOCAL" 2>/dev/null || true; rm -rf "$TMPDIR_LOCAL"' EXIT

cd "$ROOT"

pass=0
fail=0

ok() {
    pass=$((pass + 1))
}

bad() {
    fail=$((fail + 1))
    echo "FAIL $1"
    shift
    if [ "$#" -gt 0 ]; then printf '%s\n' "$@"; fi
}

echo "== binary detection vs rg on fixture files"

# For binary fixture files with a match, rg's default, --binary and --text
# behavior must agree with the LineReader policy and message text.
for f in binary_early.bin binary_after.bin; do
    for flag in "" "--binary"; do
        "$ORACLE" $flag match "$FIXTURE/$f" >"$TMPDIR_LOCAL/rg.out" 2>"$TMPDIR_LOCAL/rg.err"
        "$DRIVER" $flag "$FIXTURE/$f" >"$TMPDIR_LOCAL/drv.out"
        rg_msg="$(cat "$TMPDIR_LOCAL/rg.out")"
        drv_status="$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")"
        drv_off="$(sed -n '2p' "$TMPDIR_LOCAL/drv.out")"
        drv_msg="$(sed -n '3p' "$TMPDIR_LOCAL/drv.out")"
        if [ "$drv_status" = "binary" ] && [ "$drv_msg" = "$rg_msg" ]; then
            ok
        else
            bad "binary $f ${flag:-default}" "rg: $rg_msg" "drv: $drv_status / $drv_off / $drv_msg"
        fi
    done

    "$ORACLE" --text match "$FIXTURE/$f" >"$TMPDIR_LOCAL/rg.out" 2>"$TMPDIR_LOCAL/rg.err"
    "$DRIVER" --text "$FIXTURE/$f" >"$TMPDIR_LOCAL/drv.out"
    if [ "$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")" = "text" ] && grep -q 'match' "$TMPDIR_LOCAL/rg.out"; then
        ok
    else
        bad "binary text $f" "drv: $(cat "$TMPDIR_LOCAL/drv.out")" "rg: $(cat "$TMPDIR_LOCAL/rg.out")"
    fi
done

# Known NUL offsets from the fixtures.
"$DRIVER" "$FIXTURE/binary_early.bin" >"$TMPDIR_LOCAL/drv.out"
offset="$(sed -n '2p' "$TMPDIR_LOCAL/drv.out")"
if [ "$offset" = "3" ]; then ok; else bad "early offset" "got $offset"; fi
"$DRIVER" "$FIXTURE/binary_after.bin" >"$TMPDIR_LOCAL/drv.out"
offset="$(sed -n '2p' "$TMPDIR_LOCAL/drv.out")"
if [ "$offset" = "9" ]; then ok; else bad "after offset" "got $offset"; fi

# Text file must not be flagged.
"$DRIVER" "$FIXTURE/text.txt" >"$TMPDIR_LOCAL/drv.out"
if [ "$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")" = "text" ]; then ok; else bad "text file flagged binary" "$(cat "$TMPDIR_LOCAL/drv.out")"; fi

# --null-data must not flag NULs as binary.
"$DRIVER" --null-data "$FIXTURE/nulls.bin" >"$TMPDIR_LOCAL/drv.out"
if [ "$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")" = "text" ]; then ok; else bad "null-data flagged binary" "$(cat "$TMPDIR_LOCAL/drv.out")"; fi

echo "== stdin handling"
"$DRIVER" --stdin <"$FIXTURE/no_trailing_nl.txt" >"$TMPDIR_LOCAL/drv.out"
if [ "$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")" = "text" ]; then ok; else bad "stdin text" "$(cat "$TMPDIR_LOCAL/drv.out")"; fi
printf 'abc\0def\nmatch\n' | "$DRIVER" --stdin >"$TMPDIR_LOCAL/drv.out"
if [ "$(sed -n '1p' "$TMPDIR_LOCAL/drv.out")" = "binary" ] && [ "$(sed -n '2p' "$TMPDIR_LOCAL/drv.out")" = "3" ]; then
    ok
else
    bad "stdin binary" "$(cat "$TMPDIR_LOCAL/drv.out")"
fi

echo "== memory use under repeated scans"
BIG="$TMPDIR_LOCAL/big.txt"
{
    dd if=/dev/zero bs=1M count=2 2>/dev/null | tr '\0' 'x'
    printf '\n'
    i=0
    while [ $i -lt 1000 ]; do
        i=$((i + 1))
        printf 'line %d\n' "$i"
    done
} >"$BIG"
/usr/bin/time -f '%M' -o "$TMPDIR_LOCAL/rss.txt" \
    "$DRIVER" --repeat=20 "$BIG" >"$TMPDIR_LOCAL/drv.out" 2>"$TMPDIR_LOCAL/time.err"
rss="$(cat "$TMPDIR_LOCAL/rss.txt")"
lines="$(sed -n '/^lines$/{n;p;q}' "$TMPDIR_LOCAL/drv.out")"
# 1 long line + 1000 short lines, repeated 20 times.
if [ "$lines" = "20020" ]; then ok; else bad "repeat line count" "got $lines"; fi
if [ "$rss" -lt 32768 ]; then
    ok
else
    bad "memory bound" "max RSS ${rss} KiB exceeds 32 MiB"
fi
echo "max RSS for 20 scans of 2 MiB line file: ${rss} KiB"

if [ "$fail" -ne 0 ]; then
    echo "buffer tests: $pass passed, $fail failed"
    exit 1
fi
echo "buffer tests: $pass passed"
