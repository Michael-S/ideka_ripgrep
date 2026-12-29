# Step 11 — Encodings, BOM Detection, and Binary Policy

## Purpose

Match ripgrep's encoding auto-detection and explicit encoding flags.

## Starting state

- Steps 06 and 09 complete.

## Required reading

- `rg --help` encoding flags: `-E/--encoding`, `--no-encoding`, BOM behavior
- IDEKA stdlib `encodings.idk`
- ripgrep docs on UTF-16 auto-detection and binary detection
- `doc/rg-flag-matrix.md`

## Scope

- Automatic BOM detection for UTF-8, UTF-16LE/BE, UTF-32 if rg supports; strip
  BOM from output similarly to rg.
- `-E/--encoding` labels supported by `encoding_rs` in ripgrep (UTF-8, UTF-16LE/BE,
  Latin-1, Windows-1252, Shift_JIS, etc.). Determine minimum required set from
  rg's help/doc and implement or expose via FFI/transcoder. Record exact support.
- Transcoding streaming: decode input bytes to UTF-8 for matching, with correct
  line boundaries.
- `--no-encoding` disables auto detection.
- Binary detection interaction: NUL detection vs UTF-16 (UTF-16 contains NULs;
  must not misclassify files with BOM) and `--text`/`--binary`.
- Invalid byte sequences: replacement behavior should match rg (lossy decode).
- `--crlf` and line terminator interactions.

## Tasks

1. Probe actual rg behavior on BOM/UTF-16/odd encodings with small fixtures.
2. Implement BOM sniffing in the reader wrapper.
3. Implement decoding layer; if stdlib `encodings.idk` supports needed codecs
   use it, otherwise use FFI/iconv (verify libc iconv availability) and record
   choice.
4. Adjust binary detection to check after BOM/encoding handling as rg does.
5. Tests and differential fixtures for each supported encoding and malformed
   input.

## Acceptance criteria

- Match lines, output bytes, and exit codes match `rg` for BOM and UTF-16LE/BE
  fixtures and for explicit `-E` labels in the supported set.
- Binary files with and without BOM follow rg behavior exactly on test corpus.
- Unsupported encoding label produces exit 2 with clear error.

## Pitfalls

- Do not search raw UTF-16 bytes as UTF-8 and hope to match.
- BOM bytes may be included in line output unless stripped; check oracle.
- NUL-based binary sniffing conflicts with UTF-16; order matters.
- Iconv conversions can be stateful; keep per-file decoder state.

## Completion record

- Files changed: `src/codec/encoding.idk` (new; WHATWG label table plus
  decoders), `src/cli/cli.idk` (encoding label validation/errors),
  `src/search/search.idk` (`apply_encoding` step before binary detection),
  `tests/unit/encoding_test.idk`, `tests/integration/encoding_diff.py`,
  `tests/integration/test_encoding.sh`, `tests/corpus/encoding/*`,
  `scripts/test.sh`.
- Supported encoding labels: the full WHATWG/encoding_rs label list as
  accepted by rg 14.1.0 (234 labels checked against the oracle for
  accept/reject parity). `replacement` and UTF-32 labels are rejected exactly
  like rg; `auto` and `none` are special values. `--no-encoding` resets to
  `auto`; unknown labels exit 2 with
  `rg: error parsing flag -E: grep config error: unknown encoding: <label>`
  (and `--encoding` for the long form).
- Decoder implementation: UTF-8 (lossy, WHATWG maximal-subpart U+FFFD),
  UTF-16LE/BE (surrogate pairs, lone surrogates and odd trailing bytes
  handled lossily), x-user-defined and windows-1252 (including the WHATWG
  latin1/iso-8859-1 aliases and C1 controls) are implemented in-tree; all
  other WHATWG encodings (ISO-8859-2..16, KOI8-R/U, macintosh,
  x-mac-cyrillic, windows-874/1250..1258, IBM866, GBK/GB18030, Big5,
  EUC-JP, ISO-2022-JP, Shift_JIS, EUC-KR) are transcoded to UTF-8 through
  glibc iconv, with U+FFFD replacement for malformed/truncated sequences.
  Stateful iconv converters are created and closed per file.
- BOM/UTF behavior differential results: BOM sniffing runs before binary
  detection and before matching, UTF-16LE/BE BOMs override an explicit `-E`
  label (matching rg), a UTF-8 BOM is stripped even with an explicit label,
  double BOMs strip an extra leading U+FEFF after decoding where rg does,
  and `-E none` searches raw bytes including the BOM. Decoded/offset output
  (`-b`, `--column`, `--crlf`, `-U`, `-c`, `-o`, context) uses decoded UTF-8
  offsets and bytes. `encoding_diff.py`: 501/501 checks vs rg 14.1.0;
  `encoding_test`: PASS; full `scripts/test.sh` suite passes.
- Known gaps: `--stats` byte counts report decoded bytes rather than raw
  input bytes; ISO-8859-8-I and x-mac-cyrillic use the closest glibc iconv
  equivalents; non-UTF-8/16 decoders depend on glibc iconv being present
  (always true on the Linux x86-64 target).
