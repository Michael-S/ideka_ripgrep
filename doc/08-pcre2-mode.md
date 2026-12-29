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

- FFI approach and library version:
- Differential pass count:
- Fallback status:
