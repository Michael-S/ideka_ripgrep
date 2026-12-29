#!/usr/bin/env python3
"""Regenerates the step 12 compressed/search-preprocessor test corpus.

Run from anywhere: python3 tests/corpus/compress/generate.py
The fixtures are deterministic and committed so the tests do not need any
compression tooling beyond what the implementation itself spawns.
"""
import bz2
import ctypes
import gzip
import lzma
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
PRE = os.path.join(HERE, "pre")
PLAIN = os.path.join(HERE, "plain")

CONTENT = b"alpha needle\nbeta line\nneedle two\n"


def lz4_compress(data):
    lib = ctypes.CDLL("liblz4.so.1")
    bound = lib.LZ4F_compressFrameBound
    bound.restype = ctypes.c_size_t
    bound.argtypes = [ctypes.c_size_t, ctypes.c_void_p]
    comp = lib.LZ4F_compressFrame
    comp.restype = ctypes.c_size_t
    comp.argtypes = [ctypes.c_void_p, ctypes.c_size_t, ctypes.c_void_p,
                     ctypes.c_size_t, ctypes.c_void_p]
    cap = bound(len(data), None)
    dst = ctypes.create_string_buffer(cap)
    n = comp(dst, cap, data, len(data), None)
    if n == 0:
        raise RuntimeError("LZ4F_compressFrame failed")
    return dst.raw[:n]


def brotli_compress(data):
    lib = ctypes.CDLL("libbrotlienc.so.1")
    enc = lib.BrotliEncoderCompress
    enc.restype = ctypes.c_int
    enc.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_size_t,
                    ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t),
                    ctypes.c_void_p]
    cap = ctypes.c_size_t(len(data) + 1024)
    dst = ctypes.create_string_buffer(cap.value)
    ok = enc(11, 22, 0, len(data), data, ctypes.byref(cap), dst)
    if not ok:
        raise RuntimeError("BrotliEncoderCompress failed")
    return dst.raw[:cap.value]


def zstd_compress(data):
    p = subprocess.run(["zstd", "-q", "-c"], input=data,
                       stdout=subprocess.PIPE, check=True)
    return p.stdout


def write(name, data):
    path = os.path.join(HERE, name)
    with open(path, "wb") as f:
        f.write(data)


def main():
    os.makedirs(PRE, exist_ok=True)
    os.makedirs(PLAIN, exist_ok=True)

    gz = gzip.compress(CONTENT, mtime=0)
    bz = bz2.compress(CONTENT)
    xz = lzma.compress(CONTENT)
    lzma_only = lzma.compress(CONTENT, format=lzma.FORMAT_ALONE)
    zst = zstd_compress(CONTENT)
    lz4 = lz4_compress(CONTENT)
    br = brotli_compress(CONTENT)

    write("gzip.gz", gz)
    write("gzip.tgz", gz)
    write("bzip2.bz2", bz)
    write("bzip2.tbz2", bz)
    write("xz.xz", xz)
    write("xz.txz", xz)
    write("xz.lzma", lzma_only)
    write("zstd.zst", zst)
    write("zstd.zstd", zst)
    write("lz4.lz4", lz4)
    write("brotli.br", br)

    # Concatenated gzip members must both be decoded.
    write("concat.gz", gzip.compress(b"needle one\n", mtime=0) +
          gzip.compress(b"needle two\n", mtime=0))
    # Corrupt / truncated / empty archives.
    write("corrupt.gz", b"not a gzip stream at all\n")
    write("truncated.gz", gz[:-4])
    write("zero.gz", b"")
    write("empty_valid.gz", gzip.compress(b"", mtime=0))
    # Decompressed payloads exercising binary detection and encoding.
    write("binary.gz", gzip.compress(b"needle\x00here\n", mtime=0))
    write("utf16.gz", gzip.compress("needle utf16\n".encode("utf-16"), mtime=0))
    # Extension rules: wrong/mixed case and trailing extension stay raw.
    write("fake.gz", b"not compressed needle\n")
    write("upper.GZ", gz)
    write("nested.gz.txt", gz)

    # Plain fixtures for --pre / --pre-glob tests.
    for rel, data in {
        "a.txt": b"plain needle\n",
        "b.pdf": b"plain needle\n",
        "c.PDF": b"plain needle\n",
        "sub/x.pdf": b"plain needle\n",
        "sub/y.txt": b"plain needle\n",
        "sp ace.pdf": b"plain needle\n",
    }.items():
        p = os.path.join(PLAIN, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)

    scripts = {
        "mark.sh": "#!/bin/sh\nsed 's/plain/HIT/' \"$1\"\n",
        "fail.sh": "#!/bin/sh\necho boom >&2\nexit 3\n",
        "fail_nonl.sh": "#!/bin/sh\nprintf 'no newline' >&2\nexit 4\n",
        "fail_empty.sh": "#!/bin/sh\nexit 5\n",
        "fail_ws.sh": "#!/bin/sh\nprintf '\\n  spaced err  \\n\\n' >&2\nexit 3\n",
        "partial.sh": "#!/bin/sh\necho 'HIT partial'\necho boom >&2\nexit 6\n",
        "stdin_arg.sh": "#!/bin/sh\necho \"arg=$1\"\ncat\n",
        "empty.sh": "#!/bin/sh\nexit 0\n",
    }
    for name, body in scripts.items():
        p = os.path.join(PRE, name)
        with open(p, "w") as f:
            f.write(body)
        os.chmod(p, 0o755)

    print("generated compress corpus in", HERE)


if __name__ == "__main__":
    sys.exit(main())
