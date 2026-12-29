#!/usr/bin/env python3
"""Step 16 release/doc integration tests.

Runs scripts/release.sh (reproducible build, clean-env smoke, dist artifacts)
and validates the generated docs/completions exposed by --help and
--generate=KIND against doc/rg-flag-matrix.md.
"""

import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
MATRIX = os.path.join(ROOT, "doc", "rg-flag-matrix.md")
RELEASE = os.path.join(ROOT, "scripts", "release.sh")
GEN = os.path.join(ROOT, "scripts", "gen_cli_docs.py")


def fail(msg):
    print("FAIL: " + msg, file=sys.stderr)
    sys.exit(1)


def run(cmd, **kw):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, **kw)


def parse_matrix_flags():
    longs = []
    shorts = []
    with open(MATRIX, "r", encoding="utf-8") as fh:
        for line in fh:
            if not line.startswith("| `"):
                continue
            cell = line.split("|")[1].strip()
            m = re.match(r"^`([^`]+)`$", cell)
            if not m:
                continue
            for part in m.group(1).split(", "):
                if part.startswith("--"):
                    name = part[2:].split("=", 1)[0]
                    if name not in longs:
                        longs.append(name)
                elif part.startswith("-") and len(part) >= 2:
                    ch = part[1]
                    if ch not in shorts:
                        shorts.append(ch)
    return longs, shorts


def check_all_flags(kind, text, longs, shorts):
    for name in longs:
        if kind == "fish":
            if not re.search(r"-l\s+%s(\s|$)" % re.escape(name), text):
                fail("--generate=complete-fish missing flag --" + name)
        elif kind == "zsh":
            if ("'--" + name) not in text:
                fail("--generate=complete-zsh missing flag --" + name)
        elif kind == "powershell":
            if ("'--" + name + "'") not in text and ("'--" + name + "',") not in text:
                fail("--generate=complete-powershell missing flag --" + name)
        else:
            if ("--" + name) not in text:
                fail("--generate=%s missing flag --%s" % (kind, name))
    if kind == "bash":
        for ch in shorts:
            if ("-" + ch) not in text:
                fail("--generate=complete-bash missing short flag -" + ch)


def main():
    longs, shorts = parse_matrix_flags()
    if len(longs) < 90:
        fail("parsed too few flags from matrix: %d" % len(longs))

    # Generator must be in sync with the matrix.
    r = run([sys.executable, GEN, "--check"])
    if r.returncode != 0:
        fail("gen_cli_docs --check failed: " + r.stderr.decode("utf-8", "replace"))

    # Full release script: reproducible build, dist artifacts, clean-env smoke.
    r = run(["bash", RELEASE])
    if r.returncode != 0:
        sys.stderr.write(r.stdout.decode("utf-8", "replace"))
        sys.stderr.write(r.stderr.decode("utf-8", "replace"))
        fail("release.sh failed with exit %d" % r.returncode)

    dist = os.path.join(ROOT, "dist")
    binp = os.path.join(dist, "rg")
    for rel in ("rg", "rg.1", "rg.sha256", "BUILD-INFO.txt",
                "completions/rg.bash", "completions/rg.zsh",
                "completions/rg.fish", "completions/rg.ps1"):
        if not os.path.exists(os.path.join(dist, rel)):
            fail("missing release artifact dist/" + rel)

    info = open(os.path.join(dist, "BUILD-INFO.txt"), "r", encoding="utf-8").read()
    sha = open(os.path.join(dist, "rg.sha256"), "r", encoding="utf-8").read().split()[0]
    for needle in ("version: 1.0.0", "compatibility target: ripgrep 14.1.0",
                   "sha256: " + sha, "reproducible: yes"):
        if needle not in info:
            fail("BUILD-INFO.txt missing %r" % needle)
    r = run(["sha256sum", "-c", "rg.sha256"], cwd=dist)
    if r.returncode != 0:
        fail("dist/rg.sha256 does not verify")

    # Version banner identifies implementation + compatibility target.
    r = run([binp, "--version"])
    if r.returncode != 0 or r.stdout.decode().strip() != "ideka-rg 1.0.0 (ripgrep 14.1.0 compatible)":
        fail("unexpected --version: %r rc=%d" % (r.stdout, r.returncode))

    # Help lists every matrix flag and has the version banner.
    r = run([binp, "--help"])
    help_text = r.stdout.decode("utf-8")
    if r.returncode != 0 or r.stderr:
        fail("--help failed")
    if "ideka-rg 1.0.0 (ripgrep 14.1.0 compatible)" not in help_text:
        fail("--help missing version banner")
    check_all_flags("help", help_text, longs, shorts)
    for flag in ("--regexp", "--ignore-case", "--fixed-strings", "--type",
                 "--max-count", "--color", "--help", "--version"):
        if flag not in help_text:
            fail("--help missing required flag " + flag)

    # Valid --generate kinds: success, empty stderr, all flags present.
    kinds = ("man", "complete-bash", "complete-zsh", "complete-fish",
             "complete-powershell")
    outputs = {}
    for kind in kinds:
        r = run([binp, "--generate=" + kind])
        if r.returncode != 0 or r.stderr or not r.stdout:
            fail("--generate=%s failed rc=%d stderr=%r" %
                 (kind, r.returncode, r.stderr[:200]))
        outputs[kind] = r.stdout.decode("utf-8")
        txt = outputs[kind]
        if kind == "man":
            check_all_flags("man", txt.replace("\\-", "-"), longs, shorts)
        elif kind == "complete-bash":
            check_all_flags("bash", txt, longs, shorts)
        elif kind == "complete-zsh":
            check_all_flags("zsh", txt, longs, shorts)
        elif kind == "complete-fish":
            check_all_flags("fish", txt, longs, shorts)
        else:
            check_all_flags("powershell", txt, longs, shorts)

    # Space form and extra positional path behave like rg.
    r = run([binp, "--generate", "man", "some/nonexistent/path"])
    if r.returncode != 0 or r.stdout.decode("utf-8") != outputs["man"]:
        fail("--generate man form mismatch")

    # Generated shell syntax checks.
    r = run(["bash", "-n"], input=outputs["complete-bash"].encode())
    if r.returncode != 0:
        fail("bash -n rejected complete-bash: " + r.stderr.decode())
    for shell, kind, arg in (("zsh", "complete-zsh", "-n"),
                             ("fish", "complete-fish", "-n")):
        if shutil.which(shell):
            r = run([shell, arg], input=outputs[kind].encode())
            if r.returncode != 0:
                fail("%s %s rejected %s: %s" %
                     (shell, arg, kind, r.stderr.decode("utf-8", "replace")))
    if shutil.which("groff"):
        r = run(["groff", "-man", "-Tutf8"], input=outputs["man"].encode())
        if r.returncode != 0 or not r.stdout:
            fail("groff failed on generated man page: " + r.stderr.decode("utf-8", "replace"))

    # Unknown/missing --generate values match rg's diagnostics and exit 2.
    cases = [
        (["--generate=bogus"], "error parsing flag --generate: choice 'bogus' is unrecognized"),
        (["--generate="], "error parsing flag --generate: choice '' is unrecognized"),
        (["--generate=MAN"], "error parsing flag --generate: choice 'MAN' is unrecognized"),
        (["--generate"], "missing value for flag --generate: missing argument for option '--generate'"),
    ]
    for args, msg in cases:
        r = run([binp] + args)
        err = r.stderr.decode("utf-8").strip()
        if r.returncode != 2 or err != "rg: " + msg or r.stdout:
            fail("bad --generate diagnostic for %r: rc=%d out=%r err=%r" %
                 (args, r.returncode, r.stdout, r.stderr))

    # Last-wins conflict group and fixed precedence of version/help/pcre2.
    r = run([binp, "--generate=man", "--type-list"])
    if r.returncode != 0 or "ada: *.adb" not in r.stdout.decode():
        fail("--type-list did not override earlier --generate")
    r = run([binp, "--generate=man", "--version"])
    if r.returncode != 0 or "ideka-rg 1.0.0" not in r.stdout.decode():
        fail("--version did not override --generate")

    print("PASS: test_release")


if __name__ == "__main__":
    main()
