#!/usr/bin/env bash
# Phase 2 regression micro-benchmarks: candidate-heavy required-literal
# verification and a UTF-8 Unicode character class, compared with rg.
#
# Usage: scripts/regex_microbench.sh [--reps N]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RG="${RG_ORACLE:-/usr/bin/rg}"
BIN="${RG_BIN:-$ROOT/build/main/main}"
FIX="$ROOT/build/bench/fixtures"
MICRO="$ROOT/build/bench/micro"
REPS=3

while [ $# -gt 0 ]; do
    case "$1" in
        --reps) REPS="$2"; shift 2 ;;
        --reps=*) REPS="${1#*=}"; shift ;;
        *) echo "regex_microbench.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

if [ ! -f "$FIX/bigfile.txt" ]; then
    python3 "$ROOT/scripts/gen_bench_fixtures.py" >/dev/null
fi
if [ ! -x "$BIN" ]; then
    "$ROOT/scripts/build.sh" >/dev/null
fi

mkdir -p "$MICRO"
python3 - "$MICRO/unicode.txt" <<'PY'
import random, sys
out = sys.argv[1]
rng = random.Random(7)
words = ["αλφα", "βητα", "γαμμα", "δελτα", "日本語", "εψιλον"]
with open(out, "w", encoding="utf-8", newline="\n") as f:
    for i in range(120000):
        n = rng.randrange(1000000)
        if i % 53 == 0:
            f.write("needle_%s%d %s\n" % (rng.choice(words), n, rng.choice(words)))
        else:
            f.write("%s %s %d\n" % (rng.choice(words), rng.choice(words), n))
PY

median() {
    sort -n | awk '{ a[NR]=$1 } END { if (NR == 0) { print 0 } else if (NR % 2 == 1) { print a[(NR+1)/2] } else { print (a[NR/2]+a[NR/2+1])/2 } }'
}

measure_ms() {
    local bin="$1"; shift
    local start end
    start="$(date +%s%N)"
    "$bin" "$@" >/dev/null 2>/dev/null || true
    end="$(date +%s%N)"
    echo $(( (end - start) / 1000000 ))
}

run_case() {
    local name="$1"; shift
    local dir="$1"; shift
    local rgv=() ourv=()
    local i
    ( cd "$dir" && "$RG" "$@" >/dev/null 2>/dev/null || true )
    for i in $(seq 1 "$REPS"); do
        rgv+=("$( cd "$dir" && measure_ms "$RG" "$@" )")
        ourv+=("$( cd "$dir" && measure_ms "$BIN" "$@" )")
    done
    local rgm ourm
    rgm=$(printf '%s\n' "${rgv[@]}" | median)
    ourm=$(printf '%s\n' "${ourv[@]}" | median)
    printf "%-22s %8s %8s\n" "$name" "$rgm" "$ourm"
}

printf "%-22s %8s %8s\n" "workload" "rg_ms" "our_ms"
printf "%-22s %8s %8s\n" "--------" "-----" "------"
run_case "regex_candidates" "$FIX" 'needle_[a-z]+[0-9]{99}' bigfile.txt
run_case "unicode_class" "$MICRO" 'needle_[α-ω]+[0-9]+' unicode.txt
