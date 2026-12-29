#!/usr/bin/env python3
"""Generate CLI docs/completions source from doc/rg-flag-matrix.md.

Outputs embedded text used by the binary's --help and --generate=KIND flags:
  help, man, complete-bash, complete-zsh, complete-fish, complete-powershell

The generated IDEKA source (src/cli/generated_docs.idk) is committed; run this
script after editing the flag matrix. `--check` verifies the checked-in file is
in sync with the matrix (used by scripts/test.sh and scripts/release.sh).
"""

import argparse
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MATRIX = os.path.join(ROOT, "doc", "rg-flag-matrix.md")
OUT = os.path.join(ROOT, "src", "cli", "generated_docs.idk")

VERSION = "1.0.0"
COMPAT = "14.1.0"
RELEASE_DATE = "2026-12-29"
BIN_NAME = "rg"

# Enum-valued flags offered by the shell completions.
VALUE_CHOICES = {
    "color": ["always", "auto", "never", "ansi"],
    "sort": ["none", "path", "modified", "accessed", "created"],
    "sortr": ["none", "path", "modified", "accessed", "created"],
    "engine": ["default", "pcre2", "auto"],
    "generate": ["man", "complete-bash", "complete-zsh", "complete-fish",
                 "complete-powershell"],
    "hyperlink-format": ["default", "none", "file", "grep+", "kitty",
                         "macvim", "textmate", "vscode", "vscode-insiders",
                         "vscodium"],
}


def parse_row(spec_cell, shape_cell, desc_cell):
    m = re.match(r"^`([^`]+)`$", spec_cell.strip())
    if not m:
        raise ValueError("bad flag cell: %r" % spec_cell)
    inner = m.group(1)
    short = None
    short_arg = None
    long = None
    long_arg = None
    for part in [p.strip() for p in inner.split(", ") if p.strip()]:
        if part.startswith("--"):
            name = part[2:]
            if "=" in name:
                name, arg = name.split("=", 1)
            else:
                arg = None
            long = name
            long_arg = arg
        elif part.startswith("-"):
            tok = part[1:]
            short = tok[0]
            rest = tok[1:].strip()
            if rest:
                short_arg = rest
        else:
            raise ValueError("bad flag part %r in %r" % (part, spec_cell))
    takes_value = shape_cell.strip().lower().startswith("value")
    placeholder = long_arg or short_arg or ("VALUE" if takes_value else None)
    return {
        "short": short,
        "short_arg": short_arg,
        "long": long,
        "long_arg": long_arg,
        "takes_value": takes_value,
        "placeholder": placeholder,
        "desc": desc_cell.strip(),
    }


def parse_matrix(path):
    flags = []
    with open(path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.startswith("| `"):
                continue
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 3:
                raise ValueError("%s:%d: expected 5 columns" % (path, lineno))
            flags.append(parse_row(cells[0], cells[1], cells[2]))
    if not flags:
        raise ValueError("no flags parsed from %s" % path)
    return flags


def render_help(flags):
    version_line = "ideka-rg %s (ripgrep %s compatible)" % (VERSION, COMPAT)
    lines = [
        version_line,
        "",
        "USAGE:",
        "    rg [OPTIONS] PATTERN [PATH ...]",
        "    rg [OPTIONS] -e PATTERN ... [PATH ...]",
        "    rg [OPTIONS] -f PATTERNFILE ... [PATH ...]",
        "    rg [OPTIONS] --files [PATH ...]",
        "    rg [OPTIONS] --type-list",
        "    rg [OPTIONS] --generate=KIND",
        "    command | rg [OPTIONS] PATTERN",
        "    rg [OPTIONS] --help",
        "    rg [OPTIONS] --version",
        "",
        "POSITIONAL ARGUMENTS:",
        "    <PATTERN>",
        "        A regular expression used for searching. To match a pattern",
        "        beginning with a dash, use the -e/--regexp flag.",
        "    <PATH>...",
        "        A file or directory to search. Directories are searched",
        "        recursively. File paths override glob and ignore rules.",
        "",
        "OPTIONS:",
    ]
    synopsis = []
    for f in flags:
        parts = []
        if f["short"] is not None:
            p = "-" + f["short"]
            if f["short_arg"]:
                p += " " + f["short_arg"]
            parts.append(p)
        if f["long"] is not None:
            p = "--" + f["long"]
            if f["long_arg"]:
                p += "=" + f["long_arg"]
            parts.append(p)
        synopsis.append(", ".join(parts))
    width = min(max(len(s) for s in synopsis), 38)
    for flag, syn in zip(flags, synopsis):
        if len(syn) > width:
            lines.append("    " + syn)
            lines.append(" " * 8 + flag["desc"])
        else:
            lines.append("    " + syn.ljust(width) + "  " + flag["desc"])
    lines.append("")
    lines.append("For more details see rg(1), --help, or doc/usage.md.")
    return "\n".join(lines) + "\n"


def roff_escape(text):
    # Literal backslashes must be escaped for groff/troff.
    return text.replace("\\", "\\e")


def roff_flag_parts(flag):
    parts = []
    if flag["short"] is not None:
        p = "\\fB\\-" + flag["short"] + "\\fP"
        if flag["short_arg"]:
            p += " \\fI" + roff_escape(flag["short_arg"]) + "\\fP"
        parts.append(p)
    if flag["long"] is not None:
        p = "\\fB\\-\\-" + roff_escape(flag["long"]) + "\\fP"
        if flag["long_arg"]:
            p += "=\\fI" + roff_escape(flag["long_arg"]) + "\\fP"
        parts.append(p)
    return ", ".join(parts)


def render_man(flags):
    lines = [
        '.TH RG 1 %s "rg %s" "User Commands"' % (RELEASE_DATE, VERSION),
        ".SH NAME",
        "rg \\- recursively search the current directory for lines matching a pattern",
        ".SH SYNOPSIS",
        ".B rg",
        "[\\fIOPTIONS\\fP] \\fIPATTERN\\fP [\\fIPATH\\fP...]",
        ".br",
        ".B rg",
        "[\\fIOPTIONS\\fP] \\fB\\-e\\fP \\fIPATTERN\\fP... [\\fIPATH\\fP...]",
        ".SH DESCRIPTION",
        ".B rg",
        "(ideka-rg %s, ripgrep %s compatible) recursively searches the current" % (VERSION, COMPAT),
        "directory for lines matching a regular expression pattern. By default it",
        "respects gitignore rules and skips hidden files and binary files.",
        "Use",
        ".B \\-h",
        "for short descriptions and",
        ".B \\-\\-help",
        "for the full option list.",
        ".SH OPTIONS",
    ]
    for f in flags:
        lines.append(".TP")
        lines.append(roff_flag_parts(f))
        desc = roff_escape(f["desc"])
        if desc.startswith(".") or desc.startswith("'"):
            desc = "\\&" + desc
        lines.append(desc)
    lines += [
        ".SH ENVIRONMENT",
        ".TP",
        ".B RIPGREP_CONFIG_PATH",
        "Path to a configuration file containing one command-line argument per",
        "line. Blank lines and lines starting with # are ignored. Flags on the",
        "command line override config-file flags.",
        ".SH \"EXIT STATUS\"",
        "0 if a match was found, 1 if no match was found, 2 on error.",
        ".SH SEE ALSO",
        "grep(1), gitignore(5), ripgrep(1)",
        ".SH AUTHORS",
        "ideka-rg contributors (ripgrep-compatible reimplementation in IDEKA).",
    ]
    return "\n".join(lines) + "\n"


def render_complete_bash(flags):
    opts = []
    value_cases = []
    for f in flags:
        if f["short"] is not None:
            opts.append("-" + f["short"])
        if f["long"] is not None:
            opts.append("--" + f["long"])
        names = []
        if f["short"] is not None:
            names.append("-" + f["short"])
        if f["long"] is not None:
            names.append("--" + f["long"])
        if f["takes_value"]:
            choices = VALUE_CHOICES.get(f["long"])
            if choices:
                value_cases.append((names, " ".join(choices), False))
            else:
                value_cases.append((names, None, True))
    lines = [
        "# bash completion for rg (ideka-rg)",
        "# Generated by scripts/gen_cli_docs.py from doc/rg-flag-matrix.md.",
        "_rg() {",
        "    local cur prev",
        '    COMPREPLY=()',
        '    cur="${COMP_WORDS[COMP_CWORD]}"',
        '    prev="${COMP_WORDS[COMP_CWORD-1]}"',
        "",
        '    case "${prev}" in',
    ]
    for names, choices, files in value_cases:
        pat = "|".join(names)
        lines.append("        %s)" % pat)
        if files:
            lines.append('            COMPREPLY=( $(compgen -f -- "${cur}") )')
        else:
            lines.append('            COMPREPLY=( $(compgen -W "%s" -- "${cur}") )' % choices)
        lines.append("            return 0")
        lines.append("            ;;")
    lines += [
        "    esac",
        "",
        '    if [[ "${cur}" == -* ]]; then',
        '        COMPREPLY=( $(compgen -W "%s" -- "${cur}") )' % " ".join(opts),
        "        return 0",
        "    fi",
        '    COMPREPLY=( $(compgen -f -- "${cur}") )',
        "    return 0",
        "}",
        "",
        "complete -F _rg -o bashdefault -o default rg",
    ]
    return "\n".join(lines) + "\n"


def zsh_sanitize(desc):
    desc = desc.replace("\\", "\\\\")
    desc = re.sub(r"[\[\]':`]", " ", desc)
    desc = re.sub(r"\s+", " ", desc).strip()
    return desc


def render_complete_zsh(flags):
    specs = []
    for f in flags:
        desc = zsh_sanitize(f["desc"])
        if f["short"] is not None:
            if f["takes_value"]:
                specs.append("'-%s[%s]:value:_files'" % (f["short"], desc))
            else:
                specs.append("'-%s[%s]'" % (f["short"], desc))
        if f["long"] is not None:
            if f["takes_value"]:
                specs.append("'--%s=[%s]:value:_files'" % (f["long"], desc))
            else:
                specs.append("'--%s[%s]'" % (f["long"], desc))
    lines = [
        "#compdef rg",
        "#",
        "# zsh completion for rg (ideka-rg)",
        "# Generated by scripts/gen_cli_docs.py from doc/rg-flag-matrix.md.",
        "",
        "_rg() {",
        "    _arguments -s -S \\",
    ]
    for i, spec in enumerate(specs):
        cont = " \\" if i + 1 < len(specs) else " \\"
        lines.append("        " + spec + cont)
    lines += [
        "        '*:path:_files'",
        "}",
        "",
        '_rg "$@"',
    ]
    return "\n".join(lines) + "\n"


def fish_escape(desc):
    return desc.replace("\\", "\\\\").replace("'", "\\'")


def render_complete_fish(flags):
    lines = [
        "# fish completion for rg (ideka-rg)",
        "# Generated by scripts/gen_cli_docs.py from doc/rg-flag-matrix.md.",
    ]
    for f in flags:
        parts = ["complete -c rg"]
        if f["short"] is not None:
            parts.append("-s " + f["short"])
        if f["long"] is not None:
            parts.append("-l " + f["long"])
        parts.append("-d '" + fish_escape(f["desc"]) + "'")
        if f["takes_value"]:
            choices = VALUE_CHOICES.get(f["long"])
            if choices:
                parts.append("-r -f -a '%s'" % " ".join(choices))
            else:
                parts.append("-r -f")
        lines.append(" ".join(parts))
    return "\n".join(lines) + "\n"


def ps_escape(s):
    return s.replace("'", "''")


def render_complete_powershell(flags):
    lines = [
        "# PowerShell completion for rg (ideka-rg)",
        "# Generated by scripts/gen_cli_docs.py from doc/rg-flag-matrix.md.",
        "Register-ArgumentCompleter -Native -CommandName rg -ScriptBlock {",
        "    param($wordToComplete, $commandAst, $cursorPosition)",
        "    $opts = @(",
    ]
    entries = []
    for f in flags:
        if f["long"] is not None:
            entries.append(("--" + f["long"], f["desc"]))
        if f["short"] is not None:
            entries.append(("-" + f["short"], f["desc"]))
    for i, (name, desc) in enumerate(entries):
        comma = "," if i + 1 < len(entries) else ""
        lines.append("        @('%s', '%s')%s" % (ps_escape(name), ps_escape(desc), comma))
    lines += [
        "    )",
        "    $opts | Where-Object { $_[0] -like \"$wordToComplete*\" } | ForEach-Object {",
        "        [System.Management.Automation.CompletionResult]::new($_[0], $_[0], 'ParameterName', $_[1])",
        "    }",
        "}",
    ]
    return "\n".join(lines) + "\n"


def idk_escape(text):
    out = []
    for ch in text:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            raise ValueError("unsupported control byte %r in generated text" % ch)
        else:
            out.append(ch)
    return "".join(out)


DOCS = ("help", "man", "complete-bash", "complete-zsh", "complete-fish",
        "complete-powershell")


def generate_source(flags):
    rendered = {
        "help": render_help(flags),
        "man": render_man(flags),
        "complete-bash": render_complete_bash(flags),
        "complete-zsh": render_complete_zsh(flags),
        "complete-fish": render_complete_fish(flags),
        "complete-powershell": render_complete_powershell(flags),
    }
    fn_names = {
        "help": "gd_print_help",
        "man": "gd_print_man",
        "complete-bash": "gd_print_bash",
        "complete-zsh": "gd_print_zsh",
        "complete-fish": "gd_print_fish",
        "complete-powershell": "gd_print_powershell",
    }
    out = [
        "// Generated by scripts/gen_cli_docs.py from doc/rg-flag-matrix.md.",
        "// Do not edit by hand; run: python3 scripts/gen_cli_docs.py",
        "// Text is emitted for --help and --generate=KIND.",
        "",
        "#ifndef IDEKA_RG_GENERATED_DOCS",
        "#def IDEKA_RG_GENERATED_DOCS 1;",
        "",
        "#import <standard.idk>;",
        "",
        "extern",
        "{",
        "    def !!",
        "        write(int, void*, size_t) -> long;",
        "};",
        "",
        "namespace rggendocs",
        "{",
        "    def gd_write(byte* s, int n) -> void",
        "    {",
        "        int off = 0;",
        "        long r;",
        "        while (off < n)",
        "        {",
        "            r = write(1, s + off, (size_t)(n - off));",
        "            if (r <= 0) { return; };",
        "            off = off + (int)r;",
        "        };",
        "    };",
        "",
    ]
    for kind in DOCS:
        text = rendered[kind]
        encoded = text.encode("utf-8")
        if b"\x00" in encoded:
            raise ValueError("NUL byte in generated %s" % kind)
        literal = idk_escape(text)
        out.append("    def %s() -> void" % fn_names[kind])
        out.append("    {")
        # Split long literals into chunks to keep individual string literals
        # and assembly lines manageable for the IDEKA compiler. Split on
        # characters, then measure the UTF-8 byte length of each chunk.
        chunks = []
        cur = []
        cur_bytes = 0
        for ch in text:
            cb = len(ch.encode("utf-8"))
            if cur and cur_bytes + cb > 3500:
                chunks.append("".join(cur))
                cur = []
                cur_bytes = 0
            cur.append(ch)
            cur_bytes += cb
        if cur:
            chunks.append("".join(cur))
        for chunk_text in chunks:
            nbytes = len(chunk_text.encode("utf-8"))
            out.append('        gd_write("%s", %d);' % (idk_escape(chunk_text), nbytes))
        out.append("    };")
        out.append("")
    out.append("};")
    out.append("#endif;")
    out.append("")
    return "\n".join(out), rendered


def all_outputs(flags):
    _, rendered = generate_source(flags)
    return rendered


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--check", action="store_true",
                    help="verify checked-in generated source is in sync")
    ap.add_argument("--print", metavar="KIND",
                    choices=DOCS, help="print a generated document to stdout")
    args = ap.parse_args()
    flags = parse_matrix(MATRIX)
    source, rendered = generate_source(flags)
    if args.print:
        sys.stdout.write(rendered[args.print])
        return 0
    if args.check:
        if not os.path.exists(OUT):
            print("gen_cli_docs: missing %s" % OUT, file=sys.stderr)
            return 1
        with open(OUT, "r", encoding="utf-8") as f:
            current = f.read()
        if current != source:
            print("gen_cli_docs: %s is out of date; run "
                  "`python3 scripts/gen_cli_docs.py`" % OUT, file=sys.stderr)
            return 1
        print("gen_cli_docs: %s in sync with flag matrix" % os.path.relpath(OUT, ROOT))
        return 0
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(source)
    print("wrote %s (%d bytes)" % (os.path.relpath(OUT, ROOT), len(source)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
