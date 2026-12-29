# Step 13 — Replacement and JSON Output

## Purpose

Implement `-r/--replace` including capture expansion, and the `--json` event
format.

## Starting state

- Steps 07/08 capture support, step 09 pipeline, step 10 output writer exist.

## Required reading

- `rg --help` flags: `-r/--replace`, `--json`, `--json-lines` (if present),
  `-o`
- ripgrep JSON schema and event examples; generate with `/usr/bin/rg --json`
- `doc/rg-flag-matrix.md`

## Scope

Replacement:

- Replacement string syntax: `$1`, `${name}`, `$name`, `$$` escaping rules,
  unmatched groups, named groups.
- Interaction with `-o/--only-matching`, context, multiline (`-U`), multiple
  matches per line, zero-width matches.
- Replacement output bytes and highlighting behavior match rg.
- Error handling for invalid group references (rg behavior: what does it do?).

JSON:

- NDJSON event stream: `begin`, `match`, `context`, `end`, `summary` events
  with exact fields: path (text/bytes), lines (text/bytes), line_number,
  absolute_offset, submatches with match/text and start/end offsets.
- Stats in summary: elapsed, searches, searches_with_match, bytes_searched,
  bytes_printed, matched_lines, matches.
- `--json` implies color off / no headings; output is bytes-safe with base64
  or lossy text fields exactly as rg does.
- Non-UTF8 path/data representation matches rg's schema.

## Tasks

1. Probe rg JSON output across fixtures and record schema/examples in
   `doc/json-schema.md`.
2. Implement JSON string escaping/encoding (including invalid UTF-8 handling)
   and event builder.
3. Implement replacement expansion using capture spans; make sure original
   line terminators are preserved appropriately.
4. Differential tests byte-for-byte for JSON on deterministic single-thread
   runs (elapsed value differs; normalize that one field by JSON parsing in the
   harness).
5. Tests for replacement edge cases and captures from both regex engines.

## Acceptance criteria

- JSON events validate and match rg field-for-field except timing values.
- Replacement output matches rg byte-for-byte on corpus including named
  captures and multiline.
- Invalid patterns/group refs behave consistently and documented.

## Pitfalls

- JSON offsets are byte offsets relative to the whole file, not line-local.
- `text` fields use lossy UTF-8 conversion; `bytes` fields are base64. Do not
  swap them.
- Replacement in multiline mode operates on match span, not per line.
- Escaping `$` in replacement is easy to mishandle.

## Completion record

- Status: implemented.
- Schema doc path: `doc/json-schema.md`.
- Files changed: `src/search/search.idk` (replacement engine: capture-slot
  iterator, `$` template expansion with `$$`/`$name`/`${name}`/unmatched
  groups, line + multiline + `-o` + `--vimgrep` + color interval output,
  CRLF/--null-data terminators; JSON Lines writer with UTF-8 validation,
  serde_json-compatible escaping, standard base64 `bytes` fields, event
  builder, multiline chunk grouping, 14.1.0-compatible summary aggregation,
  timing formatting), `src/pattern/regex.idk` (named capture-group-table
  storage and `re_group_index` lookup for `(?P<name>)`/`(?<name>)`),
  `tests/unit/replace_json_test.idk`, `tests/integration/replace_diff.py`,
  `tests/integration/json_diff.py`,
  `tests/integration/test_replace_json.sh`, `tests/corpus/replace/*`,
  `scripts/test.sh`, `doc/json-schema.md`, `doc/00-index.md`.
- Differential results: `replace_diff.py` **66/66 checks passed** vs
  `/usr/bin/rg` 14.1.0 (exact stdout/stderr/exit code: captures and dollar
  escaping incl. unknown/empty refs, named captures in default and PCRE2
  engines, `-o`, `--vimgrep`, context/passthru/invert, zero-width and empty
  patterns, replacement newlines, colors, CRLF/--null-data, multiline
  chunks). `json_diff.py` **104/104 checks passed** vs rg 14.1.0 (parsed
  JSON timing normalized; exact exit code/stderr: all five event types,
  byte-safe text/base64 fields including invalid-UTF8 paths and lines,
  escaping, context/invert/passthru, `-m`, `--null-data`, CRLF, encoding
  conversions and `-z`, explicit binary files, multiline chunk events,
  ignored flags, quiet/mode interactions). Unit `replace_json_test` PASS.
  Full `scripts/test.sh` passes all suites (including pre-existing
  differential suites).
- Behavior notes / deviations:
  1. rg 14.1.0's JSON printer does not emit a `replacement` field for
     submatches even when `-r` is used; this implementation matches that
     (the earlier ripgrep 15.x probe used during planning had it, but the
     reference oracle is 14.1.0 as stated in the plan).
  2. JSON stats follow rg 14.1.0's aggregation quirk: non-quiet summaries
     only accumulate files that emitted at least one event, while `-q`
     summaries count every searched file; `-m 0` suppresses even the
     summary. Explicit binary files report `binary_offset` and truncate
     `bytes_searched` to it.
  3. Multiline JSON/replacement grouping: ordinary single-line matches group
     per line; line-terminator-only/empty matches (`^`, `$`, `\n`, `x*`) and
     adjacent multi-line matches merge contiguous matched-line blocks into
     one event/record, matching rg 14.1.0 probes. Rare alternations of a
     cross-line match and a single-line match on a non-contiguous line follow
     the same contiguous-line merge rule.
  4. `-r` combined with `--max-columns-preview` truncates/counts the replaced
     output (approximation for the "N more matches" count, which counts
     merged highlight intervals rather than original matches in the preview
     banner); not exhaustively differentially covered. General `-r` output,
     color highlighting (adjacent replacement spans merge), and multiline
     replacements are byte-identical to rg on the differential corpus.
  5. Invalid group references (`$9`, `${bad}`, `$1x`) expand to empty; an
     unclosed `${` and `${}` stay literal, matching regex::Captures::expand.
     Invalid patterns continue to exit 2 with the step 07 diagnostic.
