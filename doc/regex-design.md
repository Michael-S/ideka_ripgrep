# Regex Engine Design (Step 07)

Implementation: `src/pattern/regex.idk` (namespace `rgpat`) plus generated
Unicode tables in `src/pattern/unicode.idk` (namespace `rguni`).

## Architecture

```text
pattern bytes
   |
   v
recursive-descent parser  --flags-->  AST (RNode pool)
   |                                  literals, classes, anchors,
   |                                  concat/alt lists, groups, repeats
   v
bytecode compiler (continuation-passing, implicit next pc)
   |
   v
ReProgram: ReInst[] + ReClass[] + ReRange[] + capture count
   |
   v
Pike VM (Thompson NFA simulation, leftmost-first, capture slots)
```

### Parser

`ReParse` holds the pattern bytes, current position, inline flag state
(`ci`, `multi`, `dotall`, `swap_greed`), capture numbering, an AST node pool
and the class range builder.

- Alternation and concatenation are stored as first-child/sibling chains.
- Repetitions are AST nodes with `min`, `max` (-1 = unbounded) and `greedy`;
  quantifiers can be stacked (`a**`), matching Rust regex.
- Inline flag groups `(?i)`, `(?m)`, `(?s)`, `(?U)` and scoped `(?i:...)`
  update parser state; ordinary groups save and restore flags on `)`.
- Named groups `(?P<name>...)` and `(?<name>...)` are accepted and numbered in
  order; the names are validated but not exposed in `ReMatch`.

### Compiler

Instructions (`ReInst { op, x, y, z }`):

| opcode | fields | meaning |
|--------|--------|---------|
| `OP_CHAR` | `x=code point`, `y=next`, `z=case_insensitive` | match one code point |
| `OP_CLASS` | `x=class index`, `y=next` | match a code point in the class |
| `OP_ANY` | `x=dotall`, `y=next` | `.` (excludes `\n` unless dotall) |
| `OP_SPLIT` | `x=preferred`, `y=alternative` | ordered fork |
| `OP_JMP` | `x=target` | jump |
| `OP_SAVE` | `x=slot`, `y=next` | record capture slot |
| `OP_ASSERT` | `x=kind`, `y=next` | anchors and boundaries |
| `OP_MATCH` | — | accept |

Compilation is continuation-passing: `compile_node(node, cont)` returns the
start pc of a fragment that falls through to `cont`. Concatenations compile
children in reverse; alternations emit their branch starts first and then a
chain of `SPLIT`s whose preferred side is the first branch; `{m,n}` emits
optional copies followed by mandatory copies plus an optional unbounded tail
loop (`SPLIT` self-loop for greedy, exit-preferred `SPLIT` for lazy).
Group 0 is wrapped with `SAVE 0` / `SAVE 1`; `compile_root` appends
`SAVE 1`, `MATCH` at the end.

### Pike VM

`re_find_at(prog, hay, len, start, match)` scans positions from `start` and
keeps two ordered thread lists. `vm_add_thread_rec` resolves epsilon
instructions (`JMP`, `SPLIT`, `SAVE`, `ASSERT`) in priority order into a
thread with a copy of the capture slots, deduplicating by pc per list
generation (`seen[pc] == gen`). Only consuming instructions and `OP_MATCH`
remain in a list.

- When `OP_MATCH` is seen, its slots become the current best match and the
  remaining lower-priority threads in the current list are discarded; higher
  priority threads already advanced into the next list keep running and may
  replace the match with a longer/higher-priority one. This gives leftmost-
  first semantics (Rust regex / Perl), not leftmost-longest.
- Unanchored search adds a fresh start thread at the tail of the current list
  at each position until a match is found.
- When a consuming thread matches in UTF-8 mode the scan position advances by
  the consumed code point length; otherwise it advances one byte, matching
  ripgrep's byte-oriented API for empty matches on multibyte data.

Assertions: `\A` (text start), `\z` (text end), `^`/`$` (`\A`/`\z` without
`multiline`, line boundaries with it), `\b`/`\B` (Unicode word characters when
`unicode` is enabled, ASCII when not), and internal `WSTART`/`WEND` used for
`-w`. CRLF mode (`options.crlf`) makes `$` match before `\r\n` in multiline
mode.

## Public API

```ideka
struct ReOptions {
    bool case_insensitive; bool smart_case; bool word; bool line_regexp;
    bool fixed_strings; bool multiline; bool dotall; bool unicode; bool crlf;
};
struct ReMatch { int start; int end; int ngroups; int[RE_MAX_SLOTS] slots; };
struct ReIter { int pos; int last_end; bool done; };

re_options_init(ReOptions*)
re_compile(ReProgram*, byte* pattern, int plen, ReOptions*, byte* err, int errcap) -> bool
re_free(ReProgram*)
re_find(ReProgram*, byte* hay, int len, int start, ReMatch*) -> bool  // first match
re_find_at(... same ...)
re_is_match(ReProgram*, byte* hay, int len) -> bool
re_match_group(ReMatch*, int g, int* s, int* e) -> bool
re_iter_init(ReIter*, int start)
re_iter_next(ReProgram*, byte* hay, int len, ReIter*, ReMatch*) -> bool
```

`ReMatch.slots` holds two ints per group (start/end); unset groups have -1.
`re_compile` returns false and fills `err` with a diagnostic of the form:

```text
regex parse error:
    (?:PATTERN)
           ^
error: <message>
```

`rgcli` converts CLI flags to `ReOptions` (`src/main.idk`):
`-i`/`-s`/`-S` map to case flags, `-w`, `-x`, `-F`, `--multiline-dotall`,
`--no-unicode`, `--crlf`; `multiline` is true for ripgrep's line-oriented
search default. The main binary compiles all patterns before search execution
(step 09) so invalid patterns exit 2 with the diagnostic above.

## Empty-match iteration rules

`re_iter_next` mirrors ripgrep's byte-oriented regex iteration:

1. Search from `pos`. If no match, done.
2. Non-empty match: emit, set `pos = end`.
3. Empty match at `m.start >= len`: suppress and stop.
4. Empty match at `m.start == previous match end`: skip, advance `pos` by one
   byte and keep searching.
5. Otherwise emit, set `last_end = end`, advance `pos = end + 1` byte.

Verified against `rg --json` submatches: `a*` on `bab\n` yields `(0,0)`,
`(1,2)`, `(3,3)`; `x*` on `ab` yields `(0,0)`, `(1,1)`, and an empty
haystack yields no iteration matches (single `re_find` still returns
`(0,0)` for an empty pattern).

## Options semantics

- `word` (`-w`): wraps the AST in zero-width `WSTART` / `WEND` assertions
  requiring the preceding/following code point to be non-word or the haystack
  edge. This matches rg's observed behavior for patterns whose edges are
  punctuation (`-w 'foo-'` matches `foo-` and `foo- `, not `xfoo-` or
  `foo-x`) and lets quantified patterns backtrack to a shorter match that
  satisfies the boundary (`-w '[a-z]+-?'` matches `foo` inside `foo-bar`).
- `line_regexp` (`-x`): wraps with `\A` / `\z` assertions.
- `fixed_strings` (`-F`): builds the AST directly from decoded literal
  characters (or bytes in byte mode), no metacharacter parsing.
- `smart_case` (`-S`): parses once, then scans the AST for an uppercase
  trigger. Triggering elements: uppercase literal code points (including
  `\x41` escapes), positive class literals/ranges containing an uppercase
  code point, and any POSIX class (matching rg's behavior for
  `[[:lower:]]`/`[[:upper:]]`). Lowercase-only patterns and negated classes
  such as `[^a-z]` stay case-insensitive. If no trigger is present the
  pattern is reparsed with case-insensitivity enabled.
- `case_insensitive` (`-i`): literals compare via simple case folding;
  classes are case-closed at parse time (see below).
- `multiline`: `^`/`$` match at `\n` boundaries; default false in the engine
  API, set true by ripgrep's line-oriented driver.

## Unicode support

`src/pattern/unicode.idk` is generated from Python 3.12's `unicodedata`
(Unicode 15.0.0) by `scripts/gen_unicode_tables.py`; do not edit by hand. Tables are
stored as ASCII hex strings because IDEKA's `\xHH` string escapes for bytes
>= 0x80 are UTF-8 encoded:

- Simple lower/upper mapping segments (`start, end, delta`) for case folding
  and uppercase detection.
- Extra reverse fold edges for the 34 mappings needed to make simple case
  folding equivalence classes strongly connected through repeated closure
  (e.g. `s`/`S`/`ſ`, `k`/`K`/`K`, titlecase digraphs).
- Word ranges (`\w`: categories L/M/Nd/Nl/No/Pc plus ZWNJ/ZWJ, approximated
  with Python categories), digit ranges (`\d`: Nd), whitespace ranges (`\s`:
  Zs/Zl/Zp plus 9-13 and U+0085).

Supporting functions: `fold_lower`, `fold_upper`, `is_upper`, `is_word_cp`,
`is_digit_cp`, `is_space_cp`, `fold_images`, `extra_fold_images`,
`range_has_upper`, `range_table_count`/`range_table_pair`.

Classes are stored as normalized sorted inclusive ranges. At parse time,
when case-insensitive, each literal/range/class element is closed under
simple case folding transitively (depth 4) before any set operation and
before outer negation; nested negated classes are complemented against the
domain (`0..0x10FFFF` in Unicode mode, `0..0xFF` in byte mode). This matches
rg for `[a-z&&[^aeiou]]`, `[^a]`, `[[:alpha:]]` and special folds.

UTF-8 decoding is code-point based with strict validation. Invalid bytes are
reported as an out-of-domain marker (`RE_INVALID_BASE + byte`) so they do not
match Unicode classes or `.`, while iteration can still step byte-wise for
empty matches across them. With `--no-unicode`, pattern bytes and haystack
bytes are matched as 0..255 code points, ASCII case folding only; non-ASCII
literals inside classes are rejected with "Unicode not allowed here" like rg.

## Supported syntax checklist

- Literals (UTF-8 and raw bytes), `.`, `|`, grouping `(...)`, non-capturing
  `(?:...)`, named capturing `(?P<name>...)`/`(?<name>...)`.
- Quantifiers `* + ? {m} {m,} {m,n}`, greedy and lazy (`?` suffix), stacked
  quantifiers.
- Character classes: ranges, negation, escapes, leading `]`/trailing `-`
  literals, nested classes, POSIX classes `[:alpha:] [:alnum:] [:ascii:]
  [:blank:] [:cntrl:] [:digit:] [:graph:] [:lower:] [:print:] [:punct:]
  [:space:] [:upper:] [:word:] [:xdigit:]` and `[:^name:]`, set operators
  `&&` (intersection), `--` (difference), `~~` (symmetric difference) with
  Rust precedence, and `\d \D \w \W \s \S`.
- Escapes: `\A \z \b \B`, `\n \r \t \f \v \a`, `\xHH`, `\x{...}`, `\uHHHH`,
  `\UHHHHHHHH`, escaped ASCII punctuation; `\b` inside a class is backspace.
- Anchors: `^ $ \A \z \b \B`.
- Inline flags: `i m s U` (on/off and scoped), e.g. `(?i)`, `(?i:...)`,
  `(?-i)`.
- Options `-i`, `-S`, `-w`, `-x`, `-F`, multiline, dotall, `--no-unicode`.

## Limits (explicit, bounded)

`RE_MAX_INST 65536`, `RE_MAX_GROUPS 63` (`RE_MAX_SLOTS 128`),
`RE_MAX_RANGES 65536`, `RE_MAX_CLASSES 4096`, `RE_MAX_AST 65536`,
`RE_MAX_NEST 200`, `RE_MAX_REPEAT 100000`, `RE_MAX_VM_CELLS 8000000`.
Exceeding a limit fails compilation with a clear diagnostic instead of
corrupting memory. VM scratch (two thread lists with per-thread slot copies,
seen arrays) is allocated at compile time and reused across searches; callers
free it with `re_free`. `ReProgram` is not reentrant/thread-safe; step 14 can
add per-worker VM scratch.

## Tests

- Unit: `tests/unit/regex_test.idk` (compiled and run by `scripts/test.sh`)
  covers literals, quantifiers, alternation priority, greedy/lazy, classes,
  POSIX, set operations, escapes, anchors, word boundaries, `-w`/`-x`/`-F`,
  case folding, smart case, Unicode literals/classes/digits, captures,
  inline flags, empty-match iteration, invalid patterns, a 200 KB input,
  invalid UTF-8, and byte mode.
- Differential: `tests/integration/test_regex.sh` runs
  `tests/integration/regex_diff.py` against `/usr/bin/rg` 14.1.0. The curated
  corpus has 3039 checks (3024 match-span cases across default, `-i`, `-S`,
  `-w`, `-x`, `-F`, `--no-unicode`, Unicode and `-U`/`--multiline-dotall`
  groups plus 15 invalid-pattern cases) and all pass.
- CLI: `test_regex.sh` also checks `src/main.idk` exits 2 with a `regex parse
  error` / `error:` diagnostic on invalid patterns and accepts valid and
  `-F` patterns with search execution wired in step 09 (`src/search/search.idk`).

## Known unsupported constructs / gaps

- Unicode property classes `\p{...}` / `\P{...}` are rejected with a clear
  diagnostic (step's documented gap); POSIX ASCII classes and
  `\d \w \s` are supported.
- Inline verbose flag `x` is rejected.
- Look-around (`(?=...), (?!...), (?<=...), (?<!...)`) is rejected (PCRE2 is
  step 08).
- Full Unicode case folding (multi-character expansions such as `ß -> ss`)
  is not supported; simple case-folding equivalence classes are.
- Unknown POSIX class names (`[[:nope:]]`) are rejected; rg 14.1.0 accepts
  some malformed forms without error.
- Named capture names are parsed/validated but not exposed by `ReMatch`;
  captures are available by group number.
- `crlf` option handles `\r\n` line-anchor behavior in the engine; full
  line-terminator stripping for output is the search layer's job.
- Very large counted repetitions above `RE_MAX_REPEAT` or producing more than
  `RE_MAX_INST` instructions are rejected even if rg's configured size limit
  would allow them.
