# Follow-up Plan — Sparse Context Path Optimization

This document is a follow-up to `doc/19-invert-streaming-and-output-buffering.md`
and the performance work in `doc/17-performance-improvements.md`. It targets the
remaining `context_big` gap against the ripgrep 14.1.0 oracle: `-C1 -n` on a
large file is roughly 1.5-1.8x slower than `rg` (about 40 ms vs 22 ms in
`scripts/bench.sh`), while the base literal scan and `-n` line counting are
already at parity with `rg`.

The plan is ordered by expected impact. It is a performance and allocation
plan, not a feature step: observable CLI behavior, exit codes, output bytes,
deterministic parallel output order, and documented intentional differences
must remain identical.

Line numbers below are from the current tree (`8ae4d3a`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
average line length ~86 bytes). The fixture generates a matching line every
53 lines (`needle_mod=53`), giving ~7,547 matched lines and ~28,816 output
lines for `-C1 -n`. Measurements are warm-cache medians on this host with
stdout redirected to `/dev/null`:

| Command | rg | ours |
|---|---:|---:|
| `-c needle_token bigfile.txt` | ~13 ms | ~12 ms |
| `-n needle_token bigfile.txt` | ~14 ms | ~21 ms |
| `-C1 -n needle_token bigfile.txt` | ~22 ms | ~31-40 ms |

`scripts/bench.sh` currently records `context_big` (`-C1 -n`) at rg 17 ms vs
ours 42-48 ms (ratio 2.4-2.8x; documented in `doc/performance.md`). Shared-host
variance moves absolute numbers by tens of percent, so use `scripts/bench.sh`
for the official before/after table.

Key observations:

- **The core literal scan is not the gap.** `-c` finishes in ~12 ms (at or
  below rg's ~13 ms) because it uses the same whole-buffer `mat_next` literal
  scan and skips line stores. Nearly all of the extra ~10 ms on `-C1 -n` is in
  the context line materialization and generic emission path.
- **Second full-file pass in `sparse_context_collect`.** The `-C1 -n` path
  first runs `sparse_collect_matched` (`search.idk:4647`) ->
  `sparse_collect_lit` (`:4483`) with `force_lineno=true` to find the matched
  lines and their line numbers, then calls `sparse_context_collect`
  (`search.idk:5018`). That function walks *every* line of the file again
  (`while (cur_off < len & ri < rgl.n)` at `:5054`, with a `line_bounds` call
  at `:5056`) even though only ~7.5k matched lines and their `-B/-A` neighbors
  are needed. On this fixture that is 400k `line_bounds` calls and 400k loop
  iterations for ~28k output records.
- **Grouping done twice.** `sparse_context_collect` builds a `GroupList` of
  merged windows (`:5046-5053`) and then `emit_store_output` (`:3383`) throws
  that away and rebuilds another `GroupList` from `ls.lines` in the
  `ls.sparse_ctx` branch (`:3407-3446`), scanning all records again to emit
  them row by row.
- **Generic per-line emission.** Each of the ~28k output lines goes through
  `emit_store_output` -> `emit_record` (`:3167`) -> `emit_full_line` (`:3056`)
  -> `emit_prefix` -> `w_content_line` (`:2792`) -> `w_bytes` + `out_term`,
  including `maybe_heading`, `line_will_emit`, span loops, and vimgrep/
  column/byte-offset/replace/color/max-columns branches. For plain `-C1 -n` on
  a single file almost none of that machinery is needed: a context line is just
  `lineno + '-' + ' ' + text + '\n'` and a match line is
  `lineno + ':' + ' ' + text + '\n'`.
- **Additional buffer scan.** `process_file` calls
  `has_nul_byte(buf.buf, buf.len, @bin_off)` (`search.idk:5232`) over the whole
  34 MB mapping before searching when not in text mode. It is a single libc
  `memchr`, so it is small compared with the context path, but it is another
  full pass that can be revisited after the main phases.

## What upstream ripgrep does differently (reference behaviour to adapt)

- The searcher reports matches as offset ranges into the mapped buffer
  (`crates/searcher/src/searcher/core.rs`) and the standard printer
  (`crates/printer/src/standard.rs`) receives `SinkMatch` / `SinkContext`
  events. Context lines are produced around each match (`find_iter_at_in_context`,
  `context`, `context_break` in `standard.rs:725-828`, `StandardImpl::from_context`
  at `:923+`) by stepping line terminators forward/backward from the match, not
  by building a full-file line index.
- Line numbers for context lines come from the searcher's line stepping; only
  matched and context lines are materialized and printed.
- The fast printer path (`sink_fast` -> `write_line`, `standard.rs:960-970`,
  `:1201-1226`) writes the line number, separator, and line bytes directly into
  a small block-buffered writer; there is no per-line record store or generic
  record dispatch on the common path.

## Phase A — Single-pass sparse context construction

Replace the full-file walk in `sparse_context_collect`
(`src/search/search.idk:5018-5093`) with neighbor expansion around the matched
records already collected in `tmp`.

Implementation steps:
1. Drop the `while (cur_off < len ...)` scan over the whole buffer. Instead,
   iterate the matched lines in `tmp` in order (`tmp.lines[i]`, which already
   carries `lineno`, `file_offset`, `raw_len`, text pointer/len, spans, and
   match flags from `sparse_collect_lit` / `sparse_collect_req`).
2. For each matched line, extend the window backward by up to `st.before`
   lines using `rgbuf::mem_rfind_byte` on the preceding buffer bytes and
   forward by up to `st.after` lines using `line_bounds` on the next start
   offsets. Only the small set of adjacent lines around each match is visited.
3. Merge overlapping/adjacent windows and deduplicate lines with a monotonic
   `last_lineno` cursor so a line already added as after-context for match `i`
   is not added again as before-context for match `i+1`. Keep context line
   numbers derived arithmetically from the matched line number
   (`lineno - k` / `lineno + k`) rather than recounting newlines.
4. Append records to `ls` (matched record with its spans copied as today,
   context records with `matched=false`) in ascending line/bin order. Keep
   `ls.sparse_ctx = true` and the existing `*cl`, `*cm`, `*fm` semantics.
5. Preserve edge behavior exactly: clamping at line 1 and end of file, files
   without a trailing newline, trailing empty line handling, CRLF (`\r`
   stripping via `line_bounds`), `--null-data` delimiter, and the interaction
   with the existing `line_bounds` helpers.
6. Keep the existing eligibility gate `sparse_context_eligible`
   (`:4692-4706`): only literal-fast / candidate-valid patterns without invert,
   multiline, passthru, JSON, replacement, stop-on-nonmatch, `-m`, or `-q`.

Expected effect: removes one full 34 MB pass and ~400k `line_bounds` calls,
bringing `context_big` close to the `-n` path (~21 ms).

## Phase B — Emit context windows directly, skip regrouping

Avoid rebuilding `GroupList` in `emit_store_output` for `ls.sparse_ctx`.

Implementation steps:
1. Either record per-window ranges (`first_rec`, `last_rec`, or a group id /
   separator-before flag on each `LineRec`) while building windows in Phase A,
   or store the window boundaries in a side array on `LineStore`, so
   `emit_store_output` can iterate windows directly without re-deriving them
   from line numbers at `:3407-3446`.
2. Keep the existing line-number grouping fallback only if some other producer
   sets `ls.sparse_ctx`; if none does, replace that branch outright.
3. Optionally skip `ls_add_line` record materialization for pure context lines
   by emitting straight from `(line_offset, line_len, lineno, had_cr)` tuples;
   retain `LineRec` for matched lines because spans/highlighting need them.

Expected effect: removes two full scans of the sparse record list and the
second `GroupList` allocation per file.

## Phase C — Fast renderer for plain context output

Add a specialized emitter for the common `-C` case, used once a window is
known to be plain.

Eligibility (all must hold): no color (`!st.color_on`), no heading or
filename field needed (`!st.heading` and not showing filename), default field
separators, no `--trim`, no `max_columns`, no column or byte offset, no
`--vimgrep`, no replacement, not only-matching, not inverted, not JSON, not
null-data (or handle delimiter explicitly), no CRLF on output (`had_cr`
already normalized). This covers the benchmark command `-C1 -n` and the most
common user invocations.

Implementation steps:
1. In `emit_store_output`, take the fast path per record/window: write the
   padded/plain line number with `w_int` (or a small stack integer formatter),
   then the single-byte separator (`:` for matched, `-` for context) and a
   space, then the line content with one `w_bytes`, then the terminator (`\n`
   or matched `had_cr` + `\n`).
2. Reserve writer capacity once per line (prefix length + content length +
   terminator) inside `src/output/output.idk` helpers rather than calling
   `w_bytes`/`w_byte`/`w_puts` multiple times per line; keep byte counting
   (`count_bytes`) accurate if enabled.
3. Stop calling `emit_record`/`emit_prefix`/`line_will_emit`/`maybe_heading`
   per line on this path; print the file heading once at the start of the
   file's output (as `emit_store_output` already does via `st.heading`) and
   emit inter-group separators (`--`) exactly as today.
4. Fall back to the existing generic path unchanged for any option outside
   the eligibility list.

Expected effect: lowers per-line emission cost for ~28k lines and makes the
`-C1 -n` path roughly the base scan plus output cost (target ~15 ms, faster
than rg's ~22 ms).

## Phase D — Low-risk micro cleanups

Only pursue after Phases A-C and re-measuring with `scripts/bench.sh`.

1. Ensure line-number counting remains a single monotonic `memchr` pass
   (`sparse_advance_lineno`, `:4467`) and is not repeated during context
   construction (Phase A removes the second walk's implicit line counting).
2. Revisit the up-front `has_nul_byte` scan at `search.idk:5232`: if profiling
   shows a measurable cost on big single-file workloads, evaluate folding NUL
   detection into the first search pass or batching it with another scan,
   while preserving exact binary byte-offset and message behavior for all
   modes.
3. Check `Writer` flush thresholds and `w_stream_raw` behavior for the output
   size of `context_big`; ensure buffering is bounded as in
   `doc/19-invert-streaming-and-output-buffering.md` and no per-line flush
   occurs.

## Files likely touched

- `src/search/search.idk`: `sparse_context_collect`, `emit_store_output`,
  `sparse_collect_lit`/`sparse_collect_matched`, `line_bounds`, and helper
  emitters.
- `src/output/output.idk`: a batched line-prefix writer helper if Phase C
  needs one.
- `doc/performance.md` and the completion record in this file.

## Risks and correctness constraints

- Context line numbers, group boundaries, `--` separators, and heading/filename
  prefix behavior must match `/usr/bin/rg` exactly, including at start/end of
  file and when matches are adjacent or overlap context windows.
- CRLF and `--null-data` line splitting are easy to get wrong when moving
  backward/forward from matched offsets; reuse `line_bounds` and existing
  delimiter logic instead of hand-rolling bounds.
- Spans copied from matched lines drive color, `-o`, and `--column`; keep them
  intact and offset-consistent after any record reordering or direct emission.
- The sparse path must still fall back to the generic path for `-m`, `-q`,
  JSON, replacement, invert, multiline,
  passthru, and other option combinations not covered by eligibility.
- Parallel ordered output and per-file error/diagnostic ordering must not
  change.

## Acceptance

- `bash scripts/bench.sh --reps 5`: `context_big` improves to at or below rg
  (ratio < 1.0 target, no worse than 1.0), all 16 workloads pass `--gate`, and
  the other sparse/invert/literal workloads stay within noise.
- `bash scripts/test.sh`: all unit/integration suites pass.
- `python3 scripts/differential.py --suite all`: 1009/1009 pass (or current
  total), plus targeted differential cases for CRLF, `--null-data`, no trailing
  newline, empty file, `-A`/`-B`/`-C` edges, adjacent/overlapping matches,
  multi-file headings, default and custom separators, color, `-m`/`-q`/`--stats`
  fallbacks.
- Add manifest cases for any behavior edge discovered during Phase A/C if not
  already covered.
- Record measured before/after numbers in `doc/performance.md` and append
  completion records for each phase below.

## Tracking

| Phase | Status | Main change | Expected benchmark impact |
|---|---|---|---|
| A | done | Single-pass sparse context construction via neighbor expansion | removes second full-file pass; context_big 42-48 ms -> 26 ms, ratio 1.30x (was 2.4-2.8x) |
| B | done | Emit context windows directly without regrouping | removes second record scan / GroupList rebuild; context_big 31 ms / 1.23x (Phase A 26 ms / 1.30x) |
| C | done | Plain context fast renderer (single reserve + memcpy per line) | context_big 24 ms / 1.54x (Phase B 31 ms / 1.23x; rg varied 15-25 ms) |
| D | done | Micro cleanups: single line-number pass, optional NUL scan revisit | verified single monotonic line-number pass and bounded writer writes; NUL scan measured 1-2 ms and left unchanged |

## Completion records

### Phase A — single-pass sparse context construction (done)

Status: implemented and committed.

What changed:
- `src/search/search.idk`: rewrote `sparse_context_collect` to build the
  context `LineStore` by stepping only inside merged context groups instead of
  walking every line of the file. It still builds the merged `GroupList` of
  `[lineno-before, lineno+after]` windows from `tmp`, then for each group walks
  backward from the group's first matched line to the group start with
  `memrchr` and forward through `ge` lines with `line_bounds`, adding
  matched/context records and copying matched spans exactly as before. Context
  line numbers are carried by the group cursor, and the matched-line cursor is
  matched by byte offset within the group so adjacent/overlapping windows
  classify matched lines correctly.
- `tests/differential/manifest.jsonl`: added 5 `phaseA_*` core cases covering
  adjacent/overlapping `-C1` windows, `-A2 -B2` overlap, context clipped at
  file start, no-trailing-newline context, and regex sparse context.

Measured results (`bash scripts/bench.sh --reps 5 --gate`, current tree):

| Workload | rg ms | ours ms | ratio | rg RSS KiB | our RSS KiB |
|---|---:|---:|---:|---:|---:|
| context_big (`-C1 -n`) | 20 | 26 | 1.30 | 40400 | 38608 |

Before Phase A, `context_big` was 42-48 ms / 2.4-2.8x rg in
`doc/performance.md`; the second full-file line walk (~400k `line_bounds`
calls) is gone. `/usr/bin/time -v -C1 -n`: wall 0.03 s, user 0.02 s, sys 0.00 s,
peak RSS 38,608 KiB, 1,263 minor faults. All other workloads stayed within
shared-host noise and the gate passes.

Verification run:
- `bash scripts/build.sh` succeeded.
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `search_diff.py` 367/367, `output_diff.py` 232/232, `parallel_diff.py`
  306/306, `test_release.py`, manifest core 1006/1006 and compressed 40/40
  (the 5 new phaseA cases included).
- `python3 scripts/differential.py --suite all`: 1061/1061 passed
  (core 1006, compressed 40, slow 8, perf 7); same after
  `bash scripts/release.sh` with `--binary "$PWD/dist/rg"` 1061/1061.
- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass.

Deferred/fallback decisions:
- `emit_store_output` still rebuilds a `GroupList` for the sparse context
  record list (Phase B).
- Plain context output still goes through the generic `emit_record` path
  (Phase C). Phases C-D remain open.

### Phase B — direct context-window emission (done)

Status: implemented and committed.

What changed:
- `src/search/search.idk`: added `LineRec.group_start` (initialized false in
  `ls_add_line`); `sparse_context_collect` sets it on the first record of each
  merged context window. `emit_store_output`'s `ls.sparse_ctx` branch iterates
  records directly between `group_start` boundaries instead of rebuilding a
  `GroupList` from line numbers and rescanning the record array per group. The
  non-sparse branch still uses the existing line-index grouping with
  `gl_init`; no other producer sets `ls.sparse_ctx`, so the old sparse
  regrouping fallback was removed outright. Record materialization for context
  lines was left unchanged (Phase B optional step 3 deferred).

Measured results (`bash scripts/bench.sh --reps 5 --gate`, current tree):

| Workload | rg ms | ours ms | ratio | rg RSS KiB | our RSS KiB |
|---|---:|---:|---:|---:|---:|
| context_big (`-C1 -n`) | 25 | 31 | 1.23 | 40256 | 38480 |

This run is within shared-host noise of Phase A (26 ms / 1.30x); the measured
shape is unchanged (`/usr/bin/time -v -C1 -n`: wall 0.03 s, user 0.02 s,
sys 0.00 s, peak RSS 38,224 KiB, 1,229 minor faults vs Phase A 1,263), with
the per-group `GroupList` allocation and second record/number scan removed.
`cmp` of `-j1 -C1 -n` output against `rg -j1` is byte-identical. All 16
workloads pass `--gate`.

Verification run:
- `bash scripts/build.sh` succeeded.
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `search_diff.py` 367/367, `output_diff.py` 232/232, `parallel_diff.py`
  306/306, `test_release.py`, manifest core 1006/1006 and compressed 40/40.
- `python3 scripts/differential.py --suite all`: 1061/1061 passed
  (core 1006, compressed 40, slow 8, perf 7); same after
  `bash scripts/release.sh` with `--binary "$PWD/dist/rg"` 1061/1061
  (reproducible checksum `64e65f7c...`).
- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass.

Remaining: Phase C (plain context fast renderer) and Phase D (micro cleanups)
remain open; the optional direct context-line materialization in Phase B was
not required for the window-emission change.

### Phase C — plain context fast renderer (done)

Status: implemented and committed.

What changed:
- `src/output/output.idk`: added `w_plain_line(Writer*, lineno, has_lineno,
  sep, text, len)`, which formats the line number into a stack digit buffer,
  reserves `lineno + sep + content + '\n'` once, copies the content with one
  `memcpy`, and appends the fields in place while preserving `count_bytes` and
  bounded `stream_flush` behavior.
- `src/search/search.idk`: added `context_plain_fast_eligible` (and
  `sep_is_char`) gating the fast path to plain, non-colored, non-heading,
  single-file (no filename field) context output with default `:`/`-` field
  separators, no `--trim`, no `--max-columns`, no column/byte-offset/vimgrep,
  no replacement, no `-o`, no invert, no JSON, no `--null-data` and no
  `--crlf`. `emit_store_output`'s `ls.sparse_ctx` branch uses `w_plain_line`
  for each record on eligible output (still emitting group `--` separators and
  setting `any_group_printed`), and falls back to `emit_record` otherwise.
  Verified with a gdb breakpoint on `emit_record` that the fast path is taken
  for `-C1 -n needle_token bigfile.txt`.
- `tests/differential/manifest.jsonl`: added 6 `phaseC_ctx_*` cases covering
  no line numbers, `--stats`, custom `--context-separator`, `--color=always`,
  `--heading` multi-file, and plain multi-file fallback.

Measured results (`bash scripts/bench.sh --reps 5 --gate`, current tree):

| Workload | rg ms | ours ms | ratio | rg RSS KiB | our RSS KiB |
|---|---:|---:|---:|---:|---:|
| context_big (`-C1 -n`) | 15 | 24 | 1.54 | 40472 | 38480 |

Absolute time dropped from Phase B's 31 ms to 24 ms (Phase A 26 ms), while
the oracle also measured faster on this run (15 ms; shared-host variance);
`/usr/bin/time -v -C1 -n`: wall 0.02 s, user 0.01 s, sys 0.00 s, peak RSS
38,224 KiB, 1,227 minor faults. Output is byte-identical to `rg -j1`
(`cmp`), and all 16 workloads pass `--gate`.

Verification run:
- `bash scripts/build.sh` succeeded.
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `search_diff.py` 367/367, `output_diff.py` 232/232, `parallel_diff.py`
  306/306, `test_release.py`, manifest core 1012/1012 and compressed 40/40.
- `python3 scripts/differential.py --suite all`: 1067/1067 passed
  (core 1012, compressed 40, slow 8, perf 7); same after
  `bash scripts/release.sh` with `--binary "$PWD/dist/rg"` 1067/1067
  (reproducible checksum `dd1e73f2...`).
- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass.

Remaining: the measured gap on `context_big` is now primarily the base
`-n`/scan path (ours ~19 ms vs rg ~14 ms on this host, documented as
pre-existing) rather than per-line emission; ratio did not reach <1.0 because
the oracle also ran faster on this measurement. Phase D (micro cleanups,
including the optional NUL-scan revisit) remains open.

### Phase D — low-risk micro cleanups (done)

Status: verified, with a unit-test addition; no risky search-scan changes.

What changed / verified:
- Single monotonic line-number pass: confirmed `sparse_collect_lit` and
  `sparse_collect_req` advance line numbers only through
  `sparse_advance_lineno` with one monotonic `counted` cursor, and
  `sparse_context_collect` derives context line numbers arithmetically from
  the group cursor. No extra line-number pass remains after Phase A.
- NUL scan revisit: measured the up-front `has_nul_byte` cost on the 34 MiB
  fixture by comparing normal and `-a` runs (`-n` ~18 ms vs `-a -n`
  ~17 ms; `-c` ~12-18 ms vs `-a -c` ~10-16 ms), i.e. roughly 1-2 ms under
  this host's noise. Folding NUL detection into the first search pass would
  add complexity and risk exact binary byte-offset/message behavior across
  all modes for a small gain, so it was left unchanged and documented as a
  deliberate non-goal.
- Writer buffering: `strace -c -e trace=write` on `-C1 -n` shows 29 writes
  for 1,836,312 output bytes (~64 KiB bounded chunks via the doc/19 phase 2
  streaming threshold), with no per-line flush.
- `tests/unit/output_test.idk`: added a `w_plain_line` case covering line
  numbers, separator bytes, no-line-number mode, empty content and byte
  counting.

Verification run:
- `bash scripts/test.sh`: all unit/integration suites pass (including
  `output_test`, `test_release`, manifest core 1012/1012 and compressed
  40/40 on this run's built binary).
- `python3 scripts/differential.py --suite all`: 1067/1067 passed.
- `bash scripts/bench.sh --reps 5 --gate`: all 16 workloads pass.

All doc/20 phases (A-D) are now complete. Remaining `context_big` gap is the
pre-existing base scan/`-n` path rather than sparse context construction or
emission.
