#!/usr/bin/env python3
"""Differential test for the step 08 PCRE2 engine against rg 14.1.0 -P.

Compares match spans reported by `rg -P --json` with match spans from
pcre_driver for patterns covering backreferences, look-around, atomic groups,
possessive quantifiers, named captures, Unicode properties, \\K, CRLF,
multiline, smart case, word/line boundaries, fixed strings and multiple
patterns.
"""
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RG = os.environ.get("RG_ORACLE", "/usr/bin/rg")


def rg_spans(driver, patterns, text, flags):
    cmd = [RG, "--no-config", "-P", "--json"] + flags
    for p in patterns:
        cmd += ["-e", p]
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


def drv_spans(driver, patterns, text, flags):
    dflags = []
    for f in flags:
        if f in ("-i", "-S", "-w", "-x", "-F", "--no-unicode", "--crlf"):
            dflags.append(f)
        elif f == "--multiline":
            dflags.append("-U")
        elif f == "--multiline-dotall":
            dflags.append("--dotall")
    p = subprocess.run([driver] + dflags + ["--spans"] + patterns,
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


TEXTS = [
    b"abcabc\n", b"foobar\n", b"foo bar foo_bar\n", b"foo-a foo\n",
    b"abc123\n", b"a1b2c3\n", b"aaaa\n", b"abab\n", b"abc\n", b"ABC\n",
    b"caf\xc3\xa9\n", b"\xc3\x89\xc3\xa9\n", b"a\nb\n", b"a\r\nb\r\n",
    b"xxyyxy\n", b"\xffabc\n", b"a\rb\n", b"a\r\n", b"ab",
]

PCRE_PATTERNS = [
    # backreferences
    r"(abc)\1", r"(a)\1+", r"(ab|cd)\1", r"(\w)\1", r"(?<x>\w)\k<x>",
    r"(?<x>ab)\k<x>",
    # look-around
    r"foo(?=bar)", r"(?<=foo)bar", r"(?!bar)foo", r"(?<!x)bar",
    r"^(?!foo).*$", r"(?<=a)b|c", r"\d+(?=\n)", r"\w+(?!\w)",
    # atomic groups and possessive quantifiers
    r"(?>a+)b", r"(?>ab|a)c", r"a++b", r"a*+a", r"a?+b",
    # named captures (replacement/JSON metadata is exposed via group lookup)
    r"(?<word>\w+)", r"(?P<word>\w+)", r"(?<x>a)(?<y>b)", r"(a)(b)",
    # Unicode property classes
    r"\p{L}+", r"\P{ASCII}+", r"\p{Lu}+", r"\p{Nd}", r"\p{Han}",
    r"\p{Greek}+",
    # \K start reset
    r"\w+\K=\w+", r"a\Kb", r"\K",
    # core syntax / anchors / empty matches
    r"abc", r"a.c", r"^abc", r"abc$", r"x*", r"", r"a*?", r"\bfoo\b",
    r"\Aabc", r"abc\z", r"(?i)abc", r"(?s)a.b", r"(?m)^b",
    r"a(?=b)|ab", r"(a)?b\1", r"a\Q+\E+", r"(?(1)a|b)",
]

FLAG_CASES = [
    ([], PCRE_PATTERNS, TEXTS),
    (["-i"], ["abc", "café", r"é", r"[é]", r"[a-z]+", r"\w+", r"\p{Lu}+",
              r"(?i)abc", r"(a)\1"], TEXTS),
    (["-S"], ["abc", "Abc", "[a-c]+", "[A-C]+", r"\x41", r"\S", r"\p{Lu}",
              r"\p{Ll}", "café", "cafÉ"], TEXTS),
    (["-w"], ["foo-", r"[a-z]+-?", "foo-?", "abc", "a", r"\w+", "-bar", "",
              r"-2", r"(\w+)-\1"], TEXTS),
    (["-x"], ["abc", "a.*", "a+", "a*", "", "[a-z]+", "ABC", "foo", "(?i)abc"],
     TEXTS),
    (["-F"], ["a.c", "a+b", "(x)", "[a]", "abc", "", r"a\b", "a-c", "a|b"],
     TEXTS),
    (["--no-unicode"], ["abc", r"\w+", r"\d+", r"\s+", ".", "café", "[é]",
                        r"\p{L}+"], TEXTS),
    (["--crlf"], ["a$", "^b", "a.*", r"\r", "a.$", "x*", "", r"a\r?",
                  r"^a$"], TEXTS),
    (["--crlf", "-x"], ["a", r"a.*", "b", ""], TEXTS),
    (["-i", "--no-unicode"], ["abc", r"\w+", "ABC"], TEXTS),
]

UNICODE_TEXTS = [
    b"caf\xc3\xa9\n", b"CAF\xc3\x89\n", b"\xc3\x89\xc3\xa9\n",
    b"\xce\xb1\xce\xb2\xce\xb3\n", b"\xd9\xa1\xd9\xa2\xd9\xa3\n",
    b"\xe6\x97\xa5\xe6\x9c\xac\xe8\xaa\x9e\n", b"Stra\xc3\x9fe\n",
    b"kK\xe2\x84\xaa\n",
]
UNICODE_PATTERNS = [
    "é", "É", "[é]", r"[é-ë]+", r"[α-ω]+", r"\w+", r"\d+", r"\s+",
    r"\p{L}+", r"\p{Lu}+", r"\p{Ll}+", r"\P{ASCII}+", "(?i)CAFÉ",
    r"(?i)straße", r"(?i)k", r"(é)\1",
]
UNICODE_FLAG_CASES = [
    ([], UNICODE_PATTERNS, UNICODE_TEXTS),
    (["-i"], UNICODE_PATTERNS, UNICODE_TEXTS),
    (["-S"], UNICODE_PATTERNS, UNICODE_TEXTS),
    (["--no-unicode"], UNICODE_PATTERNS, UNICODE_TEXTS),
]

ML_TEXTS = [
    b"a\nb\n", b"abc\nb\n", b"x\ny\nz\n", b"aaa\nbbb\n", b"foo\nbar\n",
    b"a\n\nb\n", b"ab\n", b"a", b"b\n", b"a\r\nb\r\n",
]
ML_PATTERNS = [
    "a.b", "a.*b", "a.*?b", "(?s)a.b", "(?s)a.*b", "^b", "a$", "^b$",
    r"\Ab", r"b\z", "a\nb", "a\n", "b\nc", "(?:a\n)?b", "x+",
    r"a[\s\S]*b", "foo|bar", "(?m)^b", r"[^\n]+", r"(?s:.)", "a.*",
    r"\ba\b", r"a{1,2}\nb", r"(a)\1", r"(?<=a\n)b",
]
ML_FLAG_CASES = [
    (["--multiline"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "--multiline-dotall"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "-i"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "-w"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "-x"], ML_PATTERNS, ML_TEXTS),
    (["--multiline", "--crlf"], ML_PATTERNS, ML_TEXTS),
]

MULTI_CASES = [
    ([r"abc", r"def"], TEXTS),
    ([r"(?<=x)a", r"b+"], TEXTS),
    ([r"(a)\1", r"x*"], TEXTS),
    ([r"\p{Lu}", r"\d"], TEXTS),
    ([r"foo(?=bar)", r"(?<w>abc)"], TEXTS),
]

INVALID_PATTERNS = [
    "(", ")", "[a", "*", r"\p{Foo}", "(?<x>a)(?<x>b)", "(?i", "(?<=a",
    "\\", "a**", "a{2,1}",
]


def main():
    if len(sys.argv) < 2:
        print("usage: pcre_diff.py <pcre_driver>", file=sys.stderr)
        return 2
    driver = sys.argv[1]
    total = 0
    failed = 0
    for flags, patterns, texts in FLAG_CASES + UNICODE_FLAG_CASES + ML_FLAG_CASES:
        for pat in patterns:
            for text in texts:
                total += 1
                a = rg_spans(driver, [pat], text, flags)
                b = drv_spans(driver, [pat], text, flags)
                if a != b:
                    failed += 1
                    print("MISMATCH flags=%r pat=%r text=%r rg=%r drv=%r" %
                          (flags, pat, text, a, b))
    for pats, texts in MULTI_CASES:
        for text in texts:
            total += 1
            a = rg_spans(driver, pats, text, [])
            b = drv_spans(driver, pats, text, [])
            if a != b:
                failed += 1
                print("MISMATCH multi pats=%r text=%r rg=%r drv=%r" %
                      (pats, text, a, b))
    for pat in INVALID_PATTERNS:
        total += 1
        a = rg_spans(driver, [pat], b"x", [])
        b = drv_spans(driver, [pat], b"x", [])
        if not (isinstance(a, tuple) and a[0] == "ERR" and
                isinstance(b, tuple) and b[0] == "ERR"):
            failed += 1
            print("MISMATCH invalid-pattern pat=%r rg=%r drv=%r" % (pat, a, b))
    print("pcre2 differential: %d/%d passed" % (total - failed, total))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
