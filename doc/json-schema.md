# rg --json Schema (ripgrep 14.1.0 reference)

Recorded from `/usr/bin/rg --json` probes on this host (ripgrep 14.1.0).
The implementation in `src/search/search.idk` emits these NDJSON events
byte-for-byte (except wall-clock timing values) for a normal search
(`MODE_NORMAL`). JSON Lines is only used for search results; `-c`, `-l`,
`--count-matches`, `--files-without-match`, `--files` and `--type-list` keep
their ordinary output format when `--json` is also given. `--stats`, `-n`,
`-b`, `--column`, `--color`, `--heading`, `-M/--max-columns`, `-o` and `-r`
do not change JSON fields (`-r` does not add a `replacement` field in
14.1.0). `-q` suppresses all events and prints only the summary.

## Event objects

One JSON object per line, each with top-level keys in this order:

- `{"type":"begin","data":{"path":<data>}}`
- `{"type":"match","data":{"path":<data>,"lines":<data>,"line_number":N,"absolute_offset":N,"submatches":[...]}}`
- `{"type":"context","data":{"path":<data>,"lines":<data>,"line_number":N,"absolute_offset":N,"submatches":[...]}}`
- `{"type":"end","data":{"path":<data>,"binary_offset":null|N,"stats":{...}}}`
- summary (last line, always written for a normal search unless `-m 0`):
  `{"data":{"elapsed_total":<time>,"stats":{...}},"type":"summary"}`

`<data>` is `{"text":"..."}` when the bytes are valid UTF-8 and
`{"bytes":"<standard base64 with padding>"}` otherwise. This applies to
`path`, `lines`, and each submatch `match`. Escaping is serde_json style:
`\"`, `\\`, `\b`, `\f`, `\n`, `\r`, `\t`, and `\u00xx` (lowercase) for
other control bytes; non-ASCII valid UTF-8 is written raw. `/` is not
escaped.

Submatches are
`{"match":<data>,"start":N,"end":N}` where start/end are byte offsets within
the event's `lines` text (start of the line content, before the line
terminator). Positive context lines in an inverted search (`-v -A1` around
non-matching lines) can carry submatches when the context line matches the
pattern; inverted match events always have `"submatches":[]`.

`absolute_offset` is the byte offset of the event's `lines` start within the
decoded/transcoded buffer (after BOM removal, encoding conversion and -z/--pre
decompression, not the compressed/raw on-disk bytes). `lines` includes the
original line terminator (`\n`, `\r\n` or NUL with --null-data); the final
line without a terminator has none. `line_number` is 1-based.

### Multiline (`-U`)

Matches are grouped into events:

- A match contained in one line contributes to that line's event (multiple
  matches on a line share one event and produce multiple submatches).
- A match spanning lines produces one event whose `lines` is the full lines
  from its start line through its end line (terminators included),
  `line_number` is the start line, and its submatch offsets are relative to
  the start of that text.
- Matches that consist only of line terminators or empty matches (`^`, `$`,
  `x*`, `\n`) and subsequent matches on contiguous lines are merged into one
  event covering the contiguous line block, as rg 14.1.0 does.
- A multi-line match causes following matches on contiguous lines to merge
  into the same event.

`matched_lines` in stats counts lines covered by matches (for a cross-line
match spanning two lines it is 2); `matches` counts matches.

### Binary files

- Binary files discovered by directory traversal are skipped by default in
  JSON mode (no events, no stats contribution).
- Explicitly named binary files are searched; matches are still emitted as
  events and the end event reports `binary_offset` as the offset of the
  first NUL byte, with `bytes_searched` equal to that offset. With
  `-a/--text` or `--null-data`, `binary_offset` is `null` and
  `bytes_searched` is the full decoded length. `--binary` alone still
  reports `binary_offset` and truncates `bytes_searched` to it. The line
  containing the NUL is emitted like any line, with `\u0000` escaped in the
  JSON text.

## Stats

`stats` objects appear in `end` events and the summary:

- End event key order: `elapsed`, `searches`, `searches_with_match`,
  `bytes_searched`, `bytes_printed`, `matched_lines`, `matches`.
- Summary stats key order: `bytes_printed`, `bytes_searched`, `elapsed`,
  `matched_lines`, `matches`, `searches`, `searches_with_match`.
- Timing objects: `{"secs":N,"nanos":N,"human":"0.000016s"}` in end events
  (`secs`,`nanos`,`human`); summary timing objects use key order
  `human`,`nanos`,`secs`. `human` is seconds rounded to six decimals with an
  `s` suffix (`0.000016s`, `0.000724s`). The harness normalizes these fields.
- `bytes_printed` counts the JSON bytes written for `begin`/`match`/`context`
  events only (end and summary events excluded). Per-file end events report
  the bytes of that file's events; the summary reports the total across
  emitted files.
- rg 14.1.0-specific aggregation: in normal (non-quiet) JSON mode, the
  summary only includes files that produced at least one event (so a file
  with no matches contributes 0 to `searches`, `bytes_searched`,
  `matched_lines`, `matches`). With `-q`, the summary counts every searched
  file. `bytes_searched` for a file is the decoded buffer length, or the
  binary offset for explicit binary files (and for `-m N` it stops at the
  last matching line only when the searcher actually stopped early; for
  multiline cross-line matches the full file is counted). `-m 0` produces no
  output at all (not even the summary) and exits 1.
- Missing path errors stay on stderr; the summary still prints with zeros
  for searches/bytes and exit code 2.

## Timing normalization in tests

`tests/integration/json_diff.py` parses every output line with `json.loads`,
replaces `elapsed`/`elapsed_total` objects with a fixed sentinel, re-dumps
with compact separators and compares the normalized lines together with
exact exit code and stderr bytes.

## Examples

```
$ rg --json foo a.txt
{"type":"begin","data":{"path":{"text":"a.txt"}}}
{"type":"match","data":{"path":{"text":"a.txt"},"lines":{"text":"foo bar baz\n"},"line_number":2,"absolute_offset":12,"submatches":[{"match":{"text":"foo"},"start":0,"end":3}]}}
{"type":"end","data":{"path":{"text":"a.txt"},"binary_offset":null,"stats":{"elapsed":{"secs":0,"nanos":16391,"human":"0.000016s"},"searches":1,"searches_with_match":1,"bytes_searched":24,"bytes_printed":228,"matched_lines":1,"matches":1}}}
{"data":{"elapsed_total":{"human":"0.000724s","nanos":723642,"secs":0},"stats":{"bytes_printed":228,"bytes_searched":24,"elapsed":{"human":"0.000016s","nanos":16391,"secs":0},"matched_lines":1,"matches":1,"searches":1,"searches_with_match":1}},"type":"summary"}

$ rg --json -C1 foo a.txt
{"type":"begin","data":{"path":{"text":"a.txt"}}}
{"type":"context","data":{"path":{"text":"a.txt"},"lines":{"text":"hello world\n"},"line_number":1,"absolute_offset":0,"submatches":[]}}
{"type":"match", ... }
{"type":"end", ... }

$ rg --json foo bad.txt   # invalid UTF-8 line bytes
{"type":"match","data":{"path":{"text":"bad.txt"},"lines":{"bytes":"Zm9vIP/+IGJhcgo="},...}}
```
