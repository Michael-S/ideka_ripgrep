#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

echo "== unit =="
UNIT_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/smoke_test.idk" | tail -n 1)"
"$UNIT_BIN"
CLI_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/cli_parser_test.idk" | tail -n 1)"
"$CLI_BIN"
WALK_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/walk_test.idk" | tail -n 1)"
"$WALK_BIN"
IGNORE_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/ignore_parser_test.idk" | tail -n 1)"
"$IGNORE_BIN"
BUFFER_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/buffer_reader_test.idk" | tail -n 1)"
"$BUFFER_BIN"
REGEX_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/regex_test.idk" | tail -n 1)"
"$REGEX_BIN"
PCRE_BIN="$("$ROOT/scripts/build.sh" "$ROOT/tests/unit/pcre_test.idk" | tail -n 1)"
"$PCRE_BIN"

echo "== integration =="
bash "$ROOT/tests/integration/test_main.sh"
bash "$ROOT/tests/integration/test_cli.sh"
bash "$ROOT/tests/integration/test_walk.sh"
bash "$ROOT/tests/integration/test_ignore.sh"
bash "$ROOT/tests/integration/test_buffers.sh"
bash "$ROOT/tests/integration/test_regex.sh"
bash "$ROOT/tests/integration/test_pcre.sh"
bash "$ROOT/tests/integration/test_search.sh"

echo "All tests passed."
