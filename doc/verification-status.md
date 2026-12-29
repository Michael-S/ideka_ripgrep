# Verification Status — Step 15 Differential Suite

## How to run

The project's definition of parity is:

```sh
bash scripts/test.sh
```

`scripts/test.sh` runs all unit tests, every per-feature differential script
(`regex_diff.py`, `pcre_diff.py`, `search_diff.py`, `output_diff.py`,
`encoding_diff.py`, `compress_diff.py`, `replace_diff.py`, `json_diff.py`,
`parallel_diff.py`), the release/doc integration test (`test_release.py`),
the manifest harness core suite, and the manifest compressed suite. All of
these compare exit code, stdout bytes and stderr bytes against `/usr/bin/rg`
14.1.0 (with the explicit normalizations listed below).

The manifest harness can also be run directly:

```sh
python3 scripts/differential.py --suite core
python3 scripts/differential.py --suite compressed
python3 scripts/differential.py --suite slow
python3 scripts/differential.py --suite perf
python3 scripts/differential.py --suite all
```

`--build` builds `src/main.idk` first; `--binary`, `--oracle`, `--manifest`,
`--filter`, `--list`, `--fail-fast`, `--keep-temp` are available for
debugging. `scripts/bench.sh --gate` remains the separate performance gate
(step 14).

## Manifest

- Path: `tests/differential/manifest.jsonl` (one JSON object per line;
  blank lines and `#` comment lines are ignored).
- Adding a case requires editing the manifest only. Fields:
  - `name` (unique), `args` (list), `suite` (`core` default, `compressed`,
    `slow`, `perf`), `category` (report grouping), optional `normalize`
    (list of normalizer names), `timeout`.
  - `stdin` (UTF-8 string pipe) or `stdin_b64` (base64); omitted/null means
    `/dev/null` as stdin, matching rg's non-readable-stdin behavior.
  - `cwd` (`repo` default, `tmp`, `home`, or a placeholder path), `copy`
    (copy fixture files/directories into a fresh per-case temp dir, preserving
    symlinks), `files`, `files_b64`, `dirs`, `symlinks`, `generate`
    (deterministic repeated-line files for slow/perf cases), `env`.
  - Placeholders `{repo}`, `{tmp}`, `{home}` are expanded in `args` and `env`.
  - Each case gets a fresh temp work dir and isolated `HOME`; the harness
    sets `LC_ALL=C`, `LANG=C`, `TZ=UTC`, `TERM=dumb`, and clears
    `RIPGREP_CONFIG_PATH` unless the case sets it.
- Size and categories (940 cases):
  - core 885: `search` 208, `output` 99, `walk` 99, `encoding` 94,
    `multiline` 91, `regex` 63, `errors` 63, `replace` 36, `json` 36,
    `long-forms` 33, `stdin` 28, `generate` 14, `cwd` 14, `config` 7.
  - compressed 40: `-z` over every committed compression fixture,
    corrupt/truncated/concatenated/empty/fake/UTF-16/uppercase extensions,
    `--pre`, `--pre-glob`, `--no-pre`, `-z` vs `--pre` precedence, failing
    preprocessors, and PATH-controlled missing decompressors.
  - slow 8: generated ~1.6 MiB files (literal, `-F`, regex, no-match, count,
    invert) and fixture tree parallel/sorted searches.
  - perf 7: generated ~9.6 MiB files (literal, `-F`, regex, no-match, count,
    `-j2`) and parallel `--files` tree search.
- Flag coverage: every documented option in `doc/rg-flag-matrix.md` is
  exercised, in both short and long spellings where applicable, including
  `--generate=KIND` (all five kinds, space form, extra positional path,
  invalid/empty/missing choices, last-wins with `--files`/`--type-list`,
  `--version` precedence), except the negative examples `--no-color` /
  `--no-flag` in the matrix prose. Valid `--no-*` spellings are exercised;
  invalid ones are covered by error cases.

## Normalizations (and rationale)

All normalizations are declared per case in the manifest; no other output
normalization is applied.

- `json_elapsed` (38 cases): parse every JSON line, replace
  `elapsed`/`elapsed_total` objects with fixed values, re-serialize with
  sorted keys. Timings are inherently variable; schema fields, ordering of
  events and every other value remain compared structurally.
- `stats_time` (15 cases): replace the two `--stats` timing lines with
  `<TIME>`. All counters stay byte-compared.
- `version` (4 cases): collapse a non-empty version banner to `<VERSION>`.
  The banner text is implementation-specific (`ideka-rg 1.0.0 (ripgrep 14.1.0
  compatible)`); `test_cli.sh` and `test_release.py` check the exact banner
  and `--pcre2-version` is compared byte-for-byte without normalization.
- `help` (2 cases): collapse a non-empty help output to `<HELP>`. Help is
  generated from our flag matrix; `test_cli.sh` and `test_release.py` check
  the banner and that every matrix flag appears.
- `generated_doc` (10 cases): collapse non-empty `--generate=KIND` output
  (man page and bash/zsh/fish/PowerShell completions) to `<GENERATED>`,
  matching the analogous `help`/`version` treatment for project-owned
  generated text. Exit status, stderr and non-emptiness are still compared;
  `test_release.py` validates the actual content against the flag matrix and
  shell syntax (`bash -n`, `zsh -n`/`fish -n` when installed, `groff -man`).
- `sort_lines` (6 cases): compare the multiset of output lines for
  inherently unordered parallel runs (unsorted directory listings,
  `--sort none`, parallel tree listings). Strict byte comparisons use
  `--sort path` or explicit file lists.
- `stderr_debug` (2 cases): drop `rg: DEBUG|...` / `rg: TRACE|...` lines for
  `--debug`/`--trace`; see known gaps.
- `strip_clap_hints` (5 cases): drop the trailing
  `similar flags that are available:` suggestion block appended by clap for
  near-miss unknown flags. Exit status and the first diagnostic line are
  still compared byte-for-byte; see known gaps.

## Coverage by area

- Search modes and matching: basic/`-l`/`-c`/`--count-matches`/
  `--files-without-match`/`-q`, `-v`, `-o`, `-m`, `-M` preview, `-A/-B/-C`,
  `--passthru`, `-U`, `--multiline-dotall`, `--stop-on-nonmatch`, CRLF,
  `--null-data`, binary policy, `-i/-s/-S`, `-F`, `-w`, `-x`,
  `-e`/`-f`/multiple patterns.
- Regex and PCRE2: default-engine syntax via the existing 3039-case
  `regex_diff.py`; PCRE2 via the existing 4398-case `pcre_diff.py` and
  manifest lookarounds/backrefs/named groups/`--engine=pcre2`/Unicode flags.
- Output: TTY-independent formats, colors/`--colors`, headings, separators,
  `--vimgrep`, `--column`, `-b`, `--trim`, `--null`, `--null-data`,
  `--path-separator`, `--stats`, `--pretty`, `--include-zero`, `--sort*`.
  Pseudo-TTY behavior (color auto, headings) stays in
  `tests/integration/output_diff.py` using `script(1)`.
- Walker/ignore/glob/types: hidden, symlinks (`-L`/loop diagnostic), depth,
  max-filesize, one-file-system, sorting, `--files`, `.gitignore`/`.ignore`/
  `.rgignore`, parent/global/info-exclude rules, all ignore flags,
  `--ignore-file` and case-insensitive mode, `-g`/`--iglob`/negation/
  anchored globs, type add/clear/list and errors.
- Encodings: the full encoding fixture matrix (explicit labels, BOM
  detection, UTF-16, invalid labels, `--no-encoding`, `-E none`, binary
  interaction) with 94 manifest cases plus the 501-case `encoding_diff.py`.
- Compression/preprocessors: 40 manifest cases plus the 580-case
  `compress_diff.py` and `doc/compression-support.md`.
- Replacement and JSON: replacement expansion/colors/context/multiline/
  CRLF/null-data cases plus the 66-case `replace_diff.py`; JSON event schema
  (including binary offsets, invalid UTF-8 base64, stats, stdin) plus the
  104-case `json_diff.py`.
- Config/env/stdin/cwd/paths/errors: `RIPGREP_CONFIG_PATH` precedence,
  `--no-config`, missing config warning, config pattern lines, stdin pipes,
  `-` path, no-arg default current directory, relative/absolute path display,
  missing files, unknown flags, invalid numbers/sizes/enums, and validation
  diagnostics.
- Parallelism: `parallel_diff.py` (236 checks) compares parallel runs with
  `rg -j1` and explicit file lists; manifest adds set-comparison cases.

## Implementation fixes triaged from the verification pass

These mismatches were found by the new harness and fixed in the tree:

1. Default-path/stdin detection: a path-less invocation with character-device
   stdin (`/dev/null`, a tty) now searches the current directory like rg,
   using rg's readable-stdin check (regular file, FIFO or socket via `fstat`)
   instead of `isatty(0) == 0`.
2. Leading-`/` glob anchoring: `-g '/a.txt'` and `-g '/*.txt'` now match
   against the search-root-relative path even when the pattern contains no
   further slash, so `/` anchors to the top level.
3. `-uuu` now enables binary searching (`--binary`) in addition to ignore and
   hidden-file overrides.
4. Missing/unreadable `--ignore-file` paths and an unreadable
   `RIPGREP_CONFIG_PATH` now print rg's warning (`path: No such file or
   directory (os error 2)`) while continuing; `--no-messages` suppresses the
   ignore-file warning.
5. CLI validation now matches rg: numeric flags reject empty, negative and
   non-numeric values with rg's `error parsing flag ...: value is not a valid
   number: ...` messages; size flags accept only digits + optional uppercase
   `K`/`M`/`G` (plus integer-overflow diagnostic); `--engine` accepts only
   `default`/`pcre2`/`auto` and `--engine=pcre2` actually selects PCRE2;
   `--hyperlink-format` validates aliases and URL-scheme/`{path}` grammar;
   `--type-add` rejects colons in the glob part; generic `--no-*` negation is
   accepted only for spellings rg accepts.
6. `--help`/`-h`/`--version`/`-V`/`--pcre2-version` short-circuit before
   reading `RIPGREP_CONFIG_PATH`, matching rg (previously a bad config broke
   them). `tests/integration/test_cli.sh` was updated to test a bad config on
   a real search and verify the version short-circuit.

## Known gaps / intentional deviations

These are outside the implemented scope or pre-existing documented gaps; they
are excluded from manifest assertions or covered by the normalizations above
and are not counted as hidden failures.

- `--debug` / `--trace` emit no diagnostics in ideka-rg (step 10 known gap);
  manifest cases compare stdout/exit and normalize stderr debug lines.
- `--generate=KIND` is implemented (step 16): the man page and completion
  scripts are generated from our flag matrix (like `--help`), so their text
  is project-owned and differs from ripgrep's generated files; valid outputs
  use the `generated_doc` normalizer and are content-validated by
  `tests/integration/test_release.py`.
- `--engine=auto` / `--auto-hybrid-regex` do not fall back to PCRE2 for
  PCRE2-only patterns (step 08/09 known gap). The manifest exercises them with
  default-compatible patterns and validates `--engine=invalid`; PCRE2-only
  fallback behavior remains a gap.
- `--hyperlink-format` validation and accepted aliases match rg, but OSC 8
  hyperlink rendering in colored/directory output is not implemented (step 10
  gap); the manifest does not assert colored hyperlink output.
- Unknown flags whose names are a near-miss for a real flag differ only in
  clap's trailing "similar flags are available" hint list (the binary prints
  `rg: unrecognized flag <flag>` and exits 2 identically); those five cases
  normalize the hint block with `strip_clap_hints`.
- `--help`, `--version`, the man page and shell completions are
  implementation-specific text generated from our flag matrix and normalized
  as described above; `test_cli.sh` and `test_release.py` assert their
  content, and `--pcre2-version` is byte-exact.
- Pre-existing step 10/12/14 documented gaps remain (for example binary
  streaming/binary `-v`/context corner cases, early-stop `--pre` failure
  prefix, regex-Pike-VM performance ratios, single-threaded `-q`/`--json`/
  `--stats`/`-z`/`--pre` modes). They are not required by this step's
  manifest.
- Pseudo-TTY tests require `script(1)` and live in
  `tests/integration/output_diff.py`, not in the manifest harness.
- Performance parity is measured by `scripts/bench.sh --gate` (step 14), not
  by wall-clock assertions in the differential manifest; the slow/perf suites
  compare deterministic output on larger generated inputs.

## Verification run

- `bash scripts/test.sh`: all unit tests, all per-feature differential suites,
  release/doc integration test, manifest core 885/885 and compressed 40/40
  passed; exit 0.
- `python3 scripts/differential.py --suite all`: 940/940 passed
  (core=885/885, compressed=40/40, slow=8/8, perf=7/7).
- `python3 scripts/differential.py --binary dist/rg --suite all`: 940/940
  passed against the staged release binary (step 16).
- `bash scripts/release.sh --verify`: reproducible two-pass build, clean-env
  smoke tests, full differential suite, `scripts/test.sh` and
  `scripts/bench.sh --gate` passed.
