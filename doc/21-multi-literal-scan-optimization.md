# Follow-up Plan — Multi-Literal Fixed-Pattern Scan Optimization

This document is a follow-up to `doc/17-performance-improvements.md` (Phase 3
multi-literal engine), `doc/20-context-path-optimization.md` and the
performance records in `doc/performance.md`. It targets the remaining
`fixed_sel_big` gap against ripgrep 14.1.0: `-F` with six literals on
`bigfile.txt` is reported as ~2.3x slower (`doc/performance.md:15`, rg ~23 ms
vs ours ~53 ms in `scripts/bench.sh`).

The plan is a performance plan: observable CLI behavior, exit codes, output
bytes, deterministic parallel output order, and documented intentional
differences must remain identical.

Line numbers are from the current tree (`e5f33fa`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
~86 bytes/line). `scripts/gen_bench_fixtures.py` generates a
`needle_token<N>` line every 53rd line and an `alpha_beta` line every 29th
line; the six patterns match 20,724 lines in total.

Reproduced with Python `subprocess` + `perf_counter` (median of 20 warm-cache
runs, stdout to `/dev/null`, host 4 logical CPUs):

| Command (`bigfile.txt`) | rg ms | ours ms | ratio |
|---|---:|---:|---:|
| `-F needle_token` (1 literal) | 8.7 | 12.8 | 1.5x |
| `-F -e needle_token -e alpha_beta` (2) | 20.4 | 24.2 | 1.2x |
| `-F` first 3 of the 6 patterns | 24.3 | 30.8 | 1.3x |
| `-F` first 4 of the 6 patterns | 21.0 | 34.7 | 1.7x |
| `-F -e ... ` all 6 literals (`fixed_sel_big`) | 20.6 | 47.2 | 2.3x |
| same 6 literals + `-c` (no line output) | 21.0 | 46.1 | 2.2x |
| same 6 literals + `-j1` | 20.9 | 46.4 | 2.2x |
| 6 literals that never occur (`zzz1..zzz6`) | 11.3 | 61.0 | 5.4x |

(Two separate warm-cache probe runs; absolute values move a few ms between
runs on this host, use `scripts/bench.sh` for the official table.)

Key observations:

- **Output formatting is not the gap.** `-c` (count lines, no line output)
  takes 46.1 ms vs 45.6 ms for full output; `-j1` is identical to the default
  parallel run on a single path (lines 45-46 ms). Nearly all of the ~24 ms
  excess over rg is in the literal scan itself.
- **Cost scales with the number of literals, roughly one full-buffer pass
  each.** Going from 1 to 6 literals adds ~34 ms, ~7 ms per literal, which is
  one libc `memmem` pass over 35 MB at ~5 GB/s. The non-matching 6-literal
  case is even slower (61 ms) because every literal scans the entire file.
- **Four of the six benchmark literals are prefixes of the other two.**
  `needle_` is a prefix of `needle_token` and `needle_tok`; `alpha_be` is a
  prefix of `alpha_beta` and `alpha_bet`. Every occurrence of a longer literal
  starts with an occurrence of one of the two short prefixes. Only
  `{needle_, alpha_be}` are needed to find all candidate match positions.
- **The base per-file path is close to rg.** With one literal the gap is only
  ~2.5 ms (14.3 vs 11.8 ms), so the line-store construction, binary check and
  emission path are secondary and can be left alone for this benchmark.

## What upstream ripgrep does differently

Traced in `../ripgrep`:

- For `-F`, `crates/regex/src/config.rs` (`Config::is_fixed_strings` ->
  `ConfiguredHIR::new`, ~lines 100-180) constructs a single
  `Hir::alternation` of `Hir::literal` values directly instead of parsing a
  joined regex. `/usr/bin/rg --debug` confirms:
  `assembling HIR from 6 fixed string literals`.
- `RegexMatcher::build_many` (`crates/regex/src/matcher.rs:53-84`) passes that
  HIR to `regex-automata`'s meta engine. In
  `regex-automata/src/meta/strategy.rs`, `Pre::from_prefixes` /
  `Pre::from_alternation_literals` recognise a plain alternation of literals
  and build a single `AhoCorasick::new(MatchKind::LeftmostFirst, &lits)`
  matcher, bypassing the regex engine entirely. The `aho-corasick` crate uses
  SIMD prefilters (Teddy/Packed) for small literal sets, so all six literals
  are found in one forward pass over the buffer with leftmost-first ordering.
- `RegexMatcher::find_candidate_line` (`crates/regex/src/matcher.rs:491-506`)
  and the searcher (`crates/searcher/src/searcher/core.rs:475`) drive that
  single matcher over the mapped buffer and hand the printer only matched
  lines. There is no per-literal rescan and no second pass per literal.
- For regexes that are not pure literal alternations, ripgrep additionally
  extracts inner literals (`crates/regex/src/literal.rs`,
  `InnerLiterals`/`one_regex`) and feeds the resulting literal alternation to
  the same one-pass literal engine.

## Current implementation in this tree

- `mat_setup_fast` (`src/search/search.idk:1337`) routes `-F` with all-ASCII,
  non-empty patterns and no `-w`/`-x`/case-insensitive mode to
  `mat_store_lits` (`:1155`). That sets `m.lit_fast = true`, stores the
  literal table and allocates `m.lit_next` (one cursor per pattern).
- The candidate path (`mat_setup_cand`, `:1217`) stores regex-extracted
  required literals and uses the same two-engine split.
- An Aho-Corasick automaton exists (`AcMatcher`, `ac_build` `:886`,
  `ac_present` `:1059`, `ac_find_next` `:1093`) but is only built when the set
  has >= 16 literals: `if (n >= 16)` at `:1184` (`mat_store_lits`) and
  `:1248` (`mat_setup_cand`); `mat_lit_find` checks `m.n_lits >= 16 & m.ac_ok`
  at `:1403`, `mat_cand_find` checks `m.cand_n >= 16 & m.ac_ok` at `:1279`.
- For 2-15 literals `mat_lit_find` (`:1391-1459`) keeps one cached next
  occurrence per literal (`m.lit_next`, `:1430-1454`) and, whenever a cursor
  falls behind `start`, calls `rgbuf::mem_find_literal`
  (`src/io/buffer.idk:337`, thin wrapper over libc `memmem`) for that literal.
  Each literal therefore scans the whole buffer forward once:
  O(number_of_literals x buffer_bytes).
- `sparse_collect_lit` (`:4519`) calls `mat_next` (`:1567`) for every match
  and does line-boundary/line-store work per matched line; this is shared with
  the single-literal fast path and is not the source of the 6-literal gap.
- The existing `ac_find_next` is a scalar byte-at-a-time loop over a dense
  transition table (built when `nnodes <= AC_MAX_TRANS_NODES` = 1024,
  `:252`). It has no first-byte/root-byte skipping and has never been on the
  2-15 literal path, so simply lowering the threshold is not automatically a
  win and must be measured.

## Phase A — Prefix-pruned scan set with exact pattern resolution

Cheapest high-impact change; fixes the benchmark's overlapping-literal set
while remaining a general optimization.

Implementation steps:
1. In `mat_store_lits` (and the literal half of `mat_setup_cand`), build a
   scan set of **prefix-minimal, deduplicated** literals:
   - Deduplicate identical pattern strings; keep the lowest pattern index for
     output/ordering semantics (match spans depend only on start/end bytes,
     not on which duplicate pattern id produced them).
   - Drop literal `j` from the scan set if some other literal `i` is a
     non-empty prefix of `j`. Repeat transitively so only minimal prefixes
     remain (for `fixed_sel_big`: `{needle_, alpha_be}`; 6 -> 2).
   - Store both tables on `Matcher`: the full pattern table (for span length
     and leftmost-first tie-break) and the compact scan table. Keep
     `m.n_lits` as the full pattern count and add `m.n_scan`/scan pointers,
     or equivalent fields, alongside `m.lit_next`.
2. Resolve each candidate position found in the scan set back to the real
   match: at position `p`, test the full patterns that share the scan literal
   as a prefix (precompute a small list per scan literal, or use a compact
   trie) with `memcmp` on the remaining bytes. Choose the matching pattern
   with the **lowest original pattern index** (leftmost-first alternation
   order, matching current `mat_lit_find`'s strict `<` tie-break) and set the
   span end to that pattern's full length. This preserves exact output for
   `-o`, `--color`, `--count-matches`, `-r` and `--json`.
   - Correctness argument: every occurrence of a dropped literal starts at an
     occurrence of its kept prefix, so the leftmost match start is always
     found by the scan set. Non-overlapping `mat_next` iteration advances by
     the resolved span end, so resolving the full length at each candidate is
     sufficient.
   - Empty literals are already excluded by `all_nonempty`; if no literal
     remains after pruning, fall back to the existing path.
3. Keep `mat_lit_find` cursor caching over the scan set (`m.lit_next` sized
   to `n_scan`) and keep the fallback for large sets unchanged until Phase B.
4. Do the same pruning for `mat_setup_cand` required-literal sets (regex
   patterns with literal alternations and `regex_alt_big`-style workloads
   benefit identically).

Expected effect: 6 memmem passes -> 2 for `fixed_sel_big`, removing ~23 ms of
the ~34 ms six-literal overhead. Expected `fixed_sel_big` ~47 ms -> ~25-27 ms
(~1.2-1.3x rg), with no change for tree workloads (matcher built once per
worker).

## Phase B — One-pass Aho-Corasick for small literal sets

General solution matching ripgrep's single forward pass; do after or
alongside Phase A and compare.

Implementation steps:
1. Lower the AC build/use threshold from 16 to 2 (for the scan set after
   Phase A, or the full set if Phase A is skipped) and unify the literal and
   candidate paths on `AcMatcher` where possible.
2. Make `ac_find_next`/`ac_present` fast enough to beat k memmem passes:
   - Keep the existing dense transition table for automata up to
     `AC_MAX_TRANS_NODES` (the 6-literal automaton is a few dozen nodes,
     ~tens of KiB, fits L2).
   - Add root-state skipping: while `state == 0`, only bytes present in the
     literal first-byte set (`root_next[b] >= 0`) can change state. Precompute
     the 256-bit root bitmap/list of distinct first bytes and jump to the next
     root byte instead of stepping every byte.
   - Add a `find_any_byte` helper in `src/io/buffer.idk` next to
     `mem_find_byte`/`mem_find_literal`: single byte -> `memchr`; two bytes ->
     two `memchr` calls and take the minimum (or a word-at-a-time SWAR helper
     if codegen is clean); three or more -> byte loop over the root bitmap.
     For `fixed_sel_big` the root bytes are `'a'` and `'n'`, so the skip cost
     is at most two SIMD `memchr` passes and the AC only runs on candidate
     positions; when literals have many distinct first bytes, fall back to the
     code loop or to Phase A's memmem scan set.
   - Factor the output emission out of the per-byte loop and precompute
     `nodes[state].out_head >= 0` into the existing `has_out` array (already
     present); avoid re-walking fail links except when `has_out[state]` is set.
3. Preserve leftmost-first semantics exactly: current `ac_find_next` scans
   until `i - max_len + 1 > best_s` so a longer literal at the same start can
   displace a shorter one; ensure the winning pattern is chosen by lowest
   pattern index among all literals matching at `best_s`, and return the
   resolved full length. Fuzz/compare against the current per-literal path
   for overlapping patterns, duplicate patterns, order swaps and sets >= 16.
4. Benchmark both configurations: (a) AC over the Phase A scan set, (b) AC
   over the full literal set, (c) Phase A memmem only. Keep the fastest as the
   default for `n_scan <= 15`; retain the `>=16` AC path and the large-set
   fallback. Do not regress `nomatch_big`, `literal_big` or `regex_alt_big`.

Expected effect: one forward pass with a 2-`memchr` root skip over 35 MB
(~3-5 ms) plus automaton work on candidate positions, versus 2 memmem passes
(~12 ms) for Phase A or 6 passes (~36 ms) today. Target `fixed_sel_big` at
roughly 1.0-1.3x rg (~22-28 ms total), depending on match density.

## Phase C — Optional small follow-ups (only if still above target)

Implemented: general plain match-line emitter (`match_plain_fast_eligible` +
`w_plain_line`), span-free `sparse_collect_lit`, and direct
`sparse_emit_plain_lit`/`sparse_count_plain_lit` scans that avoid LineStore
materialization for plain line and count output. `has_nul_byte` and the
sparse line-store path for non-plain formats were left unchanged after
measurement (the remaining gap is the literal search itself).

Measure after Phase B before doing any of these:

- General plain match-line emitter: `emit_store_output`'s non-context branch
  (`:3520-3528`) still calls `emit_record` -> `emit_full_line` per matched
  line; `w_plain_line` (`src/output/output.idk:246`) is currently wired only
  to the sparse-context branch (`:3468`). If line output becomes visible in
  the ratio, add the same plain fast path for non-context output under
  `context_plain_fast_eligible`-style conditions (no color/heading/column/
  replacement/vimgrep/trim/etc.).
- Combine the binary-detection scan (`has_nul_byte`, `:2310`, called over the
  whole buffer at `:5290`) with the first literal pass only if measurements
  show it matters; it is a single libc `memchr` (~1-2 ms) and changing binary
  offset semantics is risky.
- No changes to `sparse_collect_lit` line-store construction unless profiling
  (`perf` is blocked on this host; use `/usr/bin/time` sub-mode deltas like
  the `-c` vs full table above) shows it dominating after the scan is fixed.

## Verification and measurement

1. Unit tests: extend `tests/unit/buffer_scan_driver.idk`/`buffer_reader_test`
   for `find_any_byte`; add a small multi-literal matcher test covering
   prefix-pruning resolution and pattern order.
2. Differential cases (add to `tests/differential/manifest.jsonl`): `-F` with
   (a) prefix-overlapping literals in both orders, (b) duplicate literals,
   (c) a shorter literal before/after the longer one, (d) 1, 2, 6 and 16+
   literals, (e) `-o`/`-c`/`--count-matches`/`-r`/`--color=always`/`--json`
   on those sets, (f) `-w`/`-x`/`-i`/smart-case/non-ASCII fallbacks,
   (g) no-match sets. Compare exactly against `/usr/bin/rg`.
3. Run `python3 scripts/differential.py --suite all` (1,067/1,067 baseline)
   and `bash scripts/test.sh`.
4. Run `bash scripts/bench.sh --reps 5 --gate` before/after and record:
   `fixed_sel_big`, `fixed_big`, `fixed_multi_tree`, `literal_big`,
   `regex_alt_big`, `regex_mid_big`, `regex_big`, `nomatch_big`. Also measure
   the `-c` and no-match variants from the starting-point table to confirm
   the scan cost dropped and output/line-store cost did not regress.
5. Update `doc/performance.md` with the new results table and the remaining
   gap note; update `doc/00-index.md` follow-up summary when phases land.
6. Run `bash scripts/release.sh --verify` before calling the work complete.
