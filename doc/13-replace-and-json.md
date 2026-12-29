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

- Schema doc path:
- Differential results:
- Known gaps:
