# Follow-up Plan — Invert Streaming and Output Buffering

This document is a follow-up to `doc/18-stack-allocation-improvements.md` and
the performance work in `doc/17-performance-improvements.md`. It targets the
remaining `invert_big` gap against the ripgrep 14.1.0 oracle: plain `-v` output
on a large file is ~3.5-4x slower and holds ~3.6x more RSS than `rg`, while
`-v -c` on the same fixture is already about as fast and small as `rg`.

The plan is ordered by expected impact. It is a performance and allocation
plan, not a feature step: observable CLI behavior, exit codes, output bytes,
deterministic parallel output order, and documented intentional differences
must remain identical.

Line numbers below are from the current tree (`294f223`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
average line length ~86 bytes, 7,421 lines containing `needle_token`).
Typical `-v needle_token bigfile.txt` output is 392,579 lines / 34,573,539
bytes. Measurements are warm-cache medians/ranges on this host with stdout
redirected to `/dev/null` (`/usr/bin/time -v`):

| Command | wall | user | sys | peak RSS | minor faults |
|---|---:|---:|---:|---:|---:|
| `/usr/bin/rg -v needle_token bigfile.txt` | 0.03-0.06 s | 0.02-0.03 s | 0.00 s | 40.2 MiB | 844 |
| `build/main/main -v needle_token bigfile.txt` | 0.17-0.19 s | 0.07-0.09 s | 0.09-0.11 s | 146.6 MiB | 39,707 |
| `build/main/main -v -c needle_token bigfile.txt` | 0.01 s | 0.01 s | 0.00 s | 37.2 MiB | 898 |

`scripts/bench.sh` currently records `invert_big` at rg ~50-54 ms vs ours
~180-208 ms (ratio ~3.8x; documented in `doc/performance.md`). Shared-host
variance moves absolute numbers by tens of percent, so use `scripts/bench.sh`
for the official before/after table and `/usr/bin/time -v` for RSS/faults.

Key observations:

- **Matching is not the gap.** `-v -c` uses the same
  `sparse_collect_matched` + `sparse_invert_collect` complement logic and
  finishes in ~10 ms at ~37 MiB (just the mapped input). Nearly all of the extra
  wall time and ~106 MiB RSS is in the output path of
  `src/search/search.idk`.
- **Whole-file output buffering.** `process_file` renders all lines into
  `st.w`, and the sequential loop flushes only after `process_file` returns
  (`run_search`, `search.idk:5894-5905`, flush at `:5898`). With one explicit
  file, `par_worker_count` returns 1, so the sequential path is used.
  `Writer::w_reserve` (`src/output/output.idk:59-76`) doubles capacity from
  4 KiB to 64 MiB with `malloc` + `memcpy` + `free`; the 34.6 MB output causes
  a 64 MiB allocation, ~63 MB of growth copying, and all touched pages to be
  faulted in. Peak RSS includes old and new buffers alive during a growth.
- **Per-line record materialization.** `sparse_invert_collect`
  (`search.idk:4661-4706`), with `build_lines` set at `:5005` for normal
  non-quiet output, calls `ls_add_line` (`:4689`) and `ls_add_span` (`:4694`)
  for each of the 392,579 non-matching lines. `LineRec` is 56 bytes (448 bits):
  22.0 MiB live, 29,360,128 bytes at the 524,288 capacity. It also stores a
  16-byte `Span` per line (6.3 MiB live, 8,388,608 bytes at capacity) purely so
  the generic emitter can treat each line as a match, even though `-v` never
  highlights match positions. Growth in `ls_add_line` (`:616-647`) and
  `ls_add_span` (`:667-691`) is a manual field-by-field copy loop; it copies
  roughly twice the live data and keeps two generations resident while copying.
- **Generic per-line formatter.** `emit_store_output` (`:3445-3453`) ->
  `emit_record` (`:3156`) -> `emit_full_line` (`:3045`) -> `emit_prefix`
  (`:2694`) -> `w_content_line` (`:2781`) -> `w_bytes` + `out_term` (`:2655`)
  runs per line, including `maybe_heading` and vimgrep/only-matching/
  replacement/color/max-columns branches. On 392k lines this is the user-time
  difference (0.09 s vs rg's 0.02 s).
- **Extra passes.** For `-v`, `sparse_collect_matched` scans the whole buffer
  with `memmem` and records the 7,421 matched lines, `sparse_invert_collect`
  re-walks every line with `line_bounds` (`:2395-2412`, a `memchr` per line),
  and `emit_store_output` walks all records again.
- **OS-level cost.** 39,707 minor faults and ~0.10 s system time vs rg's 844
  faults and 0.00 s system time: the ~150 MB of anonymous pages (64 MiB writer
  + 29 MiB LineRecs + 8 MiB spans, plus growth transients) are the cost in both
  RSS and kernel time.

## What upstream ripgrep does differently (reference behaviour to adapt)

- Single-file search streams to stdout through an 8 KiB block-buffered writer
  when stdout is not a TTY (`crates/core/main.rs:119-123`,
  `crates/cli/src/wtr.rs:23-28`, `:54-58`); strace shows 4,244 ~8 KiB writes
  for this workload. Only the mapped input (~35 MB) is resident.
- The searcher has a dedicated invert fast path:
  `find_by_line_fast` (`crates/searcher/src/searcher/core.rs:462-506`) locates
  only matching lines via the literal matcher's candidate-line search, and
  `match_by_line_fast_invert` (`:411-460`) steps `LineStep` over the contiguous
  non-matching range between them, handing each line straight to the printer
  sink.
- The standard printer (`sink_fast` -> `write_line`,
  `crates/printer/src/standard.rs:960-970`, `:1201-1226`) writes line bytes
  directly into the small output buffer; it keeps no per-line record store and
  no whole-file output buffer. (Its parallel mode buffers per file, like ours,
  but clears/reuses the buffer and single-file search never enters it.)

Do not copy rg's nondeterministic parallel output order; this project
guarantees deterministic walker/argument order (`doc/performance.md:440-442`).
Bounds must be added without changing that guarantee.

## Global constraints for every phase

- Preserve all CLI behavior, output bytes, output ordering (including
  deterministic parallel order), binary/encoding policy, error text and
  documented intentional differences.
- Keep allocator families consistent: libc `malloc`/`free`/`realloc` for
  `ByteBuf`/`Writer`/`LineStore`/`SpanList`, stdlib `fmalloc`/`ffree` where
  already used; never free one family's pointer with the other. Inline arrays
  are owned by their struct and must never be passed to `realloc`/`free`.
- Keep the existing generic paths as fallbacks where options need full
  records/spans (JSON, replacement, context, multiline, `--passthru`, `-o`,
  `--stop-on-nonmatch`, etc.); do not weaken exact semantics for speed.
- Keep `-j1` and default single-file output identical, and parallel output
  byte-identical to `-j1` for the same file list.
- Run after every phase:
  - `bash scripts/test.sh` (unit, integration, release test, parallel diff,
    manifest core/compressed suites);
  - `python3 scripts/differential.py --suite all`;
  - `python3 scripts/differential.py --binary dist/rg --suite all` after
    `bash scripts/release.sh` when the phase changes release-visible code;
  - `bash scripts/bench.sh --reps 3 --gate`;
  - `/usr/bin/time -v` on `-v needle_token bigfile.txt` and `-v -c ...`
    (wall, user, sys, peak RSS, minor faults) recorded in the completion record.
- Record before/after measurements in `doc/performance.md` and append a
  completion record to this file. Prefer one phase per commit; each commit must
  compile and pass tests.

## Phase 1 — Stream plain invert output without a LineStore

### Design

Plain normal-mode `-v` does not need a per-line `LineRec` store: the matched
lines are already in `st.tmp_scratch` (only 7,421 records on the fixture), and
non-matching lines can be formatted and written directly as the complement is
walked. The per-line `Span` in `sparse_invert_collect` exists only so the
generic emitter can treat inverted lines as matches; plain `-v` never uses it
(no highlight; `span_is_positive` is false in invert mode).

### Changes

1. Add a direct-emit helper in `src/search/search.idk`, e.g.
   `emit_plain_invert_line(SearchState* st, byte* path, byte* text, int len,
   int lineno, int raw_len, i64 file_offset, bool had_cr)`, that:
   - runs the same heading/prefix/content/terminator logic as
     `emit_full_line` (`:3045`) for a plain line with `is_match = true`, but
     takes scalar line fields instead of a `LineStore*`/`LineRec*`;
   - covers `-n`/`--column`/`-b`/`--vimgrep`/`--trim`/`--max-columns`/
     `--max-columns-preview`/`--color` path/line styling/`--null`/
     `--null-data`/`--crlf` and `--heading` exactly as the generic path;
   - never highlights content and has no span list.
   The simplest implementation is to build a stack `LineRec` with the needed
   fields (`raw_matches = 1`, `span_cnt = 0`) and call the existing formatting
   helpers (`emit_prefix`, `w_content_line`, `out_term`) directly, avoiding
   `emit_record` and `emit_store_output`. Verify `w_content_line` never touches
   `ls` when `highlight` is false and `only_span < 0`; if it does, pass a null
   `LineStore*` only after making that branch explicit.
2. In `sparse_invert_collect` (`:4661-4706`), when plain direct output is
   eligible (normal mode, not quiet, not JSON/replacement/context/passthru/
   multiline, and not `-o`/`--vimgrep` paths that require spans unless handled),
   call the direct helper per non-matching line instead of `ls_add_line` +
   `ls_add_span`. Keep the existing `build_lines` path as the fallback for
   options that still need records/spans (`-o`, any future consumer). Do not
   add spans when emitting directly.
3. Keep count/files/quiet behavior (`build_lines == false`) unchanged.
4. Eligibility predicate: add a helper such as
   `sparse_invert_direct_eligible(SearchState* st, Options* o)` beside
   `sparse_invert_eligible` (`:4628-4640`). Start conservative: direct path
   for plain normal output without `-o`; extend to `--vimgrep`/`--column`/`-b`
   once tests cover them.
5. Preserve `-m/--max-count` stop behavior, `*cl`/`*cm`/`*fm` outputs, and
   `--stats` semantics; `--stats` match count stays 0 for invert as today.

Files likely touched:
- `src/search/search.idk` (`sparse_invert_collect`,
  `sparse_invert_eligible`, new direct emit helper, `SearchState` if needed)
- tests under `tests/` and/or differential manifest cases.

Risks:
- Output parity across flags (line numbers, path prefix when multiple files,
  separators, `--null-data`, CRLF, missing trailing newline, empty lines,
  `--trim`, `--max-columns`, `--color=always`, `--heading`, `-m`).
- `-o`/`--vimgrep` with `-v` have subtle span-based behavior; keep them on the
  existing path until covered by explicit differential tests.
- Do not leave dangling scratch pointers in `SearchState` or output records.

Acceptance:
- No `ls_add_line`/`ls_add_span` calls for plain `-v` (verify with a debug
  counter or gdb/allocator measurement); `-v needle_token bigfile.txt` peak RSS
  drops by roughly the 28 MiB LineRec + 8 MiB Span capacity (expect ~146 MiB ->
  ~100-110 MiB before Phase 2; writer buffer still dominates).
- `-v -c` timing/RSS unchanged (still ~10 ms / ~37 MiB).
- New differential coverage: `-v` alone and with `-n`, `-b`, `--column`,
  `--vimgrep`, `--trim`, `--max-columns`, `--max-columns-preview`,
  `--color=always`, `--heading`, `--null`, `--null-data`, `--crlf`, `-m`,
  `-o`, `-q`, `--stats`, `--json`, `--passthru`, context flags, multi-file
  args, no trailing newline, empty file, binary input. `parallel_diff.py`
  invert cases stay byte-identical to `-j1`.
- `bash scripts/test.sh`, `python3 scripts/differential.py --suite all`,
  `bash scripts/bench.sh --reps 3 --gate` pass; `invert_big` output bytes
  identical to `rg`.

## Phase 2 — Bound and reuse the output Writer

### Design

A `Writer` must not retain a whole file's output. Both the sequential path
(single file, or sequential multi-file) and the parallel ordered flusher can
stream through a small reusable buffer. Parallel mode still needs
deterministic file order, so workers must not write directly to stdout out of
order.

### Changes

1. `src/output/output.idk`:
   - Add a bounded-flush mode to `Writer` (e.g. `bool stream_flush` +
     `int flush_threshold`, default 64 KiB) or a `w_maybe_flush` helper called
     from `w_bytes`/`w_byte` when `w.len >= w.flush_threshold`. Flush to fd 1
     and reset `len` while keeping `cap` (the existing `w_flush_fd` already
     keeps the buffer). Keep `w.counted` semantics for `--stats` bytes printed.
     Handle write failure by setting `failed` as today.
   - Add `w_reset_reuse(Writer* w)`: clear `len` (keep capacity) for reuse across
     files, mirroring `bb_reset_reuse`.
2. Sequential path (`run_search`, `search.idk:5894-5905`): enable bounded
   flushing on `st.w` for the search output. Flushing inside a file is safe in
   the sequential loop because no other file can interleave; error output goes
   to `st.errw`. Keep the final explicit flush.
3. Parallel path (`par_run_search`/`par_worker`, `:5462-5765`): replace
   whole-file `ParResult.w` accumulation with ordered chunks so memory stays
   bounded while output order stays deterministic:
   - Each task slot gets a small chunk queue (e.g. fixed 64 KiB blocks appended
     by the worker as it fills them). The worker writing task `idx` appends
     chunks under the shared mutex; the flusher consumes chunks of
     `results[next]` in task order and writes them to stdout, then frees/recycles
     them.
   - Add backpressure: each in-flight task may hold at most a small window of
     chunk bytes (e.g. 1 MiB or `2 * workers` chunks); a worker blocks on a
     condition variable when its task's queued bytes exceed the limit until the
     flusher drains it. A worker that is far ahead of `next_flush` already
     blocks on the existing window, so this bounds total memory to roughly
     `workers * (window + chunk)`.
   - Keep the current whole-`Writer` handoff as an internal fallback if a phase
     implementation chooses to land sequential bounded flushing first; the
     final phase state must not retain whole-file output buffers in parallel
     mode either.
   - Preserve existing cross-file heading/separator reconstruction in the
     flusher (`:5668-5693`) and error buffering; `--stats`/`--json` counters
     merge unchanged. `errw` can stay small/bounded (diagnostics only).
4. `--sort*`, `-j1` and `-q` paths: ensure bounded flushing applies wherever
   output is sequential, and quiet early-stop behavior is unchanged.

Files likely touched:
- `src/output/output.idk`
- `src/search/search.idk` (`run_search`, `par_worker`, `par_run_search`,
  `ParResult`, maybe new chunk-queue helpers)
- tests for Writer threshold/reuse and parallel ordering.

Risks:
- Output interleaving or reordering in parallel mode; broken-pipe handling and
  `st.w.failed` propagation; `--stats`/`--json` byte counts; stopping early on
  quiet/broken pipe must free queued chunks (all completion paths).
- Condition-variable deadlock/backpressure bugs; verify with `-j` values and
  large multi-file output (including one huge file plus small files) and with
  `parallel_diff.py`.
- Keep per-file error output ordered relative to stdout as before.

Acceptance:
- `-v needle_token bigfile.txt`: peak RSS approaches rg's (~40-50 MiB:
  input mapping + small buffers), minor faults drop from tens of thousands to
  roughly ~1k, system time drops from ~0.10 s to near rg's; wall time moves
  close to `-v -c` plus output copying.
- Writer unit test: repeated writes beyond threshold flush in order, keep
  capacity, and `w_reset_reuse` retains storage; failure path sets `failed`.
- Parallel ordered output tests: byte-identical to `-j1` for multi-file trees,
  mixed headings/separators, large files and quiet early exit; no memory growth
  proportional to file output size.
- `bash scripts/test.sh`, differential all suites, bench gate pass;
  `invert_big` ratio drops substantially (target ~1-1.5x rg wall, RSS within
  ~10-20% of rg).

## Phase 3 — Bulk-write contiguous non-matching runs

### Design

With plain output and no per-line decoration, the bytes between two matched
lines are already a complete line-aligned output block (including original line
terminators). One bounded-buffer `w_bytes` per run avoids per-line calls and
format branches for the common redirected/TTY-less and simple-TTY cases.

### Changes

1. In the direct invert emitter from Phase 1, detect bulk-safe conditions:
   - no per-line prefix (`!st.show_filename || st.heading`, and not
     `st.line_number`, `st.vimgrep`, `st.column_on`, `o.byte_offset`);
   - no `--trim`, no `--max-columns` (and no preview), no `--null-data`
     transformation (raw bytes still work for `--null-data` if terminators
     match; verify), no `--crlf` conversion differences, and no color affecting
     content (invert content has no highlight; path/line styling is absent when
     no prefix).
   - Heading (`maybe_heading`) prints once before the first emitted block.
2. For each contiguous non-matching byte range (start/end known from the
   matched-line offsets; see Phase 5), call `w_bytes(@st.w, src + start,
   end - start)` (with the Phase 2 flush threshold applying). When only a
   portion is bulk-safe, fall back to the Phase 1 per-line emitter for that
   range.
3. With per-line prefix needed (`-n`, multiple files, `-b`, `--column`,
   `--vimgrep`), keep per-line emission but avoid extra `span`/record work.
4. Handle `-m/--max-count` by truncating the last emitted run at the line
   boundary where the count stops; preserve line-number/offset semantics and
   the final-line-without-newline case.

Files likely touched:
- `src/search/search.idk` (direct invert emitter / run tracking)
- `tests/` differential and unit coverage.

Risks:
- Byte-exact output at range boundaries: empty lines, first/last line, file
  ending without newline, CRLF input with and without `--crlf`, NUL bytes,
  `--null-data`, binary conversion policy, and `-m` cut points.
- Ensure no bytes are written before `maybe_heading` / separators when the
  first complement run is empty (all lines matched) or the file has no output.

Acceptance:
- Default `-v needle_token bigfile.txt` matches `rg` byte-for-byte and uses a
  small number of writes (strace shows ~dozens of 64 KiB writes or one bounded
  stream), not per-line calls in the bulk case; wall time at or below rg.
- Differential coverage for the Phase 1 flag matrix plus ranges adjacent to
  matches at file start/end, adjacent matched lines (zero-length gap), all-lines
  matched, no lines matched, and `-m` stopping inside a run.
- Tests/bench gate pass.

## Phase 4 — realloc/mremap-friendly growth for remaining record stores (implemented)

### Design

Generic paths (JSON, replacement, context, multiline, `-o`) still use
`LineStore`/`SpanList`/`Writer` growth. Replace allocate-copy-free doubling with
`realloc` so large mmap-backed buffers can grow via `mremap` without a second
page-fault/copy generation, and so peak RSS does not include two full
generations.

### Changes

1. Declare `extern realloc(void*, size_t) -> void*` in `src/output/output.idk`
   and `src/search/search.idk` (matching existing libc extern blocks).
2. `Writer::w_reserve` (`output.idk:59-76`): when `realloc` succeeds use it
   directly; on failure keep the old buffer, set `w.failed = true` and return
   false (do not lose the old pointer). Overflow-guard the doubled capacity.
3. `ls_add_line` (`search.idk:616-647`): use `realloc` only when the array is
   already heap-backed (`lines_heap`); the first spill from inline storage still
   needs an allocating copy of the inline array. Same for `ls_add_span`
   (`:667-691`) and `sl_push` (`:710+`), keeping ownership flags correct.
4. Audit any other hot manual growth copies (e.g. `MList`/`ChunkList`/
   `GroupList` spills) for the same pattern; convert where it is simple and
   measured.
5. Allocate only byte sizes (existing `((sizeof(T) + 7) / 8)` ceiling) and keep
   the current allocation-failure behavior on every path.

Files likely touched:
- `src/output/output.idk`
- `src/search/search.idk` (`ls_add_line`, `ls_add_span`, `sl_push`, growth
  helpers)

Risks:
- `realloc` on pointers that are inline/borrowed storage is invalid; guard by
  ownership flag. Allocator-family consistency (libc only).
- Failure paths must not leak or double-free; keep behavior on OOM unchanged
  (error status, no crash).
- Struct byte stride is compiler-defined; `realloc` moves raw bytes, which is
  safe because the same layout is used everywhere (no pointer fixups inside
  `LineRec`/`Span`; `LineRec.text` points into the input buffer, not into the
  record array).

Acceptance:
- Allocation counter/`strace`/`/usr/bin/time -v` on JSON/replacement/context
  workloads show fewer minor faults and no two-generation RSS spike during
  growth (compare peak RSS and faults against the Phase 3 tree).
- All output paths unchanged; `bash scripts/test.sh`, differential all suites,
  bench gate pass.

## Phase 5 — Single-pass complement derivation from matched records (implemented)

### Design

`sparse_invert_collect` currently walks every line of the file with
`line_bounds` (one `memchr` per line) to discover the complement after
`sparse_collect_matched` has already found and recorded every matched line with
its `file_offset`/`raw_len`. Use the matched records to derive complement ranges
directly and only enumerate individual lines inside a range when numbering (or
a non-bulk option) requires it.

### Changes

1. In the invert path, build ranges from `tmp.lines[i].file_offset` and
   `raw_len` (`sparse_collect_lit`/`sparse_collect_req` record both:
   `file_offset`, `raw_len`, and the matched line is line-aligned):
   - complement ranges are `[0, tmp[0].file_offset)`, then
     `[tmp[i].file_offset + tmp[i].raw_len, tmp[i+1].file_offset)`, and
     `[last.file_offset + last.raw_len, len)`.
   - skip zero-length ranges (adjacent matched lines, all matched, empty file).
   - verify the matched records are sorted and line-aligned for every matcher
     path that reaches invert (`lit_fast`, `cand_valid`); if a path can produce
     out-of-order or partially lined records, keep the old walk for that path.
2. For each complement range, emit directly:
   - bulk-safe ranges (Phase 3) write the range in one call;
   - otherwise iterate line boundaries inside the range with `line_bounds`
     starting at the range start only, maintaining `lineno` by counting
     delimiters (`sparse_advance_lineno` style) instead of scanning matched
     lines. Stop at `max_count`/quiet conditions as today.
3. Keep `*cl`, `*cm`, `*fm` and `--stats` values identical; keep the generic
   `build_lines` fallback for options needing records/spans.
4. Remove now-redundant per-line matched-set lookups (`mi` scan) and the
   separate full-buffer walk in the direct path.

Files likely touched:
- `src/search/search.idk` (`sparse_invert_collect`, range helper,
  `sparse_collect_matched`/record invariants)

Risks:
- Correct line numbering when the file has no trailing newline, empty lines,
  CRLF, `--null-data`; `max_count` truncation; matched line records whose
  `raw_len` includes/excludes terminators; files with zero matched lines (one
  whole-file range) and files where every line matches (no output but exit
  semantics still need the match flag/count).
- Empty-match/zero-length edge cases are excluded by `sparse_invert_eligible`
  today; keep the eligibility guards unchanged.

Acceptance:
- `-v -c` stays at or below current speed (~10 ms / ~37 MiB), and the direct
  `-v` path no longer performs a full per-line `memchr` walk over matched lines
  (instrument or measure user time).
- Differential matrix incl. zero-match, all-match, no trailing newline, empty
  file, CRLF, `--null-data`, `-m` matches `rg`; parallel differential passes.
- All tests and bench gates pass; record final `invert_big` rg vs ours table.

## Expected impact summary

| Phase | Main effect | Expected RSS (`-v bigfile`) | Expected wall |
|---|---|---:|---:|
| Start | baseline | ~146 MiB | ~180 ms |
| 1 | drop LineRec/Span store and record-building CPU | ~100-110 MiB | modest drop |
| 2 | 64 KiB bounded streaming buffer (+ ordered parallel chunks) | ~40-55 MiB | ~30-60 ms (target ~1-1.5x rg) |
| 3 | bulk `w_bytes` per non-matching run | similar | at/below rg for plain output |
| 4 | `realloc`/`mremap` growth on remaining store paths | no growth spike | small gain on JSON/replace/context |
| 5 | matched-record complement ranges, no full line scan | small | small gain, simpler hot path |

## Verification checklist (every phase)

- `bash scripts/test.sh`
- `python3 scripts/differential.py --suite all`
- `python3 scripts/differential.py --binary dist/rg --suite all` (after release
  build when applicable)
- `bash scripts/bench.sh --reps 3 --gate`
- `/usr/bin/time -v` on `-j1 -v needle_token bigfile.txt`,
  `-j1 -v -c needle_token bigfile.txt`, `-j1 --json ...`,
  `-j1 -r FOO ...`, `-j1 -C1 -n ...` (wall, user, sys, peak RSS, minor faults)
  plus `strace -c` write/mmap/munmap counts for the sequential big-file case.
- Byte-identical output check: `cmp` ours vs `/usr/bin/rg` for invert matrices
  and `parallel_diff.py` parallel-vs-`-j1`.
- Record files changed, measurements, tests run and any known gaps below.

## Completion records

Add one subsection per phase here when implemented, with files changed, tests
run, before/after numbers, and any blockers.

### Phase 1 — Stream plain invert output without a LineStore (implemented)

Files changed:
- `src/search/search.idk`: added `emit_plain_invert_line` (formats a plain
  inverted line from scalar fields via a stack `LineRec` and `emit_full_line`,
  calling `maybe_heading` and setting `any_group_printed` as the generic
  emitter did) and `sparse_invert_direct_eligible` (normal mode, not quiet,
  not JSON, not `-o`; count/files/quiet, binary files, replacement, context,
  passthru, multiline and stop-on-nonmatch remain on the old paths).
  `sparse_invert_collect` gained a `path` parameter and a `direct` flag:
  eligible lines emit directly and never call `ls_add_line`/`ls_add_span`;
  `build_lines` is now `elif` so it is not used when direct is active.
  `st.w.count_bytes` is set before sparse collection (the existing assignment
  is kept) so `--stats` bytes-printed values are identical. `process_file`
  computes `direct = build_lines & sparse_invert_direct_eligible(st, o) &
  !(binary & !text_mode)`; binary files keep the old build-lines path so the
  binary message path is unchanged. The subsequent `emit_store_output` sees an
  empty `LineStore` (`ls.n == 0`) and returns immediately.
- `tests/differential/manifest.jsonl`: 12 new core cases `phase1_invert_*`
  covering `--column`, `--vimgrep`, `--trim`, `--max-columns`,
  `--max-columns-preview`, `--heading`, `--null`, multi-file arguments,
  `--color=always` with `--heading`, binary input with and without `-a`, and
  `-m 2`. Multi-file cases use `--sort path` to avoid rg's nondeterministic
  parallel output order.
- `doc/performance.md`: added the doc/19 Phase 1 results section and updated
  the remaining-gaps note.

Measurements (`/usr/bin/time -v`, warm cache, this host):
- `-v needle_token bigfile.txt`: wall 0.16 s, user 0.07 s, sys 0.09 s, peak
  RSS 102,904 KiB, minor faults 25,693 (doc/19 start: 0.17-0.19 s, 146.6 MiB,
  39,707 faults). The ~43 MiB RSS drop matches removal of the ~28 MiB
  LineRec + ~8 MiB Span capacity; the writer buffer still dominates until
  Phase 2.
- `-v -c needle_token bigfile.txt`: wall 0.03 s, user 0.02 s, sys 0.00 s,
  peak RSS 37,192 KiB, minor faults 898 (unchanged).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 gates pass; `invert_big`
  rg 47 ms vs ours 171 ms (ratio 3.62x, rg RSS 40,456 KiB vs ours 102,900 KiB),
  from the plan's ~180-208 ms / ~3.8x baseline; `invert_count_big` 24 vs 23 ms
  (0.96x).

Verification run:
- `bash scripts/test.sh` — all unit, integration, parallel diff, differential
  manifest core (966/966) and compressed (40/40) suites pass.
- `python3 scripts/differential.py --suite all` (default binary) passes
  1021/1021; after `bash scripts/release.sh` (reproducible build,
  checksum `1829355e...`) `python3 scripts/differential.py --binary $PWD/dist/rg
  --suite all` passes 1021/1021 (core=966, compressed=40, perf=7, slow=8).
  Note: pass an absolute path to `--binary`, as the harness runs cases from
  temporary working directories.
- `-v --stats` and `-v --json` byte counts match rg exactly (only timing
  differs).
- No known gaps; `-o` with `-v` intentionally remains on the build-lines path
  until a later phase covers span-based invert excerpts explicitly.

### Phase 2 — Bound and reuse the output Writer (implemented)

Files changed:
- `src/output/output.idk`: `Writer` gained `stream_flush`, `flush_threshold`
  (default `W_STREAM_THRESHOLD` 64 KiB), `sink_ctx`/`sink_fn` callback fields,
  `w_stream_raw` (callback or stdout fd), `w_stream_pending`, and
  `w_reset_reuse`. `w_bytes`/`w_byte`/`w_int` flush at the threshold in order;
  `w_bytes` streams payloads >= threshold directly without growing the buffer;
  capacity stays <= threshold; byte counting and failure semantics preserved.
- `src/search/search.idk`:
  - Sequential loop sets `st.w.stream_flush = true` (threshold 64 KiB); final
    `w_flush` calls kept.
  - Parallel path replaced whole-file `ParResult.w` with per-task linked
    `OutChunk` (64 KiB) queues under `sh.mu`. Workers stream via
    `par_sink_write` (writer sink callback), block while a task has more than
    `PAR_QUEUE_LIMIT` (1 MiB) queued bytes, publish cross-file formatting flags
    with each chunk, and flush the writer tail with `w_stream_pending` before
    completion. Worker output buffers keep capacity across files
    (`par_init_worker_state` saves/restores `st.w`).
  - Ordered flusher drains `results[next]` chunks incrementally (also before
    the task finishes), emits heading/separator state once per file before its
    first chunk, skips `st.w.counted` while copying chunks (worker
    `out_counted` is merged at completion, matching old counting), flushes
    `st.w` before per-file stderr, merges stats/found/errors as before, and
    frees queued chunks and `errw` on all exit paths.
  - To make cross-file heading/context flags visible before a file's first
    bytes, `maybe_heading` and all `any_group_printed` assignments now set
    their flags before writing output bytes (behavior unchanged).
- `tests/unit/output_test.idk`: Writer streaming tests (threshold flush order,
  direct large payload, capacity retention, `w_reset_reuse`, byte counting,
  sink failure).
- `tests/integration/parallel_diff.py`: large-file streaming cases (two
  120k/90k-line files plus small file) comparing default/-j2/-j3/-j4/
  `--threads=2`/`-j 0` against `-j1` for normal, invert, heading,
  heading+context, context, count and quiet modes, plus `rg -j1` comparisons.
- `doc/performance.md`: added the doc/19 Phase 2 results section and updated
  the remaining-gaps note.

Measurements (`/usr/bin/time -v`, warm cache, this host):
- `-j1 -v needle_token bigfile.txt`: wall 0.05 s, user 0.05 s, sys 0.00 s,
  peak RSS 36,940 KiB, minor faults 894 (doc/19 start: 0.17-0.19 s /
  146.6 MiB / 39,707; Phase 1: 0.16 s / 102,904 KiB / 25,693). `strace -c`
  shows 528 `write` calls and 16 `mmap`s. Matches rg's ~40 MiB / ~1k faults.
- `-j1 -v -c needle_token bigfile.txt`: wall 0.02 s, peak RSS 36,940 KiB,
  895 faults (unchanged shape).
- `-j1 --json`: 0.12 s / 65,140 KiB / 13,358 faults; `-j1 -r FOO`: 0.10 s /
  65,136 KiB / 13,341 faults (generic record store still dominates; Phase 4).
- `-j1 -C1 -n`: 0.02 s / 38,904 KiB / 1,689 faults.
- Parallel memory bound: two 35 MiB files with `-j3 -v` use 73,176 KiB peak
  RSS (two input mappings plus bounded buffers) and output is byte-identical
  to `-j1`; `-j1` over the same two files uses 36,940 KiB (maps one at a time).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 gates pass; `invert_big` is
  rg 51 ms vs ours 59 ms (1.15x, rg RSS 40,484 vs ours 37,196 KiB), from
  Phase 1's 171 ms / 3.62x; `invert_count_big` 36 vs 38 ms (1.04x).

Verification run:
- `bash scripts/test.sh` passes (unit incl. new output_test checks, integration,
  parallel_diff 294/294, differential manifest core 966/966, compressed 40/40).
- `python3 scripts/differential.py --suite all` passes 1021/1021; after
  `bash scripts/release.sh` (checksum `569137c5...`),
  `python3 scripts/differential.py --binary $PWD/dist/rg --suite all` passes
  1021/1021 (core=966, compressed=40, perf=7, slow=8).
- `--stats` bytes-printed counts verified equal to rg on sequential and
  parallel directory runs (`basic`, `context`, `nested`, `unicode`); a
  `parallel_diff.py` quiet+`--stats` case was not added because stat timing
  lines vary between runs.
- Broken pipe (`-v bigfile | head -1`) exits 1; parallel explicit-file error
  ordering (missing path between two files) matches `-j1` byte-for-byte for
  stdout and stderr.
- No known gaps; worker matcher/regex scratch behavior unchanged. Output
  parity for all Phase 1 flags is preserved through the existing differential
  manifest plus the new parallel streaming cases.

### Phase 3 — Bulk-write contiguous non-matching runs (implemented)

Files changed:
- `src/search/search.idk`: added `sparse_invert_bulk_eligible` (requires the
  Phase 1 direct path plus no per-line prefix/transformation: no
  `show_filename` without heading, no line number/vimgrep/column, no `-b`,
  no `--trim`, no `--max-columns`, no `--crlf`; `--null-data` is allowed
  because terminated raw lines already carry the NUL terminator) and
  `emit_plain_invert_run` (calls `maybe_heading`/sets `any_group_printed`
  once and writes the run with one `w_bytes`). `sparse_invert_collect`
  tracks `run_start`/`run_end` across contiguous non-matching lines, flushes
  the run before matched lines, at `-m` stops and at end of buffer, and
  sends an unterminated final line through the Phase 1 per-line emitter
  because `out_term` adds a terminator. Non-bulk options keep the Phase 1
  direct per-line path; count/files/quiet and build-lines paths are
  unchanged.
- `tests/differential/manifest.jsonl`: 18 new core cases `phase3_bulk_*`
  covering plain `-v`, match at file start/end with adjacent matches,
  all-match, no-match, no trailing newline, empty file, `-m 1`/`-m 3`,
  heading multi-file, colored heading, plain color, multi-file without
  heading, `--null`, `--null-data`, `-a` binary with NUL bytes, `--crlf`,
  regex and fixed strings.
- `tests/integration/parallel_diff.py`: plain-invert large-file streaming
  cases (multi-file and heading multi-file) comparing default/`-j2`/`-j3`/
  `-j4`/`--threads=2`/`-j 0` against `-j1` (306/306 checks pass).
- `doc/performance.md`: added the doc/19 Phase 3 results section and updated
  the remaining-gaps note.

Measurements (`/usr/bin/time -v`, warm cache, this host):
- `-j1 -v needle_token bigfile.txt`: wall 0.03 s, user 0.03 s, sys 0.00 s,
  peak RSS 36,940 KiB, minor faults 895 (Phase 2: 0.05 s / 0.05 s /
  36,940 KiB / 894). `strace -c` shows 568 `write` calls (~64 KiB each,
  bounded by the Phase 2 writer threshold) instead of per-line formatting
  calls.
- `-j1 -v -c needle_token bigfile.txt`: wall 0.02 s, peak RSS 36,940 KiB,
  894 faults (unchanged).
- `-j1 --json`: 0.09 s / 65,128 KiB / 13,358 faults; `-j1 -r FOO`: 0.11 s /
  65,136 KiB / 13,340 faults; `-j1 -C1 -n`: 0.04 s / 38,904 KiB / 1,689
  faults (generic record stores unchanged; Phase 4).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 gates pass; `invert_big` is
  rg 39 ms vs ours 33 ms (0.85x, rg RSS 40,396 vs ours 37,196 KiB), from
  Phase 2's 51 vs 59 ms (1.15x); `invert_count_big` 27 vs 22 ms (0.81x).
- `cmp` of `-j1 -v needle_token bigfile.txt` output against `rg -j1` is
  byte-identical.

Verification run:
- `bash scripts/test.sh` passes (unit, integration, parallel_diff 306/306,
  differential manifest core 984/984 and compressed 40/40).
- `python3 scripts/differential.py --suite all` passes 1039/1039; after
  `bash scripts/release.sh` (reproducible build, checksum `056966f9...`)
  `python3 scripts/differential.py --binary $PWD/dist/rg --suite all` passes
  1039/1039 (core=984, compressed=40, perf=7, slow=8).
- Manual parity matrix against `rg -j1` across edge fixtures (start/end
  matches, adjacent matches, all/no matches, no trailing newline, empty file,
  blank lines, NUL/binary, `--null-data`, `--heading`, `--color=always`,
  `-m`, `-n`/`-b`/`--column`/`--vimgrep`/`--trim` prefix variants) shows no
  new differences. Pre-existing `--crlf` terminator behavior on LF input is
  unchanged; `--crlf` is excluded from the bulk path so it uses the Phase 1
  per-line emitter.
- No known gaps; Phase 5 (matched-record complement ranges without the
  per-line walk) and Phase 4 (realloc growth) remain.

### Phase 4 — realloc/mremap-friendly growth for remaining record stores (implemented)

Files changed:
- `src/output/output.idk`: added `realloc(void*, size_t) -> void*` to the
  libc extern block and `W_MAX_CAP` (1 GiB). `w_reserve` now computes the
  needed total in `i64`, guards negative/over-limit needs, clamps the doubled
  capacity instead of overflowing `int`, and grows with `realloc` (no
  allocate-copy-free generation). On failure the old buffer pointer is kept,
  `failed` is set and the function returns false.
- `src/search/search.idk`: added `realloc` to the extern block. Converted the
  libc-backed stores to `realloc` once heap-backed: `ls_add_line`
  (`LineStore.lines`), `ls_add_span` (`LineStore.spans`), and `sl_push`
  (`SpanList.items`). First spill from inline arrays still uses `malloc` plus
  one `memcpy` of the inline contents; `lines_heap`/`spans_heap`/`items_heap`
  ownership flags are preserved so inline storage is never freed or passed to
  `realloc`. Realloc/fmalloc failures leave the old buffers in place.
  `RIntervalList`, `MList`, `ChunkList` and `GroupList` were audited and left
  with their manual growth loops: they use the stdlib `fmalloc` allocator,
  which is not libc `malloc` (passing such pointers to libc `realloc` aborts
  with `mremap_chunk(): invalid pointer`; confirmed by test failure during
  implementation).
- `tests/unit/output_test.idk`: added a Writer growth test (3000 x 10-byte
  writes) asserting content survives `realloc` growth and capacity covers the
  written length.
- `doc/performance.md`: added the doc/19 Phase 4 results section and updated
  the remaining-gaps note.

Measurements (`/usr/bin/time -v`, warm cache, this host):
- `-j1 -v needle_token bigfile.txt`: wall 0.03 s, user 0.02 s, sys 0.00 s,
  peak RSS 36,940 KiB, minor faults 845 (Phase 3: user 0.03 s, 36,940 KiB,
  895 faults). `strace -c`: 568 writes, 15 mmaps, 6 munmaps.
- `-j1 -v -c needle_token bigfile.txt`: wall 0.01 s, user 0.01 s, sys 0.00 s,
  peak RSS 36,940 KiB, minor faults 846.
- `-j1 --json`: 0.08 s wall / 0.05 s user / 0.02 s sys / 58,444 KiB /
  6,211 faults (Phase 3: 0.09 s / 65,128 KiB / 13,358 faults).
- `-j1 -r FOO`: 0.08 s / 0.06 s / 0.01 s / 58,316 KiB / 6,194 faults
  (Phase 3: 0.11 s / 65,136 KiB / 13,340 faults).
- `-j1 -C1 -n`: 0.04 s / 0.03 s / 0.00 s / 38,348 KiB / 1,260 faults
  (Phase 3: 0.04 s / 38,904 KiB / 1,689 faults).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 gates pass; `invert_big` is
  rg 39 ms vs ours 31 ms (0.80x, rg RSS 40,448 vs ours 37,196 KiB);
  `invert_count_big` 24 vs 24 ms (1.00x).

Verification run:
- `bash scripts/test.sh` passes (unit incl. new Writer growth check,
  integration, parallel_diff 306/306, differential manifest core 984/984 and
  compressed 40/40).
- `python3 scripts/differential.py --suite all` passes 1039/1039; after
  `bash scripts/release.sh` (reproducible build, checksum `061310b9...`)
  `python3 scripts/differential.py --binary $PWD/dist/rg --suite all` passes
  1039/1039 (core=984, compressed=40, perf=7, slow=8).
- All output paths remain byte-identical per the differential suites and
  integration checks; no known behavioral gaps.
- Phase 5 (single-pass matched-record complement ranges without the per-line
  walk) remains.

### Phase 5 — Single-pass complement derivation from matched records (implemented)

Files changed:
- `src/search/search.idk`: renamed the existing full-buffer walk to
  `sparse_invert_collect_walk` as a fallback and added
  `sparse_invert_ranges_valid` (checks matched records are sorted,
  non-overlapping, line-aligned and exact single-line records),
  `sparse_count_delims`, `sparse_range_line_count`, `sparse_range_cut` and
  `sparse_range_last_line_start`. The new `sparse_invert_collect` derives
  complement ranges `[0, first.offset)`, gaps
  `[rec_end, next.offset)` and `[last_end, len)` directly from
  `tmp.lines[i].file_offset`/`raw_len`, skips matched lines instead of walking
  them, and maintains exact line numbers from range line counts. Per range:
  bulk-eligible output emits one `w_bytes` (with `-m` truncation at a line
  boundary and an unterminated final line sent through the Phase 1 per-line
  emitter); non-bulk direct and build-lines (`-o`) paths iterate only the
  non-matching lines; count/files/quiet modes count ranged lines with `memchr`
  without formatting. Falls back to the old walk if the record invariant
  fails.
- `tests/differential/manifest.jsonl`: 17 new core cases `phase5_ranges_*`
  covering the regex candidate path, zero-match, all-match, no trailing
  newline (matched and unmatched final lines), empty file, `-m` stopping
  inside a range and exactly at the limit, `--null-data`, `--crlf`, `-c`,
  `-l`, `-o`, `-n`, quiet, and heading/multi-file regex output.
- `doc/performance.md`: added the doc/19 Phase 5 results section and updated
  the remaining-gaps note.

Measurements (`/usr/bin/time -v`, warm cache, this host):
- `-j1 -v needle_token bigfile.txt`: wall 0.03 s, user 0.02 s, sys 0.00 s,
  peak RSS 36,944 KiB, minor faults 846 (Phase 4: user 0.02 s, 36,940 KiB,
  845 faults). `strace -c`: 568 writes, 15 mmaps, 6 munmaps. `cmp` against
  `rg -j1` is byte-identical.
- `-j1 -v -c needle_token bigfile.txt`: wall 0.01-0.03 s, peak RSS
  36,944 KiB, 848 faults (unchanged).
- `-j1 --json`: 0.07 s / 58,448 KiB / 6,210 faults; `-j1 -r FOO`: 0.06 s /
  58,320 KiB / 6,192 faults; `-j1 -C1 -n`: 0.02-0.04 s / 38,352 KiB / 1,261
  faults (generic record paths unchanged from Phase 4).
- `bash scripts/bench.sh --reps 3 --gate`: all 16 gates pass; `invert_big` is
  rg 37 ms vs ours 39 ms (1.06x, rg RSS 40,472 vs ours 37,200 KiB);
  `invert_count_big` 23 vs 19 ms (0.84x). Shared-host variance moved both
  numbers around the Phase 4 readings (39 vs 31 ms and 24 vs 24 ms); the
  range path's gain is skipping matched lines and per-line emitter work, which
  is small on this fixture's 7,421 matched lines.

Verification run:
- `bash scripts/test.sh` passes (unit, integration, parallel_diff 306/306,
  differential manifest core 1001/1001 and compressed 40/40).
- `python3 scripts/differential.py --suite all` passes 1056/1056; after
  `bash scripts/release.sh` (reproducible build, checksum `2432343f...`)
  `python3 scripts/differential.py --binary $PWD/dist/rg --suite all` passes
  1056/1056 (core=1001, compressed=40, perf=7, slow=8).
- Confirmed with a relinked symbol binary and gdb breakpoints that the
  matched-record range path handles literal, regex, count, `-o`, `-m`,
  `--null-data`, `--crlf` and binary-text cases without calling the full-walk
  fallback.
- Manual parity matrix against `rg -j1` across edge fixtures shows no new
  differences beyond the documented pre-existing `--crlf` terminator behavior
  and existing `--max-columns`/binary/context-binary differences (verified
  identical to the Phase 4 baseline binary).
- No known gaps; all doc/19 phases are implemented.
