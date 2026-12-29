# Step 08 — PCRE2 Mode (`-P/--pcre2`)

## Purpose

Support ripgrep's optional PCRE2 regex engine for patterns outside the default
regex crate syntax (backreferences, look-around, etc.).

## Starting state

- Steps 02 and 07 complete.

## Decision point

Preferred approach: link against the system PCRE2 library via IDEKA `extern`
FFI (`libpcre2-8`) for full compatibility. Check whether `libpcre2-8` and headers
exist on this machine; if not, install via package manager or build a minimal
binding only if permitted. If FFI proves impossible, document a fallback plan
and implement a restricted interpreter, but do not silently skip the feature.

## Required reading

- `rg --help` PCRE2 flags: `-P/--pcre2`, `--no-pcre2`, `--pcre2-unicode`,
  `--multiline` interaction, `--crlf` interaction.
- IDEKA `extern` FFI examples in stdlib (e.g. filesystem.idk, libc bindings).
- System headers: `/usr/include/pcre2.h`.

## Tasks

1. Probe PCRE2 availability:
   ```bash
   ldconfig -p | grep pcre2
   ls /usr/include/pcre2.h
   ```
2. Implement FFI declarations for compile, match data create/free, match,
   error message, pattern info, JIT if desired.
3. Map options: case-insensitive, multiline, dotall, UTF/UCP modes, line
   terminator handling, match limits/timeout if rg exposes.
4. Implement capture extraction and match iteration matching rg's PCRE2
   semantics (including `\K` if PCRE2 returns start reset, lookarounds, etc.).
5. Error reporting must mirror PCRE2 compile errors and exit 2.
6. Add tests using patterns impossible in default engine: backreference,
   lookahead/lookbehind, atomic groups, named groups for replacement/JSON.
7. Fallback behavior when binary lacks PCRE2: `-P` exits 2 with clear message,
   same as rg compiled without PCRE2.

## Acceptance criteria

- Differential tests against `rg -P` pass for a corpus covering backrefs,
  lookarounds, named captures, Unicode, multiline.
- Default (non-`-P`) path never invokes PCRE2.
- Clear error if library unavailable at runtime/build.

## Pitfalls

- Match data must be freed; avoid leaks in the hot path.
- PCRE2 uses different newline/anchoring defaults; map flags explicitly.
- `\K` and empty matches change reported spans; verify with oracle.

## Completion record

- FFI approach and library version: runtime `dlopen("libpcre2-8.so.0")` +
  `dlsym` bindings in `src/pattern/pcre.idk` (headers are not installed on
  this machine, only the shared object). System library found at
  `/lib/x86_64-linux-gnu/libpcre2-8.so.0.11.2`; `--pcre2-version` reports
  `PCRE2 10.42 is available (JIT is available)` and matches `rg
  --pcre2-version` byte-for-byte. JIT is enabled when available
  (`pcre2_jit_compile_8`), matching rg's 64-bit behavior (also required for
  byte-wise empty-match spans with `PCRE2_MATCH_INVALID_UTF`).
- Pattern preparation mirrors grep-pcre2: each pattern wrapped in `(?:...)`,
  multiple patterns joined with `|`, fixed strings escaped first, smart case
  scans the wrapped patterns with backslash-escape skipping and Unicode
  uppercase detection, `-x` wraps `(?m:^)(?:...)(?m:$)` (and takes precedence
  over `-w`), `-w` wraps `(?<!\w)(?:...)(?!\w)`, `PCRE2_MULTILINE` always on,
  Unicode sets `PCRE2_UTF|PCRE2_UCP|PCRE2_MATCH_INVALID_UTF`, `--crlf` uses
  compile-context `PCRE2_NEWLINE_ANYCRLF`, `--multiline-dotall` applies with
  `-U`. Compile errors format as `PCRE2: error compiling pattern at offset N:
  <PCRE2 message>` with the same offsets as rg (including `-w`/`-x`/multi
  `-e` wrappers) and exit 2.
- API in `src/pattern/pcre.idk`: `pcre_options_init`, `pcre_compile`,
  `pcre_compile_many`, `pcre_free`, `pcre_find_at`, `pcre_find`,
  `pcre_is_match`, `pcre_match_group`, `pcre_iter_init`/`pcre_iter_next`,
  `pcre_group_index` (named captures), `pcre_available`, `pcre_version`,
  `pcre_jit_available`, `pcre_print_version`.
- Differential pass count: `tests/integration/pcre_diff.py` passes
  4398/4398 checks against `/usr/bin/rg -P` 14.1.0 (backreferences,
  look-around, atomic groups, possessive quantifiers, named captures,
  Unicode properties, `\K`, CRLF, multiline/dotall, smart case, `-w`, `-x`,
  `-F`, `--no-unicode`, multiple patterns, invalid patterns). CLI diagnostics
  compare exact stderr against rg for 17 invalid-pattern invocations; 42
  integration checks total. `tests/unit/pcre_test.idk` passes and
  `scripts/test.sh` passes end-to-end.
- Default path isolation: the default regex engine never loads PCRE2 (verified
  with a bogus `IDEKA_RG_PCRE2_LIB=/nonexistent` while running non-`-P`
  searches and a lookbehind pattern rejected by the default engine).
- Fallback status: if `libpcre2-8.so.0`/`libpcre2-8.so` cannot be loaded,
  `-P`/`--pcre2` (and `--pcre2-version`) exits 2 with
  `rg: PCRE2: could not load libpcre2-8.so.0 (PCRE2 support is unavailable)`.
  `IDEKA_RG_PCRE2_LIB` optionally overrides the library path (used by tests).
- Known gaps: `--auto-hybrid-regex` and `--engine=auto` fallback to PCRE2 are
  not wired into `src/main.idk` yet (the PCRE2 engine API is ready for it;
  step 15 wired `--engine=pcre2` and value validation); JIT max stack size
  is left at PCRE2's default rather than rg's 10 MiB. Search execution is now
  provided by step 09 (`src/search/search.idk`), so `-P` patterns run through
  the full search pipeline.
- Files changed: `src/pattern/pcre.idk`, `src/main.idk`, `src/cli/cli.idk`,
  `tests/unit/pcre_test.idk`, `tests/unit/pcre_driver.idk`,
  `tests/integration/pcre_diff.py`, `tests/integration/test_pcre.sh`,
  `scripts/test.sh`, `doc/08-pcre2-mode.md`, `doc/00-index.md`.
