#!/usr/bin/env bash
# Differential tests for step 04 (filesystem traversal and path filters).
# Oracle: system /usr/bin/rg 14.1.0.
set -uo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BIN="$("$ROOT/scripts/build.sh" "$ROOT/src/main.idk" | tail -n 1)"
ORACLE="${RG_ORACLE:-/usr/bin/rg}"
FIXTURE="tests/corpus/walk"
TMPDIR_LOCAL="$(mktemp -d)"
trap 'chmod -R u+rwx "$TMPDIR_LOCAL" 2>/dev/null || true; rm -rf "$TMPDIR_LOCAL"' EXIT

cd "$ROOT"

pass=0
fail=0

# check_exact NAME -- args...
# Compares stdout bytes, stderr bytes and exit code exactly.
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
        diff "$TMPDIR_LOCAL/a.out" "$TMPDIR_LOCAL/b.out" | head -10
        echo "-- stderr diff:"
        diff "$TMPDIR_LOCAL/a.err" "$TMPDIR_LOCAL/b.err" | head -6
    fi
}

# check_sorted NAME -- args...
# Compares stdout as a sorted set, stderr exactly, and exit code. Used for
# unsorted traversal where ripgrep's inter-file order is thread dependent.
check_sorted() {
    local name="$1"; shift
    "$ORACLE" "$@" >"$TMPDIR_LOCAL/a.out" 2>"$TMPDIR_LOCAL/a.err"; local ra=$?
    "$BIN" "$@" >"$TMPDIR_LOCAL/b.out" 2>"$TMPDIR_LOCAL/b.err"; local rb=$?
    LC_ALL=C sort "$TMPDIR_LOCAL/a.out" >"$TMPDIR_LOCAL/a.sorted"
    LC_ALL=C sort "$TMPDIR_LOCAL/b.out" >"$TMPDIR_LOCAL/b.sorted"
    if cmp -s "$TMPDIR_LOCAL/a.sorted" "$TMPDIR_LOCAL/b.sorted" &&
       cmp -s "$TMPDIR_LOCAL/a.err" "$TMPDIR_LOCAL/b.err" &&
       [ "$ra" = "$rb" ]; then
        pass=$((pass + 1))
    else
        fail=$((fail + 1))
        echo "FAIL $name (rg rc=$ra, bin rc=$rb): $*"
        diff "$TMPDIR_LOCAL/a.sorted" "$TMPDIR_LOCAL/b.sorted" | head -10
        echo "-- stderr diff:"
        diff "$TMPDIR_LOCAL/a.err" "$TMPDIR_LOCAL/b.err" | head -6
    fi
}

echo "== basic traversal (default order compared as a set) =="
check_sorted default --files --no-ignore "$FIXTURE"

echo "== deterministic sorting =="
check_exact sort_path --files --no-ignore --sort path "$FIXTURE"
check_exact sortr_path --files --no-ignore --sortr path "$FIXTURE"
check_exact sort_files --files --no-ignore --sort-files "$FIXTURE"
check_exact sort_overrides --files --no-ignore --sort path --sortr path "$FIXTURE"
check_exact sortr_overrides --files --no-ignore --sortr path --sort path "$FIXTURE"
check_exact sort_bad --files --sort bogus "$FIXTURE"
check_exact sortr_bad --files --sortr bogus "$FIXTURE"

echo "== hidden and depth/size limits =="
check_exact hidden --files --no-ignore --sort path --hidden "$FIXTURE"
check_exact max_depth_0 --files --no-ignore --sort path --max-depth 0 "$FIXTURE"
check_exact max_depth_1 --files --no-ignore --sort path --max-depth 1 "$FIXTURE"
check_exact max_depth_2 --files --no-ignore --sort path --max-depth 2 "$FIXTURE"
check_exact maxdepth_alias --files --no-ignore --sort path --maxdepth 1 "$FIXTURE"
check_exact max_size_0 --files --no-ignore --sort path --max-filesize 0 "$FIXTURE"
check_exact max_size_1 --files --no-ignore --sort path --max-filesize 1 "$FIXTURE"
check_exact max_size_3 --files --no-ignore --sort path --max-filesize 3 "$FIXTURE"
check_exact max_size_with_glob --files --no-ignore --sort path --max-filesize 1 -g '*.bin' "$FIXTURE"
check_exact unrestricted_uu --files --no-ignore --sort path -uu "$FIXTURE"

echo "== symlinks and loops =="
check_exact follow_sorted --files --no-ignore -L --sort path "$FIXTURE"
check_exact follow_no_messages --files --no-ignore -L --sort path --no-messages "$FIXTURE"
check_exact explicit_symlinks --files --no-ignore --sort path "$FIXTURE/link_file" "$FIXTURE/link_dir"
check_exact explicit_symlinks_follow --files --no-ignore -L --sort path "$FIXTURE/link_file" "$FIXTURE/link_dir"
check_exact explicit_broken_symlink --files --no-ignore "$FIXTURE/broken"
check_exact explicit_hidden --files --no-ignore "$FIXTURE/.hidden.txt" "$FIXTURE/.hiddendir"

echo "== explicit files, missing paths, error handling =="
check_exact explicit_files --files --no-ignore --sort path "$FIXTURE/a.txt" "$FIXTURE/b.md"
check_exact explicit_files_bypass_types --files --no-ignore -t md "$FIXTURE/a.txt"
check_exact explicit_files_bypass_globs --files --no-ignore -g '*.md' "$FIXTURE/a.txt"
check_exact explicit_file_max_size --files --no-ignore --max-filesize 0 "$FIXTURE/a.txt"
check_exact missing_path --files --no-ignore "$FIXTURE/no-such-file"
check_exact missing_path_no_messages --files --no-ignore --no-messages "$FIXTURE/no-such-file"
check_exact multiple_roots --files --no-ignore --sort path "$FIXTURE/sub" "$FIXTURE/a"
check_exact root_dot --files --no-ignore --sort path .
check_exact root_trailing_slash --files --no-ignore --sort path "$FIXTURE/"
check_exact root_dot_slash --files --no-ignore --sort path "./$FIXTURE"
check_exact null_output --files --no-ignore --sort path -0 "$FIXTURE"

echo "== globs =="
check_exact glob_basename --files --no-ignore --sort path -g '*.md' "$FIXTURE"
check_exact glob_path --files --no-ignore --sort path -g 'sub/*.md' "$FIXTURE"
check_exact glob_anchored --files --no-ignore --sort path -g '/sub/*.md' "$FIXTURE"
check_exact glob_root_prefix --files --no-ignore --sort path -g 'tests/corpus/walk/*.md' "$FIXTURE"
check_exact glob_globstar_lead --files --no-ignore --sort path -g '**/*.md' "$FIXTURE"
check_exact glob_globstar_mid --files --no-ignore --sort path -g '**/deep/*.txt' "$FIXTURE"
check_exact glob_globstar_tail --files --no-ignore --sort path -g 'sub/**' "$FIXTURE"
check_exact glob_globstar_star --files --no-ignore --sort path -g 'sub/**/*' "$FIXTURE"
check_exact glob_question --files --no-ignore --sort path -g '?.md' "$FIXTURE"
check_exact glob_class --files --no-ignore --sort path -g '[ab].md' "$FIXTURE"
check_exact glob_class_neg --files --no-ignore --sort path -g '[!a].md' "$FIXTURE"
check_exact glob_brace --files --no-ignore --sort path -g '*.{md,txt}' "$FIXTURE"
check_exact glob_escape --files --no-ignore --sort path -g 'with\ space.txt' "$FIXTURE"
check_exact glob_dir_trailing --files --no-ignore --sort path -g 'sub/' "$FIXTURE"
check_exact glob_dir_name --files --no-ignore --sort path -g 'sub' "$FIXTURE"
check_exact glob_neg_only --files --no-ignore --sort path -g '!*.md' "$FIXTURE"
check_exact glob_neg_last --files --no-ignore --sort path -g '*.md' -g '!*.md' "$FIXTURE"
check_exact glob_neg_first --files --no-ignore --sort path -g '!*.md' -g '*.md' "$FIXTURE"
check_exact glob_neg_dir --files --no-ignore --sort path -g '!sub/' "$FIXTURE"
check_exact glob_neg_dir_globstar --files --no-ignore --sort path -g '!sub/**' "$FIXTURE"
check_exact glob_whitelist_hidden_file --files --no-ignore --sort path -g '*.md' "$FIXTURE"
check_exact glob_star_all --files --no-ignore --sort path -g '*' "$FIXTURE"
check_exact iglob_case --files --no-ignore --sort path --iglob '*.MD' "$FIXTURE"
check_exact glob_case_flag --files --no-ignore --sort path --glob-case-insensitive -g '*.MD' "$FIXTURE"
check_exact glob_case_sensitive --files --no-ignore --sort path -g '*.MD' "$FIXTURE"
check_exact glob_iglob_neg --files --no-ignore --sort path --iglob '!*.MD' "$FIXTURE"

echo "== file types =="
check_exact type_md --files --no-ignore --sort path -t md "$FIXTURE"
check_exact type_txt --files --no-ignore --sort path -t txt "$FIXTURE"
check_exact type_union --files --no-ignore --sort path -t md -t c "$FIXTURE"
check_exact type_not --files --no-ignore --sort path -T md "$FIXTURE"
check_exact type_include_exclude --files --no-ignore --sort path -t md -T md "$FIXTURE"
check_exact type_add --files --no-ignore --sort path --type-add 'foo:*.bin' -t foo "$FIXTURE"
check_exact type_add_repeated --files --no-ignore --sort path --type-add 'foo:*.bin' --type-add 'foo:*.md' -t foo "$FIXTURE"
check_exact type_add_include --files --no-ignore --sort path --type-add 'foo:include:md' -t foo "$FIXTURE"
check_exact type_clear_then_add --files --no-ignore --sort path --type-clear md --type-add 'md:*.md' -t md "$FIXTURE"
check_exact type_add_then_clear --type-list --type-add 'foo:*.foo' --type-clear foo
check_exact type_clear_unknown --type-list --type-clear nosuchtype
check_exact type_unknown --files --no-ignore -t nosuchtype "$FIXTURE"
check_exact type_not_unknown --files --no-ignore -T nosuchtype "$FIXTURE"
check_exact type_add_malformed --files --no-ignore --type-add 'bad' "$FIXTURE"
check_exact type_add_include_missing --files --no-ignore --type-add 'foo:include:nosuch' "$FIXTURE"
check_exact type_whitelist_hidden_file --files --no-ignore --sort path -t md "$FIXTURE"
check_exact type_with_glob --files --no-ignore --sort path -t md -g '*.txt' "$FIXTURE"
check_exact type_not_with_glob --files --no-ignore --sort path -T md -g '*.md' "$FIXTURE"

echo "== --type-list =="
check_exact type_list --type-list
check_exact type_list_add --type-list --type-add 'md:*.foo' --type-add 'zzz:*.z'
check_exact type_list_include --type-list --type-add 'foo:include:md'
check_exact type_list_clear --type-list --type-clear md
check_exact files_overrides_type_list_precedence --files --type-list "$FIXTURE/a.txt"

echo "== metadata sorting (distinct mtimes/atimes in a temp tree) =="
MT="$TMPDIR_LOCAL/mt"
mkdir -p "$MT/d1" "$MT/d2"
printf a > "$MT/f1"
printf b > "$MT/f2"
printf c > "$MT/f3"
printf d > "$MT/d1/g1"
printf e > "$MT/d2/g2"
touch -d '2020-01-01 00:00:00' "$MT/f1"
touch -d '2021-01-01 00:00:00' "$MT/f2"
touch -d '2019-01-01 00:00:00' "$MT/f3"
touch -d '2022-01-01 00:00:00' "$MT/d1/g1"
touch -d '2018-01-01 00:00:00' "$MT/d2/g2"
touch -a -d '2020-06-01 00:00:00' "$MT/f1"
touch -a -d '2023-06-01 00:00:00' "$MT/f2"
touch -a -d '2017-06-01 00:00:00' "$MT/f3"
touch -a -d '2024-06-01 00:00:00' "$MT/d1/g1"
touch -a -d '2016-06-01 00:00:00' "$MT/d2/g2"
check_exact sort_modified --files --no-ignore --sort modified "$MT"
check_exact sortr_modified --files --no-ignore --sortr modified "$MT"
check_exact sort_accessed --files --no-ignore --sort accessed "$MT"
check_exact sortr_accessed --files --no-ignore --sortr accessed "$MT"
check_exact sort_modified_multiple_roots --files --no-ignore --sort modified "$MT/d1" "$MT/d2"
check_exact sort_modified_explicit_files --files --no-ignore --sort modified "$MT/f2" "$MT/f1"
# birth times cannot be set with touch; create sequentially and compare exact
CT="$TMPDIR_LOCAL/ct"
mkdir -p "$CT"
for n in 1 2 3; do printf x > "$CT/c$n"; sleep 0.02; done
check_exact sort_created --files --no-ignore --sort created "$CT"
check_exact sortr_created --files --no-ignore --sortr created "$CT"

echo "== weird names (spaces, unicode, newline, non-UTF8) and special files =="
WEIRD="$TMPDIR_LOCAL/weird"
mkdir -p "$WEIRD/sub dir" "$WEIRD/.hdir"
printf a > "$WEIRD/café.txt"
printf b > "$WEIRD/with space.txt"
printf c > "$WEIRD/line
break.txt"
printf d > "$WEIRD/$(printf 'bad\xffname.txt')"
printf e > "$WEIRD/sub dir/x.md"
printf f > "$WEIRD/.hdir/h.txt"
printf g > "$WEIRD/.hidden.md"
ln -s "café.txt" "$WEIRD/link.txt"
mkfifo "$WEIRD/pipe" 2>/dev/null || true
check_exact weird_path --files --no-ignore --sort path "$WEIRD"
check_exact weird_null --files --no-ignore --sort path -0 "$WEIRD"
check_exact weird_hidden --files --no-ignore --sort path --hidden "$WEIRD"
check_exact weird_type --files --no-ignore --sort path -t md "$WEIRD"
check_exact weird_glob --files --no-ignore --sort path -g '*.txt' "$WEIRD"
check_exact weird_follow_type --files --no-ignore --sort path -L -t md "$WEIRD"

echo "== empty directory and unreadable entries =="
EMPTY="$TMPDIR_LOCAL/empty"
mkdir -p "$EMPTY"
check_exact empty_dir --files --no-ignore "$EMPTY"
if [ "$(id -u)" != "0" ]; then
    NOP="$TMPDIR_LOCAL/noperm"
    mkdir -p "$NOP/sub/noperm"
    printf x > "$NOP/sub/ok.txt"
    chmod 000 "$NOP/sub/noperm"
    check_exact unreadable_subdir --files --no-ignore "$NOP"
    check_exact unreadable_subdir_no_messages --files --no-ignore --no-messages "$NOP"
    chmod 755 "$NOP/sub/noperm"
    chmod 000 "$NOP/sub"
    check_exact unreadable_root --files --no-ignore "$NOP/sub"
    chmod 755 "$NOP/sub"
else
    echo "skip unreadable-entry cases: running as root"
fi

echo "== arena spill (many entries, long names) and deep trees =="
MANY="$TMPDIR_LOCAL/many"
mkdir -p "$MANY"
for i in $(seq 1 400); do
    printf 'needle_token\n' > "$MANY/long_entry_name_${i}_abcdefghijklmnopqrstuvwxyz.txt"
    touch -d "@$((1600000000 + i))" "$MANY/long_entry_name_${i}_abcdefghijklmnopqrstuvwxyz.txt"
done
check_exact many_entries_files --files --no-ignore --sort path "$MANY"
check_exact many_entries_search needle_token --no-ignore --sort path "$MANY"
check_exact many_entries_sorted_modified --files --no-ignore --sort modified "$MANY"
check_exact many_entries_glob --files --no-ignore --sort path -g '*.txt' "$MANY"
DEEP="$TMPDIR_LOCAL/deep"
p="$DEEP"
for d in $(seq 1 60); do p="$p/dir$d"; done
mkdir -p "$p"
printf 'needle_token\n' > "$p/leaf.txt"
check_exact deep_tree_files --files --no-ignore --sort path "$DEEP"
check_exact deep_tree_search needle_token --no-ignore --sort path "$DEEP"

echo "Differential walk tests: $pass passed, $fail failed"
if [ "$fail" -ne 0 ]; then exit 1; fi
echo "PASS: test_walk"
