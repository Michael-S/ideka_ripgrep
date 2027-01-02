# Follow-up Plan — Parallel Candidate-Regex Line Verification

This document is a follow-up to `doc/22-candidate-regex-path-optimization.md`
and `doc/24-fixed-big-parallel-scan.md`. It targets the `regex_big` gap against
ripgrep 14.1.0: `needle_[a-z]+[0-9]+ bigfile.txt` is reported at ~1.15-1.27x
slower in the current comparison table, while the literal and fixed-string
workloads on the same 35 MiB fixture run at ~0.5-0.6x because they use the
doc/24 intra-file parallel chunk scanner.

The plan is a performance plan: observable CLI behavior, exit codes, output
bytes, deterministic parallel output order, and documented intentional
differences must remain identical.

Line numbers are from the current tree (`42bd568`); re-check them before
editing.

## Measured starting point

Fixture: `build/bench/fixtures/bigfile.txt` (34,975,146 bytes, 400,000 lines,
~86 bytes/line). `needle_[a-z]+[0-9]+` matches 7,421 lines (14,842 matches,
two per matching line); its required literal is `needle_` (14,842 occurrences).

### Where the time goes

Interleaved 31-rep medians on this host (stdout to `/dev/null`, warm cache):

| Command (`bigfile.txt`) | rg ms | ours ms | ratio |
|---|---:|---:|---:|
| `needle_[a-z]+[0-9]+` full | 11.28 | 12.55 | 1.15x |
| `-c needle_[a-z]+[0-9]+` | 10.76 | 12.32 | 1.12x |
| `-l needle_[a-z]+[0-9]+` | 3.02 | 1.43 | 0.47x |
| `-q needle_[a-z]+[0-9]+` | 4.41 | 1.74 | 0.39x |
| `-c [a-z]+_[a-z]+[0-9]+` (`regex_mid_big`) | 11.83 | 9.76 | 0.82x |
| `literal_big` full (`needle_token`) | 11.32 | 5.70 | 0.50x |
| `fixed_big` full (`-F needle_token`) | 10.99 | 5.96 | 0.54x |
| `needle_ -F` full | 10.03 | 5.58 | 0.56x |

Decomposition with `-j1` and candidate-only controls:

- The literal path is chunk-parallel (doc/24): `-j1` `literal_big` is ~9.2 ms,
  four-thread intra scan is ~5.7 ms.
- The candidate-regex path is sequential: `-j1` `needle_[a-z]+[0-9]+` is
  ~11.8 ms (vs ~9.2 ms for the `-F needle_` scan alone), and multi-threaded it
  stays ~12.1 ms — the configured `-j` threads are idle for one large file.
- The ~2.6 ms sequential delta over `needle_ -F` is per-candidate line work:
  14,842 `mat_cand_find` hits, each followed by `mem_rfind_byte`/`mem_find_byte`
  line bounds and a `dfa_half_match` verification over the rest of the line.

So the whole gap is that `sparse_emit_plain_req`/`sparse_count_plain_req` do
not participate in the doc/24 intra-file chunk framework even though the
candidate scan and the half-match DFA verify are both chunk-local once the
DFA cache and candidate cursor are private per worker.

### Upstream ripgrep

The `regex_big` pattern takes ripgrep's fast line path (see doc/22
references): a literal-prefilter `search_half` finds candidate lines and then a
single `is_match` per candidate line — efficient sequentially, but ripgrep
does not split one file across threads, so a chunk-parallel verification path
is a structural win rather than an algorithm change.

## Design (Phase A — chunk-parallel candidate-regex verification)

Reuse the doc/24 intra-file framework (`intra_scan_file`, `intra_run_chunks`,
`intra_scan_one`, `intra_take_match`) for candidate-regex patterns:

- **Eligibility (`intra_scan_eligible`)**: keep all existing gates (mapped
  regular file >= 2 MiB, not the multi-file pool, no CRLF/null-data, plain or
  count direct paths, no filename prefix, `threads > 1`). For
  `!lit_fast & cand_valid`: require a built, non-failed lazy DFA
  (`re.dfa != 0 && !re.dfa.failed`), all candidate literals non-empty and free
  of `\n` (so an occurrence never spans a line-aligned chunk boundary), and
  restrict counts to `MODE_COUNT` (not `MODE_COUNT_MATCHES`, which needs every
  match enumerated). Exclude PCRE and multiline.
- **Per-worker state (`intra_run_chunks`)**: shallow-copy the parent `Matcher`
  as the literal path does, null the local `re.dfa` and rebuild a private lazy
  DFA cache from the shared immutable compiled program with
  `rgpat::dfa_build(@lm.re)`; allocate a private `cand_next` cursor array.
  Free both at worker exit. The shared VM thread lists are never entered: the
  verification branch calls `rgpat::dfa_half_match` directly and treats a
  `-1` (DFA cap/failure) as a chunk failure that discards all results and
  falls back to the sequential scanner.
- **Chunk scan (`intra_scan_one`)**: scan the chunk `[t.start, t.end)` with
  `mat_cand_find` (chunk-relative `hay`/`len` gives each worker its own
  candidate cursor), derive the candidate line with bounded newline searches,
  start verification at the candidate offset when `cand_prefix` is set (else
  0), and on `dfa_half_match == 1` call `intra_take_match` for lazy-NUL
  detection, line numbering, record/output buffering and counters. Advance to
  the line after the candidate, matching the sequential loop's one
  verification per candidate line.
- **Fallback/merge**: unchanged from doc/24 — any worker failure/NUL or DFA
  failure marks the file's parallel result bad, results are freed without
  emitting, and the sequential `sparse_emit_plain_req`/
  `sparse_count_plain_req` path reruns.

Ordering, line numbers (`-n` record merge), `--count-matches` (sequential),
`-l`/`-L`/`-q` early-exit paths, invert/context/JSON/replacement/stats
(excluded from the direct paths) and small-file/tree/compressed workloads are
unchanged.

## Risks and non-regression rules

- **Thread safety**: no shared mutable DFA state; each worker builds its own
  `DfaProg` from the read-only `ReProgram` (`p.inst`/`p.classes`/`p.lits`) and
  never calls the VM fallback. The candidate AC tables are immutable during
  `ac_find_next`.
- **Chunk boundaries**: candidate literals are checked to contain no `\n`;
  chunks are line-aligned (boundaries moved forward to a line start), so no
  candidate occurrence or verified line straddles a boundary.
- **Semantics**: DFA verify returns yes/no exactly like `mat_has_match` for
  non-PCRE/non-literal patterns; `start_pos` derivation mirrors the sequential
  loop; lazy-NUL checks happen on confirmed matched lines only, identical to
  the sequential direct path.
- **Non-regression**: tree/ignore/compressed workloads and the literal intra
  path must be untouched; eligibility returns early for files below 2 MiB.
  Verify with interleaved probes against the parent commit in a scratch
  worktree, not just bench runs.

## Tests

- `tests/integration/parallel_diff.py` doc/26 block: >2 MiB generated files
  searched with `needle_[a-z]+[0-9]+` in plain, `-n`, `-c`, `--count-matches`,
  `-l`, `--files-without-match`, `-q`, no-match, `-v`, `-C1 -n`, `-m`, `-o`,
  `--passthru`, non-prefix candidate (`[0-9]+_[a-z]+`, `[0-9]+_token`),
  multi-candidate alternation, late-NUL fallback fixture (matched line NUL and
  non-matched-line NUL), `-a` text binary, CRLF, `--null-data`, `--no-mmap`,
  `--mmap`; all compared byte-for-byte with `-j1` and `rg -j1` across
  `-j1`/default/`-j2`/`-j4`.
- `tests/differential/manifest.jsonl` doc/26 cases (18 small-fixture cases
  covering plain/`-n`/`-c`/`--count-matches`/`-l`/`-L`/non-prefix/multi-candidate/
  NUL/`-a`/`-o`/`--passthru`/`-v`/`-C1 -n`/`--stats` with `stats_time`
  normalization/`-m`/`-q`).

## Acceptance

- `regex_big` full and `-c` at <= rg (target <0.8x) in interleaved probes and
  `bench.sh --reps 5 --gate`; `regex_mid_big`/`regex_alt_big` improve or stay
  flat; no other workload regresses beyond noise.
- `bash scripts/test.sh`, `python3 scripts/differential.py --suite all`,
  `bash scripts/release.sh` + differential against `dist/rg` all pass.
- Update `doc/performance.md` results section / remaining-gaps bullet in the
  implementation commit; the `Current comparison` table is refreshed in a
  separate commit.

## Tracking

| Phase | Status | Main change | Measured impact |
|---|---|---|---|
| A | implemented | Intra-file chunk-parallel candidate-regex verification (worker-private DFA + candidate cursor, DFA-failure/NUL fallback) | `regex_big` full 0.68x parent / 0.66x rg, `-c` 0.61x parent, `regex_mid_big` 0.69x parent, `regex_alt_big` 0.55x parent; other workloads unchanged |

## Completion records

### Phase A — chunk-parallel candidate-regex verification

- `src/search/search.idk`: `IntraTask`/`IntraRun` gain `verify_re`; new
  `intra_cand_lits_ok`; `intra_scan_eligible` admits `!lit_fast & cand_valid`
  when a non-failed lazy DFA exists, candidate literals are newline-free,
  counts are `MODE_COUNT` only, and PCRE/multiline are excluded;
  `intra_run_chunks` builds a private `DfaProg` per worker from the shared
  `ReProgram` (`re.dfa` nulled locally, `rgpat::dfa_build`) plus a private
  `cand_next` array and frees both at worker exit; `intra_scan_one` adds the
  `verify_re` branch (chunk-local `mat_cand_find`, bounded line bounds,
  `rgpat::dfa_half_match` from the candidate offset for prefix literals, then
  `intra_take_match`), aborting the chunk on a `-1` DFA result so
  `intra_scan_file` returns 0 and the sequential scanner reruns;
  `intra_scan_file` sets the verify flag and only runs `mat_prepare_rare` on
  the literal path.
- Interleaved 31-rep medians after Phase A: `regex_big` full rg 11.28 / ours
  7.41 ms = 0.66x; `-n` 15.32/8.06 = 0.53x; `-c` 10.76/6.63 = 0.62x;
  `regex_mid_big` full 12.13/6.32 = 0.52x; `-c` 11.54/5.81 = 0.50x;
  `regex_alt_big` full 29.19/10.17 = 0.35x; `literal_big` 10.19/6.05 = 0.59x,
  `fixed_big` 10.45/5.78 = 0.55x, `nomatch_big` 9.85/5.60 = 0.57x.
- Interleaved 15-rep parent-commit probe (`head` vs `base`): `regex_big` full
  0.68x base (`-c` 0.61x), `regex_mid_big` 0.69x, `regex_alt_big` 0.55x;
  `literal_big`/`fixed_big`/`fixed_sel_big`/`invert_big`/`invert_count`/
  `context_big`/`nomatch`/`binary_big`/`ignore_tree`/`compressed_tree` within
  0.96-1.07x (noise); a 31-rep rerun of the tree workloads gave
  `fixed_multi_tree` 1.01x, `regex_tree` 0.99x, `literal_tree` 1.00x.
- Tests: 18 `doc26_cand_*` manifest cases appended; 28 `doc26-big-*`
  `parallel_diff` checks over >2 MiB generated fixtures (90 checks with the
  default/`-j1`/`-j2`/`--threads=2`/`-j4` matrix). `bash scripts/test.sh`
  passes (`parallel_diff` 646/646, core 1282/1282, compressed 40/40; one
  pre-existing flaky `test_walk` explicit-order failure passed on rerun);
  `python3 scripts/differential.py --suite all` passes 1337/1337;
  `bash scripts/release.sh` + `differential.py --binary "$PWD/dist/rg"
  --suite all` passes 1337/1337. `bash scripts/bench.sh --reps 5 --gate`
  passes all 16 gates with `regex_big` 12/9 ms = 0.75x.
- Known gaps: `--count-matches` on candidate regexes stays on the sequential
  enumerating path (documented before doc/26); the regex VM/PCRE paths and
  unmapped/large-but-not-mapped inputs are unchanged.
