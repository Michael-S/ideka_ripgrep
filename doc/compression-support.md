# Compression and Preprocessor Support (Step 12)

## Approach

ripgrep 14.1.0 implements `-z/--search-zip` by spawning an external
decompressor binary (see `grep-cli`'s `DecompressionReader`). This
reimplementation uses the same subprocess approach and the same command table,
so observable behavior matches rg exactly, including:

- extension matching (case-sensitive, suffix based; `.Z` included),
- the exact argv passed to each decompressor,
- silent fallback to searching the raw file when the decompressor binary is
  not found on `PATH`,
- error boxes containing the decompressor's trimmed stderr when the command
  starts but exits non-zero (exit code 2 while partial stdout is still
  searched),
- the fact that binary detection, BOM/encoding handling, CRLF, context and all
  output modes operate on the decoded byte stream.

`--pre COMMAND` is executed directly with `execvp` (no shell, so no shell
injection and no argument splitting): argv is `{COMMAND, PATH}`, stdin is
connected to `PATH`, and stdout becomes the search input. It overrides
`-z/--search-zip` for every file, even files excluded by `--pre-glob`, and is
never run for stdin. `--pre-glob` uses ripgrep's override-glob semantics
(matched case-sensitively against the search-root-relative path, basename
fallback for patterns without `/`, later globs win, `!` negates; when at least
one positive glob exists unmatched files are skipped, otherwise they are
searched raw).

Implementation: `src/codec/compress.idk` (`rgcomp::comp_apply`). The transform
runs inside `rgsearch::process_file` on the whole-file byte buffer, before
`apply_encoding` and binary detection. Child stdout and stderr are drained
concurrently with `poll(2)` so large outputs on either pipe cannot deadlock.

## Codec matrix

| Codec | Extensions | Command (argv flags) | Host binaries (`command -v`) | Missing-binary behavior |
|-------|------------|----------------------|------------------------------|-------------------------|
| gzip | `.gz`, `.tgz` | `gzip -d -c PATH` | present (`/usr/bin/gzip`) | silent raw fallback (like rg) |
| bzip2 | `.bz2`, `.tbz2` | `bzip2 -d -c PATH` | present (`/usr/bin/bzip2`) | silent raw fallback |
| xz | `.xz`, `.txz` | `xz -d -c PATH` | present (`/usr/bin/xz`) | silent raw fallback |
| lzma | `.lzma` | `xz --format=lzma -d -c PATH` | present (`xz`) | silent raw fallback |
| lz4 | `.lz4` | `lz4 -d -c PATH` | **missing on this host** (libraries present) | silent raw fallback (rg identical here) |
| brotli | `.br` | `brotli -d -c PATH` | **missing on this host** (libraries present) | silent raw fallback (rg identical here) |
| zstd | `.zst`, `.zstd` | `zstd -q -d -c PATH` | present (`/usr/bin/zstd`) | silent raw fallback |
| compress (.Z) | `.Z` | `uncompress -c PATH` | present (`/usr/bin/uncompress`) | silent raw fallback |

Notes:

- Extension matching is case-sensitive: `.GZ` and `.gz.txt` are not treated as
  compressed, matching rg. A hidden file named `.gz` is treated as gzip
  (verified against rg).
- lz4 and brotli decompressors are not installed on this machine, so real
  end-to-end decompression of those two codecs is not observable here, but rg
  has the same limitation and falls back to raw search. The exact command
  table and argv for all eight codecs (including lz4/brotli/`uncompress`) are
  verified against rg using logging fake binaries in `compress_diff.py`.
- No system library FFI (libz/libzstd/...) is used; using the external
  commands is what gives error-message and missing-binary parity with rg.
- Gzip concatenated members and multi-frame zstd streams decode fully because
  the external tools handle them.

## Tests

- `tests/unit/compress_test.idk`: extension table, `--pre-glob` selection and
  no-op fallback.
- `tests/corpus/compress/`: deterministic fixtures plus `generate.py`.
- `tests/integration/compress_diff.py`: differential harness against
  rg 14.1.0 (stdout, stderr, exit code, and fake-binary argv logs).
- `tests/integration/test_compress.sh`: integration runner wired into
  `scripts/test.sh`.

## Known gaps

- Decompressed/preprocessed input goes through the step 09 whole-file buffer
  searcher. rg uses its streaming searcher for such input, which has subtle
  binary-detection differences in corner cases (`-v` and context flags on
  binary files); the raw-file behavior matches rg and default binary behavior
  on decompressed files matches rg (binary message and NUL offset).
- On a `--pre` command that exits non-zero after producing matching output,
  rg omits the `preprocessor command failed: '...'` prefix when the search
  stopped reading early (`-l`, `-q`, or `-m N` reached). This implementation
  always prints the prefixed form.
- Decompressed output is buffered in memory like the rest of the step 09
  pipeline; streaming decompression is a step 14 performance concern.
