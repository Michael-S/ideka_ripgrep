# Step 12 — Compressed Files and Preprocessors

## Purpose

Support `-z/--search-zip`, `--pre`, and `--pre-glob`.

## Starting state

- Step 06 reader abstraction and step 09 search pipeline exist.

## Required reading

- `rg --help` flags: `-z/--search-zip`, `--pre`, `--pre-glob`, `--pre-glob`
  semantics and precedence vs `-z`
- IDEKA stdlib `gzip/`, `filesystem.idk` process spawning, FFI capabilities
- System tools available: `gzip`, `zstd`, `bzip2`, `xz`, `lz4`, `brotli`
  (check with `command -v`)

## Decision point

Implement decompression via:
1. Direct FFI to system libraries (libz, libzstd, libbz2, liblzma, liblz4,
   libbrotlidec) if present, or
2. Spawning an external decompressor as a subprocess via stdlib process API.

Choose per codec based on feasibility; document matrix in
`doc/compression-support.md`. Parity requires gzip, zstd, bzip2, xz, lz4,
brotli wherever rg supports them. If a codec is unavailable on the machine,
report clear runtime error consistent with rg or record blocker.

## Tasks

1. Extend reader pipeline with a decoded-stream interface so search sees a
   normal byte stream.
2. Detect compression by file extension/magic as rg does. Verify exact
   supported extensions with oracle.
3. Implement decompression wrappers for each codec. Prefer streaming; avoid
   reading entire huge archives into memory if possible.
4. Implement `--pre COMMAND`: run command with file path argument, capture
   stdout as input; apply `--pre-glob` filtering to which files get preprocessed.
   Ensure temp files/streams cleaned and failures reported.
5. Implement `--search-zip` behavior and selection rules.
6. Test fixtures: small gzip/zstd/bz2/xz/lz4/br files with known contents,
   corrupt archives, nested extension behavior, preprocessor scripts.
7. Differential tests vs `rg -z` / `rg --pre`.

## Acceptance criteria

- Matching output matches rg for each available codec and for corrupt archives
  (error behavior).
- `--pre` and `--pre-glob` match rg on fixtures.
- No hang/leak when decompressor fails mid-stream.

## Pitfalls

- gzip concatenated members and zstd frames should decode fully; verify.
- Extension matching is case-insensitive? Confirm with rg.
- Subprocess spawning needs proper argv quoting (no shell injection) and pipe
  draining; avoid deadlock.
- Binary detection should apply to decompressed data as rg does.

## Completion record

- Files changed: `src/codec/compress.idk` (new; decompressor subprocess table,
  preprocessor exec, pre-glob selection, poll-based stdout/stderr capture),
  `src/search/search.idk` (transform call before encoding/binary detection,
  rg-compatible error boxes and start-failure diagnostic, suppressed
  count/files-without output and exit 2 on stream failure), `tests/unit/compress_test.idk`,
  `tests/integration/compress_diff.py`, `tests/integration/test_compress.sh`,
  `tests/corpus/compress/*` (+ `generate.py`), `scripts/test.sh`,
  `doc/compression-support.md`.
- Codec approach matrix: external decompressor subprocesses identical to
  rg's grep-cli `DecompressionReader` table: `.gz/.tgz` -> `gzip -d -c`,
  `.bz2/.tbz2` -> `bzip2 -d -c`, `.xz/.txz` -> `xz -d -c`, `.lzma` ->
  `xz --format=lzma -d -c`, `.lz4` -> `lz4 -d -c`, `.br` -> `brotli -d -c`,
  `.zst/.zstd` -> `zstd -q -d -c`, `.Z` -> `uncompress -c`. Extension matching
  is case-sensitive/suffix-based (`.GZ`, `.gz.txt` raw). Missing decompressor
  binary falls back to raw search silently like rg. Full matrix and rationale
  in `doc/compression-support.md`. `--pre COMMAND` runs via direct `execvp`
  with argv `{COMMAND, PATH}`, stdin connected to the file, and overrides `-z`
  for every file; `--pre-glob` reproduces rg's override-glob matching
  (basename fallback, `!` negation, later-wins, positive-globs-present
  default-exclude); stdin is never preprocessed.
- Differential results: `compress_diff.py` **580/580 checks passed** vs
  rg 14.1.0 (stdout, stderr, exit code; includes corrupt/truncated/empty
  archives, concatenated gzip members, binary/UTF-16 payloads, explicit
  `-E`/`--text`/`--binary`, counts/files modes, extension cases, missing-PATH
  fallbacks, fake-binary argv-log parity for all eight codecs, and `--pre`
  globs/failures/start failures/stdin/large-pipe drain). `compress_test` unit
  test PASS. Full `scripts/test.sh` passes all suites.
- Missing system libraries/codecs: no FFI libraries used by design. Host CLI
  binaries present: `gzip`, `bzip2`, `xz`, `zstd`, `uncompress`; **absent:
  `lz4`, `brotli`** (liblz4/libbrotlidec exist but are intentionally unused so
  behavior remains identical to rg, which also falls back to raw search when
  those commands are missing). Codec argv for lz4/brotli/`uncompress` is
  verified with logging fake binaries in a temporary PATH; fixtures for all
  codecs are committed.
- Deviations / known gaps:
  1. The transform manipulates the step 09 whole-file byte buffer rather than
     wiring a streaming `ByteSource`/LineReader pipeline; child output is
     drained concurrently with `poll(2)` so failed/chatty decompressors cannot
     hang or leak, but decompressed data is held in memory until step 14.
  2. On a `--pre` child that exits non-zero after emitting matching output,
     rg omits the `preprocessor command failed: '...'` prefix when the search
     stopped reading early (`-l`, `-q`, or `-m N` reached); this
     implementation always prints the prefixed form. Excluded from the
     differential matrix and recorded in `doc/compression-support.md`.
  3. Decompressed/preprocessed binary payloads follow the step 09 buffer
     searcher's binary policy; rg uses its streaming searcher for such input,
     which differs in some `-v`/context corner cases on binary data. Default
     binary reporting (message and NUL offset) matches rg; the raw-file
     behavior for those corner cases also matches rg. The differential matrix
     skips `-v`/`-C1` on decompressed binary fixtures.
  4. Search-layer behavior tightened for parity: count / `--count-matches` /
     `--files-without-match` output is suppressed when the decode child failed
     (partial output is still printed in normal/`-l` modes), and matches from
     a failed stream do not count as a `-q` match, so `-q` exits 2 when only
     partial/failed streams matched while an unrelated successful match still
     exits 0, matching rg.
