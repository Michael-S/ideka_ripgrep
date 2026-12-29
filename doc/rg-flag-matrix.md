# ripgrep 14.1.0 Flag Matrix

Source: `/usr/bin/rg --help` (104 documented option headers). Short-form and
`--no-*` overrides are covered by the parser's generic negation handling.
Columns: Flag | Argument shape | Default / notes | Conflicts / precedence | Owning step.

## Global precedence rules

- `RIPGREP_CONFIG_PATH` is read first, one argument per line (blank lines and
  `#` comment lines skipped), then `argv` is parsed; later occurrences win, so
  command-line flags override config-file flags.
- Boolean flags have hidden `--no-<flag>` counterparts (e.g. `--no-ignore`,
  `--no-heading`); the last of `--flag`/`--no-flag` wins. `--no-color` is NOT a
  valid negation of `--color` because `--color` takes a value; use `--color=never`.
- Case options `-s`, `-i`, `-S` share one mode; the last one wins.
- `--` terminates option parsing; every later token is positional.
- `-e/--regexp` and `-f/--file` make all positional arguments paths; otherwise
  the first positional is the pattern unless an action flag (`--files`,
  `--type-list`, `--help`, `--version`, `--generate`, `--pcre2-version`) is set.
- `-u/--unrestricted` is cumulative: `-u` clears ignore rules, `-uu` also shows
  hidden files, `-uuu` also searches binary files (per rg help semantics).
- Short flags may be clustered (`-in`) and value-taking shorts accept an
  attached value (`-m5`, `-g*.rs`) or the next token.

| Flag | Argument shape | Default / notes | Conflicts / precedence | Owning step |
|---|---|---|---|---|
| `-e PATTERN, --regexp=PATTERN` | value (short form takes next arg); value (=VALUE) | A pattern to search for. | last occurrence wins; see precedence rules | 07 |
| `-f PATTERNFILE, --file=PATTERNFILE` | value (short form takes next arg); value (=VALUE) | Search for patterns from the given file, with one pattern per line. | last occurrence wins; see precedence rules | 07 |
| `--pre=COMMAND` | value (=VALUE) | This overrides the -z/--search-zip flag. | last occurrence wins; see precedence rules | 12 |
| `--pre-glob=GLOB` | value (=VALUE) | This flag works in conjunction with the --pre flag. | last occurrence wins; see precedence rules | 12 |
| `-z, --search-zip` | no value | If the required binaries are not found, then ripgrep will not emit an error messages by default. | last occurrence wins; see precedence rules | 12 |
| `-s, --case-sensitive` | no value | This is the default mode. | last occurrence wins; see precedence rules | 07 |
| `--crlf` | no value | When using the default regex engine, CRLF support can also be enabled inside the pattern with the R flag. | last occurrence wins; see precedence rules | 06 |
| `--dfa-size-limit=NUM+SUFFIX?` | value (=VALUE) | The default limit is something generous for any single pattern or for many smallish patterns. | last occurrence wins; see precedence rules | 07 |
| `-E ENCODING, --encoding=ENCODING` | value (short form takes next arg); value (=VALUE) | The default value is auto, which will cause ripgrep to do a best effort automatic detection of encoding on a per-file basis. | last occurrence wins; see precedence rules | 11 |
| `--engine=ENGINE` | value (=VALUE) | Accepted values are default, pcre2, or auto. | last occurrence wins; see precedence rules | 07 |
| `-F, --fixed-strings` | no value | Treat all patterns as literals instead of as regular expressions. | last occurrence wins; see precedence rules | 07 |
| `-i, --ignore-case` | no value | The case insensitivity rules used by ripgrep's default regex engine conform to Unicode's "simple" case folding rules. | last occurrence wins; see precedence rules | 07 |
| `-v, --invert-match` | no value | This flag inverts matching. | last occurrence wins; see precedence rules | 07 |
| `-x, --line-regexp` | no value | This overrides the -w/--word-regexp flag. | last occurrence wins; see precedence rules | 07 |
| `-m NUM, --max-count=NUM` | value (short form takes next arg); value (=VALUE) | Limit the number of matching lines per file searched to NUM. | last occurrence wins; see precedence rules | 09 |
| `--mmap` | no value | This is enabled by default when ripgrep thinks it will be faster. | last occurrence wins; see precedence rules | 06 |
| `-U, --multiline` | no value | For example, when multiline mode is not enabled (the default), then the regex \p{any} will match any Unicode codepoint other than \n. | last occurrence wins; see precedence rules | 07 |
| `--multiline-dotall` | no value | By default, multiline mode runs without "dot all" mode enabled. | last occurrence wins; see precedence rules | 07 |
| `--no-unicode` | no value | By default, ripgrep will enable "Unicode mode" in all of its regexes. | last occurrence wins; see precedence rules | 07 |
| `--null-data` | no value | Enabling this flag causes ripgrep to use NUL as a line terminator instead of the default of \n. | last occurrence wins; see precedence rules | 06 |
| `-P, --pcre2` | no value | When this flag is present, ripgrep will use the PCRE2 regex engine instead of its default regex engine. | last occurrence wins; see precedence rules | 08 |
| `--regex-size-limit=NUM+SUFFIX?` | value (=VALUE) | The default limit is generous enough that most reasonable patterns (or even a small number of them) should fit. | last occurrence wins; see precedence rules | 07 |
| `-S, --smart-case` | no value | This overrides the -s/--case-sensitive and -i/--ignore-case flags. | last occurrence wins; see precedence rules | 07 |
| `--stop-on-nonmatch` | no value | This overrides the -U/--multiline flag. | last occurrence wins; see precedence rules | 09 |
| `-a, --text` | no value | This flag overrides the --binary flag. | last occurrence wins; see precedence rules | 06 |
| `-j NUM, --threads=NUM` | value (short form takes next arg); value (=VALUE) | A value of 0 (which is the default) causes ripgrep to choose the thread count using heuristics. | last occurrence wins; see precedence rules | 14 |
| `-w, --word-regexp` | no value | This overrides the -x/--line-regexp flag. | last occurrence wins; see precedence rules | 07 |
| `--auto-hybrid-regex` | no value | As an example of how this flag might behave, ripgrep will attempt to use its default finite automata based regex engine whenever the pattern can be successfully compiled with th... | last occurrence wins; see precedence rules | 07 |
| `--no-pcre2-unicode` | no value | Note that Unicode mode is enabled by default. | last occurrence wins; see precedence rules | 08 |
| `--binary` | no value | By default, ripgrep attempts to automatically skip binary files in order to improve the relevance of results and make the search faster. | last occurrence wins; see precedence rules | 06 |
| `-L, --follow` | no value | This behavior is disabled by default. | last occurrence wins; see precedence rules | 04 |
| `-g GLOB, --glob=GLOB` | value (short form takes next arg); value (=VALUE) | This always overrides any other ignore logic. | last occurrence wins; see precedence rules | 04 |
| `--glob-case-insensitive` | no value | Process all glob patterns given with the -g/--glob flag case insensitively. | last occurrence wins; see precedence rules | 04 |
| `-., --hidden` | no value | By default, hidden files and directories are skipped. | last occurrence wins; see precedence rules | 04 |
| `--iglob=GLOB` | value (=VALUE) | This always overrides any other ignore logic. | last occurrence wins; see precedence rules | 04 |
| `--ignore-file=PATH` | value (=VALUE) | When specifying multiple ignore files, earlier files have lower precedence than later files. | last occurrence wins; see precedence rules | 05 |
| `--ignore-file-case-insensitive` | no value | Process ignore files (.gitignore, .ignore, etc.) case insensitively. | last occurrence wins; see precedence rules | 05 |
| `-d NUM, --max-depth=NUM` | value (short form takes next arg); value (=VALUE) | This flag limits the depth of directory traversal to NUM levels beyond the paths given. | last occurrence wins; see precedence rules | 04 |
| `--max-filesize=NUM+SUFFIX?` | value (=VALUE) | Ignore files larger than NUM in size. | last occurrence wins; see precedence rules | 04 |
| `--no-ignore` | no value | When set, ignore files such as .gitignore, .ignore and .rgignore will not be respected. | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-dot` | no value | Don't respect filter rules from .ignore or .rgignore files. | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-exclude` | no value | Don't respect filter rules from files that are manually configured for the repository. | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-files` | no value | When set, any --ignore-file flags, even ones that come after this flag, are ignored. | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-global` | no value | Don't respect filter rules from ignore files that come from "global" sources such as git's core.excludesFile configuration option (which defaults to $HOME/.config/git/ignore). | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-parent` | no value | By default, ripgrep will ascend the parent directories of the current working directory to look for any applicable ignore files that should be applied. | last occurrence wins; see precedence rules | 05 |
| `--no-ignore-vcs` | no value | By default, ripgrep respects git's ignore rules for automatic filtering. | last occurrence wins; see precedence rules | 05 |
| `--no-require-git` | no value | By default, ripgrep will only respect filter rules from source control ignore files when ripgrep detects that the search is executed inside a source control repository. | last occurrence wins; see precedence rules | 05 |
| `--one-file-system` | no value | When enabled, ripgrep will not cross file system boundaries relative to where the search started from. | last occurrence wins; see precedence rules | 04 |
| `-t TYPE, --type=TYPE` | value (short form takes next arg); value (=VALUE) | Note that this flag has lower precedence than both the -g/--glob flag and any rules found in ignore files. | last occurrence wins; see precedence rules | 04 |
| `-T TYPE, --type-not=TYPE` | value (short form takes next arg); value (=VALUE) | Do not search files matching TYPE. | last occurrence wins; see precedence rules | 04 |
| `--type-add=TYPESPEC` | value (=VALUE) | This flag adds a new glob for a particular file type. | last occurrence wins; see precedence rules | 04 |
| `--type-clear=TYPE` | value (=VALUE) | Clear the file type globs previously defined for TYPE. | last occurrence wins; see precedence rules | 04 |
| `-u, --unrestricted` | no value | This flag reduces the level of "smart" filtering. | last occurrence wins; see precedence rules | 05 |
| `-A NUM, --after-context=NUM` | value (short form takes next arg); value (=VALUE) | This overrides the --passthru flag and partially overrides the -C/--context flag. | last occurrence wins; see precedence rules | 10 |
| `-B NUM, --before-context=NUM` | value (short form takes next arg); value (=VALUE) | This overrides the --passthru flag and partially overrides the -C/--context flag. | last occurrence wins; see precedence rules | 10 |
| `--block-buffered` | no value | This is the default when ripgrep's stdout is redirected to a pipeline or a file. | last occurrence wins; see precedence rules | 10 |
| `-b, --byte-offset` | no value | Print the 0-based byte offset within the input file before each line of output. | last occurrence wins; see precedence rules | 10 |
| `--color=WHEN` | value (=VALUE) | The default setting is auto, which means ripgrep will try to guess when to use colors. | last occurrence wins; see precedence rules | 10 |
| `--colors=COLOR_SPEC` | value (=VALUE) | This flag specifies color settings for use in the output. | last occurrence wins; see precedence rules | 10 |
| `--column` | no value | Show column numbers (1-based). | last occurrence wins; see precedence rules | 10 |
| `-C NUM, --context=NUM` | value (short form takes next arg); value (=VALUE) | This overrides the --passthru flag. | last occurrence wins; see precedence rules | 10 |
| `--context-separator=SEPARATOR` | value (=VALUE) | The default value is --. | last occurrence wins; see precedence rules | 10 |
| `--field-context-separator=SEPARATOR` | value (=VALUE) | The - character is the default value. | last occurrence wins; see precedence rules | 10 |
| `--field-match-separator=SEPARATOR` | value (=VALUE) | The : character is the default value. | last occurrence wins; see precedence rules | 10 |
| `--heading` | no value | This is the default mode when printing to a tty. | last occurrence wins; see precedence rules | 10 |
| `-h, --help` | no value | This flag prints the help output for ripgrep. | last occurrence wins; see precedence rules | 16 |
| `--hostname-bin=COMMAND` | value (=VALUE) | When not set (the default, or the empty string), ripgrep will try to automatically detect your system's hostname. | last occurrence wins; see precedence rules | 10 |
| `--hyperlink-format=FORMAT` | value (=VALUE) | Alternatively, a format string may correspond to one of the following aliases: default, none, file, grep+, kitty, macvim, textmate, vscode, vscode-insiders, vscodium. | last occurrence wins; see precedence rules | 10 |
| `--include-zero` | no value | This is disabled by default but can be enabled to make ripgrep behave more like grep. | last occurrence wins; see precedence rules | 09 |
| `--line-buffered` | no value | This is the default when ripgrep's stdout is connected to a tty, but otherwise, ripgrep will use block buffering, which is typically faster. | last occurrence wins; see precedence rules | 10 |
| `-n, --line-number` | no value | This is enabled by default when stdout is connected to a tty. | last occurrence wins; see precedence rules | 10 |
| `-N, --no-line-number` | no value | Line numbers are off by default when stdout is not connected to a tty. | last occurrence wins; see precedence rules | 10 |
| `-M NUM, --max-columns=NUM` | value (short form takes next arg); value (=VALUE) | When given, ripgrep will omit lines longer than this limit in bytes. | last occurrence wins; see precedence rules | 10 |
| `--max-columns-preview` | no value | When the -M/--max-columns flag is used, ripgrep will by default completely replace any line that is too long with a message indicating that a matching line was removed. | last occurrence wins; see precedence rules | 10 |
| `-0, --null` | no value | Whenever a file path is printed, follow it with a NUL byte. | last occurrence wins; see precedence rules | 10 |
| `-o, --only-matching` | no value | Print only the matched (non-empty) parts of a matching line, with each such part on a separate output line. | last occurrence wins; see precedence rules | 10 |
| `--path-separator=SEPARATOR` | value (=VALUE) | This defaults to your platform's path separator, which is / on Unix and \ on Windows. | last occurrence wins; see precedence rules | 10 |
| `--passthru` | no value | This overrides the -C/--context, -A/--after-context and -B/--before-context flags. | last occurrence wins; see precedence rules | 09 |
| `-p, --pretty` | no value | This is a convenience alias for --color=always --heading --line-number. | last occurrence wins; see precedence rules | 10 |
| `-q, --quiet` | no value | Do not print anything to stdout. | last occurrence wins; see precedence rules | 09 |
| `-r REPLACEMENT, --replace=REPLACEMENT` | value (short form takes next arg); value (=VALUE) | Note that the replacement by default replaces each match, and not the entire line. | last occurrence wins; see precedence rules | 13 |
| `--sort=SORTBY` | value (=VALUE) | The possible values for this flag are: none: (Default) Do not sort results. | last occurrence wins; see precedence rules | 10 |
| `--sortr=SORTBY` | value (=VALUE) | The possible values for this flag are: none: (Default) Do not sort results. | last occurrence wins; see precedence rules | 10 |
| `--trim` | no value | When set, all ASCII whitespace at the beginning of each line printed will be removed. | last occurrence wins; see precedence rules | 10 |
| `--vimgrep` | no value | This flag instructs ripgrep to print results with every match on its own line, including line numbers and column numbers. | last occurrence wins; see precedence rules | 10 |
| `-H, --with-filename` | no value | This is the default when more than one file is searched. | last occurrence wins; see precedence rules | 10 |
| `-I, --no-filename` | no value | This is the default when ripgrep is explicitly instructed to search one file or stdin. | last occurrence wins; see precedence rules | 10 |
| `--sort-files` | no value | This flag overrides --sort and --sortr. | last occurrence wins; see precedence rules | 04 |
| `-c, --count` | no value | This overrides the --count-matches flag. | last occurrence wins; see precedence rules | 09 |
| `--count-matches` | no value | This overrides the -c/--count flag. | last occurrence wins; see precedence rules | 09 |
| `-l, --files-with-matches` | no value | This overrides --files-without-match. | last occurrence wins; see precedence rules | 09 |
| `--files-without-match` | no value | This overrides -l/--files-with-matches. | last occurrence wins; see precedence rules | 09 |
| `--json` | no value | Enable printing results in a JSON Lines format. | last occurrence wins; see precedence rules | 13 |
| `--debug` | no value | Show debug messages. | last occurrence wins; see precedence rules | 10 |
| `--no-ignore-messages` | no value | By default, error messages are printed to stderr. | last occurrence wins; see precedence rules | 05 |
| `--no-messages` | no value | This flag suppresses some error messages. | last occurrence wins; see precedence rules | 03 |
| `--stats` | no value | When enabled, ripgrep will print aggregate statistics about the search. | last occurrence wins; see precedence rules | 10 |
| `--trace` | no value | Show trace messages. | last occurrence wins; see precedence rules | 10 |
| `--files` | no value | This overrides --type-list. | last occurrence wins; see precedence rules | 04 |
| `--generate=KIND` | value (=VALUE) | This flag instructs ripgrep to generate some special kind of output identified by KIND and then quit without searching. | last occurrence wins; see precedence rules | 16 |
| `--no-config` | no value | When set, ripgrep will never read configuration files. | last occurrence wins; see precedence rules | 03 |
| `--pcre2-version` | no value | When this flag is present, ripgrep will print the version of PCRE2 in use, along with other information, and then exit. | last occurrence wins; see precedence rules | 08 |
| `--type-list` | no value | Show all supported file types and their corresponding globs. | last occurrence wins; see precedence rules | 04 |
| `-V, --version` | no value | This flag prints ripgrep's version. | last occurrence wins; see precedence rules | 16 |
