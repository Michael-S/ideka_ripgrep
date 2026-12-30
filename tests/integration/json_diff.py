#!/usr/bin/env python3
"""Differential tests for step 13 --json output against rg 14.1.0.

Every test compares exit code and stderr bytes exactly, and compares stdout
after replacing the timing values (elapsed/elapsed_total) by parsing every
JSON line, zeroing those objects, and re-serialising deterministically. This
validates the JSON schema field-for-field while ignoring wall-clock values.
"""
import base64
import gzip
import json
import os
import re
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/search"

TMP = tempfile.mkdtemp(prefix="rg-json-diff-")

# Files used by temp-cwd cases (non-UTF8 names/bytes, escaping, CRLF, ...).
os.makedirs(os.path.join(TMP, "sub"))
os.makedirs(os.path.join(TMP.encode(), b"d\xff"))
with open(os.path.join(TMP, "a.txt"), "wb") as f:
    f.write(b"hello world\nfoo bar baz\n")
with open(os.path.join(TMP, "nomatch.txt"), "wb") as f:
    f.write(b"zzzzzzzzzz\n")
with open(os.path.join(TMP, "empty.txt"), "wb") as f:
    f.write(b"")
with open(os.path.join(TMP, "last.txt"), "wb") as f:
    f.write(b"foo")
with open(os.path.join(TMP, "no_nl.txt"), "wb") as f:
    f.write(b"foo\nbar")
with open(os.path.join(TMP, "crlf.txt"), "wb") as f:
    f.write(b"foo\r\nbar\r\n")
with open(os.path.join(TMP, "bad.txt"), "wb") as f:
    f.write(b"foo \xff\xfe bar\n")
with open(os.path.join(TMP, "esc.txt"), "wb") as f:
    f.write(b'a"b\\c\td\x01e\x7ffoo\n')
with open(os.path.join(TMP, "uni.txt"), "wb") as f:
    f.write("h\u00e9llo foo \u2603\n".encode("utf-8"))
with open(os.path.join(TMP, "nul2.bin"), "wb") as f:
    f.write(b"foo\nabc\x00def\n")
with open(os.path.join(TMP, "nul.bin"), "wb") as f:
    f.write(b"abc\x00def\nfoo\n")
with open(os.path.join(TMP, "bin.bin"), "wb") as f:
    f.write(b"foo\x00bar\n")
with open(os.path.join(TMP, "nuld.txt"), "wb") as f:
    f.write(b"foo\x00bar\x00baz")
with open(os.path.join(TMP, "ctx.txt"), "wb") as f:
    f.write(b"l0\nl1\nfoo\nl3\nl4\nfoo\nl6\nl7\n")
with open(os.path.join(TMP, "ml.txt"), "wb") as f:
    f.write(b"pre alpha\nbeta post\ngap\n")
with open(os.path.join(TMP, "ml2.txt"), "wb") as f:
    f.write(b"pre alpha\nbeta post\ngap\nfoo end\n")
with open(os.path.join(TMP, "m4.txt"), "wb") as f:
    f.write(b"AA\nBB\n")
# Phase 3 (doc/18) spill cases: many context groups, many multiline matches
# and many replacement highlight intervals.
with open(os.path.join(TMP, "ctx_many.txt"), "wb") as f:
    f.write(b"".join(b"foo\n\n\n\n" for _ in range(40)))
with open(os.path.join(TMP, "ml_many.txt"), "wb") as f:
    f.write(b"".join(b"alpha\nbeta\n" for _ in range(40)))
with open(os.path.join(TMP, "repl_many.txt"), "wb") as f:
    f.write((b"foo x " * 12) + b"\n")
with open(os.path.join(TMP, "ab.txt"), "wb") as f:
    f.write(b"ab\n")
with open(os.path.join(TMP, "u16.txt"), "wb") as f:
    f.write("foo\nbar\n".encode("utf-16"))
with open(os.path.join(TMP, "l1.txt"), "wb") as f:
    f.write("foo caf\u00e9\n".encode("latin1"))
with open(os.path.join(TMP, "g.gz"), "wb") as f:
    f.write(gzip.compress(b"foo\nbar\n"))
with open(os.path.join(TMP, "sub", "x.txt"), "wb") as f:
    f.write(b"foo foo\n")
with open(os.path.join(TMP.encode(), b"d\xff", b"p.txt"), "wb") as f:
    f.write(b"foo\n")

CASES = []


def add(args, cwd=ROOT, stdin=None):
    CASES.append((args, cwd, stdin))


# Basic schema, context, multiple patterns and files.
for args in [
    ["--json", "foo", "a.txt"],
    ["--json", "-C1", "foo", "a.txt"],
    ["--json", "-e", "o", "-e", "a", "a.txt"],
    ["--json", "foo", "a.txt", "nomatch.txt"],
    ["--json", "zzz", "a.txt"],
    ["--json", "foo", "empty.txt"],
    ["--json", "foo", "nomatch.txt", "empty.txt"],
    ["--json", "foo", "last.txt"],
    ["--json", "foo", "no_nl.txt"],
    ["--json", "foo", "missing.txt"],
    ["--json", "foo", "missing.txt", "a.txt"],
    ["--json", "foo", "crlf.txt"],
    ["--json", "--crlf", "foo", "crlf.txt"],
    ["--json", "--null-data", "foo", "a.txt"],
    ["--json", "--null-data", "bar", "nuld.txt"],
    ["--json", "foo", "bad.txt"],
    ["--json", "bar", "bad.txt"],
    ["--json", "foo", "esc.txt"],
    ["--json", "foo", "uni.txt"],
    ["--json", "foo", b"d\xff/p.txt"],
    ["--json", "foo", b"d\xff"],
    ["--json", "foo", "nul2.bin"],
    ["--json", "abc", "nul2.bin"],
    ["--json", "-a", "foo", "nul2.bin"],
    ["--json", "--binary", "foo", "nul2.bin"],
    ["--json", "--text", "foo", "nul2.bin"],
    ["--json", "foo", "nul.bin"],
    ["--json", "foo", "u16.txt"],
    ["--json", "-E", "latin1", "foo", "l1.txt"],
    ["--json", "-E", "latin1", "caf\u00e9", "l1.txt"],
    ["--json", "-z", "foo", "g.gz"],
]:
    add(args, cwd=TMP)

# Options that JSON ignores or changes.
for args in [
    ["--json", "--color=always", "foo", "a.txt"],
    ["--json", "--heading", "-n", "foo", "a.txt"],
    ["--json", "--no-json", "-n", "foo", "a.txt"],
    ["--json", "-n", "-b", "--column", "foo", "a.txt"],
    ["--json", "--path-separator=@", "foo", "a.txt"],
    ["--json", "--trim", "foo", "a.txt"],
    ["--json", "-M", "2", "foo", "ctx.txt"],
    ["--json", "-M", "2", "--max-columns-preview", "foo", "ctx.txt"],
    ["--json", "--stats", "foo", "a.txt"],
    ["--json", "-I", "foo", "a.txt"],
    ["--json", "-H", "foo", "a.txt"],
    ["--json", "--json", "foo", "a.txt"],
    ["--json", "-o", "foo", "a.txt"],
    ["--json", "-o", "-r", "Q", "o", "a.txt"],
    ["--json", "-r", "Q", "o", "a.txt"],
    ["--json", "-r", "X${1}$0", "(o)", "a.txt"],
    ["--json", "-r", "q", "(a)?b", "ml2.txt"],
    ["--json", "-c", "o", "a.txt"],
    ["--json", "-l", "o", "a.txt"],
    ["--json", "--files-without-match", "zzz", "a.txt"],
    ["--json", "--count-matches", "o", "a.txt"],
    ["--json", "-q", "foo", "a.txt", "last.txt"],
    ["--json", "-q", "zzz", "a.txt", "ctx.txt"],
    ["--json", "-q", "foo", "bin.bin", "a.txt"],
    ["--json", "-q", "-m", "0", "foo", "a.txt"],
    ["--json", "-m", "0", "foo", "a.txt"],
    ["--json", "-P", "[", "a.txt"],
    ["--json", "--sort", "path", "foo", "."],
    ["--json", "--sort", "path", "foo", "sub"],
]:
    add(args, cwd=TMP)

# Matching modes: context, passthru, invert, max-count, empty matches.
for args in [
    ["--json", "-A1", "-B1", "foo", "ctx.txt"],
    ["--json", "--passthru", "foo", "ctx.txt"],
    ["--json", "-v", "foo", "ctx.txt"],
    ["--json", "-v", "-A1", "foo", "ctx.txt"],
    ["--json", "-v", "-B1", "-A1", "zzz", "ctx.txt"],
    ["--json", "-v", "-o", "foo", "ctx.txt"],
    ["--json", "-v", "--passthru", "foo", "ctx.txt"],
    ["--json", "-m", "1", "foo", "ctx.txt"],
    ["--json", "-m", "2", "foo", "ctx.txt"],
    ["--json", "-m", "1", "-A1", "foo", "ctx.txt"],
    ["--json", "x*", "ab.txt"],
    ["--json", "", "ab.txt"],
    ["--json", "x*", "nomatch.txt"],
    ["--json", "", "nomatch.txt"],
    ["--json", "-q", "foo", "."],
]:
    add(args, cwd=TMP)

# Multiline JSON events and chunks.
for args in [
    ["--json", "-U", "alpha\\nbeta", "ml.txt"],
    ["--json", "-U", "a", "ml.txt"],
    ["--json", "-U", "a.*a", "ml.txt"],
    ["--json", "-U", "a.*a", "ml2.txt"],
    ["--json", "-U", "-o", "alpha\\nbeta", "ml.txt"],
    ["--json", "-U", "a\\n", "ml.txt"],
    ["--json", "-U", "\\n", "ml.txt"],
    ["--json", "-U", "a\\nbeta", "ml.txt"],
    ["--json", "-U", "post\\ngap", "ml.txt"],
    ["--json", "-U", "^", "m4.txt"],
    ["--json", "-U", "$", "m4.txt"],
    ["--json", "-U", "-r", "X", "alpha\\nbeta", "ml2.txt"],
    ["--json", "-U", "-r", "X${1}", "(a)", "ml2.txt"],
    ["--json", "-U", "-r", "Z", "\\n", "m4.txt"],
    ["--json", "-U", "-v", "foo", "ml2.txt"],
    ["--json", "-U", "-v", "zzz", "ml.txt"],
    ["--json", "-A1", "-B1", "-U", "alpha\\nbeta", "ml2.txt"],
    ["--json", "-U", "-C1", "a", "ml.txt"],
    ["--json", "-U", "--passthru", "alpha\\nbeta", "ml.txt"],
    ["--json", "-U", "-A1", "alpha\\nbeta", "ml.txt"],
    ["--json", "-m", "1", "-U", "a", "ml.txt"],
    ["--json", "-m", "2", "-U", "a.*a", "ml2.txt"],
    ["--json", "-U", "-m", "1", "alpha\\nbeta", "ml.txt"],
    ["--json", "-m", "2", "-U", "a", "ml.txt"],
    ["--json", "-C1", "foo", "ctx_many.txt"],
    ["--json", "-U", "alpha", "ml_many.txt"],
    ["--json", "-U", "-r", "X", "alpha", "ml_many.txt"],
    ["--json", "-U", "-C1", "alpha", "ml_many.txt"],
    ["--json", "-r", "Q", "foo", "repl_many.txt"],
    ["--json", "-o", "-r", "Q", "foo", "repl_many.txt"],
]:
    add(args, cwd=TMP)

# Stdin and existing corpus paths.
add(["--json", "foo"], cwd=TMP, stdin=b"foo\n")
add(["--json", "--sort", "path", "foo", FIX])
add(["--json", "--sort", "path", "foo", FIX + "/basic"])
add(["--json", "foo", FIX + "/basic/a.txt"])
add(["--json", "-U", "foo\\nbar", FIX + "/multiline/ml.txt"])

TIMING_RE = re.compile(r'"(elapsed|elapsed_total)":\{[^}]*\}')


def scrub(obj):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k in ("elapsed", "elapsed_total") and isinstance(v, dict):
                obj[k] = {"human": "X", "nanos": 0, "secs": 0}
            else:
                scrub(v)
    elif isinstance(obj, list):
        for v in obj:
            scrub(v)


def norm_lines(data):
    out = []
    for line in data.split(b"\n"):
        if line == b"":
            out.append(line)
            continue
        try:
            obj = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            out.append(line)
            continue
        scrub(obj)
        out.append(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))
    return out


def run(cmd, cwd, inp=None):
    env = os.environ.copy()
    for k in ("RIPGREP_CONFIG_PATH", "RG_ORACLE", "RG_BIN"):
        env.pop(k, None)
    p = subprocess.run(cmd, cwd=cwd, input=inp, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, env=env, timeout=15)
    return p.returncode, p.stdout, p.stderr


def main():
    if not os.path.exists(BIN):
        print("json_diff: binary not found: %s" % BIN, file=sys.stderr)
        return 2
    fails = 0
    total = 0
    for args, cwd, inp in CASES:
        total += 1
        a = run([RG, "--no-config"] + args, cwd, inp)
        b = run([BIN] + args, cwd, inp)
        ok = (a[0] == b[0] and a[2] == b[2] and
              norm_lines(a[1]) == norm_lines(b[1]))
        if not ok:
            fails += 1
            print("FAIL", " ".join(str(x) for x in args), "cwd=%s" % cwd)
            if a[0] != b[0]:
                print("  rc rg=%d bin=%d" % (a[0], b[0]))
            if a[2] != b[2]:
                print("  err rg :", repr(a[2][:300]))
                print("  err bin:", repr(b[2][:300]))
            if norm_lines(a[1]) != norm_lines(b[1]):
                al = norm_lines(a[1])
                bl = norm_lines(b[1])
                for i in range(max(len(al), len(bl))):
                    x = al[i] if i < len(al) else b"<none>"
                    y = bl[i] if i < len(bl) else b"<none>"
                    if x != y:
                        print("  out line %d rg : %s" % (i, x[:500]))
                        print("  out line %d bin: %s" % (i, y[:500]))
                        break
    print("json_diff: %d/%d checks passed" % (total - fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
