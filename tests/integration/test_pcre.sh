#!/usr/bin/env bash
# Integration tests for step 08: PCRE2 engine differential corpus vs rg -P,
# compile diagnostics, --pcre2-version, default-path isolation and fallback
# when libpcre2 is unavailable.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DRIVER="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/pcre_driver.idk" | tail -n 1)"
MAIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
ORACLE="${RG_ORACLE:-/usr/bin/rg}"

cd "$ROOT"

pass=0
fail=0

if [ ! -x "$ORACLE" ]; then
    echo "FAIL: rg oracle not found at $ORACLE"
    exit 1
fi

echo "== differential corpus vs rg -P"
DIFF_OUT="$(python3 "$ROOT/tests/integration/pcre_diff.py" "$DRIVER" 2>&1)"
DIFF_RC=$?
echo "$DIFF_OUT" | tail -n 1
if [ "$DIFF_RC" -eq 0 ]; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "$DIFF_OUT" | head -n 40
fi

echo "== --pcre2-version matches rg"
"$MAIN" --no-config --pcre2-version >"$ROOT/build/pcre_main.out" 2>&1
M_RC=$?
"$ORACLE" --no-config --pcre2-version >"$ROOT/build/pcre_rg.out" 2>&1
O_RC=$?
if [ "$M_RC" -eq 0 ] && [ "$O_RC" -eq 0 ] &&
   diff -q "$ROOT/build/pcre_main.out" "$ROOT/build/pcre_rg.out" >/dev/null; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL --pcre2-version: main_rc=$M_RC rg_rc=$O_RC"
    cat "$ROOT/build/pcre_main.out"
    cat "$ROOT/build/pcre_rg.out"
fi

echo "== compile diagnostics match rg (exit 2, exact stderr)"
check_err() {
    "$MAIN" --no-config "$@" >/dev/null 2>"$ROOT/build/pcre_main.err"
    M_RC=$?
    "$ORACLE" --no-config "$@" >/dev/null 2>"$ROOT/build/pcre_rg.err"
    O_RC=$?
    if [ "$M_RC" -eq 2 ] && [ "$O_RC" -eq 2 ] &&
       diff -q "$ROOT/build/pcre_main.err" "$ROOT/build/pcre_rg.err" >/dev/null; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL diagnostics [$*]: main_rc=$M_RC rg_rc=$O_RC"
        echo "  main: $(cat "$ROOT/build/pcre_main.err")"
        echo "  rg:   $(cat "$ROOT/build/pcre_rg.err")"
    fi
}
check_err -P '(' /dev/null
check_err -P ')' /dev/null
check_err -P '[a' /dev/null
check_err -P '*' /dev/null
check_err -P '\p{Foo}' /dev/null
check_err -P '(?<x>a)(?<x>b)' /dev/null
check_err -P '(?i' /dev/null
check_err -P '(?<=a' /dev/null
check_err -P 'a**' /dev/null
check_err -P 'a{2,1}' /dev/null
check_err -P -w '(' /dev/null
check_err -P -x '(' /dev/null
check_err -P -w -x '(' /dev/null
check_err -P --crlf '(' /dev/null
check_err -P -e '(' -e 'b' /dev/null
check_err -P -e 'abc' -e '(' /dev/null
check_err -P -i '(' /dev/null

echo "== -P accepts PCRE2-only patterns (fails later at step 09 stub only)"
for pat in '(a)\1' 'foo(?=bar)' '(?<=foo)bar' '\p{Lu}+' '(?>a+)b' '(?<n>a)' '\w+\K=\w+'; do
    printf 'x' | "$MAIN" --no-config -P -e "$pat" >/dev/null 2>"$ROOT/build/pcre_main.err"
    RC=$?
    if [ "$RC" -eq 2 ] && ! grep -q "PCRE2\|regex parse error" "$ROOT/build/pcre_main.err"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL -P pattern [$pat] rc=$RC"
        cat "$ROOT/build/pcre_main.err"
    fi
done

echo "== flag combinations compile cleanly"
for args in "-i abc" "-S abc" "-w foo" "-x abc" "-F (a)" "--no-unicode \w" \
            "--pcre2-unicode \w" "--no-unicode --pcre2-unicode \w" \
            "--pcre2-unicode --no-unicode \w" "-U --multiline-dotall a.b" \
            "--crlf a\$" "-U a\nb"; do
    printf 'x' | "$MAIN" --no-config -P $args >/dev/null 2>"$ROOT/build/pcre_main.err"
    RC=$?
    if [ "$RC" -eq 2 ] && ! grep -q "PCRE2\|regex parse error" "$ROOT/build/pcre_main.err"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL flags [-P $args] rc=$RC"
        cat "$ROOT/build/pcre_main.err"
    fi
done

echo "== default path never invokes PCRE2"
printf 'x' | IDEKA_RG_PCRE2_LIB=/nonexistent/libpcre2-8.so.0 "$MAIN" --no-config 'abc' \
    >/dev/null 2>"$ROOT/build/pcre_main.err"
RC=$?
if [ "$RC" -eq 2 ] && ! grep -q "PCRE2: could not load" "$ROOT/build/pcre_main.err"; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL default path touched PCRE2 rc=$RC"
    cat "$ROOT/build/pcre_main.err"
fi
# A PCRE2-only pattern on the default path is still rejected by the default
# engine (not by PCRE2), even when libpcre2 cannot be loaded.
printf 'x' | IDEKA_RG_PCRE2_LIB=/nonexistent/libpcre2-8.so.0 "$MAIN" --no-config '(?<=a)b' \
    >/dev/null 2>"$ROOT/build/pcre_main.err"
RC=$?
if [ "$RC" -eq 2 ] && grep -q "regex parse error" "$ROOT/build/pcre_main.err" &&
   ! grep -q "PCRE2" "$ROOT/build/pcre_main.err"; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL default path should reject lookbehind without PCRE2 rc=$RC"
    cat "$ROOT/build/pcre_main.err"
fi

echo "== clear error when libpcre2 is unavailable"
printf 'x' | IDEKA_RG_PCRE2_LIB=/nonexistent/libpcre2-8.so.0 "$MAIN" --no-config -P 'abc' \
    >/dev/null 2>"$ROOT/build/pcre_main.err"
RC=$?
if [ "$RC" -eq 2 ] && grep -q "PCRE2: could not load libpcre2-8.so.0" "$ROOT/build/pcre_main.err"; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL missing-library -P rc=$RC"
    cat "$ROOT/build/pcre_main.err"
fi
IDEKA_RG_PCRE2_LIB=/nonexistent/libpcre2-8.so.0 "$MAIN" --no-config --pcre2-version \
    >/dev/null 2>"$ROOT/build/pcre_main.err"
RC=$?
if [ "$RC" -eq 2 ] && grep -q "PCRE2: could not load libpcre2-8.so.0" "$ROOT/build/pcre_main.err"; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL missing-library --pcre2-version rc=$RC"
    cat "$ROOT/build/pcre_main.err"
fi

rm -f "$ROOT/build/pcre_main.out" "$ROOT/build/pcre_rg.out" \
      "$ROOT/build/pcre_main.err" "$ROOT/build/pcre_rg.err"

if [ "$fail" -ne 0 ]; then
    echo "pcre2 tests: $pass passed, $fail failed"
    exit 1
fi
echo "pcre2 tests: $pass passed"
