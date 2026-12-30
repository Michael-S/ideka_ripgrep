# Follow-up Performance Improvement Plan

This document is a follow-up to step 14 (`14-performance-and-parallelism.md`)
based on an inspection of ripgrep's source (~/Documents/projects/ripgrep, version
16.0.0) and its dependencies (memchr 2.8.3, aho-corasick 1.1.5,
regex-automata 0.4.19, regex-syntax 0.8.12, bstr 1.14.0), and on measurements
of the current IDEKA binary against `/usr/bin/rg` 14.1.0.

It is not a new feature-parity step. Observable CLI behavior, exit codes and
output bytes must remain identical to the existing implementation and the
differential oracle. The only target is performance, plus preserving the
already-documented intentional differences.

## Measured starting point

`bash scripts/bench.sh --reps 1` on the current tree:

| Workload | rg ms | ideka ms | ratio | Note |
|---|---:|---:|---:|---|
| literal_big (35 MiB) | 12 | 58 | 4.55x | user ~0 ms, system ~30 ms |
| fixed_big (`-F`) | 21 | 60 | 2.80x | same read/page-fault cost |
| regex_big (35 MiB) | 12 | 107 | 8.55x | ~60 ms user + ~40 ms system; gate fails |
| binary_big (`-a`, 20 MiB) | 8 | 21 | 2.60x | full-file read cost |
| compressed_tree (`-z`) | 24 | 77 | 3.20x | single-threaded |
| tree workloads | 14 | 11-15 | 0.8-1.1x | already good |

Targeted measurements on `bigfile.txt` (400k lines, 7,421 matching lines):

- `-q needle_token`, `-l`, `-c` and a no-match search are all 34-45 ms, showing
  the whole-file read is paid before any matching or early exit.
- `/usr/bin/time -v`: ideka has 8,666 vs rg 311 minor page faults, and
  User 0.00 s / System 0.03 s on literal search. rg uses an mmap of the file.
- regex search: User 0.06 s / System 0.04 s. The user time is the Pike VM
  scanning each candidate line from offset 0; the system time is the same
  full-file read/copy.

## Global constraints for every phase

- Keep the existing Pike VM and PCRE2 paths as reference/fallback engines until
  the new paths pass the full differential suites.
- Every phase ends with `bash scripts/test.sh` passing, including:
  - `regex_diff.py` (3039 checks), `pcre_diff.py` (4398), `search_diff.py`
    (367), `output_diff.py` (232), `encoding_diff.py` (501),
    `compress_diff.py` (580), `replace_diff.py` (66), `json_diff.py` (104),
    `parallel_diff.py` (236), `test_release.py`;
  - manifest core 885/885 and compressed 40/40, and the slow/perf manifests;
  - `bash scripts/bench.sh --gate`.
- Do not change output ordering, binary-policy behavior, encoding behavior, or
  error text. If a faster path needs to skip work, it must be provably
  equivalent to the slow path on the same inputs (record only safe skips).
- Add focused unit/differential tests for every new code path and boundary
  condition (see per-phase acceptance below).
- Record before/after measurements in `doc/performance.md` and a completion
  note in this file.
- Prefer one phase per commit; keep each commit compiling and testable.

## Phase 1 — mmap input and lazy/early-exit I/O (highest priority)

Reference in ripgrep:
- `crates/core/flags/hiargs.rs:239-259` — default mmap mode is Auto only when
  there are at most 10 explicit paths and all are regular files; otherwise
  streaming read.
- `crates/searcher/src/searcher/mmap.rs` — `mmap` the file and advise
  `MADV_SEQUENTIAL`; fallback on failure.
- `crates/searcher/src/searcher/mod.rs:704+` — search directly over the mapped
  slice.
- `crates/searcher/src/line_buffer.rs:6` and
  `crates/searcher/src/searcher/glue.rs:119-171` — 64 KiB streaming line
  buffer, binary detection over the initial 64 KiB, and `BinaryDetection::Quit`
  stops reading at the first NUL; early match modes can stop without reading
  the rest.

Current code:
- `src/search/search.idk:1641` `read_file_all` always `lseek`s and `read()`s
  the entire file into a `malloc` `ByteBuf`. `bb_reserve` doubles capacity from
  4096, so a 35 MiB file allocates a 64 MiB buffer and touches every anonymous
  page.
- `src/search/search.idk:1700` `apply_encoding` can mutate the buffer in place.
- `src/search/search.idk:1684` `has_nul_byte` only runs after the full read.
- `src/search/search.idk:4060` binary detection happens after the full read.
- `-q`/`-l`/`-m` still read the whole file before `process_file` can stop.

Implementation steps:
1. Add a read-only input view abstraction (`InputView`: pointer, length,
   file-owned mmap or owned `ByteBuf`, plus a leading BOM/content offset).
   Keep `ByteBuf` for owned/transcoded data. Search code consumes the view
   without assuming it can be mutated.
2. Add `mmap`/`munmap`/`madvise` externs and an mmap open path for regular
   files:
   - use mmap when searching explicit regular file arguments and on the
     file-count heuristic matching rg (<= 10 explicit paths), or when a single
     file is large enough for mmap to beat buffered reads;
   - fall back to `read_file_all` on mmap failure, non-regular files, stdin,
     `-z`/`--pre` input, or when encoding produces new bytes;
   - advise `MADV_SEQUENTIAL` on success.
3. Encoding: in the default/auto case, a UTF-8 BOM is handled as an offset into
   the mmap instead of shifting 35 MiB in place. Explicit transcoding keeps the
   existing allocated-buffer path.
4. Binary detection: scan the first 64 KiB immediately to match rg's early
   quit behavior, then retain the existing full-range behavior where required
   for output offsets. On the streaming path stop reading on the first NUL when
   the binary policy is Quit.
5. Add a 64 KiB streaming line-buffer path for non-mmap files and early-exit
   modes (`-q`, `-l`, `-m 1`, `--files-without-match` only needs full scan) so
   `-q`/`-l` do not read the rest of a huge file after a hit. Streaming must
   preserve line continuation and CRLF/`--null-data` semantics.
6. Avoid over-allocation in the non-mmap fallback: reserve the exact file size
   (or read in a bounded 64 KiB loop) instead of doubling to a power of two.
7. Make sure `--encoding` transcoding, `-z`/`--pre`, stdin, and `--json`
   continue to use owned buffers without sharing mmap memory with the worker
   pool after unmap.

Files likely touched:
- `src/search/search.idk` (`read_file_all`, `read_fd_all`, `process_file`,
  `has_nul_byte`, `apply_encoding`, `sparse_collect_*`, line building),
- `src/io/buffer.idk` (reserve/append and optional view helpers),
- `src/codec/encoding.idk` (offset-based BOM handling),
- `src/walk/walker.idk` if the walker supplies file metadata for the heuristic.

Risks:
- `mmap` of a file truncated during search can SIGBUS; this is the same
  tradeoff rg accepts for `--mmap`/auto. Keep an option/fallback to buffered
  reads and never mmap stdin or generated streams.
- Thread safety: mapped slices are read-only and shareable across workers;
  unmap only after all workers are joined.
- Encoding BOM offsets must be reflected in reported byte offsets (`-b`,
  `--json` offsets, binary offsets) exactly like the current stripped buffer.

Acceptance:
- `bash scripts/bench.sh --reps 3`: literal_big/fixed_big/binary_big ratios
  near 1-2x; regex_big loses the ~30-40 ms system cost and passes the existing
  8x gate; no tree workload regresses beyond noise.
- `/usr/bin/time -v` on `bigfile.txt` shows the page-fault count near rg's and
  system time near zero.
- `bash scripts/test.sh`; `python3 scripts/differential.py --suite all`;
  `python3 scripts/differential.py --binary dist/rg --suite all`;
- targeted checks for `-q`, `-l`, `-m`, `--mmap`/`--no-mmap` if flags are
  exposed (unless already accepted as a no-op via the CLI matrix, in which case
  document that behavior).

#### Phase 1 completion record (done)

Status: implemented and committed.

What changed:
- `src/io/buffer.idk`: `ByteBuf` now tracks an optional read-only mapping
  (`map_ptr`/`map_size`) and `bb_free` unmaps it; added `bb_empty`,
  `bb_reserve_exact` and mapped-buffer materialization in `bb_reserve`.
- `src/search/search.idk`: added `try_mmap_file` (regular-file fstat check,
  mmap + `madvise(MADV_SEQUENTIAL)`, auto/force/never mode) and
  `encoding_allows_mmap`; `process_file` uses mmap when allowed and falls back
  to the owned read path; `read_file_all` pre-sizes exactly instead of doubling.
  Auto mmap applies to explicit regular file paths when `--paths <= 10` or to
  files `>= 1 MiB`; `--mmap` forces mapping for eligible regular files and
  `--no-mmap` disables it. Compression/preprocessing and explicit transcoding
  labels still use owned buffers.
- `src/search/search.idk`: UTF-8 BOM stripping on a mapped buffer is an offset
  view instead of an in-place shift; the owned transcoding path still handles
  UTF-16 and other encodings and releases the mapping after decoding.
- `src/search/search.idk`: quiet mode skips the up-front whole-file prefilter
  scan so the sparse literal/regex scanner can return at the first match.
- `src/cli/cli.idk`: added `Options.mmap_mode` (0 auto, 1 `--mmap`, 2
  `--no-mmap`); both flag spellings remain last-occurrence-wins.
- `tests/integration/test_search.sh`: compares `--mmap`/`--no-mmap` against rg
  for BOM, double-BOM, UTF-16, binary, empty, directory (sorted) and missing
  path cases.

Measured results (`bash scripts/bench.sh --reps 3`):

| Workload | rg ms | before ms | after ms | before ratio | after ratio |
|---|---:|---:|---:|---:|---:|
| literal_big | 13 | 58 | 15 | 4.55x | 1.16x |
| fixed_big | 15 | 60 | 22 | 2.80x | 1.47x |
| regex_big | 12 | 107 | 74 | 8.55x | 5.77x |
| binary_big (`-a`) | 8 | 21 | 10 | 2.60x | 1.20x |
| compressed_tree | 25 | 77 | 73 | 3.20x | 2.89x |
| literal_tree | 11 | 11 | 10 | 0.81x | 0.90x |
| fixed_multi_tree | 17 | 11 | 12 | 0.88x | 0.73x |
| regex_tree | 11 | 15 | 18 | 1.08x | 1.59x |
| ignore_tree | 8 | 4 | 4 | 0.58x | 0.59x |

`/usr/bin/time -v` on `-q needle_token bigfile.txt`: minor page faults fell
from 8,666 to 659; regex_big user time is unchanged at ~60 ms (Phase 2), while
its system time dropped to ~0 and the 8x gate now passes at 5.77x.

Verification run:
- `bash scripts/test.sh`: all unit tests, integration suites, release test,
  parallel differential, manifest core 885/885 and compressed 40/40 passed.
- `bash scripts/bench.sh --gate`: all workloads pass.
- New mmap cases in `tests/integration/test_search.sh` pass byte-for-byte vs
  `/usr/bin/rg` for both `--mmap` and `--no-mmap`.

Deferred from this phase (explicit): the 64 KiB streaming line-buffer path for
non-mmap inputs/stdin/compressed/preprocessed early-exit is not implemented;
those inputs still read fully before searching. Regular files (the benchmark
path and most invocations) now use mmap and get lazy faults/early exit; this
streaming remainder can be scheduled with Phase 4/6.

## Phase 2 — Regex fast path: slot-less match, lazy DFA, UTF-8 byte classes

Reference in ripgrep:
- `crates/regex/src/config.rs:247-263` configures regex-automata's meta engine:
  bounded DFA (1 MiB / 1000 states), 1 GiB hybrid cache, 10 MiB one-pass DFA.
  The meta engine selects between literal prefilters, lazy/hybrid DFA,
  one-pass DFA, bounded backtracker and Pike VM.
- `crates/regex/src/matcher.rs:491-509` `find_candidate_line` uses
  `search_half` (match existence/end) when captures are not needed, and
  `shortest_match` for confirmed matches.
- `regex-syntax` compiles Unicode classes into UTF-8 byte-sequence ranges
  (`Utf8Sequences`), so byte DFAs do not decode UTF-8 per position.

Current code:
- `src/pattern/regex.idk:2884` `re_find_at` always maintains 128-slot capture
  arrays, copies them into `ReMatch`, and starts a new Pike VM thread at every
  byte position.
- `src/pattern/regex.idk:2649-2710` `vm_add_thread_rec` copies all slots for
  every thread; `vm_char_match` decodes UTF-8 and searches class ranges on
  every thread step.
- `src/search/search.idk:3884` `sparse_collect_req` calls `scan_line` (and
  thus full capture matching) on every candidate line, always from offset 0.

Implementation steps:
1. Immediate low-risk fast paths (can land before the DFA):
   - Add `re_has_match`/`re_find_span` paths that do not initialize or copy
     capture slots; cap working slot arrays to `2 * (ngroups + 1)` instead of
     `RE_MAX_SLOTS`.
   - Eliminate the per-call 128-slot zeroing/copy loops when the caller only
     needs `start`/`end`.
   - When `req_lit` is an exact prefix literal (e.g. `needle_` extracted at
     the start of the pattern), start the line scan at the literal occurrence
     rather than scanning from line start; reject candidates that cannot
     contain the literal first.
   - In `sparse_collect_req`, when the required literal is the whole pattern or
     otherwise confirms the match (plain literal path already does this), avoid
     re-running the VM per line.
2. Add byte equivalence classes and a lazily determinized/hybrid DFA:
   - Compute byte classes from the instruction set (char/class byte ranges,
     `any`, assertions) and encode transitions over class indices.
   - Build DFA states on demand from the existing NFA instruction list with
     leftmost-first priority; cache state/transition rows up to a bounded
     state/memory limit (fallback to the Pike VM on overflow).
   - Include start states for line/CRLF/`--null-data` anchors and assertions;
     fall back to the Pike VM for unsupported assertions, captures, or
     multiline edge cases.
   - For match spans/captures, keep the Pike VM or use a one-pass/reverse
     traversal; do not force capture extraction in the plain line-match path.
3. Compile Unicode character classes into UTF-8 byte-range transitions for
   the DFA so byte scanning does not call `utf8_decode`/binary-search ranges
   per character. Preserve invalid-UTF-8 and non-Unicode (`--no-unicode`)
   behavior with differential coverage.
4. Add byte-level prefilters inside the matcher (see Phase 3 for literal
   extraction): single literal via memmem/memchr; multi-literal via an
   Aho-Corasick/Teddy-style matcher; verify candidate lines with the DFA.
5. Apply the same candidate/confirmed line strategy as rg's
   `find_by_line_fast` (`crates/searcher/src/searcher/core.rs:463-530`):
   find candidate position in the remaining buffer, locate the line with
   `memchr`/`memrchr`, verify only that line, and advance past it.

Files likely touched:
- `src/pattern/regex.idk` (new DFA state cache, byte classes, slot-less API,
  UTF-8 class compilation),
- `src/search/search.idk` (`Matcher` wrapper, `sparse_collect_req`,
  `scan_line`, `mat_find_at`/`mat_next` fast paths),
- new unit tests in `tests/unit/` and differential test additions.

Risks:
- Leftmost-first semantics and empty-match handling must remain byte-identical;
  test against `regex_diff.py` and the manifest regex/multiline suites after
  every change.
- DFA cache memory must be bounded per worker (especially with parallel
  search); reuse per-worker caches and clear them on pattern/free.
- Unicode classes and CRLF anchors are the most likely source of subtle
  mismatches; keep the Pike VM fallback gate tested.

Acceptance:
- `regex_diff.py` 3039/3039, `pcre_diff.py` 4398/4398, manifest regex/
  multiline/search suites all pass, including `--no-unicode`, CRLF,
  `--null-data`, `-U`, `-w`, `-x`, `-i`, `-S`, `-F`, empty matches.
- `time -v` on regex_big: user time drops from ~60 ms to a few ms (target
  regex_big ratio well under 3x); `scripts/bench.sh --gate` passes comfortably.
- Add a regression micro-benchmark for candidate-heavy regexes and Unicode
  classes in `doc/performance.md`.

#### Phase 2 completion record (done)

Status: implemented and committed.

What changed:
- `src/pattern/regex.idk`: added a byte-level lazy DFA (`DInst` BYTE/SPLIT/MATCH
  bytecode) built from the compiled NFA. Unicode `OP_CHAR`/`OP_CLASS`/`OP_ANY`
  are decomposed into UTF-8 byte-range transitions (surrogate and invalid-UTF-8
  bytes rejected exactly like the VM); byte equivalence classes collapse the
  alphabet; ordered-subset states and transitions are built lazily per
  `ReProgram` with bounded caches (1024 states, 65,536 transitions, 500,000
  parent cells, 2048 DInst instructions, then fallback). Leftmost-first
  semantics are preserved by ordered closure/truncation at the first match and
  per-transition parent maps that track the start offsets of active threads.
  Added `re_find_span` / `re_iter_next_span` public APIs and a slot-less Pike
  VM (`ReSpanList`, no capture-slot copying) as the fallback path.
- `src/pattern/regex.idk`: DFA is freed with the program (`re_prog_free`,
  `prog_clear_pattern`), compiled per worker/matcher and never shared across
  threads; `re_find_at` with capture slots remains unchanged for replacements,
  JSON and colored spans.
- `src/search/search.idk`: `mat_find_at` now uses `re_find_span`; added
  `Matcher.req_lit_prefix` and `scan_line_from` so required-prefix literal
  searches start the line scan at the first required-literal occurrence
  (`sparse_collect_req`) instead of offset 0.
- `tests/unit/regex_driver.idk`: `--spans` now exercises the span/DFA API so
  `regex_diff.py` covers both DFA and VM fallback paths.
- `tests/unit/regex_test.idk`: added unit coverage for DFA-built patterns,
  anchored VM fallback presence, Unicode classes/literals/dot, empty matches,
  byte-mode case folding, and span iteration.
- `scripts/regex_microbench.sh`: candidate-heavy and Unicode-class regression
  micro-benchmark; results recorded in `doc/performance.md`.

Measured results (`bash scripts/bench.sh --reps 5 --gate`):

| Workload | rg ms | Phase 1 ms | after ms | after ratio |
|---|---:|---:|---:|---:|
| literal_big | 16 | 15 | 15 | 0.93x |
| fixed_big | 10 | 22 | 16 | 1.66x |
| regex_big | 11 | 74 | 25 | 2.20x |
| binary_big | 12 | 10 | 9 | 0.74x |
| compressed_tree | 22 | 73 | 61 | 2.76x |
| regex_tree | 10 | 18 | 9 | 0.90x |

`regex_big` ratio is 2.2x in this run (observed 2.2-3.4x across runs on the
shared host, all under the 8x gate). `/usr/bin/time -v` on
`needle_[a-z]+[0-9]+ bigfile.txt`: User 0.02 s (was 0.06 s), System 0.00 s,
1,219 minor faults. Micro-benchmark (`scripts/regex_microbench.sh --reps 3`):
candidate-heavy `needle_[a-z]+[0-9]{99}` 14 ms rg / 22 ms ours; Unicode class
`needle_[α-ω]+[0-9]+` 10 ms rg / 59 ms ours.

Verification run:
- `bash scripts/test.sh`: all unit/integration suites, release test, parallel
  differential, manifest core 885/885 and compressed 40/40 passed;
  `regex_diff.py` 3039/3039 now through the span API.
- `bash scripts/bench.sh --gate`: all workloads pass.

Deferred/fallback decisions from this phase (explicit):
- The DFA falls back to the slot-less Pike VM for patterns with assertions
  (`^`/`$`/`\b`/`\A`/`\z`), Unicode case-folded `OP_CHAR` literals, and byte
  programs exceeding the 2048-instruction/DFA cache limits (for example broad
  Unicode classes such as `\w` or `[[:alpha:]]`, which would otherwise create
  tens of thousands of byte instructions). Byte-mode case-folded ASCII chars
  are handled directly by the DFA.
- Capture extraction (`re_find_at`, `mat_next_caps`, replacements/JSON/color
  spans) still uses the original Pike VM; Phase 3 literal extraction and
  multi-literal prefilters were implemented in Phase 3 (completion record
  below).

## Phase 3 — Literal extraction, multi-literal engine, non-matching-byte analysis

Reference in ripgrep:
- `crates/regex/src/literal.rs:44-124` `InnerLiterals` (skips extraction when
  the engine is already accelerated; builds a fast candidate regex from
  extracted literals), `138-168` extractor limits (64 literals, 100-byte
  literals, class/repeat limits), `553-590` good/really-good/poisonous
  heuristics, `587-625` sequence choice.
- `regex-syntax` literal sequences track exact vs inexact literals, prefixes
  and suffixes, alternation unions, bounded repetition expansion and small
  character-class expansion.
- `crates/regex/src/non_matching.rs`: computes the set of bytes that can never
  appear in a match; the searcher uses it to keep the fast line path.
- Dependencies: `memchr::memmem::Finder` (precomputed search), aho-corasick
  Teddy/nibble-SIMD prefilter and packed/contiguous automata for larger literal
  sets, `memchr`/`memchr2`/`memchr3`/`memrchr`.

Current code:
- `src/search/search.idk:695` `extract_req_lit` only handles top-level literal
  byte runs and bails on groups, alternation, counted/hex escapes and
  non-ASCII.
- `src/search/search.idk:938` `mat_lit_find` loops over every literal and calls
  glibc `memmem` over the whole remaining buffer for each; with k patterns each
  find is O(k * remaining) and repeated per match.
- `src/search/search.idk:883` `mat_setup_fast` selects single/multi literal
  mode only for simple ASCII plain/fixed patterns.

Implementation steps:
1. Replace `extract_req_lit` with a small HIR/sequence-based extractor:
   - track exact vs inexact literals and prefix/suffix positions;
   - handle concatenation (cross products with limits), alternation (union up
     to 64 literals), bounded repetitions, small Unicode/byte classes (with a
     configurable limit), groups/captures, and escaped bytes;
   - discard sequences containing empty or "poisonous" frequent single-byte
     literals, using a byte-frequency rank table similar to
     `regex_syntax::hir::literal::rank`;
   - keep the conservative rejection rules where an incorrect literal would
     be unsound (never emit a literal that is not truly required).
2. Add a multi-literal matcher:
   - for 1 literal: precomputed `memmem::Finder`-equivalent or glibc memmem
     with the same `lit_fast` semantics, called from the saved cursor;
   - for 2-4 short literals: Teddy-style SIMD nibble filter (or a port of
     memchr/aho-corasick's prefilter) plus verification, preserving
     leftmost-first tie-breaking;
   - for larger sets: Aho-Corasick automaton (contiguous NFA/DFA with failure
     links) so all literals are searched in one pass;
   - cache the compiled automaton per Matcher and reuse it across workers if
     read-only; otherwise build once per worker.
3. Add `non_matching_bytes`-style analysis (a 256-bit ByteSet) from the regex
   AST/compiled program for the searcher to decide when the line terminator
   cannot be matched, enabling the fast line path for more cases (anchored or
   multiline patterns) without changing results.
4. Keep the existing prefilter skip at the file level, but make it use the new
   literal set and avoid scanning the same file twice for multi-literal
   patterns (one pass over the buffer for the presence check / first match).
5. Add unit tests for extraction correctness (required literal must occur in
   every match) and differential cases for alternations, groups, bounded
   repeats, classes, escapes, case folding and `--no-unicode`.

Files likely touched:
- `src/search/search.idk` (`extract_req_lit`, `mat_setup_fast`,
  `mat_lit_find`, prefilter checks),
- `src/pattern/regex.idk` or a new `src/pattern/literal.idk` for literal
  sequence extraction/matcher state,
- unit tests and `tests/differential/manifest.jsonl`.

Risks:
- Any extraction bug can falsely skip matching files. Keep the extractor
  conservative, add a debug assertion/test mode that compares prefilter
  decisions against running the full regex, and gate with the full differential
  suite.
- Multi-literal leftmost-first semantics must match regex alternation
  (`-e a -e ab` ordering and non-overlapping matches).

Acceptance:
- Full `bash scripts/test.sh` and `python3 scripts/differential.py --suite all`.
- New extraction/multi-literal unit tests pass.
- Add or extend a large-file multi-pattern benchmark (e.g. `-F -e ... -e ...`
  and regex alternation on `bigfile.txt`) and record before/after in
  `doc/performance.md`.
- Existing fixed/literal tree and big-file benchmarks do not regress.

#### Phase 3 completion record (done)

Status: implemented and committed.

What changed:
- `src/pattern/regex.idk`: added an AST-based analysis pass run after
  compilation (`lit_analyze`) that stores per-program results on `ReProgram`:
  a required literal set (`ReLitSet`, up to 64 literals of up to 64 bytes,
  with `lits_prefix`), a 256-bit non-matching-byte bitmap (`nm_bytes`, bit set
  = byte cannot occur in a match), `can_empty` (nullable match) and
  `has_assert`. Extraction is conservative: prefix literals from concatenation
  runs/alternations/groups/repeats/small classes (<=8 code points)/escapes and
  ASCII case-folded chars (fold variants expanded, capped), a general required
  literal set anywhere in the pattern (middle/suffix runs, alternation union,
  mandatory repeats), and rejection of nullable, broad-class/`.`/non-ASCII
  folded patterns and poisonous single-byte literals (space/alnum/`.`/`,`).
  `nm_bytes` is a conservative superset (high bytes are marked possible for
  Unicode classes/case folding; `.` excludes only newline unless dotall).
- `src/search/search.idk`: replaced the byte-level `extract_req_lit` scanner
  with the compiled-program analysis. `Matcher` now carries a candidate
  literal set (`cand_*`, `cand_prefix`) plus a multi-literal engine:
  - Aho-Corasick automaton (`AcMatcher`, `ac_build`/`ac_present`/`ac_find_next`)
    with a bounded dense transition table (<=1024 nodes), failure links, and a
    per-worker build cap of 16384 nodes; earliest-start match with
    leftmost-first tie-breaking by pattern index.
  - For sets below 16 literals (and on AC build fallback), per-literal glibc
    `memmem` with a per-`Matcher` next-occurrence cursor
    (`lit_next`/`cand_next`) so each literal is scanned amortized once over a
    buffer; used by both the fixed-pattern fast path and candidate scanning.
  - File-level prefilter and `scan_line_from` use the candidate set; the
    redundant up-front whole-file prefilter pass is skipped when the sparse
    scanner will run anyway (single pass over the buffer).
  - `sparse_collect_req` scans candidate literal occurrences across the
    buffer (prefix sets start line verification at the literal offset);
    `mat_whole_safe` uses `nm_bytes`/`has_assert`/`can_empty` to allow the
    whole-buffer sparse line scanner for regex patterns without assertions
    whose matches cannot contain the record delimiter (and CR in `--crlf`).
- `tests/unit/regex_test.idk`: added analysis unit coverage (49 checks) for
  literal extraction (alternation, groups, bounded repeats, small classes,
  escapes, middle/prefix literals, empty branch, inline/explicit case
  folding, Unicode and byte mode) and non-matching bytes.
- `tests/differential/manifest.jsonl`: added 36 `phase3_*` core cases for
  extraction/multi-literal paths (regex alternation/groups/bounded repeats/
  escapes/case folding/`--no-unicode`/`--crlf`/`--null-data`, 19-literal `-F`
  AC set, leftmost-first ties, multi `-e` unions, `-w` fixed sets).
- `scripts/bench.sh`: added `fixed_sel_big`, `regex_alt_big` and
  `regex_mid_big` large-file multi-pattern/regex workloads.

Measured results (`bash scripts/bench.sh --reps 3 --gate`):

| Workload | rg ms | Phase 2 ms | after ms | after ratio |
|---|---:|---:|---:|---:|
| literal_big | 15 | 16 | 21 | 1.39x |
| fixed_big | 14 | 16 | 21 | 1.48x |
| fixed_multi_tree | 12 | 15 | 12 | 1.03x |
| fixed_sel_big (`-F` 6 literals) | 36 | 100 | 62 | 1.71x |
| regex_alt_big (3-way alternation) | 41 | 480 | 58 | 1.40x |
| regex_mid_big (middle `_` literal) | 24 | 27 | 29 | 1.21x |
| regex_big | 19 | 40 | 23 | 1.19x |
| regex_tree | 15 | 9 | 11 | 0.73x |
| binary_big | 8 | 10 | 10 | 1.32x |
| compressed_tree | 22 | 81 | 55 | 2.47x |

Before numbers are the Phase 2 tree (`8c84ba2`) run with the same added
workloads (`--bin-only --reps 3`); all gates pass. `regex_alt_big` RSS fell
from ~65 MiB to ~40 MiB by avoiding the full `LineStore`. Micro-benchmark
(`scripts/regex_microbench.sh --reps 3`): candidate-heavy 12 rg / 19 ours and
Unicode class 6 rg / 5 ours (own prefix literal now extracted for the
non-ASCII pattern).

Verification run:
- `bash scripts/test.sh`: all unit/integration suites, release test, parallel
  differential, manifest core 921/921 (+36) and compressed 40/40 passed.
- `python3 scripts/differential.py --suite all`: 976/976 passed;
  `--binary <abs>/dist/rg --suite all`: 976/976 passed.
- `bash scripts/bench.sh --reps 3 --gate`: all workloads pass.

Deferred/fallback decisions from this phase (explicit):
- AC is built only for candidate/fixed sets of >=16 literals; smaller sets use
  the amortized per-literal `memmem` cursor (SIMD faster than the interpreted
  AC byte loop at small k). AC build overflow (>16384 nodes or allocation
  failure) falls back to per-literal scanning.
- Literal extraction returns no candidates for nullable patterns, `.`/broad
  classes (e.g. `\w`), non-ASCII case-folded chars, or sets whose only
  literals are poisonous single common bytes. `nm_bytes` marks high bytes
  wholesale for Unicode classes/case folding, so the whole-buffer sparse path
  is limited to patterns with strictly ASCII match bytes (plus those already
  safe without candidates); patterns with assertions (`^`/`$`/`\b`) still use
  candidate-line scanning. PCRE2 patterns (`-P`) do not use the AST analysis.
- Capture extraction (`re_find_at`, `mat_next_caps`, replacements/JSON/color
  spans) still uses the Pike VM.

## Phase 4 — Searcher fast-line, invert and context architecture

Reference in ripgrep:
- `crates/searcher/src/searcher/core.rs:361-410` fast line-by-line loop;
  `411-462` fast invert emits whole non-matching ranges around matches;
  `463-530` candidate/confirmed line finder.
- `crates/searcher/src/lines.rs` line locate/count/preceding with SIMD memchr.
- `crates/searcher/src/line_buffer.rs` streaming with bounded retained context.

Current code:
- `src/search/search.idk:3779-3955` `sparse_eligible` handles only default
  no-context/no-invert literal and required-literal searches.
- `src/search/search.idk:4159-4165` all other line modes build all line records
  (`build_lines_manual`/`build_lines_from_reader`) and call `scan_line` per line.
  Invert and no-match scans therefore run the matcher 400k times and allocate a
  LineStore for every line.

Implementation steps:
1. Generalize the sparse/whole-buffer path to invert mode:
   - locate matched lines using the fast candidate/confirmed finder;
   - emit the complementary line ranges in bulk for `-v`, `--files-without-match`
     and count/invert modes without per-line matcher calls.
2. Generalize context (`-A/-B/-C`), `--passthru`, and `-m` behavior:
   - keep only the needed before-context lines in a small circular/line-offset
     buffer instead of a full LineStore;
   - when `-m`/`--stop-on-nonmatch`/`-q` reaches its limit, stop scanning at
     the earliest valid point while still producing required after-context and
     summary/exit status.
3. For modes that still need a line range (JSON events, replacement), build
   line records lazily from offsets rather than materializing every line.
4. Keep multiline search (`-U`) using the whole-buffer path; use
   `non_matching_bytes` from Phase 3 to keep line-mode fast paths where valid.
5. Make `--stats` and `--json` able to use the same search core; leave their
   parallel aggregation to Phase 5.

Files likely touched:
- `src/search/search.idk` (line store, sparse/scanner loops, emission paths
  around lines 3400-4300),
- possibly `src/io/buffer.idk` for line offset helpers.

Risks:
- Context separators (`--`), heading boundaries and line numbers are sensitive
  to exact line-boundary semantics; differential output tests are the oracle.
- Do not change the order of events or the handling of `-m 0`/`-m N` and
  `--include-zero`.

Acceptance:
- `search_diff.py` 367/367, `output_diff.py` 232/232, `parallel_diff.py`
  236/236, manifest search/output/walk/context cases, `json_diff.py` 104/104,
  `replace_diff.py` 66/66.
- Add a large-file invert/no-match benchmark and a context benchmark; record
  results in `doc/performance.md`.

#### Phase 4 completion record (done)

Status: implemented and committed.

What changed:
- `src/search/search.idk`: added sparse invert collection. Invert line mode
  (no context/passthru/JSON/replacement/multiline/stop-on-nonmatch) now finds
  matching lines with the whole-buffer literal/candidate scanner in non-invert
  mode, then builds only the complementary non-matching lines (or just counts
  them for count/files modes and quiet output). This avoids running the matcher
  per line and skips LineStore allocation for count/files modes; `-m`/`-q`
  stop the complement walk at the same point as the sequential loop.
- `src/search/search.idk`: added a sparse context store (`LineStore.sparse_ctx`)
  for `-A/-B/-C` without invert/multiline/passthru/JSON/replacement/`-m`/quiet.
  Only matched lines and their context windows are materialized; records carry
  absolute line numbers and `emit_store_output` groups/emits them by line
  number with a single-pass record cursor (separator and heading behavior
  unchanged). Spans/global offsets are copied from the matched-line scan.
- `src/search/search.idk`: the remaining line-mode path builds line records
  lazily one line at a time, stopping descriptor construction as soon as
  `-m`, `-q`, `--stop-on-nonmatch` or forced after-context ends the scan.
  Extracted `line_bounds` and reused it in `build_lines_manual`, the lazy loop,
  invert complement walk, and sparse context walk.
- `src/search/search.idk`: `--stats` match counts now report 0 for invert mode
  (matching rg 14.1.0; `--count-matches -v` still reports the inverted line
  count).
- `tests/differential/manifest.jsonl`: added 33 `phase4_*` core cases covering
  literal/fixed/regex sparse invert (`-v`, `-c`, `--count-matches`, `-o`,
  `-b`, `-m 1`, `-l`, `--files-without-match`, `-q`, `--stats`), sparse
  context (`-C1`, `-A/-B` edges, `-o`, `-b --column`, custom separator,
  `-m 1`, `--stats`, `--json`), CRLF, `--null-data`, empty file/no trailing
  newline, and `--passthru`.
- `scripts/bench.sh`: added `invert_big`, `invert_count_big`, `context_big`,
  and `nomatch_big` large-file workloads.

Measured results (`bash scripts/bench.sh --reps 3`; before = Phase 3 tree
`8a83dce` built in a scratch worktree):

| Workload | rg ms | Phase 3 ms | after ms | after ratio | Phase 3 RSS KiB | after RSS KiB |
|---|---:|---:|---:|---:|---:|---:|
| invert_big (`-v` 35 MiB) | 54 | 232 | 208 | 3.83x | 162984 | 162484 |
| invert_count_big (`-v -c`) | 29 | 108 | 23 | 0.79x | 70796 | 37252 |
| context_big (`-C1 -n`) | 17 | 106 | 48 | 2.79x | 65288 | 42024 |
| nomatch_big (no match) | 10 | 11 | 16 | 1.49x | 36548 | 36552 |

Existing workloads stayed within noise (`literal_big` 1.02x, `fixed_big`
1.05x, `regex_big` 1.76x, `regex_alt_big` 1.46x, `compressed_tree` 3.79x);
`bash scripts/bench.sh --reps 3 --gate` passes all workloads.

Verification run:
- `bash scripts/test.sh`: all unit/integration suites, release test, parallel
  differential, manifest core 954/954 (+33) and compressed 40/40 passed.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed;
  `--binary "$PWD/dist/rg" --suite all`: 1009/1009 passed after rebuilding the
  release artifact.
- `scripts/bench.sh --reps 3 --gate` passes all 16 workloads.

Deferred/fallback decisions from this phase (explicit):
- Sparse context is gated off for `-m`, `-q`, `--stop-on-nonmatch`,
  `--passthru`, JSON, replacement, invert and multiline; those combinations
  still use the lazy whole-file line path (or the existing multiline path).
- JSON events and replacement output still start from materialized line
  records rather than offset-lazy records; only the line-mode scan path is
  lazy. `--stats` benefits from the same sparse/lazy search core, but parallel
  aggregation remains Phase 5.
- Normal `-v` output still materializes a LineRec per output line (and the
  per-file output Writer buffers it); count/files invert modes avoid the line
  store entirely. The 64 KiB streaming path for non-mmap early-exit inputs
  remains deferred to Phase 6.

## Phase 5 — Parallelism for currently single-threaded modes

Reference in ripgrep:
- `crates/ignore/src/walk.rs:1497+` uses crossbeam-deque work stealing with
  per-thread visitors.
- `crates/core/search.rs` constructs per-worker matchers/printers; compressed
  searches, JSON and summary modes run inside the parallel walker.
- `crates/printer` uses per-thread buffered printers and emits as work
  completes (with ordering applied only when requested).

Current code:
- `src/search/search.idk:4922-4925` disables parallel workers for `-q`,
  `--json`, `--sort`, `--stats`, `-z` and `--pre`.
- Ordered flush in `src/search/search.idk:4415+` forces results to be emitted
  in walker order; a slow early file blocks later workers.
- `-z`/`--pre` avoid worker threads because decompressor spawning uses
  fork/exec in a multithreaded process.

Implementation steps:
1. Replace unsafe fork-in-thread decompression with `posix_spawn`/`posix_spawnp`
   (or dedicated helper processes) and allow `-z`/`--pre` in worker threads.
   Preserve stderr error-box ordering and exit-code behavior; serialize only
   the diagnostic writes if needed.
2. Implement per-worker aggregation for `--stats` and `-q`:
   - thread-safe counters (atomic or mutex-protected small structs) updated per
     file, merged in the flusher;
   - quiet mode stops issuing new jobs once a match is found while allowing
     already-running workers to finish/join.
3. Parallel JSON: buffer each file's JSON events in the existing per-worker
   Writer, then merge in the flusher in file order (preserving current
   deterministic output) or emit under a mutex; keep elapsed/timing fields
   compatible with existing normalization.
4. `--sort`: keep deterministic sorted output by assigning each file its sorted
   index, searching in parallel into per-worker buffers, and flushing in sorted
   index order (bounded reorder buffer), rather than running serially.
5. Reduce head-of-line blocking in the ordered flusher: keep a bounded reorder
   buffer of completed file results and flush the longest contiguous prefix
   as soon as it is ready; cap memory per worker and fall back to serial
   flushing when the window is exhausted.
6. Preserve existing documented deterministic ordering unless a flag explicitly
   asks for nondeterministic order; compare against `rg -j1` as before.

Files likely touched:
- `src/search/search.idk` (worker pool, queue, flusher, stats/json/sort/
  quiet guards),
- `src/codec/compress.idk` (spawn mechanism and error propagation),
- `src/main.idk`/CLI if any internal flags are added.

Risks:
- Process spawning from multiple threads, SIGPIPE/broken-pipe handling, signal
  masks, and child reaping must remain correct; run under stress with failing
  preprocessors and broken pipes.
- JSON output order and `elapsed`/`stats` timing fields must match manifest
  normalization rules and existing schema tests.

Acceptance:
- `compress_diff.py` 580/580, `json_diff.py` 104/104, `parallel_diff.py`
  236/236, manifest compressed/slow/perf suites, `test_release.py`.
- `scripts/bench.sh --reps 3`: compressed_tree improves substantially (target
  within ~1.5-2x of rg); big-file single-file workloads unchanged except for
  Phase 1/2 gains; `scripts/bench.sh --gate` passes.

#### Phase 5 completion record (done)

Status: implemented and committed.

What changed:
- `src/codec/compress.idk`: replaced `fork`/`execvp` with `posix_spawnp` and
  `posix_spawn_file_actions_*` (`dup2`/`close` actions for stdout, stderr and
  `--pre` stdin), resolving `environ` through `dlsym`. Spawn failures are the
  return value of `posix_spawnp` (no child error pipe); missing decompressors
  still fall back to raw files silently and `--pre` start failures still
  report the original errno. Process spawning is now safe from worker threads.
- `src/output/output.idk`: added `w_flush_fd(Writer*, int)` (with `w_flush`
  delegating to fd 1) so per-file diagnostic output can be drained to stderr.
- `src/search/search.idk`: diagnostics (file/encoding errors, decompressor and
  `--pre` error boxes) are written to a per-file `SearchState.errw` buffer
  and flushed to fd 2 in file order, matching stdout's ordered flush and
  keeping stderr deterministic under parallel compressed/preprocessed walks.
- `src/search/search.idk`: parallel search is no longer disabled for `-q`,
  `--json`, `--stats`, `-z`/`--pre`, or `--sort*`. Per-file `stat_*`/`j_*`
  counters and `counted` bytes are merged by the existing ordered flusher;
  JSON per-file writers flush as whole-file blocks in walker order; sorted
  walks already assign sorted indices and flush in that order. In quiet mode
  without `--stats`/`--json`, the first matching worker sets a shared
  `found_any`/`stop` flag under the queue mutex, workers stop claiming work,
  and the flusher exits immediately; already-running workers are joined.
- The bounded ordered window (`2 * nw` tasks ahead of the flusher) is kept as
  backpressure rather than an unbounded reorder buffer; stdout and stderr
  blocks remain whole-file ordered.

Measured results (`bash scripts/bench.sh --reps 3 --gate`; before = Phase 4
tree `2afdf42` built in a scratch worktree and run with `--bin-only
--reps 3`):

| Workload | rg ms | Phase 4 ms | after ms | after ratio |
|---|---:|---:|---:|---:|
| compressed_tree (`-z` tree) | 23 | 67 | 19 | 0.86x |
| literal_big | 13 | 21 | 15 | 1.13x |
| fixed_big | 15 | 15 | 16 | 1.08x |
| regex_big | 19 | 35 | 26 | 1.36x |
| binary_big | 8 | 9 | 11 | 1.35x |
| invert_big | 43 | 194 | 219 | 5.03x |

The single-threaded big-file workloads stayed within run-to-run noise on the
shared host; all gates pass. `compressed_tree` dropped from 2.9-3.8x rg in
earlier phases to 0.86x in this run.

Verification run:
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `compress_diff.py` 580/580, `json_diff.py` 104/104, `replace_diff.py`
  66/66, `parallel_diff.py` 236/236 (now exercising parallel `-z`, `--pre`,
  `--sort`, quiet), `test_release.py`, manifest core 954/954 and compressed
  40/40.
- `python3 scripts/differential.py --suite all`: 1009/1009 passed
  (core 954, compressed 40, slow 8, perf 7); same with
  `--binary "$PWD/dist/rg"` 1009/1009.
- `bash scripts/bench.sh --reps 3 --gate`: all 16 workloads pass.

Deferred/fallback decisions from this phase (explicit):
- `--sort` stays deterministic by searching the walker's already-sorted entry
  list in parallel and flushing whole-file results in that index order;
  `-j` still caps at 256 workers.
- JSON timing fields (`elapsed`) still vary per run as before (normalized by
  the differential harness); event ordering is deterministic.
- The 64 KiB streaming line-buffer path for non-mmap early-exit inputs remains
  deferred to Phase 6, as recorded in Phase 1/4.

## Phase 6 — Small hot-path cleanups

These are lower-risk follow-ups after the structural phases:

1. Binary detection: check the first NUL while mmap/streaming read is in
   progress and stop early for Quit mode; keep exact binary byte offset and
   message behavior for all modes (`--text`, `--null-data`, `-a`, JSON).
2. Allocation: in `bb_reserve`/`read_file_all`, avoid power-of-two
   over-allocation for known file sizes; release buffers promptly on all early
   returns.
3. Output writer (`src/output/output.idk:78-125`): reserve once per rendered
   line, append separators/numbers via a single stack buffer/memcpy instead of
   `w_byte` per digit, and avoid repeated `w_slen` calls for constant strings.
4. Regex VM fallback: make `vm_add_thread_rec` iterative or at least avoid
   copying all slots when captures are unused; reuse thread lists across
   matches/lines per worker; cap lists to actual program size rather than
   repeated growth.
5. Reduce per-match boundary work where safe: cache the current line's
   newline offset while scanning adjacent matches on the same line; use a
   single `memchr` scan for line-number counting over a batch of matches instead
   of one call per match.
6. Add periodic allocations/upper-bound checks so the new DFA/automaton caches
   cannot grow without bound under adversarial patterns.

Acceptance for Phase 6:
- Existing unit/differential suites and `scripts/bench.sh --gate` continue to
  pass; record any measurable gains in `doc/performance.md`.

#### Phase 6 completion record (done)

Status: implemented and committed.

What changed:
- `src/output/output.idk`: `w_byte` now appends directly into the writer buffer
  (reserving once) instead of routing through a one-byte stack temp and
  `w_bytes`; `w_int` formats the integer into a stack buffer and writes the
  sign and digits in a single reserve/append pass instead of one `w_byte` call
  per digit. Counting (`count_bytes`) semantics are unchanged.
- `src/pattern/regex.idk`: `vm_add_thread` no longer copies the full capture
  slot array into a `RE_MAX_SLOTS` stack temp per call; `vm_add_thread_rec`
  already restores transient `OP_SAVE` mutations on unwind and writes new
  thread rows separately, so caller slot arrays are passed directly.
- `src/pattern/regex.idk`: clamped DFA growth helpers to their documented
  bounds (`DFA_MAX_STATES`, `DFA_MAX_TRANS`, `DFA_MAX_DINST + 1` for tmp and
  scratch arrays), rejecting oversized requests without over-allocating or
  looping; added an exact-cap check before growth.
- `src/search/search.idk`: `sparse_collect_lit` caches the current record's
  start/end while consecutive literal matches stay on the same line, avoiding
  a `memrchr` line-start lookup per match.
- Verified already-satisfied items: binary detection uses a single `memchr`
  scan that stops at the first NUL and reports its exact offset (unchanged
  behavior for `--text`/`--null-data`/`-a`/JSON); non-mmap reads are pre-sized
  exactly and early-return paths already release their `ByteBuf`; sparse
  line-number counting already advances monotonically with one `memchr` pass
  per delimiter range; thread lists are already allocated per program to
  `ninst` and reused across lines/matches.

Measured results (`bash scripts/bench.sh --reps 3 --gate`):

| Workload | rg ms | after ms | after ratio |
|---|---:|---:|---:|
| literal_big | 17 | 21 | 1.22x |
| fixed_big | 12 | 17 | 1.49x |
| regex_big | 19 | 28 | 1.45x |
| binary_big | 8 | 14 | 1.65x |
| compressed_tree | 24 | 19 | 0.79x |
| invert_big | 52 | 207 | 3.93x |
| context_big | 17 | 42 | 2.44x |

All 16 benchmark gates pass. Micro-benchmark
(`scripts/regex_microbench.sh --reps 3`): candidate-heavy 14 rg / 21 ours,
Unicode class 7 rg / 6 ours. As expected for small hot-path cleanups, the
large-file numbers remain within shared-host run-to-run noise; the gains are
in per-byte/per-digit writer overhead and per-thread VM slot copying.

Verification run:
- `bash scripts/test.sh`: all unit/integration suites passed, including
  `output_test`, `regex_diff.py` 3039/3039, `pcre_diff.py` 4398/4398,
  `search_diff.py` 367/367, `output_diff.py` 232/232, `encoding_diff.py`
  501/501, `compress_diff.py` 580/580, `replace_diff.py` 66/66,
  `json_diff.py` 104/104, `parallel_diff.py` 236/236, `test_release.py`,
  manifest core 954/954 and compressed 40/40.
- `bash scripts/bench.sh --reps 3 --gate`: all workloads pass.

Deferred/fallback decisions from this phase (explicit):
- Binary detection still scans the whole file when no NUL is present (needed
  for exact binary status/offset and `--stats` byte counts); a NUL ends the
  scan immediately. Integrating binary detection into the lazy search loop is
  left as a possible future change.
- Full-streaming 64 KiB line buffering for non-mmap early-exit inputs remains
  deferred as recorded in Phases 1/4/5; regular files continue to use mmap.

## Tracking

| Phase | Status | Main change | Expected benchmark impact |
|---|---|---|---|
| 1 | done | mmap/input view + encoding offsets + exact reserve + quiet lazy scan (non-mmap streaming remainder deferred) | literal/fixed/binary_big near 1-1.5x; regex_big passes gate at 5.77x |
| 2 | done | slot-less regex span path + lazy byte DFA with UTF-8 byte classes, prefix-literal scan start; VM fallback for assertions/folded chars/wide classes | regex_big user time 0.06 s -> 0.02 s, ratio 74 ms -> 25 ms (2.2x; observed 2.2-3.4x) |
| 3 | done | AST literal extraction (prefix/middle/alternation/small classes), AC >=16 literals + memmem cursor, non-matching-byte whole-buffer sparse path, one-pass prefilters | fixed_sel_big 100->62 ms, regex_alt_big 480->58 ms (RSS 65->40 MiB), regex_mid_big 27->29 ms |
| 4 | done | sparse invert + sparse context (line-number grouping) + lazy line-record loop for -m/-q/--stop-on-nonmatch; invert stats matches fixed | invert_count_big 108->23 ms (RSS 71->37 MiB), context_big 106->48 ms (RSS 65->42 MiB) |
| 5 | done | parallel `-z`/`--pre` via `posix_spawnp`, ordered stderr capture, parallel `--stats`/`--json`/`-q`/`--sort` with existing ordered flush and quiet early-stop | compressed_tree 67->19 ms (0.86x rg); other workloads within noise |
| 6 | done | writer direct byte/int appends, slot-copy-free VM thread add, sparse line-start cache, DFA cache bound clamps; binary/allocation/line-number/thread-list items verified already satisfied | incremental; all 16 bench gates pass |

Use this table and the completion records at the end of each phase to track
progress; update `doc/00-index.md` progress notes when phases land.
