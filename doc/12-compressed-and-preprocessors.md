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

- Codec approach matrix:
- Differential results:
- Missing system libraries/codecs:
