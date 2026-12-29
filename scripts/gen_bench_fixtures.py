#!/usr/bin/env python3
"""Generate deterministic benchmark fixtures under build/bench/fixtures.

Layout:
  bigfile.txt          ~24 MB text log, sparse needle_token / needle_<word><num>
  tree/                240 files (~24 KB each), nested directories
  ignoretree/          git repository with a .gitignore excluding most large files
  binary.dat           ~12 MB mostly text with NUL bytes early and sparse matches
  compressed/          40 gzip-compressed text files
"""
import gzip
import os
import random
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "build", "bench", "fixtures")

WORDS = [
    "alpha", "bravo", "charlie", "delta", "echo", "foxtrot", "golf", "hotel",
    "india", "juliet", "kilo", "lima", "mike", "november", "oscar", "papa",
]


def make_line(rng, needle_mod=53):
    n = rng.randrange(1, 1000000)
    if n % needle_mod == 0:
        # Matches both the literal needle_token and needle_[a-z]+[0-9]+.
        return "needle_token%d %s %s needle_%s%d end" % (
            n, rng.choice(WORDS), rng.choice(WORDS), rng.choice(WORDS), n)
    if n % 29 == 0:
        return "alpha_beta %s%d %s" % (rng.choice(WORDS), n, rng.choice(WORDS))
    parts = [rng.choice(WORDS) + str(rng.randrange(1000)) for _ in range(10)]
    return " ".join(parts)


def write_lines(path, rng, count, needle_mod=53):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for i in range(count):
            f.write(make_line(rng, needle_mod))
            f.write("\n")


def generate():
    if os.path.isdir(BASE):
        # Keep it simple and reproducible: rebuild from scratch.
        import shutil
        shutil.rmtree(BASE)
    os.makedirs(BASE, exist_ok=True)

    rng = random.Random(140114)
    write_lines(os.path.join(BASE, "bigfile.txt"), rng, 400000)

    for d in range(12):
        for i in range(20):
            write_lines(os.path.join(BASE, "tree", "dir%02d" % d,
                                     "file%02d.txt" % i), rng, 400)

    # Ignore-heavy tree: .gitignore excludes ignored/ and *.log. The ignored
    # files carry the same content as kept files so traversal/ignore overhead
    # is visible in wall time.
    ig = os.path.join(BASE, "ignoretree")
    os.makedirs(os.path.join(ig, ".git"), exist_ok=True)
    with open(os.path.join(ig, ".gitignore"), "w", encoding="utf-8") as f:
        f.write("ignored/\n*.log\n")
    for i in range(60):
        write_lines(os.path.join(ig, "kept%02d.txt" % i), rng, 400)
    os.makedirs(os.path.join(ig, "ignored"), exist_ok=True)
    for i in range(120):
        write_lines(os.path.join(ig, "ignored", "skip%03d.log" % i), rng, 400)

    # Binary file: mostly text with NUL bytes near the start; -a searches it.
    bp = os.path.join(BASE, "binary.dat")
    os.makedirs(os.path.dirname(bp), exist_ok=True)
    with open(bp, "wb") as f:
        f.write(b"\x00binary\x00prefix\x00\n")
        for i in range(200000):
            f.write((make_line(rng) + "\n").encode("utf-8"))

    cp = os.path.join(BASE, "compressed")
    os.makedirs(cp, exist_ok=True)
    for i in range(40):
        text = "".join(make_line(rng) + "\n" for _ in range(400)).encode("utf-8")
        with open(os.path.join(cp, "file%02d.txt.gz" % i), "wb") as f:
            f.write(gzip.compress(text, mtime=0))

    total = 0
    for dirpath, _, files in os.walk(BASE):
        for name in files:
            if name == ".gitignore":
                continue
            total += os.path.getsize(os.path.join(dirpath, name))
    print("generated %s (%.1f MiB)" % (BASE, total / (1024.0 * 1024.0)))


if __name__ == "__main__":
    generate()
    sys.exit(0)
