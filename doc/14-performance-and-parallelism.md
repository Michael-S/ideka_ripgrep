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

- Benchmark setup and results table:
- Optimizations implemented:
- Remaining performance gaps:
