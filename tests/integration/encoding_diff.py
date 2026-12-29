#!/usr/bin/env python3
"""Differential tests for step 11: encodings, BOM detection and binary policy
against rg 14.1.0."""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")
BIN = os.environ.get("RG_BIN", os.path.join(ROOT, "build", "main", "main"))
FIX = "tests/corpus/encoding"

CASES = []


def add(*args):
    CASES.append([str(a) for a in args])


# --- automatic BOM detection (UTF-8, UTF-16LE/BE; UTF-32 not supported) ---
for f in ["utf8_bom.txt", "utf16le_bom.txt", "utf16be_bom.txt",
          "utf32le_bom.txt", "utf32be_bom.txt", "utf8_double_bom.txt",
          "utf16le_double_bom.txt", "utf16_odd.txt", "utf16_lone_surrogate.txt"]:
    for pat in ["hello", "café", "second", "^hello", "hello.world"]:
        add(pat, FIX + "/" + f)
    for flags in [["-b"], ["--column"], ["-c"], ["-o"], ["-v"], ["-n"],
                  ["-C1", "second"], ["-U", "hello\\nsecond"]]:
        add(*(flags + ["hello", FIX + "/" + f]))

# --- --no-encoding resets to auto; -E auto/none ---
for flags in [["--no-encoding"], ["-E", "auto"], ["-E", "none"],
              ["--encoding=none"], ["--encoding", "auto"]]:
    for f in ["utf8_bom.txt", "utf16le_bom.txt", "utf16be_bom.txt"]:
        add(*(flags + ["hello", FIX + "/" + f]))
        add(*(flags + ["-a", "hello", FIX + "/" + f]))

# --- explicit encoding labels ---
LABEL_FILES = [
    ("utf-8", ["utf8_no_bom.txt", "utf8_bom.txt", "bad_utf8.txt"]),
    ("latin1", ["latin1.txt", "utf8_bom.txt"]),
    ("iso-8859-1", ["latin1.txt"]),
    ("cp1252", ["win1252.txt"]),
    ("windows-1252", ["win1252.txt"]),
    ("shift_jis", ["shift_jis.txt"]),
    ("sjis", ["shift_jis.txt"]),
    ("euc-jp", ["euc_jp.txt"]),
    ("gbk", ["gbk.txt"]),
    ("gb18030", ["gbk.txt"]),
    ("big5", ["big5.txt"]),
    ("koi8-r", ["koi8r.txt"]),
    ("windows-1251", ["win1251.txt"]),
    ("iso-8859-2", ["iso8859_2.txt"]),
    ("utf-16le", ["utf16le_bom.txt", "utf16le_no_bom.txt"]),
    ("utf-16be", ["utf16be_bom.txt"]),
    ("x-user-defined", ["xuser.txt", "latin1.txt"]),
]
for label, files in LABEL_FILES:
    for f in files:
        for pat in ["hello", "café", "second", "world", "Привет", "你好",
                    "こんにちは", "Zażółć"]:
            add("-E", label, pat, FIX + "/" + f)
        add("-E", label, "-b", "hello", FIX + "/" + f)
        add("-E", label, "--column", "hello", FIX + "/" + f)
        add("-E", label, "-c", "hello", FIX + "/" + f)
        add("-E", label, "-o", "hello", FIX + "/" + f)
        add("-E", label, "--crlf", "hello", FIX + "/" + f)
        add("-E", label, "-U", "hello\\nsecond", FIX + "/" + f)

# --- invalid / unsupported encoding labels ---
for flags in [["-E", "bogus"], ["--encoding=bogus"], ["-Ebogus"],
              ["-E", "latin-1"], ["-E", "utf-32le"], ["-E", "utf-32"],
              ["-E", "replacement"], ["-E", "hz-gb-2312"],
              ["-E", "euc_kr"], ["--encoding", "utf16le"]]:
    add(*(flags + ["hello", FIX + "/utf8_bom.txt"]))

# --- binary detection interaction ---
for flags in [[], ["--text"], ["--binary"], ["-a"]]:
    add(*(flags + ["hello", FIX + "/utf16_nul.txt"]))
    add(*(flags + ["ab", FIX + "/utf16_nul.txt"]))
    add(*(flags + ["-E", "utf-16le", "hello", FIX + "/utf16_nul.txt"]))
    add(*(flags + ["-E", "none", "hello", FIX + "/utf16le_bom.txt"]))
    add(*(flags + ["-E", "none", "hello", FIX + "/utf16le_no_bom.txt"]))
    add(*(flags + ["hello", FIX + "/utf16le_no_bom.txt"]))
    add(*(flags + ["-E", "utf-16le", "hello", FIX + "/utf16le_no_bom.txt"]))

# --- deterministic directory search across the encoding corpus ---
for flags in [[], ["-E", "utf-8"], ["-E", "latin1"], ["-E", "utf-16le"]]:
    add(*(flags + ["--sort=path", "hello", FIX]))
    add(*(flags + ["--sort=path", "-l", "hello", FIX]))


def run(binpath, args):
    env = os.environ.copy()
    env.pop("RIPGREP_CONFIG_PATH", None)
    env.pop("RG_ORACLE", None)
    env.pop("RG_BIN", None)
    p = subprocess.run([binpath] + args, cwd=ROOT,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env)
    return p.returncode, p.stdout, p.stderr


total = 0
fails = 0
for args in CASES:
    total += 1
    a = run(RG, args)
    b = run(BIN, args)
    if a != b:
        fails += 1
        print("FAIL:", " ".join(args))
        print("  rg  : rc=%s out=%r err=%r" % (a[0], a[1][:200], a[2][:200]))
        print("  ours: rc=%s out=%r err=%r" % (b[0], b[1][:200], b[2][:200]))

print("encoding_diff: %d/%d checks passed" % (total - fails, total))
sys.exit(1 if fails else 0)
