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

- Design doc path: `doc/regex-design.md`.
- Supported syntax checklist: parser -> AST -> bytecode -> Pike VM in
  `src/pattern/regex.idk`; literals, `.`, classes/ranges/negation, POSIX
  classes, nested classes and set ops (`&&`, `--`, `~~`), `\d \D \w \W \s \S`,
  escapes (`\xHH`, `\x{...}`, `\uHHHH`, `\U...`, control escapes), quantifiers
  `* + ? {m,n}` greedy/lazy and stacked, groups (capturing, non-capturing,
  named), alternation, anchors `^ $ \A \z \b \B`, inline flags `i m s U`,
  `-i/-S/-w/-x/-F`, multiline/dotall, `--no-unicode` byte mode, Unicode
  simple case folding and `\w`/`\d`/`\s` tables from Python unicodedata 15.0.0
  through the generated `src/pattern/unicode.idk` tables. Full checklist and
  exact API (`re_compile`, `re_find`, `re_find_at`, `re_is_match`,
  `re_match_group`, `re_iter_init`/`re_iter_next`, `re_free`) are in
  `doc/regex-design.md`.
- Differential pattern corpus pass count: `tests/integration/test_regex.sh`
  passes 3039/3039 checks against `/usr/bin/rg` 14.1.0 through
  `tests/integration/regex_diff.py`: 3024 match-span cases (default, `-i`,
  `-S`, `-w`, `-x`, `-F`, `--no-unicode`, Unicode and `-U`/multiline-dotall
  groups) and 15 invalid-pattern cases; plus CLI checks for exit code 2 and
  diagnostics. `tests/unit/regex_test.idk` and `scripts/test.sh` pass.
- Known unsupported constructs: `\p{...}`/`\P{...}` Unicode property classes
  (clear diagnostic; documented gap), inline verbose flag `x`, look-around
  (step 08 PCRE2), multi-character full case-folding expansions (`ß -> ss`),
  capture names are validated/ignored (numbered captures available), CRLF
  option covers engine line anchors only, unknown POSIX class names rejected
  (stricter than rg), and explicit limits (`RE_MAX_INST 65536`,
  `RE_MAX_GROUPS 63`, `RE_MAX_RANGES 65536`, `RE_MAX_AST 65536`,
  `RE_MAX_NEST 200`, `RE_MAX_REPEAT 100000`, `RE_MAX_VM_CELLS 8000000`).
- Files changed: `src/pattern/regex.idk`, `src/pattern/unicode.idk`,
  `scripts/gen_unicode_tables.py`, `src/main.idk`,
  `tests/unit/regex_test.idk`, `tests/unit/regex_driver.idk`,
  `tests/integration/regex_diff.py`, `tests/integration/test_regex.sh`,
  `scripts/test.sh`, `doc/regex-design.md`, `doc/00-index.md`.

## Implementation notes

- Architecture is parser -> AST -> bytecode -> Pike VM with capture slots.
  VM thread dedupe by pc keeps leftmost-first priority; a match records slots
  and discards lower-priority threads while higher-priority threads keep
  running so greedy/alternation semantics match Rust regex. Empty-match
  iteration advances by one byte and suppresses empty matches at end of
  haystack / immediately after a previous match end, matching `rg --json`
  spans (verified on multibyte inputs too).
- `-w` is implemented as zero-width WSTART/WEND assertions rather than a
  consuming `(?:^|\W)...(?:\W|$)` wrapper; verified against rg for
  punctuation-edged patterns (`foo-`, `foo-?`, `[a-z]+-?`) and Unicode word
  characters. `-x` wraps with `\A`/`\z`. `-F` bypasses the regex parser and
  builds literal AST nodes.
- Smart case is implemented by a first parse with case-sensitivity off, an
  AST uppercase scan (uppercase literals/escapes, positive class elements
  with uppercase, and POSIX classes as rg treats them), then a second parse
  with `ci` enabled when no trigger exists.
- Unicode tables encode bytes as ASCII hex because IDEKA's `\xHH` string
  escapes UTF-8-encode bytes >= 0x80; `src/pattern/unicode.idk` is generated by
  `scripts/gen_unicode_tables.py` and should not be hand-edited.
- Parser/compiler errors are formatted as `regex parse error:` with the
  `(?:PATTERN)` context line, caret and `error: <message>`, and `src/main.idk`
  compiles every pattern before search execution (step 09) so invalid patterns
  exit 2 with the diagnostic.
- No deviations from the planned scope were required; limits and the
  intentionally rejected constructs are recorded above and in
  `doc/regex-design.md`.
