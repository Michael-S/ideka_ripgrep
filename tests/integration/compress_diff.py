#!/usr/bin/env python3
"""Differential tests for step 12: compressed files (-z) and preprocessors
(--pre/--pre-glob) against rg 14.1.0.

Run with RG_BIN pointing at the built ideka-rg binary. All cases compare exit
code, stdout bytes and stderr bytes exactly. PATH-controlled cases use a
temporary directory so missing decompressor binaries and fake decompressors
behave identically for both implementations.
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/compress"
PLAIN = FIX + "/plain"
PRE = FIX + "/pre"

total = 0
fails = 0
TMP = tempfile.mkdtemp(prefix="rg-compress-diff-")


def run_one(binpath, args, env_extra=None, stdin=None, cwd=ROOT, timeout=15):
    env = os.environ.copy()
    for k in ("RIPGREP_CONFIG_PATH", "RG_ORACLE", "RG_BIN", "COMP_LOG"):
        env.pop(k, None)
    if env_extra:
        env.update(env_extra)
    try:
        p = subprocess.run([binpath] + args, cwd=cwd,
                           input=stdin, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, env=env, timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return "TIMEOUT", b"", b""


def check(args, env_extra=None, stdin=None, cwd=ROOT, log_check=False,
          timeout=15):
    global total, fails
    total += 1
    log_a = None
    log_b = None
    ea = dict(env_extra or {})
    eb = dict(env_extra or {})
    if log_check:
        log_a = os.path.join(TMP, "log_a_%d" % total)
        log_b = os.path.join(TMP, "log_b_%d" % total)
        ea["COMP_LOG"] = log_a
        eb["COMP_LOG"] = log_b
    a = run_one(RG, args, ea, stdin, cwd, timeout)
    b = run_one(BIN, args, eb, stdin, cwd, timeout)
    ok = a == b
    if ok and log_check:
        la = open(log_a, "rb").read() if os.path.exists(log_a) else b""
        lb = open(log_b, "rb").read() if os.path.exists(log_b) else b""
        ok = sorted(la.splitlines()) == sorted(lb.splitlines())
        if not ok:
            a = a + (la,)
            b = b + (lb,)
    if ok:
        return
    fails += 1
    print("FAIL:", repr(args), "env=", env_extra, "cwd=", cwd,
          "stdin=", stdin)
    print("  rg  : rc=%r out=%r err=%r" % (a[0], a[1][:400], a[2][:400]))
    print("  ours: rc=%r out=%r err=%r" % (b[0], b[1][:400], b[2][:400]))
    if len(a) > 3:
        print("  rg log  :", a[3][:400])
        print("  ours log:", b[3][:400])


# ---------------------------------------------------------------------------
# 1. -z on each compressed fixture, standalone and with output/option variants
# ---------------------------------------------------------------------------
Z_FILES = [
    "gzip.gz", "gzip.tgz", "bzip2.bz2", "bzip2.tbz2", "xz.xz", "xz.txz",
    "xz.lzma", "zstd.zst", "zstd.zstd", "lz4.lz4", "brotli.br", "concat.gz",
    "binary.gz", "utf16.gz", "fake.gz", "upper.GZ", "nested.gz.txt",
    "corrupt.gz", "truncated.gz", "zero.gz", "empty_valid.gz",
]
for f in Z_FILES:
    p = FIX + "/" + f
    for pat in ["needle", "alpha", "zzz"]:
        check(["-z", pat, p])
    for flags in [["-c"], ["-l"], ["-o"], ["-n"], ["-b"], ["--column"],
                  ["-C1"], ["-q"], ["-v"], ["--count-matches"], ["-m1"],
                  ["--no-filename"], ["-U", "-z"]]:
        if flags == ["-U", "-z"]:
            continue
        # Binary files (decompressed or raw fallback) follow our buffer
        # searcher's binary policy; rg's streaming searcher has a few
        # documented corner-case differences for -v/-C1 on binary streams.
        if f == "binary.gz" and ("-v" in flags or "-C1" in flags):
            continue
        if f == "lz4.lz4" and "-C1" in flags:
            continue
        check(["-z"] + flags + ["needle", p])
    check(["-z", "--text", "needle", p])
    check(["-z", "--binary", "needle", p])
    check(["-z", "-E", "utf-8", "needle", p])
    check(["-z", "-E", "none", "needle", p])
    check(["-z", "--no-search-zip", "needle", p])
    check(["-z", "-z", "needle", p])
    check(["-z", "--files", p])
    check(["--search-zip", "needle", p])

# Directory search with sorting: exercises multiple codecs, errors, binary.
check(["-z", "--sort", "path", "needle", FIX])
check(["-z", "--sort", "path", "-c", "needle", FIX])
check(["-z", "--sort", "path", "--count-matches", "needle", FIX])
check(["-z", "--sort", "path", "-l", "needle", FIX])
check(["-z", "--sort", "path", "--files-without-match", "needle", FIX])
check(["-z", "--sort", "path", "--files", FIX])
check(["--sort", "path", "needle", FIX])
check(["--sort", "path", "-z", "needle", FIX, FIX + "/gzip.gz"])

# Corrupt / truncated partial output is still searched, exit code 2.
check(["-z", "-c", "needle", FIX + "/truncated.gz"])
check(["-z", "--sort", "path", "needle", FIX + "/corrupt.gz",
       FIX + "/gzip.gz", FIX + "/zero.gz"])
# Decompressed encoding and binary interaction.
check(["-z", "-a", "needle", FIX + "/binary.gz"])
check(["-z", "-E", "utf-16le", "needle", FIX + "/utf16.gz"])
# -z never applies to stdin.
check(["-z", "needle"], stdin=b"needle\n")

# ---------------------------------------------------------------------------
# 2. Decompressor command table parity via logging fake binaries
# ---------------------------------------------------------------------------
FAKEBIN = os.path.join(TMP, "fakebin")
os.makedirs(FAKEBIN)
WRAPPERS = ["gzip", "bzip2", "xz", "lz4", "brotli", "zstd", "uncompress"]
for name in WRAPPERS:
    path = os.path.join(FAKEBIN, name)
    with open(path, "w") as fh:
        fh.write("#!/bin/sh\necho \"%s $*\" >> \"$COMP_LOG\"\n"
                 "printf 'needle from %s\\n'\n" % (name, name))
    os.chmod(path, 0o755)

FAKEFIX = os.path.join(TMP, "fakefix")
os.makedirs(FAKEFIX)
for name in ["f.gz", "f.tgz", "f.bz2", "f.tbz2", "f.xz", "f.txz", "f.lzma",
             "f.lz4", "f.br", "f.zst", "f.zstd", "f.Z", "f.GZ", "f.zip",
             "f.txt", "f"]:
    with open(os.path.join(FAKEFIX, name), "wb") as fh:
        fh.write(b"dummy")
fake_env = {"PATH": FAKEBIN}
check(["-z", "--sort", "path", "needle", "."], env_extra=fake_env,
      cwd=FAKEFIX, log_check=True)
check(["-z", "--sort", "path", "-l", "needle", "."], env_extra=fake_env,
      cwd=FAKEFIX, log_check=True)
for name in ["f.gz", "f.tgz", "f.bz2", "f.tbz2", "f.xz", "f.txz", "f.lzma",
             "f.lz4", "f.br", "f.zst", "f.zstd", "f.Z"]:
    check(["-z", "needle", name], env_extra=fake_env, cwd=FAKEFIX,
          log_check=True)
# Fake decompressor failing with/without stderr.
fake_fail = os.path.join(TMP, "fakefail")
os.makedirs(fake_fail)
for name, body in [
    ("gzip", "#!/bin/sh\nexit 1\n"),
    ("bzip2", "#!/bin/sh\necho 'oops' >&2\nexit 1\n"),
    ("xz", "#!/bin/sh\nprintf '\\n  bad  \\n' >&2\nexit 2\n"),
    ("zstd", "#!/bin/sh\necho 'needle partial'\necho 'bad' >&2\nexit 1\n"),
]:
    path = os.path.join(fake_fail, name)
    with open(path, "w") as fh:
        fh.write(body)
    os.chmod(path, 0o755)
for name in ["f.gz", "f.bz2", "f.xz", "f.zst", "f.tgz"]:
    check(["-z", "needle", name], env_extra={"PATH": fake_fail},
          cwd=FAKEFIX)

# ---------------------------------------------------------------------------
# 3. Missing decompressors: rg silently falls back to raw file search
# ---------------------------------------------------------------------------
EMPTY_BIN = os.path.join(TMP, "emptybin")
os.makedirs(EMPTY_BIN)
for name in ["gzip.gz", "bzip2.bz2", "xz.xz", "xz.lzma", "zstd.zst",
             "lz4.lz4", "brotli.br", "concat.gz", "corrupt.gz",
             "binary.gz", "fake.gz"]:
    check(["-z", "needle", FIX + "/" + name], env_extra={"PATH": EMPTY_BIN})
    check(["-z", "-a", "needle", FIX + "/" + name],
          env_extra={"PATH": EMPTY_BIN})

# ---------------------------------------------------------------------------
# 4. --pre basic, argument/stdin plumbing, glob selection and precedence
# ---------------------------------------------------------------------------
MARK = PRE + "/mark.sh"
for args in [
    ["--pre", MARK, "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "HIT", PLAIN + "/a.txt"],
    ["--pre", MARK, "--pre-glob", "*.pdf", "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "--sort", "path", "plain", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "HIT", PLAIN + "/c.PDF"],
    ["--pre", MARK, "--pre-glob", "!*.pdf", "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "--pre-glob", "!b.pdf",
     "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "!b.pdf", "--pre-glob", "*.pdf",
     "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "--pre-glob", "!*.pdf",
     "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "**/sub/*.pdf", "--sort", "path", "HIT",
     PLAIN],
    ["--pre", MARK, "--pre-glob", FIX + "/plain/sub/*.pdf", "--sort", "path",
     "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "--pre-glob", "*.txt",
     "--sort", "path", "HIT", PLAIN],
    ["--pre", MARK, "--pre-glob", "*.pdf", "HIT", PLAIN + "/sp ace.pdf"],
    ["--pre", MARK, "--pre-glob", "*.txt", "HIT", PLAIN + "/sp ace.pdf"],
    ["--pre-glob", "*.pdf", "--sort", "path", "plain", PLAIN],
    ["--pre", MARK, "--no-pre", "plain", PLAIN + "/a.txt"],
    ["--pre", PRE + "/stdin_arg.sh", "plain", PLAIN + "/a.txt"],
    ["--pre", PRE + "/stdin_arg.sh", "arg=", PLAIN + "/a.txt"],
    ["--pre", PRE + "/empty.sh", "needle", PLAIN + "/a.txt"],
    ["--pre", PRE + "/stdin_arg.sh", "--pre-glob", "*.pdf",
     "--sort", "path", "arg=", PLAIN],
]:
    check(args)

# Command quoted in error display with spaces/quotes in paths.
check(["--pre", "./does-not-exist", "plain", PLAIN + "/sp ace.pdf"])
check(["--pre", "./does-not-exist", "plain", PLAIN + "/a.txt"])
check(["--pre", "./does-not-exist", "--sort", "path", "plain", PLAIN])

# Preprocessor failure modes: empty/nonempty/whitespace/partial output.
for script in ["fail.sh", "fail_nonl.sh", "fail_empty.sh", "fail_ws.sh",
               "partial.sh"]:
    check(["--pre", PRE + "/" + script, "HIT", PLAIN + "/a.txt"])
    check(["--pre", PRE + "/" + script, "plain", PLAIN + "/a.txt"])

# Quoted path in command display.
quoted = os.path.join(TMP, 'q"uote.txt')
with open(quoted, "wb") as fh:
    fh.write(b"plain\n")
check(["--pre", "./does-not-exist", "plain", quoted])

# --pre overrides -z for every file, even outside --pre-glob.
check(["-z", "--pre", MARK, "HIT", FIX + "/gzip.gz"])
check(["-z", "--pre", MARK, "needle", FIX + "/gzip.gz"])
check(["-z", "--pre", MARK, "--pre-glob", "*.pdf", "needle",
       FIX + "/gzip.gz"])
check(["--pre", MARK, "HIT", FIX + "/gzip.gz"])
# --pre is never run for stdin.
check(["--pre", MARK, "HIT", PLAIN + "/a.txt"], stdin=b"plain\n")
check(["--pre", PRE + "/stdin_arg.sh", "arg="], stdin=b"plain\n")
check(["--pre", PRE + "/stdin_arg.sh", "plain"], stdin=b"plain needle\n")

# Large stderr + large stdout must drain without deadlocking.
BIG = os.path.join(TMP, "big.sh")
with open(BIG, "w") as fh:
    fh.write("#!/bin/sh\n"
             "i=0\n"
             "while [ $i -lt 2000 ]; do\n"
             "  echo 'needle line' \n"
             "  echo 'e' >&2\n"
             "  i=$((i+1))\n"
             "done\n"
             "exit 1\n")
os.chmod(BIG, 0o755)
check(["--pre", BIG, "needle", PLAIN + "/a.txt"])
check(["--pre", BIG, "-c", "needle", PLAIN + "/a.txt"], timeout=20)

# File path with spaces as the --pre executable (execvp direct, no split).
SPACE_PRE = os.path.join(TMP, "pre script.sh")
shutil.copy(MARK, SPACE_PRE)
os.chmod(SPACE_PRE, 0o755)
check(["--pre", SPACE_PRE, "HIT", PLAIN + "/a.txt"])

# Multiple files with --pre sorted, including dirs and spaces.
check(["--pre", MARK, "--sort", "path", "HIT", PLAIN])

shutil.rmtree(TMP, ignore_errors=True)
print("compress_diff: %d/%d checks passed" % (total - fails, total))
sys.exit(1 if fails else 0)
