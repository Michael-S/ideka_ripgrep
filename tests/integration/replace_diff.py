#!/usr/bin/env python3
"""Differential tests for step 13 replacement (-r/--replace) against rg 14.1.0.

Compares exit code, stdout bytes and stderr bytes exactly for capture
expansion ($1, ${name}, $name, $$, unmatched groups), named captures in both
the default and PCRE2 engines, -o, context, multiline (-U), vimgrep, colors,
zero-width matches, CRLF and --null-data.
"""
import os
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/replace"

STDIN_CASES = []


def add(*args):
    STDIN_CASES.append((list(args), b"abc foo\nxy\n"))


# Simple replacement and capture expansion.
for args in [
    ["-r", "X${1}Y", "(o)", FIX + "/basic.txt"],
    ["--color=always", "-r", "X${1}Y", "(o)", FIX + "/basic.txt"],
    ["--color=always", "-r", "ZZ", "o", FIX + "/basic.txt"],
    ["-r", "[$n|$1|${n}|$0]", "(?P<n>o)", FIX + "/basic.txt"],
    ["-r", "[$n|$1|${n}|$0]", "(?<n>o)", FIX + "/basic.txt"],
    ["-P", "-r", "[$n|$1|${n}|$0]", "(?P<n>o)", FIX + "/basic.txt"],
    ["-r", "$", "(o)", FIX + "/basic.txt"],
    ["-r", "$-", "(o)", FIX + "/basic.txt"],
    ["-r", "${}", "(o)", FIX + "/basic.txt"],
    ["-r", "${bad", "(o)", FIX + "/basic.txt"],
    ["-r", "$1x", "(o)", FIX + "/basic.txt"],
    ["-r", "${1}x", "(o)", FIX + "/basic.txt"],
    ["-r", "$a1", "(o)", FIX + "/basic.txt"],
    ["-r", "$$1", "(o)", FIX + "/basic.txt"],
    ["-r", "$$$", "(o)", FIX + "/basic.txt"],
    ["-r", "X$9Y", "(o)", FIX + "/basic.txt"],
    ["-P", "-r", "${zz}", "(o)", FIX + "/basic.txt"],
    ["--color=always", "-r", "", "o", FIX + "/basic.txt"],
    ["--color=always", "-r", "Q", "", FIX + "/basic.txt"],
    ["-r", "-", "x*", FIX + "/basic.txt"],
    ["-r", "-", "", FIX + "/basic.txt"],
    ["-o", "-r", "X${1}Y", "(o)", FIX + "/basic.txt"],
    ["-o", "-r", "", "o", FIX + "/basic.txt"],
    ["-o", "-r", "Q", "-n", "o", FIX + "/basic.txt"],
    ["-n", "-b", "-r", "Q", "o", FIX + "/basic.txt"],
    ["--color=always", "-n", "-b", "-r", "Q", "o", FIX + "/basic.txt"],
    ["-r", "Q", "--vimgrep", "o", FIX + "/basic.txt"],
    ["-r", "XYZ", "--vimgrep", "o", FIX + "/basic.txt"],
    ["-r", "Q", "-C1", "-n", "o", FIX + "/basic.txt"],
    ["-r", "Q", "--passthru", "-n", "o", FIX + "/basic.txt"],
    ["-r", "Q", "-v", "o", FIX + "/basic.txt"],
    ["-r", "Q", "-c", "o", FIX + "/basic.txt"],
    ["-r", "Q", "-l", "o", FIX + "/basic.txt"],
    ["-r", "Q", "--count-matches", "o", FIX + "/basic.txt"],
    ["-r", "Q", "--files-without-match", "zzz", FIX + "/basic.txt"],
    ["-r", "Q", "-q", "o", FIX + "/basic.txt"],
    ["-r", "X\nY", "o", FIX + "/basic.txt"],
    ["--color=always", "-r", "X\nY", "o", FIX + "/basic.txt"],
    ["-o", "-r", "X\nY", "o", FIX + "/basic.txt"],
    # Multiline replacement.
    ["-U", "-r", "X", "alpha\\nbeta", "-n", FIX + "/ml.txt"],
    ["-U", "-r", "X", "alpha\\nbeta", "-A1", "-n", FIX + "/ml.txt"],
    ["-U", "-r", "X", "alpha\\nbeta", "--vimgrep", FIX + "/ml.txt"],
    ["-U", "-r", "X${0}Y", "a", "-n", FIX + "/ml.txt"],
    ["-U", "-r", "X${0}Y", "a", "--vimgrep", FIX + "/ml.txt"],
    ["-U", "-r", "X", "-o", "--column", "-n", "alpha\\nbeta", FIX + "/ml.txt"],
    ["-U", "-r", "X", "-o", "--column", "-n", "a", FIX + "/ml.txt"],
    ["-U", "-r", "Z", "\\n", FIX + "/ml.txt"],
    ["--color=always", "-U", "-r", "Z", "\\n", FIX + "/ml.txt"],
    ["-U", "-r", "Z", "A.\\nB.", FIX + "/m4.txt"],
    ["--color=always", "-U", "-r", "Z", "A.\\nB.", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "BB\\nCC", "-n", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "B.\\nC.", "-C1", "-n", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "A.\\nB.", "-b", "--column", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "A\\n", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "A\\nB", FIX + "/m4.txt"],
    ["-U", "-r", "Q", "^", FIX + "/m4.txt"],
    ["-U", "-r", "Q", "$", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "A\\nB", "-C1", "-n", FIX + "/m4.txt"],
    ["-U", "-r", "Z", "A\\nB", "--passthru", "-n", FIX + "/m4.txt"],
    ["-U", "-r", "Q", "-v", "missing", FIX + "/m4.txt"],
    # CRLF and --null-data terminators.
    ["-r", "Q", "foo", "tests/corpus/search/crlf/crlf.txt"],
    ["-r", "Q", "--crlf", "foo", "tests/corpus/search/crlf/crlf.txt"],
    ["--color=always", "-r", "Q", "foo", "tests/corpus/search/crlf/crlf.txt"],
    ["--null-data", "-r", "Q", "foo", FIX + "/nuld.txt"],
    ["--null-data", "-r", "Q", "-n", "foo", FIX + "/nuld.txt"],
    ["--null-data", "-r", "Q", "-b", "foo", FIX + "/nuld.txt"],
]:
    add(*args)


def run(cmd, inp=None, cwd=ROOT):
    env = os.environ.copy()
    for k in ("RIPGREP_CONFIG_PATH", "RG_ORACLE", "RG_BIN"):
        env.pop(k, None)
    p = subprocess.run(cmd, cwd=cwd, input=inp, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, env=env, timeout=15)
    return p.returncode, p.stdout, p.stderr


def main():
    if not os.path.exists(BIN):
        print("replace_diff: binary not found: %s" % BIN, file=sys.stderr)
        return 2
    fails = 0
    total = 0
    for args, inp in STDIN_CASES:
        total += 1
        a = run([RG, "--no-config"] + args, inp)
        b = run([BIN] + args, inp)
        if a != b:
            fails += 1
            print("FAIL", " ".join(args))
            if a[0] != b[0]:
                print("  rc rg=%d bin=%d" % (a[0], b[0]))
            if a[1] != b[1]:
                print("  out rg :", repr(a[1][:400]))
                print("  out bin:", repr(b[1][:400]))
            if a[2] != b[2]:
                print("  err rg :", repr(a[2][:300]))
                print("  err bin:", repr(b[2][:300]))
    print("replace_diff: %d/%d checks passed" % (total - fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
