# ideka-rg Usage and Compatibility

`ideka-rg` is a drop-in-compatible reimplementation of ripgrep (`rg`)
14.1.0 for Linux x86-64, written in the IDEKA language. The release binary is
named `rg` and targets byte-level parity with `rg` 14.1.0 for the supported
scope, as verified by the differential suite.

- Implementation version: **1.0.0**
- Compatibility target: **ripgrep 14.1.0** (Linux x86-64)

## Installing / running

Build from a checkout:

```sh
export IDEKA_SRCDIR=/home/mswierczek/Documents/projects/ideka_flux/ideka
bash scripts/build.sh src/main.idk     # -> build/main/main
```

Or build and stage a release artifact:

```sh
bash scripts/release.sh                # -> dist/rg
install -Dm755 dist/rg /usr/local/bin/rg
install -Dm644 dist/rg.1 /usr/local/share/man/man1/rg.1
install -Dm644 dist/completions/rg.bash /usr/share/bash-completion/completions/rg
```

`dist/rg` is a standalone dynamically linked ELF executable. At runtime it
needs only glibc (the dynamic loader and `libc.so.6`). It does **not** need
the IDEKA compiler, `IDEKA_SRCDIR`, IDEKA stdlib files, or any special
environment variables.

Optional runtime components:

- `libpcre2-8.so.0` (PCRE2 10.x, JIT recommended) is loaded lazily with
  `dlopen` when `-P/--pcre2` or `--engine=pcre2` is used. If it is absent,
  default-engine searches still work and PCRE2 requests report that PCRE2 is
  unavailable.
- External decompressors (`gzip`, `bzip2`, `xz`, `lz4`, `brotli`, `zstd`,
  `uncompress`) are spawned only for `-z/--search-zip`; missing binaries fall
  back to raw search without an error, matching rg.
- `--pre=COMMAND` runs the specified command via `execvp` (`PATH` lookup).

`ldd` output and the exact checksum/compiler/version metadata for a release
are recorded in `dist/BUILD-INFO.txt`. The release build compiles twice and
requires the two binaries to be byte-identical.

## Command line

```
rg [OPTIONS] PATTERN [PATH ...]
rg [OPTIONS] -e PATTERN ... [PATH ...]
rg [OPTIONS] -f PATTERNFILE ... [PATH ...]
rg [OPTIONS] --files [PATH ...]
rg [OPTIONS] --type-list
rg [OPTIONS] --generate=KIND
command | rg [OPTIONS] PATTERN
rg [OPTIONS] --help
rg [OPTIONS] --version
```

Supported behavior includes:

- Recursive directory walking with sorting (`--sort`, `--sortr`,
  `--sort-files`), hidden files (`-.`, `--hidden`), symlink following (`-L`),
  depth limits, size limits, one-file-system, globs (`-g`, `--glob`,
  `--iglob`, `--glob-case-insensitive`) and file types (`-t`, `-T`,
  `--type-add`, `--type-clear`, `--type-list`).
- Ignore semantics: `.gitignore`, `.ignore`, `.rgignore`, parent-directory
  ignore files, `.git/info/exclude`, global git ignore, `--ignore-file`,
  `--no-ignore*`, `--no-require-git`, `-u/-uu/-uuu`.
- Default regex engine compatible with Rust's regex crate syntax (Unicode
  classes, case folding, POSIX classes, set operations, captures,
  leftmost-first matching, `-F`, `-w`, `-x`, `-i`/`-s`/`-S`, `--no-unicode`,
  `-U`/`--multiline`, `--multiline-dotall`, `--crlf`, `--null-data`).
- PCRE2 mode (`-P/--pcre2`, `--engine=pcre2`, `--pcre2-unicode`,
  `--no-pcre2-unicode`, `--pcre2-version`) via runtime `dlopen` of
  `libpcre2-8`.
- Encodings (`-E/--encoding`, `--no-encoding`, BOM detection, UTF-8/UTF-16
  and the WHATWG/encoding_rs label set, lossy decoding) and binary-file policy
  (`--binary`, `-a/--text`, binary diagnostics).
- Compressed files (`-z/--search-zip`, `--pre`, `--pre-glob`, `--no-pre`).
- Search modes: standard, `-l/--files-with-matches`,
  `--files-without-match`, `-c/--count`, `--count-matches`, `-q/--quiet`,
  `-v/--invert-match`, `-o/--only-matching`, `-m/--max-count`,
  `-M/--max-columns` + preview, context (`-A/-B/-C`, `--passthru`),
  `--stop-on-nonmatch`.
- Output formats: TTY-aware color (`--color`, `--colors`, `-p/--pretty`),
  headings, line/column/byte numbers, separators, `--path-separator`,
  `--null`, `--trim`, `--vimgrep`, `--stats`, `--include-zero`, `--files`
  coloring, SIGPIPE-safe exit on broken pipes.
- Replacement (`-r/--replace` with `$1`, `$name`, `${name}`, `$$`) and JSON
  output (`--json`, NDJSON begin/match/context/end/summary events; schema in
  `doc/json-schema.md`).
- Parallel per-file searching (`-j/--threads`, default automatic) with
  ordered output and literal fast paths; single-threaded for `--sort*`,
  `-q`, `--json`, `--stats`, `-z`, `--pre`, stdin and `-j1`.

`--help`, `--version`, `--pcre2-version`, `--type-list`, `--files` and
`--generate=KIND` are action flags; like rg, `--version`/`--help` win over
other action flags and `--files`/`--type-list`/`--generate` use last-wins
semantics within their group.

Aliases accepted for rg compatibility: `--passthrough` (`--passthru`),
`--maxdepth` (`--max-depth`), `--print0` (`-0/--null`).

## Configuration and environment

- `RIPGREP_CONFIG_PATH`: path to a config file with one argument per line
  (blank/`#` lines ignored). Command-line flags override config flags.
  `--no-config` disables config loading. `--help`, `-h`, `--version`, `-V`,
  and `--pcre2-version` short-circuit before config loading when present on
  the command line, matching rg (other action flags such as `--generate`,
  `--type-list` and `--files` still load the config like rg does).
- `LC_ALL`/locale does not change output (tests run under `LC_ALL=C`).
- Exit status: `0` match found (or action succeeded), `1` no match found,
  `2` error (invalid pattern, invalid flag, unreadable config, etc.).

## Generated documentation and shell completions

`--generate=KIND` accepts the same five kinds as ripgrep 14.1.0:

| KIND | Output |
|------|--------|
| `man` | roff man page (`rg.1`) |
| `complete-bash` | bash completion script |
| `complete-zsh` | zsh completion script |
| `complete-fish` | fish completion script |
| `complete-powershell` | PowerShell completion script |

All generated text, plus `--help`, is produced from
`doc/rg-flag-matrix.md` by `scripts/gen_cli_docs.py` into
`src/cli/generated_docs.idk`. Run `python3 scripts/gen_cli_docs.py` after
editing the matrix; `python3 scripts/gen_cli_docs.py --check` (and
`tests/integration/test_release.py`) verifies the checked-in source is in
sync and that every matrix flag appears in each format.

Manual install: `dist/rg.1` goes to a `man1` directory; completion files are
`dist/completions/rg.bash`, `rg.zsh`, `rg.fish`, `rg.ps1`.

## Intentional differences and known gaps

For supported scope, observable search behavior (exit code, stdout bytes,
stderr diagnostics) is intended to match `rg` 14.1.0, and the manifest
differential suite enforces that with a small set of explicitly normalized
fields (see `doc/verification-status.md`). Remaining differences:

- **Version/help text**: `--version` prints
  `ideka-rg 1.0.0 (ripgrep 14.1.0 compatible)` rather than ripgrep's build
  banner. `--help`, the generated man page and generated completions are
  owned by this project and are derived from our flag matrix; they are not
  byte-identical to ripgrep's generated files. `--pcre2-version` matches rg's
  output byte-for-byte.
- **`--debug` / `--trace`**: flags are accepted and validated, but emit no
  diagnostic log lines.
- **`--engine=auto` / `--auto-hybrid-regex`**: accepted and validated, and
  work with default-engine-compatible patterns, but there is no automatic
  PCRE2 fallback for PCRE2-only patterns.
- **OSC 8 hyperlinks**: `--hyperlink-format` validates aliases/grammar like
  rg, but hyperlink escape sequences are not rendered in output.
- **Unknown-flag hints**: near-miss clap "similar flags are available" hint
  blocks are not emitted (exit code and primary diagnostic match).
- **Parallel JSON ordering**: `--json` is executed single-threaded for
  deterministic event order, whereas rg may interleave files in parallel.
- **Compression/binary corner cases** documented in
  `doc/compression-support.md`: binary combined with `-v`/context in
  streaming search and early-stop `--pre` failure prefixes.
- **Performance**: regex-heavy matching uses a Pike VM and is slower than
  ripgrep's Rust automata on some workloads (ratios documented in
  `doc/performance.md`; `scripts/bench.sh --gate` enforces the limits).
- **Platforms**: Linux x86-64 only. Windows and macOS are out of scope.

## Testing and release validation

```sh
bash scripts/test.sh                                   # full unit/integration/differential
python3 scripts/differential.py --binary dist/rg --suite all
bash scripts/release.sh --verify                       # build + all of the above + bench gate
```

The differential harness compares exit code, stdout bytes and stderr bytes
against `/usr/bin/rg` 14.1.0 using the declarative manifest in
`tests/differential/manifest.jsonl` (940 cases: core 885, compressed 40,
slow 8, perf 7). Coverage, normalizations and the full gap list are in
`doc/verification-status.md`.
