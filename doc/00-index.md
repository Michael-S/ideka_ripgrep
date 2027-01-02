# IDEKA RipGrep Reimplementation Plan — Master Index

## Objective

Reimplement ripgrep (`rg`, reference version 14.1.0) in the IDEKA language with
full feature parity for Linux x86-64, using the local IDEKA implementation at
`$HOME/Documents/projects/ideka_flux/ideka` (source version 3.0.5).

The result must be a standalone `rg`-compatible CLI: recursive directory search,
regular expressions, gitignore semantics, compressed files, encodings, JSON
output, PCRE2 mode, and ripgrep-class performance.

## Fixed project context

- Working repository: `$HOME/Documents/projects/ideka_ripgrep`
- IDEKA source checkout: `$HOME/Documents/projects/ideka_flux/ideka`
- IDEKA documentation root: `<IDEKA checkout>/docs`
- Language specification: `<IDEKA checkout>/docs/Specs/language_specification.md`
- Standard library sources: `<IDEKA checkout>/src/stdlib`
- Differential oracle: system `rg` 14.1.0 at `/usr/bin/rg`
- Target platform for this plan: Linux x86-64 only
- Build outputs live under `<working repo>/build/` unless a step says otherwise

## Reading rules for an executing agent

1. Start at this index. Read the step file you are assigned, plus any files it
   names under "Required reading".
2. Do not rely on remembered IDEKA syntax. The local language specification and
   examples are authoritative. API details live in the local stdlib sources.
3. Every step ends with explicit acceptance checks. Do not mark a step complete
   until those checks pass and their output is recorded in the step's
   "Completion record" section.
4. Never silently reduce scope. If a required behavior is blocked, write the
   blocker and the exact failing command in the completion record.
5. Prefer small, compile-tested increments. IDEKA has no runtime exceptions;
   check return codes and bounds explicitly.
6. Add tests for every new behavior. Differential tests against `/usr/bin/rg`
   are the primary correctness oracle wherever behavior is intended to match.

## Step list and dependency order

| Step | File | Depends on | Summary |
|------|------|-----------|---------|
| 01 | `01-bootstrap-compiler.md` | — | Diagnose stale compiler, obtain a v3.0.5-capable seed, bootstrap, verify self-hosting and hello-world |
| 02 | `02-language-onboarding-and-scaffold.md` | 01 | Learn the language from local docs, create project layout, build/run/test loop |
| 03 | `03-cli-surface-and-config.md` | 02 | Argument parser, flag surface, config/env handling, exit codes, help/version |
| 04 | `04-filesystem-traversal.md` | 02 | Recursive walker, ordering, hidden files, symlinks, depth, glob/type filters |
| 05 | `05-ignore-engine.md` | 04 | .gitignore/.ignore/global ignore/overrides and precedence semantics |
| 06 | `06-buffers-streaming-and-binary.md` | 02 | File reading, line iteration, binary detection, NUL handling, memory strategy |
| 07 | `07-core-regex-engine.md` | 02 | Rust-regex-compatible engine: syntax, classes, Unicode, captures, leftmost-first |
| 08 | `08-pcre2-mode.md` | 07 | PCRE2-compatible mode via libpcre2 FFI with fallback constraints |
| 09 | `09-search-pipeline.md` | 03,04,05,06,07 | Matching pipeline and all search modes/flags |
| 10 | `10-output-formats.md` | 09 | Standard/colored/heading/context/count/vimgrep output and TTY rules |
| 11 | `11-encodings-and-binary.md` | 06,09 | BOM/UTF-16/transcoding and binary-file policy |
| 12 | `12-compressed-and-preprocessors.md` | 06,09 | -z/--pre and gzip/zstd/bzip2/xz/lz4/brotli support |
| 13 | `13-replace-and-json.md` | 09,10 | Replacement engine and --json event stream |
| 14 | `14-performance-and-parallelism.md` | 09,10 | Parallel walking/searchers, literal fast paths, SIMD-quality scanning, benchmarks |
| 15 | `15-differential-verification.md` | 03–14 | Systematic differential test harness against rg 14.1.0 and regression corpus |
| 16 | `16-packaging-and-release.md` | 15 | Release binary, man page, completions, docs, reproducible build |

## Progress

| Step | Status | Notes |
|------|--------|-------|
| 01 | implemented | Toolchain bootstrapped and verified self-hosting (`doc/toolchain-notes.md`). |
| 02 | implemented | Scaffold, build/test scripts, language notes. |
| 03 | implemented | CLI parser, `Options`, config loading, help/version, exit codes. |
| 04 | implemented | Recursive walker, glob/type filters, sorting, `--files`, `--type-list`; ignore files remain a no-op hook for step 05. |
| 05 | implemented | Ignore engine (.gitignore/.ignore/.rgignore, parent dirs, info/exclude, global ignore, `--ignore-file`, all ignore flags); differential fixture suite passes. |
| 06 | implemented | Buffered streaming LineReader (files/fd/stdin/memory/ByteSource hook), arbitrary-length lines, CRLF, `--null-data`, byte scan helpers, binary detection policy and message; differential binary tests pass. |
| 07 | implemented | Parser -> AST -> bytecode -> Pike VM in `src/pattern/regex.idk`; captures, classes/POSIX/set ops, Unicode folding tables, `-i/-S/-w/-x/-F`, multiline/dotall, byte mode, CLI invalid-pattern exit 2; design in `doc/regex-design.md`; differential corpus 3039/3039 vs rg. |
| 08 | implemented | `src/pattern/pcre.idk` lazy `dlopen`/`dlsym` binding to system libpcre2-8 10.42; grep-pcre2 wrappers, smart case, `-i/-S/-w/-x/-F`, `-U`/dotall, `--crlf`, Unicode/`--pcre2-unicode`, JIT, named-group lookup, PCRE2 error offsets/exit 2, missing-library fallback, `--pcre2-version`; design/completion record in `doc/08-pcre2-mode.md`; differential corpus 4398/4398 vs `rg -P`. |
| 09 | implemented | `src/search/search.idk`: walker-collected file search with both engines, basic/`-l`/`-c`/`--count-matches`/`--files-without-match`/`-q`, `-v`, `-o`, `-A/-B/-C` context, `--passthru`, `-m`, `-M` preview, `-U` multiline, `--stop-on-nonmatch`, CRLF/`--null-data`, binary policy, stdin/`-`, sorting, error/exit codes; differential `search_diff.py` 367/367 vs rg 14.1.0. Formatter seam replaced by step 10's writer in `src/output/output.idk`. `-r`/`--json` deferred to 13 (now implemented in step 13); encodings/binary to 11 (done); compression to 12 (done); parallelism/perf to 14. |
| 10 | implemented | `src/output/output.idk` writer/color parser plus `src/search/search.idk` formatter: TTY defaults, headings/line numbers/colors, `--color`/`--colors`, separators, `--path-separator`, `--null`/`--null-data`, `--trim`, `-b`/`--column`, `--vimgrep`, `--stats`, `--files` colors; SIGPIPE-safe broken-pipe exit 1. Differential `output_diff.py` 232/232 vs rg 14.1.0 (incl. pseudo-TTY and broken pipe); unit `output_test.idk`. `--json` implemented in step 13 (`doc/json-schema.md`); `--debug`/`--trace` not emitted. |
| 11 | implemented | `src/codec/encoding.idk`: full WHATWG/encoding_rs label set, BOM auto-detection (UTF-8/UTF-16LE/BE; UTF-32 rejected like rg), `-E/--encoding`, `--no-encoding`, `-E none`, lossy decoders (UTF-8/UTF-16/x-user-defined/windows-1252 in-tree, rest via glibc iconv), BOM-override rules, binary detection after decoding; differential `encoding_diff.py` 501/501 vs rg 14.1.0; unit `encoding_test`. |
| 12 | implemented | `src/codec/compress.idk` + search integration: `-z/--search-zip` via rg-identical external decompressors (gzip, bzip2, xz/lzma, lz4, brotli, zstd, `uncompress`; missing binary falls back raw silently), `--pre` direct execvp with stdin+argv path and `-z` override, `--pre-glob` override semantics; rg error boxes/start diagnostics; differential `compress_diff.py` 580/580 vs rg 14.1.0; unit `compress_test`; matrix in `doc/compression-support.md`. Known gaps: binary+`-v`/context streaming-search corner cases and early-stop `--pre` failure prefix. |
| 13 | implemented | `src/search/search.idk` replacement engine (`-r/--replace`, `$1`/`$name`/`${name}`/`$$` expansion, unmatched refs, multiline/`-o`/`--vimgrep`/color, CRLF/`--null-data`) and `--json` NDJSON writer (begin/match/context/end/summary, UTF-8 `text` vs base64 `bytes`, escaping, binary offsets, 14.1.0 stats quirks); `src/pattern/regex.idk` named-group table; `doc/json-schema.md`; differential `replace_diff.py` 66/66 + `json_diff.py` 104/104 vs `/usr/bin/rg` 14.1.0; unit `replace_json_test`. |
| 14 | implemented | `src/search/search.idk` worker pool with bounded queue + ordered whole-file flush (`-j/--threads`, default `get_nprocs()`, auto for 0); literal `memmem` fast paths (single/`-F` multi), conservative required-literal regex prefilter, sparse line collection, libc `memchr`/`memmem`/`memcpy` scanning, direct pre-sized file reads and libc malloc/free hot buffers; `scripts/bench.sh` + `scripts/gen_bench_fixtures.py` harness and `doc/performance.md` (before/after: big-file literal 10.8 s→47 ms, regex 10.8 s→113 ms, tree 1.65 s→7 ms; ratios 3.9x literal, 3.2x `-F`, 5.8x regex, trees 0.5–2.1x); differential `tests/integration/parallel_diff.py` 236/236 vs `rg -j1`/`-j1`; full `scripts/test.sh` passes. Gaps: regex VM inside matched lines (~6x), single-threaded `-q`/`--json`/`--stats`/`-z`/`--pre`/`--sort*`, deterministic order. |
| 15 | implemented | `scripts/differential.py` manifest-driven oracle harness + `tests/differential/manifest.jsonl` (1123 declarative cases: core 1068, compressed 40, slow 8, perf 7) covering every documented flag, interactions, walker/ignore/glob/type, encodings, compression/`--pre`, replacement/JSON, config/env/stdin/cwd/paths/errors; per-case temp fixture clones, isolated env, timeouts, normalized comparison (JSON elapsed, `--stats` time, help/version text, parallel line sets, debug stderr, clap hint block), unified diffs, exit 1 on any failure; wired into `scripts/test.sh` (core+compressed; slow/perf separate suite commands); coverage/gaps/normalizations in `doc/verification-status.md`. Triage fixes: readable-stdin default cwd detection, leading-`/` glob anchoring, `-uuu` binary search, unreadable config/ignore-file warnings, numeric/size/engine/hyperlink/type-add/negation CLI validation, PCRE2 `--engine=pcre2` selection, config short-circuit for help/version; differential full run 1123/1123, `scripts/test.sh` passes. Known gaps: `--generate` (step 16), `--debug`/`--trace` no logs, `--engine=auto`/`--auto-hybrid-regex` PCRE2 fallback, OSC8 hyperlinks, clap hint lists; pre-existing step 10/12/14 gaps unchanged. |
| 16 | implemented | `scripts/release.sh` reproducible two-pass build (byte-identical binaries) and clean-env (`env -i`) smoke test; stages standalone `dist/rg` (glibc only at startup; optional dlopen `libpcre2-8`, optional external decompressors), `dist/rg.1`, bash/zsh/fish/PowerShell completions, `dist/rg.sha256`, `dist/BUILD-INFO.txt` (version/commit/compiler/ldd). `src/cli/generated_docs.idk` generated by `scripts/gen_cli_docs.py` from `doc/rg-flag-matrix.md`; `--help` and all five `--generate=KIND` kinds implemented (validation, space/`=` forms, exact clap errors, last-wins with `--files`/`--type-list`, version/help/pcre2 precedence); version banner `ideka-rg 1.0.0 (ripgrep 14.1.0 compatible)`. New `doc/usage.md` and `README.md`; `tests/integration/test_release.py` checks release artifacts/docs/completions and sync. Manifest expanded to 940 cases (generate category, walk last-wins cases, `--sort path` on flaky `json_3`); full differential all 940/940, `scripts/test.sh` and bench gate pass. Generated help/man/completions are project-owned text (normalized in manifest), not byte-identical to ripgrep's; earlier documented gaps unchanged. |

All steps 01–16 are implemented (see Progress above). The final release
artifact is produced by `bash scripts/release.sh` (add `--verify` to run the
differential suite, `scripts/test.sh` and the benchmark gate against
`dist/rg`); see the completion record in `doc/16-packaging-and-release.md`
and the release summary in `doc/usage.md` / `README.md`.

Follow-up performance work from `doc/17-performance-improvements.md`:
phases 1 (mmap/input view), 2 (slot-less regex span path + lazy byte DFA),
3 (AST literal extraction, multi-literal engine, non-matching-byte analysis),
4 (sparse invert/context line stores, lazy line-record loop for early
exit) and 5 (parallel `-z`/`--pre` via `posix_spawnp`, ordered stderr capture,
parallel `--stats`/`--json`/`-q`/`--sort` with quiet early-stop; compressed_tree
67->19 ms) and 6 (writer/VM/sparse hot-path cleanups and DFA cache bound
clamps) are implemented.

A further follow-up plan, `doc/18-stack-allocation-improvements.md`, covers
stack/small-buffer allocation changes (per-file LineStore/SpanList/file-read
buffers, context/JSON/replacement scratch, walker/ignore arenas) and the
`sizeof(T)` allocation-size fix. Status: Phase 1 (exact `sizeof` ceiling
allocation sizing), Phase 2 (stack/SBO LineStore/SpanList and borrowed
file buffers with per-worker scratch reuse), Phase 3 (inline/spilled group
lists plus reusable replacement, JSON/multiline containers and line->chunk
scratch) and Phase 4 (walker directory-name/result-path and ignore
rule-pattern arenas) and Phase 5 (documentation, benchmark methodology and
explicit stack-allocation non-goals) implemented.

A further follow-up plan, `doc/19-invert-streaming-and-output-buffering.md`,
covers the remaining `invert_big` gap: streaming plain `-v` output without a
per-line LineStore, bounded/reusable output buffers with ordered parallel
chunks, bulk range writes, `realloc`-friendly growth, and single-pass
complement derivation from matched-line records. Status: planned (phases 1-5
pending).

A further follow-up plan, `doc/21-multi-literal-scan-optimization.md`, targets
the multi-literal fixed-pattern scan gap (`fixed_sel_big`). Status: Phase A
(prefix-pruned, deduplicated literal scan set with exact-pattern resolution),
Phase B (one-pass Aho-Corasick for small literal sets with root-byte skipping
and density-based AC/memmem engine selection) and Phase C (plain match-line
emitter and direct literal line/count emission) implemented.

A further follow-up plan, `doc/22-candidate-regex-path-optimization.md`,
targets the candidate-regex line-verification gap (`regex_mid_big`,
`regex_big`). Status: Phases A-C implemented (direct candidate-regex
line/count/files emission, flat half-match DFA verifier, ripgrep-style lazy
mmap binary detection); Phase D not needed for the benchmark target.

A further follow-up plan, `doc/23-context-direct-emission-optimization.md`,
targets the `context_big` gap (`-C1 -n` and `-C1`). Status: Phases A-C
implemented (direct single-pass plain context emission, bulk window/batched
writer output, SIMD newline counting); Phase D generic sparse context cleanup
partially implemented.

A further follow-up plan, `doc/24-fixed-big-parallel-scan.md`, targets the
`fixed_big` benchmark (`-F needle_token bigfile.txt`) to beat ripgrep
substantially without regressing the other workloads: fixed micro-benchmark
harness, `-l`/`-L` early exit, intra-file parallel chunk scanning with
ordered merge, and AVX2/SSE2 rare-byte literal scanning. Status: Phases 0-3
implemented (MAP_POPULATE evaluated and rejected as a regression on this
kernel; file THP gave no gain); fixed-string scans are ~0.5-0.6x rg with all
gates and differential suites green.

A further follow-up plan, `doc/25-fixed-multi-tree-optimization.md`, targets
the `fixed_multi_tree` benchmark (`-F -e needle_ -e alpha_beta tree`) to make
the multi-literal tree workload reliably faster than ripgrep without
regressing the other workloads: skip the discarded fixed-string regex compile
and prefer SIMD/memmem literal-set scanning over scalar Aho-Corasick for small
sets, add a SIMD literal-set scanner with batched direct emission, and trim
small-file/mmap and parallel output-chunk overhead in the shared tree path.
Status: Phases 0-3 implemented (fixed-string regex-compile skip, small-set
SIMD/memmem instead of scalar AC, rare-byte prep at 4 KiB, direct named-line
plain output, small-file fd reuse, worker sync/state trims and a sequential
cutoff for <=512 text files); `fixed_multi_tree` is ~0.75x rg in interleaved
probes with all benchmarks/tests green.

A further follow-up plan, `doc/26-candidate-regex-parallel-scan.md`, targets
the `regex_big` benchmark by extending the doc/24 intra-file chunk scanner to
candidate-regex line verification (per-worker private lazy DFA cache and
candidate cursor, DFA-failure/NUL fallback to the sequential scanner). Status:
Phase A implemented; `regex_big` full is ~0.66x rg (`-c` ~0.62x),
`regex_mid_big` ~0.52x and `regex_alt_big` ~0.35x in interleaved probes with
all benchmarks/tests green.

## Global definition of done

A step is complete only when:

- Its step-specific acceptance commands have been run and their output recorded.
- New code compiles with the bootstrapped compiler.
- New tests exist and pass locally.
- The completion record states files changed, tests run, and any known gaps.

## Global non-goals

- Windows and macOS support are out of scope until Linux x86-64 reaches parity.
- Matching ripgrep's exact internal code structure is not required; observable
  CLI behavior, exit codes, output bytes, and performance class are.
- Do not vendor or call the Rust ripgrep binary as the implementation. The
  system `rg` is only a test oracle.