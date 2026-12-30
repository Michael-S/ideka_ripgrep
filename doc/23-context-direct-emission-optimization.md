# Follow-up Plan — Direct Context Window Emission Optimization

This document is a follow-up to `doc/20-context-path-optimization.md` and the
performance records in `doc/performance.md`. It targets the remaining
`context_big` gap against the ripgrep 14.1.0 oracle: `-C1 -n` on a large file
is reported as 2.01x slower in the current comparison table
(`doc/performance.md:22`, rg 16 ms vs ours 32 ms), and interleaved warm-cache
runs on this host measure ~1.55x (rg ~13.5 ms vs ours ~20.9 ms). `-C1` without
`-n` is ~1.9x (`rg ~11 ms` vs ours `~21 ms`).

The plan is a performance plan, not a feature step: observable CLI behavior,
exit codes, output bytes, deterministic parallel output order, and documented
intentional differences must remain identical.

Line numbers are from the current tree (`cd272a1`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
~86 bytes/line). `-C1 -n needle_token bigfile.txt` produces 28,816 output
lines / 1,836,312 bytes from 7,421 matched lines (byte-identical to `rg`).
Measurements below are warm-cache medians with stdout redirected to
`/dev/null`, interleaved against `rg` on this 4-CPU host. Absolute values move
a few ms between runs; ratios are stable.

| Command (`bigfile.txt`) | rg ms | ours ms | ratio |
|---|---:|---:|---:|
| `-c needle_token` | 10.2-10.7 | 9.2-9.8 | 0.86-0.96x |
| `-n needle_token` | 10.3-12.0 | 12.8-13.1 | 1.09x |
| `-C1 -n needle_token` | 13.5-13.9 | 20.7-20.9 | 1.55x |
| `-C1 needle_token` (no `-n`) | 10.8-11.4 | 21.0-21.5 | 1.90x |
| `-B1 -n needle_token` | 12.7 | 19.4 | 1.53x |

`scripts/bench.sh` currently records `context_big` at rg 16 ms vs ours 32 ms
(2.01x; `doc/performance.md:22`). The exact ratio depends on shared-host
load, but the structural gap is reproducible.

### Is the doc/20 optimization reverted or offset?

No doc/20 code was reverted. Building the post-doc/20 commit `5b8ac77` in a
scratch worktree and interleaving 25 warm runs against HEAD (`cd272a1`) and
`rg` gives:

| Command | rg ms | HEAD ms | `5b8ac77` ms | HEAD/rg | `5b8ac77`/rg |
|---|---:|---:|---:|---:|---:|
| `-c needle_token` | 10.7 | 9.2 | 12.6 | 0.86x | 1.17x |
| `-n needle_token` | 12.0 | 13.1 | 18.9 | 1.09x | 1.58x |
| `-C1 -n needle_token` | 13.5 | 20.9 | 22.1 | 1.55x | 1.63x |
| `-C1 needle_token` | 11.0 | 21.0 | 20.9 | 1.91x | 1.90x |

Doc/21/22 improved the base literal scan and plain `-n` path by ~4-6 ms
(`-c` 12.6 -> 9.2, `-n` 18.9 -> 13.1), while the sparse context pipeline is
essentially unchanged since doc/20 (22.1 -> 20.9 ms). The ratio therefore
looks worse even though absolute context time improved slightly: nearly
**8 ms of `-C1 -n` time is context-specific overhead beyond `-n`**
(20.9 vs 13.1 ms), versus ~1.5-2 ms for rg (13.5 vs ~11.5-12 ms).

### Where the time goes

Temporary `now_ns()` instrumentation of `process_file` and
`sparse_collect_lit` on `-C1 -n needle_token bigfile.txt` (warm, single file;
timer overhead included, absolute numbers vary ±15-20%):

| Stage | Time (ms) | Notes |
|---|---:|---|
| `sparse_collect_matched` (`force_lineno=true`) | ~9.1 | `mat_next` scan ~4.1; `sparse_advance_lineno` ~4.3; LineStore/spans ~0.7 (7,421 records) |
| `sparse_context_collect` | ~2.7-3.0 | GroupList merge + ~24-28k `line_bounds`/`ls_add_line` + record copy (7,421 groups, 28,816 records) |
| `emit_store_output` fast branch | ~1.6-2.3 | 28,816 `w_plain_line` calls for 1,836,312 bytes |
| Startup/mmap/prefilter/JSON-check remainder | ~2-3 | process setup, 64 KiB lazy-binary probe, buffer map |

Key observations:

- **The literal scan itself is at parity.** `-c` is ~9.2-9.8 ms vs rg
  ~10.2-10.7 ms; the 35 MiB `memmem` pass, mmap and startup are fine.
- **Line-number counting is as expensive as the scan.** `sparse_advance_lineno`
  (`src/search/search.idk:4808`) loops one `memchr` call per newline in the
  gap between consecutive matched lines: 400k `memchr` calls on short (~86
  byte) spans. It costs ~4.3 ms on `-C1 -n`, nearly the entire 4.1 ms literal
  scan. A standalone C micro-benchmark on the same data confirms a
  `memchr`-per-newline loop is ~4 ms and an 8-byte SWAR counter is ~5 ms
  (slower); only a SIMD (SSE2/AVX2) byte-count or avoiding counting can beat
  it materially.
- **Context construction still materializes two record stores and a second
  emission pass even for plain output.** `-C1 -n` runs:
  `process_file` (`:6056`) -> `sparse_collect_matched` (`:5299`) building a
  temporary `LineStore` of 7,421 matched lines -> `sparse_context_collect`
  (`:5672`) merging `GroupList` windows, re-walking matched/context lines
  with `line_bounds` and copying records into a second `LineStore`
  (28,816 records) -> `emit_store_output` (`:3701`) walking that store and
  calling `w_plain_line` per line. None of the record storage is needed for
  the plain `-C1 -n` output; it is retained from the generic color/`-o`/
  JSON/vimgrep record path.
- **Line numbers are computed even when `-n` is off.** `sparse_collect_matched`
  is invoked with `force_lineno=true` for every context search
  (`search.idk:6059`), so `-C1` without `-n` pays the full ~4.3 ms line-count
  cost and stores `lineno` on every record although the fast emitter
  (`context_plain_fast_eligible`, `:3659`) does not print it. That is why
  `-C1` is ~21 ms in both directions despite having no number formatting.
- **No bulk copy of contiguous plain context lines.** When `-n` is off, plain
  context output has no per-line prefix at all: a contiguous group window is
  literally a byte range of the source file. `doc/19` phase 3 uses this for
  invert (`emit_plain_invert_run`, one `w_bytes` per contiguous run), but the
  context emitter still calls `w_plain_line` 28,816 times.
- **Per-line writer overhead.** `w_plain_line` (`src/output/output.idk:246`)
  does a `w_reserve`, digit loop, `memcpy` and stream-threshold check per
  line; 28,816 calls cost ~1.6-2.3 ms, and each contiguous run could be
  reserved and flushed once.

## What upstream ripgrep does differently

Traced in `../ripgrep` (commit `496a9db`):

- The searcher emits `SinkMatch` / `SinkContext` events as it finds matches
  over the buffer; there is no per-file `LineStore` or pre-built context
  window store. In `crates/searcher/src/searcher/core.rs`:
  - `find_by_line_fast` (`:463-500`) finds the next matching candidate line
    with the literal prefilter regex (`find_candidate_line`), locates the line
    with `lines::locate`, and resumes at `line.end()`.
  - `match_by_line_fast` (`:367-411`) for each matched line first calls
    `after_context_by_line(buf, line.start())` for the previous match's
    remaining after-context, then `before_context_by_line(buf, line.start())`,
    then `sink_matched`. Because the next match line position is known before
    after-context is emitted, a line that matches is always emitted as a
    match, never retroactively as context.
  - `before_context_by_line` (`:226-261`) walks back `before_context - 1`
    lines with `lines::preceding` (a `memrchr` loop, `lines.rs:175-215`) and
    emits only the needed lines; `after_context_by_line` (`:262-296`) emits
    up to `after_context_left` lines before the next match or EOF.
  - `sink_break_context` (`:616-633`) emits the `--` separator only when
    `last_line_visited < start_of_line` (a real gap) and something was already
    sunk. Windows that touch or overlap produce contiguous output with no
    separator.
  - `count_lines` (`:648-658`) advances a single monotonic line-number cursor
    over the bytes between the last counted offset and the next emitted line
    using `lines::count`; line numbers for the current line are reused for
    before/after context lines that fall in the already-counted range.
- The standard printer (`crates/printer/src/standard.rs`) writes each event
  directly: `StandardImpl::sink` (`:945-958`) -> `sink_fast` (`:960-977`) ->
  `write_prelude` + `write_line` (`:1201-1226`), which writes the line number
  (`write_line_number`, `:1710-1725`) and line bytes into a block-buffered
  writer. There is no record dispatch, no second pass over materialized
  lines, and no per-line allocation.
- Thus rg pays one match scan, one monotonic newline-count pass for line
  numbers, and direct buffered writes for the ~28.8k output lines; this is
  what our single-pass design should mirror.

## Current implementation in this tree

- `process_file` (`src/search/search.idk:5769`) computes
  `will_sparse_ctx` at `:5965`; the `else if (will_sparse_ctx)` branch at
  `:6056` calls `sparse_collect_matched(..., force_lineno=true)` then
  `sparse_context_collect`, and the later emission branch calls
  `emit_store_output`.
- `sparse_collect_matched` (`:5299`) delegates to `sparse_collect_lit`
  (`:4841`) or `sparse_collect_req`. `sparse_collect_lit` scans with
  `mat_next`, locates each matched line with `mem_rfind_byte`/`mem_find_byte`,
  advances line numbers with `sparse_advance_lineno` (`:4808`, one `memchr`
  per newline), checks lazy binary via `st_line_has_nul` (`:4824`), and
  appends a `LineRec` per matched line (`need_spans` is false for the plain
  context case because `match_plain_fast_eligible` is true).
- `sparse_context_collect` (`:5672`) builds merged `[lineno-before,
  lineno+after]` groups in a `GroupList`, walks backward/forward around each
  group with `mem_rfind_byte`/`line_bounds` (`:2668`), appends records to the
  second `LineStore`, copies matched-line spans, and marks
  `ls.lines[gfirst].group_start = true`.
- `emit_store_output` (`:3701`) takes the direct `ls.sparse_ctx` branch when
  `ls.sparse_ctx` is set, iterates `group_start`-delimited windows, emits `--`
  separators, and uses `w_plain_line` when `context_plain_fast_eligible`
  (`:3659`) passes; otherwise it falls back to `emit_record` per line.
- `sparse_emit_plain_lit` (`:4937`) is the existing precedent for a direct
  literal scan emitter (doc/21 phase C): it scans with `mat_next`, keeps
  `cur_lstart`/`cur_lend` to avoid repeated line-bound work, advances line
  numbers monotonically with `sparse_advance_lineno`, checks
  `st_line_has_nul` before emitting a line, and calls `w_plain_line` directly
  without a `LineStore`.
- `output.idk` provides `w_reserve` (`:85`), streaming flush
  (`w_stream_pending`, `:135`), `w_bytes` (`:148`) and `w_plain_line`
  (`:246`). `w_plain_line` already writes `lineno + sep + content + '\n'`
  with one reserve; it still pays a function call, digit loop and reserve/
  threshold check per line.

## Phase A — Direct single-pass plain context emitter (literal paths)

Add `sparse_emit_plain_ctx_lit` in `src/search/search.idk`, modeled on
`sparse_emit_plain_lit` but emitting matched lines and their `-A/-B/-C`
context windows in one pass with no `LineStore`, no `GroupList` and no
second emission loop. Gate it in the `will_sparse_ctx` dispatch (and extend
`context_plain_fast_eligible` eligibility where needed) for the same plain
conditions as doc/20 phase C: `st.m.lit_fast`, no color, no
heading/filename, default field/context separators, no column/byte-offset/
vimgrep/replace/`-o`/invert/JSON/trim/max-columns/`--null-data`/`--crlf`.

Algorithm:

1. Iterate `mat_next` over `src[0..len]`, grouping consecutive matches on the
   same line (same `lstart..cur_lend`) so a matched line is emitted once and
   `count_matches` still counts every match.
2. For each new matched line: compute `lstart` with `mem_rfind_byte` over
   `src[0..sp.start]`, `delim_idx` with `mem_find_byte` from `sp.start`,
   content length, and (only when `st.line_number` is set) advance `line_no`
   with `sparse_advance_lineno`. Call `st_line_has_nul(st, src, lstart,
   delim_idx)` before emitting; on NUL stop without printing that line,
   mirroring `sparse_emit_plain_lit`/`sparse_collect_lit` behavior (prior
   emitted lines stay, `process_file` then emits the binary message).
3. Emit the gap between the previous matched line end (`prev_lend`) and the
   current line start as context lines:
   - Let `g` be the number of gap lines (from line-number arithmetic when
     `st.line_number`, otherwise by walking newlines only as needed).
   - Emit the first `min(g, after)` gap lines as after-context of the
     previous match, then if unprinted lines remain between that prefix and
     the before-context suffix, emit `--` (when `st.any_group_printed &
     st.separators_active`), then emit the last `min(remaining_g, before)`
     lines as before-context of the current match. When the `after` prefix and
     `before` suffix touch/overlap (`g <= after + before`), emit the whole gap
     contiguously with no separator.
   - For the first match there is no previous group: only walk back `before`
     lines from `lstart` (clamped at offset 0 / line 1) and emit them as
     context, with no leading `--`.
   - Context lines are always lines with no match (any matching line is
     consumed as a matched line by step 1), so they are emitted with the
     context separator `'-'` and line numbers `line_no - k`.
4. Emit the matched line with separator `':'`, set `st.any_group_printed =
   true`, remember `prev_lend`/`prev_lineno`/remaining after-context window.
5. After the scan loop ends, emit any remaining after-context lines from the
   last match up to EOF (clamped at end of file, handling a final unterminated
   line), with no trailing separator.
6. Set `*cl`, `*cm`, `*fm` with the same semantics as
   `sparse_context_collect` (counts unaffected by context lines; `-c` counts
   matched lines, `--count-matches` counts matches), and keep
   `st.any_group_printed` timing identical to `emit_store_output` so parallel
   ordered flushing and cross-file `--` separators are unchanged.
7. When `st.line_number` is false, skip `sparse_advance_lineno` and all line
   after next steps entirely; context/line boundaries come only from
   `memrchr`/`memchr` offsets (this alone removes the ~4.3 ms line-count cost
   from `-C1` without `-n`).

Edge behavior to preserve exactly: overlapping/adjacent `-C1` windows and
`-A2 -B2` overlaps; context clipped at line 1 and EOF; multiple matches on
one line; `-A`/`-B` only combinations; final line without trailing newline
(out_term still adds `\n`); empty file/no matches (no output, `fm=false`);
`--` separator placement vs rg; `--stats` counters/`count_bytes`.

Expected effect: eliminates temporary `LineStore`, `GroupList`, second
`LineStore` (28,816 records) and the emission pass. With `-n` the remaining
cost is match scan (~4.1 ms) + line counting (~4.3 ms) + direct emission;
without `-n` line counting disappears. Targets: `-C1 -n` ~13-14 ms (parity or
better than rg ~13.5 ms), `-C1` ~8-10 ms (faster than rg ~11 ms).

## Phase B — Bulk window writes and batched line-number writer

Reduce per-line output overhead in the direct emitter and add reusable writer
helpers in `src/output/output.idk`:

1. **No-line-number bulk copy.** Plain no-`-n` output has no prefixes: a
   contiguous context/matched window is source bytes verbatim, including line
   terminators. Emit each contiguous run with one `w_bytes` call (analogous to
   `emit_plain_invert_run`, `search.idk:5376`). A group window (`before` +
   matched + `after` lines) is one contiguous range; after/before ranges
   separated by a skipped gap remain separate runs with `--` between them.
   Only an unterminated final line needs the `w_plain_line` fallback so the
   terminating `\n` is added. This turns ~28.8k per-line calls into ~7.4k
   range writes (or fewer).
2. **Batched line-number writer.** Add a helper such as
   `w_plain_lines(Writer*, byte* src, int start, int end, int first_lineno,
   bool has_lineno, byte sep)` that writes a contiguous run of source lines
   with one `w_reserve` for the whole run (or a bounded chunk so the 64 KiB
   streaming threshold is respected), formats each line number into the
   reserved buffer, copies line content, and performs one
   `w_stream_pending` check per chunk instead of per line. Keep
   `count_bytes`/`counted` accounting and the default `\n` terminator;
   fall back to `w_plain_line` for an unterminated final line. Call it once
   per context run (`'-'`) and once per matched line/window (`':'`), and keep
   `w_plain_line` for other callers.
3. Reuse the same helper in `context_plain_fast_eligible` non-sparse context
   output if straightforward (optional; benchmark path is sparse).

Expected effect: removes per-line reserve/threshold overhead (~0.5-1.5 ms on
`-C1 -n`) and makes the no-`-n` path essentially scan + range copy.
Combined with Phase A, target `-C1 -n` at ~12-13 ms and `-C1` at ~7-9 ms.

## Phase C — Fast newline counting (SIMD whole-block counter)

The remaining `-n` cost is `sparse_advance_lineno`'s one `memchr` call per
newline (~4.3 ms on `context_big`). A C check on the same 35 MiB data shows a
per-newline `memchr` loop (~4 ms) is faster than 8-byte SWAR (~5 ms), so a
real win needs a wider compare/count kernel.

1. Add a `mem_count_byte(byte* buf, int len, byte ch) -> int` helper in
   `src/io/buffer.idk` (or next to `sparse_advance_lineno`), with:
   - an SSE2/AVX2 block path using inline `asm` in IDEKA (the language
     supports `asm { ... } : outputs : inputs : clobbers;` and exposes
     `has_sse2`/`has_avx2`/`has_popcnt` CPU feature predicates; see
     `<IDEKA checkout>/docs/Specs/language_specification.md` around the
     `Unsafe.ASM`/CPU feature sections): load 16/32 bytes, compare equal to
     the delimiter broadcast, `pmovmskb`/popcount (or a 16-bit mask popcount
     table), accumulate, handle unaligned head/tail bytes;
   - a scalar `memchr` loop fallback (current behavior) when the CPU
     feature is absent or the length is tiny.
2. Verify the helper against the current loop over exhaustive offsets, lengths
   around block boundaries (0,1,7,8,15,16,31,32,33,63,64,65536), embedded
   NULs/CR/LF/`--null-data` delimiters, and both mmap and copied buffers in
   unit tests.
3. Replace the per-newline `memchr` loop inside `sparse_advance_lineno`
   (`search.idk:4808`) with one `mem_count_byte(src + *counted, target -
   *counted, delim)` call and add the count to `*lineno` (still O(1) calls per
   matched line instead of ~53). The same helper can replace per-newline
   counting in other scanners (`sparse_collect_lit`, candidate paths) if they
   call `sparse_advance_lineno`.
4. If inline asm proves impractical for the compiler, alternative: prototype
   a fused literal-scan + newline-count loop over bounded blocks (e.g. 64 KiB
   blocks held in L1/L2) or use libc `memchr` to locate block boundaries and
   count in a single pass; keep the fallback path for correctness. Do not
   replace correctness-dependent `memchr` searches with a slower scalar loop.

Expected effect: reduce line counting from ~4.3 ms to ~1-1.5 ms for 35 MiB on
this AVX2 host; `-C1 -n` target ~9-11 ms (0.7-0.8x rg's ~13.5 ms). If inline
asm is unavailable, Phase A+B alone should still reach rg parity (~13-14 ms).

## Phase D — Generic sparse context path cleanup and coverage

After the plain fast path, remove redundant work from the generic path and
verify all fallbacks:

1. **Drop the temporary `LineStore` for non-plain context.** `process_file`
   currently runs `sparse_collect_matched` into `tmp` then
   `sparse_context_collect` expands windows into `ls`. For the generic path
   (color, `-o`, heading/filename, vimgrep, column, CRLF/`--null-data`, JSON
   excluded), build context windows directly during the match scan or expand
   windows in one pass without materializing `tmp` first; keep spans for
   matched lines only when `emit_record`/color/`-o`/vimgrep need them. This
   removes one store (7,421 records in the bench case) and one pass for
   complex option combinations and tree context searches.
2. **Direct record-free emission for window records** where output only needs
   line text and line numbers (e.g. `--heading` single-file, plain multi-file
   with filename prefix): emit directly from the window walk with the writer
   helper from Phase B rather than building 28,816 `LineRec`s; fall back to
   `LineStore` for color/spans/replace/JSON/multiline.
3. **Extend direct emission to candidate-regex context** if measurement shows
   a gap: add `sparse_emit_plain_ctx_req` using `mat_cand_find` candidate lines
   and `mat_has_match`/`mat_next` verification, mirroring doc/22's
   `sparse_emit_plain_req`; keep literal path first.
4. **Binary/lazy-NUL parity check.** Ensure the direct emitter calls
   `st_line_has_nul` on every emitted line (matched and context) in the same
   order as the record path, and that stopping on a NUL produces the same
   prior-line-plus-binary-message behavior as `sparse_emit_plain_lit`
   (doc/22 phase C). Add differential cases with late NULs on matched,
   context, and non-matching lines.
5. **Tests and measurements.** Add `doc23_*` manifest cases for plain/`-n`,
   `-A`/`-B`/`-C` combinations, adjacent matches, overlapping windows,
   start/end clipping, no trailing newline, empty file/no matches, multiple
   matches per line, `-F` multi-literal, candidate-regex context, color/
   heading/multi-file/`--stats`/replace/JSON/`-o`/vimgrep/CRLF/null-data
   fallbacks, and lazy-binary late NUL cases. Add unit checks for
   `mem_count_byte` and the batched writer, and cmp output against `rg -j1`
   on `bigfile.txt` for the benchmark command.

Expected effect: non-plain context paths lose the duplicate intermediate
store and record materialization; benchmark target remains governed by
Phases A-C (target `context_big` ratio < 1.0, ideally ~0.7-0.85x).

## Files likely touched

- `src/search/search.idk`: new `sparse_emit_plain_ctx_lit`/`req`, context-gap
  emission helpers, `sparse_advance_lineno`, `process_file` dispatch,
  `sparse_context_collect`, `emit_store_output`.
- `src/output/output.idk`: `w_plain_lines`/batched range writer helper.
- `src/io/buffer.idk`: `mem_count_byte` if the SIMD counter lives there.
- `tests/differential/manifest.jsonl`: `doc23_*` cases.
- `tests/unit/` (output/buffer/search unit checks for the new helpers).
- `scripts/bench.sh` unchanged; `doc/performance.md` results/gaps updated.
- `doc/00-index.md`, `README.md` plan link.

## Risks and correctness constraints

- Context group merging and `--` separator placement must match `rg` byte for
  byte: adjacent/overlapping windows, `-A`/`-B`-only combinations, gaps larger
  than `before+after`, first/last group, multiple files and headings.
- Matched lines that are also inside a neighboring match's context must be
  emitted as matched lines (`:`), never as context (`-`); the delayed
  after-context scheme (emit gap only when the next match line is known) is
  required to avoid retroactive output.
- Binary/lazy-NUL detection must stop at the same line and leave the same
  already-emitted prefix as the current behavior; do not emit a NUL line.
- Preserve exact output for CRLF, `--null-data`, unterminated final lines,
  `--trim`, `--max-columns`, custom separators, `--heading`,
  `show_filename`, color, `-o`, replacement, JSON, multiline, `-m`, `-q`,
  `-v`, `--passthru` by keeping them on the existing generic paths.
- Keep `st.any_group_printed`, `st.separators_active`, byte counters,
  `*cl`/`*cm`/`*fm`, stats and parallel ordered-flush behavior identical.
- Line-number arithmetic for context lines must be integer-exact (no
  off-by-one) at file start (line 1) and EOF; use the monotonic line counter,
  not independent recounts.
- Do not add a SWAR-only newline counter expecting a win: measured SWAR is
  slower than the current `memchr` loop; use SIMD or avoid counting.

## Acceptance

- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass, and
  `context_big` improves to below 1.0x rg (target ~0.7-0.85x; no worse than
  1.0x), without regressing other workloads beyond noise.
- Targeted probes (20-30 alternating warm runs, stdout to `/dev/null`):
  `-C1 -n`, `-C1`, `-A1 -n`, `-B1 -n`, `-n`, `-c` on `bigfile.txt` all at or
  below rg; `-C1 -n` output `cmp`-identical to `rg -j1`.
- `bash scripts/test.sh`: all unit/integration suites pass, including new
  `mem_count_byte` and writer tests and manifest `doc23_*` cases.
- `python3 scripts/differential.py --suite all`: all current cases pass
  (1123/1123 baseline) plus the new cases; same against `dist/rg` after
  `bash scripts/release.sh`.
- Record measured before/after numbers in `doc/performance.md` (current
  comparison table and "Remaining performance gaps") and append completion
  records for each phase below.

## Tracking

| Phase | Status | Main change | Expected benchmark impact |
|---|---|---|---|
| A | implemented | Direct single-pass plain context emitter for literal and candidate-regex paths; skip line counting when `-n` is off | removes tmp/ls stores, GroupList and emission pass; `-C1 -n` ~13-14 ms, `-C1` ~8-10 ms |
| B | implemented | Bulk window `w_bytes` for no-`-n` output and batched line-number writer | removes per-line reserve/stream overhead; `-C1 -n` ~12-13 ms, `-C1` ~7-9 ms |
| C | implemented | AVX2/SSE2 newline counter plus fused single-literal sentinel+newline scan | line counting ~4.3 -> ~1-1.5 ms; measured `-C1 -n` ~0.7x rg |
| D | partial | Generic-path tmp LineStore removal and record-free emission for non-plain modes deferred; candidate-regex context direct path, lazy-NUL parity, tests and measurements implemented | lowers complex-context costs; benchmark target met by A-C |

## Completion records

### Phase A — direct single-pass plain context emitter

Implementing Phase A and the associated helpers:

- `src/search/search.idk`: added `sparse_emit_plain_ctx_lit`, which scans
  matches once and emits matched lines plus `-A/-B/-C` windows directly with no
  `LineStore`, `GroupList` or second emission pass. It uses `ctx_walk_back`/
  `ctx_walk_fwd` for offset-only context walking, delays after-context until the
  next matched line is known, emits `--` only for real unprinted gaps, handles
  start/EOF clipping and final unterminated lines, and keeps `count_lines`/
  `count_matches`/`file_match`/`any_group_printed` semantics. It also supports
  candidate-regex lines via `mat_cand_find` + `mat_has_match`/`mat_next`
  (Phase D item 3).
- `src/search/search.idk`: `sparse_ctx_direct_eligible` gates the direct path
  on the plain context conditions (normal mode, no color/heading/filename/
  column/vimgrep/replace/`-o`/JSON/trim/max-columns/null-data/crlf, not quiet,
  non-binary), and `process_file` dispatches it instead of the temporary
  matched-line store + `sparse_context_collect` path.
- With `-n` off, `emit_plain_ctx_range` and `PlainCtxRun` coalesce contiguous
  matched/context windows into one raw `w_bytes` run (`--` splits runs), with
  the unterminated final-line fallback. With `-n` on, the batched
  `w_plain_lines` writer is used.
- `-C1 -n needle_token bigfile.txt` output is `cmp`-identical to `rg -j1`.
  Starting probes on this host: `-C1 -n` rg 14.04 vs ours 29.27 ms (2.09x),
  `-C1` rg 12.33 vs ours 25.47 ms (2.07x). Before the fused scan, the direct
  emitter alone had already brought the measured gap to ~1.2x; after the
  Phase C fused scan the final 25-run probe was `-C1 -n` rg 16.13 vs ours
  11.12 ms (0.69x), `-C1` rg 12.89 vs ours 9.91 ms (0.77x), `-A1 -n` 12.85 vs
  9.27 ms (0.72x), `-B1 -n` 12.80 vs 9.26 ms (0.72x), and `-n` 13.80 vs
  12.14 ms (0.88x).

### Phase B — bulk window writes and batched line-number writer

- `src/output/output.idk`: added `w_plain_lines(Writer*, byte* src, int start,
  int end, int first_lineno, bool has_lineno, byte sep)`, which formats line
  numbers into the writer buffer with an inline capacity check (one
  `w_reserve` only when needed), copies line content, appends the terminator,
  updates `count_bytes`/`counted` and honors the bounded streaming threshold.
  `w_plain_line` remains for other callers.
- `src/search/search.idk`: no-`-n` direct context output accumulates contiguous
  plain windows in `PlainCtxRun` and flushes each run with one `w_bytes`;
  `ctx_emit_sep` flushes before emitting `--`. Contiguous matched/after/before
  ranges merge into the same run. An unterminated final line still goes
  through `w_plain_line` so the terminating `\n` is added.
- Added `w_plain_lines` unit coverage in `tests/unit/output_test.idk`
  (line-number prefixes, separators, no-prefix bulk form, empty range, byte
  counting). Output remains byte-identical to `rg -j1`.

### Phase C — fast newline counting

- `src/io/buffer.idk`: added `mem_count_byte` (AVX2+POPCNT 32-byte compare loop
  with SSE2 bit-loop and memchr fallbacks), `mem_scan_sentinel_nl`/
  `mem_scan_sentinel_only` (one shared 32-byte load comparing newline and
  sentinel bytes with `vpmovmskb` + `popcnt`, scalar tail), and `mem_eq_n`.
  The inline asm uses named local labels (iasm does not accept numeric local
  labels or SIB indexed addressing in this position) and an explicit
  `vzeroupper` on both exits.
- `src/search/search.idk`: `sparse_advance_lineno` now calls `mem_count_byte`
  once per gap instead of one `memchr` per newline. For the plain context path,
  `FusedLitCtx` adds a fused single-literal sentinel scan: it picks the rarest
  literal byte in a 4 KiB sample, scans sentinel hits while counting newlines
  in the same pass, verifies the full literal, and yields the same
  non-overlapping leftmost matches plus exact match line numbers. Dense
  sentinels, multi-literal sets and embedded-newline literals fall back to
  `mat_next` + `sparse_advance_lineno`. Standalone `mem_count_byte` measured
  ~3.8 ms (SSE2) / ~3.1 ms (AVX2) per 35 MiB pass; the fused scan also replaces
  the separate `memmem` pass for single-literal context searches, which is
  what produced the measured ~0.7x `-C1 -n` ratio.
- Added exhaustive sliding-offset and block-boundary unit checks for
  `mem_count_byte`, `mem_scan_sentinel_nl`, `mem_scan_sentinel_only` and
  `mem_eq_n` in `tests/unit/buffer_reader_test.idk`.
- `bash scripts/bench.sh --reps 5 --gate`: all 16 gates pass; `context_big`
  measured rg 21 ms vs ours 14 ms (0.66x), RSS 40,328 vs 36,640 KiB.

### Phase D — generic sparse context path cleanup and coverage

Implemented items 3-5; items 1-2 are documented as remaining work:

- **D3 candidate-regex context (implemented):** the direct plain context
  emitter handles candidate-regex patterns through `mat_cand_find`,
  `mat_has_match`/`mat_next` line verification, match counting and the same
  context-gap/emission logic; literal/whole-buffer patterns use the fused or
  `mat_next` scans. `context_plain_fast_eligible` + `sparse_ctx_direct_eligible`
  now gate both paths.
- **D4 binary/lazy-NUL parity (implemented):** `process_file` enables lazy
  mmap probing for direct plain context searches when the first 64 KiB has no
  NUL. `emit_plain_ctx_range` searches each emitted range for NUL only while
  `lazy_bin` is set, stops before the NUL line (emitting prior lines and
  flushing any pending raw run), and records `file_binary`/`file_bin_off` so
  the existing binary-message early return replaces the NUL and remaining
  lines. Context-gap abort ordering matches `rg` (`--` is suppressed when the
  separator precedes a NUL in the first gap line, etc.); `--stats` binary
  bytes-searched parity for >64 KiB lazy matches remains pre-existing and is
  not covered by a new stats case. Added 12 late-NUL differential cases
  (NUL on matched/context/non-matching lines across `-C1/-A1/-B1` and `-n`).
- **D5 tests/measurements (implemented):** added 121 `doc23_*` manifest cases
  covering plain/`-n`, all `-A/-B/-C` combinations, adjacent matches,
  overlapping/clipped windows, no trailing newline, empty/no-match, multiple
  matches per line, `-F` multi-literal, candidate-regex context, color/heading/
  multi-file/`--stats`/replace/JSON/`-o`/vimgrep/CRLF/null-data fallbacks and
  lazy-NUL cases. Added `stream-context-n`/`stream-context-ab` large-file
  parallel checks in `tests/integration/parallel_diff.py`. Verification:
  `bash scripts/test.sh` passes (unit suites, `parallel_diff` 318/318,
  differential core 1189/1189, compressed 40/40); `bash scripts/release.sh`
  followed by `python3 scripts/differential.py --binary "$PWD/dist/rg"
  --suite all` passes 1244/1244; `bash scripts/bench.sh --reps 5 --gate` passes
  all 16 gates; `cmp` of `-j1 -C1 -n needle_token bigfile.txt` against
  `rg -j1` is byte-identical.
- **Remaining D1/D2 (deferred):** the generic (non-plain) record path still
  builds the temporary matched-line `LineStore` and the second window
  `LineStore`, and non-plain modes still emit via `LineRecord`. Dropping the
  temporary store and adding record-free window emission for color/heading/
  filename/column/CRLF/etc. are left as follow-ups; they were not required for
  the benchmark target and would need their own output-parity pass across the
  generic option matrix.
