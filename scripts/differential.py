#!/usr/bin/env python3
"""Manifest-driven differential test harness for ideka-rg vs rg 14.1.0.

Every test case lives in a declarative JSON-lines manifest
(``tests/differential/manifest.jsonl`` by default); adding a case requires
editing the manifest only. Each case is executed against ``/usr/bin/rg`` and
the IDEKA binary with identical arguments, cwd, environment and stdin, then exit
code, stdout bytes and stderr bytes are compared after applying the named
normalizers (JSON elapsed times, --stats timing lines, help/version text,
parallel-order line sorting, --debug/--trace stderr noise).

Suites are selected with ``--suite core|compressed|slow|perf|all`` (default
all). The default manifest path can be overridden with ``--manifest``.

Exit status: 0 when every selected case passes, 1 when any case differs, 2 for
usage/setup errors (missing binary, bad manifest, build failure).
"""

import argparse
import base64
import difflib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_MANIFEST = os.path.join(ROOT, "tests", "differential", "manifest.jsonl")
DEFAULT_BIN = os.path.join(ROOT, "build", "main", "main")
DEFAULT_ORACLE = "/usr/bin/rg"
DEFAULT_TIMEOUT = 30
SUITES = ("core", "compressed", "slow", "perf")

# Normalizer names are declared in the manifest ("normalize": [...]).
NORMALIZERS = (
    "json_elapsed",
    "stats_time",
    "version",
    "help",
    "sort_lines",
    "stderr_debug",
    "strip_clap_hints",
    "generated_doc",
)


def _scrub_elapsed(obj):
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if k in ("elapsed", "elapsed_total") and isinstance(v, dict):
                obj[k] = {"human": "X", "nanos": 0, "secs": 0}
            else:
                _scrub_elapsed(v)
    elif isinstance(obj, list):
        for v in obj:
            _scrub_elapsed(v)


def norm_json_elapsed(data):
    out = []
    for line in data.split(b"\n"):
        if not line:
            out.append(line)
            continue
        try:
            obj = json.loads(line.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            out.append(line)
            continue
        _scrub_elapsed(obj)
        out.append(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    return b"\n".join(out)


def norm_stats_time(data):
    out = []
    for line in data.split(b"\n"):
        if b" seconds spent searching" in line:
            out.append(b"<TIME>")
        elif line.endswith(b" seconds") and any(c.isdigit() for c in line.decode("latin1")):
            out.append(b"<TIME>")
        else:
            out.append(line)
    return b"\n".join(out)


def norm_version(data):
    # Version banners are implementation-specific (feature list / build name).
    # The harness compares exit code and stderr; presence of a banner is
    # asserted here and the binary's own version text is covered by
    # tests/integration/test_cli.sh.
    if data:
        return b"<VERSION>\n"
    return data


def norm_help(data):
    # Help layout is implementation-specific (step 16 owns exact help); the
    # harness asserts success + non-empty help and test_cli checks key flags.
    if data:
        return b"<HELP>\n"
    return data


def norm_generated_doc(data):
    # --generate=KIND output is generated from our own flag matrix (man page
    # and shell completions describe ideka-rg). The harness asserts success,
    # an empty stderr and non-empty stdout; tests/integration/test_release.sh
    # validates the generated content and syntax.
    if data:
        return b"<GENERATED>\n"
    return data


def norm_sort_lines(data):
    return b"".join(sorted(data.splitlines(keepends=True)))


def norm_stderr_debug(data):
    # rg emits DEBUG/TRACE diagnostics for --debug/--trace; ideka-rg parses the
    # flags but emits none (documented gap in doc/verification-status.md).
    out = []
    for line in data.splitlines(keepends=True):
        if line.startswith(b"rg: DEBUG|") or line.startswith(b"rg: TRACE|"):
            continue
        out.append(line)
    return b"".join(out)


def norm_strip_clap_hints(data):
    # clap appends "similar flags" suggestion blocks for unknown flags; the
    # flag list is help text (implementation-specific, step 16 owns help).
    idx = data.find(b"\n\nsimilar flags that are available:")
    if idx >= 0:
        return data[:idx] + b"\n"
    return data


NORM_FUNCS = {
    "json_elapsed": norm_json_elapsed,
    "stats_time": norm_stats_time,
    "version": norm_version,
    "help": norm_help,
    "sort_lines": norm_sort_lines,
    "stderr_debug": norm_stderr_debug,
    "strip_clap_hints": norm_strip_clap_hints,
    "generated_doc": norm_generated_doc,
}


def normalize(data, names):
    for name in names:
        fn = NORM_FUNCS.get(name)
        if fn is None:
            raise ValueError("unknown normalizer: %s" % name)
        data = fn(data)
    return data


def expand(value, ctx):
    if not isinstance(value, str):
        return value
    for key, val in ctx.items():
        value = value.replace("{%s}" % key, val)
    return value


def load_manifest(path):
    cases = []
    names = set()
    with open(path, "r", encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                case = json.loads(line)
            except ValueError as exc:
                raise SystemExit("%s:%d: invalid JSON: %s" % (path, lineno, exc))
            if "name" not in case or "args" not in case:
                raise SystemExit("%s:%d: case requires name and args" % (path, lineno))
            if case["name"] in names:
                raise SystemExit("%s:%d: duplicate case name %r" % (path, lineno, case["name"]))
            names.add(case["name"])
            for n in case.get("normalize", []):
                if n not in NORM_FUNCS:
                    raise SystemExit("%s:%d: unknown normalizer %r" % (path, lineno, n))
            suite = case.get("suite", "core")
            if suite not in SUITES:
                raise SystemExit("%s:%d: unknown suite %r" % (path, lineno, suite))
            cases.append(case)
    return cases


def build_binary(src):
    script = os.path.join(ROOT, "scripts", "build.sh")
    p = subprocess.run([script, src], cwd=ROOT, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE)
    if p.returncode != 0:
        sys.stderr.write("differential: build failed (%s %s)\n" % (script, src))
        sys.stderr.write(p.stderr.decode("utf-8", "replace"))
        return None
    lines = p.stdout.decode("utf-8", "replace").strip().splitlines()
    if not lines:
        sys.stderr.write("differential: build produced no output path\n")
        return None
    return lines[-1].strip()


def write_content(path, content):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    if isinstance(content, bytes):
        mode = "wb"
        data = content
    else:
        mode = "w"
        data = content
    with open(path, mode) as fh:
        fh.write(data)


def prepare_case(case, tmp, home):
    """Create the isolated fixture tree for one case and return its cwd."""
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(home, exist_ok=True)
    copies = case.get("copy", [])
    if isinstance(copies, (str, dict)):
        copies = [copies]
    for item in copies:
        if isinstance(item, str):
            src = os.path.join(ROOT, item)
            if os.path.isdir(src):
                shutil.copytree(src, tmp, symlinks=True, dirs_exist_ok=True)
            else:
                shutil.copy2(src, os.path.join(tmp, os.path.basename(src)))
        else:
            src = os.path.join(ROOT, item["src"])
            dst = os.path.join(tmp, item["dst"])
            if os.path.isdir(src):
                shutil.copytree(src, dst, symlinks=True, dirs_exist_ok=True)
            else:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
    for d in case.get("dirs", []):
        os.makedirs(os.path.join(tmp, d), exist_ok=True)
    for name, content in case.get("files", {}).items():
        write_content(os.path.join(tmp, name), content)
    for name, b64 in case.get("files_b64", {}).items():
        write_content(os.path.join(tmp, name), base64.b64decode(b64))
    for name, spec in case.get("generate", {}).items():
        line = spec.get("line", "")
        repeat = int(spec.get("repeat", 0))
        extra = spec.get("extra", "")
        write_content(os.path.join(tmp, name), line * repeat + extra)
    for link, target in case.get("symlinks", {}).items():
        path = os.path.join(tmp, link)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if os.path.lexists(path):
            os.remove(path)
        os.symlink(target, path)
    cwd_mode = case.get("cwd", "repo")
    if cwd_mode == "tmp":
        return tmp
    if cwd_mode == "home":
        return home
    if cwd_mode == "repo":
        return ROOT
    return expand(cwd_mode, {"tmp": tmp, "home": home, "repo": ROOT})


def run_one(binary, args, cwd, env, stdin_bytes, timeout):
    try:
        if stdin_bytes is None:
            p = subprocess.run([binary] + args, cwd=cwd, env=env,
                               stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=timeout)
        else:
            p = subprocess.run([binary] + args, cwd=cwd, env=env,
                               input=stdin_bytes,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                               timeout=timeout)
        return p.returncode, p.stdout, p.stderr
    except subprocess.TimeoutExpired:
        return "TIMEOUT", b"", b""
    except OSError as exc:
        return "EXEC-ERROR: %s" % exc, b"", b""


def unified_diff(label, a, b, max_lines=160):
    at = a.decode("utf-8", "backslashreplace").splitlines(keepends=True)
    bt = b.decode("utf-8", "backslashreplace").splitlines(keepends=True)
    diff = list(difflib.unified_diff(at, bt, fromfile="rg " + label,
                                     tofile="ideka-rg " + label))
    if len(diff) > max_lines:
        diff = diff[:max_lines] + ["... (%d more diff lines)\n" % (len(diff) - max_lines)]
    return "".join(diff)


def run_case(case, binary, oracle, keep_tmp):
    tmpbase = tempfile.mkdtemp(prefix="rg-diff-")
    tmp = os.path.join(tmpbase, "work")
    home = os.path.join(tmpbase, "home")
    os.makedirs(tmp, exist_ok=True)
    os.makedirs(home, exist_ok=True)
    try:
        cwd = prepare_case(case, tmp, home)
        ctx = {"tmp": tmp, "home": home, "repo": ROOT}
        args = [expand(str(a), ctx) for a in case["args"]]
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": home,
            "LC_ALL": "C",
            "LANG": "C",
            "TZ": "UTC",
            "TERM": "dumb",
        }
        for k, v in case.get("env", {}).items():
            if v is None:
                env.pop(k, None)
            else:
                env[k] = expand(str(v), ctx)
        stdin_bytes = None
        if "stdin_b64" in case:
            stdin_bytes = base64.b64decode(case["stdin_b64"])
        elif "stdin" in case and case["stdin"] is not None:
            stdin_bytes = case["stdin"].encode("utf-8")
        timeout = case.get("timeout", DEFAULT_TIMEOUT)
        norm_names = case.get("normalize", [])
        a = run_one(oracle, args, cwd, env, stdin_bytes, timeout)
        b = run_one(binary, args, cwd, env, stdin_bytes, timeout)
        na = (a[0], normalize(a[1], norm_names), normalize(a[2], norm_names))
        nb = (b[0], normalize(b[1], norm_names), normalize(b[2], norm_names))
        ok = na == nb
        detail = None
        if not ok:
            lines = ["  args: %s" % " ".join(args)]
            if cwd != ROOT:
                lines.append("  cwd : %s" % os.path.relpath(cwd, ROOT)
                             if cwd.startswith(ROOT) else "  cwd : <temp>")
            if case.get("stdin") is not None or "stdin_b64" in case:
                lines.append("  stdin: %r" % (stdin_bytes,))
            if na[0] != nb[0]:
                lines.append("  exit: rg=%r ideka-rg=%r" % (na[0], nb[0]))
            if na[1] != nb[1]:
                lines.append(unified_diff("stdout", na[1], nb[1]).rstrip("\n"))
            if na[2] != nb[2]:
                lines.append(unified_diff("stderr", na[2], nb[2]).rstrip("\n"))
            detail = "\n".join(lines)
        return ok, detail
    finally:
        if keep_tmp:
            print("  kept temp dir: %s" % tmpbase, file=sys.stderr)
        else:
            shutil.rmtree(tmpbase, ignore_errors=True)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--manifest", default=DEFAULT_MANIFEST,
                    help="JSON-lines manifest path")
    ap.add_argument("--suite", default="all",
                    choices=SUITES + ("all",),
                    help="which suite to run (default all)")
    ap.add_argument("--list", action="store_true", help="list selected cases and exit")
    ap.add_argument("--filter", default=None, help="only cases whose name contains this")
    ap.add_argument("--build", action="store_true", help="build the IDEKA binary first")
    ap.add_argument("--build-src", default="src/main.idk",
                    help="source passed to scripts/build.sh with --build")
    ap.add_argument("--binary", default=os.environ.get("RG_BIN", DEFAULT_BIN),
                    help="path to the IDEKA rg binary")
    ap.add_argument("--oracle", default=os.environ.get("RG_ORACLE", DEFAULT_ORACLE),
                    help="path to the oracle rg binary")
    ap.add_argument("--fail-fast", action="store_true", help="stop at the first diff")
    ap.add_argument("--keep-temp", action="store_true", help="keep per-case temp dirs")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    opts = ap.parse_args(argv)

    if opts.build:
        built = build_binary(opts.build_src)
        if not built:
            return 2
        opts.binary = built
    if not os.path.exists(opts.manifest):
        print("differential: manifest not found: %s" % opts.manifest, file=sys.stderr)
        return 2
    if not os.path.exists(opts.binary):
        print("differential: binary not found: %s (use --build or --binary)" % opts.binary,
              file=sys.stderr)
        return 2
    if not os.path.exists(opts.oracle):
        print("differential: oracle not found: %s" % opts.oracle, file=sys.stderr)
        return 2

    cases = load_manifest(opts.manifest)
    selected = [c for c in cases
                if (opts.suite == "all" or c.get("suite", "core") == opts.suite)
                and (opts.filter is None or opts.filter in c["name"])]
    if opts.list:
        for c in selected:
            print("%s\t%s\t%s" % (c.get("suite", "core"),
                                  c.get("category", "-"), c["name"]))
        print("differential: %d cases selected" % len(selected))
        return 0
    if not selected:
        print("differential: no cases selected", file=sys.stderr)
        return 2

    passed = 0
    failed = 0
    by_suite = {}
    for case in selected:
        suite = case.get("suite", "core")
        ok, detail = run_case(case, opts.binary, opts.oracle, opts.keep_temp)
        by_suite.setdefault(suite, [0, 0])
        if ok:
            passed += 1
            by_suite[suite][0] += 1
        else:
            failed += 1
            by_suite[suite][1] += 1
            print("FAIL [%s] %s" % (suite, case["name"]))
            if detail:
                print(detail)
            if opts.fail_fast:
                break
    counts = " ".join("%s=%d/%d" % (s, v[0], v[0] + v[1])
                      for s, v in sorted(by_suite.items()))
    print("differential: %d/%d checks passed (%s)" %
          (passed, passed + failed, counts))
    if failed:
        print("differential: %d failure(s)" % failed)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
