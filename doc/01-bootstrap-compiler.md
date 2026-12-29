# Step 01 — Bootstrap a Working IDEKA 3.0.5 Compiler

## Purpose

Produce a working, self-hosted IDEKA compiler toolchain matching the local
source tree so later steps can compile and run IDEKA programs. The checked-in
binaries are stale: source reports version 3.0.5, while checked-in `idkc`
reports 2.4.5. The setup guide is also outdated.

## Starting state

- IDEKA source checkout: `/home/mswierczek/Documents/projects/ideka_flux/ideka`
- `./idkc`, `./build/idkc/Linux/Release/idkc`, and sibling binary artifacts
  report v2.4.5 / v2.4.4.
- `version.idk` reports 3.0.5.
- `bootstrap.sh` performs a 3-stage self-host and verifies stage2 == stage3.
- `scripts/setup.py` is an interactive installer for Python/LLVM/bootstrap.
- System has `llc`, `gcc`, `ld`, Python 3.14; `IDEA_SRCDIR` may not be set.

## Required reading

- `/home/mswierczek/Documents/projects/ideka_flux/ideka/bootstrap.sh`
- `/home/mswierczek/Documents/projects/ideka_flux/ideka/scripts/setup.py`
- `/home/mswierczek/Documents/projects/ideka_flux/ideka/readme.md`
- `/home/mswierczek/Documents/projects/ideka_flux/ideka/docs/SetupGuides/linux_setup_guide.md`
  (use as background only; it contains stale version references)
- `/home/mswierczek/Documents/projects/ideka_flux/ideka/project_structure.md`

## Tasks

1. Confirm the mismatch and record exact versions:

   ```bash
   cd /home/mswierczek/Documents/projects/ideka_flux/ideka
   ./idkc nofile.idk 2>&1 | head -3
   cat version.idk
   git log -1 --oneline
   ```

2. Determine whether the local checkout can self-bootstrap with the existing
   seed. Try a non-destructive build first:

   ```bash
   cd /home/mswierczek/Documents/projects/ideka_flux/ideka
   ./idkc idkc.idk
   ```

   If it reports syntax/feature errors from a too-old compiler, the seed is
   unusable and you must obtain a 3.0.x-capable seed.

3. Obtain a matching seed compiler, trying in this order:
   - Check `git log` / release artifacts / `~/Documents/projects/ideka_flux/`
     for a newer `idkc` binary matching 3.0.x.
   - Check official IDEKA downloads/installer referenced in `readme.md`
     (`idekaspl.org/downloads`) and GitHub releases for the repository
     (note the readme links `github.com/kvthweatt/IDEKA`).
   - Run `python3 scripts/setup.py` in a way that installs the toolchain and
     bootstraps from source, following its prompts. Do not install unrelated
     IDE/Tk components if it asks separately.
   - If only an older seed exists, use it to build a chain of intermediate
     boards only if each intermediate source revision is available in git
     history; otherwise stop and record the blocker.

4. Bootstrap from source with a compatible seed:

   ```bash
   cd /home/mswierczek/Documents/projects/ideka_flux/ideka
   export IDEKA_SRCDIR="$PWD"
   ./bootstrap.sh
   ```

   Success requires the script to report stage2 and stage3 are byte-identical
   and to produce `./idkc`, `./idkvm`, `./iasm`, `./ilink`.

5. Make the toolchain reliably invocable for this project:
   - Export `IDEKA_SRCDIR=/home/mswierczek/Documents/projects/ideka_flux/ideka`
     in every build shell, or document/prepend a wrapper in this repo.
   - Decide whether to use the checkout's binaries directly or copy them into
     a project-local `toolchain/bin/`. Do not modify the IDEKA checkout beyond
     its own build outputs.

6. Verify hello-world end-to-end from the project directory:

   ```bash
   mkdir -p /home/mswierczek/Documents/projects/ideka_ripgrep/build
   cd /home/mswierczek/Documents/projects/ideka_ripgrep
   "$IDEKA_SRCDIR/idkc" "$IDEKA_SRCDIR/examples/helloworld.idk"
   # Locate and run the produced binary (inventory the build tree to find it).
   ```

   Also compile and run a minimal program created in this repository, using the
   established stdlib import path.

7. Record the exact toolchain recipe in
   `/home/mswierczek/Documents/projects/ideka_ripgrep/doc/toolchain-notes.md`
   (compiler path, env vars, compile command, output location, known seed
   source and version).

## Acceptance criteria

- `./idkc` reports a 3.0.x compiler version (not 2.4.x).
- Bootstrap completes with stage2/stage3 byte-identical.
- `idkc` compiles and the resulting binary runs a hello-world program.
- Toolchain notes file exists and another agent can reproduce the commands.

## Pitfalls

- `bootstrap.sh` calls `idkc` from `PATH` if `./idkc` is absent; make sure the
  intended seed is the one used. Keep a backup copy of any old seed binary.
- The setup guide mentions copying Python compiler files from v1.5.4; that is
  stale for this 3.0.x tree. Follow the current repository layout and
  `bootstrap.sh` first.
- Do not pipe bootstrap output through `head`; you need full error text.
- Do not change IDEKA source to make an old seed work unless the change is
  clearly a local build fix; record it if done.

## Completion record

- Compiler path/version: `/home/mswierczek/Documents/projects/ideka_flux/ideka/idkc`,
  Gracious Guillotine - Archon v3.0.5 (release 20261229)
- Seed source used: git commit `9e1b7c81` Python compiler v1.6.5 bootstrapped
  to a native compiler, then self-hosted to v3.0.5; details in
  `doc/toolchain-notes.md`
- Bootstrap verification output: `OK: stage 2 and stage 3 are byte identical.`
- Hello-world command and result: `$IDEKA_SRCDIR/idkc
  $IDEKA_SRCDIR/examples/helloworld.idk` produced
  `build/helloworld/helloworld`, which printed `Hello World!` and exited 0
- Blocker (if any): none
