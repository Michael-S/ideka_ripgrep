# Step 09 — Search Pipeline and Search Modes

## Purpose

Connect traversal, ignore handling, I/O, and pattern matching into the core
`rg` search semantics.

## Starting state

- Steps 03, 04, 05, 06, 07 (and ideally 08) complete.

## Required reading

- `rg --help` sections for matching and output mode flags
- `doc/rg-flag-matrix.md`; existing modules from prior steps
- Fixture corpus and oracle `rg`

## Scope

Implement all search-selection flags and per-file semantics:

- Basic match: print matching lines; pattern from CLI/`-e`/`-f`; multiple
  patterns are ORed.
- `-i/--ignore-case`, `-S/--smart-case`, `-F/--fixed-strings`, `-x/--line-regexp`,
  `-w/--word-regexp`, `-v/--invert-match`.
- `-m/--max-count` per file, `--max-columns` with `--max-columns-preview`.
- `-l/--files-with-matches`, `--files-without-match`, `-c/--count`,
  `--count-matches`, `-q/--quiet`.
- `-A/-B/-C` context lines, `--context-separator`, `--no-context-separator`,
  `--passthru`, `-o/--only-matching`, `-r/--replace` selection, `--include-zero`.
- Multiline: `-U/--multiline`, `--multiline-dotall`; match spans across lines.
- Sorting interaction (`--sort`) and deterministic output.
- Exit code aggregation across files (error = 2, match = 0, none = 1).
- Stop-early behavior for `-q`, `-l`, `--files-without-match` where safe.
- `--no-messages` and error collection.

## Tasks

1. Define a search job/result interface between walker and matcher.
2. Implement streaming per-line matching using LineReader and regex API;
   handle match spans for highlighting/replacement.
3. Implement each mode above with focused tests.
4. Implement multiline matching with buffer windows that cover cross-line
   matches; account for matches spanning read boundaries.
5. Wire output through a formatter interface (implemented in step 10).
6. Add integration fixtures and compare to oracle for each flag.

## Acceptance criteria

- Differential tests pass for all modes listed on fixtures including binary
  and empty files (binary specifics may land in step 11 but behavior must not
  crash).
- Exit codes match rg for match/no-match/error combinations.
- Context merging and separators match rg.

## Pitfalls

- `-m` stops reading after N matching lines per file, not N total.
- `-o` with context has its own rules; verify against rg.
- Invert match with context and line numbers is easy to get wrong.
- Multiline matching invalidates simple line-only iteration; design boundaries
  now.
- Binary detection may end scanning early; coordinate with step 11.

## Implementation notes

Status: implemented.

- Module layout: `src/search/search.idk` (namespace `rgsearch`) owns the
  search pipeline. `rgwalk::walk_collect` (in `src/walk/walker.idk`) returns
  the filtered/sorted file list plus an `explicit_root`/`is_stdin` marker per
  entry, reusing step 04/05 traversal, ignore, glob/type and sort behavior.
  `src/main.idk` validates patterns (including the default engine's
  "literal newline is not allowed without -U" diagnostic) and calls
  `rgsearch::run_search`.
- Matching uses both engines through one `Matcher`: regex patterns are joined
  as `(?:p1)|(?:p2)` (fixed strings escaped first) and PCRE2 uses
  `pcre_compile_many`; one shared `mat_next` iterator mirrors rg's empty-match
  advancement (including the trailing empty match at end-of-line/EOF) for
  spans, `-o` and `--count-matches`.
- Output seam for step 10: all formatting is in `emit_store_output`, `emit_*`
  and `out_*` helpers in `src/search/search.idk`, fed by `LineStore` line
  records (`matched`, `covered`, per-line span ranges) and `SearchState`.
  Step 10 can replace these helpers with the buffered writer/color/TTY
  formatter without changing matching or collection.
- CLI ordering decisions recorded in `src/cli/cli.idk`: search mode flags
  (`-c`, `--count-matches`, `-l`, `--files-without-match`) are last-wins via
  `Options.search_mode`; `-H`/`-I` are last-wins via `filename_mode`;
  `-A`/`-B`/`-C` track explicit presence (`before_context_set`/
  `after_context_set`) so an explicit `-A0` overrides `-C`; a context flag
  after `--passthru` clears passthru and a later `--passthru` overrides
  context (both orders match rg); `--no-context-separator` stores a null
  separator so it prints nothing between groups (an empty
  `--context-separator=` prints a blank line).
- Binary policy: files discovered by directory traversal are skipped in the
  default mode (including `-c --include-zero` and `-l`), searched when
  `--binary` or `-a` is given; explicit file roots are searched and report
  `binary file matches (found "\0" byte around offset N)` in print modes
  (with `path: ` prefix when filenames are shown). `--files-without-match`
  over only skipped discovered binaries exits 0 without output, matching
  rg 14.1.0. `-m 0` produces no output and exit 1 in every mode.
- Multiline (`-U`): whole-buffer match scan with line/segment mapping;
  `^`/`$` and `-x` use line anchors (fixed the default engine's `-x` wrapper
  from BOT/EOT to BOL/EOL in `src/pattern/regex.idk` so `-U -x` works).
  `--stop-on-nonmatch` disables multiline matching and stops a file at the
  first non-matching line after at least one match. `-m` in multiline mode
  follows rg's observed behavior (single-line matches stop per line;
  cross-line matches keep contiguous matched-line runs up to the count).
  `--multiline` + `--invert-match` in count/files modes returns no matches
  (mirrors rg 14.1.0).
- Known rg-compatible quirks implemented: `-M` omits full lines at
  `len >= max_columns` (bytes) while preview truncates by Unicode chars;
  `-o` omits match excerpts only when `len > max_columns` and previews them
  as `<prefix> [... 0 more matches]`; context lines use
  `[Omitted long context line]` and ` [... omitted end of long line]`.
- Deferred to owning steps: `-r/--replace` and `--json` (step 13); colors,
  headings, TTY defaults, `--vimgrep`, `--trim`, `--stats`, byte/column
  offsets and `-0` field details (step 10); encoding/BOM/binary policy edge
  cases (step 11); `-z`/`--pre` (step 12); parallel search/perf (step 14).
  `--auto-hybrid-regex` remains unwired as noted in step 08.
- Test repair: `tests/unit/pcre_test.idk` had a pre-existing missing
  `PcreIter it;` declaration in `span_count` that made `scripts/test.sh`
  stop before integration; fixed so the full suite can gate this step.

## Completion record

- Modes implemented: basic line match (`-e`/`-f`/multiple ORed patterns,
  regex and PCRE2), `-i/-S/-F/-x/-w/-v`, `-m`, `-M/--max-columns-preview`,
  `-l`, `--files-without-match`, `-c`, `--count-matches`, `-q`,
  `-A/-B/-C`, `--context-separator`, `--no-context-separator`, `--passthru`,
  `-o`, `--include-zero`, `--stop-on-nonmatch`, `-U/--multiline` and
  `--multiline-dotall`, `--crlf`, `--null-data`, `--text`, `--binary`,
  binary detection/message policy, stdin and `-` input, `--sort`/`--sortr`/
  `--sort-files` interaction, `--no-messages`, error collection and exit
  codes, default plain output bytes.
- Differential test command/results:
  `RG_BIN=build/main/main python3 tests/integration/search_diff.py` →
  `search_diff: 367/367 checks passed` (stdout bytes, stderr bytes and exit
  codes vs `/usr/bin/rg 14.1.0`). `bash tests/integration/test_search.sh`
  builds and runs the differential suite plus CLI smoke checks. Fixtures live
  under `tests/corpus/search/`.
- Files changed: `src/search/search.idk` (new), `src/main.idk`,
  `src/cli/cli.idk`, `src/walk/walker.idk`, `src/pattern/regex.idk`,
  `tests/unit/pcre_test.idk`, `tests/integration/search_diff.py` (new),
  `tests/integration/test_search.sh` (new), `tests/corpus/search/*` (new
  fixtures), `tests/integration/test_regex.sh`,
  `tests/integration/test_pcre.sh`, `scripts/test.sh`, `doc/00-index.md`, `doc/09-search-pipeline.md`,
  and stale-status notes in `doc/03-cli-surface-and-config.md`,
  `doc/07-core-regex-engine.md`, `doc/08-pcre2-mode.md`, `doc/10-output-formats.md`,
  `doc/regex-design.md`.
- Known mismatches/gaps: `-r/--replace`, `--json`, output formats/TTY/colors,
  encodings, compression and parallelism are owned by later steps (see above);
  `--auto-hybrid-regex` still falls back only to the default engine; invalid
  default-regex pattern diagnostic caret formatting remains step 07's existing
  output (the search differential suite checks rc/error presence for those,
  not byte-identical caret text); rg's inter-file order without `--sort` is
  thread-dependent, so differential directory cases use `--sort path`.
