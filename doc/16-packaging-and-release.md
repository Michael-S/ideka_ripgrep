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

- Release artifact path and checksum:
- Dynamic dependencies:
- Final test summary:
