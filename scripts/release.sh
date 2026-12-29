#!/usr/bin/env bash
# Reproducible release build for ideka-rg.
#
# Usage:
#   scripts/release.sh [--verify]
#
# Steps:
#   1. Check the pinned IDEKA toolchain (v3.0.5) and generated docs sync.
#   2. Compile src/main.idk twice and require byte-identical binaries.
#   3. Stage dist/rg, generated man page and shell completions.
#   4. Smoke-test dist/rg from a clean directory with an empty environment
#      (no IDEKA_SRCDIR, HOME, RIPGREP_CONFIG_PATH or other IDEKA vars).
#   5. Write dist/rg.sha256 and dist/BUILD-INFO.txt (checksum, version,
#      commit, compiler, size, dynamic dependencies).
#
# --verify additionally runs the full differential suite, scripts/test.sh and
# the benchmark gate against the staged release binary.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IDEKA_SRCDIR="${IDEKA_SRCDIR:-/home/mswierczek/Documents/projects/ideka_flux/ideka}"
VERSION="1.0.0"
COMPAT="14.1.0"
VERIFY=0

while [ $# -gt 0 ]; do
    case "$1" in
        --verify) VERIFY=1; shift ;;
        *) echo "release.sh: unknown argument $1" >&2; exit 2 ;;
    esac
done

IDKC="$IDEKA_SRCDIR/idkc"
if [ ! -x "$IDKC" ]; then
    echo "release.sh: IDEKA compiler not found at $IDKC (set IDEKA_SRCDIR)" >&2
    exit 1
fi

BANNER="$("$IDKC" nofile.idk 2>&1 | head -n 1 || true)"
case "$BANNER" in
    *"v3.0.5"*) ;;
    *)
        echo "release.sh: expected IDEKA v3.0.5 toolchain, got: $BANNER" >&2
        exit 1
        ;;
esac

if ! python3 "$ROOT/scripts/gen_cli_docs.py" --check >/dev/null; then
    echo "release.sh: generated docs are stale; run python3 scripts/gen_cli_docs.py" >&2
    exit 1
fi

export IDEKA_SRCDIR
cd "$ROOT"

echo "== building (pass 1) =="
mkdir -p build
rm -rf build/main
"$IDKC" "$ROOT/src/main.idk" >build/release-compile1.log 2>&1
if [ ! -x build/main/main ]; then
    echo "release.sh: compile pass 1 produced no binary (see build/release-compile1.log)" >&2
    exit 1
fi
TMPDIR_REL="$(mktemp -d)"
trap 'rm -rf "$TMPDIR_REL"' EXIT
cp build/main/main "$TMPDIR_REL/rg.pass1"

echo "== building (pass 2, reproducibility check) =="
rm -rf build/main
"$IDKC" "$ROOT/src/main.idk" >build/release-compile2.log 2>&1
if [ ! -x build/main/main ]; then
    echo "release.sh: compile pass 2 produced no binary (see build/release-compile2.log)" >&2
    exit 1
fi
if ! cmp -s "$TMPDIR_REL/rg.pass1" build/main/main; then
    echo "release.sh: non-reproducible build: pass 1 and pass 2 differ" >&2
    exit 1
fi
echo "reproducible build: pass 1 == pass 2 ($(sha256sum build/main/main | awk '{print $1}'))"

echo "== staging dist/ =="
rm -rf dist
mkdir -p dist/completions
cp build/main/main dist/rg
chmod 0755 dist/rg
dist/rg --generate=man > dist/rg.1
dist/rg --generate=complete-bash > dist/completions/rg.bash
dist/rg --generate=complete-zsh > dist/completions/rg.zsh
dist/rg --generate=complete-fish > dist/completions/rg.fish
dist/rg --generate=complete-powershell > dist/completions/rg.ps1

echo "== clean-environment smoke test =="
CLEAN="$TMPDIR_REL/clean"
mkdir -p "$CLEAN"
printf 'alpha needle beta\ngamma\ndelta needle\n' > "$CLEAN/input.txt"
OUT="$(cd "$CLEAN" && env -i "$ROOT/dist/rg" -n needle input.txt)"
EXPECTED="1:alpha needle beta
3:delta needle"
if [ "$OUT" != "$EXPECTED" ]; then
    echo "release.sh: smoke search output mismatch:" >&2
    printf '%s\n' "$OUT" >&2
    exit 1
fi
OUT="$(cd "$CLEAN" && env -i "$ROOT/dist/rg" --version)"
case "$OUT" in
    "ideka-rg $VERSION (ripgrep $COMPAT compatible)") ;;
    *)
        echo "release.sh: unexpected version banner: $OUT" >&2
        exit 1
        ;;
esac
if (cd "$CLEAN" && env -i "$ROOT/dist/rg" --generate=man | head -n 1 | grep -q '^\.TH RG 1'); then
    :
else
    echo "release.sh: --generate=man smoke test failed" >&2
    exit 1
fi
echo "smoke tests passed with empty environment from $CLEAN"

echo "== checksum and build metadata =="
SHA="$(sha256sum "$ROOT/dist/rg" | awk '{print $1}')"
(cd dist && sha256sum rg > rg.sha256)
SIZE="$(stat -c %s "$ROOT/dist/rg")"
COMMIT="$(git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || echo unknown)"
COMMIT_FULL="$(git -C "$ROOT" rev-parse HEAD 2>/dev/null || echo unknown)"
if [ -n "${SOURCE_DATE_EPOCH:-}" ]; then
    BUILD_DATE="$(date -u -d "@${SOURCE_DATE_EPOCH}" '+%Y-%m-%dT%H:%M:%SZ')"
else
    BUILD_DATE="$(date -u '+%Y-%m-%dT%H:%M:%SZ')"
fi
LDD="$(ldd "$ROOT/dist/rg" 2>/dev/null | sed 's/^[[:space:]]*//' || true)"

cat > dist/BUILD-INFO.txt <<EOF
name: ideka-rg
version: ${VERSION}
compatibility target: ripgrep ${COMPAT} (Linux x86-64)
source commit: ${COMMIT_FULL}
build date (UTC): ${BUILD_DATE}
compiler: ${BANNER}
compiler root: ${IDEKA_SRCDIR}
binary: dist/rg
binary size: ${SIZE} bytes
sha256: ${SHA}
reproducible: yes (two independent compiler passes byte-identical)

dynamic dependencies (ldd):
${LDD}

runtime notes:
- The binary links only libc (and the dynamic loader) at startup.
- libpcre2-8.so.0 (10.x) is loaded lazily with dlopen for -P/--pcre2;
  it is optional and a missing library only disables PCRE2 mode.
- External decompressors (gzip, bzip2, xz, lz4, brotli, zstd) are optional
  runtime helpers used only with -z/--search-zip.
- No IDEKA compiler, IDEKA_SRCDIR, stdlib files or environment variables are
  required at runtime.

generated artifacts:
- dist/rg
- dist/rg.1 (man page; install to share/man/man1/rg.1)
- dist/completions/rg.bash, rg.zsh, rg.fish, rg.ps1
- dist/rg.sha256
- dist/BUILD-INFO.txt
EOF

echo "artifact: $ROOT/dist/rg"
echo "checksum: $SHA  (dist/rg.sha256)"
echo "metadata: $ROOT/dist/BUILD-INFO.txt"

if [ "$VERIFY" = "1" ]; then
    echo "== differential suite against release binary =="
    python3 "$ROOT/scripts/differential.py" --binary "$ROOT/dist/rg" --suite all
    echo "== unit/integration suite =="
    bash "$ROOT/scripts/test.sh"
    echo "== benchmark gate (release binary) =="
    RG_BIN="$ROOT/dist/rg" bash "$ROOT/scripts/bench.sh" --gate
fi

echo "release build complete"
