# ideka-rg

A ripgrep-compatible recursive search tool written in the IDEKA language,
targeting Linux x86-64 and behavioral parity with ripgrep (`rg`) 14.1.0.

The project reimplements ripgrep's CLI, recursive walker, ignore engine,
regex and PCRE2 engines, encodings, compressed-file support, replacement and
JSON output, output formats, parallel search and three-stage differential
verification against `/usr/bin/rg` 14.1.0.

Status: the 16 implementation steps in `doc/` and the follow-up performance
plans `doc/17`–`doc/20` (phases implemented; see `doc/00-index.md`) are in
place. The full differential manifest suite (1,061 cases) passes against the
release binary.

See `doc/performance.md` for current performance comparisons.

## Credits

Credit first to the incredible people behind the original [ripgrep](https://github.com/BurntSushi/ripgrep).
Credit second to the incomparable kvthweatt and his [IDEKA Language](https://idekaspl.org/)
[src](https://github.com/IDEKALang/IDEKA).

I'm just trying to see what IDEKA can do.

## Requirements

- Linux x86-64 with glibc
- The pinned IDEKA v3.0.5 compiler checkout and `IDEKA_SRCDIR`:

  ```sh
  export IDEKA_SRCDIR=$HOME/Documents/projects/ideka_flux/ideka
  ```

- Python 3 (test harness and CLI documentation generator)
- Optional at runtime: `libpcre2-8.so.0` for `-P/--pcre2`; external
  decompressors (`gzip`, `bzip2`, `xz`, `lz4`, `brotli`, `zstd`) for `-z`.

The release binary itself has no runtime dependency on the IDEKA compiler,
`IDEKA_SRCDIR`, stdlib files or environment variables; it links only libc and
uses `dlopen` for optional PCRE2.

## Build and run

```sh
bash scripts/build.sh src/main.idk     # -> build/main/main
build/main/main --version
build/main/main pattern path...
```

`scripts/build.sh` accepts an optional source path (default `src/main.idk`)
and prints the resulting binary path.

## Test

```sh
bash scripts/test.sh
```

This runs all unit tests, integration tests (including `test_release.py`),
the per-feature differential suites, and the manifest differential core and
compressed suites.

Additional suites:

```sh
python3 scripts/differential.py --suite slow
python3 scripts/differential.py --suite perf
python3 scripts/differential.py --suite all          # 1061 cases
python3 scripts/differential.py --help                # filters, --binary, etc.
bash scripts/bench.sh --gate                          # performance gate
```

See `doc/verification-status.md` for manifest schema, normalizations and
coverage, and `doc/performance.md` for benchmark results.

## Release build

```sh
bash scripts/release.sh            # reproducible dist/rg + docs + checksum
bash scripts/release.sh --verify   # also run differential, test.sh, bench gate
```

`dist/` receives the standalone `rg` binary, generated man page (`rg.1`),
shell completions (`completions/rg.{bash,zsh,fish,ps1}`), `rg.sha256` and
`BUILD-INFO.txt` (version, source commit, compiler, dynamic dependencies).
The build compiles twice and requires byte-identical binaries.

Install locally with, for example:

```sh
install -Dm755 dist/rg /usr/local/bin/rg
install -Dm644 dist/rg.1 /usr/local/share/man/man1/rg.1
install -Dm644 dist/completions/rg.bash /usr/share/bash-completion/completions/rg
```

## Documentation

- `doc/00-index.md` — implementation plan, step list and progress
- `doc/usage.md` — user-facing feature/difference documentation
- `doc/rg-flag-matrix.md` — flag matrix (source for help, man page and
  completions via `scripts/gen_cli_docs.py`)
- `doc/verification-status.md` — differential verification coverage
- `doc/performance.md` — performance design, measurements and optimization
  phases (steps 14, 17–20)
- `doc/16-packaging-and-release.md` — step 16 completion record
- `doc/17-performance-improvements.md` — follow-up performance plan (phases
  1–6 implemented)
- `doc/18-stack-allocation-improvements.md` — stack/allocation plan (phases
  1–5 implemented)
- `doc/19-invert-streaming-and-output-buffering.md` — invert streaming and
  output buffering plan (all phases implemented)
- `doc/20-context-path-optimization.md` — sparse context path optimization
  (all phases implemented)
- `doc/21-multi-literal-scan-optimization.md` — multi-literal fixed-pattern
  scan optimization (phases A–C implemented)
- `doc/22-candidate-regex-path-optimization.md` — candidate-regex line
  verification optimization (phases A–C implemented)
- `doc/23-context-direct-emission-optimization.md` — direct context window
  emission optimization (planned)

## Repository layout

- `src/cli/` — option parser, config loading, help/version/generate output
- `src/walk/` — directory walker, globs, ignore engine, file types
- `src/pattern/` — default regex engine and PCRE2 binding
- `src/io/` — buffered line reader and binary detection
- `src/codec/` — encodings/transcoding and compression/preprocessors
- `src/search/` — search pipeline, replacement, JSON, parallel workers
- `src/output/` — writers, colors, TTY behavior
- `tests/` — unit, integration and differential suites and fixtures
- `scripts/` — build, test, release, benchmark and doc generators
- `doc/` — step plans, design notes and verification records
