# Follow-up Plan — Stack/Heap Allocation Improvements and 8x Allocation Fix

This document is a follow-up to step 14 (`14-performance-and-parallelism.md`)
and the follow-up performance plan (`17-performance-improvements.md`). It
targets heap/stack placement in performance-sensitive code, allocator churn on
many-small-file workloads, and the pervasive `sizeof(T)` over-allocation bug.

It is not a feature-parity step. Observable CLI behavior, exit codes, output
bytes and documented intentional differences must remain identical. The goals
are lower wall time on per-file bookkeeping, lower allocator/page-fault churn,
and correct allocation sizing.

## Measured starting point

Allocator counts were collected with an `LD_PRELOAD` malloc/free counter on the
existing `dist/rg`; timings are warm-cache medians on this machine. The
"MALLOC tuned" column sets `MALLOC_TRIM_THRESHOLD_=134217728`,
`MALLOC_MMAP_THRESHOLD_=134217728` and `MALLOC_TOP_PAD_=1048576` to estimate an
upper bound for avoiding glibc heap trimming and mmap churn.

| Workload | libc alloc/free pairs | base | MALLOC tuned | delta |
|---|---:|---:|---:|---:|
| `-j1 needle_token tree` (240 files) | 1,246 | 14.09 ms | 11.25 ms | -20.2% |
| `-j1 -C1 -n needle_token tree` | 1,990 | 18.37 ms | 15.01 ms | -18.3% |
| `-j1 --json needle_token tree` | 2,207 | 32.18 ms | 24.43 ms | -24.1% |
| `-j1 -r FOO needle_token tree` | 4,005 | 29.32 ms | 22.83 ms | -22.1% |
| `-j1 -v needle_token tree` | 3,410 | 42.46 ms | 41.78 ms | -1.6% |
| `needle_token tree` (parallel default) | 1,545 | 8.51 ms | 8.16 ms | -4.1% |
| `-j1 needle_token bigfile.txt` | 54 | — | — | <0.5% |
| `-j1 -C1 -n needle_token bigfile.txt` | 85 | — | — | <0.5% |
| `-j1 -v needle_token bigfile.txt` | 90 | — | — | <0.5% |
| `-j1 --json needle_token bigfile.txt` | 62 | — | — | <0.5% |
| `-j1 -r FOO needle_token bigfile.txt` | 7,481 (7,421 lines) | 97.57 ms | 97.07 ms | ~0% |
| `-j1 --color=always -r FOO needle_token bigfile.txt` | 7,481 libc + per-line fmalloc | 97.83 ms | — | <0.5% |

Additional observations:

- `strace -c -f -j1 needle_token tree`: 483 `brk` calls, 22 `mmap`, 13
  `munmap`, 494 minor page faults. Parallel tree: 5 `brk`, 36 `mmap`, 24
  `munmap` — per-thread glibc arenas retain memory, so parallel gains from
  removing libc churn are smaller.
- Per-line replacement allocation cost is real but small in wall time
  (`bb_init` per replaced line in `build_line_replaced`, `bb_init` per excerpt
  in `emit_excerpt_replaced`). It also adds one `fmalloc`/ffree per colored
  line via `ril_push_merge`; `fmalloc` uses a global spin lock and hash table,
  so the cost is mostly a parallel-contention risk, not single-thread time.

### Related bug: `sizeof(T)` is bits, not bytes

This compiler's `sizeof(T)` returns the bit width. Several dynamic allocations
missing `/ 8` over-allocate by exactly 8x:

- `src/search/search.idk:564` — `LineRec` array (`newcap * sizeof(LineRec)`)
- `src/search/search.idk:613` — `Span` array in `ls_add_span`
- `src/search/search.idk:653` — `Span` array in `sl_push`
- `src/search/search.idk:3539`, `:4134` — JSON `line_chunk`
- `src/walk/walker.idk:444` — `Result` array
- `src/walk/walker.idk:884`, `:930`, `:959` — `PathEntry` arrays
- `src/walk/ignore.idk:242`, `:274` — `RuleSet` / `Rule` arrays

Evidence from the malloc counter on `-r FOO needle_token bigfile.txt`: the
`LineStore` grows to a 524,288-entry cap and requests
`524,288 * 448 = 234,881,024` bytes, i.e. 8x the 56-byte `LineRec`; the `-v`
path allocates ~713 MiB total (the rest is dominated by the Writer output
buffer). The touched RSS is lower because untouched pages are not faulted, but
the oversized requests cross glibc's mmap/trim thresholds and cause extra
`mmap`/`munmap`/`brk` churn.

Important detail: the byte size of a bit-packed struct is
`ceil(sizeof(T) / 8)`, not `sizeof(T) / 8`. Some structs have a bit width that
is not a multiple of 8 (`PathEntry` = 66 bits = 9 bytes, `Result` = 225 bits =
29 bytes, `Rule` = 67 bits = 9 bytes, `Chunk` = 130 bits = 17 bytes), so plain
integer division under-allocates the array and corrupts adjacent memory. Use
the ceiling form `((sizeof(T) + 7) / 8)` for dynamic allocation sizes.

Line numbers in this plan are from the pre-change tree (`81749f5`); re-check
them before editing.

## Global constraints for every phase

- Preserve all CLI behavior, output ordering, binary/encoding policy, error
  text and documented intentional differences.
- Keep allocator families consistent: libc `malloc`/`free` for `ByteBuf` /
  `Writer` / `LineStore` / `SpanList`, stdlib `fmalloc`/`ffree` where already
  used; never free one family's pointer with the other. Stack/inline storage is
  a third category and must carry an explicit ownership flag.
- Run after every phase:
  - `bash scripts/test.sh` (unit, integration, release test, parallel diff,
    manifest core/compressed suites);
  - `python3 scripts/differential.py --suite all`;
  - `bash scripts/bench.sh --reps 3 --gate`.
- Add focused tests for every new boundary (inline-to-heap spill, borrowed
  buffer mutation/encoding, parallel equality, `--no-mmap`, BOM, small/large
  files, context/invert/JSON/replacement).
- Record before/after measurements in `doc/performance.md` and append a
  completion record to this file.
- Prefer one phase per commit; each commit must compile and pass tests.

## Phase 1 — Fix `sizeof(T)` over-allocation (prerequisite)

### Changes

1. Audit every dynamic allocation in `src/**/*.idk` that multiplies by
   `sizeof(T)`. Convert bare `sizeof(T)` sites and existing `sizeof(T) / 8`
   sites to the ceiling form `((sizeof(T) + 7) / 8)` so both the 8x
   over-allocation and bit-packed-struct under-allocation are fixed.
2. Keep allocation expressions overflow-safe and consistent with existing
   style; verify no allocation relied on the larger size (all indexing already
   uses the compiler's byte stride, so behavior is unchanged).
3. Add a small note/comment near hot arrays or a lint-style test script check
   if practical: fail if a dynamic allocation uses bare `* sizeof(` without
   rounding to bytes except known byte-sized cases.

Files likely touched:
- `src/search/search.idk`
- `src/walk/walker.idk`
- `src/walk/ignore.idk`
- possibly `scripts/` or a new unit check for the allocation audit.

Risks:
- Missing a `sizeof` use that genuinely expects bits (none should for byte
  allocation; verify each hit).
- Integer overflow in `(sizeof(T) / 8) * count` for huge capacities; keep
  existing bounds checks and add a guard where missing.

Acceptance:
- `rg` allocation counter on `-r bigfile` shows the `LineStore` requests
  ~29 MiB at the 524,288 cap (not 234 MiB); `-v bigfile` total requested bytes
  drop roughly 8x.
- `bash scripts/test.sh`; `python3 scripts/differential.py --suite all`;
  `bash scripts/bench.sh --reps 3 --gate` pass with no output regressions.
- `doc/performance.md` gets the before/after virtual-allocation and timing
  note.

#### Phase 1 completion record (done)

Status: implemented.

What changed:
- Converted every dynamic allocation expression that used `sizeof` in
  `src/pattern/regex.idk`, `src/search/search.idk`, `src/walk/walker.idk` and
  `src/walk/ignore.idk` to the ceiling form `((sizeof(T) + 7) / 8)`.
- Fixed the 8x over-allocations listed above and also the pre-existing
  `sizeof(T) / 8` sites (some of which would under-allocate bit-packed structs
  such as `PathEntry`, `Result`, `Rule`, `Chunk` and `ParResult`).
- Verified no bare `sizeof` allocation or non-ceiling `/ 8` allocation remains
  in `src/**/*.idk`.

Measured allocation counter results (`LD_PRELOAD` malloc counter, same host):

| Workload | before total | after total | before max | after max |
|---|---:|---:|---:|---:|
| `-j1 -r FOO needle_token bigfile.txt` | 451.50 MiB | 57.77 MiB | 234,881,024 | 29,360,128 |
| `-j1 -v needle_token bigfile.txt` | 712.99 MiB | 201.15 MiB | 234,881,024 | 67,108,864 |

The `-r` `LineStore` now requests 29,360,128 bytes at the 524,288-entry cap
(56 bytes/entry, matching `sizeof(LineRec) = 448` bits). `-v` still totals
~201 MiB because its ~35 MiB output drives the `Writer` buffer to grow to
64 MiB; the LineStore/Span arrays themselves are now correctly sized. Tree
workloads (`-j1 needle_token tree`) dropped from 45.67 MiB to 41.15 MiB
requested (file-read buffers dominate).

Verification:
- `bash scripts/test.sh` passed: all unit tests, integration suites,
  `test_release.py`, `parallel_diff.py` (236/236), manifest core 954/954 and
  compressed 40/40.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed
  (core=954, compressed=40, perf=7, slow=8).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass gates
  (`literal_tree` 0.86x, `fixed_multi_tree` 0.92x, `compressed_tree` 0.83x,
  `invert_big` 4.37x; no behavior regressions).
- Initial implementation used plain `/ 8` and segfaulted on directory walks
  because `PathEntry`/`Result` bit widths are not multiples of 8; corrected to
  `((sizeof(T) + 7) / 8)` before the passing runs above.

Known gaps: Phase 1 does not add the lint-style audit test; the grep above was
run manually. Phases 2-5 remain planned.

## Phase 2 — Stack/SBO or per-worker reuse for LineStore, SpanList, small file buffers and `comp_err` (highest leverage)

### Design

Per-file heap churn is dominated by four allocations:

1. `LineStore.lines` / `LineStore.spans` growth (`search.idk:555-668`) per file
   in `process_file` (`:4962`) and temporary `LineStore tmp` for invert/context.
2. `sl_push` `Span` growth in `scan_multiline` (`:653`).
3. Exact-size file buffer from `read_file_all` -> `bb_reserve_exact`
   (`search.idk:2077`, `buffer.idk:120`) for non-mmap small files.
4. `comp_err` is `bb_init(@comp_err, 256)` at `search.idk:4882` and freed at
   `:4926` for every regular file even without `-z/--pre`.

Implement small-buffer optimization (SBO) with a heap-spill fallback, and/or
per-worker buffer reuse:

- `LineStore`:
  - Add inline storage to `LineStore` (or a stack-local wrapper in
    `process_file`): e.g. `LineRec[128]` (~7 KiB) and `Span[64]` (~1 KiB), plus
    an explicit `bool lines_heap`, `bool spans_heap` (or one `heap` flag per
    array). `ls_init` points `lines`/`spans` at the inline arrays with
    `cap`/`scap` equal to inline capacity; on growth allocate host storage,
    copy current entries, and set the flag; `ls_free` frees only heap-backed
    arrays.
  - Alternatively/additionally, keep a persistent `LineStore` scratch in
    `SearchState` per worker and reset `n = nspans = 0` between files; free once
    at worker teardown. Do not leave stale `LineRec.text` pointers across
    files; records are rebuilt per file.
  - Same pattern for `SpanList` used in `scan_multiline`.
- Small file input:
  - In `process_file`, declare a stack `byte[16384]` or `byte[32768]`
    `small_buf` (budget <=32 KiB per frame; `process_file` is non-recursive).
  - Extend `ByteBuf` with a `borrowed` flag (or reuse/extend the existing
    `map_ptr` ownership concept). `bb_init_borrowed(ByteBuf*, byte*, int cap)`
    sets `buf` to the stack buffer and `borrowed = true`.
  - In `read_file_all`, or via a new `read_file_all_into`, read files whose
    stat size <= inline capacity directly into the borrowed buffer; larger,
    non-regular, stdin, compressed/preprocessed and transcoding inputs keep the
    owned malloc path. `bb_free` must be a no-op for borrowed storage;
    `bb_reserve`/`bb_reserve_exact` must materialize an owned copy (like the
    existing mmap conversion) before any mutation; stack BOM shifting is
    allowed in place because stack bytes are mutable.
  - Do not use the borrowed stack buffer for data that escapes `process_file`
    (none should: line records borrow the buffer only within `process_file`).
- `comp_err`:
  - Initialize only when `o.search_zip | o.pre != (byte*)0`, or use a small
    inline/borrowed `ByteBuf` (256 bytes) and pass a local error view to
    `comp_apply`; avoid the malloc/free on the common no-compression path.

Files likely touched:
- `src/search/search.idk` (`ls_*`, `sl_*`, `process_file`, `read_file_all`,
  `comp_err`, composite cleanup paths)
- `src/io/buffer.idk` (`ByteBuf` borrowed flag, `bb_*` conversions/free)
- tests for borrowed buffers and SBO boundaries.

Risks:
- Stack budget and dangling pointers: keep inline buffers <=32 KiB in
  `process_file`; never store stack pointers in `SearchState`, `ParResult`,
  `Options`, or output structures that outlive the call.
- Ownership flag must be handled in every `bb_free` early-return path in
  `process_file` (errors, binary skip, `-m 0`, quiet early exit).
- `LineStore` is passed by pointer but verify no by-value copies exist before
  embedding inline arrays; keep `LineStore` size reasonable (~8-10 KiB).
- Parallel workers: if reusing scratch in `SearchState`, ensure each worker
  owns its own instance and reset does not leak old capacities into another
  thread.

Acceptance:
- `strace -c -f -j1 needle_token tree`: `brk` calls near zero and no repeated
  `munmap`/`mmap` churn; minor faults drop.
- Bench: sequential tree modes recover most of the MALLOC-tuned gap (target
  ~10-20% on default/`-C`/`--json`/`-r` sequential; parallel tree ~2-5%, not
  a regression). Big-file mmap workloads stay within noise.
- Unit/integration tests cover: files exactly at inline line/span and file
  buffer boundaries (N-1, N, N+1), borrowed BOM strip, borrowed `bb_reserve`
  conversion, UTF-16 transcoding from small read path, `-z`/`--pre`, stdin,
  `--no-mmap`, and all error early-return paths (no invalid free).
- `bash scripts/test.sh`; `python3 scripts/differential.py --suite all`;
  `bash scripts/bench.sh --reps 3 --gate`.

#### Phase 2 completion record (done)

Status: implemented.

What changed:
- `src/io/buffer.idk`: `ByteBuf` gained a `borrowed` flag and
  `bb_init_borrowed`; `bb_free` is a no-op for borrowed storage and
  `bb_reserve`/`bb_reserve_exact` materialize an owned copy only when the
  borrowed buffer must grow. Added `bb_reset_reuse` to keep an owned heap
  allocation across files while releasing borrowed views and mmap mappings.
- `src/search/search.idk`:
  - `LineStore` and `SpanList` now carry inline arrays (`LineRec[64]`,
    `Span[64]`) with `*_heap` ownership flags, growing to malloc'd storage
    only past the inline capacity. `ls_init`/`ls_free`/`sl_init`/`sl_free`
    and growth paths honour the flags; `ls_reset` keeps grown arrays between
    files.
  - Per-worker `SearchState` owns `ls_scratch`, `tmp_scratch` and `read_buf`.
    `process_file` reuses these across files (reset rather than free), so
    only the largest file per worker pays line-store/read-buffer growth.
  - `read_file_all_into` reads regular files <=16 KiB into a stack
    `byte[16384]` scratch buffer via `bb_init_borrowed`; larger files reuse
    the worker's owned buffer or grow it with `bb_reserve_exact`.
  - `comp_err` is initialized/freed only when `--pre` or `-z` is active.
- Tests: `tests/unit/buffer_reader_test.idk` covers borrowed append, in-place
  reservation, `bb_free` no-op, and heap spill through both reserve paths;
  `tests/integration/test_search.sh` adds `--no-mmap` differential cases at
  the 16 KiB file-buffer boundary, 63/64/65-line inline LineStore boundary,
  borrowed UTF-8/UTF-16 BOM stripping and a missing trailing newline.

Measured (`strace -c -f -j1 needle_token tree`):
- `brk` calls 483 -> 7; `mmap` 17 -> 16; `munmap` 8 -> 7; minor page faults
  479 -> 225. The 35 KiB / 400-line bench tree exceeds the inline capacities,
  so the worker scratch reuse is what removes the per-file churn there;
  smaller files take the borrowed stack path.
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass gates
  (`literal_tree` 1.04x, `regex_tree` 0.95x, `ignore_tree` 0.51x,
  `fixed_multi_tree` 0.74x, `compressed_tree` 1.02x).

Verification:
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `parallel_diff.py` 236/236 and manifest core 954/954, compressed 40/40.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed
  (core=954, compressed=40, perf=7, slow=8).
- `bash scripts/bench.sh --reps 3 --gate`: passed.

Known gaps: the Phase 3-5 items remain planned; small-buffer inline arrays
stay bounded (LineStore ~4.6 KiB, `small_buf` 16 KiB) to keep `process_file`
frames small.

## Phase 3 — Stack/SBO scratch for context/invert grouping, JSON/multiline containers and replacement output

### Changes

1. Context/invert group arrays:
   - `emit_store_output` allocates `Group* groups = fmalloc(16 * ...)` per file
     when `before/after > 0` (`search.idk:3206`, growth at `:3233`).
   - `sparse_invert_collect` allocates `Group* ranges = malloc(...)` per file
     (`:4726`, growth `:4747`).
   - Use a stack `Group[32]` (or 64) array with heap spill on overflow; free
     only if spilled. This removes one `fmalloc`/ffree (global lock) per
     context/invert file.
2. Replacement/output scratch:
   - `build_line_replaced` does `ril_init` + `bb_init(out, len + 16)` per line
     (`:2780-2781`), called from `emit_full_line_replaced` (`:2882`); vimgrep
     replacement builds `ByteBuf rout` / `RIntervalList riv` (`:3070+`);
     `emit_excerpt_replaced` does `bb_init(@ex, 16)` per excerpt (`:2903`).
   - Add per-`SearchState` scratch `ByteBuf`/`RIntervalList` pairs (or SBO
     inline `byte[256]` / `RInterval[8]`) cleared per line/excerpt and freed at
     worker teardown. `ril_push_merge` still spills to `fmalloc` when spilled;
     with SBO most color intervals fit inline, avoiding the global spin lock
     per colored line.
3. JSON and multiline containers:
   - `collect_matches` / `MList` / `ChunkList` / `RIntervalList` /
     `line_chunk` (`search.idk:3539`, `:3572`, `:3650-3652`, `:4051`,
     `:4134`, `:4232`) are per-file allocations in JSON/multiline paths.
   - Reuse per-worker scratch containers or give the list types a small inline
     initial capacity with heap spill. Keep existing free semantics when
     spilled.
4. Keep `ByteBuf`/`Writer` allocator family consistent (libc) and `MList` etc.
   family consistent (`fmalloc`) as today.

Files likely touched:
- `src/search/search.idk` (`emit_store_output`, `sparse_invert_collect`,
  `build_line_replaced`, `emit_full_line_replaced`, `emit_excerpt_replaced`,
  `emit_record`, JSON/multiline emit helpers, `SearchState`)
- `tests/` for boundaries and color/parallel equality.

Risks:
- Scratch buffers in `SearchState` must not be shared across workers; each
  `SearchState` already lives per worker.
- Ensure no pointer to scratch escapes beyond the request call (replacement
  output is copied into `st.w` before clear).
- SBO structs should not be copied by value in hot paths; check call sites use
  pointers.

Acceptance:
- Allocation counts on `tree -C1`, `tree --json`, `tree -r` and
  `bigfile -r`/`-o -r` drop to only growth spills; big-file `-r` removes ~1
  libc alloc/free per matching line and colored lines stop taking the global
  `fmalloc` lock per line.
- Wall time: `-r`/`-o -r`/`-C`/JSON within noise or modestly improved
  (target <1-2% single-thread; better parallel contention behavior with
  `--color=always` and `-r` across many files).
- Differential parity for color/no-color, `-r`, `-o`, `--vimgrep`, `--json`,
  context and parallel output (`parallel_diff.py` and manifest suites).
- `bash scripts/test.sh`; `python3 scripts/differential.py --suite all`;
  `bash scripts/bench.sh --reps 3 --gate`.

#### Phase 3 completion record (done)

Status: implemented.

What changed:
- `src/io/buffer.idk`: added `bb_prepare_reuse`, which resets a `ByteBuf`
  for reuse while keeping an owned heap allocation and only grows (via
  `bb_reserve_exact`) when the new requirement exceeds capacity. Borrowed
  views are released through the existing `bb_reset_reuse` path.
- `src/search/search.idk`:
  - `RIntervalList` gained `RInterval[8]` inline storage, `MList` gained
    `MRec[16] inline_items` + `int[64] inline_slots`, and `ChunkList` gained
    `Chunk[16] inline_items`, each with an ownership flag and heap spill.
    Added `ril_reset`/`ml_reset`/`cl_reset` to clear counts while keeping
    spilled arrays.
  - New `GroupList` (`Group[32]` inline, heap spill past 32) and
    `gl_init`/`gl_add`/`gl_free` helpers replace the per-file group arrays in
    `emit_store_output`, `emit_store_output_ml_replaced`, `json_select_lines`,
    `emit_json_file` and `sparse_context_collect`. Spilled group storage uses
    `fmalloc`/`ffree` uniformly (the old `sparse_context_collect` path used
    libc `malloc`/`free`); the common inline path performs no allocation.
  - Per-worker `SearchState` now owns `repl_buf`, `repl_iv`, `ex_buf`,
    `ml_scratch`, `cl_scratch`, `line_chunk_scratch`/`line_chunk_cap`,
    initialized and freed once per worker by `init_state_scratch`/
    `free_state_scratch` (not in per-file `init_state`). `st_line_chunk`
    grows the line->chunk map scratch only when a file has more lines than
    before.
  - `build_line_replaced` and `build_chunk_replaced` reset/reuse their output
    buffer and interval list (`bb_prepare_reuse`, `ril_reset`);
    `emit_full_line_replaced`, vimgrep replacement, `emit_excerpt_replaced`,
    `emit_ml_chunk_replaced`, `emit_store_output_ml_replaced` and the JSON
    multiline branch use the per-worker scratch instead of per-line/per-file
    `bb_init`/`ril_init`/`ml_init`/`cl_init` + frees.
- Tests:
  - `tests/unit/buffer_reader_test.idk`: `bb_prepare_reuse` retention of
    storage, growth, and borrowed-to-owned conversion.
  - `tests/unit/replace_json_test.idk`: `check_sbo_lists` exercises
    inline-to-heap spill, reset-keeps-heap and free for `RIntervalList`,
    `MList` (items and slots), `ChunkList` and `GroupList` (including group
    merging).
  - `tests/integration/test_search.sh`: generated `--no-mmap` differential
    cases for >8 replacement highlights per line (color, `-o -r`,
    `--vimgrep -r`), >32 context groups (plain and regex path), and
    multiline files with >16 matches/chunks (plain, `-U -r`, `-U -C1`,
    `-U -o -r`, `-U --vimgrep -r`).
  - `tests/integration/json_diff.py`: six JSON cases over the new many-group,
    many-multiline-match and many-replacement-interval fixtures.

Measured libc malloc/free pairs (`LD_PRELOAD` counter, bench fixtures, same
host; baseline = commit `cfa8d7a`, Phase 2):

| Workload | before pairs | after pairs |
|---|---:|---:|
| `-j1 -C1 -n needle_token tree` | 289 | 49 |
| `-j1 -r FOO needle_token tree` | 1,850 | 57 |
| `-j1 needle_token tree` | 48 | 48 |
| `-j1 --json needle_token tree` | 52 | 52 |
| `-j1 -r FOO needle_token bigfile.txt` | 7,477 | 60 |
| `-j1 -o -r FOO needle_token bigfile.txt` | 7,473 | 53 |
| `-j1 --color=always -r FOO needle_token bigfile.txt` | 7,477 | 60 |

Requested bytes for big files are essentially unchanged (`-r` 57.76 -> 57.27
MiB; `-v` 201.14 MiB, dominated by the `Writer` output buffer). Colored
replacement lines now build their highlight intervals inline instead of
calling `fmalloc` per line. Wall times stay within shared-host noise:
alternating medians on the fixtures were `-r tree` ~19.5 -> ~18.8 ms,
`-o -r bigfile` ~100 -> ~97 ms, `-r bigfile` ~98.5 ms on both; `-C1 tree`
~12-13 ms before and ~11.5-12 ms after over more repetitions.

Verification:
- `bash scripts/test.sh`: all unit suites, integration suites (search 367/367,
  replace 66/66, json 110/110), `test_release.py`, `parallel_diff.py`
  236/236, manifest core 954/954 and compressed 40/40.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed
  (core=954, compressed=40, perf=7, slow=8).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass gates.

Known gaps: Phases 4-5 remain planned. The `LineReader.rbuf` streaming buffer
and cross-thread `Writer`/`ParResult` buffers are still not pooled (documented
in Phase 5 non-goals).

## Phase 4 — Walker/ignore path and name arenas

### Changes

1. `walker.idk`:
   - `w_dup` (`:148`) duplicates every directory entry name in `nl_push`
     (`:356`) and every result path in `res_add` (`:458`).
   - Add a per-directory stack byte arena (e.g. `byte[8192]` or 16 KiB with
     heap fallback) in the directory read/process helper for entry names that
     live only while that directory is processed; store names as offsets or
     views into the arena instead of individual `fmalloc` calls.
   - For result paths that must survive until search (`walk_collect` /
     parallel worker pool), allocate from chunked arenas owned by `PathList`
     (one allocation per chunk) instead of per-path `fmalloc`/ffree; release
     the chunks in `pathlist_free`. Keep a sequential process-on-walk option
     only if it does not alter ordering/output behavior.
2. `ignore.idk`:
   - Audit per-directory/per-file `ig_dup_range`/store allocations; where
     rules only live for a directory's duration, use stack arena storage or
     pool per `RuleSet`; keep heap for long-lived loaded ignore files.
3. Do not embed large arenas in recursive walker frames; keep stack budget
   bounded and spill to heap for very large directories.

Files likely touched:
- `src/walk/walker.idk`
- `src/walk/ignore.idk`
- possibly `src/search/search.idk` (`PathEntry` consumers / cleanup)

Risks:
- Pointer lifetimes: directory frame ends after entries are processed; never
  retain stack-arena pointers in the final result list.
- Sorting (`res_sort`, `--sort*`) needs path strings alive until sort/flush;
  chunk arenas must stay valid through that point.
- Keep existing walk order, ignore precedence and error behavior identical.

Acceptance:
- `fmalloc`/ffree counts per walked file drop (~2 per file removed); parallel
  and sequential differential output unchanged.
- An arena-stress test with a directory containing many entries (spilling the
  stack arena) and deep trees passes.
- `bash scripts/test.sh`; `python3 scripts/differential.py --suite all`;
  `bash scripts/bench.sh --reps 3 --gate` (no tree regression; small gain or
  noise).

#### Phase 4 completion record (done)

Status: implemented.

What changed:
- New `src/walk/arena.idk` (`rgarena::Arena`): byte arena with an optional
  borrowed initial region (stack) and linked 16 KiB heap chunks for spill;
  chunk addresses never move, so returned string pointers stay valid until
  `arena_free` (which releases only heap chunks).
- `src/walk/walker.idk`:
  - `NameList` entry names now come from a per-directory arena backed by a
    4 KiB stack buffer in `process_dir` (`W_ARENA_STACK`), spilling to heap
    chunks for very large directories instead of one `fmalloc`/`ffree` per
    directory entry.
  - `PathList` embeds an arena that owns collected result path strings
    (`pathlist_str`); `walk_collect` allocates collected result paths and the
    `<stdin>` entry from it. `pathlist_free` releases the arena chunks and the
    entry array instead of freeing each path individually.
  - `Walker` has a `res_arena` for sorted `--files` results (metadata sorts use
    `res_push` without a collect target); `res_flush` no longer frees per-path
    strings and the arena is freed at the end of `run_files`.
- `src/walk/ignore.idk`: `RuleSet` embeds an arena for its `base` string and
  rule patterns (`ig_parse_line` uses `arena_dup`); pattern strings no longer
  cost one `fmalloc`/`ffree` per rule. `ig_free_set` frees the rules array and
  the arena together. The `rules` array itself stays heap-allocated.
- `src/search/search.idk`: the default-stdin `PathList` entry uses
  `rgwalk::pathlist_str` so it is owned by the path-list arena.
- Tests:
  - `tests/unit/walk_test.idk`: arena borrowed-region, >4 KiB heap spill,
    pointer stability and `arena_free` chunk release.
  - `tests/unit/ignore_parser_test.idk`: 400-rule `RuleSet` spills its pattern
    arena across chunks and preserves base/first/last patterns (test also
    initializes/frees rule sets through the new arena fields).
  - `tests/integration/test_walk.sh`: 400 long-named entries (NameList and
    PathList arena spill; `--files`, search, sorted modified, glob) and a
    60-level deep tree.
  - `tests/integration/test_ignore.sh`: 351-rule `.ignore` file spilling the
    rule arena (default and `--hidden`).

Measured `fmalloc`/`ffree` calls (`gdb` breakpoints on the stdlib allocator
symbols in a symbol-retaining relink of the tree's `main.o`; baseline is the
pre-phase commit `5f9fc5f`, same host and fixtures):

| Workload | fmalloc before | fmalloc after | ffree before | ffree after |
|---|---:|---:|---:|---:|
| `--files --no-ignore --sort path tree` | 676 | 424 | 265 | 13 |
| `-j1 needle_token tree` | 1,298 | 803 | 887 | 392 |
| `-j1 -C1 -n needle_token tree` | 1,298 | 803 | 887 | 392 |
| `-j1 --json needle_token tree` | 1,298 | 803 | 887 | 392 |
| `--files --sort path ignoretree` | 484 | 419 | 73 | 8 |
| `-j1 needle_token ignoretree` | 910 | 786 | 499 | 375 |

The 240-file tree search removes 495 pairs: one name per directory entry
(~255) and one result path per collected file (240). The ignore fixture also
drops the per-rule pattern and per-set base allocations for its loaded ignore
files.

Timings (alternating medians, 100 reps, baseline vs new): `-j1 needle_token
tree` 9.75 -> 9.68 ms (-0.7%; p10 8.91 -> 8.42 ms), parallel `needle_token
tree` 8.27 -> 8.37 ms (+1.2%, shared-host noise), `--files --no-ignore --sort
path tree` 2.35 -> 2.35 ms. No tree regression.

Verification:
- `bash scripts/test.sh`: all unit suites, integration suites (walk 108/108,
  ignore 38/38, search 367/367, replace 66/66, json 110/110),
  `test_release.py`, `parallel_diff.py` 236/236, manifest core 954/954 and
  compressed 40/40 passed.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed
  (core=954, compressed=40, perf=7, slow=8); `--binary <abs>/dist/rg
  --suite all`: 1009/1009 passed.
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass gates
  (`literal_tree` 0.98x, `fixed_multi_tree` 0.72x, `regex_tree` 0.80x,
  `ignore_tree` 0.58x, `compressed_tree` 0.83x).

Known gaps: Phase 5 (documentation/benchmarks/non-goals) remains. The
`NameList.items` and `RuleSet.rules` pointer arrays are still heap-allocated
(only the string storage moved into arenas), and `ig_begin_root`'s 384 KiB
ancestor-path buffer remains a single heap allocation per root.

## Phase 5 — Documentation, benchmarks and explicit non-goals

### Changes

1. Update `doc/performance.md` with:
   - allocation counter methodology and before/after counts;
   - sequential vs parallel tree deltas;
   - big-file deltas (expected <1%);
   - virtual-allocation reduction from the `sizeof(T)` fix;
   - note that MALLOC-tuned numbers are an upper-bound proxy, not the achieved
     code-path measurement.
2. Update `doc/00-index.md` follow-up summary to point at this plan and mark
   phases done as they land.
3. Record explicit non-goals/decisions:
   - Do not stack-allocate `ReProgram` / `ReThreadList` / `ReSpanList` /
     `DfaProg` / `AcMatcher` caches: bounded caps are megabytes (DFA states/
     transitions, Aho-Corasick dense transitions, thread lists sized by
     `ninst`) and compiled once per worker, not per file; moving them to stack
     risks overflow for negligible hot-path benefit. `ReMatch`/`work`/`best`
     are already stack-based; remove the unused stack `ReMatch rm` in
     `mat_find_at` only as a small cleanup if desired.
   - Do not stack-allocate `LineReader.rbuf` (64 KiB at `buffer.idk:358`); it
     is used by tests/streaming API, not the CLI search path; reuse/pool if
     that API is optimized later.
   - Do not stack-allocate cross-thread `ParResult`/`Writer` buffers: their
     lifetime crosses workers and the ordered flusher. Recycle `Writer`
     buffers through a free list if parallel per-file `w_reserve` allocations
     become measurable.
   - Do not convert per-expression huge structs (`SearchState`, `Matcher`) to
     add inline buffers that get copied by value; use pointer-owned scratch or
     stack-local wrappers.

#### Phase 5 completion record (done)

Status: implemented.

What changed:
- `doc/performance.md`: added an "Allocation counter methodology and doc/18
  summary" section documenting the `LD_PRELOAD` malloc/free pair counter,
  `gdb` `fmalloc`/`ffree` breakpoints, and `strace -c` / `/usr/bin/time -v`
  OS counters; noted that the MALLOC-tuned numbers are an upper-bound proxy
  rather than an achieved measurement; summarized virtual-allocation (8x
  `sizeof` fix), sequential vs parallel tree, `<1%` big-file and walker/ignore
  results; and recorded the explicit stack-allocation non-goals (regex/DFA/AC
  caches, `LineReader.rbuf`, cross-thread `ParResult`/`Writer` buffers,
  per-expression huge structs).
- `doc/00-index.md`: follow-up summary now lists Phase 5 as implemented.
- `src/search/search.idk`: removed the unused stack `ReMatch rm` local in
  `mat_find_at` (no behavior change).

Verification:
- `bash scripts/test.sh` passed.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed.
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass gates.
- Documentation changes only plus one dead-variable removal; no output or
  performance behavior changes.

## Expected impact summary

| Area | Expected gain |
|---|---|
| Sequential small-file tree (default/context/JSON/replace) | ~10-20% wall time from Phases 1+2 (MALLOC-tuned proxy observed 18-24%) |
| Parallel tree walks | ~2-5% typical; less allocator contention and fewer faults |
| Big mmap file literal/regex/context/invert/JSON | <1% (already ~50-120 allocations per run) |
| Replacement-heavy `-r` / `-o -r` | <1-2%; removes per-line allocs and colored-line `fmalloc` contention |
| Virtual memory / allocator churn | Large reduction from `sizeof(T)/8` fix (e.g. `-r bigfile` LineStore 234 MiB -> 29 MiB virtual) |
| Peak RSS | Few MB lower on many-small-file trees; small effect on mmap big files |

## Verification checklist (every phase)

- `bash scripts/test.sh`
- `python3 scripts/differential.py --suite all`
- `python3 scripts/differential.py --binary dist/rg --suite all`
- `bash scripts/bench.sh --reps 3 --gate`
- Allocation counter check on representative workloads (`tree` sequential/
  parallel, `-C`, `--json`, `-v`, `-r`, `bigfile` literal/regex/context).
- `/usr/bin/time -v` and `strace -c` on `-j1 needle_token tree` to confirm
  `brk`/`mmap`/minor-fault reduction.
- Record files changed, measurements, tests run and any known gaps below.

## Completion records

Add one subsection per phase here when implemented, with files changed, tests
run, before/after numbers and any blockers.
