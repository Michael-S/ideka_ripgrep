#!/usr/bin/env bash
# doc/24 Phase 0: fixed-string micro-benchmark and byte-parity gate on the
# 35 MiB bigfile.txt fixture (400,000 lines, 7,421 matches).
#
# Runs interleaved warm-cache repetitions of the literal fast paths against
# the ripgrep 14.1.0 oracle and prints median/min wall times in ms, then
# verifies that stdout and exit codes are byte-identical to `rg -j1` for the
# modes that must stay untouched (JSON, replacement, color, multiline,
# compressed, stdin, explicit encoding are covered by the full differential
# suite, not by this script).
#
# Usage: scripts/fixed_microbench.sh [--reps N] [--no-parity]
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
        *) echo "fixed_microbench.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

if [ ! -f "$FIX/bigfile.txt" ]; then
    python3 "$ROOT/scripts/gen_bench_fixtures.py" >/dev/null
fi
if [ ! -x "$BIN" ]; then
    "$ROOT/scripts/build.sh" >/dev/null
fi

python3 - "$RG" "$BIN" "$FIX" "$REPS" "$PARITY" <<'PY'
import os
import statistics
import subprocess
import sys
import time

rg, ours, fix, reps, parity = sys.argv[1], sys.argv[2], sys.argv[3], int(sys.argv[4]), sys.argv[5] == "1"
cwd = fix

# (name, args, gate) - gate=1 enforces ours <= rg; other modes are reported
# for information (e.g. --passthru is not part of the doc/24 target set).
WORKLOADS = [
    ("fixed", ["-F", "needle_token", "bigfile.txt"], 1),
    ("fixed_count", ["-F", "-c", "needle_token", "bigfile.txt"], 1),
    ("fixed_files", ["-F", "-l", "needle_token", "bigfile.txt"], 1),
    ("fixed_without", ["-F", "--files-without-match", "needle_token", "bigfile.txt"], 1),
    ("fixed_quiet", ["-F", "-q", "needle_token", "bigfile.txt"], 1),
    ("fixed_nomatch", ["-F", "zzz_no_such_token", "bigfile.txt"], 1),
    ("fixed_j1", ["-F", "-j1", "needle_token", "bigfile.txt"], 1),
    ("fixed_line_no", ["-F", "-n", "needle_token", "bigfile.txt"], 1),
    ("fixed_context_n", ["-F", "-C1", "-n", "needle_token", "bigfile.txt"], 1),
    ("fixed_only", ["-F", "-o", "needle_token", "bigfile.txt"], 0),
    ("fixed_invert", ["-F", "-v", "needle_token", "bigfile.txt"], 0),
    ("fixed_count_matches", ["-F", "--count-matches", "needle_token", "bigfile.txt"], 1),
    ("fixed_passthru", ["-F", "--passthru", "needle_token", "bigfile.txt"], 0),
]

PARITY_CASES = [
    ["-F", "needle_token", "bigfile.txt"],
    ["-F", "-n", "needle_token", "bigfile.txt"],
    ["-F", "-c", "needle_token", "bigfile.txt"],
    ["-F", "-l", "needle_token", "bigfile.txt"],
    ["-F", "--files-without-match", "needle_token", "bigfile.txt"],
    ["-F", "-o", "needle_token", "bigfile.txt"],
    ["-F", "-v", "needle_token", "bigfile.txt"],
    ["-F", "-C1", "needle_token", "bigfile.txt"],
    ["-F", "-C1", "-n", "needle_token", "bigfile.txt"],
    ["-F", "--count-matches", "needle_token", "bigfile.txt"],
    ["-F", "--passthru", "needle_token", "bigfile.txt"],
    ["-F", "-q", "needle_token", "bigfile.txt"],
    ["-F", "-j1", "-n", "needle_token", "bigfile.txt"],
    ["-F", "-e", "needle_token", "-e", "alpha_beta", "bigfile.txt"],
    ["-F", "-m", "5", "needle_token", "bigfile.txt"],
    ["-F", "--stats", "needle_token", "bigfile.txt"],
]


def run_once(binary, args):
    t0 = time.perf_counter()
    p = subprocess.run([binary] + args, cwd=cwd, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL)
    return (time.perf_counter() - t0) * 1000.0, p.returncode


def run_capture(binary, args):
    p = subprocess.run([binary] + args, cwd=cwd, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    return p.returncode, p.stdout, p.stderr


failed = False
if parity:
    print("byte-parity gate vs rg -j1:")
    for args in PARITY_CASES:
        rargs = [a for a in args if a != "-j1"]
        if "--stats" in args:
            # --stats prints timing lines; compare stdout/exit only.
            pass
        rc_r, out_r, _ = run_capture(rg, rargs + ["-j1"] if "-j1" not in args else rargs)
        rc_o, out_o, _ = run_capture(ours, args)
        if "--stats" in args:
            def strip_times(data):
                lines = []
                for line in data.split(b"\n"):
                    if b"seconds" in line:
                        continue
                    lines.append(line)
                return b"\n".join(lines)
            out_r = strip_times(out_r)
            out_o = strip_times(out_o)
        ok = rc_r == rc_o and out_r == out_o
        if not ok:
            failed = True
        print("  %-6s %s" % ("ok" if ok else "DIFF", " ".join(args)))
    print()

# Warm up both binaries and the page cache.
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

print("%-20s %9s %9s %8s %9s %9s %7s" % (
    "workload", "rg_med", "our_med", "ratio", "rg_min", "our_min", "gate"))
print("%-20s %9s %9s %8s %9s %9s %7s" % (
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
    print("%-20s %9.2f %9.2f %7.2fx %9.2f %9.2f %7s" % (
        name, rm, om, ratio, min(r), min(o), gate))

print()
if failed:
    print("fixed_microbench.sh: parity or ratio gate failed")
    sys.exit(1)
print("fixed_microbench.sh: parity and ratio gates passed")
PY
