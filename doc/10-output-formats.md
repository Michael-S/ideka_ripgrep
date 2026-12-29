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

- Formats implemented:
- Byte-diff test results:
- Known formatting gaps:
