# Step 05 — Ignore Rule Engine

## Purpose

Implement ripgrep-compatible ignore-file semantics.

## Starting state

- Step 04 complete: walker emits candidate entries and has filter hooks.

## Required reading

- `rg --help` ignore options
- gitignore specification and ripgrep behavior; use `/usr/bin/rg` as oracle
- IDEKA stdlib file/path/string utilities
- `doc/rg-flag-matrix.md` ignore flags

## Scope

- Files: `.gitignore`, `.ignore`, `.rgignore` (verify exact names/priority with
  oracle), global ignore via `--ignore-file`, parent-directory ignore files.
- Respect `.git` boundary semantics: only use `.gitignore` when inside a git
  repository unless `--no-require-git` is set; test actual rg default.
- Precedence: command-line overrides > `.rgignore`/`.ignore` > `.gitignore` >
  global; nested files override parent scopes; later patterns override earlier.
- Pattern syntax: comments, escaping, trailing spaces, `!` negation, anchored
  leading `/`, directory-only trailing `/`, `**`, `*`, `?`, character classes.
- Flags: `--ignore-file`, `--no-ignore`, `--no-ignore-vcs`, `--no-ignore-parent`,
  `--no-ignore-global`, `--no-ignore-dot`, `--no-require-git`,
  `--hidden` interaction, `--custom-ignore-filename`, and override flags
  (`-g` can force-include ignored files when negated? verify).
- Symlink behavior and whether ignored directories are pruned before traversal.
- Byte-oriented pattern matching for arbitrary filenames.

## Tasks

1. Build a rule parser with exact gitignore semantics, including tests for
   escaped `#`, `!`, `[a-z]`, `**/`, inner `**`, trailing spaces.
2. Build a matcher that tracks per-directory stacks and relative-path scoping.
3. Integrate with walker: prune ignored dirs, apply file rules, honor
   precedence and enable/disable flags.
4. Add fixture trees under `tests/corpus/ignore/` including nested repos,
   negation re-inclusion, anchored patterns, directory-only patterns, and
   parent ignore files.
5. Differentially compare `rg --files` output against `/usr/bin/rg` on fixtures.

## Acceptance criteria

- Every fixture matches rg's file list exactly.
- Flags in scope behave identically to rg on fixtures.
- Patterns with escapes/negation/anchors are covered by unit tests.

## Pitfalls

- Do not use simple shell-glob matching; gitignore has specific `**` and
  anchoring rules.
- Parent ignore files require walking up to repo root/ancestors; avoid
  unbounded climbs past filesystem root.
- Case sensitivity for ignore patterns is platform-specific; on Linux use
  case-sensitive unless flag says otherwise.
- A negated pattern can re-include a file inside an ignored directory only if
  the directory is not pruned; verify with rg and match its behavior.

## Completion record

- Rule parser tests: `tests/unit/ignore_parser_test.idk` passes (comments,
  empty lines, `!` negation, leading `/` anchoring, trailing `/` directory
  rules, trailing-space stripping and escaped trailing space, escaped `#`/`!`,
  character classes, `**` prefix/middle, `?`, last-match-wins within a file,
  and higher-precedence rule-set selection).
- Differential fixture result: `tests/integration/test_ignore.sh` — 36/36
  differential cases pass against `/usr/bin/rg` 14.1.0, covering the committed
  fixture tree under `tests/corpus/ignore/` and runtime temp trees for git
  repositories, non-repository dirs, parent ignore files, nested repositories,
  `--ignore-file` precedence, info/exclude, global ignore, and
  `--ignore-file-case-insensitive`. Full `scripts/test.sh` passes.
- Files: `src/walk/ignore.idk` (new parser/matcher/engine),
  `src/walk/walker.idk` (hook integration and per-directory ignore scopes),
  `tests/unit/ignore_parser_test.idk`,
  `tests/integration/test_ignore.sh`, `tests/corpus/ignore/`, `scripts/test.sh`.
- Known gaps: `--custom-ignore-filename` is not present in rg 14.1.0 and is not
  implemented. Global ignore reads `$XDG_CONFIG_HOME/git/ignore` or
  `$HOME/.config/git/ignore`; git's `core.excludesFile` config option is not
  parsed. `.git/info/exclude` is loaded for the nearest repository above the
  search root, but not for a nested repository entered during traversal.
  Symlinked ignore files are read through `stat` as regular files.
