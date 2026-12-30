# Follow-up Plan — Candidate-Regex Line Verification Optimization

This document is a follow-up to `doc/17-performance-improvements.md`,
`doc/19-invert-streaming-and-output-buffering.md`,
`doc/21-multi-literal-scan-optimization.md` and the performance records in
`doc/performance.md`. It targets the `regex_mid_big` gap against ripgrep
14.1.0: `[a-z]+_[a-z]+[0-9]+ bigfile.txt` is reported as ~1.99x slower in the
current comparison table (`doc/performance.md:19`, rg ~20 ms vs ours ~39 ms).

The plan is a performance plan: observable CLI behavior, exit codes, output
bytes, deterministic parallel output order, and documented intentional
differences must remain identical (the binary-detection change in Phase C
moves the implementation toward the oracle's observed behavior and needs
explicit differential coverage).

Line numbers are from the current tree (`6d74907`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
~86 bytes/line). `scripts/gen_bench_fixtures.py` generates a
`needle_token<N>` line every 53rd line and an `alpha_beta` line every 29th
line. `[a-z]+_[a-z]+[0-9]+` matches 7,421 lines; `_` occurs on 20,724 lines
(the candidate set for that pattern).

### Is the 1.18x -> 1.99x move a code regression?

No. Building commit `5b8ac77` (before doc/21 Phases A-C) in a scratch worktree
and interleaving 25 warm-cache runs per binary on the same host gives:

| Command (`bigfile.txt`) | rg ms | HEAD ms | `5b8ac77` ms | HEAD/rg | `5b8ac77`/rg |
|---|---:|---:|---:|---:|---:|
| `[a-z]+_[a-z]+[0-9]+` full | 11.02 | 21.79 | 23.18 | 1.98x | 2.10x |
| `-c [a-z]+_[a-z]+[0-9]+` | 10.47 | 21.84 | 21.90 | 2.09x | 2.09x |
| `-l [a-z]+_[a-z]+[0-9]+` | 3.28 | 21.42 | 21.66 | 6.52x | 6.60x |
| `-q [a-z]+_[a-z]+[0-9]+` | 3.05 | 6.59 | 6.18 | 2.16x | 2.02x |
| `needle_[a-z]+[0-9]+` (`regex_big`) | 10.32 | 19.64 | 20.66 | 1.90x | 2.00x |
| `needle_token` (`literal_big`) | 9.31 | 10.75 | 12.90 | 1.15x | 1.39x |
| `-F` six literals (`fixed_sel_big`) | 21.52 | 23.41 | 47.75 | 1.09x | 2.22x |

The pre-doc/21 tree is the same ~2.1x on `regex_mid_big`; the old table's 1.18x
(our 22 ms / rg 19 ms) came from a run where the oracle was slower on this
shared host, while our absolute time is unchanged (~22 ms). `regex_mid_big`
and `regex_big` share the same candidate-regex line-verification path, so the
gap is a pre-existing structural cost that doc/21 did not touch.

### Where the time goes

Median of 20-25 warm runs, stdout to `/dev/null`, host 4 logical CPUs
(absolute values move a few ms between runs; ratios are stable):

| Command (`bigfile.txt`, `-c` unless noted) | rg ms | ours ms | ratio |
|---|---:|---:|---:|
| `-F _` (literal baseline) | 9.71 | 9.08 | 0.94x |
| `_` as regex (plain-literal fast path) | 8.80 | 9.74 | 1.11x |
| `[a-z]+_[a-z]+[0-9]+` | 11.31 | 24.64 | 2.18x |
| `needle_[a-z]+[0-9]+` | 10.39 | 19.51 | 1.88x |
| `_[a-z]+[0-9]+` | 10.18 | 18.35 | 1.80x |
| `[a-z]+_` | 11.30 | 21.48 | 1.90x |
| `_[z]+` (candidate lines, zero matches) | 8.66 | 28.37 | 3.28x |
| `needle_[z]+` (7,421 candidate lines, zero matches) | 11.73 | 12.62 | 1.08x |
| `-c -F zzzzzzzz` (no-match literal) | 8.76 | 10.45 | 1.19x |
| `-q [a-z]+_[a-z]+[0-9]+` | 2.97 | 6.77 | 2.28x |

Key observations:

- **Candidate scanning itself matches rg.** `-F _ -c` is ~9.1-9.7 ms on both,
  and `-c -F zzzzzzzz` is ~8.8 vs ~10.5 ms; the 35 MiB memmem pass, mmap and
  process startup are at oracle parity.
- **Per-candidate regex verification costs ~11 ms.** The `regex_mid_big`
  `-c` run is ~21 ms versus ~9.5 ms for `-F _`, and a zero-match pattern with
  the same `_` candidate set (`_[z]+`) is even slower (28.4 ms vs 8.7 ms
  rg), proving the excess is in the per-candidate work, not output formatting
  or the literal scan.
- **The DFA, not the Pike VM, is active.** `gdb` breakpoints on a
  symbol-retaining relink of `build/main/main.o` for
  `-c [a-z]+_[a-z]+[0-9]+ bigfile.txt` count 35,566 `dfa_find_span` calls,
  0 `re_find_span_vm` calls, 20,724 `ls_add_line` calls and 20,724
  `mat_cand_present` calls for 7,421 matched lines. That is 1 DFA call per
  candidate line plus 2 more per matching line (two matches plus the final
  failing search to end of line).
- **Ablation in a scratch worktree** (single `-c` command, 25 runs,
  alternating against rg and HEAD):

| Scratch variant | `-c` mid ms | `-F _ -c` ms |
|---|---:|---:|
| HEAD | 21.3-22.7 | 9.5 |
| skip `scan_line_from` (mark every candidate matched) | 11.6 | - |
| `scan_line_from` replaced by one `mat_find_at` | 16.8 | - |
| one `mat_find_at` + `has_nul_byte` disabled | 13.97 | 7.21 |

  So the fixed scan/candidate/emitter framework is ~9.3 ms (matching rg's
  total), the separate whole-file `has_nul_byte` scan is ~2.3 ms, one DFA
  verification per candidate line is ~4.7 ms, and the remaining
  `mat_cand_present` + full `mat_next` match iteration + spans + LineStore
  work is another ~5 ms. `regex_mid_big` is the sum: ~9.3 + 2.3 + 4.7 + 5.
- **Early-exit modes do not stop early.** `-l` takes 21.4 ms vs rg 3.3 ms
  because the sparse candidate path collects every matching line and builds a
  LineStore before the files-with handler can decide; `-q` scans the whole
  file for NUL up front (`has_nul_byte`), costing 6.8 ms vs rg 3.0 ms.

## What upstream ripgrep does differently

Traced in `../ripgrep`:

- `RegexMatcher::build_many` (`crates/regex/src/matcher.rs:73-84`) computes
  `fast_line_regex = InnerLiterals::new(&chir, &regex).one_regex()`, a
  literal-only prefilter regex that never has false negatives. For
  `[a-z]+_[a-z]+[0-9]+` this is the required inner literal `_`.
- `RegexMatcher::find_candidate_line` (`crates/regex/src/matcher.rs:491-506`)
  runs that fast regex with `search_half` over the remaining buffer and
  returns `LineMatchKind::Candidate(offset)` (or `Confirmed` when no fast
  literal exists). `search_half` confirms a match and can stop as soon as the
  match end is known; it does not compute all matches or captures.
- The searcher's `find_by_line_fast` (`crates/searcher/src/searcher/core.rs:
  461-500`) locates the candidate line with `lines::locate`, calls
  `self.is_match(&buf[line])` once, and resumes at `pos = line.end()`. There
  is no per-line LineStore/span materialization and no second pass to
  enumerate every match in the line for plain line/count output.
- The sink stops the searcher immediately for `-q`/`-l` (returns false on
  first match), so early-exit modes never scan the rest of the file.
- Binary detection for an in-memory (mmap) slice checks only the first
  `DEFAULT_BUFFER_CAPACITY` (64 KiB) up front (`crates/searcher/src/searcher/
  glue.rs:117-123`), plus each candidate/matched line range in
  `Core::detect_binary` (`core.rs:201-224`, called from `sink_matched`).
  `crates/searcher/src/searcher/mod.rs:70-80` documents that for in-memory
  data binary detection is deliberately conservative: only a few KB plus
  subsequent matching/context lines are searched, not the entire buffer.
- `crates/searcher/src/searcher/core.rs:475` uses the candidate offset only
  to locate the line; the full regex is then run once on that line (the
  regex crate's lazy DFA has a tight per-byte transition table and does not
  track capture starts for `is_match`).

## Current implementation in this tree

- `mat_setup_fast` (`src/search/search.idk:1561`) routes non-plain patterns
  to `mat_setup_cand` (`:1365`), which copies the `ReProgram` required-literal
  set into `m.cand_ptrs`/`m.cand_lens`, prunes it to prefix-minimal entries
  (doc/21 Phase A) and builds the Aho-Corasick automaton for `cand_n >= 2`
  (Phase B).
- `mat_cand_find` (`:1490`) finds the next candidate occurrence with the
  cached per-literal `memmem` cursor or AC. `mat_cand_present` (`:1478`) is a
  separate whole-haystack presence test.
- `process_file` (`:5535`) dispatches normal sparse search at `:5759-5770`:
  `lit_fast` or `!cand_valid & mat_whole_safe` gets the literal paths
  (`sparse_emit_plain_lit` `:4892`, `sparse_count_plain_lit` `:4946`,
  `sparse_collect_lit` `:4799`), while any `cand_valid` regex goes to
  `sparse_collect_req` (`:4989`).
- `sparse_collect_req` loops over candidate positions, derives the line
  bounds with `mem_rfind_byte`/`mem_find_byte`, calls `ls_add_line` for every
  candidate line, then `scan_line_from` (`:2680`) or `scan_line` (`:2738`).
  Non-matching candidate records are rolled back (`ls.n = idx`).
- `scan_line_from` calls `mat_cand_present` again on the line (a duplicate
  memmem for every candidate), then `mat_next` (`:1800`) -> `mat_find_at`
  (`:1774`) -> `re_find_span` (`src/pattern/regex.idk:4827`) ->
  `dfa_find_span` (`regex.idk:4308`) in a loop that enumerates every match
  and calls `ls_add_span` for each, even when the plain/count path does not
  need spans.
- `dfa_find_span` propagates per-thread start tags through the ordered subset
  state on every byte: it copies/caches `st_a`/`st_b` parent arrays,
  reads packed `DfaState` fields (`npcs`, `tcache`) and `DfaTrans` parent
  lists per byte, and always computes the leftmost start/end of the first
  match. None of the start-tag bookkeeping is needed to answer "does the
  regex match anywhere in this line?".
- `process_file:5672` runs `has_nul_byte(buf.buf, buf.len)` over the whole
  file up front (a separate full-buffer `memchr` pass, ~2.3 ms on the 35 MiB
  fixture) even for `-q`/`-l`. This also differs from the oracle on a late NUL
  in a non-candidate line: on an 83,927-byte file with a match on line 1 and
  a NUL at offset 83,920 in a later non-matching line, rg prints the matched
  line while this tree prints `binary file matches (found "\0" byte around
  offset 83920)`.
- `sparse_collect_req` has no early exit for `-l`/`-L` and no direct emitter:
  the full LineStore is built and emitted through `emit_store_output`
  (`:3676`), which now has a plain fast path (doc/21 Phase C) but still pays
  the collection/span cost first.

## Phase A — Direct candidate-regex line/count/files paths

Cheapest high-impact change; mirrors what doc/21 Phase C did for literals.

Implementation steps:
1. Add direct sparse paths for candidate-regex patterns, gated exactly like
   the literal direct paths in `process_file:5740-5767`:
   - `sparse_emit_plain_req` for `MODE_NORMAL` with
     `match_plain_fast_eligible` and no quiet/stats/`-m`, not binary (unless
     `-a`/`--text`).
   - `sparse_count_plain_req` for `MODE_COUNT`/`MODE_COUNT_MATCHES` with the
     same guards as `direct_count` (no stats/quiet/json/replace/only-matching/
     vimgrep/trim/max-columns/null-data/crlf, non-binary).
   - files-with / files-without / quiet: stop as soon as the first matching
     line is found (do not collect later candidates) and return the same
     `file_match`/`count_lines`/`count_matches` values the collected path
     would.
2. Each path iterates candidates with `mat_cand_find` over the whole buffer,
   locates the candidate line once, and runs ONE yes/no regex test on the
   line (`mat_has_match`, added in Phase B; until then `mat_find_at`), then
   advances `search_pos` to the next line start. Do not call `mat_next` in a
   loop for plain/count modes; `MODE_COUNT_MATCHES` and any mode needing all
   spans (`-o`, color, `--stats`, JSON, replacement, invert, context) keep the
   existing `sparse_collect_req`/LineStore path.
3. Remove the duplicate candidate check for known candidates: add a
   `scan_line_from_verified` (or a `skip_prefilter` flag) so
   `sparse_collect_req` does not call `mat_cand_present` on a line whose
   candidate position it already found. Keep `scan_line_from` unchanged for
   callers that scan every line.
4. Reuse `w_plain_line` for plain output (including `-n` via
   `sparse_advance_lineno`), set `file_match`, `count_lines`, `count_matches`,
   `any_group_printed` exactly as `sparse_collect_req` + `emit_store_output`
   do, and leave the LineStore empty so the later emitter returns
   immediately. Fall back to the existing paths for heading/multi-file,
   `--stats`, `-m`, color, CRLF/NUL, binary, quiet and JSON.
5. For `-l`/`-L`/`-q` early exit: stop the candidate loop at the first
   matching line; for `-L` (files-without-match) also stop at the first match
   because the file can no longer be reported.

Expected effect: removes the duplicate `mat_cand_present`, the extra DFA
calls for every additional match in a line, `ls_add_line`/`ls_add_span`
record churn and the second emission loop. Based on the ablation table, the
`-c`/full path should drop from ~21-24 ms to ~15-17 ms (~1.5x rg) and `-l`
from ~21 ms to the cost of the first candidate line (~4-6 ms once Phase C
removes the full-file NUL scan).

## Phase B — Half-match DFA verifier for yes/no line tests

Makes the remaining ~4.7 ms per-candidate DFA work cheap; this is the main
algorithmic win that can put `regex_mid_big` below the oracle.

Implementation steps:
1. In `src/pattern/regex.idk`, add
   `dfa_half_match(DfaProg* d, byte* hay, int len, int start) -> int`
   (1 = match, 0 = no match, -1 = DFA failed) using the existing lazy DFA
   state graph but a traversal specialized for "is there a match at/after
   `start`":
   - No `st_a`/`st_b` start-tag arrays, no `parent`/`msrc` copying, no
     `best_start`/`best_end` tracking. A state only needs its ordered subset
     id to resolve transitions and its `is_match` flag.
   - At each byte: `cls = class_of[hay[pos]]`, look up/build the state's
     transition for `cls`, set `sid = trans[tid].next`, and **return 1 as
     soon as the destination state has `is_match`** (equivalent to
     `search_half`/shortest-match confirmation; no need to find the match
     start or the longest end).
   - Stop at a state with `npcs == 0` or at `len` and return 0.
   - If the DFA is missing or `failed`, return -1 so the caller falls back to
     `re_find_span_vm` (which still finds the first match; convert to bool).
2. Expose `re_has_match(ReProgram*, byte* hay, int len, int start) -> bool`
   and `mat_has_match(Matcher*, byte* hay, int len, int start) -> bool`:
   `lit_fast` uses `mat_lit_find`, PCRE uses `pcre_find_at`, regex uses
   `dfa_half_match` when available else `re_find_span_vm`. Use it from the
   Phase A direct paths and from `scan_line_from` when only matched/not-matched
   is needed (spans not requested). All span/capture paths keep
   `mat_next`/`re_find_span`.
3. Flatten the hot fields of `DfaProg` for this loop instead of touching
   packed `DfaState` structs per byte:
   - Maintain dense flat arrays in `DfaProg` (libc `malloc`, freed in
     `dfa_free`) such as `int* flat_next` indexed by
     `sid * nclasses + cls` (lazily filled from `states[tid].tcache` /
     `trans[tid].next`; `nclasses` is small for typical byte classes, and
     use the existing transition cache path when `nstates * nclasses` would
     exceed the DFA caps) and `byte* flat_match` for `is_match`.
   - Copy `class_of` to a local `int* c_of` as `dfa_find_span` already does.
   - Guard all allocations with the existing `DFA_MAX_STATES` /
     `DFA_MAX_TRANS` caps and keep the program/cache per worker (libc
     `malloc`/`free`, same ownership as the rest of `DfaProg`).
4. Optional micro-optimization after measuring the above: for a pattern whose
   candidate literal is a proven prefix (`m.cand_prefix`), start the test at
   `p - lstart`; for non-prefix literals keep starting at the line start (the
   ordered subset DFA already dies after the non-matching suffix).
5. Do not change `dfa_find_span` semantics or the capture VM. Add unit
   coverage comparing `dfa_half_match` against `re_find_span` on the existing
   regex corpus (match/no-match, assertions fallback, Unicode, empty-match
   refusal, classes, anchors).

Expected effect: the measured ~4.7 ms one-DFA-per-candidate cost should fall
to ~1-1.5 ms (no parent-array copies, one flat lookup per byte, early accept
on match). With Phase A this puts `-c`/full at ~11-13 ms; combined with
Phase C (~2.3 ms removed) the target is ~8.5-10 ms versus rg ~10.5 ms on this
host, i.e. parity-to-faster, with a safety margin from the direct emitter.
Keep the literal/fixed/AC/VM paths untouched; `regex_big`
(`needle_[a-z]+[0-9]+`) and `regex_alt_big` use the same candidate path and
should improve alongside `regex_mid_big`.

## Phase C — ripgrep-style lazy binary detection

Removes the fixed 2.3 ms full-file `has_nul_byte` pass and makes `-q`/`-l`
early exit real, while matching the oracle more closely on late NUL bytes.

Implementation steps:
1. Replace the up-front whole-buffer call at `process_file:5672` with:
   - an initial check of the first `min(len, 65536)` bytes (matching
     ripgrep's `SliceByLine` 64 KiB `DEFAULT_BUFFER_CAPACITY` pre-check in
     `crates/searcher/src/searcher/glue.rs:117-123`) that records `bin_off`;
   - a check of each candidate/matched line range as it is visited (or at
     minimum the line's bytes during `sparse_collect_req`/direct paths),
     updating `binary`/`bin_off` only if no earlier NUL was seen. Once
     `binary` is set, stop emitting line output and finish with the existing
     `emit_binary_message(st, path, bin_off)` path, matching
     `Core::detect_binary` (`core.rs:201-224`).
   - keep the existing full-buffer check for non-mmap/buffered inputs
     (stdin, `-z`/`--pre`, explicit encoding transcodes) where the reader
     already owns the bytes and ripgrep's ReadByLine checks all read data.
2. Preserve the existing byte accounting: `bytes_searched` and JSON
   `bin_off` must use the same offset as before for `binary.dat` (NUL near
   the start) and `tests/corpus/buffer/binary_*` cases; only the "late NUL
   in a non-candidate line" behavior moves to the oracle's observed output.
3. Verify the behavior change with new fixtures: a match line before a late
   NUL, a late NUL before a match, a NUL only in a non-candidate line, and
   `-a`/`--text`, `-c`, `-l`, `--json`, `--stats` variants. Current
   measured difference to preserve as the oracle reference: 83,927-byte file,
   match at line 1, NUL at 83,920 -> rg prints the line; current tree prints
   `binary file matches (found "\0" byte around offset 83920)`.

Expected effect: `-F _ -c` 9.5 -> ~7.2 ms (measured in ablation), `-q`/`-l`
fall from ~6.6/21.4 ms to ~3-5 ms, and `regex_mid_big` loses ~2.3 ms from
the `-c`/full path.

## Phase D — Optional follow-ups (only if still above target)

- Fuse the candidate scan and the first-line test further: track the line
  bounds from the previous candidate instead of calling `memrfind` from the
  candidate offset every time (`cur_lstart`/`cur_lend` caching as
  `sparse_collect_lit` already does), and skip the second `mem_find_byte`
  line-end scan when the next candidate is on the same line.
- For `MODE_COUNT_MATCHES`, count matches with `mat_next` only when needed;
  it remains correct but can skip span pushes when only the count is output.
- Measure `has_nul_byte` on `-z`/stdin paths separately; leave non-mmap
  full-buffer checks alone unless the bench shows a gap.
- `regex_mid_big` and `regex_big` also leave `--stats`/JSON on the generic
  store path; only optimize those if the bench/`--stats` workload becomes the
  target.

## Risks and parity constraints

- `dfa_half_match` must be a pure yes/no optimization: never return false for
  a match that `re_find_span` would report (empty matches, assertions,
  Unicode/byte-mode, leftmost ordering). Any unsupported construct or DFA
  failure returns -1 and falls back to the slot-less VM; keep the existing
  DFA caps, and never share mutable DFA state across threads (one compiled
  program/worker as today).
- Direct paths must preserve `--stats`/`--json` accounting, `any_group_printed`
  and heading/separator state, binary early-return behavior, line numbers
  with `-n`, `-m` exit points, and that `ls.n == 0` makes the later emitter
  return immediately. Keep the guards identical to the literal paths in
  `process_file:5740-5767`.
- `mat_has_match` must not be used where the caller needs all spans/captures
  (`-o`, `--color`, `-r`, `--json`, `-v`, context); those keep `mat_next`.
- Binary-detection changes must be verified against the oracle before/after;
  add differential cases for both old and new NUL positions and keep
  `binary.dat`/`binary_early`/`binary_after` passing.

## Verification and measurement

1. Unit tests: `dfa_half_match` parity vs `re_find_span` on the regex unit
   corpus; `mat_has_match` for literal/PCRE/regex/fallback; direct-path
   bookkeeping (`file_match`, counts, stats bytes, quiet/files-with).
2. Differential cases (append with Python `json.dumps`, not hand-edited
   manifest lines): `[a-z]+_[a-z]+[0-9]+` with full, `-n`, `-c`,
   `--count-matches`, `-l`, `-L`, `-q`, `-o`, `--color=always`, `-r`,
   `--json`, `--stats`, `-v`, `-C1 -n`, `--heading`/multi-file, `-m 1`,
   `--null-data`, `--crlf`, `-a` binary; plus `needle_[a-z]+[0-9]+`,
   prefix-literal patterns, multiple candidate literals (AC path),
   assertion/Unicode VM fallback, zero-match `_[z]+`, and the late-NUL
   binary cases from Phase C. Compare exactly against `/usr/bin/rg`.
3. Run in order: `bash scripts/build.sh`, `bash scripts/test.sh`,
   `python3 scripts/differential.py --suite all`, `bash scripts/release.sh`
   followed by `python3 scripts/differential.py --binary "$PWD/dist/rg"
   --suite all`, then `bash scripts/bench.sh --reps 5 --gate`.
4. Targeted probes before/after (20-30 alternating warm runs, stdout to
   `/dev/null`): `regex_mid_big` full/`-n`/`-c`/`--count-matches`/`-j1`/`-l`/
   `-q`, `regex_big`, `regex_alt_big`, `literal_big`, `fixed_big`,
   `fixed_sel_big`, `invert_big`, `invert_count_big`, `context_big`,
   `nomatch_big`, `ignore_tree`, `binary_big`, `compressed_tree`.
   Record medians and ratios for all 16 bench workloads, not just the target.
5. When the phases land, update `doc/performance.md` (results section and
   "Remaining performance gaps"), and record the exact completion numbers in
   this document's completion records.

## Tracking

| Phase | Status | Summary |
|---|---|---|
| A | implemented | Direct candidate-regex plain/count/files/quiet paths and skip duplicate line prefilter |
| B | implemented | Flat half-match DFA verifier and `mat_has_match`/`re_has_match` |
| C | implemented | ripgrep-style lazy mmap binary detection (64 KiB prefix + matched lines) |
| D | not needed | Benchmark target achieved without further micro-optimizations |

## Completion records

### Phase A — direct candidate-regex paths (`src/search/search.idk`)

- Added `sparse_emit_plain_req`, `sparse_count_plain_req` and
  `sparse_early_req`. They iterate `mat_cand_find`, locate the candidate line
  once, verify with one matcher call (`mat_has_match` after Phase B), and for
  plain/count/files/quiet skip the LineStore, span materialization and second
  emission loop. `MODE_COUNT_MATCHES` still enumerates matches inside each
  matching candidate line; output modes needing spans/captures keep
  `sparse_collect_req`.
- `scan_line_from` gained a `cand_verified` flag so `sparse_collect_req` no
  longer re-runs `mat_cand_present` on a line whose candidate was already
  found by the required-literal scanner.
- Intended target modes only: plain normal output, `-c`/`--count-matches`
  (`sparse_count_plain_req`), and quiet/files-with/files-without
  (`sparse_early_req`) with the same guards as the literal direct paths
  (no stats/JSON/replace/only-matching/vimgrep/trim/max-columns/max-count/
  CRLF/NUL/binary non-text). Everything else keeps the existing collected
  path.
- Measured effect before Phase B (20-25 run medians on `bigfile.txt`):
  `-c` 21.8 -> 16.6 ms (still ~1.5x rg 11.1 ms), full 21.8 -> 16.7 ms,
  `-l` 21.4 -> 7.3 ms, `-q` 6.6 -> 6.9 ms (the remaining full-file NUL scan
  was handled in Phase C).

### Phase B — half-match DFA verifier (`src/pattern/regex.idk`, `src/search/search.idk`)

- Added `dfa_half_match` and `dfa_half_ensure`: a lazy flat transition cache
  (`next_state << 2 | is_match << 1 | dead`, -1 unbuilt) over the existing
  lazy DFA state graph. The traversal skips all start-tag/parent/msrc
  bookkeeping, returns 1 as soon as a match state is reached (shortest-match
  confirmation), 0 at a dead state/end, and -1 if the DFA fails or is absent.
  `DfaProg` owns the libc-malloc'd flat table (`dfa_zero_prog`/`dfa_free`).
- Added `re_has_match` (DFA half-match, falling back to `re_find_span_vm` for
  assertions/unsupported constructs/DFA failure) and `mat_has_match` (literal,
  PCRE2 and regex dispatch). The Phase A direct paths use `mat_has_match`;
  span/capture paths keep `mat_next`/`re_find_span`.
- Added `has_match_agrees` unit checks in `tests/unit/regex_test.idk`
  comparing `re_has_match` with `re_find_span` over every start offset for the
  target mid/prefix patterns, empty alternatives, nullable patterns, Unicode,
  zero-match candidates and VM-fallback assertions/word boundaries.
- Measured effect after Phase B (25-run medians, `bigfile.txt`): `-c`
  16.6 -> 13.0 ms (1.11x rg 11.7 ms), full 16.7 -> 13.7 ms (1.08x), `-n`
  16.6 ms (1.25x), `regex_big` 19.6 -> 11.2 ms (1.10x rg 10.1 ms).

### Phase C — lazy mmap binary detection (`src/search/search.idk`)

- `SearchState` gained `file_binary`, `file_bin_off` and `lazy_bin`. For
  mapped files on sparse-normal paths, `process_file` checks only the first
  `min(len, 65536)` bytes up front (rg's `SliceByLine`
  `DEFAULT_BUFFER_CAPACITY` check) instead of the whole file. `st_line_has_nul`
  checks each matched line in the sparse literal/candidate scanners (direct
  plain/count/early paths, `sparse_collect_lit`, `sparse_count_plain_lit`,
  `sparse_collect_req`), records the first NUL offset, and stops the scan
  after that line (except direct plain, which suppresses the NUL line before
  emission). Non-mmap inputs, invert/context/json/multiline/etc. keep the
  existing full-buffer check.
- Behavior now matches rg on late NULs beyond 64 KiB: a match line before a
  late non-matching NUL prints the match line, while a late NUL on a matched
  line prints prior lines then the binary message; small files with NUL in
  the first 64 KiB keep the existing binary-message behavior.
- Measured effect after Phase C (25-run medians, `bigfile.txt` on this host):
  `-c` 10.2 ms vs rg 11.4 ms (0.90x), full 9.0 vs 10.5 ms (0.86x), `-n`
  13.6 vs 14.2 ms (0.96x), `-l` 2.0 vs 4.9 ms (0.41x), `-q` 2.2 vs 5.2 ms
  (0.42x), `-c -F _` 9.1 vs 11.1 ms (0.82x). `--count-matches` is 16.9 vs
  12.6 ms (1.34x) because it still enumerates every match in each matching
  line; it is not a bench.sh workload and remains a possible follow-up.
- Interleaved 12-run medians comparing rg, the plan baseline commit
  `1d74e58` and this implementation over all 16 bench workloads (`our/rg`,
  `our/base`): `regex_mid_big` 0.81x / 0.42x (21.6 -> 9.1 ms vs rg 11.3),
  `regex_alt_big` 0.67x / 0.51x (38.3 -> 19.4 ms), `regex_big` 1.10x / 0.56x
  (19.8 -> 11.2 ms vs rg 10.1), `regex_tree` 1.12x / 0.93x; the other
  workloads are within noise of baseline (literal/fixed/invert/context/binary/
  compressed all under the documented gates; worst base-relative noise was
  `ignore_tree` 4.9 -> 5.7 ms).
- Verification: `bash scripts/test.sh` passed; `python3
  scripts/differential.py --suite all` 1123/1123 (core 1068, compressed 40,
  slow 8, perf 7); `bash scripts/release.sh` reproducible build and clean-env
  smoke; dist differential (`--binary "$PWD/dist/rg" --suite all`)
  1123/1123; `bash scripts/bench.sh --reps 5 --gate` all 16 gates pass
  (`regex_mid_big` 21 vs 13 ms, 0.63x; `regex_big` 12 vs 21 ms, 1.74x noisy
  host run vs interleaved 1.10x). Added 34 `doc22_*` differential cases
  (plain/`-n`/counts/files/quiet/`-o`/color/JSON/stats/replace/invert/
  context/`-m`/heading/CRLF/binary/prefix/assertion/word/alternation/
  zero-match/multi-`-e` plus 8 lazy-binary late-NUL cases).

### Known gaps / remaining work

- Phase D was not needed for the benchmark target: `regex_mid_big` is now at
  or below the oracle on full/`-n`/`-c`/`-l`/`-q`. Optional micro-cleanups
  (line-bound reuse, count-matches without per-match span work) remain
  available if those modes become targets.
- Lazy binary detection intentionally applies only to mmap sparse-normal
  paths; non-mmap sources (stdin/`-z`/`--pre`/encoding transcodes) and
  invert/context/multiline/JSON paths keep the full-buffer NUL check to avoid
  incomplete detection. Pre-existing `--stats` "bytes searched" differences on
  binary inputs are unchanged (differential cases normalize `stats_time`).
