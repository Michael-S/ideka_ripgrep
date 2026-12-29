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

## Completion record

- Modes implemented:
- Differential test command/results:
- Known mismatches:
