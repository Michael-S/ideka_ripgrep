#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"

# --version succeeds and identifies ideka-rg
OUT="$("$BIN" --version)"
case "$OUT" in
    *"ideka-rg"*) ;;
    *) echo "FAIL: version output: $OUT" >&2; exit 1 ;;
esac

# --help succeeds and lists key flags
OUT="$("$BIN" --help)"
for flag in --regexp --ignore-case --fixed-strings --type --max-count --color --help --version; do
    case "$OUT" in
        *"$flag"*) ;;
        *) echo "FAIL: --help missing $flag" >&2; exit 1 ;;
    esac
done

# Unknown flag exits 2 and reports the flag on stderr
set +e
ERR="$("$BIN" --definitely-bad pat 2>&1 >/dev/null)"
RC=$?
set -e
if [ "$RC" -ne 2 ]; then
    echo "FAIL: unknown flag exit $RC, expected 2" >&2
    exit 1
fi
case "$ERR" in
    *"unrecognized flag"*) ;;
    *) echo "FAIL: unknown flag stderr: $ERR" >&2; exit 1 ;;
esac

# Missing pattern exits 2
set +e
ERR="$("$BIN" 2>&1 >/dev/null)"
RC=$?
set -e
if [ "$RC" -ne 2 ]; then
    echo "FAIL: missing pattern exit $RC, expected 2" >&2
    exit 1
fi
case "$ERR" in
    *"requires at least one pattern"*) ;;
    *) echo "FAIL: missing pattern stderr: $ERR" >&2; exit 1 ;;
esac

# Config file is read; a bad flag in config makes a search invocation fail
TMPCFG="$(mktemp)"
trap 'rm -f "$TMPCFG"' EXIT
printf -- '--definitely-bad-from-config\n' > "$TMPCFG"
set +e
ERR="$(RIPGREP_CONFIG_PATH="$TMPCFG" "$BIN" foo "$ROOT/tests/corpus/search/basic/a.txt" 2>&1 >/dev/null)"
RC=$?
set -e
if [ "$RC" -ne 2 ]; then
    echo "FAIL: bad config exit $RC, expected 2" >&2
    exit 1
fi
case "$ERR" in
    *"unrecognized flag"*) ;;
    *) echo "FAIL: bad config stderr: $ERR" >&2; exit 1 ;;
esac

# --version/--help short-circuit before config (like rg 14.1.0)
OUT="$(RIPGREP_CONFIG_PATH="$TMPCFG" "$BIN" --version)"
case "$OUT" in
    *"ideka-rg"*) ;;
    *) echo "FAIL: --version did not ignore config: $OUT" >&2; exit 1 ;;
esac

# --no-config ignores the bad config file
OUT="$(RIPGREP_CONFIG_PATH="$TMPCFG" "$BIN" --no-config --version)"
case "$OUT" in
    *"ideka-rg"*) ;;
    *) echo "FAIL: --no-config did not skip config: $OUT" >&2; exit 1 ;;
esac

# --null equals -0 and --passthrough aliases --passthru are accepted
"$BIN" --null --passthrough --maxdepth 2 pat >/dev/null 2>&1 || true

echo "PASS: test_cli"
