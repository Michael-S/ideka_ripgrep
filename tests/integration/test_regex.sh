#!/usr/bin/env bash
# Integration tests for step 07: differential regex corpus vs rg 14.1.0 and
# CLI invalid-pattern diagnostics.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
DRIVER="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/regex_driver.idk" | tail -n 1)"
MAIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
ORACLE="${RG_ORACLE:-/usr/bin/rg}"

cd "$ROOT"

pass=0
fail=0

if [ ! -x "$ORACLE" ]; then
    echo "FAIL: rg oracle not found at $ORACLE"
    exit 1
fi

echo "== differential corpus vs rg"
DIFF_OUT="$(python3 "$ROOT/tests/integration/regex_diff.py" "$DRIVER" 2>&1)"
DIFF_RC=$?
echo "$DIFF_OUT" | tail -n 1
if [ "$DIFF_RC" -eq 0 ]; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "$DIFF_OUT" | head -n 40
fi

echo "== invalid patterns exit 2 with diagnostics (CLI)"
INVALID=("(" ")" "[a" "a{" "*" "a{2,1}" "\\" "\\q" "[z-a]" "(?=a)" "(?i")
for pat in "${INVALID[@]}"; do
    "$ORACLE" --no-config -e "$pat" /dev/null >/dev/null 2>&1
    RG_RC=$?
    printf 'x' | "$MAIN" --no-config "$pat" >/dev/null 2>"$ROOT/build/regex_cli.err"
    RC=$?
    if [ "$RC" -eq 2 ] && [ "$RG_RC" -eq 2 ] &&
       grep -q "regex parse error" "$ROOT/build/regex_cli.err" &&
       grep -q "error:" "$ROOT/build/regex_cli.err"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL invalid pattern [$pat]: drv_rc=$RC rg_rc=$RG_RC"
        cat "$ROOT/build/regex_cli.err"
    fi
done

echo "== valid patterns compile before the step 09 search stub"
for pat in "a(b|c)*d" "\\w+ [0-9]{2,4}" "café"; do
    printf 'x' | "$MAIN" --no-config "$pat" >/dev/null 2>"$ROOT/build/regex_cli.err"
    RC=$?
    if [ "$RC" -eq 2 ] && ! grep -q "regex parse error" "$ROOT/build/regex_cli.err"; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL valid pattern [$pat] rc=$RC"
        cat "$ROOT/build/regex_cli.err"
    fi
done
# -F treats metacharacters as literals, so '(' is valid in fixed-string mode.
printf 'x' | "$MAIN" --no-config -F '(' >/dev/null 2>"$ROOT/build/regex_cli.err"
RC=$?
if [ "$RC" -eq 2 ] && ! grep -q "regex parse error" "$ROOT/build/regex_cli.err"; then
    pass=$((pass + 1))
else
    fail=$((fail + 1))
    echo "FAIL fixed-string '(' was rejected rc=$RC"
    cat "$ROOT/build/regex_cli.err"
fi
rm -f "$ROOT/build/regex_cli.err"

if [ "$fail" -ne 0 ]; then
    echo "regex tests: $pass passed, $fail failed"
    exit 1
fi
echo "regex tests: $pass passed"
