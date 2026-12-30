#!/usr/bin/env python3
"""Differential tests for step 14 parallel search and literal fast paths.

Two groups of checks:
  1. Explicit multi-file searches: parallel default, `-j1`, `-j2`,
     `--threads=2` must all match `/usr/bin/rg` byte-for-byte (stdout,
     stderr, exit status). Explicit path arguments preserve argv order in
     both tools, so output order is deterministic without --sort.
  2. Directory searches: parallel output must be byte-identical to the
     single-threaded reference across modes and flags (ordered flushing of
     whole-file blocks, cross-file heading/context separators, compressed
     inputs, ignore rules).
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))

FILES = [
    "tests/corpus/search/basic/b.txt",
    "tests/corpus/search/basic/a.txt",
    "tests/corpus/search/crlf/crlf.txt",
    "tests/corpus/search/unicode/utf8.txt",
    "tests/corpus/search/multiline/ml.txt",
    "tests/corpus/search/context/ctx.txt",
    "tests/corpus/search/nested/top.txt",
    "tests/corpus/search/nested/sub/c.txt",
]
DIRS = [
    "tests/corpus/search",
    "tests/corpus/compress",
]

checks = 0
failures = []


def run(args, inp=None):
    p = subprocess.run(args, cwd=ROOT, input=inp,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout, p.stderr


def check(label, cond, detail=""):
    global checks
    checks += 1
    if not cond:
        failures.append((label, detail))


def cmp_rg(label, args):
    # rg's default parallel walk reorders explicit paths; use rg -j1 as the
    # deterministic sequential oracle. Our parallel engine flushes whole-file
    # blocks in argument order, so it must match rg -j1 byte-for-byte.
    rc_rg, out_rg, err_rg = run([RG, "-j1"] + args)
    for jargs in ([], ["-j1"], ["-j2"], ["--threads=2"], ["-j4"]):
        rc, out, err = run([BIN] + jargs + args)
        check(label + " " + (" ".join(jargs) or "default"),
              (rc, out, err) == (rc_rg, out_rg, err_rg),
              "rc %r/%r out %r/%r err %r/%r" %
              (rc, rc_rg, out[:160], out_rg[:160], err[:160], err_rg[:160]))


def cmp_seq_par(label, args):
    rc0, out0, err0 = run([BIN, "-j1"] + args)
    for jargs in ([], ["-j2"], ["-j3"], ["-j4"], ["--threads=2"], ["-j", "0"]):
        rc, out, err = run([BIN] + jargs + args)
        check(label + " " + " ".join(jargs),
              (rc, out, err) == (rc0, out0, err0),
              "rc %r/%r out differs" % (rc, rc0))


# --- explicit multi-file parity against rg ---
cmp_rg("files-normal", ["-n", "foo"] + FILES)
cmp_rg("files-literal", ["-F", "foo"] + FILES)
cmp_rg("files-fixed-multi", ["-F", "-e", "foo", "-e", "bar", "-e", "baz"] + FILES)
cmp_rg("files-regex", ["-n", "f[oa]+"] + FILES)
cmp_rg("files-invert", ["-v", "-n", "foo"] + FILES)
cmp_rg("files-only-matching", ["-o", "foo"] + FILES)
cmp_rg("files-count", ["-c", "foo"] + FILES)
cmp_rg("files-count-matches", ["--count-matches", "foo"] + FILES)
cmp_rg("files-with", ["-l", "foo"] + FILES)
cmp_rg("files-without", ["--files-without-match", "foo"] + FILES)
cmp_rg("files-quiet", ["-q", "foo"] + FILES)
cmp_rg("files-context", ["-n", "-C1", "foo"] + FILES)
cmp_rg("files-heading", ["--heading", "-n", "foo"] + FILES)
cmp_rg("files-vimgrep", ["--vimgrep", "foo"] + FILES)
cmp_rg("files-column", ["-n", "--column", "foo"] + FILES)
cmp_rg("files-max-count", ["-m", "1", "-n", "foo"] + FILES)
cmp_rg("files-passthru", ["--passthru", "-n", "foo"] + FILES)
cmp_rg("files-null", ["-n", "--null", "foo"] + FILES)
cmp_rg("files-pcre", ["-P", "-n", "f(?:oo|ar)"] + FILES)
cmp_rg("files-smart-case", ["-S", "-n", "Foo"] + FILES)
cmp_rg("files-word", ["-w", "-n", "foo"] + FILES)
cmp_rg("files-line", ["-x", "-n", "foo"] + FILES)

# --- directory parity: parallel vs single-threaded ---
for d in DIRS:
    cmp_seq_par("dir-normal", ["-n", "foo", d])
    cmp_seq_par("dir-heading", ["--heading", "-n", "foo", d])
    cmp_seq_par("dir-context", ["-C1", "foo", d])
    cmp_seq_par("dir-heading-context", ["--heading", "-C1", "foo", d])
    cmp_seq_par("dir-count", ["-c", "foo", d])
    cmp_seq_par("dir-list", ["-l", "foo", d])
    cmp_seq_par("dir-literal", ["-F", "foo", d])
    cmp_seq_par("dir-invert", ["-v", "-n", "foo", d])

cmp_seq_par("dir-ignore", ["-n", "foo", "tests/corpus/search/ignore"])
cmp_seq_par("dir-compressed", ["-z", "-n", "foo", "tests/corpus/compress"])
cmp_seq_par("dir-binary", ["-n", "foo", "tests/corpus/search/binary"])
cmp_seq_par("dir-sort", ["--sort", "path", "-n", "foo", "tests/corpus/search"])
cmp_seq_par("dir-multiline", ["-U", "-n", "foo", "tests/corpus/search/multiline"])

# --- bounded streaming output in parallel mode (doc/19 phase 2) ---
# Large files whose output exceeds multiple 64 KiB chunks and the per-task
# backpressure window; parallel output must still be byte-identical to -j1.
import tempfile


def write_big(dirpath, name, nlines):
    path = os.path.join(dirpath, name)
    with open(path, "w") as f:
        for i in range(nlines):
            if i % 500 == 0:
                f.write("line %06d foo bar\n" % i)
            else:
                f.write("line %06d filler text here\n" % i)
    return path


with tempfile.TemporaryDirectory() as td:
    big1 = write_big(td, "big1.txt", 120000)
    big2 = write_big(td, "big2.txt", 90000)
    small = write_big(td, "small.txt", 200)
    cmp_seq_par("stream-normal", ["-n", "foo", big1, small])
    cmp_seq_par("stream-invert", ["-v", "-n", "foo", big1, small])
    cmp_seq_par("stream-invert-plain", ["-v", "foo", big1, small])
    cmp_seq_par("stream-invert-plain-heading", ["--heading", "-v", "foo", big1, small, big2])
    cmp_seq_par("stream-heading", ["--heading", "-n", "foo", big1, small, big2])
    cmp_seq_par("stream-heading-context", ["--heading", "-C1", "foo", big1, small, big2])
    cmp_seq_par("stream-context", ["-C1", "foo", big2, small])
    cmp_seq_par("stream-context-n", ["-C1", "-n", "foo", big2, small])
    cmp_seq_par("stream-context-ab", ["-A1", "-B1", "-n", "foo", big1, small])
    cmp_seq_par("stream-count", ["-c", "foo", big1, small])
    cmp_seq_par("stream-quiet", ["-q", "foo", big1, small])
    cmp_seq_par("stream-quiet-late", ["-q", "foo", small, big1])
    cmp_rg("stream-files-invert", ["-v", "-n", "foo", big1, small])
    cmp_rg("stream-files-heading-ctx", ["--heading", "-C1", "foo", big1, small, big2])

for label, detail in failures[:20]:
    print("FAIL:", label, detail)
print("parallel_diff: %d/%d checks passed" % (checks - len(failures), checks))
sys.exit(1 if failures else 0)
