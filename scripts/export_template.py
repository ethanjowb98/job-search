#!/usr/bin/env python3
"""Copy the job-search system into a clean template folder, then refuse to finish if any personal string got in.

    python scripts/export_template.py <out_dir> [--denylist FILE]

What is copied comes from scripts/template-manifest.txt. The denylist is a text file kept OUTSIDE the repo, one
case-insensitive regular expression per line (names, emails, employers, phone numbers), default
~/.job-search-denylist.txt. Every file in <out_dir> is scanned; any hit exits 1 and names file:line.
Existing files in <out_dir> are overwritten, never deleted, so it can be re-run into a git checkout."""
import argparse
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
NEVER_DIRS = {"__pycache__", "node_modules", ".superpowers", ".git"}
NEVER_SUFFIXES = {".pdf", ".db", ".lock", ".pyc"}


def glob_to_regex(glob):
    out, i = "", 0
    while i < len(glob):
        if glob.startswith("**", i):
            out, i = out + ".*", i + 2
        elif glob[i] == "*":
            out, i = out + "[^/]*", i + 1
        else:
            out, i = out + re.escape(glob[i]), i + 1
    return re.compile(out + r"\Z")


def read_manifest(path):
    include, exclude, rename = [], [], []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        kind, _, rest = line.partition(" ")
        if kind == "+":
            include.append(glob_to_regex(rest.strip()))
        elif kind == "-":
            exclude.append(glob_to_regex(rest.strip()))
        elif kind == ">":
            src, dest = rest.split()
            rename.append((src, dest))
        else:
            sys.exit(f"{path}: cannot read line: {raw}")
    return include, exclude, rename


def allowed(rel):
    parts = Path(rel).parts
    return not (NEVER_DIRS & set(parts)) and Path(rel).suffix not in NEVER_SUFFIXES


def plan(repo, manifest):
    include, exclude, rename = read_manifest(manifest)
    copies = {}
    for path in sorted(repo.rglob("*")):
        rel = path.relative_to(repo).as_posix()
        if path.is_file() and allowed(rel) and any(r.match(rel) for r in include) \
                and not any(r.match(rel) for r in exclude):
            copies[rel] = rel
    for src, dest in rename:
        if not (repo / src).is_file():
            sys.exit(f"manifest: {src} does not exist")
        copies[dest] = src
    return copies


def leaks(out, patterns):
    hits = []
    for path in sorted(out.rglob("*")):
        rel = path.relative_to(out).as_posix()
        if not path.is_file() or ".git" in Path(rel).parts:
            continue
        for p in patterns:
            if p.search(rel):
                hits.append(f"{rel} (file name): {p.pattern}")
        text = path.read_bytes().decode("utf-8", errors="replace")
        for n, line in enumerate(text.splitlines(), 1):
            for p in patterns:
                if p.search(line):
                    hits.append(f"{rel}:{n}: {p.pattern}")
    return hits


def load_denylist(path):
    if not path.is_file():
        sys.exit(f"No denylist at {path}. Create it (one regex per line: your name, email, employers, phone) "
                 "or pass --denylist FILE; the export will not run without one.")
    lines = [l.strip() for l in path.read_text(encoding="utf-8").splitlines()]
    return [re.compile(l, re.I) for l in lines if l and not l.startswith("#")]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("out")
    ap.add_argument("--denylist", type=Path, default=Path.home() / ".job-search-denylist.txt")
    a = ap.parse_args()
    patterns = load_denylist(a.denylist)
    out = Path(a.out).resolve()
    if out == REPO or REPO in out.parents:
        sys.exit("The output folder must be outside this repo.")
    copies = plan(REPO, REPO / "scripts" / "template-manifest.txt")
    for dest, src in copies.items():
        target = out / dest
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO / src, target)
    (out / "workspaces").mkdir(exist_ok=True)
    (out / "workspaces" / ".gitkeep").touch()
    hits = leaks(out, patterns)
    if hits:
        print(f"LEAK CHECK FAILED: {len(hits)} hit(s) in {out}")
        print("\n".join(hits[:60]))
        sys.exit(1)
    print(f"Exported {len(copies)} files to {out}. Leak check: clean ({len(patterns)} patterns).")


if __name__ == "__main__":
    main()
