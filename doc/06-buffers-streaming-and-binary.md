# Step 06 — Buffers, Streaming, and Binary Handling

## Purpose

Provide the low-level I/O and memory layer for scanning files and streams.

## Starting state

- Step 02 complete; no search pipeline yet.

## Required reading

- IDEKA stdlib `io.idk`, `filesystem.idk`, `memory`/allocation modules,
  `streams.idk`, `linux.idk`
- ripgrep flags: `--mmap`, `--no-mmap`, `--binary`, `--text`, `--null-data`,
  `--crlf`, `--max-count` (I/O interaction)
- `doc/rg-flag-matrix.md`

## Scope

- Bounded-memory streaming line reader over files, stdin, and pipes.
- Arbitrary-length lines (must not fail on a huge line; decide allocated buffer
  growth policy).
- CRLF handling: detect and handle `\r\n`, strip `\r` where rg does.
- NUL/binary detection: detect binary when NUL byte found, report
  "binary file matches" vs stop vs `--text`/`--binary` behavior; match rg's
  actual default and flags.
- `--null-data` mode with NUL as line terminator.
- Memory-mapping option only if feasible; avoid dependency on mmap for
  correctness. Default to buffered reads.
- Low-level decompression hook interface (used in step 12) and preprocessor
  command output hook.
- Error propagation with path + OS error text; no crashes on unreadable files.
- Safe handling of file descriptor/pipe cleanup.

## Tasks

1. Implement buffer/arena helpers with explicit growth and overflow checks.
2. Implement a `LineReader` interface with `next_line` returning bytes,
   terminator details, and EOF/error status.
3. Implement raw byte search helpers needed by the matcher (memchr-like scan)
   in IDEKA, or plan the optimization boundary for step 14.
4. Implement binary detection policy as a configurable scanner mode.
5. Unit tests: empty files, no trailing newline, very long lines, CRLF,
   embedded NULs, multiple consecutive newlines, stdin, read errors.
6. Integration tests with a simple literal matcher stub once step 07/09 lands.

## Acceptance criteria

- Line splitting matches a reference test for all edge cases listed.
- No memory leaks or unbounded growth under repeated scan tests (measure with
  a large synthetic file).
- Binary detection flags match rg on fixture files.

## Pitfalls

- Do not assume file size fits in a small fixed stack buffer.
- Buffered read boundaries split lines; carry partial lines across reads.
- Preserve original bytes for output; stripping `\r` must not corrupt match
  spans used later for highlighting/replacement.
- Ensure stdin is read in binary mode on Linux; no distinction needed beyond
  correct fd handling.

## Completion record

- LineReader API and tests: `src/io/buffer.idk` provides growable `ByteBuf`
  (doubling growth, explicit overflow/length checks), `LineReader` over file
  descriptors (`lr_init_fd`/`lr_init_path`), in-memory buffers (`lr_init_mem`),
  and hookable `ByteSource` callbacks (`lr_init_source`) for step 12
  decompression/preprocessor command output, plus `lr_next`/`lr_scan_all`,
  `mem_find_byte`/`mem_find_2`/`mem_find_literal`, binary detection policy
  (`BIN_AUTO`/`BIN_BINARY`/`BIN_TEXT`, disabled under `--null-data`) and
  `bin_message` formatting. `tests/unit/buffer_reader_test.idk` passes:
  empty files, missing trailing newline, consecutive newlines, CRLF default
  and `--crlf` stripping (raw byte span preserved via `raw_len`/`had_cr`),
  lone CR, `--null-data` records, NUL/binary offsets, all binary modes,
  message text, buffer growth/overflow, byte search helpers, a 150 KB line
  across read-chunk boundaries, ByteSource hook call/close, missing-file
  error propagation and bad-fd read errors. `scripts/test.sh` passes.
- Binary behavior verified against rg: `tests/integration/test_buffers.sh`
  (14/14) compares LineReader binary offsets and `bin_message` output with
  `/usr/bin/rg` 14.1.0 on `tests/corpus/buffer/binary_early.bin` and
  `binary_after.bin` for default, `--binary`, and `--text` modes, verifies
  text/`--null-data` files are not flagged, and exercises stdin.
- Memory measurements: 20 repeated scans of a 2 MiB single-line file
  (+1000 short lines) peaked at 3244 KiB max RSS (driver measured with
  `/usr/bin/time -f '%M'`; test asserts < 32 MiB). Each scan closes and frees
  its reader buffers; the line assembly buffer is reused across lines.
- Files: `src/io/buffer.idk`, `tests/unit/buffer_reader_test.idk`,
  `tests/unit/buffer_scan_driver.idk`, `tests/integration/test_buffers.sh`,
  `tests/corpus/buffer/`, `scripts/test.sh`.
- Known gaps: `--mmap`/`--no-mmap` and auto mmap were implemented in the
  Phase 1 follow-up (`doc/17-performance-improvements.md`) using the extended
  `ByteBuf` mapping fields; stdin/compressed/preprocessed inputs still use
  owned buffers. Line assembly copies into a reusable buffer rather than
  returning zero-copy slices; optimization belongs to step 14. Decompression
  and preprocessor hooks were
  carried as interfaces (`ByteSource`/fd); step 12 implemented the
  decompression/preprocessor transform as a whole-buffer stage in
  `src/codec/compress.idk` rather than through `lr_init_source`, while the
  hook remains available for future streaming work.
