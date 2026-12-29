# Step 10 — Output Formats, Colors, and TTY Behavior

## Purpose

Implement ripgrep-compatible output rendering for all modes.

## Starting state

- Step 09 complete; its default plain formatter lives in
  `src/search/search.idk` (`emit_store_output` / `out_*` helpers) and is the
  seam this step replaces with the writer abstraction.

## Required reading

- `rg --help` output flags; test actual colors/escapes with `rg --color=always`
- `doc/rg-flag-matrix.md` output flags
- IDEKA stdlib console/io/terminal APIs

## Scope

- Default output mode depends on TTY: heading + line numbers + colors when
  stdout is a TTY; plain with path prefix when piped; `--color=always|auto|never`,
  `--colors` color spec parsing.
- Path prefixes: `-H/--with-filename`, `-I/--no-filename`, `--no-heading`,
  `--heading`, `--no-line-number`, `-n/--line-number`, `-N`.
- Separators: `--field-match-separator`, `--field-context-separator`,
  `--path-separator`, `-0/--null`, `--null-data`.
- Context block formatting, `--separator`/`--context-separator`, `--group-separator`.
- Match highlighting with `--color=always`, including multiple matches per line
  and `-o`; color precedence/reset codes.
- `--vimgrep`, `--json` (hook; full JSON step 13), `--count`, `-c`, `-l`, `-q`.
- `--trim`, `--max-columns` truncation and preview indicator.
- `--stats` (if feasible; define exact format against oracle), `--debug` maybe
  not required.
- Errors to stderr with `rg:` prefix, binary file notices.
- Broken pipe handling: exit promptly without stack trace/crash.

## Tasks

1. Implement a writer abstraction that buffers output per file for parallel
   safety and flushes once.
2. Implement ANSI style state and color spec parser matching rg's `--colors`
   key names (path, line, match, context, etc.).
3. Implement each format mode; reuse the same search result structures.
4. Add TTY detection for auto mode. Test with a pseudo-TTY or explicit
   `--color=always` (CI has no TTY).
5. Differential tests compare bytes with `rg --color=always` and with
   `--color=never`; normalize only version/help if needed.
6. Test broken pipe (e.g. pipe to `head -1`) exits gracefully.

## Acceptance criteria

- Byte-identical output to `rg` for selected flags on fixtures:
  default non-TTY, `--color=always`, `-n -H`, `--heading`, context flags,
  `-o`, `--vimgrep`, separators, `--null`, max-columns.
- TTY auto behavior verified with `script`/pty where possible.
- No hangs or crashes on closed pipe.

## Pitfalls

- Color reset placement around matched tokens and line prefixes is exact;
  diff against oracle.
- Path separator handling and relative path display must match cwd/root logic.
- `--null` affects field terminators, not just paths; read flag docs carefully.
- Flush order in parallel mode must not interleave file blocks.

## Completion record

- Formats implemented: buffered per-file `Writer` in `src/output/output.idk`
  (flushed once per file, EPIPE-safe, byte counter for `--stats`); color style
  model and `--colors` parser matching rg's diagnostics, defaults (path
  magenta, line green, match bold red, column empty) and ANSI ordering;
  `--color=always|auto|never|ansi` with TTY, TERM/dumb and NO_COLOR rules;
  non-TTY plain and TTY heading+line-number defaults; `--heading`/`--no-heading`,
  `-n/--line-number`, `-N`, `-H`/`-I`, `-p/--pretty` alias ordering;
  `--path-separator` (including rg's single-byte validation error), `--null`
  and `--null-data` field/line terminators; field/context/group separators;
  match highlighting for multiple matches, `-o`, context, passthru, invert,
  max-columns omission/preview messages and match-count indicators; `-b` and
  `--column` field order; `--trim`; `--vimgrep` (repeats full line per match,
  per-match column/offset, forces line numbers/columns/filename, disables
  heading); `--stats` aggregate counters and six-decimal timing lines;
  `--files` path coloring and path separator; SIGPIPE ignored with silent
  exit 1 on broken pipe.
- Byte-diff test results: `RG_BIN=build/main/main python3
  tests/integration/output_diff.py` -> `output_diff: 232/232 checks passed`
  (stdout/stderr bytes, TTY cases via `script(1)`, broken-pipe check against
  `/usr/bin/rg 14.1.0`); `tests/unit/output_test.idk` passes; existing
  `search_diff.py` remains 367/367. `bash tests/integration/test_output.sh`
  builds and runs the suite.
- Known formatting gaps: `--debug`/`--trace` flags are parsed but emit no
  diagnostics (not required); `--hyperlink-format` validation/aliases are
  accepted (step 15) but OSC 8 hyperlink rendering is not implemented;
  `--json` was a hook in step 10 and is now the
  JSON Lines writer from step 13 (`doc/json-schema.md`);
  stats `bytes searched` for explicit binary files reports 0 instead of rg's
  partial-read count, and inter-file heading blank lines are counted in
  `Bytes printed` (matching rg with `--sort`, while rg's parallel mode can
  undercount separators); `--files` does not implement rg's `-l`/heading
  interactions beyond paths/colors/separators.
- Files changed: `src/output/output.idk` (new), `src/search/search.idk`,
  `src/cli/cli.idk`, `src/walk/walker.idk`, `src/main.idk`,
  `tests/unit/output_test.idk` (new), `tests/integration/output_diff.py`
  (new), `tests/integration/test_output.sh` (new),
  `tests/corpus/output/trim.txt` (new), `scripts/test.sh`, `doc/00-index.md`,
  `doc/10-output-formats.md`, `doc/09-search-pipeline.md`.
