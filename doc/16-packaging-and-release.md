# Step 16 — Packaging, Documentation, and Release

## Purpose

Ship the IDEKA ripgrep implementation as a usable drop-in binary with docs and
shell integration.

## Starting state

- Steps 01–15 complete; full differential suite passes.

## Required reading

- `doc/verification-status.md`, `doc/rg-flag-matrix.md`
- ripgrep's man page/shell completions from installed package as format
  reference
- IDEKA toolchain notes from step 01

## Tasks

1. Produce a reproducible release build script `scripts/release.sh` that
   compiles the IDEKA source with the pinned toolchain and emits a standalone
   binary (statically or with documented dynamic deps such as PCRE2/zlib).
   Record library dependencies.
2. Verify the release binary from a clean directory with no IDEKA env vars if
   possible; if runtime depends on IDEKA stdlib files, bundle or statically
   link as supported, or document requirement clearly.
3. Generate/adapt CLI documentation:
   - `--help` and `--version` output consistent with our binary name
   - `doc/usage.md` describing supported features and any intentional
     differences (should be none in planned scope)
4. Provide shell completions for bash/zsh/fish if feasible, derived from the
   flag matrix; ensure `--generate` equivalents if rg has them (check flags
   like `--generate` for man/completions).
5. Create release artifact under `dist/` with checksum and build metadata.
6. Final end-to-end validation: run differential suite against the release
   binary, smoke tests, and benchmark summary.
7. Update repo readme with build/run/test instructions.

## Acceptance criteria

- Release script succeeds from clean checkout plus toolchain.
- Release binary passes the full differential suite.
- Docs accurately state dependencies and features.
- Version output identifies implementation version and compatibility target.

## Pitfalls

- Do not rely on absolute paths to the IDEKA checkout at runtime.
- Dynamic libraries may not exist on target machines; document or bundle.
- Keep generated shell completions in sync with the flag matrix.

## Completion record

- Status: implemented.
- Release artifact path and checksum:
  - `dist/rg` (staged by `bash scripts/release.sh`; `dist/` is generated and
    git-ignored). Latest build: 791,360 bytes, SHA-256
    `7a5d166cb302c595eef47ad452894107b87d895d7cabc7374c7227d9cb7f85d1`
    (recorded with `dist/rg.sha256` and `dist/BUILD-INFO.txt`).
  - Companion artifacts: `dist/rg.1`, `dist/completions/rg.{bash,zsh,fish,ps1}`,
    `dist/rg.sha256`, `dist/BUILD-INFO.txt` (version 1.0.0, source commit,
    compiler banner/root, build date honoring `SOURCE_DATE_EPOCH`, size, ldd
    output, runtime notes, artifact list).
- Dynamic dependencies:
  - Startup: only the glibc dynamic loader and `libc.so.6`
    (`ldd dist/rg`: `linux-vdso.so.1`, `libc.so.6`, `/lib64/ld-linux-x86-64.so.2`).
  - Optional at runtime: `libpcre2-8.so.0` (PCRE2 10.x, JIT) loaded lazily via
    `dlopen`/`dlsym` for `-P/--pcre2` and `--engine=pcre2`; missing library
    disables PCRE2 mode only. External decompressors (`gzip`, `bzip2`, `xz`,
    `lz4`, `brotli`, `zstd`, `uncompress`) are optional helpers for
    `-z/--search-zip`.
  - No runtime dependency on the IDEKA compiler, `IDEKA_SRCDIR`, stdlib files
    or environment variables. Verified with `env -i dist/rg` from a clean temp
    directory (search output, `--version` and `--generate=man` all checked by
    `scripts/release.sh`).
- Reproducibility: `scripts/release.sh` compiles `src/main.idk` twice after
  removing `build/main` and requires the two binaries to be byte-identical
  (both passes hash to the checksum above), verifies the pinned IDEKA v3.0.5
  compiler banner, and checks generated docs are in sync with
  `doc/rg-flag-matrix.md` (`scripts/gen_cli_docs.py --check`).
- Documentation and generated output:
  - `scripts/gen_cli_docs.py` parses `doc/rg-flag-matrix.md` and generates
    `src/cli/generated_docs.idk` (committed) containing help text, man page,
    and bash/zsh/fish/PowerShell completion scripts for all matrix flags.
  - `--help` now prints the generated banner/USAGE/OPTIONS with descriptions;
    `--version` prints `ideka-rg 1.0.0 (ripgrep 14.1.0 compatible)`.
  - `--generate=man|complete-bash|complete-zsh|complete-fish|complete-powershell`
    implemented (plus space form `--generate man`, extra path ignored like rg,
    invalid/empty choice errors byte-identical to clap, missing-value error
    byte-identical). `--files`/`--type-list`/`--generate` conflict group now
    uses rg's last-occurrence-wins semantics; fixed precedence remains
    version > help > pcre2-version > that group.
  - New `doc/usage.md` (features, dependencies, install, generated docs,
    intentional differences/known gaps) and `README.md` (requirements,
    build/run/test/release instructions, layout, docs links).
  - Added `tests/integration/test_release.py` (runs `scripts/release.sh`,
    verifies checksum/metadata/smoke outputs, checks every matrix flag in help
    and each generated format, validates bash/zsh/fish syntax when available
    and `groff -man`, checks exact `--generate` diagnostics/precedence) and
    wired it into `scripts/test.sh`.
- Manifest/differential updates: `tests/differential/manifest.jsonl` grew from
  922 to 940 cases (14 `generate` cases + 4 `walk` conflict-group cases); added
  `generated_doc` normalizer (project-owned generated text) and documented it
  in `doc/verification-status.md`. Also added `--sort path` to the pre-existing
  `json_3` multi-file JSON case, which could flake because rg emits parallel
  file events in nondeterministic order.
- Final test summary:
  - `bash scripts/release.sh` exits 0: reproducible build hash
    `7a5d166c...` for both passes, clean-env smoke tests pass, dist staged.
  - `python3 scripts/differential.py --binary dist/rg --suite all`:
    940/940 passed (core 885, compressed 40, slow 8, perf 7).
  - `bash scripts/test.sh`: all unit tests, all per-feature differential
    suites and `test_release.py` pass; manifest core 885/885 and compressed
    40/40.
  - `bash scripts/release.sh --verify` runs the release build, differential
    suite against `dist/rg`, `scripts/test.sh`, and
    `RG_BIN=dist/rg bash scripts/bench.sh --gate` (benchmark gate passed in
    the final run; `regex_big` is the noisy workload near the 8x gate — one
    earlier run measured 9.72x, reruns passed at 7.20x and 7.73x, consistent
    with the documented regex-VM ratio gap in `doc/performance.md`).
- Known gaps / intentional differences: generated help/man/completions are
  project-owned text derived from our flag matrix (not byte-identical to
  ripgrep's generated files; normalized in the manifest and content-checked
  by `test_release.py`); earlier documented gaps (`--debug`/`--trace`
  diagnostics, `--engine=auto`/`--auto-hybrid-regex` PCRE2 fallback, OSC 8
  hyperlink rendering, clap near-miss hints, binary streaming and `--pre`
  early-stop corner cases, single-threaded special modes, regex performance
  ratios) unchanged.
- Files changed: `scripts/gen_cli_docs.py` (new),
  `scripts/release.sh` (new), `src/cli/generated_docs.idk` (new, generated),
  `src/cli/cli.idk`, `src/main.idk`,
  `tests/integration/test_release.py` (new),
  `tests/differential/manifest.jsonl`, `scripts/differential.py`,
  `scripts/test.sh`, `doc/usage.md` (new), `README.md` (new),
  `doc/verification-status.md`, `doc/00-index.md`, `doc/16-packaging-and-release.md`,
  `.gitignore`.
