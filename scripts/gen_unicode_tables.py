#!/usr/bin/env python3
"""Generate src/pattern/unicode.idk tables from Python's unicodedata."""
import unicodedata

import os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "src", "pattern", "unicode.idk")


def hex_escape(data: bytes) -> str:
    # IDEKA string escapes \xHH for HH >= 0x80 are UTF-8 encoded, so tables
    # are stored as ASCII hex digits and decoded by hexbyte() at runtime.
    return data.hex()


def enc3(v: int) -> bytes:
    return bytes([(v >> 16) & 0xFF, (v >> 8) & 0xFF, v & 0xFF])


def enc_seg(s: int, e: int, d: int) -> bytes:
    return enc3(s) + enc3(e) + enc3(d & 0xFFFFFF)


def ranges(pred):
    out = []
    start = None
    prev = None
    for cp in range(0x110000):
        if pred(cp):
            if start is None:
                start = cp
            prev = cp
        else:
            if start is not None:
                out.append((start, prev))
                start = None
    if start is not None:
        out.append((start, prev))
    return out


def enc_ranges(rs):
    data = b""
    for lo, hi in rs:
        data += enc3(lo) + enc3(hi)
    return data


def fold_segments(fn):
    out = []
    start = None
    prev = None
    delta = None
    for c in range(0x110000):
        l = fn(chr(c))
        if len(l) == 1 and ord(l) != c:
            d = ord(l) - c
            if start is not None and c == prev + 1 and d == delta:
                prev = c
            else:
                if start is not None:
                    out.append((start, prev, delta))
                start = c
                prev = c
                delta = d
        else:
            if start is not None:
                out.append((start, prev, delta))
                start = None
    if start is not None:
        out.append((start, prev, delta))
    return out


def enc_segs(segs):
    assert all(-8388608 <= d <= 8388607 for _, _, d in segs)
    return b"".join(enc_seg(s, e, d) for s, e, d in segs)


def is_word(cp):
    cat = unicodedata.category(chr(cp))
    return (
        cat[0] in ("L", "M")
        or cat in ("Nd", "Nl", "No", "Pc")
        or cp in (0x200C, 0x200D)
    )


def is_digit(cp):
    return unicodedata.category(chr(cp)) == "Nd"


def is_space(cp):
    cat = unicodedata.category(chr(cp))
    return cat in ("Zs", "Zl", "Zp") or cp in (9, 10, 11, 12, 13, 0x85)


def extra_fold_pairs():
    groups = {}
    for c in range(0x110000):
        cf = chr(c).casefold()
        if len(cf) == 1:
            groups.setdefault(ord(cf), []).append(c)

    def up(c):
        u = chr(c).upper()
        return ord(u) if len(u) == 1 else c

    def lo(c):
        l = chr(c).lower()
        return ord(l) if len(l) == 1 else c

    edges = set()
    for k, v in groups.items():
        if len(v) < 2:
            continue
        S = set(v)
        adj = {c: set() for c in v}
        for c in v:
            for m in (lo(c), up(c)):
                if m in S:
                    adj[c].add(m)
        for c in v:
            for x in adj[c]:
                if c not in adj[x]:
                    edges.add((x, c))
    return sorted(edges)


def main():
    lower = fold_segments(lambda s: s.lower())
    upper = fold_segments(lambda s: s.upper())
    word = ranges(is_word)
    digit = ranges(is_digit)
    space = ranges(is_space)

    blob_lower = enc_segs(lower)
    blob_upper = enc_segs(upper)
    blob_word = enc_ranges(word)
    blob_digit = enc_ranges(digit)
    blob_space = enc_ranges(space)
    extra = extra_fold_pairs()
    blob_extra = b"".join(enc3(a) + enc3(b) for a, b in extra)

    total_len = len(blob_lower) + len(blob_upper) + len(blob_word) + len(blob_digit) + len(blob_space)

    src = []
    src.append("// GENERATED Unicode tables for the ripgrep regex engine (step 07).")
    src.append("// Generated from Python %s unicodedata %s on 2026-12-29."
               % (__import__("platform").python_version(), unicodedata.unidata_version))
    src.append("//")
    src.append("// Tables are compact byte strings: 3-byte big-endian code points.")
    src.append("// - fold segments: start(3) end(3) delta(i24, 3 bytes)")
    src.append("// - range tables: lo(3) hi(3) pairs")
    src.append("// Do not edit by hand; regenerate with scripts/gen_unicode_tables.py.")
    src.append("")
    src.append("#ifndef IDEKA_RG_UNICODE")
    src.append("#def IDEKA_RG_UNICODE 1;")
    src.append("")
    src.append("namespace rguni")
    src.append("{")
    src.append("    #def UNI_MAX_CP 1114111;")
    src.append("    #def UNI_MAX_BYTE 255;")
    src.append("    #def UNI_MAX_IMAGES 4096;")
    src.append("")
    src.append("    #def U_LOWER_SEGS %d;" % len(lower))
    src.append("    #def U_UPPER_SEGS %d;" % len(upper))
    src.append("    #def U_WORD_RANGES %d;" % len(word))
    src.append("    #def U_DIGIT_RANGES %d;" % len(digit))
    src.append("    #def U_SPACE_RANGES %d;" % len(space))
    src.append("    #def U_EXTRA_FOLDS %d;" % len(extra))
    src.append("")
    src.append("    def hval(byte c) -> int")
    src.append("    {")
    src.append("        if (c >= (byte)'0' & c <= (byte)'9') { return (int)c - 48; };")
    src.append("        return (int)c - 97 + 10;")
    src.append("    };")
    src.append("")
    src.append("    def hexbyte(byte* t, int off) -> int")
    src.append("    {")
    src.append("        return hval(t[off * 2]) * 16 + hval(t[off * 2 + 1]);")
    src.append("    };")
    src.append("")
    src.append("    def dec3(byte* t, int off) -> int")
    src.append("    {")
    src.append("        return (hexbyte(t, off) * 256 + hexbyte(t, off + 1)) * 256 + hexbyte(t, off + 2);")
    src.append("    };")
    src.append("")
    src.append("    def dec_i24(byte* t, int off) -> int")
    src.append("    {")
    src.append("        int v = (hexbyte(t, off) * 256 + hexbyte(t, off + 1)) * 256 + hexbyte(t, off + 2);")
    src.append("        if (v >= 8388608) { v = v - 16777216; };")
    src.append("        return v;")
    src.append("    };")
    src.append("")
    def table_literal(blob, var="t"):
        return '        byte* %s = "%s";' % (var, hex_escape(blob))

    src.append("    // Map a code point through a fold-segment table.")
    src.append("    def seg_fold(byte* t, int n, int cp) -> int")
    src.append("    {")
    src.append("        int lo = 0;")
    src.append("        int hi = n - 1;")
    src.append("        int mid;")
    src.append("        int s;")
    src.append("        int e;")
    src.append("        while (lo <= hi)")
    src.append("        {")
    src.append("            mid = lo + (hi - lo) / 2;")
    src.append("            s = dec3(t, mid * 9);")
    src.append("            e = dec3(t, mid * 9 + 3);")
    src.append("            if (cp < s) { hi = mid - 1; }")
    src.append("            elif (cp > e) { lo = mid + 1; }")
    src.append("            else { return cp + dec_i24(t, mid * 9 + 6); };")
    src.append("        };")
    src.append("        return cp;")
    src.append("    };")
    src.append("")
    src.append("    def fold_lower(int cp) -> int")
    src.append("    {")
    src.append(table_literal(blob_lower))
    src.append("        if (cp < 0 | cp > UNI_MAX_CP) { return cp; };")
    src.append("        if (cp >= 65 & cp <= 90) { return cp + 32; };")
    src.append("        if (cp < 128) { return cp; };")
    src.append("        return seg_fold(t, U_LOWER_SEGS, cp);")
    src.append("    };")
    src.append("")
    src.append("    def fold_upper(int cp) -> int")
    src.append("    {")
    src.append(table_literal(blob_upper))
    src.append("        if (cp < 0 | cp > UNI_MAX_CP) { return cp; };")
    src.append("        if (cp >= 97 & cp <= 122) { return cp - 32; };")
    src.append("        if (cp < 128) { return cp; };")
    src.append("        return seg_fold(t, U_UPPER_SEGS, cp);")
    src.append("    };")
    src.append("")
    src.append("    def is_upper(int cp) -> bool")
    src.append("    {")
    src.append("        if (cp >= 65 & cp <= 90) { return true; };")
    src.append("        if (cp < 128) { return false; };")
    src.append("        if (fold_lower(cp) == cp) { return false; };")
    src.append("        return fold_upper(cp) == cp;")
    src.append("    };")
    src.append("")
    src.append("    def range_has(byte* t, int n, int cp) -> bool")
    src.append("    {")
    src.append("        int lo = 0;")
    src.append("        int hi = n - 1;")
    src.append("        int mid;")
    src.append("        int a;")
    src.append("        int b;")
    src.append("        if (cp < 0) { return false; };")
    src.append("        while (lo <= hi)")
    src.append("        {")
    src.append("            mid = lo + (hi - lo) / 2;")
    src.append("            a = dec3(t, mid * 6);")
    src.append("            b = dec3(t, mid * 6 + 3);")
    src.append("            if (cp < a) { hi = mid - 1; }")
    src.append("            elif (cp > b) { lo = mid + 1; }")
    src.append("            else { return true; };")
    src.append("        };")
    src.append("        return false;")
    src.append("    };")
    src.append("")
    src.append("    def is_word_cp(int cp) -> bool")
    src.append("    {")
    src.append(table_literal(blob_word))
    src.append("        return range_has(t, U_WORD_RANGES, cp);")
    src.append("    };")
    src.append("")
    src.append("    def is_digit_cp(int cp) -> bool")
    src.append("    {")
    src.append(table_literal(blob_digit))
    src.append("        return range_has(t, U_DIGIT_RANGES, cp);")
    src.append("    };")
    src.append("")
    src.append("    def is_space_cp(int cp) -> bool")
    src.append("    {")
    src.append(table_literal(blob_space))
    src.append("        return range_has(t, U_SPACE_RANGES, cp);")
    src.append("    };")
    src.append("")
    src.append("    def seg_images(byte* t, int nsegs, int lo, int hi, int* out, int cap_pairs, int n0) -> int")
    src.append("    {")
    src.append("        int a = 0;")
    src.append("        int b = nsegs - 1;")
    src.append("        int mid;")
    src.append("        int s;")
    src.append("        int e;")
    src.append("        int ilo;")
    src.append("        int ihi;")
    src.append("        int d;")
    src.append("        int n = n0;")
    src.append("        // First segment whose end is >= lo.")
    src.append("        while (a < b)")
    src.append("        {")
    src.append("            mid = a + (b - a) / 2;")
    src.append("            e = dec3(t, mid * 9 + 3);")
    src.append("            if (e < lo) { a = mid + 1; } else { b = mid; };")
    src.append("        };")
    src.append("        while (a < nsegs)")
    src.append("        {")
    src.append("            s = dec3(t, a * 9);")
    src.append("            if (s > hi) { break; };")
    src.append("            e = dec3(t, a * 9 + 3);")
    src.append("            d = dec_i24(t, a * 9 + 6);")
    src.append("            ilo = s;")
    src.append("            if (ilo < lo) { ilo = lo; };")
    src.append("            ihi = e;")
    src.append("            if (ihi > hi) { ihi = hi; };")
    src.append("            if (ilo <= ihi & n < cap_pairs)")
    src.append("            {")
    src.append("                out[n * 2] = ilo + d;")
    src.append("                out[n * 2 + 1] = ihi + d;")
    src.append("                n++;")
    src.append("            };")
    src.append("            a++;")
    src.append("        };")
    src.append("        return n;")
    src.append("    };")
    src.append("")
    src.append("    // Appends the folded image ranges of [lo, hi] (for case closure of a")
    src.append("    // character class range) into out as lo,hi pairs. Returns pairs written.")
    src.append("    def fold_images(int lo, int hi, int* out, int cap_pairs) -> int")
    src.append("    {")
    src.append(table_literal(blob_lower))
    src.append(table_literal(blob_upper, "u"))
    src.append("        int n = 0;")
    src.append("        n = seg_images(t, U_LOWER_SEGS, lo, hi, out, cap_pairs, n);")
    src.append("        n = seg_images(u, U_UPPER_SEGS, lo, hi, out, cap_pairs, n);")
    src.append("        return n;")
    src.append("    };")
    src.append("    def range_table_count(int kind) -> int")
    src.append("    {")
    src.append("        if (kind == 0) { return U_WORD_RANGES; };")
    src.append("        if (kind == 1) { return U_DIGIT_RANGES; };")
    src.append("        return U_SPACE_RANGES;")
    src.append("    };")
    src.append("")
    src.append("    def range_table_pair(int kind, int i, int* lo, int* hi) -> void")
    src.append("    {")
    src.append("        byte* t;")
    src.append('        if (kind == 0) { t = "%s"; }' % hex_escape(blob_word))
    src.append('        elif (kind == 1) { t = "%s"; }' % hex_escape(blob_digit))
    src.append('        else { t = "%s"; };' % hex_escape(blob_space))
    src.append("        *lo = dec3(t, i * 6);")
    src.append("        *hi = dec3(t, i * 6 + 3);")
    src.append("    };")
    src.append("")
    src.append("    // Additional reverse fold edges needed for transitive case closure.")
    src.append("    def extra_fold_images(int lo, int hi, int* out, int cap_pairs) -> int")
    src.append("    {")
    src.append(table_literal(blob_extra))
    src.append("        int i;")
    src.append("        int a;")
    src.append("        int b;")
    src.append("        int n = 0;")
    src.append("        for (i = 0; i < U_EXTRA_FOLDS; i++)")
    src.append("        {")
    src.append("            a = dec3(t, i * 6);")
    src.append("            b = dec3(t, i * 6 + 3);")
    src.append("            if (a >= lo & a <= hi & n < cap_pairs)")
    src.append("            {")
    src.append("                out[n * 2] = b;")
    src.append("                out[n * 2 + 1] = b;")
    src.append("                n++;")
    src.append("            };")
    src.append("        };")
    src.append("        return n;")
    src.append("    };")
    src.append("")
    src.append("    def range_has_upper(int lo, int hi) -> bool")
    src.append("    {")
    src.append(table_literal(blob_lower))
    src.append("        int a = 0;")
    src.append("        int b = U_LOWER_SEGS - 1;")
    src.append("        int mid;")
    src.append("        int e;")
    src.append("        int st;")
    src.append("        if (lo > hi) { return false; };")
    src.append("        while (a < b)")
    src.append("        {")
    src.append("            mid = a + (b - a) / 2;")
    src.append("            e = dec3(t, mid * 9 + 3);")
    src.append("            if (e < lo) { a = mid + 1; } else { b = mid; };")
    src.append("        };")
    src.append("        e = dec3(t, a * 9 + 3);")
    src.append("        if (e < lo) { return false; };")
    src.append("        st = dec3(t, a * 9);")
    src.append("        if (st > hi) { return false; };")
    src.append("        return true;")
    src.append("    };")
    src.append("};")
    src.append("")
    src.append("#endif;")
    src.append("")

    with open(OUT, "w") as f:
        f.write("\n".join(src))
    print("wrote", OUT, "tables bytes:", total_len, "lines:", len(src))
    print("lower segs", len(lower), "upper segs", len(upper), "word", len(word), "digit", len(digit), "space", len(space))


if __name__ == "__main__":
    main()
