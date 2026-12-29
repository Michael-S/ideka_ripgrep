# IDEKA Toolchain Notes (Linux x86-64, v3.0.5)

## Working toolchain

Compiler root: `/home/mswierczek/Documents/projects/ideka_flux/ideka`

Required environment variable:

```bash
export IDEKA_SRCDIR=/home/mswierczek/Documents/projects/ideka_flux/ideka
```

Without `IDEKA_SRCDIR`, compilation fails with `Could not find import: standard.idk`.

Installed binaries in the compiler root:

- `idkc` — IDEKA Compiler Gracious Guillotine - Archon v3.0.5, release 20261229
- `idkvm`, `iasm`, `ilink` — built alongside by the bootstrap

## Compile and run

```bash
export IDEKA_SRCDIR=/home/mswierczek/Documents/projects/ideka_flux/ideka
cd /home/mswierczek/Documents/projects/ideka_ripgrep
"$IDEKA_SRCDIR/idkc" <path/to/program.idk>
```

Outputs go to `<cwd>/build/<program-name>/<program-name>` with `.s` and `.o`
intermediates by default.

Verified:

```bash
"$IDEKA_SRCDIR/idkc" "$IDEKA_SRCDIR/examples/helloworld.idk"
./build/helloworld/helloworld
# prints: Hello World!
```

## How the compiler was bootstrapped

The checked-in/previous binaries reported v2.4.5 and could not compile the
v3.0.5 source (codegen stopped with `Codegen incomplete: 290 function(s) skipped`).
Binaries tracked in git history were checked:

- `871f10a2:idkc` — v3.0.2
- `7c984ba2:idkc` — v3.0.3 (also failed to compile current source)

A working v3.0.5 compiler was produced from the Python bootstrap compiler that
still existed in git history at commit `9e1b7c81` (2026-12-25):

1. Created a temp worktree at `9e1b7c81`.
2. Copied `src/compiler/v1.6.5/core/*` into `src/compiler/` and
   `src/compiler/v1.6.5/entrypoint/*` to the worktree root (as documented by
   the setup script of that era).
3. Ran `.venv/bin/python idkc.py idkc.idk` from the main checkout's `.venv`
   (llvmlite 0.50.0). The Python compiler emitted invalid LLVM IR at one
   `ret void` inside a non-void function. Patched the generated `idkc.ll`:
   replaced that `ret void` with `unreachable` (only 1 occurrence).
4. Ran `opt-18 -passes=mem2reg,sroa,dce,simplifycfg` then `llc -O3 ...` on the
   patched IR, then linked with `ld -dynamic-linker /lib64/ld-linux-x86-64.so.2
   -e _start ... -lc` (the old fixed-section-address link flags overlapped
   because the compiler image exceeds the old 0x600000 rodata base).
5. That native stage1 (v3.0.1) successfully compiled the current v3.0.5
   `idkc.idk`; the resulting v3.0.5 compiler reached a fixed point after one
   more self-compile.
6. Copied the fixed-point v3.0.5 compiler to the checkout root and ran
   `bash bootstrap.sh`, which rebuilds idkc/idkvm/iasm/ilink and verifies
   stage2 and stage3 are byte-identical.

Bootstrap verification output:

```text
Verifying that stage 2 and stage 3 compilers are byte identical ...
OK: stage 2 and stage 3 are byte identical.
Bootstrap complete!
```

## Notes and caveats

- `bootstrap.sh` is not executable in the checkout; invoke it with `bash bootstrap.sh`.
- The old seed binary was saved as `idkc.seed-v2.4.5.bak` in the compiler root.
- The Python compiler is no longer part of the repository (removed in later
  commits); the temp worktrees under `/tmp` are disposable and can be removed.
- A compiler build writes `build/idkc/Linux/Release/idkc` and
  `build/idkvm/Linux/Release/idkvm` inside the compiler root.
