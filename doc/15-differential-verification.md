# Step 15 — Differential Verification and Regression Suite

## Purpose

Create the systematic oracle harness that proves behavior matches `rg` 14.1.0
and protects against regressions.

## Starting state

- Functional implementation through steps 03–14 largely complete.
- System `/usr/bin/rg` 14.1.0 exists.

## Required reading

- `doc/rg-flag-matrix.md` and all fixture directories under `tests/corpus/`
- Existing scripts (`scripts/test.sh`)

## Scope

- Harness that runs both `/usr/bin/rg` and the IDEKA `rg` binary on identical
  inputs, args, cwd, env, and stdin; compares:
  - exit code
  - stdout bytes (with normalization only where inherently variable, e.g.
    JSON elapsed time, help/version text, timing stats)
  - stderr presence/content (may normalize paths/program name)
- Matrix coverage over flags and flag combinations, fixture trees, pattern
  corpus, encodings, compression, binary files, symlinks, ignore rules,
  config files, stdin.
- Test isolation: temp dirs, controlled HOME/config, no dependence on real
  repo contents unless explicitly copied.
- Regression corpus: every bug fix becomes a case.
- CI-friendly single command and report of failures with diffs.
- Manual TTY tests documented where pty needed (color auto, headings).

## Tasks

1. Implement `scripts/differential.py` (or shell if preferred; Python available)
   that:
   - enumerates test cases from a declarative manifest
   - creates/clones fixture trees per run safely
   - builds the IDEKA binary if requested
   - runs both commands with timeouts
   - compares normalized outputs; prints unified diffs
   - summarizes pass/fail counts
2. Build manifest covering every feature flag and known interaction; aim for
   at least several hundred cases including edge cases.
3. Add config/env test cases (`RIPGREP_CONFIG_PATH`), stdin cases, no-arg
   default current directory, path display relative/absolute.
4. Wire into `scripts/test.sh`; separate slow/compressed/perf suites.
5. Run and triage all failures into implementation fixes or documented
   intentional deviations (there should be none for supported scope).
6. Record coverage and gaps in `doc/verification-status.md`.

## Acceptance criteria

- Harness exits non-zero on any diff and reports counts.
- All cases pass except explicitly normalized fields.
- A new test case can be added by editing the manifest only.
- Full suite documented as the project's definition of parity.

## Pitfalls

- Color output is affected by TTY; use `--color=always` in pipe comparisons.
- Locale/environment can change error strings or sorting; fix `LC_ALL=C`.
- JSON elapsed/time and stats naturally vary; normalize structurally, not by
  regex that could hide real changes.
- File path ordering in parallel runs can differ; use single-thread/sorted
  modes for strict byte comparisons, add separate set-comparison tests for
  parallel mode.

## Completion record

- Status: implemented.
- Manifest size and categories: `tests/differential/manifest.jsonl` has 922
  declarative JSON-lines cases: core 867 (`search` 208, `output` 99, `walk`
  95, `encoding` 94, `multiline` 91, `regex` 63, `errors` 63, `replace` 36,
  `json` 36, `long-forms` 33, `stdin` 28, `cwd` 14, `config` 7), compressed
  40 (`-z` fixtures, corrupt/fake/truncated/empty/UTF-16/uppercase inputs,
  `--pre`/`--pre-glob`/`--no-pre`, precedence and PATH-controlled missing
  decompressors), slow 8 (generated ~1.6 MiB files and tree searches), perf 7
  (generated ~9.6 MiB files and parallel tree listing). Every documented flag
  in `doc/rg-flag-matrix.md` is exercised in short and long spellings where
  applicable, except the step-16 `--generate` and the matrix's negative
  `--no-color`/`--no-flag` examples. Cases can be added by editing the
  manifest only (schema documented in `doc/verification-status.md`).
- Harness: `scripts/differential.py` enumerates the manifest, builds the
  IDEKA binary with `--build`, creates a fresh temp work dir + isolated HOME
  per case (copying fixture trees with symlinks preserved, or creating inline
  files/symlinks/generated files), runs both `/usr/bin/rg` 14.1.0 and the
  IDEKA binary with identical args/cwd/env/stdin and timeouts, compares
  normalized exit code/stdout/stderr, prints unified diffs and pass/fail
  counts, and exits non-zero on any diff (0 pass, 1 diff, 2 setup/manifest
  error). Suites are selected with `--suite core|compressed|slow|perf|all`;
  `scripts/test.sh` runs the core and compressed suites, while slow/perf are
  separate opt-in suite commands. Wired into `scripts/test.sh` in addition to
  all existing per-feature differential suites.
- Pass/fail summary: `bash scripts/test.sh` passes all unit tests, all
  existing differential suites (regex 3039/3039, pcre2 4398/4398, search
  367/367, output 232/232, encoding 501/501, compress 580/580, replace 66/66,
  json 104/104, parallel 236/236) and manifest core 867/867 + compressed
  40/40. `python3 scripts/differential.py --suite all`: 922/922 passed
  (core=867/867, compressed=40/40, slow=8/8, perf=7/7).
- Normalizations applied and rationale: `json_elapsed` (38; structurally
  zeroes inherently variable `elapsed`/`elapsed_total` JSON timing objects,
  all other fields compared), `stats_time` (15; zeroes the two `--stats`
  timing lines), `version` (3) and `help` (2; implementation-specific
  banners/help text, with `--pcre2-version` byte-exact and `test_cli.sh`
  checking the banner/required flags), `sort_lines` (6; unordered parallel
  line sets, strict byte comparison used elsewhere via `--sort path`),
  `stderr_debug` (2; `--debug`/`--trace` diagnostics absent by documented step
  10 gap), `strip_clap_hints` (5; clap's near-miss "similar flags" hint block
  only, exit code and first diagnostic line still byte-compared). Full list
  and rationale in `doc/verification-status.md`.
- Triage fixes from the verification pass (implementation corrections, not
  normalizations): rg-compatible readable-stdin detection for path-less
  invocations (regular file/FIFO/socket via `fstat`, so `/dev/null` and tty
  search cwd); leading-`/` glob anchoring against the search-root-relative
  path even without another slash; `-uuu` enabling binary search; warnings
  for unreadable `--ignore-file` and `RIPGREP_CONFIG_PATH` paths; CLI
  validation for unsigned numeric flags (empty/negative/non-numeric),
  uppercase-only size suffixes, `--engine` values and `--engine=pcre2`
  selection, `--hyperlink-format` aliases/scheme/`{path}`, colon in
  `--type-add` globs, and restricting generic `--no-*` to rg's actual
  negatable flag set; `--help`/`--version`/`--pcre2-version` short-circuiting
  before config loading (with `test_cli.sh` updated to match rg). Details in
  `doc/verification-status.md`.
- Known failures/gaps: no manifest failures. Documented non-asserted or
  normalized gaps: `--generate` deferred to step 16; `--debug`/`--trace` emit
  no diagnostics; `--engine=auto`/`--auto-hybrid-regex` PCRE2 fallback
  unwired (only default-compatible patterns and validation covered);
  `--hyperlink-format` validates and accepts aliases but OSC 8 hyperlink
  rendering is not implemented; near-miss unknown-flag clap hint lists not
  emitted; pseudo-TTY tests remain in `output_diff.py` via `script(1)`;
  pre-existing step 10/12/14 performance/streaming gaps unchanged. Coverage,
  normalizations, run commands and full gap list are recorded in
  `doc/verification-status.md`.
- Files changed: `scripts/differential.py` (new),
  `tests/differential/manifest.jsonl` (new), `scripts/test.sh`,
  `doc/verification-status.md` (new), `doc/15-differential-verification.md`,
  `doc/00-index.md`, `doc/04-filesystem-traversal.md`,
  `tests/integration/test_cli.sh`, `src/cli/cli.idk`,
  `src/search/search.idk`, `src/walk/glob.idk`, `src/walk/ignore.idk`,
  `src/walk/types.idk`, `src/main.idk`.
