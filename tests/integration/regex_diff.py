#!/usr/bin/env python3
"""Differential test for the step 07 regex engine against rg 14.1.0.

Compares byte spans of find_iter from match spans reported by `rg --json`
for a curated corpus of supported patterns, texts and flag combinations.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")


def rg_spans(driver, pattern, text, flags):
    cmd = [RG, "--no-config", "--json"] + flags + ["-e", pattern]
    p = subprocess.run(cmd, input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode not in (0, 1):
        return ("ERR", p.returncode)
    spans = []
    for line in p.stdout.splitlines():
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("type") == "match":
            base = ev["data"]["absolute_offset"]
            for sm in ev["data"]["submatches"]:
                spans.append((base + sm["start"], base + sm["end"]))
    return spans


def drv_spans(driver, pattern, text, flags):
    dflags = []
    for f in flags:
        if f in ("-i", "-S", "-w", "-x", "-F", "--no-unicode"):
            dflags.append(f)
        elif f == "--multiline":
            dflags.append("-U")
        elif f == "--multiline-dotall":
            dflags.append("--dotall")
    p = subprocess.run([driver] + dflags + ["--spans", pattern],
                       input=text, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode == 2:
        return ("ERR", 2)
    if p.returncode != 0:
        return ("DRVFAIL", p.returncode, p.stderr.decode(errors="replace"))
    spans = []
    for line in p.stdout.decode().splitlines():
        if line.strip():
            a, b = line.split()
            spans.append((int(a), int(b)))
    return spans


CORE_TEXTS = [
    b"xxabcbcdyy", b"ababc", b"foo bar foo_bar", b"a b\tc", b"abc", b"ABC",
    b"123abc456", b"a-z", b"]", b"-a", b"caf\xc3\xa9", b"\xc3\x89\xc3\xa9",
    b"xabcy", b"bab", b"aaab", b"color colour",
]

CORE_PATTERNS = [
    "abc", "a.c", "a.*c", "a.*?c", "a+", "a+?", "a?b", "ab|abc", "abc|ab",
    "(a|ab)c", "a(b|c)*d", "^abc", "abc$", r"\Aabc", r"abc\z", r"\bfoo\b",
    r"\Bfoo", "[abc]+", "[^abc]+", "[a-z]+", "[^a-z]+", "[a-zA-Z0-9_]+",
    r"\d+", r"\w+", r"\s+", r"\D+", r"\W+", r"\S+", "a{2}", "a{2,}",
    "a{2,3}", "a{0,2}", "a{2,3}?", "(ab)+", "(a+)(b+)", "((a)(b))",
    "(?:ab)+", "a**", "[A-Z]", "[[:alpha:]]+", "[[:upper:]]+",
    "[a-z&&[^aeiou]]+", "[[:digit:]]", "[a-f0-9]+", "[]]", "[a-]", "[-a]",
    "x*", "a*", r"\b", r"^", r"$", ".*", ".*?", "colou?r", "café",
    "[é]", "É", "[a-z&&[^b]]+",
]

FLAG_CASES = [
    ([], CORE_PATTERNS, CORE_TEXTS),
    (["-i"], [
        "abc", "café", "é", "[é]", "[a-z]+", "[^a-z]+",
        "(?i)abc", "[[:lower:]]", "[[:upper:]]", r"\bfoo\b", "colou?r",
    ], CORE_TEXTS),
    (["-S"], [
        "[abc]+", "[^a-z]+", "[A-Z]", "[A-C]", "[[:lower:]]", "[[:upper:]]",
        "abc", "Abc", "café", "É", r"\x41", r"\S",
    ], CORE_TEXTS),
    (["-w"], [
        "foo-", "[a-z]+-?", "foo-?", "abc", "a", "foo", "[a-z]+", r"\w+",
        "-bar", "",
    ], CORE_TEXTS),
    (["-x"], ["abc", "a.*", "a+", "a*", "", "[a-z]+", "ABC"], CORE_TEXTS),
    (["-F"], ["a.c", "a+b", "(x)", "[a]", "abc", "", "a\\b"], CORE_TEXTS),
    (["--no-unicode"], [
        "abc", r"\w+", r"\d+", r"\s+", ".", "café",
        "[é]", r"\x41",
    ], CORE_TEXTS),
    (["-i", "--no-unicode"], ["abc", r"\w+", "ABC"], CORE_TEXTS),
]

UNICODE_TEXTS = [
    b"caf\xc3\xa9", b"CAF\xc3\x89", b"\xc3\x89\xc3\xa9", b"\xce\xb1\xce\xb2\xce\xb3",
    b"\xd9\xa1\xd9\xa2\xd9\xa3", b"\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e",
    b"Stra\xc3\x9fe", b"\xc5\xbfs", b"kK\xe2\x84\xaa",
]
UNICODE_PATTERNS = [
    "é", "É", "[é]", "[é-ë]+", "[α-ω]+", r"\w+", r"\d+", r"\s+",
    "[[:alpha:]]+", "café", "(?i)CAFÉ", "(?i)straße",
]
UNICODE_FLAG_CASES = [
    ([], UNICODE_PATTERNS, UNICODE_TEXTS),
    (["-i"], UNICODE_PATTERNS, UNICODE_TEXTS),
    (["-S"], UNICODE_PATTERNS, UNICODE_TEXTS),
]

ML_TEXTS = [
    b"a\nb\n", b"abc\nb\n", b"x\ny\nz\n", b"aaa\nbbb\n", b"foo\nbar\n",
    b"a\n\nb\n", b"ab\n", b"a", b"b\n",
]
ML_PATTERNS = [
    "a.b", "a.*b", "a.*?b", "(?s)a.b", "(?s)a.*b", "^b", "a$", "^b$",
    r"\Ab", r"b\z", "a\nb", "a\n", "b\nc", "(?:a\n)?b", "x+",
    "a[\\s\\S]*b", "foo|bar", "(?m)^b", "[^\\n]+", "(?s:.)", "a.*",
    r"\ba\b", r"a{1,2}\nb",
]
ML_FLAG_CASES = [
    (["--multiline"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "--multiline-dotall"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "-i"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "-w"], ML_PATTERNS, ML_TEXTS),
]

INVALID_PATTERNS = [
    "(", ")", "[a", "a{", "*", "a{2,1}", "\\", "\\q", "[z-a]", "(?=a)",
    "(?<=a)", "(?i", "(?", "(?P<>a)", "[a-\\d]",
]


def main():
    if len(sys.argv) < 2:
        print("usage: regex_diff.py <regex_driver>", file=sys.stderr)
        return 2
    driver = sys.argv[1]
    total = 0
    failed = 0
    for flags, patterns, texts in FLAG_CASES + UNICODE_FLAG_CASES + ML_FLAG_CASES:
        for pat in patterns:
            pat_b = pat.encode()
            for text in texts:
                total += 1
                a = rg_spans(driver, pat_b, text, flags)
                b = drv_spans(driver, pat_b, text, flags)
                if a != b:
                    failed += 1
                    print("MISMATCH flags=%r pat=%r text=%r rg=%r drv=%r" %
                          (flags, pat, text, a, b))
    for pat in INVALID_PATTERNS:
        total += 1
        pat_b = pat.encode()
        a = rg_spans(driver, pat_b, b"x", [])
        b = drv_spans(driver, pat_b, b"x", [])
        if not (isinstance(a, tuple) and a[0] == "ERR" and
                isinstance(b, tuple) and b[0] == "ERR"):
            failed += 1
            print("MISMATCH invalid-pattern pat=%r rg=%r drv=%r" % (pat, a, b))
    print("regex differential: %d/%d passed" % (total - failed, total))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
