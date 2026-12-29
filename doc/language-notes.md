# IDEKA Language and Toolchain Notes

Findings verified against the local IDEKA v3.0.5 tree
(`/home/mswierczek/Documents/projects/ideka_flux/ideka`) and small compiled
probes on 2026-12-29.

## Build and run loop

- Required env: `export IDEKA_SRCDIR=/home/mswierczek/Documents/projects/ideka_flux/ideka`
- Build: `scripts/build.sh [source.idk]` (defaults to `src/main.idk`).
  It prints the output binary path as the last line.
- The compiler writes `build/<source-basename>/<source-basename>` plus `.s`
  and `.o` in the current working directory.
- Test: `scripts/test.sh` compiles and runs `tests/unit/smoke_test.idk` and
  `tests/integration/test_main.sh`.

## Core syntax conventions

- Entry point: `def main(int argc, byte** argv) -> int { ... };`
  `argc <= 1` means no user arguments; user tokens start at `argv[1]`.
- Imports: `#import <standard.idk>;` for stdlib, quoted paths for local files;
  multiple imports can be comma-separated: `#import <standard.idk>, <concurrency.idk>;`
  Stdlib subdirectory imports use backslashes as shown by stdlib examples
  (e.g. `<runtime\threading.idk>`).
- Namespaces: `using standard::io::console;` exposes `print`/`println`.
- Semicolons terminate declarations/statements; blocks end with `};`.
- `if (cond) { ... };`, `else { ... };`, `for (init; cond; incr) { ... };`,
  `while (cond) { ... };` all use the trailing `;` after `}`.
- Return can be written `return value;` or `-> value;` (both appear in
  examples); the smoke tests use `return`.
- String literals are NUL-terminated byte buffers when passed to `println`.
  Byte buffers with arbitrary NULs must carry explicit lengths.
- Comments: `//` line comments.

## Verified capabilities (probed by compiling and running)

A single probe program verified the following on Linux x86-64:

- Heap allocation: `byte* p = (byte*)fmalloc((u64)16); ... ffree(p);`
  (stdlib allocator; do not mix with libc `malloc`/`free`).
- libc FFI:
  ```ideka
  extern
  {
      def !!
          strlen(byte*) -> size_t;
  };
  ```
  Calling `strlen("hello")` returned 5.
- Function pointers / jobs: pass a function to `pool_submit` with `@name`:
  `pool_submit(@pool, @worker, (void*)0)`, where `worker` is
  `def worker(void* p) -> void`.
- Threads: `#import <concurrency.idk>;` and `using standard::concurrency;`
  provide `THREAD_POOL`, `pool_init/pool_submit/pool_wait/pool_shutdown`
  (`<runtime\threading.idk>` underlies it). The probe ran a worker thread and
  printed `worker`.
- Atomics: `src/stdlib/runtime/atomics.idk` (`#import <atomics.idk>;`) is
  available; `standard::atomic` contains fences and atomic primitives.

## Stdlib APIs relevant to upcoming steps

Read the actual sources for exact signatures; entry points worth remembering:

- `src/stdlib/io.idk` — console `print`/`println` overloads, file I/O.
- `src/stdlib/filesystem.idk` — paths, files, directories, `DirIter` object,
  stat helpers, environment, process spawn/capture.
- `src/stdlib/utility/string_utilities.idk` — `strcmp`, `streq`, `strncmp`,
  `strncpy`, `strcat`, etc.
- `src/stdlib/collections.idk` — heap-backed dynamic `Array` object with
  `push/pop/get/set/insert/remove/clear/contains`.
- `src/stdlib/argparse.idk` — simple fixed-capacity `Parser` object; likely
  insufficient for ripgrep's full flag semantics, so step 03 should build a
  dedicated parser.
- `src/stdlib/concurrency.idk` — `CHANNEL`, `THREAD_POOL` for step 14.
- `src/stdlib/encodings.idk`, `src/stdlib/gzip/`, `src/stdlib/streams.idk` —
  encoding/compression building blocks.

## Gotchas discovered

- Final positional/function references need `@` when passed as values
  (e.g. `@worker`); bare `worker` failed codegen with
  `identifier not local: worker`.
- Unresolved declarations are reported as `Codegen incomplete: N function(s)
  skipped` and exit code can still be 0 with no binary; always check that the
  output binary exists or use `scripts/build.sh` which fails at link/compile
  error and prints the expected output path.
- Avoid declaring variables inside loop bodies if possible; the compiler warns
  it allocates a new stack slot per iteration.
- Do not assume C semantics for `&` and `|` on ints: in IDEKA these are
  logical operators; bitwise operators differ (see language spec).
- Labels/types are explicit and packed by default; use `cstruct` when C ABI
  padding is required.
- `println` on an empty string prints a newline; test output should compare
  exact bytes/lines as the integration script does.
- **String literals stored past their function frame dangle.** Assigning a
  literal to a struct field inside a non-`main` function (`o.color = "auto\0"`,
  `t.defs[i].name = "ada\0"`) can leave a pointer to a transient stack slot:
  it reads back empty/garbage after the function returns or another call reuses
  the frame. Passing the same literal to a helper that immediately copies it
  (`c_copy`, `c_dupe`, `t_dup`) is safe. Defaults in `Options` and the built-in
  type table are heap-copied for this reason; keep literal pointers valid only
  for the current call/scope.
- **Extern symbol names containing `__` are mangled by suffix resolution.**
  `extern` declarations for `__errno_location` (and any `__foo`/`foo__bar`)
  silently fail codegen with `Codegen incomplete: ... call target not
  declared`, because the compiler treats `__` as a namespace separator. Bind
  `dlsym(void*, byte*)` and call the result through a function pointer
  (`def{}* pe() -> int* = (byte*)p;`) instead. The walker resolves
  `__errno_location` once in `init_walker`.
- **Address-of is `@`, never `&`.** `&` is logical AND; `&tmpv` in a call is a
  parse error (`Unexpected token: LOGICAL_AND`). Bitwise operators are
  backtick-prefixed (`` `& ``, `` `| ``, `` `! ``).
- **`if`/`elif`/`else` punctuation:** no semicolon after a branch's `}` when
  another `elif`/`else` follows; the final branch in the chain needs `;`.
  Standalone `if` statements each need `;`. `===` is a parse error; use `==`.
- **`path_join(a, b, out, cap)` in `filesystem.idk` leaves `i` uninitialized**
  and misbehaves when `a` is `""`. The walker copies the entry name directly
  when the output prefix is empty.
- **`local` and `data` are reserved keywords** and cannot be used as struct
  fields or variable names; the parser reports `Unexpected local/data,
  expected IDENTIFIER`. `label` is also rejected as a parameter/identifier
  name (`Unexpected label, expected )`).
- **`'\f'` character escapes compile as literal `'f'`**, not form feed
  (0x0C); use `(byte)12` when testing for form feed or avoid it. This bit the
  encoding-label whitespace trimmer by eating trailing `f` characters from
  `unicodefeff`.
- **Do not return string-literal pointers from helper functions** used across
  frames (e.g. an `enc_name(id) -> byte*` table lookup): copy the literal into
  a caller-supplied buffer during the call instead. Returned literal pointers
  pointed at neighbouring strings and silently selected the wrong iconv
  encoding.
- **Logical operators:** use `&` / `|` (not `&&` / `||`, which are parse
  errors); `!` is logical negation. Bitwise operators are backtick-prefixed.
- **Assignment through an `@` address expression fails in codegen**
  (e.g. `@e.field[0] = (byte)0;`) with `assignment target`; index/field lvalue
  syntax (`e.field[0] = ...`) works without `@`.
- **f-strings reject some expressions at compile time** (`f-string compile
  time value`, e.g. mixed `i64`/`u32`/`sizeof`/pointer values). Use
  `print`/`println` overloads or `write` for exact output.
- `fmalloc`/`ffree` are the project allocator; keep `sizeof(byte*)` = 8 in mind
  for pointer arrays on the Linux x86-64 target. `statx` field offsets used by
  the walker (glibc x86-64): mask @0 (u32), btime sec/nsec @80/@88; `struct
  stat` (via `lstat`/`stat`): dev @0, ino @8, mode @24 (u32), size @48 (i64),
  atime @72/@80, mtime @88/@96.
