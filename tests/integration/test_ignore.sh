#!/usr/bin/env bash
# Differential tests for step 05 (ignore rule engine).
# Oracle: system /usr/bin/rg 14.1.0.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
ORACLE="${RG_ORACLE:-/usr/bin/rg}"
FIXTURE="$ROOT/tests/corpus/ignore"
TMPDIR_LOCAL="$(mktemp -d)"
trap 'chmod -R u+rwx "$TMPDIR_LOCAL" 2>/dev/null || true; rm -rf "$TMPDIR_LOCAL"' EXIT

export HOME="$TMPDIR_LOCAL/home"
unset XDG_CONFIG_HOME

pass=0
fail=0

check_exact() {
    local name="$1"; shift
    "$ORACLE" "$@" >"$TMPDIR_LOCAL/a.out" 2>"$TMPDIR_LOCAL/a.err"; local ra=$?
    "$BIN" "$@" >"$TMPDIR_LOCAL/b.out" 2>"$TMPDIR_LOCAL/b.err"; local rb=$?
    if cmp -s "$TMPDIR_LOCAL/a.out" "$TMPDIR_LOCAL/b.out" &&
       cmp -s "$TMPDIR_LOCAL/a.err" "$TMPDIR_LOCAL/b.err" &&
       [ "$ra" = "$rb" ]; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL $name (rg rc=$ra, bin rc=$rb): $*"
        diff "$TMPDIR_LOCAL/a.out" "$TMPDIR_LOCAL/b.out" | head -12
        echo "-- stderr diff:"
        diff "$TMPDIR_LOCAL/a.err" "$TMPDIR_LOCAL/b.err" | head -6
    fi
}

mkdir -p "$HOME/.config/git"
cp -R "$FIXTURE/repo" "$TMPDIR_LOCAL/repo"
cp -R "$FIXTURE/nogit" "$TMPDIR_LOCAL/nogit"
cp -R "$FIXTURE/parent" "$TMPDIR_LOCAL/parent"
git -C "$TMPDIR_LOCAL/repo" init -q .
git -C "$TMPDIR_LOCAL/parent" init -q .
mkdir -p "$TMPDIR_LOCAL/nested"
cp -R "$FIXTURE/repo" "$TMPDIR_LOCAL/nested/inner"
printf 'inneronly.txt\n' > "$TMPDIR_LOCAL/nested/inner/.ignore"
touch "$TMPDIR_LOCAL/nested/inner/inneronly.txt"

echo "== repository fixture"
cd "$TMPDIR_LOCAL/repo"
check_exact repo_default --files --sort path .
check_exact repo_hidden --files --sort path --hidden .
check_exact repo_no_ignore --files --sort path --no-ignore .
check_exact repo_no_ignore_dot --files --sort path --no-ignore-dot .
check_exact repo_no_ignore_vcs --files --sort path --no-ignore-vcs .
check_exact repo_no_ignore_parent --files --sort path --no-ignore-parent .
check_exact repo_no_ignore_global --files --sort path --no-ignore-global .
check_exact repo_no_require_git --files --sort path --no-require-git .
check_exact repo_unrestricted --files --sort path -u .
check_exact repo_glob_whitelist_ignored --files --sort path -g a.txt .
check_exact repo_glob_ignored_dir --files --sort path -g 'dir/*' .
check_exact repo_glob_neg --files --sort path -g '!*.txt' .

echo "== outside a git repository"
cd "$TMPDIR_LOCAL/nogit"
check_exact nogit_default --files --sort path .
check_exact nogit_require_off --files --sort path --no-require-git .
check_exact nogit_hidden --files --sort path --hidden .
check_exact nogit_no_ignore --files --sort path --no-ignore .
check_exact nogit_no_ignore_dot --files --sort path --no-ignore-dot .
check_exact nogit_no_ignore_vcs --files --sort path --no-ignore-vcs .

echo "== parent directory ignore files"
cd "$TMPDIR_LOCAL/parent/inner"
check_exact parent_default --files --sort path .
check_exact parent_no_ignore_parent --files --sort path --no-ignore-parent .
check_exact parent_no_ignore_vcs --files --sort path --no-ignore-vcs .
check_exact parent_no_ignore --files --sort path --no-ignore .

echo "== nested repository from non-repository parent"
cd "$TMPDIR_LOCAL/nested"
check_exact nested_default --files --sort path .
check_exact nested_hidden --files --sort path --hidden .

echo "== --ignore-file precedence"
cd "$TMPDIR_LOCAL/repo"
printf '*.txt\n' > "$TMPDIR_LOCAL/cli1.ignore"
printf '!a.txt\n' > "$TMPDIR_LOCAL/cli2.ignore"
touch "$TMPDIR_LOCAL/repo/extra.txt"
check_exact ignore_file_one --files --sort path --ignore-file "$TMPDIR_LOCAL/cli1.ignore" .
check_exact ignore_file_two --files --sort path --ignore-file "$TMPDIR_LOCAL/cli1.ignore" --ignore-file "$TMPDIR_LOCAL/cli2.ignore" .
check_exact ignore_file_rev --files --sort path --ignore-file "$TMPDIR_LOCAL/cli2.ignore" --ignore-file "$TMPDIR_LOCAL/cli1.ignore" .
check_exact ignore_file_no_ignore --files --sort path --no-ignore --ignore-file "$TMPDIR_LOCAL/cli1.ignore" .
check_exact ignore_file_disabled --files --sort path --no-ignore-files --ignore-file "$TMPDIR_LOCAL/cli1.ignore" .
rm -f "$TMPDIR_LOCAL/repo/extra.txt"

echo "== git info/exclude and global ignore"
printf 'excluded.txt\n' > "$TMPDIR_LOCAL/repo/.git/info/exclude"
touch "$TMPDIR_LOCAL/repo/excluded.txt"
check_exact info_exclude --files --sort path .
check_exact info_exclude_off --files --sort path --no-ignore-exclude .
check_exact info_exclude_vcs_off --files --sort path --no-ignore-vcs .
rm -f "$TMPDIR_LOCAL/repo/excluded.txt"
printf 'globalignored.txt\n' > "$HOME/.config/git/ignore"
touch "$TMPDIR_LOCAL/repo/globalignored.txt"
check_exact global_ignore --files --sort path .
check_exact global_ignore_off --files --sort path --no-ignore-global .
rm -f "$TMPDIR_LOCAL/repo/globalignored.txt"

echo "== ignore file case sensitivity"
printf 'UPPER.txt\n' > "$TMPDIR_LOCAL/repo/.gitignore"
touch "$TMPDIR_LOCAL/repo/upper.txt"
check_exact case_default --files --sort path .
check_exact case_insensitive --files --sort path --ignore-file-case-insensitive .

echo "== large ignore rule set (arena spill) =="
BIGIGN="$TMPDIR_LOCAL/bigign"
mkdir -p "$BIGIGN/sub"
for i in $(seq 1 350); do
    printf 'nomatch_long_rule_pattern_%03d_abcdefghijklmnopqrstuvwxyz.log\n' "$i"
done > "$BIGIGN/.ignore"
printf 'ignored_target_long_rule_pattern_351_abcdefghijklmnopqrstuvwxyz.log\n' >> "$BIGIGN/.ignore"
printf 'nomatch_long_rule_pattern_001_abcdefghijklmnopqrstuvwxyz.log\n' > "$BIGIGN/keep.txt"
printf 'x\n' > "$BIGIGN/ignored_target_long_rule_pattern_351_abcdefghijklmnopqrstuvwxyz.log"
printf 'y\n' > "$BIGIGN/sub/also.txt"
cd "$BIGIGN"
check_exact bigignore_spill --files --sort path .
check_exact bigignore_spill_hidden --files --sort path --hidden .

if [ "$fail" -ne 0 ]; then
    echo "ignore tests: $pass passed, $fail failed"
    exit 1
fi
echo "ignore tests: $pass passed"
