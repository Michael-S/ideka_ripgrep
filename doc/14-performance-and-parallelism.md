# Step 14 — Performance Work and Parallel Search

## Purpose

Reach ripgrep-class performance and resource behavior on large trees/files.

## Starting state

- All functional steps through 13 implemented and passing differential tests.

## Required reading

- ripgrep performance notes (`rg --help` environment hints) and known
  optimizations: literal prefiltering, memchr, SIMD scanning, parallelism
- IDEKA stdlib concurrency/atomics/threading (`concurrency.idk`, `thread.idk`)
- Existing profiling tools available (e.g. `perf`, `hyperfine`)
- This project's benchmark fixtures

## Scope

Correctness-preserving optimizations:

- Parallel directory traversal and per-file search workers with bounded queue;
  deterministic `--sort` mode disables parallelism.
- Buffered output per file, ordered flushing where required (rg buffers and
  sorts output per worker; match observable ordering rules).
- Literal fast paths:
  - `-F/--fixed-strings` multi-pattern via Aho-Corasick-like or memmem.
  - Single literal substrings via optimized memchr/memmem-like scan; if IDEKA
    can generate SIMD/asm or call libc `memmem`/`strstr`, evaluate.
  - Required-literal extraction from regex to reject lines quickly.
- Regex engine efficiency: DFA/prefilter for common patterns, byte-class
  prefilter, avoid per-line allocation.
- Reduce copies: search buffers in place, reuse allocations per worker.
- Respect `--max-count`, `--quiet`, etc. for early exits.
- Memory bounds: handle huge files without loading whole content unless
  needed; avoid O(n²) line scanning.
- Benchmark suite with large generated trees and files; record throughput vs
  `/usr/bin/rg` (`hyperfine` or timing loop), covering literal, regex,
  gitignore-heavy, binary, compressed.

## Tasks

1. Build benchmark harness in `scripts/bench.sh` with reproducible fixtures
   and metrics (wall time, RSS).
2. Profile current implementation to find hotspots; document findings.
3. Implement parallelism with a worker pool and thread-safe queues; verify
   output equivalence with single-threaded mode (normalize order where rg does).
4. Implement prefilter/literal optimizations behind correctness tests; never
   change match results.
5. Add regression performance gates (e.g. within a documented factor of rg on
   defined benchmarks); avoid flaky absolute thresholds.
6. Re-run full differential and unit suites.

## Acceptance criteria

- Benchmarks documented with before/after numbers.
- No correctness regressions in differential suite.
- Performance on large literal/regex benchmarks is in ripgrep's class
  (state exact measured ratios; aim within 2–5x for first pass, track gaps).
- Thread count honors `-j/--threads` and env vars as rg does.

## Pitfalls

- Parallel output ordering must not interleave lines within a file.
- SIMD or unsafe FFI requires strict bounds checks; test boundary cases.
- Literal prefilter must respect case-insensitivity, regex metacharacters,
  multiline, and zero-width patterns.
- Do not trade memory unboundedly for speed; check RSS.

## Completion record

- Status: implemented.
- Benchmark setup and results table: `scripts/gen_bench_fixtures.py` generates
  deterministic fixtures under `build/bench/fixtures` (35 MiB big file, 240-file
  tree, gitignore-heavy tree, 20 MiB binary, 40 gzip files); `scripts/bench.sh`
  compares median wall time and peak RSS against `/usr/bin/rg` 14.1.0 and has a
  `--gate` mode. Before/after table and profiling findings are in
  `doc/performance.md`; baseline was the step-13 commit `f2da7d4`
  (`literal_big` 10.77 s -> 47 ms, `regex_big` 10.76 s -> 113 ms,
  `literal_tree` 1.65 s -> 7 ms; peak RSS 139 MB -> 38 MB on the big file).
  Largest-file ratios are 3.9x literal, 3.2x `-F`, 5.8x regex; tree workloads
  are 0.5x-2.1x of rg.
- Optimizations implemented: worker pool with bounded queue and ordered
  whole-file flush (cross-file heading/context separator parity); literal
  fast paths via `memmem` for plain literals and multi `-F`; conservative
  required-literal regex extraction as file/line prefilter; sparse line
  collection (only matching lines materialized, lazy line numbers, borrowed
  line slices); `memchr`/`memrchr`/`memmem`/`memcpy` libc scanning and direct
  read into pre-sized buffers; libc malloc/free for ByteBuf/Writer/LineStore
  hot allocations to avoid spin-lock contention; `-j` parsing already in CLI,
  default thread count from `get_nprocs()`, `--threads 0` auto; parallel
  disabled for sort/quiet/json/stats/-z/--pre/stdin to preserve deterministic
  behavior and fork safety.
- Tests: `tests/integration/parallel_diff.py` (236 checks: parallel == `rg -j1`
  on explicit multi-file lists across modes/flags, and parallel == `-j1` on
  directory/compressed/binary/ignore/multiline/sort searches), wired into
  `scripts/test.sh`; full `scripts/test.sh` passes all unit and differential
  suites (regex 3039/3039, pcre2 4398/4398, search 367/367, output 232/232,
  encoding 501/501, compress 580/580, replace 66/66, json 104/104, parallel
  236/236). `scripts/bench.sh --gate` passes.
- Files changed: `src/io/buffer.idk`, `src/output/output.idk`,
  `src/search/search.idk`, `scripts/bench.sh`,
  `scripts/gen_bench_fixtures.py`, `tests/integration/parallel_diff.py`,
  `scripts/test.sh`, `doc/performance.md`, `doc/00-index.md`,
  `doc/14-performance-and-parallelism.md`.
- Remaining performance gaps: regex matches ~6x rg (Pike VM per candidate
  line, no DFA/SIMD inner prefilter); literal big-file ~3-4x rg (per-match line
  bookkeeping/output); `-q`, `--json`, `--stats`, `-z`/`--pre`, `--sort*` stay
  single-threaded; deterministic parallel order (matches `rg -j1` on explicit
  paths, unlike rg's nondeterministic default); thread count capped at 256;
  worker VM scratch state is per-worker (compiled programs share mutable
  thread lists and cannot be shared across threads).
