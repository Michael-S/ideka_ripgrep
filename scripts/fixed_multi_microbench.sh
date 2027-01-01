#!/usr/bin/env bash
# doc/25 Phase 0: multi-literal fixed-string tree micro-benchmark and
# byte-parity gate on the 240-file tree/ fixture (~24 KiB per file, 5,110
# matched lines for `-F -e needle_ -e alpha_beta`).
#
# Runs interleaved warm-cache repetitions against the ripgrep 14.1.0 oracle
# and prints median/min/p25 wall times in ms, then verifies byte-identical
# stdout and exit codes against `rg -j1` for the multi-literal modes and
# direct multi-file plain output path.
#
# Usage: scripts/fixed_multi_microbench.sh [--reps N] [--no-parity]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RG="${RG_ORACLE:-/usr/bin/rg}"
BIN="${RG_BIN:-$ROOT/build/main/main}"
FIX="$ROOT/build/bench/fixtures"
REPS=30
PARITY=1

while [ $# -gt 0 ]; do
    case "$1" in
        --reps) REPS="$2"; shift 2 ;;
        --reps=*) REPS="${1#*=}"; shift ;;
        --no-parity) PARITY=0; shift ;;
        *) echo "fixed_multi_microbench.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

if [ ! -d "$FIX/tree" ]; then
    python3 "$ROOT/scripts/gen_bench_fixtures.py" >/dev/null
fi
if [ ! -x "$BIN" ]; then
    "$ROOT/scripts/build.sh" >/dev/null
fi

python3 - "$RG" "$BIN" "$FIX" "$REPS" "$PARITY" <<'PY'
import statistics
import subprocess
import sys
import time

rg, ours, fix, reps, parity = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5] == "1"

MULTI = ["-F", "-e", "needle_", "-e", "alpha_beta"]
WORKLOADS = [
    ("multi_tree", MULTI + ["tree"], 1),
    ("multi_j1", MULTI + ["-j1", "tree"], 1),
    ("multi_j2", MULTI + ["-j2", "tree"], 0),
    ("multi_j4", MULTI + ["-j4", "tree"], 0),
    ("single_needle", ["-F", "needle_", "tree"], 1),
    ("single_alpha", ["-F", "alpha_beta", "tree"], 1),
    ("multi_count", MULTI + ["-c", "tree"], 1),
    ("multi_count_matches", MULTI + ["--count-matches", "tree"], 1),
    ("multi_files", MULTI + ["-l", "tree"], 1),
    ("multi_without", MULTI + ["--files-without-match", "tree"], 1),
    ("multi_quiet", MULTI + ["-q", "tree"], 1),
    ("multi_line_no", MULTI + ["-n", "tree"], 1),
    ("multi_nomatch", ["-F", "-e", "zzz_absent", "-e", "qqq_absent", "tree"], 1),
    ("multi_one_present", ["-F", "-e", "needle_", "-e", "qqq_absent", "tree"], 1),
    ("multi_only", MULTI + ["-o", "tree"], 0),
    ("multi_invert", MULTI + ["-v", "tree"], 0),
    ("multi_context", MULTI + ["-C1", "-n", "tree"], 0),
    ("multi_passthru", MULTI + ["--passthru", "tree"], 0),
    ("multi_max_count", MULTI + ["-m", "5", "tree"], 0),
]

PARITY_CASES = [
    MULTI + ["tree"],
    MULTI + ["-n", "tree"],
    MULTI + ["-c", "tree"],
    MULTI + ["--count-matches", "tree"],
    MULTI + ["-l", "tree"],
    MULTI + ["--files-without-match", "tree"],
    MULTI + ["-q", "tree"],
    MULTI + ["-o", "tree"],
    MULTI + ["-v", "tree"],
    MULTI + ["-C1", "tree"],
    MULTI + ["-C1", "-n", "tree"],
    MULTI + ["--passthru", "tree"],
    MULTI + ["-m", "5", "tree"],
    MULTI + ["--stats", "tree"],
    MULTI + ["--path-separator", "_", "tree"],
    MULTI + ["-n", "--path-separator", "_", "tree"],
    ["-F", "-e", "needle", "-e", "needle_", "tree"],
    ["-F", "-e", "needle_", "-e", "needle_", "tree"],
    ["-F", "-i", "-e", "NEEDLE_", "-e", "alpha_beta", "tree"],
    ["-F", "-w", "-e", "needle_", "-e", "alpha_beta", "tree"],
]


def run_once(binary, args, cwd=fix):
    t0 = time.perf_counter()
    p = subprocess.run([binary] + args, cwd=cwd, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    return (time.perf_counter() - t0) * 1000.0, p.returncode


def run_capture(binary, args, cwd=fix):
    p = subprocess.run([binary] + args, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    return p.returncode, p.stdout, p.stderr


def strip_stats_times(data):
    lines = []
    for line in data.split(b"\n"):
        if b"seconds" in line:
            continue
        lines.append(line)
    return b"\n".join(lines)


failed = False
if parity:
    print("byte-parity gate vs rg -j1:")
    for args in PARITY_CASES:
        rargs = [a for a in args if a not in ("-j1", "-j2", "-j4")]
        rc_r, out_r, _ = run_capture(rg, rargs + ["-j1"])
        rc_o, out_o, _ = run_capture(ours, args)
        if "--stats" in args:
            out_r = strip_stats_times(out_r)
            out_o = strip_stats_times(out_o)
        ok = rc_r == rc_o and out_r == out_o
        if not ok:
            failed = True
        print("  %-6s %s" % ("ok" if ok else "DIFF", " ".join(args)))
    print()

for _, args, _g in WORKLOADS:
    run_once(rg, args)
    run_once(ours, args)

samples = {name: {"rg": [], "our": []} for name, _, _g in WORKLOADS}
for _ in range(reps):
    for name, args, _g in WORKLOADS:
        rg_ms, _ = run_once(rg, args)
        our_ms, _ = run_once(ours, args)
        samples[name]["rg"].append(rg_ms)
        samples[name]["our"].append(our_ms)

print("%-22s %9s %9s %8s %9s %9s %7s" % (
    "workload", "rg_med", "our_med", "ratio", "rg_min", "our_min", "gate"))
print("%-22s %9s %9s %8s %9s %9s %7s" % (
    "--------", "------", "-------", "-----", "------", "-------", "----"))
for name, _args, gate_on in WORKLOADS:
    r = samples[name]["rg"]
    o = samples[name]["our"]
    rm = statistics.median(r)
    om = statistics.median(o)
    ratio = om / rm if rm > 0 else 0.0
    if gate_on:
        gate = "ok" if om <= rm else "SLOW"
        if om > rm:
            failed = True
    else:
        gate = "info"
    print("%-22s %9.2f %9.2f %7.2fx %9.2f %9.2f %7s" % (
        name, rm, om, ratio, min(r), min(o), gate))

print()
if failed:
    print("fixed_multi_microbench.sh: parity or ratio gate failed")
    sys.exit(1)
print("fixed_multi_microbench.sh: parity and ratio gates passed")
PY
