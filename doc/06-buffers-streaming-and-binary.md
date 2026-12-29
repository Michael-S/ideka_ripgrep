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

- LineReader API and tests:
- Binary behavior verified against rg:
- Memory measurements:
