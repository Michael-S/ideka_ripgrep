#!/usr/bin/env python3
"""Differential tests for step 10 output formats against rg 14.1.0.

Covers default non-TTY output, --color=always/never/auto, --colors specs,
headings, context/separators, -o, --vimgrep, --column, -b, --trim, --null,
--null-data, --path-separator, max-columns/preview, --stats (timestamps
normalized), TTY defaults via script(1) pseudo-terminal, invalid color /
path-separator diagnostics, and broken-pipe behavior.
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/search"
TRIM = "tests/corpus/output/trim.txt"

CASES = []


def add(*args):
    CASES.append(list(args))


# --- default non-TTY / filename / line-number / heading modes ---
for flags in [[], ["-n"], ["-H"], ["-n", "-H"], ["-I"], ["-N"],
              ["--heading"], ["--heading", "-H", "-n"], ["--heading", "-n"],
              ["--no-heading", "-H", "-n"]]:
    add(*(flags + ["foo", FIX]))
    add(*(flags + ["foo", FIX + "/basic/a.txt"]))

# --- colors ---
for flags in [
    [], ["-n"], ["-H"], ["-n", "-H"], ["--heading", "-n", "-H"],
    ["-o"], ["-o", "-n"], ["-C1", "-n"], ["-A1", "-B1", "-n"],
    ["--passthru", "-n"], ["-v", "-n"], ["-c", "-H"], ["-l"],
    ["--files-without-match"], ["-M", "3", "-n"],
    ["-M", "3", "--max-columns-preview", "-n"],
]:
    add(*(["--color=always"] + flags + ["foo", FIX]))

# --- -o ---
for flags in [["-o"], ["-o", "-n"], ["-o", "-b"], ["-o", "--column"],
              ["-o", "--column", "-b", "-n"], ["-o", "-M", "3", "-n"],
              ["-o", "-M", "3", "--max-columns-preview", "-n"],
              ["-o", "-C1", "-n"]]:
    add(*(flags + ["foo", FIX]))
    add(*(["--color=always"] + flags + ["foo", FIX]))

# --- vimgrep ---
for flags in [["--vimgrep"], ["--vimgrep", "-o"], ["--vimgrep", "-b"],
              ["--vimgrep", "--column"], ["--vimgrep", "--heading"],
              ["--vimgrep", "-I"], ["--vimgrep", "-n"],
              ["--vimgrep", "-C1", "-n"], ["--vimgrep", "-v"],
              ["--vimgrep", "-M", "3"],
              ["--vimgrep", "-M", "3", "--max-columns-preview"],
              ["--vimgrep", "-o", "-C1"],
              ["--vimgrep", "--field-context-separator=~", "-C1"]]:
    add(*(flags + ["foo", FIX]))
    add(*(["--color=always"] + flags + ["foo", FIX]))

# --- field/context/path separators ---
for flags in [
    ["--field-match-separator=::", "-n"],
    ["--field-context-separator=~", "-C1", "-n"],
    ["--field-match-separator=", "-n"],
    ["--field-context-separator=", "-C1", "-n"],
    ["--context-separator=XX", "-C1", "-n"],
    ["--no-context-separator", "-C1", "-n"],
    ["--context-separator=", "-C1", "-n"],
    ["--path-separator=@", "-H", "-n"],
    ["--path-separator=@", "--heading", "-H", "-n"],
    ["--path-separator=", "-H", "-n"],
]:
    add(*(flags + ["foo", FIX]))

# --- --null and --null-data ---
for flags in [
    ["-0", "-H", "-n"], ["-0", "-H"], ["-0", "--heading", "-H", "-n"],
    ["-0", "-c", "-H"], ["-0", "-l"], ["-0", "--vimgrep"], ["-0", "-C1", "-n"],
    ["--null-data", "-n"], ["--null-data", "-H", "-n"],
    ["--null-data", "-c", "-H"], ["--null-data", "-C1", "-n"],
    ["--null-data", "-l"], ["--null-data", "--heading", "-H", "-n"],
    ["--null-data", "-o", "-n"],
]:
    add(*(flags + ["foo", FIX]))
    add(*(["--color=always"] + flags + ["foo", FIX]))

# --- column / byte offset / context / invert ---
for flags in [["--column", "-n"], ["-b", "-n"], ["--column", "-b", "-n"],
              ["--column", "-b", "-n", "-C1"], ["--column", "-v", "-n"],
              ["--column", "-o", "-n"], ["-b", "-o", "-n"],
              ["--column", "-b", "-o", "-n"]]:
    add(*(flags + ["foo", FIX]))

# --- trim ---
for flags in [["--trim", "-n"], ["--trim", "-o", "-n"],
              ["--trim", "--column", "-b", "-n"], ["--trim", "-C1", "-n"],
              ["--trim", "--passthru", "-n"], ["--trim", "--vimgrep"],
              ["--trim", "-M", "4", "--max-columns-preview", "-n"],
              ["--trim", "--color=always", "-n"],
              ["--trim", "--color=always", "-C1", "-n"]]:
    add(*(flags + ["foo", TRIM]))
    add(*(flags + [" foo", TRIM]))

# --- pretty ---
for flags in [["-p"], ["-p", "--no-heading"], ["-p", "-N"],
              ["-p", "--color=never"], ["--color=never", "-p"]]:
    add(*(flags + ["foo", FIX + "/basic/a.txt"]))

# --- --colors styles and specs ---
for flags in [
    ["--color=always", "--colors", "match:fg:blue"],
    ["--color=always", "--colors", "match:style:underline", "--colors", "match:style:bold"],
    ["--color=always", "--colors", "path:fg:red", "--colors", "path:bg:yellow",
     "--colors", "path:style:underline"],
    ["--color=always", "--colors", "line:bg:blue"],
    ["--color=always", "--colors", "column:fg:red", "--column", "-b", "-n"],
    ["--color=always", "--colors", "match:fg:0,128,255"],
    ["--color=always", "--colors", "match:fg:196"],
    ["--color=always", "--colors", "match:bg:blue"],
    ["--color=always", "--colors", "match:bg:0x10,0x20,0x30"],
    ["--color=always", "--colors", "match:fg:0x1f"],
    ["--color=always", "--colors", "match:style:intense"],
    ["--color=always", "--colors", "match:fg:red", "--colors", "match:style:intense"],
    ["--color=always", "--colors", "match:style:bold", "--colors", "match:style:nobold"],
    ["--color=always", "--colors", "match:none", "-M", "3",
     "--max-columns-preview", "-n"],
    ["--color=always", "--colors", "path:none", "-H"],
    ["--color=always", "--colors", "line:none", "-n"],
    ["--color=always", "--colors", "column:none", "--column"],
    ["--color=always", "--colors", "path:fg:white", "--colors", "path:style:underline",
     "--colors", "path:style:nounderline"],
]:
    add(*(flags + ["foo", FIX]))

# --- max-columns preview across color/vimgrep/wide values ---
for M in ["1", "2", "3", "7", "9"]:
    for pre in [[], ["--color=always"], ["--vimgrep"]]:
        add(*(["--sort", "path"] + pre + ["-M", M, "--max-columns-preview", "-n", "foo", FIX]))

# --- stats (time lines normalized) ---
for flags in [
    ["--stats"], ["--stats", "-n"], ["--stats", "-c", "-H"], ["--stats", "-l"],
    ["--stats", "-o"], ["--stats", "--heading", "-n"], ["--stats", "-C1", "-n"],
    ["--stats", "-M", "3", "-n"], ["--stats", "-q"], ["--stats", "zzz"],
    ["--stats", "-c", "--include-zero", "zzz"], ["--stats", "--files-without-match"],
    ["--stats", "--vimgrep"], ["--stats", "-M", "3", "--max-columns-preview"],
    ["--stats", "-U"], ["--stats", "-C1"], ["--stats", "-i"],
]:
    add(*(flags + ["foo", FIX]))

# --- multiline output details ---
for flags in [["-U", "--column", "-n"], ["-U", "--column", "-o", "-n"],
              ["-U", "-b", "-o", "-n"], ["-U", "--vimgrep"],
              ["-U", "--vimgrep", "-o"], ["-U", "-n"],
              ["-U", "--color=always", "-n"],
              ["-U", "-M", "3", "--max-columns-preview", "-n"],
              ["-U", "--color=always", "-M", "3", "--max-columns-preview", "-n"]]:
    add(*(flags + ["foo\\nbar", FIX + "/multiline/ml.txt"]))

# --- invalid flags: exact stderr and exit code ---
for flags in [
    ["--colors", "bogus:fg:red"], ["--colors", "match:fg:purple"],
    ["--colors", "match:fgb:red"], ["--colors", "match"], ["--colors", "match:fg"],
    ["--colors", "match:fg:0,1"], ["--colors", "match:fg:256"],
    ["--colors", "match:style:italic"], ["--color=bogus"],
    ["--path-separator=ab"],
]:
    add(*(flags + ["foo", FIX]))


def norm(b):
    out = []
    for line in b.split(b"\n"):
        if b" seconds spent searching" in line:
            out.append(b"<TIME>")
        elif line.endswith(b" seconds") and any(c.isdigit() for c in line.decode("latin1")):
            out.append(b"<TIME>")
        else:
            out.append(line)
    return b"\n".join(out)


fails = 0
total = 0
for raw in CASES:
    c = raw
    if FIX in c or TRIM in c:
        c = ["--sort", "path"] + c
    total += 1
    p1 = subprocess.run([RG] + c, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p2 = subprocess.run([BIN] + c, cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    a = (p1.returncode, norm(p1.stdout), p1.stderr)
    b = (p2.returncode, norm(p2.stdout), p2.stderr)
    if a != b:
        fails += 1
        print("FAIL:", " ".join(c))
        if a[0] != b[0]:
            print("  rc rg", a[0], "ours", b[0])
        if a[1] != b[1]:
            print("  stdout rg  :", repr(a[1][:300]))
            print("  stdout ours:", repr(b[1][:300]))
        if a[2] != b[2]:
            print("  stderr rg  :", repr(a[2][:300]))
            print("  stderr ours:", repr(b[2][:300]))
        if fails >= 25:
            break

# --- TTY defaults via script(1) pseudo-terminal ---
tty_cases = [
    ("foo --sort path " + FIX, {}),
    ("-N foo --sort path " + FIX, {}),
    ("--no-heading foo --sort path " + FIX, {}),
    ("foo --sort path " + FIX, {"TERM": "dumb"}),
    ("foo --sort path " + FIX, {"NO_COLOR": "1"}),
    ("foo --sort path " + FIX, {"TERM": ""}),
    ("--color=never foo --sort path " + FIX, {}),
    ("-p --no-heading foo " + FIX + "/basic/a.txt", {}),
    ("--vimgrep foo --sort path " + FIX, {}),
    ("--heading -C1 -n bar --sort path " + FIX, {}),
    ("-o -n foo --sort path " + FIX, {}),
    ("foo -H -n " + FIX + "/basic/a.txt", {}),
    ("--files --sort path " + FIX, {}),
    ("--files --sort path --color=never " + FIX, {}),
]
if shutil.which("script") is None:
    print("SKIP: script(1) not available; TTY cases not run")
else:
    for args, env_extra in tty_cases:
        env = os.environ.copy()
        env.pop("NO_COLOR", None)
        env["TERM"] = "xterm-256color"
        env.update(env_extra)
        total += 1
        p1 = subprocess.run(["script", "-qec", RG + " " + args, "/dev/null"],
                            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        p2 = subprocess.run(["script", "-qec", BIN + " " + args, "/dev/null"],
                            cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
        a = (p1.returncode, p1.stdout, p1.stderr)
        b = (p2.returncode, p2.stdout, p2.stderr)
        if a != b:
            fails += 1
            print("FAIL (tty):", args, env_extra)
            print("  rg  :", a[0], repr(a[1][:300]))
            print("  ours:", b[0], repr(b[1][:300]))

# --- broken pipe: closed stdout must not hang or die on SIGPIPE ---
tmpd = tempfile.mkdtemp(prefix="rgt10_")
try:
    big = os.path.join(tmpd, "big.txt")
    with open(big, "wb") as f:
        for i in range(1, 50001):
            f.write(("%d some padding text for the line\n" % i).encode())
    for label, binpath in [("rg", RG), ("ours", BIN)]:
        total += 1
        p = subprocess.Popen([binpath, "1", big], cwd=ROOT,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        p.stdout.readline()
        p.stdout.close()
        try:
            err = p.stderr.read()
            rc = p.wait(timeout=10)
        except subprocess.TimeoutExpired:
            p.kill()
            rc = -999
            err = b"timeout"
        if rc != 1 or err != b"":
            fails += 1
            print("FAIL (broken pipe %s): rc=%s stderr=%r" % (label, rc, err[:100]))
finally:
    shutil.rmtree(tmpd, ignore_errors=True)

print("output_diff: %d/%d checks passed" % (total - fails, total))
sys.exit(1 if fails else 0)
