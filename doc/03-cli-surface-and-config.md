# Step 03 — CLI Surface, Config, Help, and Exit Codes

## Purpose

Implement ripgrep-compatible command-line parsing and configuration semantics so
all later features have a stable interface.

## Starting state

- Step 02 complete: build/test scripts and skeleton binary exist.

## Required reading

- ripgrep CLI reference (`rg --help`, `man rg`) on this machine
- Local IDEKA `src/stdlib/argparse.idk` and examples using it
- `doc/toolchain-notes.md`

## Scope

Implement parsing and behavior for ripgrep's full public flag surface, even if
some feature handlers are stubbed. Parsing must be compatible in these areas:

- Short flags, combined short flags, `--flag=value`, `--flag value`, `--`
  terminator.
- Repeated/chunked arguments (e.g. multiple `-e`, `-f`, `-g`, `--type-add`).
- Negated forms (`--no-ignore`, `--no-heading`), overrides where later wins.
- Pattern sourcing: positional pattern, `-e/--regexp`, `-f/--file`, `-F/--fixed-strings`.
- Path arguments defaulting to `.`; stdin behavior when no path or `-` is used.
- Config file from `RIPGREP_CONFIG_PATH` applied before command line, with
  command-line precedence.
- `--help`, `--version`, `--type-list`, and error cases.
- Exit codes: 0 match found, 1 no match, 2 error (also flag/config errors).
- Color/output flags should be parsed even if rendering comes later.

## Tasks

1. Enumerate the flag surface from `rg --help` into a structured table in
   `doc/rg-flag-matrix.md` with columns: flag, argument shape, default,
   conflicts/precedence, owning future step. Include all flags, not just the
   common ones.
2. Define an internal typed `Options` struct covering all flags. Unknown or
   unsupported flags must produce a clear error and exit code 2 rather than
   being ignored.
3. Implement the parser and config-file loader.
4. Wire basic actions: version, help, type list, argument errors. Do not
   implement search yet beyond selecting the code path.
5. Add unit tests for tricky parsing permutations and precedence.

## Acceptance criteria

- Differential tests on parse-only behaviors: `--help` mentions required
  options (exact formatting may be adapted but include the flag names),
  `--version` returns success, bad flags return exit 2, config precedence
  behaves as expected.
- Tests cover short-flag clustering, `--`, repeated flags, and file-sourced
  patterns.
- `rg-flag-matrix.md` has an owner step for every documented flag.

## Pitfalls

- `rg` treats many flags as overridable with `--no-*`; last occurrence wins.
- Config file lines are shell-like arguments, not a different format; verify
  actual `rg` behavior for quoting/comments.
- `--help` output is generated per binary name/version; focus on presence and
  correctness of options, not byte-for-byte matching if exact output is
  deferred to step 10.

## Completion record

- Flag matrix path and count: `doc/rg-flag-matrix.md` — 104 documented option
  headers from `/usr/bin/rg --help`, each with argument shape, notes,
  precedence rules, and owning step; 149 total long-flag spellings including
  generic `--no-*` negations are handled by the parser.
- Parser tests run: `tests/unit/cli_parser_test.idk` (short clustering, `--`
  terminator, repeated `-e`, `-f` pattern loading, negations/last-wins,
  config-file precedence, `--no-config`, unknown flags including `--no-color`)
  and `tests/integration/test_cli.sh` (version/help/bad flag/missing pattern/
  config error behavior). `scripts/test.sh` passes.
- Implementation: `src/cli/cli.idk` defines the typed `Options` struct for the
  full flag surface plus `parse_cli`, config loading (one arg per line,
  `#` comments, CLI overrides config), pattern-file loading, help/version/
  error output, and exit-2 errors. `src/main.idk` wires `--help`, `--version`,
  `--pcre2-version`, `--type-list`, and `--generate`.
- Known unimplemented flags and their owning steps: all flags are accepted and
  stored in `Options`; actual behavior lands in owning steps (search in 09,
  files/type-list in 04, PCRE2 version output in 08, `--generate` output in
  16). `--type-list` and `--files` were wired in step 04 (see
  `doc/04-filesystem-traversal.md`); `--pcre2-version` still prints a
  placeholder and invoking a normal search exits 2 with "search pipeline is not
  implemented yet (step 09)". Step 04 also extended `Options` with ordered glob
  and type-operation lists, `paths_defaulted`, and last-wins `--sort`/`--sortr`/
  `--sort-files` state; see step 04's Implementation notes.
