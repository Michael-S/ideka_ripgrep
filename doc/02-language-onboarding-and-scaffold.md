# Step 02 — IDEKA Language Onboarding and Project Scaffold

## Purpose

Establish a reliable edit/compile/test loop for this repository and create the
project skeleton. Later steps assume these conventions.

## Starting state

- Step 01 complete: a working 3.0.x `idkc` exists and hello-world compiles.
- Working repo has `LICENSE` and `doc/` only.

## Required reading

- `<IDEKA checkout>/docs/Specs/language_specification.md`
- `<IDEKA checkout>/docs/learn_IDEKA_intro.md`
- `<IDEKA checkout>/docs/learn_IDEKA_adept.md`
- `<IDEKA checkout>/docs/keyword_reference.md`
- `<IDEKA checkout>/docs/operator_reference.md`
- `<IDEKA checkout>/docs/StandardLibrary/` (available standard library docs)
- Examples relevant to CLI and files: `<IDEKA checkout>/examples/args.idk`,
  `read_file.idk`, `filestats.idk`, `thread.idk`
- Stdlib sources to inspect for real signatures:
  `src/stdlib/io.idk`, `filesystem.idk`, `regex.idk`, `argparse.idk`,
  `collections.idk`, `encodings.idk`, `gzip/`, `streams.idk`

## Tasks

1. Study the language enough to write CLI programs:
   - entry point `def main(int argc, byte** argv) -> int`
   - imports (`#import`), modules/namespaces, and how stdlib is resolved
   - fixed arrays, pointers, strings, structs, enums, casts, effects
   - manual memory (`malloc/free` or stdlib allocation) and bounds rules
   - compiler invocation and output layout

2. Establish repository layout:

   ```text
   src/             IDEKA implementation sources
   src/cli/         argument parsing, config
   src/walk/        filesystem traversal and ignore engine
   src/pattern/     regex engines and literal search
   src/search/      matching and scheduling
   src/output/      formatting, colors, JSON
   src/codec/       encodings, compression
   tests/unit/      unit tests
   tests/integration/
   tests/corpus/    small fixture trees
   scripts/         build, test, differential harnesses
   build/           compiled outputs (gitignored)
   doc/             this plan and notes
   ```

3. Create a minimal `src/main.idk` that parses `argc/argv`, prints a version
   banner, and returns 0. Create `scripts/build.sh` and `scripts/test.sh` that:
   - set `IDEKA_SRCDIR`
   - invoke the step-01 compiler
   - place outputs under `build/`
   - fail loudly on compile errors

4. Add a tracked smoke test program and script. Verify the loop:
   compile, run, assert output and exit code. Capture exact commands in
   `doc/toolchain-notes.md`.

5. Confirm constraints that affect design:
   - whether dynamic allocation is usable for large buffers
   - availability of threads and atomics in stdlib
   - whether libc FFI (`extern`) is available (needed for PCRE2 and maybe
     zlib/zstd/etc.)
   - how binary data and NUL-containing buffers are represented

## Deliverables

- Repo directory skeleton with placeholder files only where needed.
- `src/main.idk` compiling and running.
- `scripts/build.sh`, `scripts/test.sh`.
- A short `doc/language-notes.md` recording syntax/API findings and any
  gotchas discovered (do not copy the whole spec).

## Acceptance criteria

- `scripts/build.sh` produces a runnable binary with non-zero exit on failure.
- `scripts/test.sh` runs at least one passing smoke test.
- Notes document the exact command to add a new source file/test.

## Pitfalls

- Do not assume Python-like or C-like semantics without checking the spec,
  especially string handling, arrays, integer widths, and imports.
- IDEKA has no exceptions; every file/OS operation must be checked.
- Avoid relying on stale documentation under `docs/` that references old
  versions or flags; confirm behavior with small compiled probes.

## Completion record

- Build command: `scripts/build.sh [source.idk]` (defaults to `src/main.idk`;
  exports `IDEKA_SRCDIR`, runs the v3.0.5 `idkc`, prints the output binary path)
- Test command: `scripts/test.sh` (runs unit smoke test then integration test)
- Key language/API constraints found: see `doc/language-notes.md`; verified
  `fmalloc`/`ffree`, libc `extern` FFI, function pointers via `@name`,
  `THREAD_POOL` concurrency, `byte` buffers with explicit lengths, and the
  compiler's silent `Codegen incomplete` failure mode
- Files created: `src/main.idk`, `scripts/build.sh`, `scripts/test.sh`,
  `tests/unit/smoke_test.idk`, `tests/integration/test_main.sh`,
  `doc/language-notes.md`, and placeholder `.gitkeep` files in the planned
  `src/*` and `tests/corpus` directories
