#!/usr/bin/env python3
"""Differential tests for the step 09 search pipeline against rg 14.1.0.

Compares stdout bytes, stderr bytes and exit status for basic matching,
selection modes (-l/-c/--count-matches/--files-without-match/-q), context and
passthru, -o, -v, -m, -M/--max-columns-preview, multiline (-U), CRLF,
--null-data, binary policy, sorting, ignore integration, error/exit codes and
PCRE2 mode. Directory/multi-file searches use --sort path so ripgrep's
thread-dependent inter-file order is deterministic.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/search"


def run(cmd, inp=None):
    p = subprocess.run(cmd, cwd=ROOT, input=inp,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    return p.returncode, p.stdout, p.stderr


CASES = []


def add(*args):
    CASES.append(list(args))


# --- directory search: modes and matching flags ---
for pat in ["foo", "bar", "zzz", "foo|bar", "FOO"]:
    for flags in [
        ["--sort", "path"],
        ["--sort", "path", "-n"],
        ["--sort", "path", "-c"],
        ["--sort", "path", "--count-matches"],
        ["--sort", "path", "-l"],
        ["--sort", "path", "--files-without-match"],
        ["--sort", "path", "-q"],
        ["--sort", "path", "-o"],
        ["--sort", "path", "-v", "-n"],
        ["--sort", "path", "-v", "-c"],
        ["--sort", "path", "-v", "--count-matches"],
        ["--sort", "path", "-v", "-o"],
        ["--sort", "path", "-v", "-l"],
        ["--sort", "path", "-i"],
        ["--sort", "path", "-S"],
        ["--sort", "path", "-F"],
        ["--sort", "path", "-w"],
        ["--sort", "path", "-x"],
        ["--sort", "path", "-H"],
        ["--sort", "path", "-I"],
        ["--sort", "path", "--include-zero", "-c"],
        ["--sort", "path", "--include-zero", "--count-matches"],
    ]:
        add(*(flags + [pat, FIX]))

# --- context ---
for flags in [
    ["-A1", "-n"], ["-B1", "-n"], ["-C1", "-n"], ["-C2", "-n"],
    ["-A1", "-B2", "-n"], ["-C2", "-A1", "-n"], ["-C2", "-B1", "-n"],
    ["-A1", "-B1", "-v", "-n"], ["-C1", "-o", "-n"], ["-C1", "-i", "-n"],
    ["-C1", "--context-separator=XX", "-n"],
    ["-C1", "--no-context-separator", "-n"],
    ["-C1", "--context-separator=", "-n"],
    ["-C1", "-M", "4", "-n"],
    ["-C1", "-M", "4", "--max-columns-preview", "-n"],
]:
    add(*(["--sort", "path"] + flags + ["foo", FIX]))

# --- passthru / only-matching / max-count / max-columns ---
for flags in [
    ["--passthru", "-n"], ["--passthru", "-o", "-n"],
    ["--passthru", "-v", "-n"], ["--passthru", "-c"],
    ["--passthru", "-l"],    ["--passthru", "-M", "4", "-n"],
    ["--passthru", "-C1", "-n"],
    ["--passthru", "-A1", "-B1", "-n"],
    ["-C1", "--passthru", "-n"],
    ["-A1", "--passthru", "-n"],
    ["--passthru", "-m", "1", "-n"],
    ["-m", "1", "-n"], ["-m", "2", "-n"],
    ["-m", "1", "-c"], ["-m", "1", "--count-matches"],
    ["-m", "1", "-v", "-n"], ["-m", "1", "-v", "-c"],
    ["-m", "1", "-A1", "-n"], ["-m", "1", "-C1", "-n"],
    ["-m", "0"], ["-m", "0", "-c"], ["-m", "0", "-c", "--include-zero"],
    ["-m", "0", "-l"], ["-m", "0", "--files-without-match"],
    ["-M", "3", "-n"], ["-M", "5", "-n"], ["-M", "8", "-n"],
    ["-M", "3", "--max-columns-preview", "-n"],
    ["-M", "5", "--max-columns-preview", "-n"],
    ["-M", "3", "-l"], ["-M", "3", "-c"], ["-M", "0", "-n"],
    ["-o", "-M", "3", "-n", "abcdef"],
    ["--stop-on-nonmatch", "-n"],
    ["-U", "--stop-on-nonmatch", "-n"],
]:
    add(*(["--sort", "path"] + flags + ["foo", FIX]))

# --- multiline ---
for pat in ["foo\\nbar", "foo", "a\\nb", "^foo$", "foo\\nbar|baz", "x*", ""]:
    for flags in [
        ["-U", "-n"], ["-U", "-o", "-n"], ["-U", "-c"],
        ["-U", "--count-matches"], ["-U", "-l"],
        ["-U", "-v", "-n"], ["-U", "-o", "-v"],
        ["-U", "-C1", "-n"], ["-U", "-B1", "-A1", "-n"],
        ["-U", "-M", "3", "-n"], ["-U", "-x", "-n"],
        ["-U", "-m", "1", "-n"], ["-U", "-m", "1", "-c"],
    ]:
        add(*(["--sort", "path"] + flags + [pat, FIX]))

# --- binary policy ---
for args in [
    ["-n", "foo", FIX + "/binary/with_nul.bin"],
    ["foo", FIX + "/binary/with_nul.bin"],
    ["-H", "foo", FIX + "/binary/with_nul.bin"],
    ["-o", "foo", FIX + "/binary/with_nul.bin"],
    ["-C1", "foo", FIX + "/binary/with_nul.bin"],
    ["--passthru", "foo", FIX + "/binary/with_nul.bin"],
    ["-c", "foo", FIX + "/binary/with_nul.bin"],
    ["--count-matches", "foo", FIX + "/binary/with_nul.bin"],
    ["-l", "foo", FIX + "/binary/with_nul.bin"],
    ["--files-without-match", "zzz", FIX + "/binary/with_nul.bin"],
    ["-a", "-n", "foo", FIX + "/binary/with_nul.bin"],
    ["-a", "-o", "foo", FIX + "/binary/with_nul.bin"],
    ["-a", "-c", "foo", FIX + "/binary/with_nul.bin"],
    ["--binary", "foo", FIX + "/binary/with_nul.bin"],
    ["-v", "zzz", FIX + "/binary/with_nul.bin"],
    ["-v", "foo", FIX + "/binary/with_nul.bin"],
    ["--sort", "path", "foo", FIX + "/binary"],
    ["--sort", "path", "--binary", "foo", FIX + "/binary"],
    ["--sort", "path", "-l", "--binary", "foo", FIX + "/binary"],
    ["--sort", "path", "-a", "foo", FIX + "/binary"],
    ["--sort", "path", "-c", "foo", FIX + "/binary"],
    ["--sort", "path", "-c", "--include-zero", "foo", FIX + "/binary"],
    ["--sort", "path", "--files-without-match", "foo", FIX + "/binary"],
    ["--sort", "path", "--files-without-match", "--binary", "foo", FIX + "/binary"],
]:
    add(*args)

# --- CRLF and null-data ---
for args in [
    ["-n", "foo", FIX + "/crlf/crlf.txt"],
    ["-o", "foo", FIX + "/crlf/crlf.txt"],
    ["--crlf", "-n", "foo", FIX + "/crlf/crlf.txt"],
    ["--crlf", "-o", "foo", FIX + "/crlf/crlf.txt"],
    ["--crlf", "-U", "-n", "foo\\r", FIX + "/crlf/crlf.txt"],
    ["--crlf", "-x", "-n", "foo", FIX + "/crlf/crlf.txt"],
    ["--sort", "path", "-n", "foo", FIX + "/crlf"],
    ["--sort", "path", "--crlf", "-n", "foo", FIX + "/crlf"],
    ["--crlf", "-n", "foo\\r", FIX + "/crlf/crlf.txt"],
    ["foo\\nbar", FIX + "/basic/a.txt"],
    ["\\x0a", FIX + "/basic/a.txt"],
    ["-F", "foo\\nbar", FIX + "/basic/a.txt"],
    ["-P", "\\n", FIX + "/multiline/ml.txt"],
]:
    add(*args)

# --- unicode / files with no trailing newline / empty files ---
for args in [
    ["-n", "foo", FIX + "/basic/nonl.txt"],
    ["-o", "foo", FIX + "/basic/nonl.txt"],
    ["foo", FIX + "/basic/empty.txt"],
    ["-c", "--include-zero", "foo", FIX + "/basic/empty.txt"],
    ["--files-without-match", "foo", FIX + "/basic/empty.txt"],
    ["-n", "café", FIX + "/unicode/utf8.txt"],
    ["-i", "ça", FIX + "/unicode/utf8.txt"],
    ["-S", "Café", FIX + "/unicode/utf8.txt"],
    ["-n", "é", FIX + "/unicode/wide.txt"],
    ["-M", "4", "-n", "é", FIX + "/unicode/wide.txt"],
    ["-M", "5", "--max-columns-preview", "-n", "é", FIX + "/unicode/wide.txt"],
    ["-M", "4", "--max-columns-preview", "-n", "a", FIX + "/unicode/wide.txt"],
    ["-U", "-n", "é\\n", FIX + "/unicode/wide.txt"],
]:
    add(*args)

# --- multiple patterns and fixed strings ---
for args in [
    ["--sort", "path", "-e", "foo", "-e", "bar", FIX],
    ["--sort", "path", "-o", "-e", "foo", "-e", "bar", FIX],
    ["--sort", "path", "--count-matches", "-e", "foo", "-e", "bar", FIX],
    ["-e", "foo", "-e", "bar", FIX + "/patterns/target.txt"],
    ["-o", "-e", "foo", "-e", "foo_bar", FIX + "/patterns/target.txt"],
    ["-F", "-o", "-e", "a.c", "-e", "abc", FIX + "/patterns/target.txt"],
    ["-w", "-e", "foo_bar", FIX + "/patterns/target.txt"],
    ["-x", "-n", "abc", FIX + "/patterns/target.txt"],
    ["-x", "-n", "a.*", FIX + "/patterns/target.txt"],
    ["-P", "(a)\\1", FIX + "/patterns/target.txt"],
    ["-P", "-o", "foo(?=_bar)", FIX + "/patterns/target.txt"],
    ["-P", "-o", "(?<=foo)-bar", FIX + "/patterns/target.txt"],
    ["-P", "-n", "\\p{Lu}+", FIX + "/unicode/utf8.txt"],
    ["-P", "-U", "-n", "foo\\nbar", FIX + "/multiline/ml.txt"],
    ["-U", "--multiline-dotall", "-n", "foo.bar", FIX + "/multiline/ml.txt"],
    ["-U", "--multiline-dotall", "-o", "-n", "a.b", FIX + "/multiline/partial.txt"],
    ["--crlf", "--multiline-dotall", "-n", "foo.bar", FIX + "/crlf/crlf.txt"],
    ["-f", FIX + "/patterns/pats.txt", FIX + "/patterns/target.txt"],
    ["-f", FIX + "/patterns/pats.txt", "-o", "--sort", "path", FIX + "/patterns"],
    ["--sort", "path", "-u", "foo", FIX + "/ignore/root"],
    ["--sort", "path", "-uu", "foo", FIX + "/ignore/root"],
]:
    add(*args)

# --- sorting, multi-root, ignore integration, errors ---
for args in [
    ["--sort", "path", "foo", FIX + "/nested"],
    ["--sortr", "path", "foo", FIX + "/nested"],
    ["--sort-files", "foo", FIX + "/nested"],
    ["--sort", "none", "foo", FIX + "/basic/a.txt"],
    ["--sort", "bogus", "foo", FIX],
    ["--sort", "path", "foo", FIX + "/ignore/root"],
    ["--sort", "path", "--no-ignore", "foo", FIX + "/ignore/root"],
    ["--sort", "path", "-t", "txt", "foo", FIX + "/nested"],
    ["--sort", "path", "-g", "*.txt", "foo", FIX + "/nested"],
    ["--sort", "path", "foo", FIX + "/nested", FIX + "/basic"],
    ["--sort", "path", "-H", "foo", FIX + "/basic/a.txt"],
    ["--sort", "path", "-I", "foo", FIX + "/basic/a.txt"],
    ["-H", "-n", "foo", FIX + "/basic/a.txt"],
    ["--sort", "path", "-c", "foo", FIX + "/basic/a.txt"],
    ["-c", "foo", FIX + "/basic/a.txt"],
    ["--sort", "path", "foo", FIX + "/no-such-file"],
    ["foo", FIX + "/no-such-file"],
    ["--no-messages", "foo", FIX + "/no-such-file"],
    ["--sort", "path", "foo", FIX + "/no-such-file", FIX + "/basic/a.txt"],
    ["-q", "foo", FIX + "/no-such-file", FIX + "/basic/a.txt"],
    ["-q", "zzz", FIX + "/no-such-file"],
    ["--sort", "path", "foo", FIX + "/nosearch", "-t", "py"],
    ["-P", "(", FIX + "/basic/a.txt"],
    ["foo\\nbar", FIX + "/basic/a.txt"],
    ["--crlf", "foo\\r", FIX + "/crlf/crlf.txt"],
]:
    add(*args)

# --- stdin cases (stdin is a pipe, so no path means search stdin) ---
STDIN_CASES = [
    (["foo"], b"foo\nbar\n"),
    (["-n", "foo"], b"foo\nfoo\n"),
    (["-c", "foo"], b"foo\nfoo\n"),
    (["--count-matches", "foo"], b"foo foo\n"),
    (["-l", "foo"], b"foo\n"),
    (["--files-without-match", "zzz"], b"foo\n"),
    (["--files-without-match", "foo"], b"foo\n"),
    (["-H", "foo"], b"foo\n"),
    (["-H", "-n", "foo"], b"foo\n"),
    (["-o", "foo"], b"foofoo\n"),
    (["--passthru", "foo"], b"foo\nbar\n"),
    (["-v", "foo"], b"foo\nbar\n"),
    (["-M", "2", "-n", "foo"], b"foo\n"),
    (["-m", "1", "foo"], b"foo\nfoo\n"),
    (["--null-data", "-a", "foo"], b"foo\0bar\0"),
    (["foo", "-"], b"foo\n"),
    (["-n", "-H", "foo", "-"], b"foo\n"),
    (["foo"], b""),
    (["foo"], b"binary\x00foo\n"),
    (["-c", "--include-zero", "foo"], b""),
]


def main():
    if not os.path.exists(BIN):
        print("search_diff: binary not found: %s" % BIN, file=sys.stderr)
        return 2
    fails = 0
    total = 0
    for args in CASES:
        total += 1
        ra, oa, ea = run([RG, "--no-config"] + args)
        rb, ob, eb = run([BIN] + args)
        if (ra, oa, ea) != (rb, ob, eb):
            fails += 1
            print("FAIL", " ".join(args), "rc rg=%d bin=%d" % (ra, rb))
            if oa != ob:
                print("  out rg :", repr(oa[:400]))
                print("  out bin:", repr(ob[:400]))
            if ea != eb:
                print("  err rg :", repr(ea[:300]))
                print("  err bin:", repr(eb[:300]))
    for args, inp in STDIN_CASES:
        total += 1
        ra, oa, ea = run([RG, "--no-config"] + args, inp)
        rb, ob, eb = run([BIN] + args, inp)
        if (ra, oa, ea) != (rb, ob, eb):
            fails += 1
            print("FAIL(stdin)", " ".join(args), "rc rg=%d bin=%d" % (ra, rb),
                  "input=" + repr(inp))
            if oa != ob:
                print("  out rg :", repr(oa[:400]))
                print("  out bin:", repr(ob[:400]))
            if ea != eb:
                print("  err rg :", repr(ea[:300]))
                print("  err bin:", repr(eb[:300]))
    print("search_diff: %d/%d checks passed" % (total - fails, total))
    return 0 if fails == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
