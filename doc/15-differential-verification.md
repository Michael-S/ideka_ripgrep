# Step 15 — Differential Verification and Regression Suite

## Purpose

Create the systematic oracle harness that proves behavior matches `rg` 14.1.0
and protects against regressions.

## Starting state

- Functional implementation through steps 03–14 largely complete.
- System `/usr/bin/rg` 14.1.0 exists.

## Required reading

- `doc/rg-flag-matrix.md` and all fixture directories under `tests/corpus/`
- Existing scripts (`scripts/test.sh`)

## Scope

- Harness that runs both `/usr/bin/rg` and the IDEKA `rg` binary on identical
  inputs, args, cwd, env, and stdin; compares:
  - exit code
  - stdout bytes (with normalization only where inherently variable, e.g.
    JSON elapsed time, help/version text, timing stats)
  - stderr presence/content (may normalize paths/program name)
- Matrix coverage over flags and flag combinations, fixture trees, pattern
  corpus, encodings, compression, binary files, symlinks, ignore rules,
  config files, stdin.
- Test isolation: temp dirs, controlled HOME/config, no dependence on real
  repo contents unless explicitly copied.
- Regression corpus: every bug fix becomes a case.
- CI-friendly single command and report of failures with diffs.
- Manual TTY tests documented where pty needed (color auto, headings).

## Tasks

1. Implement `scripts/differential.py` (or shell if preferred; Python available)
   that:
   - enumerates test cases from a declarative manifest
   - creates/clones fixture trees per run safely
   - builds the IDEKA binary if requested
   - runs both commands with timeouts
   - compares normalized outputs; prints unified diffs
   - summarizes pass/fail counts
2. Build manifest covering every feature flag and known interaction; aim for
   at least several hundred cases including edge cases.
3. Add config/env test cases (`RIPGREP_CONFIG_PATH`), stdin cases, no-arg
   default current directory, path display relative/absolute.
4. Wire into `scripts/test.sh`; separate slow/compressed/perf suites.
5. Run and triage all failures into implementation fixes or documented
   intentional deviations (there should be none for supported scope).
6. Record coverage and gaps in `doc/verification-status.md`.

## Acceptance criteria

- Harness exits non-zero on any diff and reports counts.
- All cases pass except explicitly normalized fields.
- A new test case can be added by editing the manifest only.
- Full suite documented as the project's definition of parity.

## Pitfalls

- Color output is affected by TTY; use `--color=always` in pipe comparisons.
- Locale/environment can change error strings or sorting; fix `LC_ALL=C`.
- JSON elapsed/time and stats naturally vary; normalize structurally, not by
  regex that could hide real changes.
- File path ordering in parallel runs can differ; use single-thread/sorted
  modes for strict byte comparisons, add separate set-comparison tests for
  parallel mode.

## Completion record

- Manifest size and categories:
- Pass/fail summary:
- Normalizations applied and rationale:
- Known failures/gaps:
