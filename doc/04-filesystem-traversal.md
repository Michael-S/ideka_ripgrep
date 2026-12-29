# Step 04 — Filesystem Traversal and Path Filters

## Purpose

Implement a ripgrep-compatible recursive file walker.

## Starting state

- Steps 01–03 complete; options struct and CLI exist.

## Required reading

- `rg --help` sections on traversal and filtering
- IDEKA stdlib `filesystem.idk` (DirIter, stat/readdir), `linux.idk`, `path`
  utilities, `sorting.idk`
- `doc/rg-flag-matrix.md` flags owned by this step

## Scope

- Directory recursion with stable, documented ordering (ripgrep parallels and
  sorts output per file; exact inter-file order may depend on threading; a
  deterministic single-threaded mode must exist for tests).
- `.` default root; multiple roots; explicit files; stdin.
- Hidden files: skip by default, include with `--hidden`.
- Symlinks: `-L/--follow`, loop detection; skip symlinks by default.
- Depth limits: `--max-depth`, `--max-filesize` (size may use stat).
- Entry filters: `-t/--type`, `-T/--type-not`, `--type-add`, `--type-clear`,
  `--type-list`, `-g/--glob`, `--iglob`, `--glob-case-insensitive`.
- Path filtering relative to search roots, leading `/` and trailing `/` glob
  semantics, `!` negation.
- `--no-messages` and error reporting for unreadable directories/files.
- `--sort` and `--sortr` with `none`, `path`, `modified`, `accessed`, `created`
  where supported by Linux stat.
- Avoid following into special files; handle non-UTF8 paths safely.

## Tasks

1. Define a traversal entry model (path bytes, file type, metadata, depth).
2. Implement directory iteration using stdlib APIs; verify stat fields needed
   for mtime/ctime/size and symlink detection.
3. Implement filter pipeline in the same precedence order as ripgrep:
   hidden, ignore (step 05 hook), glob/type, depth/size, then emit.
4. Implement sorting modes, noting interaction with single/multi-threaded mode.
5. Build fixture trees in `tests/corpus/walk/` covering nested dirs, hidden
   files, symlinks/cycles, unreadable entries where testable, type/glob edge
   cases, max depth, and weird names (spaces, unicode, newline where safe).
6. Differential-test listing behavior. Use `rg --files` as oracle; implement
   that flag early as a walker-only output mode.

## Acceptance criteria

- `rg --files` behavior matches for: hidden, `-L`, `--max-depth`, `--max-filesize`,
  `-t`, `-T`, `--type-add`, `-g`, `--iglob`, `--sort path`, negation globs.
- No infinite loops on symlink cycles.
- Non-UTF8 and space-containing paths are handled without truncation or crash.

## Pitfalls

- Glob semantics in ripgrep are not shell globs exactly; verify against oracle.
- Sorting interacts with parallelism; keep a deterministic single-thread path.
- `readdir` entry types can be unreliable on some filesystems; stat when needed.
- Skip `.` and `..` explicitly.

## Completion record

- Fixtures added: `tests/corpus/walk/` — nested directories (`sub/deep`,
  `a`), hidden file/dir (`.hidden.txt`, `.hidden.md`, `.hiddendir/` with a
  hidden child), symlinks (`link_file`, `link_dir`, `broken`, `sub/loop`
  cycle), spaces and Unicode (`with space.txt`, `café.txt`), and sizes for
  `--max-filesize` (`a.txt` 1 byte, `b.md` 2, `big.bin` 3). The differential
  script also builds temporary trees for distinct mtime/atime/btime values,
  newline and non-UTF8 names, special files (FIFO), empty directories and
  unreadable directories.
- Differential test command and pass count:
  `bash tests/integration/test_walk.sh` → **102 passed, 0 failed**
  (oracle `/usr/bin/rg` 14.1.0, overriding with `RG_ORACLE` if needed).
  `bash scripts/test.sh` runs this plus `tests/unit/walk_test.idk` and all
  earlier tests; full suite passes.
- Unsupported traversal flags: none of the flags assigned to step 04 are
  stubbed. Notes and limits:
  - Ignore files (`.gitignore`, `.ignore`, `--ignore-file`, global ignore, `-u`
    ignore effects) are **not** implemented here; `w_ignore_entry()` in
    `src/walk/walker.idk` is a documented no-op hook returning `false`. Step 05
    replaces it. Differential tests pass `--no-ignore` to keep the oracle on
    the same path, and the fixture contains no ignore files.
  - `--sort created` reads `statx` birth time; if the filesystem reports no
    birth time (mask bit `STATX_BTIME` absent) it sorts with timestamp 0 rather
    than failing the way ripgrep may.
  - Default unsorted traversal uses deterministic `readdir` order; ripgrep's
    order is thread-dependent, so unsorted comparisons sort stdout as a set.
  - `--one-file-system` compares `st_dev` against the root's device; it was
    verified only within one filesystem (no cross-mount fixture).
  - Type specs and globs are matched as bytes with ASCII case folding for
    `--iglob` / `--glob-case-insensitive`; Unicode case folding is not
    implemented.
  - `--type-add` treats the text after `name:` as one glob, matching rg
    (commas are literal, colons in the glob portion are rejected);
    repeated `--type-add` flags accumulate globs.
  - `--glob-case-insensitive` applies to `-g` globs; type globs are
    case-sensitive as in rg.
  - Non-UTF8 and newline-containing names are emitted as raw bytes; use `-0`
    when consumers need unambiguous framing.

### Implementation notes

- Files added: `src/walk/glob.idk` (glob matcher and entry matching),
  `src/walk/types.idk` (type registry, ordering of `--type-clear`/`--type-add`,
  matching, validation, `--type-list` printing), `src/walk/types_table.idk`
  (generated from `/usr/bin/rg --type-list`: 203 built-in types, glob lists
  pipe-separated internally), `src/walk/walker.idk` (walker, filters, sorting,
  output, error formatting, `run_files`/`run_type_list`).
- `src/cli/cli.idk` extensions: `glob_order`/`glob_order_ci` preserve the
  interleaved order of `-g` and `--iglob` (last matching rule wins),
  `type_ops`/`type_op_kind` preserve the order of `--type-add` and
  `--type-clear`, `paths_defaulted` records the implicit `.` root so default
  `--files` output omits `./` while explicit `.` keeps it, and
  `--sort`/`--sortr`/`--sort-files` clear each other so the last one wins.
  `c_dupe()` heap-copies default strings stored in `Options` (see
  `doc/language-notes.md`, literal-lifetime pitfall).
- `src/main.idk` routes `--type-list` through `run_type_list()` and `--files`
  through `run_files()`; ripgrep 14.1.0 gives `--type-list` precedence when
  combined with `--files`, and the wiring matches that.
- Traversal order: hidden check → ignore hook → glob/type filters → depth/size
  checks → emit. `-g`/`--iglob` whitelists override hidden, types, and each
  other by last match; a `-t` include match also allows a hidden file but does
  not open hidden directories; `-T` only excludes. Explicit file roots bypass
  hidden/type/glob/size filters, matching rg.
- Sorting: `--sort path` sorts entries per directory (depth-first sorted DFS,
  reverse for `--sortr path`); `modified`/`accessed`/`created` collect emitted files
  across all roots and sort globally by `(sec, nsec)` with insertion order as
  tie-break (reverse for `--sortr`).
- Loop detection tracks `(st_dev, st_ino)` ancestors for followed symlinks
  only, matching rg's messages (`File system loop found: PATH points to an
  ancestor ANC`); real directories that alias an ancestor via a symlink loop
  are still descended, as rg does.
- Error text matches rg: root/open errors use `path: <strerror> (os error N)`,
  traversal entry errors use `path: IO error for operation on path: <strerror>
  (os error N)`, and `--no-messages` suppresses both while preserving exit 2.
- Deviation from a literal reading: the glob matcher treats `*` as not
  crossing `/` and `**/` as matching zero or more path components, verified
  against the oracle; `-g` patterns are matched against the printed path with
  leading `./` or `/` removed (or basename when the pattern has no slash).
