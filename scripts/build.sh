#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
IDEKA_SRCDIR="${IDEKA_SRCDIR:-/home/mswierczek/Documents/projects/ideka_flux/ideka}"
export IDEKA_SRCDIR

if [ ! -x "$IDEKA_SRCDIR/idkc" ]; then
    echo "build.sh: compiler not found at $IDEKA_SRCDIR/idkc" >&2
    exit 1
fi

SRC="${1:-$ROOT/src/main.idk}"
case "$SRC" in
    /*) ;;
    *) SRC="$ROOT/$SRC" ;;
esac

if [ ! -f "$SRC" ]; then
    echo "build.sh: source not found: $SRC" >&2
    exit 1
fi

NAME="$(basename "$SRC" .idk)"
cd "$ROOT"
"$IDEKA_SRCDIR/idkc" "$SRC"
echo "$ROOT/build/$NAME/$NAME"
