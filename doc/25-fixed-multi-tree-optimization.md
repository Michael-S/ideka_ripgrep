# Follow-up Plan — Multi-Literal Tree Search (`fixed_multi_tree`)

This document is a follow-up to `doc/21-multi-literal-scan-optimization.md`,
`doc/24-fixed-big-parallel-scan.md` and the performance records in
`doc/performance.md`. It targets the one remaining workload where the current
tree is consistently slower than ripgrep 14.1.0:

```
main -F -e needle_ -e alpha_beta tree
```

on the benchmark fixture (240 nested files, ~8.5 MiB total, ~24 KiB per file,
5,110 matched lines, every file contains matches), aiming to make this tool
reliably faster than `rg` on that workload **without regressing any other
benchmark**, especially `fixed_sel_big` (which relies on the existing
Aho-Corasick path) and the other tree workloads.

This is a performance plan, not a feature step: observable CLI behavior,
output bytes, exit codes, deterministic parallel output order, stats/count
semantics and the documented intentional differences must remain identical.

Line numbers are from the current tree (`477d39e`); re-check them before
editing.

## Measured starting point

Warm-cache, 20 interleaved runs on this 4-CPU host, stdout to `/dev/null`
(`build/main/main` vs `/usr/bin/rg` 14.1.0). Shared-host load moves the
absolute medians by 1-2 ms; the deltas below are the structural signal.

| Command on `tree/` | rg ms | ours ms | ratio | notes |
|---|---:|---:|---:|---|
| `-F -e needle_ -e alpha_beta tree` (benchmark) | 8.9-10.1 | 9.0-9.4 | ~1.0-1.22x | `sparse_emit_plain_lit` |
| same, `-j1` | — | 11.2-11.6 | — | parallel pool saves ~2-2.5 ms |
| `-F needle_ tree` (one literal) | 9.0 | 8.3 | 0.92x | single-literal memmem path |
| `-F alpha_beta tree` (one literal) | 7.7 | 7.8 | 1.01x | single-literal memmem path |
| `-F -e needle_ -e alpha_beta -c tree` | 8.6 | 8.3 | 0.96x | scan/count only |
| `-F -e zzz_a -e qqq_b tree` (no match) | 9.0 | 7.8 | 0.86x | walk + full scan, no output |

The tree has 240 small files (not eligible for the intra-file split from
`doc/24`, which requires >= 2 MiB), so this workload is bound by parked
process overhead plus per-file work:

- **Two-literal penalty**: ours is ~0.7-1.2 ms slower with two literals than
  with one literal on the same tree, while `rg` is flat. This is the main
  workload-specific gap.
- **Output cost**: plain multi-literal output is ~0.7 ms above `-c` on the
  same scan (5,110 lines).
- **Parallel/pool overhead**: `-j1` is ~2-2.5 ms above the default pool, and
  both binaries spend most of the remaining time in process startup, walking
  240 entries, and opening/mapping 240 small files. Beating `rg` reliably
  needs shaving both the literal-set scan and some per-file/tree overhead,
  not just noise-level scan tuning.

### Where the time goes (code inspection)

- `src/search/search.idk:1865-1892` `mat_compile`: for multiple patterns it
  always builds a combined alternation and calls `re_compile` before
  `mat_setup_fast`; for `-F` fixed strings (single and multiple) this regex
  compilation is discarded when `mat_store_lits` sets `lit_fast`. Every
  file-pool worker compiles its own `Matcher` at `par_worker` (`:8118`), so
  the fixed-multi tree workload pays this compile 4 times (plus the main
  state) for patterns that are never matched through the regex engine.
- `src/search/search.idk:1310-1352` `mat_store_lits` / `:911` `ac_build`:
  two fixed literals build an Aho-Corasick automaton with a full 256-entry
  transition table per node. `mat_prefer_ac` (`:1455`) samples a buffer and
  locks `m.ac_pref` after the first file >= 4 KiB. On the 24 KiB tree files
  the density heuristic picks the **scalar** AC byte loop for the two literals
  instead of the SIMD `memmem`/rare-byte path used for a single literal.
- `src/search/search.idk:1715-1807` `mat_lit_next_occ` / `mat_lit_find`:
  the multi-literal memmem path keeps one cursor per scan literal and uses
  SIMD rare-byte search only when `rare_ready` is set, which only happens for
  buffers >= 64 KiB (`:1749`). Tree files (24 KiB) always use libc `memmem`.
- `src/search/search.idk:5550-5605` `sparse_emit_plain_lit`: one
  `mat_next` -> `mat_lit_find` call per match (5,110 times), each resolving
  line boundaries with `mem_rfind_byte`/`mem_find_byte`.
- `src/search/search.idk:8052-8102` `par_sink_write`: every file's buffered
  output is copied into a freshly malloc'd `OutChunk` under the shared mutex;
  the multi-file pool touches this 240 times on the tree workload.
- `src/search/search.idk:7270-7295` `process_file` / `try_mmap_file`: small
  tree files go through open/fstat/mmap/madvise/munmap per file. Fine as a
  general path, but it is part of the shared ~7-8 ms floor both binaries pay.

### What upstream ripgrep does

Traced in `../ripgrep` (commit `496a9db`):

- Fixed multi-pattern sets are compiled into a literal alternation; matching
  uses a SIMD literal prefilter (`memchr`/`aho-corasick` with memchr/Teddy
  prefilters) and only runs the regex automaton after a candidate is found.
- The per-file searcher is single-threaded, but file-level work is spread
  across a work-stealing pool with direct per-file output buffers.
- Small files are read into a buffer rather than mmap'd when mmap is not
  beneficial, and walking is parallel with the search work.

The target is therefore to remove our discarded fixed-string regex compile,
use a SIMD scan for small literal sets instead of scalar AC, and trim
per-file tree overhead while keeping the AC path for larger literal sets.

## Phase plan

Each phase is independently shippable, must keep `bash scripts/test.sh` and
`python3 scripts/differential.py --suite all` green, and must be measured with
`bash scripts/bench.sh --reps 5 --gate` plus an interleaved probe of
`fixed_multi_tree` before proceeding to the next phase. Phases 1 and 2 are
required for the target; Phase 3 protects the win against host-load drift by
lowering the shared tree floor.

### Phase 0 — Multi-literal tree probe and parity harness (small)

- Add `scripts/fixed_multi_microbench.sh` (or extend
  `scripts/fixed_microbench.sh` with a `--tree` mode) that runs 30 interleaved
  warm-cache repetitions on the `tree/` fixture for our binary and `rg`, with
  medians/minima for:
  - benchmark command, `-j1`, `-j2`, `-j4`;
  - single-literal controls (`-F needle_`, `-F alpha_beta`);
  - `-c`, `--count-matches`, `-l`, `-L`, `-q`, `-n`;
  - no-match set (`-e zzz_a -e qqq_b`), one-present/one-absent set;
  - a synthetic nested fixture with files of different distributions (e.g.,
  dense in one half, sparse in the other, one literal absent in some files).
- Record byte-identical output against `rg -j1` (`cmp`) for `-F` multi
  plain, `-n`, `-c`, `--count-matches`, `-l`, `-L`, `-q`, `-o`, `-v`, `-C1`,
  `-C1 -n`, `--passthru`, `-m`, `--stats` (timing lines stripped), and
  overlapping/prefix literal sets (`-e a -e ab`, duplicate `-e`).
- Add the same isolation shape to the probe as in `doc/24`: `-j1` separates
  scan/emitter cost from pool cost, `-c` separates output cost, and the
  single-literal controls isolate the literal-set engine cost.
- Confirm the modes that must stay untouched (JSON, replacement, color,
  multiline, compressed, stdin, explicit encoding, `-z`/`--pre`, `-i`/`-w`/`-x`
  fallback) are covered by the differential suites before changing code.

### Phase 1 — Fixed-string fast path and literal-engine selection

1. **Skip the throwaway regex compile for fixed strings**
   (`src/search/search.idk:1859-1893` `mat_compile`):
   - When `o.fixed_strings` is true, patterns are ASCII, all non-empty, no
     `-w`/`-x`, and case mode is eligible (same predicates as `mat_setup_fast`
     at `:1580-1630`), call `mat_store_lits` directly and return without
     building the combined alternation or calling `re_compile`. Apply to both
     single and multiple fixed patterns (the single-pattern path currently
     also compiles `m.re` before `mat_setup_fast`).
   - Keep the existing regex compile as fallback for ineligible fixed strings
     (case-insensitive/smart-case, word/line regexp, non-ASCII, empty
     patterns), PCRE2, and all non-fixed patterns.
   - Make sure `m.re` fields are safely zero/initialized for the literal-only
     path (never entered by `mat_find_at`/`mat_has_match`/capture paths while
     `lit_fast` is true; fall back to regex compile if any field is required
     by diagnostics). Verify worker-pool compile errors still propagate
     identically.
   - Expected: removes 4-5 redundant regex compilations on `fixed_multi_tree`;
     helps every `-F` workload, including the tree and single-file paths.
2. **Do not choose scalar AC for tiny literal sets on small buffers**
   (`src/search/search.idk:1455-1493` `mat_prefer_ac` and `:1736-1807`
   `mat_lit_find`):
   - For `n_lit_scan <= 2` (and measure `<= 4`), prefer the per-literal
     SIMD/memmem multi-cursor path instead of AC unless the root-byte density
     is very high. For the benchmark set (`needle_`, `alpha_beta`), two
     `memmem` scans with cached per-literal cursors replace the scalar AC
     byte loop.
   - Do not permanently lock `ac_pref` based on the first small file; choose
     per Matcher from the actual buffer/aggregate distribution, or only lock
     after a sufficiently large sample. Worker Matchers are reused across
     files and must not carry a heuristic tuned for one file's density into
     unrelated files.
   - Extend rare-byte selection to buffers >= 4 KiB (or prepare it lazily on
     the first file per Matcher) so `mat_lit_next_occ` can use the AVX2/SSE2
     rare-byte scan on tree files, and fall back to `memmem` if a rare byte is
     too common or the literal is short.
   - Keep the AC path for larger sets used by `fixed_sel_big` (6 literals):
     if the set-size threshold is changed, gate it on measured
     `fixed_sel_big` parity in the bench prior to commit.
   - Expected: removes the ~0.7-1.2 ms two-literal penalty on the tree and
     brings multi-literal scan cost at or below the single-literal path.

### Phase 2 — SIMD literal-set scan and batched emission for tree-sized buffers

1. **Add a SIMD multi-literal scanner** in `src/io/buffer.idk`:
   - `mem_scan_literal_set_simd`: for 2-8 literals, pick each literal's rare
     byte (existing rare-byte machinery, per Matcher) and scan 32 bytes per
     AVX2 iteration comparing against the distinct rare bytes with
     `vpcmpeqb` + `vpmovmskb` (SSE2 16-byte and scalar/memmem fallback as with
     `mem_scan_byte_batch`). Verify the full literal at candidate offsets with
     an inline masked word compare for <= 16 bytes (`mem_eq_n` otherwise) and
     return the earliest match with leftmost-first tie-breaking.
   - Keep per-literal next-occurrence cursors so repeated `mat_next` calls from
     the emitter do not rescan bytes before their next candidate; a full
     literal-set scan from `start` must still be correct for `mat_find_at`
     starts that are not monotonic.
   - Evaluate a Teddy-style 2-byte/nibble prefilter for 3-8 literals and keep
     whichever is faster on the `fixed_sel_big` and tree fixtures; retain AC
     and memmem fallbacks and the existing overflow/short-literal guards.
2. **Reduce per-match overhead in the direct emitter**
   (`src/search/search.idk:5550-5605` `sparse_emit_plain_lit`, and the
   matching `sparse_collect_lit`/`sparse_count_plain_lit` loops):
   - Consume matches from the literal-set scanner in increasing offset order
     without re-resolving the same matched line; keep `st_line_has_nul`, line
     number advancement and `w_plain_line` semantics identical.
   - For no-`-n` plain output, bulk-write contiguous matched line ranges into
     the worker Writer (already buffered) rather than one `w_plain_line` call
     per line where it is trivially contiguous; preserve `-n`, `-o`, color,
     CRLF, null-data and binary paths.
   - Expected: scans at memory bandwidth on tree buffers; the 5,110-line
     output loop is no longer the dominant per-file cost.

### Phase 3 — Per-file tree overhead (protects the win, broad tree benefit)

1. **Small-file buffered read path** (`process_file` at `:7270-7295`,
   `try_mmap_file`):
   - For regular files <= 64 KiB (tunable) in auto mmap mode, read directly
     into the worker's reusable `ByteBuf` via fstat-sized single read loop
     instead of mmap/madvise/munmap. Keep mmap for larger files, explicit
     `--mmap`, and keep the existing `--no-mmap` read path untouched.
   - Skip the path for `-z`/`--pre`, explicit encoding, stdin and any mode
     needing the map pointer; release/`bb_reset_reuse` must not call `munmap`
     on a non-mapped buffer. Keep lazy-64 KiB binary detection and byte
     offsets identical.
   - This is general tree work, not multi-literal specific: it should help
     `literal_tree`, `regex_tree`, `ignore_tree` and `fixed_multi_tree`
     without touching big-file paths.
2. **Trim parallel output-chunk overhead** (`par_sink_write` `:8052-8102`):
   - Avoid a fresh `OutChunk` malloc plus copy per file: pool/recycle chunk
     buffers per worker or hand off the worker Writer's completed buffer to
     the chunk and allocate a replacement lazily. Do not emit chunks for
     files with zero output, and preserve the queue bound/backpressure and
     ordered deterministic flush.
   - Keep per-worker `Matcher`/Writer reuse (already in
     `par_init_worker_state`) and avoid repeated per-file allocations of error
     writers where they are empty.
   - Expected: removes 240 small allocations/copies/locks from the tree
     benchmark; only adopt if the interleaved probe shows a repeatable gain.

### Phase 4 — Tail latency (only if the target is not met)

- Allocate literal pattern copies/`lit_next`/rare arrays from a single
  allocation per Matcher instead of four small `fmalloc` calls per worker.
- Defer `mat_prepare_rare`/AC tables for literal sets until the first
  non-empty buffer is seen, and avoid building AC entirely when a set is
  handled by the SIMD scanner.
- Bulk-copy matched line ranges in the plain emitter if the output loop still
  shows up above the scan cost.
- Do not change generic `emit_record`/color/JSON/replacement paths for this.

## Risks and non-regression rules

- **Leftmost-first and overlap semantics**: `mat_lit_resolve_end` picks the
  lowest pattern index at a position and full span length. Any SIMD
  literal-set scanner and any engine-selection change must preserve exact
  tie-breaking for `-e a -e ab`, duplicate literals, prefix-pruned scan sets,
  non-overlapping iteration and empty-match exclusion. Add differential cases
  before changing the engine.
- **Heuristic state across files**: a worker Matcher is reused for many files.
  Do not lock an AC-vs-SIMD choice from the first small file's density, and
  do not share mutable cursors/rare-byte arrays between workers.
- **Fixed-string fast path eligibility**: `-F` only goes regex-free when the
  same predicates as `mat_setup_fast` hold (ASCII, non-empty, no `-w`/`-x`,
  case-sensitive or smart-case-without-uppercase). `-i`, smart-case with
  uppercase, PCRE2, and non-ASCII must keep the old compile path and error
  behavior.
- **Small-file read semantics**: preserve `--mmap`/`--no-mmap` behavior,
  stats bytes-searched, BOM/encoding handling, lazy binary NUL offsets and
  the binary message, compressed/`--pre` paths, unreadable-file diagnostics,
  and SIGPIPE/exit codes. Never treat a mapped pointer as a heap buffer or
  vice versa.
- **Worker output ordering**: all parallel output must remain byte-identical
  to `-j1` and in walker/argument order; only the ordered flusher writes to
  stdout. Chunk pooling must not reorder chunks or deadlock on backpressure.
- **Regression gate**: every phase must pass `bash scripts/bench.sh --reps 5
  --gate` with all 16 workloads at or better than current documented ratios
  within noise, and the full differential suites (current 1300/1300) plus
  new `doc25_*` cases, unit tests and `parallel_diff`.
- **Specific non-regression targets**: `fixed_sel_big` must stay on its AC /
  fast path at its current ~0.4x ratio; `literal_big`, `fixed_big`,
  `regex_*_big`, `invert_*`, `context_big`, `nomatch_big`, `binary_big`,
  `compressed_tree` must not regress from the new I/O or engine-selection
  paths.

## Tests to add

- Manifest `doc25_*` cases on nested tree-like fixtures:
  - `-F -e a -e ab` overlapping/prefix literals, duplicate `-e`, one literal
    absent, all absent, one literal a prefix of another, case-sensitive vs
    `-i`/smart-case fallback, `-w`/`-x` fallback;
  - `-n`, `-c`, `--count-matches`, `-l`, `-L`, `-q`, `-o`, `-v`, `-C1`,
    `-C1 -n`, `--passthru`, `-m`, `--stats`, `--sort path`, `-j1` vs default;
  - binary NUL in a small file, CRLF, `--null-data`, JSON/replacement/color
    smoke cases, and a file larger than the small-file threshold mixing
    mapped and buffered files in one run.
- `tests/integration/parallel_diff.py`: generated nested tree (many files
  around 16-24 KiB) with multi-literal fixed sets searched default vs `-j1`
  vs `rg -j1`, byte-identical output/exit codes across the modes above;
  files with different literal densities to catch heuristic-locking bugs;
  a large file alongside small files to verify the pool budget and ordering.
- Unit tests for the new buffer primitives (`mem_scan_literal_set_simd`,
  rare-byte selection, batched occurrence offsets) across offsets, AVX2/SSE2
  tails, small capacities, dense/sparse haystacks and literal sets of sizes
  1/2/3/8 plus fallback when AVX2 is unavailable.
- Parity check for fixed-string compile removal: invalid/unusual fixed
  patterns, `-F` with newline/CR CLI validation, `-F -i`/`-F -w` paths, and
  worker compile-failure propagation.

## Acceptance

- `bash scripts/bench.sh --reps 7 --gate`: all 16 workloads pass, with
  `fixed_multi_tree` at **<= 0.8x rg** (target ~0.6-0.75x, i.e., a consistent
  1-3 ms win on this host), no other workload regressed beyond noise, and the
  geometric mean ratio <= its current 0.75x.
- `scripts/fixed_multi_microbench.sh` 30-rep interleaved medians show
  `fixed_multi_tree` and its single-literal controls at or below rg, with
  output `cmp`-identical to `rg -j1` for all parity cases; repeated runs at
  different host load keep the median ratio below 0.85x.
- `bash scripts/test.sh` passes (unit, integration, differential core +
  compressed), `python3 scripts/differential.py --suite all` passes all
  existing 1300 cases plus new `doc25_*` cases, and the same after
  `bash scripts/release.sh` against `dist/rg`.
- Update `doc/performance.md` current comparison table and a doc/25
  completion record (files changed, measured before/after, tests run);
  update `doc/00-index.md` follow-up list.

## Tracking

| Phase | Status | Main change | Measured impact |
|---|---|---|---|
| 0 | implemented | `scripts/fixed_multi_microbench.sh` (19 parity cases + 19 tree workloads) | baseline recorded; parity green |
| 1 | implemented | fixed-string regex-compile skip (`mat_fixed_lit_ok`); small fixed literal sets bypass scalar AC; rare-byte prep threshold 4 KiB | removed 4-5 throwaway compiles and the two-literal scalar AC penalty |
| 2 | implemented | existing per-literal AVX2 rare-byte/memmem cursors used for 2-literal sets; direct named-line plain emitter (`w_plain_prefixed_line`) for both literal and candidate emitters | multi-literal scan no longer slower than single; plain tree output avoids LineStore/emit_record |
| 3 | implemented | small-file read reuses already-open fd; worker per-file state reset without Matcher copy; fewer condvar wakes; sequential path for <=512 text files (compressed/pre kept pooled) | tree floor lowered; all tree workloads improved |
| 4 | not needed | allocation/startup tail | target met without it |

## Completion records

### Phases 0-3 — multi-literal tree implementation

Files changed:

- `src/search/search.idk`:
  - `mat_fixed_lit_ok` + `mat_compile`: fixed-string `-F` literal sets that
    `mat_setup_fast` routes to `mat_store_lits` skip the combined regex
    alternation compile; `prog_init(@m.re)` keeps `mat_free` safe.
  - `mat_prefer_ac`: `m.lit_fast & m.n_lits <= 2` chooses the per-literal
    SIMD/memmem cursors instead of the scalar AC transition loop; larger sets
    such as `fixed_sel_big` (6 patterns, 2 prefix-minimal literals) keep AC.
  - `mat_lit_find`: rare-byte preparation now starts at 4 KiB instead of
    64 KiB so 24 KiB tree files use the existing AVX2/SSE2 rare-byte scan.
  - `match_plain_path_fast_eligible` + `sparse_emit_plain_lit` /
    `sparse_emit_plain_req`: plain multi-file `path:` output (and `-n`)
    bypasses LineStore construction and per-line `emit_record`/`out_path`
    loops; both direct emitters now take the path and write a prebuilt
    path-separator-transformed prefix with one writer reserve per line.
  - `try_mmap_file`: small regular files in auto mode are read from the
    already-open fd instead of closing and reopening via
    `read_file_all_into`; preserves pre-sizing, growth, error handling and
    empty-file behavior.
  - `par_init_worker_state`: subsequent files reset the search fields
    without copying the large `Matcher` struct or reinitializing the Writer;
    `par_sink_write`/`par_worker` only wake the flusher when publishing the
    result it is waiting for, and the flusher only wakes work waiters when
    any exist; `wait_work` tracks blocked workers.
  - `run_search`: text-file searches with <=512 entries stay on the
    sequential path (byte-identical) because ordered-pool synchronization
    costs more than the small scan; `-z`/`--pre` remain on the pool.
  - `intra_scan_eligible`: does not use the intra-file chunk path when the
    direct plain emitter needs filename prefixes (avoids dropping `path:`).
- `src/output/output.idk`: `w_plain_prefixed_line` (prefix + separator +
  optional lineno + content + newline in one reserve/copy, byte counting and
  flush threshold identical to `w_plain_line`).
- `scripts/fixed_multi_microbench.sh`: 19 `cmp`/exit parity cases against
  `rg -j1` and 19 interleaved tree workloads.
- `tests/integration/parallel_diff.py`: doc/25 checks over 200-file
  (sequential tree) and 520-file (parallel pool) generated trees covering
  multi-literal plain, `-n`, `-c`, `-w`, regex multi-pattern and path separator
  parity against `-j1`/`rg -j1` (516/516 total).
- `tests/differential/manifest.jsonl`: 20 `doc25_tree_*` cases for nested
  dirs, prefix-overlap/duplicate literals, `-i`/`-w` fallback, filename
  prefix/`--path-separator`, `-n`, counts, `-l`, `--files-without-match`,
  `-q`, `-o`, `-v`, `-C1`, `--heading`, `--no-filename`, `-m`,
  `--passthru` and regex multi-pattern output.

Measured (30/20-rep interleaved `fixed_multi_microbench.sh`, warm cache,
4-CPU host, medians in ms):

- `multi_tree` (benchmark command): rg 9.78 / ours 7.30 = 0.75x
  (min 8.58/6.22); before the change ours was ~9.0-9.4 vs rg ~8.9-10.1
  (~0.95-1.22x).
- `multi_j1`: 12.60 / 6.89 = 0.55x; `multi_j4`: 10.77 / 7.14 = 0.66x.
- Single-literal controls: `needle_` 9.60 / 6.54 = 0.68x, `alpha_beta`
  9.60 / 6.19 = 0.65x.
- `multi_count` 0.65x, `multi_count_matches` 0.68x, `multi_files` 0.62x,
  `multi_without` 0.59x, `multi_quiet` 0.56x, `multi_line_no` 0.75x,
  `multi_nomatch` 0.65x, `multi_one_present` 0.68x. All parity cases pass.
- `bash scripts/bench.sh --reps 7 --gate`: all 16 gates pass;
  `fixed_multi_tree` 11/8 ms = 0.76x (first run 13/8 = 0.68x),
  `fixed_sel_big` unchanged on its AC path at 0.38x, geometric mean 0.71-0.76x.
  `compressed_tree` stays on the pool (the <=512 sequential cutoff excludes
  `-z`/`--pre`) and measured 20/19 ms in a targeted 12-rep probe.

Tests run:

- `bash scripts/test.sh` passes (unit/integration, `parallel_diff` 516/516,
  differential core 1265/1265, compressed 40/40).
- `python3 scripts/differential.py --suite all` 1320/1320.
- `bash scripts/release.sh` passes; `python3 scripts/differential.py --binary
  "$PWD/dist/rg" --suite all` 1320/1320.

Deviations / remaining notes:

- No new `mem_scan_literal_set_simd` primitive was added: after Phase 1 the
  existing per-literal AVX2/SSE2 rare-byte scan with cached next-occurrence
  cursors already scans each literal in one SIMD pass, and the benchmark
  target was met with that plus the direct emitter. The odd literals get
  exact leftmost-first resolution through `mat_lit_resolve_end`.
- Invert and plain-context multi-literal searches remain on the generic
  path (`multi_invert` ~2.5x, `multi_context` ~1.1x) and `--passthru` remains
  ~3.5x; neither is a benchmark workload or a doc/25 acceptance gate.
- No per-entry file-size check is done for the <=512 sequential cutoff;
  a handful of huge files could prefer the pool, but all benchmark tree
  workloads are in the improved range and the output is identical either way.
