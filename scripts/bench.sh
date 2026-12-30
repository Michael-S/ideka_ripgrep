#!/usr/bin/env bash
# Step 14 benchmark harness: reproducible fixtures + wall/RSS comparison
# against the ripgrep 14.1.0 oracle at /usr/bin/rg.
#
# Usage:
#   scripts/bench.sh [--reps N] [--gate] [--rg-only] [--bin-only]
#
# Fixtures are generated once under build/bench/fixtures by
# scripts/gen_bench_fixtures.py (deterministic seed). Each workload runs one
# warmup then N timed repetitions; the median wall time and peak RSS are
# reported per binary. --gate fails if our binary exceeds the documented
# ratio limits on any workload (documented in doc/performance.md).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RG="${RG_ORACLE:-/usr/bin/rg}"
BIN="${RG_BIN:-$ROOT/build/main/main}"
FIX="$ROOT/build/bench/fixtures"
REPS=3
GATE=0
RUN_RG=1
RUN_BIN=1

while [ $# -gt 0 ]; do
    case "$1" in
        --reps) REPS="$2"; shift 2 ;;
        --reps=*) REPS="${1#*=}"; shift ;;
        --gate) GATE=1; shift ;;
        --rg-only) RUN_BIN=0; shift ;;
        --bin-only) RUN_RG=0; shift ;;
        *) echo "bench.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

# Ratio gates (ours / rg wall clock) for the "--gate" regression check.
# Generous limits for the first parallel/literal pass so noisy CI machines
# do not flake; see doc/performance.md for measured ratios and gaps.
GATE_LITERAL=5.0
GATE_REGEX=8.0
GATE_FIXED=5.0
GATE_OTHER=8.0

if [ ! -d "$FIX" ] || [ "${BENCH_REGEN:-0}" = "1" ]; then
    python3 "$ROOT/scripts/gen_bench_fixtures.py"
fi

if [ ! -x "$BIN" ]; then
    "$ROOT/scripts/build.sh" >/dev/null
fi

median() {
    # reads numbers on stdin, prints median
    sort -n | awk '{ a[NR]=$1 } END { if (NR==0) { print 0 } else if (NR%2==1) { printf "%.0f\n", a[(NR+1)/2] } else { printf "%.0f\n", (a[NR/2]+a[NR/2+1])/2 } }'
}

measure_wall_ns() {
    # $1 = binary; remaining = args. Prints elapsed nanoseconds (stdout to /dev/null).
    local bin="$1"; shift
    local start end
    start="$(date +%s%N)"
    "$bin" "$@" >/dev/null 2>/dev/null || true
    end="$(date +%s%N)"
    echo $((end - start))
}

measure_rss_kb() {
    local bin="$1"; shift
    local f
    f="$(mktemp)"
    /usr/bin/time -f '%M' -o "$f" "$bin" "$@" >/dev/null 2>/dev/null || true
    tail -n 1 "$f" | tr -dc '0-9'
    rm -f "$f"
}

# name|gate_class|args...
WORKLOADS=(
    "literal_big|literal|needle_token bigfile.txt"
    "literal_tree|literal|needle_token tree"
    "fixed_big|fixed|-F needle_token bigfile.txt"
    "fixed_multi_tree|fixed|-F -e needle_ -e alpha_beta tree"
    "fixed_sel_big|fixed|-F -e needle_token -e alpha_beta -e needle_ -e alpha_be -e needle_tok -e alpha_bet bigfile.txt"
    "regex_alt_big|regex|(needle_token[0-9]+|alpha_beta|needle_[a-z]+[0-9]{2,}) bigfile.txt"
    "regex_mid_big|regex|[a-z]+_[a-z]+[0-9]+ bigfile.txt"
    "regex_big|regex|needle_[a-z]+[0-9]+ bigfile.txt"
    "regex_tree|regex|needle_[a-z]+[0-9]+ tree"
    "invert_big|other|-v needle_token bigfile.txt"
    "invert_count_big|other|-v -c needle_token bigfile.txt"
    "context_big|other|-C1 -n needle_token bigfile.txt"
    "nomatch_big|other|zzz_no_such_token bigfile.txt"
    "ignore_tree|other|needle_token ignoretree"
    "binary_big|other|-a needle_token binary.dat"
    "compressed_tree|other|-z needle_token compressed"
)

# Fixture paths in WORKLOADS are relative to the fixture root.
cd "$FIX"

echo "fixtures: $FIX"
echo "binary:   $BIN"
echo "oracle:   $RG"
echo

if [ "$RUN_RG" = "1" ]; then
    "$RG" --version | head -n 1
fi
if [ "$RUN_BIN" = "1" ]; then
    "$BIN" --version | head -n 1 | sed 's/^/ideka: /'
fi
echo

printf "%-18s %10s %10s %8s %10s %10s %8s\n" \
    "workload" "rg_ms" "our_ms" "ratio" "rg_rss_kb" "our_rss_kb" "gate"
printf "%-18s %10s %10s %8s %10s %10s %8s\n" \
    "---------" "-----" "------" "-----" "--------" "---------" "----"

FAILED=0
RATIO_LOG_SUM=0
RATIO_COUNT=0
for w in "${WORKLOADS[@]}"; do
    IFS='|' read -r name gate_class argstr <<< "$w"
    # shellcheck disable=SC2206
    args=($argstr)

    rg_ms=0; our_ms=0; rg_rss=0; our_rss=0; ratio=0
    if [ "$RUN_RG" = "1" ]; then
        "$RG" "${args[@]}" >/dev/null 2>/dev/null || true  # warmup
        vals=()
        for _ in $(seq 1 "$REPS"); do
            vals+=($(measure_wall_ns "$RG" "${args[@]}"))
        done
        rg_ns=$(printf '%s\n' "${vals[@]}" | median)
        rg_ms=$((rg_ns / 1000000))
        rg_rss=$(measure_rss_kb "$RG" "${args[@]}")
    fi
    if [ "$RUN_BIN" = "1" ]; then
        "$BIN" "${args[@]}" >/dev/null 2>/dev/null || true  # warmup
        vals=()
        for _ in $(seq 1 "$REPS"); do
            vals+=($(measure_wall_ns "$BIN" "${args[@]}"))
        done
        our_ns=$(printf '%s\n' "${vals[@]}" | median)
        our_ms=$((our_ns / 1000000))
        our_rss=$(measure_rss_kb "$BIN" "${args[@]}")
    fi

    if [ "$RUN_RG" = "1" ] && [ "$RUN_BIN" = "1" ]; then
        if [ "$rg_ns" -le 0 ]; then rg_ns=1; fi
        ratio=$(awk -v a="$our_ns" -v b="$rg_ns" 'BEGIN { printf "%.2f", a / b }')
        RATIO_LOG_SUM=$(awk -v s="$RATIO_LOG_SUM" -v a="$our_ns" -v b="$rg_ns" 'BEGIN { printf "%.12f", s + log(a / b) }')
        RATIO_COUNT=$((RATIO_COUNT + 1))
    fi

    case "$gate_class" in
        literal) limit="$GATE_LITERAL" ;;
        regex) limit="$GATE_REGEX" ;;
        fixed) limit="$GATE_FIXED" ;;
        *) limit="$GATE_OTHER" ;;
    esac
    gate_out="ok"
    if [ "$RUN_RG" = "1" ] && [ "$RUN_BIN" = "1" ]; then
        if awk -v r="$ratio" -v l="$limit" 'BEGIN { exit !(r > l) }'; then
            gate_out="FAIL>${limit}x"
            FAILED=1
        fi
    else
        gate_out="-"
    fi

    printf "%-18s %10s %10s %8s %10s %10s %8s\n" \
        "$name" "$rg_ms" "$our_ms" "$ratio" "$rg_rss" "$our_rss" "$gate_out"
done

echo
if [ "$RATIO_COUNT" -gt 0 ]; then
    geomean=$(awk -v s="$RATIO_LOG_SUM" -v n="$RATIO_COUNT" 'BEGIN { printf "%.2f", exp(s / n) }')
    echo "Geometric mean ratio across the $RATIO_COUNT workloads: ${geomean}x."
    echo
fi
if [ "$GATE" = "1" ] && [ "$FAILED" != "0" ]; then
    echo "bench.sh: performance gate failed" >&2
    exit 1
fi
if [ "$GATE" = "1" ]; then
    echo "bench.sh: performance gates passed"
fi
