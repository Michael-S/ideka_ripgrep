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

- Fixtures added:
- Differential test command and pass count:
- Unsupported traversal flags:
