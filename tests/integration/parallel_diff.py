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

# --- doc/24: intra-file parallel literal scan on large mapped files ---
# Files above the 2 MiB epoch are split into line-aligned chunks and scanned
# by worker threads with an ordered merge. Every mode must match `-j1` and
# `rg -j1` byte-for-byte, including unterminated final lines, late NUL
# fallbacks, CRLF/null-data fallback paths, -l/-L/-q early exit, -m, --stats
# and overlapping -e literal sets.
with tempfile.TemporaryDirectory() as td:
    pat = ("filler alpha bravo charlie delta echo\n"
           "filler foxtrot golf hotel india juliet\n"
           "needle_token alpha_beta tail\n"
           "filler kilo lima mike november oscar\n"
           "filler papa quebec romeo sierra tango\n")
    big = os.path.join(td, "big.txt")
    with open(big, "w") as f:
        f.write(pat * 15000)
        f.write("last needle_token line\nalpha_beta and needle_token both\n")
        f.write("unterminated needle_token tail")
    big_nul = os.path.join(td, "big_nul.txt")
    with open(big_nul, "w") as f:
        f.write(pat * 15000)
        f.write("needle_token before nul\nneedle_token \u0000 nul here\nafter needle_token line\n")
    big_nonul = os.path.join(td, "big_nonul.txt")
    with open(big_nonul, "w") as f:
        f.write(pat * 15000)
        f.write("plain \u0000 nul line\nneedle_token after nonmatch nul\n")
    big_crlf = os.path.join(td, "big_crlf.txt")
    with open(big_crlf, "wb") as f:
        cpat = pat.replace("\n", "\r\n").encode("utf-8")
        f.write(cpat * 15000)
        f.write(b"needle_token crlf tail\r\nlast needle_token crlf")
    big_nd = os.path.join(td, "big_nd.txt")
    with open(big_nd, "wb") as f:
        npat = pat.replace("\n", "\0").encode("utf-8")
        f.write(npat * 15000)
        f.write(b"needle_token nd tail\0last needle_token nd")

    cmp_rg("doc24-big-plain", ["-F", "needle_token", big])
    cmp_rg("doc24-big-n", ["-F", "-n", "needle_token", big])
    cmp_rg("doc24-big-count", ["-F", "-c", "needle_token", big])
    cmp_rg("doc24-big-count-matches", ["-F", "--count-matches", "needle_token", big])
    cmp_rg("doc24-big-files", ["-F", "-l", "needle_token", big])
    cmp_rg("doc24-big-without", ["-F", "--files-without-match", "needle_token", big])
    cmp_rg("doc24-big-without-nomatch", ["-F", "--files-without-match", "zzz_absent", big])
    cmp_rg("doc24-big-quiet", ["-F", "-q", "needle_token", big])
    cmp_rg("doc24-big-quiet-nomatch", ["-F", "-q", "zzz_absent", big])
    cmp_rg("doc24-big-nomatch", ["-F", "zzz_absent", big])
    cmp_rg("doc24-big-invert", ["-F", "-v", "needle_token", big])
    cmp_rg("doc24-big-context-n", ["-F", "-C1", "-n", "needle_token", big])
    cmp_rg("doc24-big-max-count", ["-F", "-m", "3", "needle_token", big])
    cmp_rg("doc24-big-only-matching", ["-F", "-o", "needle_token", big])
    cmp_rg("doc24-big-passthru", ["-F", "--passthru", "needle_token", big])
    cmp_rg("doc24-big-multi", ["-F", "-e", "needle_token", "-e", "alpha_beta", big])
    cmp_rg("doc24-big-multi-n", ["-F", "-n", "-e", "needle_token", "-e", "alpha_beta", big])
    cmp_rg("doc24-big-multi-count", ["-F", "-c", "-e", "needle_token", "-e", "alpha_beta", big])
    cmp_rg("doc24-big-overlap", ["-F", "-e", "needle", "-e", "needle_token", big])
    cmp_rg("doc24-big-nul-fallback", ["-F", "needle_token", big_nul])
    cmp_rg("doc24-big-nul-fallback-n", ["-F", "-n", "needle_token", big_nul])
    cmp_rg("doc24-big-nonmatch-nul", ["-F", "needle_token", big_nonul])
    cmp_rg("doc24-big-text-binary", ["-F", "-a", "needle_token", big_nul])
    cmp_rg("doc24-big-crlf", ["-F", "needle_token", big_crlf])
    cmp_rg("doc24-big-null-data", ["-F", "--null-data", "needle_token", big_nd])
    cmp_rg("doc24-big-no-mmap", ["-F", "--no-mmap", "needle_token", big])
    cmp_rg("doc24-big-mmap", ["-F", "--mmap", "needle_token", big])
    # Multi-file pool with a large file and a small file: intra-file splitting
    # is disabled inside the file pool and the output order must match -j1.
    small = write_big(td, "small2.txt", 400)
    cmp_seq_par("doc24-multifile-big", ["-F", "needle_token", big, small])
    cmp_seq_par("doc24-multifile-count", ["-F", "-c", "needle_token", big, small])
    cmp_seq_par("doc24-multifile-n", ["-F", "-n", "needle_token", big, small])

# --- doc/25: multi-literal tree search and direct named-line output ---
# 200 files stays on the sequential tree path (<512 entries); 520 files
# exercises the parallel pool with the same direct plain emitter and
# synchronization changes. Output must match -j1 and rg -j1 byte-for-byte.
with tempfile.TemporaryDirectory() as td:
    small = os.path.join(td, "small_tree")
    for d in range(10):
        os.makedirs(os.path.join(small, "d%02d" % d))
        for k in range(20):
            p = os.path.join(small, "d%02d" % d, "f%02d.txt" % k)
            with open(p, "w") as f:
                f.write("zero line\nneedle_ alpha_beta one %d\n" % k)
                f.write("alpha beta plain %d\n" % d)
                if k % 3 == 0:
                    f.write("last needle_ only %d\n" % k)
    many = os.path.join(td, "many_tree")
    for d in range(20):
        os.makedirs(os.path.join(many, "d%02d" % d))
        for k in range(26):
            p = os.path.join(many, "d%02d" % d, "f%02d.txt" % k)
            with open(p, "w") as f:
                f.write("needle_ line %d %d\n" % (d, k))
                if k % 4 == 0:
                    f.write("alpha_beta line %d %d\n" % (d, k))
                f.write("plain filler line %d\n" % k)
    TREE_MULTI = ["-F", "-e", "needle_", "-e", "alpha_beta"]
    cmp_rg("doc25-small-multi", TREE_MULTI + ["--sort", "path", small])
    cmp_rg("doc25-small-multi-n", TREE_MULTI + ["-n", "--sort", "path", small])
    cmp_rg("doc25-small-psep", TREE_MULTI + ["--path-separator", "_", "--sort", "path", small])
    cmp_seq_par("doc25-many-multi", TREE_MULTI + ["--sort", "path", many])
    cmp_seq_par("doc25-many-multi-n", TREE_MULTI + ["-n", "--sort", "path", many])
    cmp_seq_par("doc25-many-count", TREE_MULTI + ["-c", "--sort", "path", many])
    cmp_seq_par("doc25-many-w", ["-F", "-w", "-e", "needle_", "-e", "alpha_beta",
                                 "--sort", "path", many])
    cmp_seq_par("doc25-many-regex", ["-e", "needle_[a-z]+", "-e", "alpha_beta",
                                     "--sort", "path", many])

# --- doc/26: parallel candidate-regex line verification on large files ---
# >2 MiB mapped files with a required-literal regex are split into line-aligned
# chunks; workers scan the candidate literal and verify each candidate line with
# a private lazy DFA. Output must match -j1 and rg -j1 byte-for-byte across
# modes, including non-prefix candidate sets, multiple candidates, late NUL
# fallback, unterminated final lines and CRLF/null-data fallbacks.
with tempfile.TemporaryDirectory() as td:
    pat = ("filler alpha bravo charlie delta echo\n"
           "filler foxtrot golf hotel india juliet\n"
           "needle_token12 alpha_beta tail\n"
           "filler kilo lima mike november oscar\n"
           "filler papa quebec romeo sierra tango\n")
    rbig = os.path.join(td, "rbig.txt")
    with open(rbig, "w") as f:
        f.write(pat * 15000)
        f.write("last needle_zeta99 line\nno match alpha beta here\n")
        f.write("unterminated needle_omega7 tail")
    rbig_nul = os.path.join(td, "rbig_nul.txt")
    with open(rbig_nul, "w") as f:
        f.write(pat * 15000)
        f.write("needle_alpha1 before nul\nneedle_beta2 \u0000 nul here\nafter needle_gamma3 line\n")
    rbig_nonul = os.path.join(td, "rbig_nonul.txt")
    with open(rbig_nonul, "w") as f:
        f.write(pat * 15000)
        f.write("plain \u0000 nul line\nneedle_delta4 after nonmatch nul\n")
    rbig_crlf = os.path.join(td, "rbig_crlf.txt")
    with open(rbig_crlf, "wb") as f:
        cpat = pat.replace("\n", "\r\n").encode("utf-8")
        f.write(cpat * 15000)
        f.write(b"needle_eps5 crlf tail\r\nlast needle_zeta6 crlf")
    rbig_nd = os.path.join(td, "rbig_nd.txt")
    with open(rbig_nd, "wb") as f:
        npat = pat.replace("\n", "\0").encode("utf-8")
        f.write(npat * 15000)
        f.write(b"needle_eta7 nd tail\0last needle_theta8 nd")

    RE = "needle_[a-z]+[0-9]+"
    cmp_rg("doc26-big-plain", [RE, rbig])
    cmp_rg("doc26-big-n", ["-n", RE, rbig])
    cmp_rg("doc26-big-count", ["-c", RE, rbig])
    cmp_rg("doc26-big-count-matches", ["--count-matches", RE, rbig])
    cmp_rg("doc26-big-files", ["-l", RE, rbig])
    cmp_rg("doc26-big-without", ["--files-without-match", RE, rbig])
    cmp_rg("doc26-big-without-nomatch", ["--files-without-match", "zzz_[a-z]+", rbig])
    cmp_rg("doc26-big-quiet", ["-q", RE, rbig])
    cmp_rg("doc26-big-quiet-nomatch", ["-q", "zzz_[a-z]+", rbig])
    cmp_rg("doc26-big-nomatch", ["zzz_[a-z]+", rbig])
    cmp_rg("doc26-big-invert", ["-v", RE, rbig])
    cmp_rg("doc26-big-context-n", ["-C1", "-n", RE, rbig])
    cmp_rg("doc26-big-max-count", ["-m", "3", RE, rbig])
    cmp_rg("doc26-big-only-matching", ["-o", RE, rbig])
    cmp_rg("doc26-big-passthru", ["--passthru", RE, rbig])
    cmp_rg("doc26-big-nonprefix", ["[0-9]+_[a-z]+", rbig])
    cmp_rg("doc26-big-nonprefix-n", ["-n", "-c", "[0-9]+_token", rbig])
    cmp_rg("doc26-big-multi-cand", ["[a-z]+_token[0-9]+|needle_[a-z]+[0-9]+", rbig])
    cmp_rg("doc26-big-nul-fallback", [RE, rbig_nul])
    cmp_rg("doc26-big-nul-fallback-n", ["-n", RE, rbig_nul])
    cmp_rg("doc26-big-nonmatch-nul", [RE, rbig_nonul])
    cmp_rg("doc26-big-text-binary", ["-a", RE, rbig_nul])
    cmp_rg("doc26-big-crlf", [RE, rbig_crlf])
    cmp_rg("doc26-big-null-data", ["--null-data", RE, rbig_nd])
    cmp_rg("doc26-big-no-mmap", ["--no-mmap", RE, rbig])
    cmp_rg("doc26-big-mmap", ["--mmap", RE, rbig])

for label, detail in failures[:20]:
    print("FAIL:", label, detail)
print("parallel_diff: %d/%d checks passed" % (checks - len(failures), checks))
sys.exit(1 if failures else 0)
