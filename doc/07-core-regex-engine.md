# Step 07 — Core Regex Engine (Rust-Regex-Compatible)

## Purpose

Implement the default regex engine behavior used by ripgrep. Existing
`src/stdlib/regex.idk` is too limited (anchored/full-text, no captures, small
limits), so this step builds a dedicated engine for the project.

## Starting state

- Step 02 complete; stdlib regex source read for reusable ideas.
- No search pipeline dependency yet; can proceed in parallel with steps 04–06.

## Required reading

- ripgrep regex syntax documentation (`rg --help`, regex crate syntax docs if
  available; system `rg` as oracle)
- IDEKA language spec on bit ops, arrays, allocation, Unicode notes
- `<IDEKA checkout>/src/stdlib/regex.idk`
- `doc/rg-flag-matrix.md`

## Scope

Target syntax/behavior of ripgrep's default engine (Rust `regex` crate, not
PCRE2):

- Literals, `.`, character classes, negated classes, escapes, POSIX classes
  where supported, `\d \w \s` and Unicode-aware variants.
- Quantifiers `* + ? {m,n}` greedy and lazy (`?` suffix), alternation, groups,
  capturing and non-capturing groups.
- Anchors `^ $ \A \z \b \B`; line-oriented vs multi-line mode (`-U/--multiline`,
  `--multiline-dotall`).
- Case-insensitive search (`-i`), smart case (`-S`), Unicode case folding
  behavior as far as possible; document exact supported Unicode tables.
- Flags like `-x/--line-regexp`, `-w/--word-regexp`, `-F/--fixed-strings`.
- Leftmost-first match semantics for alternation, greedy/lazy correctness.
- Capture groups needed for `--replace` and `--json`.
- Empty-match iteration rules: must advance safely and match rg behavior.
- Error messages for invalid regex must be clear and exit 2.

## Implementation guidance

1. Choose an explicit architecture: parser -> AST -> NFA/DFA or Pike VM with
   capture slots. Document it in `doc/regex-design.md` before coding.
2. Use byte-oriented instructions with UTF-8 handling strategy; for full
   Unicode support, plan a decoding layer or Unicode tables generated from the
   reference source available offline? If offline, define subset and record it
   as a known gap (must not crash).
3. Implement a compiled program with bounded memory and explicit limits; avoid
   the 512-instruction cap from stdlib regex.
4. Provide API:
   - `compile(pattern, options) -> program or error`
   - `find(program, haystack, start) -> match spans + captures`
   - `find_iter` behavior with empty-match rules
   - `is_match`
5. Tests: syntax unit tests, match-span tests for greedy/lazy/alternation,
   captures, anchors, word/line modes, invalid patterns, long inputs.

## Acceptance criteria

- Match spans and `is_match` results match `/usr/bin/rg` behavior on a curated
  pattern corpus for supported syntax.
- Invalid patterns exit with code 2 and a useful diagnostic.
- No crashes on large inputs, empty patterns, or empty haystacks.

## Pitfalls

- Rust regex is leftmost-first, not POSIX leftmost-longest; implement the right
  priority in NFA thread ordering.
- Unicode `\w`/case-folding is a large surface; do not silently claim full
  support—record tables/support in notes.
- Avoid exponential backtracking; use automata/Pike VM style execution.
- Match offsets must remain valid for slicing and replacement.

## Completion record

- Design doc path:
- Supported syntax checklist:
- Differential pattern corpus pass count:
- Known unsupported constructs:
