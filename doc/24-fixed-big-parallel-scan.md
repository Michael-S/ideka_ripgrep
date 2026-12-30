# Follow-up Plan — Large-File Fixed-String Optimization (`fixed_big`)

This document is a follow-up to `doc/21-multi-literal-scan-optimization.md`,
`doc/22-candidate-regex-path-optimization.md`,
`doc/23-context-direct-emission-optimization.md` and the performance records
in `doc/performance.md`. It targets the `fixed_big` benchmark
(`-F needle_token bigfile.txt`, 34,975,146 bytes, 400,000 lines, 7,421 matched
lines, 401,607 output bytes) and aims to make this tool **substantially faster
than ripgrep 14.1.0** on that workload while leaving every other benchmark
workload at or better than its current ratio.

The plan is a performance plan, not a feature step: observable CLI behavior,
exit codes, output bytes, deterministic parallel output order, stats/count
semantics and documented intentional differences must remain identical.

Line numbers are from the current tree (`769370a`); re-check them before
editing.

## Measured starting point

Warm-cache medians on this 4-CPU host, stdout to `/dev/null`, 20-30
interleaved runs (`build/main/main` vs `/usr/bin/rg` 14.1.0). Absolute values
move a few ms with shared-host load; the table is the structural picture.

| Command on `bigfile.txt` | rg ms | ours ms | ratio | notes |
|---|---:|---:|---:|---|
| `-F needle_token` (benchmark) | 10.2 | 9.5 | 0.93x | `sparse_emit_plain_lit` |
| `-F needle_token` (`-j1`) | — | 8.9 | — | same path |
| `-F -c needle_token` | 10.0 | 9.0 | 0.90x | scan-only, output ≈ 0.4 ms |
| `-F -l needle_token` | 5.3 | 14.5 | 2.7x | **no early exit** in literal path |
| `-F zzz_no_such_token` | 10.3 | 8.3 | 0.81x | full scan, zero output |
| `-F --no-mmap needle_token` | — | 69.7 | — | read path is slow/alloc-heavy |
| `--version` (startup floor) | — | 1.0 | — | binary init/option parse |
| `-F x /dev/null` | — | 1.7 | — | startup + file setup |

`bash scripts/bench.sh --reps 9` on this host currently reports `fixed_big`
between 0.72x and ~1.1x depending on run (the reported ~1.43x gap is the same
structural cost under different host load: both binaries are bound by a
single-threaded 35 MiB pass plus page faults). The point of this plan is to
remove the single-threaded/page-fault ceiling so the ratio becomes
consistently well below 1.0x rather than noise-bound around parity.

### Where the time goes

A standalone C probe on the same fixture (scratch experiment, `cc -O2`,
`memmem` + same 12-byte needle) isolates the hardware costs:

| Probe | Time (ms) | Interpretation |
|---|---:|---|
| mmap `MAP_PRIVATE` + `MADV_SEQUENTIAL`, 1 thread memmem (cold PTEs) | 7.0-7.1 | page-fault trap + scan |
| mmap `MAP_PRIVATE | MAP_POPULATE`, 1 thread memmem | 3.6-3.7 | faults batched in one syscall |
| mmap (no populate), 2 threads memmem | 4.7-5.3 | ~1.4x scan scaling |
| mmap (no populate), 4 threads memmem | 2.5-2.7 | ~2.7x scan scaling |
| mmap `MAP_POPULATE`, 4 threads memmem | 2.3-2.4 | best combined |

So out of our ~9.5 ms:

- **~3.5 ms page-fault overhead** from ~8,540 minor faults on the 35 MiB
  mapping (`try_mmap_file` at `src/search/search.idk:2507` maps without
  `MAP_POPULATE` and only calls `MADV_SEQUENTIAL`).
- **~3.5 ms `memmem` scan** in `mat_next` -> `mat_lit_find`
  (`src/search/search.idk:1620`) -> `mem_find_literal`
  (`src/io/buffer.idk:629`), restarted 7,421 times (once per match).
- **~0.4-0.6 ms match loop / line-bound handling** in
  `sparse_emit_plain_lit` (`src/search/search.idk:5397`): per match
  `mem_rfind_byte`/`mem_find_byte`, `st_line_has_nul`, `w_plain_line`.
- **~0.4 ms output** (400 KiB, 7,421 `w_plain_line` calls; the `-c` gap).
- **~1.3-1.7 ms process startup, option parsing, matcher setup**, file
  open/fstat/mmap/madvise/close and dispatch.

rg pays the same single-threaded scan and page-fault costs (its per-file
searcher is single-threaded), which is why both land at ~9-10 ms. The
available wins are therefore: remove page-fault traps, parallelize the scan
within one file, and make the scan itself cheaper.

### What upstream ripgrep does

Traced in `../ripgrep` (commit `496a9db`):

- `crates/searcher/src/searcher/core.rs` runs one `Searcher` per file on one
  thread; large single-file searches are **not** split across threads, so
  ripgrep has no intra-file parallelism to lose parity with.
- The mmap path in `crates/grep-searcher` / `memmap2` maps without
  `MAP_POPULATE`; page faults are taken lazily during the scan.
- Fixed strings go through the regex literal engine in
  `crates/grep-regex` (`RegexMatcher` with a literal prefilter from
  `aho-corasick`/`memchr`); the single-literal scan is `memchr::memmem`
  (two-way algorithm with SIMD prefix acceleration), restarted per match.
- Output is written directly from the sink to a block-buffered writer; there
  is no per-file line store for plain output.

Thus beating rg on `fixed_big` requires doing something rg does not: batch
the page-table setup and split the one large file across cores, then keep the
fast path free of per-match overhead.

## Current implementation in this tree (touchpoints)

- `src/search/search.idk:2507` `try_mmap_file`: `mmap(addr, sz, PROT_READ,
  MAP_PRIVATE, fd, 0)` then `madvise(MADV_SEQUENTIAL)`. No `MAP_POPULATE`
  (Linux x86-64 flag `0x8000`), no parallel pre-fault, no per-size policy.
- `src/search/search.idk:6241` `process_file`: single-threaded per-file body;
  mmap/read decision at `:6293-6318`; lazy 64 KiB binary probe at `:6381-6395`;
  sparse dispatch at `:6468-6520`; lit-fast plain output branch at `:6478-6492`
  calls `sparse_emit_plain_lit`.
- `src/search/search.idk:5397` `sparse_emit_plain_lit`: `mat_next` loop,
  line-start/line-end resolution per new matched line, lazy NUL check,
  `w_plain_line`. Similar direct emitters: `sparse_count_plain_lit` (`:5456`),
  `sparse_emit_plain_req` (`:5500`), `sparse_count_plain_req`, `sparse_early_req`
  (`:5635`), invert and plain-context direct emitters (`:5790+`). All loop
  `mat_next`/`mat_cand_find` sequentially over the whole buffer.
- `src/search/search.idk:4836` `sparse_collect_lit` and `:5682`
  `sparse_collect_req`: record-building paths. `sparse_collect_lit` only breaks
  on `quiet_stop & st.quiet` (`:4932`), never for `MODE_FILES_WITH`/
  `MODE_FILES_WITHOUT`, and `process_file` does no early prefilter in that
  mode — hence `-l` at 14.5 ms vs rg 5.3 ms.
- `src/search/search.idk:1620` `mat_lit_find` / `:1825` `mat_next`: per-match
  call to `rgbuf::mem_find_literal` (`src/io/buffer.idk:629`), which wraps
  libc `memmem`. For a single literal `m.ac_ok` is false; `m.lit_next` is
  allocated even for one literal and each `mat_next` restarts from `start`.
- `src/io/buffer.idk`: SIMD primitives already exist for 1-2 byte scans
  (`mem_count_byte`, `mem_find_any2`, `mem_scan_sentinel_nl`/`_only`,
  AVX2+SSE2 inline asm, `:302-660`); there is no SIMD multi-byte literal
  scanner.
- `src/search/search.idk:6970+` existing multi-file worker pool
  (`par_worker_count`, `par_init_worker_state`, `par_worker`): workers own
  their own mutable `Matcher`/`SearchState` scratch; a large inter-file list
  already uses all cores. Any intra-file parallelism must compose with this
  (no oversubscription, no shared mutable Matcher).
- `src/io/buffer.idk` `read_file_all_into` / non-mmap path: 69 ms on the
  35 MiB fixture, far worse than rg's `--no-mmap`; likely repeated growth
  copies. Not on the `fixed_big` critical path (auto uses mmap for ≥1 MiB)
  but worth fixing so `--no-mmap` is not pathological.

## Phase plan

Each phase is independently shippable, must keep `bash scripts/test.sh` and
`python3 scripts/differential.py --suite all` green, and must be measured with
`bash scripts/bench.sh --reps 5 --gate` plus a targeted interleaved probe of
`fixed_big` before proceeding. Phases 1 and 2 are required to reach the
target; 3 is the next big scan lever; 4 is tail latency.

### Phase 0 — Baseline probe and correctness harness (small)

- Add `scripts/fixed_microbench.sh` (or extend `scripts/regex_microbench.sh`)
  that runs 30 interleaved warm-cache repetitions on `bigfile.txt` for:
  `-F needle_token`, `-F -c`, `-F -l`, `-F -q`, no-match, `-j1`, and the
  rg equivalents, printing medians/min.
- Record byte-identical output (`cmp`) against `rg -j1` for `-F`, `-F -n`,
  `-F -c`, `-F -l`, `-F -o`, `-F -v`, `-F -C1` before any change.
- Confirm the exact files/modes that must stay untouched (JSON, replacement,
  color, multiline, compressed, stdin, explicit encoding) and add a gate
  checklist to the benchmark script so later phases can disable an
  optimization per mode if parity fails.

### Phase 1 — Batched page faults and `-l` early exit (quick wins, low risk)

1. **`MAP_POPULATE` for eligible large mapped files** (`try_mmap_file`
   `src/search/search.idk:2507`):
   - Add a policy parameter (or decide in `process_file`): use
     `MAP_PRIVATE | MAP_POPULATE` (`0x8000`) when `sz >= 1 MiB`, the search is
     a full-buffer scan that will read essentially all of the file (plain
     normal/count/invert/plain-context with no `-q`, no `-l`/`-L`, no `-m`
     except a large `-m`, no `--stop-on-nonmatch`, not `-j`-multi-file when
     workers already cover the file), and mmap mode is auto (not user
     `--no-mmap`). Keep plain `MAP_PRIVATE` for early-exit modes (`-q`/`-l`),
     small files, and any path that may stop near the start.
   - Fall back to plain mmap if the populated mmap fails (memory pressure);
     do not change error diagnostics.
   - Add a unit/integration check for mmap fallback and for `--mmap` behavior
     parity (output, exit code, stats bytes-searched).
   - Expected: `fixed_big` ~9.5 -> ~5.5-6 ms; `-c` ~9.0 -> ~5 ms; also helps
     `literal_big`, `regex_*_big`, `invert_big`, `context_big`, `nomatch_big`,
     `binary_big` (all full scans). Must not change `compressed_tree`
     (buffered, not mmap), tree workloads (files < 1 MiB) or startup.
2. **Early exit for `-l`/`-L` on literal/candidate sparse paths**:
   - In `sparse_collect_lit` (`:4836`) stop at the first matched line when
     `st.mode == MODE_FILES_WITH` (or quiet) and no stats/json/`--stats`
     output needs full counts; mirror `sparse_early_req`'s semantics for
     literal and candidate paths. Ensure `-L` (files-without) still scans until
     a match is found and stops there, and `-c`/`--count-matches`/`--stats`
     keep full counts.
   - `-l` expected to drop from ~14.5 ms to ~2-3 ms (matches rg's ~3.5 ms or
     better once locate/scan costs are minimal). Add differential cases for
     `-F -l/-L/-q`, `--stats -l`, `-c -l` conflicts in the manifest.
3. **Fix the non-mmap read path** (optional in this phase, low risk): size the
   buffer from `fstat` and read with a single loop instead of repeated
   growth/copies (`read_file_all_into`), so `--no-mmap` is within ~10-20 ms
   instead of 69 ms. This is purely additive and gives a fallback if
   `MAP_POPULATE` is rejected on some kernel/VM.

### Phase 2 — Intra-file parallel scan for large mapped files (main win)

Goal: split one large mapped file across cores while keeping output in exact
byte order and preserving all single-file semantics. This is the step that
makes us fundamentally faster than ripgrep (which is single-threaded per
file).

Design:

- **Eligibility gate** (`intra_eligible`): regular file via mmap, `sz >= 2 MiB`
  (tunable threshold; benchmark fixture is 35 MiB), `threads > 1` (respect
  `-j`; default = min(`get_nprocs`, 8) capped to avoid diminishing returns),
  not `--no-mmap`, not `-z`/`--pre`, not explicit encoding, not
  `--sort`? (sort only affects file order, not intra-file order; still fine),
  mode must be one of the current single-pass sparse paths:
  - plain literal/candidate output (`sparse_emit_plain_lit`,
    `sparse_emit_plain_req`), including `--passthru` fallback excluded;
  - plain counts (`sparse_count_plain_lit`/`_req`) and `-l`/`-L`/`-q` early
    exit (later chunks only need to run until the first match; ordered
    early-stop must match sequential semantics);
  - invert direct path and plain-context direct path (`doc/19`/`doc/23`);
  - not JSON, replacement, color, `-o`, vimgrep, multiline, binary+no-text
    (keep binary search on sequential path initially unless lazy-NUL ordering
    is fully specified), CRLF/null-data initially excluded, `-m` excluded
    unless implemented as an ordered truncation.
- **Composition with the existing worker pool**: if the file count is already
  > 1, prefer inter-file parallelism and either disable intra-file chunks or
  divide the available thread budget (`-j` minus active file workers). The
  simplest safe rule: only enable intra-file splitting when a single file (or
  the worker pool has idle threads and the file is large); never spawn more
  total threads than the configured worker count.
- **Chunking**: partition `[0, len)` into `n` contiguous ranges of ~equal byte
  size. Each chunk start (except 0) is moved forward to the next `\n`
  (or `--null-data` delimiter) so every line belongs to exactly one chunk.
  Matches can cross a chunk boundary by at most `max_pattern_len - 1` bytes:
  scan each chunk `[start, end + overlap)` clamped to `len`, or simpler:
  chunk ranges overlap by `max_lit_len - 1` and each worker reports matches
  whose start lies in `[start, end)`; this preserves whole-buffer literal
  semantics (needle cannot contain newline in line mode). For regex
  candidate verification, verify full lines with boundaries extended into
  the neighbor chunk only as needed, or assign the boundary-straddling line
  to the earlier chunk and let that worker examine up to the line end.
- **Per-worker state**: each chunk worker needs its own mutable `Matcher`
  (compiled from the same `Options` once per worker; or reuse
  `par_init_worker_state`/`SearchState` scratch pattern) because `Matcher`
  holds per-literal cursors and regex VM state. For `lit_fast` single
  literal, the matcher can be made stateless for scanning (pass pattern
  pointers only), avoiding per-worker regex compilation overhead; budget the
  setup cost and only split when `sz / n` is much larger than setup.
- **Ordered results**: each worker writes results to its own array/vector
  (matched line start/end offsets, line numbers, span/count metadata, or
  direct buffered output bytes for the plain emitter). A single ordered merge
  walks chunks 0..n-1:
  - Plain output: workers produce matched line ranges in file order; emitter
    walks chunks in order and calls the existing `w_plain_line`/bulk writer.
    No interleaving of writer state; `st.any_group_printed`, `count_bytes`,
    line numbers computed from a prefix newline count (see below).
  - Counts/files/quiet: sum matched-line/match counts in chunk order; for
    `-l`/`-L`/`-q`, stop at the first chunk containing a match, preserving
    "first match" output and exit code; workers for later chunks may be
    cancelled/joined without affecting determinism.
  - Invert/context: derive per-chunk matched-line records, then merge ranges
    and emit contiguous output in file order using the existing complement /
    window logic; context windows crossing chunk boundaries must be expanded
    from the ordered matched records, not per chunk.
- **Line numbers**: compute `newlines_before[chunk]` by having each worker
  count newlines in its chunk (using `mem_count_byte`, already AVX2) or by a
  single ordered prefix pass; block-striped parallel count gives each worker
  a local count, then prefix-sum yields the exact line number of every matched
  line. Only pay counting when `-n`/vimgrep/column/stats requires it (plain
  `fixed_big` has `need_ln=false`).
- **Lazy binary detection**: lazily probing the first 64 KiB stays in the
  main thread as today. For late NULs, the sequential path records the first
  NUL in file order and stops emitting after that line; in the parallel path,
  workers report any NUL found on a scanned matched line (plus scan for NUL
  only on lines when `lazy_bin` is set), the merge takes the minimum NUL
  offset, and the emitter truncates output exactly as the sequential path
  does (emit prior matches, then the binary message). Do not run the
  parallel scanner for `lazy_bin` cases where binary ordering is hard until
  this merge rule is implemented and differential-tested; start with the
  no-NUL fast path and fall back to sequential if any worker sees a NUL.
- **Stop/error semantics**: all I/O errors, SIGPIPE/broken pipe, `--stats`
  byte counts, exit codes, and ordered diagnostics must match; a worker
  cannot call `write` on stdout (only the ordered emitter does). Worker
  failures fall back to sequential search of the file if possible (then the
  result remains correct, only slower).
- **Thread lifecycle**: `pthread_create`/`join` per file costs ~50-100 µs;
  for a 35 MiB file that is negligible. Avoid a global persistent thread
  pool in this phase (the existing file-level pool already exists; reuse
  its helpers where clean, otherwise a small `pthread` fan-out for one file).

Expected result: with `MAP_POPULATE` (Phase 1) + 4-way scan, the probe shows
~2.3-2.4 ms scan+fault time plus ~1.5 ms startup/overhead => `fixed_big`
~3.5-4.5 ms vs rg ~10 ms (~0.35-0.45x, i.e. ~2.2-3x faster than rg).
Other `*_big` workloads that enter the eligible direct paths should improve
similarly; tree workloads (small files) must stay single-threaded and
identical.

### Phase 3 — SIMD literal scan and per-chunk batch matching

- Add `mem_find_literal_simd` / a batch occurrence scanner in
  `src/io/buffer.idk`:
  - Pick a rare byte of the needle (sample the file or use the first byte;
    for `needle_token`, `k`/`n`-style rare-byte selection) and scan with
    AVX2/SSE2 `vpcmpeqb` + `vpmovmskb` (same inline-asm style as
    `mem_count_byte`, `mem_scan_sentinel_nl`), verifying full literal at
    candidate positions; fall back to `memmem` for needles <= 2 bytes or when
    AVX2/SSE2 unavailable.
  - Batch occurrence collection inside a chunk: return a list of match
    offsets in one pass instead of 7,421 separate `mat_next`/`memmem` calls;
    keep leftmost-first/non-overlapping semantics consistent with `mat_next`
    (identical tie-breaking for multi-literal sets, overlap handling for
    `-F -e a -e ab` etc.).
  - Consider a Teddy-style 2-byte/nibble SIMD prefilter for multi-literal
    fast sets (`fixed_sel_big`) but only if it does not regress the
    one-pass AC path; measure both.
- Use the existing fused `mem_scan_sentinel_nl` idea for plain context/line
  counting where beneficial; avoid duplicate passes over the buffer.
- Keep the generic engine selection (`mat_prefer_ac`, dense-root memmem set,
  `mat_cand_find`) unchanged for patterns outside the fast literal path.
- Expected: scan cost ~2-3.5 ms single-thread -> ~1-1.5 ms single-thread or
  ~0.8-1.2 ms parallel; benefits `literal_big`, `fixed_big`, `fixed_sel_big`,
  `regex_mid_big`/`regex_big` candidate scans, `context_big`; no regression
  on tree/ignore/compressed.

### Phase 4 — Tail latency: output and startup (optional after target)

- Profile `--version`/empty-file startup (~1.0-1.7 ms). Defer expensive
  option/regex matcher setup until after the trivial `--version`/`--help`
  exits (already partly done per step 16) and lazily compile only the engine
  actually selected; avoid allocating per-literal cursor arrays for the
  single-literal scan.
- Plain output: the parallel chunk emitter can reserve the writer buffer
  once per chunk and copy matched line ranges in bulk instead of 7,421
  `w_plain_line` calls (only matters once scan drops to ~1 ms; output ~0.4 ms
  currently). Do not change generic `emit_record`/color paths.
- Revisit `--no-mmap` with the single-read buffer sizing fix if not done in
  Phase 1.

## Risks and non-regression rules

- **Output order**: all existing parallel output is deterministic in
  argument/walker order; intra-file chunking must preserve exact byte order.
  Never let workers write to stdout; only the ordered merge emits.
- **Matcher mutability**: `Matcher` contains per-literal cursors (`lit_next`,
  `lit_hay`, `lit_last_start`) and regex VM scratch; never share one
  `Matcher` across chunk workers. Make the literal scan path stateless with
  pattern pointers, or allocate one `Matcher`/scratch per worker.
- **Line/byte semantics**: matches cannot cross `\n` in line mode, but chunks
  must still handle needles straddling a chunk boundary via overlap, CRLF,
  `--null-data`, unterminated final lines, and files shorter than the chunk
  threshold (fall back to sequential). Match count/stats/bytes-searched must
  be exact.
- **Binary/lazy-NUL**: preserve the doc/22 rule (64 KiB probe, first NUL
  stops emission and prints binary message); parallel path must take the
  minimum NUL offset across chunks or fall back to sequential.
- **Tree/other benchmarks**: gate intra-file splitting on file size (≥2 MiB)
  and single large file; small-file workloads (`*_tree`, `ignore_tree`,
  `compressed_tree`) must take exactly the current path with no extra thread
  creation, no `MAP_POPULATE` on <1 MiB, and no changed output.
- **Regression gate**: every phase must pass `bash scripts/bench.sh --reps 5
  --gate` with all 16 ratios ≤ current documented values (no workload worse
  than noise) and the full differential suite (current 1244/1244 after
  doc/23 plus new `doc24_*` cases), unit tests, and `parallel_diff`.

## Tests to add

- Manifest `doc24_*` cases: `-F` single/multi literal on large-ish fixtures
  with matches crossing chunk boundaries (construct a fixture where the
  literal starts at `chunk_end - k` for each `k < len`), first line/last line
  matches, unterminated final line, `-n` line numbers across chunk boundary,
  `-c`/`--count-matches`, `-l`/`-L`/`-q` early exit, `-v`, `-C1`/`-A1`/`-B1`
  windows crossing boundaries, `-m`, `--stats`, `--passthru`, binary NUL at
  chunk boundary/late NUL, CRLF/null-data fallback, `-F -e` overlapping
  literals, `-j1` vs default identical output.
- `tests/integration/parallel_diff.py`: large generated file (> threshold)
  searched with default threads vs `-j1` vs `rg -j1`, byte-identical output
  and exit codes across the modes above; also verify multi-file + intra-file
  budget does not oversubscribe or reorder.
- Unit tests for new buffer primitives (`mem_find_literal_simd`, batch
  occurrence scan, chunk-boundary merging) over all offsets/block sizes, as
  done for `mem_count_byte`.

## Acceptance

- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass,
  `fixed_big` at **≤0.5x rg** (target ~0.3-0.4x, i.e. ~2.5-3x faster than
  rg; absolute ~3-4 ms on this host), no other workload regressed beyond
  noise, geometric mean ratio improved from 0.87-0.90x to ≤0.75x.
- Targeted `fixed_microbench.sh`: `-F`, `-F -c`, `-F -l`, `-F -q`,
  `-F -n`, `-F -C1 -n` all ≤ rg; output `cmp`-identical to `rg -j1` for all
  of them.
- `bash scripts/test.sh` passes (unit, integration, differential core +
  compressed), `python3 scripts/differential.py --suite all` passes all
  existing 1244 cases plus new `doc24_*` cases, and the same after
  `bash scripts/release.sh` against `dist/rg`.
- Update `doc/performance.md` current comparison table + "Remaining
  performance gaps" and append per-phase completion records (files changed,
  measured before/after, tests run) as done for docs 21-23. Update
  `doc/00-index.md` follow-up plan list.

## Tracking

| Phase | Status | Main change | Measured impact |
|---|---|---|---|
| 0 | implemented | `scripts/fixed_microbench.sh` (30 interleaved reps, 16 `cmp` parity cases) + baseline | baseline recorded; no behavior change |
| 1 | partial | `-l`/`-L` early exit in `sparse_collect_lit`; `MAP_POPULATE` implemented then rejected by measurement; non-mmap read sizing already present | `-l`/`-L` 9-10 -> ~1.5-1.8 ms; MAP_POPULATE regressed (see completion record) |
| 2 | implemented | Intra-file parallel chunk scan with dynamic chunk queue, per-worker matcher copy, ordered merge, worker output buffers, lazy-NUL fallback | `fixed_big` ~9 -> ~5.5-6.5 ms; `fixed_sel_big` ~20 -> ~8 ms |
| 3 | implemented | Rare-byte selection + AVX2 batch occurrence scan + fused line probe + inline word verification; skip duplicate `-F` validation compile | single-literal scans memory-bandwidth bound; `fixed_big` ~0.55-0.62x rg |
| 4 | partial | Worker-side plain output buffers (bulk `w_bytes` per chunk); startup `-F` validation compile removal | tail latency trimmed ~0.1-0.3 ms; `--version`/regex matcher deferral not needed for target |

## Completion records

### Phase 0 — baseline probe and byte-parity harness

- Added `scripts/fixed_microbench.sh`: 16 `cmp`/exit-code parity checks against
  `rg -j1` (`-F`, `-F -n`, `-F -c`, `-F -l`, `-F --files-without-match`,
  `-F -o`, `-F -v`, `-F -C1`, `-F -C1 -n`, `-F --count-matches`,
  `-F --passthru`, `-F -q`, `-F -j1 -n`, `-F -e -e`, `-F -m 5`, `-F --stats`
  with timing lines stripped) and interleaved warm-cache timing for 13
  workloads (`--reps N`, medians and minima in ms). Only the documented target
  set (`fixed`, `-c`, `-l`, `-L`, `-q`, no-match, `-j1`, `-n`, `-C1 -n`,
  `--count-matches`) gates `ours <= rg`; `-o`/`-v`/`--passthru` are reported
  as informational. All parity checks were green before any change.
- Baseline 15-rep medians: `fixed` rg 9.84 / ours 8.93 (0.91x), `-c`
  9.43/8.53 (0.90x), `-l` 3.34/9.28 (2.78x), `-q` 3.40/1.37 (0.40x),
  no-match 8.44/7.12 (0.84x), `-j1` 9.59/8.94 (0.93x), `-n` 11.02/10.09
  (0.92x), `-C1 -n` 14.70/11.67 (0.79x). Modes left untouched (JSON,
  replacement, color, multiline, compressed, stdin, explicit encoding) are
  covered by the full differential suites.

### Phase 1 — early exit and page-fault policy

- `src/search/search.idk` `sparse_collect_lit`: early break at the first
  matched line for `-q` and `-l`/`-L` when `--stats`/`--json` do not need
  full counts (mirrors `sparse_early_req` presence semantics). `-l` and
  `-L` dropped from ~9-10 ms to ~1.5-1.8 ms; `--stats -l/-L`, `-c` and
  `--count-matches` keep full scans/counts.
- `MAP_POPULATE` was implemented in `try_mmap_file` with eligibility gating
  (mode normal/count, not quiet, no `-m`, no stop-on-nonmatch, not the
  multi-file worker pool, size >= 1 MiB) and a plain-mmap fallback. On this
  host it measured as a regression and was removed: a standalone C probe
  (35 MiB, `memmem`, warm cache) gave lazy mapping 5.67 ms vs `MAP_POPULATE`
  7.05 ms, and interleaved 25-run binary medians gave `fixed` 8.89 ms
  without populate vs 10.09 ms with it (`-c` 9.46 vs 12.18). The kernel
  already maps read-only file pages with 64 KiB fault-around (~700 minor
  faults for 35 MiB), so eager page-table population only adds syscall
  latency. A 2 MiB-aligned mapping with `MADV_HUGEPAGE` was also tested and
  reverted: `thp_file_alloc` stayed 0 for the ext4 fixture and timings were
  unchanged.
- `read_file_all_into` already pre-sizes regular files with `lseek` and
  reads directly into the destination; `--no-mmap` remains ~68 ms because
  of the 35 MiB copy and anonymous page faults, and was left out of scope
  (auto mmap is used for this file size).

### Phase 2 — intra-file parallel literal scan

- `src/search/search.idk`: new `intra_scan_eligible`, `intra_scan_file`,
  `intra_run_chunks`, `intra_scan_one`, `intra_take_match`,
  `intra_emit_recs`, `intra_out_line`/`intra_out_grow`/`intra_rec_push`.
  Eligibility: mapped regular file >= 2 MiB, single-file sequential state
  (not the multi-file worker pool), literal fast path, both plain-output and
  count direct paths, no CRLF/null-data, no literals containing `\n`,
  `threads > 1` (default `min(get_nprocs, 8)`, capped 16). Files are split
  into line-aligned chunks (`4 * threads`, capped 16) claimed from a shared
  mutex-protected counter so hyperthread/asymmetric scheduling balances. Each
  worker shallow-copies the compiled matcher with its own `lit_next` cursor
  array (immutable pattern/AC tables only; the regex program is never
  entered), counts newlines locally for `-n`, checks matched lines for a
  lazily-probed NUL and reports it as a fallback request, and for no-`-n`
  plain output builds its own output buffer. The main thread is also a
  worker; after joining, chunks are merged in file order, line numbers are
  offset by per-chunk newline prefix sums, `w_bytes` streams each chunk
  buffer, and any worker failure/NUL-fallback discards results and reruns
  the sequential scanner without having emitted anything. `-l`/`-L`/`-q`
  and `-v`/context keep their existing paths.
- Measured after Phase 2 (before Phase 3): `fixed` ~5.7 ms vs rg ~10.1 ms,
  `-c` ~4.9 vs ~9.2, `-l` ~1.5 vs ~3.5, no-match ~4.5 vs ~9,
  `fixed_sel_big` ~8.5 vs ~21; `-j1` unchanged at ~9.9 vs ~11.

### Phase 3 — SIMD literal scan and batch occurrence collection

- `src/io/buffer.idk`: `mem_scan_byte_batch` (`BatchScan` + AVX2
  compare/movemask loop with a memchr fallback) collects target-byte offsets
  in `[start, end)` into a bounded int array and resumes from the last hit
  on a full result. Unit coverage added in `tests/unit/buffer_reader_test.idk`
  (block edges, tail bytes, offset matrix, small capacities/resume).
- `src/search/search.idk`: `Matcher` gains `rare_ready`/`lit_rare_off`/
  `lit_rare_ch`; `mat_prepare_rare` samples the first 64 KiB and picks the
  least frequent byte (among distinct literal bytes, first 16 positions) if
  its density is <= 1/16; `mat_find_lit_simd`/`mat_lit_next_occ` use
  `mem_scan_sentinel_only` plus `mem_eq_n` verification for eligible literals
  in `mat_lit_find`; the single-literal intra worker path instead batch-scans
  rare-byte hits (256 at a time to keep candidate data cache-resident),
  verifies with inline masked 64-bit word compares, and resolves line
  boundaries/NUL with one fused `intra_line_probe` AVX2 helper. `src/main.idk`
  skips the duplicate regex compile in `validate_patterns` for `-F` (only
  newline/CR restrictions apply to fixed strings).
- 30-rep interleaved `fixed_microbench.sh` on the final tree (loaded host):
  `fixed` rg 10.32 / ours 6.52 (0.63x; min 9.57/5.62), `-c` 10.37/5.74
  (0.55x), `-l` 3.54/1.53 (0.43x), `-L` 10.81/1.78 (0.16x), `-q` 4.18/1.77
  (0.42x), no-match 11.75/5.91 (0.50x), `-j1` 10.76/8.88 (0.82x), `-n`
  12.52/8.14 (0.65x), `-C1 -n` 15.84/10.80 (0.68x), `--count-matches`
  10.97/6.72 (0.61x), `fixed_sel_big` ~8.1 vs ~21.2 (0.38x). Cleaner 25-run
  interleaved probes earlier put `fixed` at 5.5-6.0 ms vs rg 9.6-10.5
  (0.55-0.61x; min ratios near 0.50). All parity checks pass.
- `bash scripts/bench.sh --reps 7 --gate`: all 16 gates pass; the recorded
  run in `doc/performance.md` ("Current comparison") shows `fixed_big`
  rg 13 / ours 8 ms = 0.61x, `fixed_sel_big` 29/12 = 0.42x, `nomatch_big`
  15/9 = 0.59x, `literal_big` 11/10 = 0.92x, geometric mean 0.75x. Another
  run recorded geomean 0.76x with `fixed_big` 0.55x; host load drifts the
  ms columns substantially.
- Tests: `tests/integration/parallel_diff.py` adds 153 checks over >2 MiB
  generated files (plain/`-n`/`-c`/`--count-matches`/`-l`/`-L`/`-q`/no-match,
  `-j1`/`-j2`/`-j3`/`-j4`, `-v`, `-C1 -n`, `-m`, `-o`, `--passthru`,
  multi-`-e`, overlapping `-e`, late-NUL fallback, NUL on non-matched line,
  `-a` text binary, CRLF, `--null-data`, `--no-mmap`, `--mmap`, and the
  multi-file pool with a large + small file); 56 `doc24_*` manifest cases
  cover early-exit/conflict semantics, overlapping literals and large
  generated fixtures for the intra path. Verification: `bash scripts/test.sh`
  passes (parallel_diff 471/471, differential core 1245/1245, compressed
  40/40); `python3 scripts/differential.py --suite all` passes 1300/1300
  (core 1245, compressed 40, slow 8, perf 7); `bash scripts/release.sh`
  produces a reproducible binary and the same 1300/1300 against `dist/rg`.

### Remaining gaps after doc/24

- The `fixed_big <= 0.5x` acceptance target is not reliably reached on this
  host: the single-pass scan is memory-bandwidth bound (~19 GB/s, ~1.8-2.5 ms
  for 35 MiB), plus ~0.9-1.2 ms kernel mapping teardown, ~0.95 ms process
  exec/load and ~0.5 ms match/output work give a ~5-6 ms floor versus rg
  ~10 ms. `MAP_POPULATE` and file THP do not help on this kernel. A
  read-then-scan-from-cache streaming path or avoiding the 35 MiB mapping
  teardown are the remaining levers if the target must be met.
- `-j1` remains on the sequential matcher path (~0.8x rg). `-n` still emits
  records and formats line numbers in the merge (worker output buffers are
  only used without `-n`). Invert and plain-context searches stay sequential;
  `--passthru` is still ~1.7x and was out of scope.
- `MAP_POPULATE` may still be worth revisiting on kernels without read-only
  file fault-around; the policy decision is documented here rather than in
  code.
