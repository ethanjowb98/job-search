#!/usr/bin/env python3
"""The Recorder's scripts from a terminal: what the "Write script" button's Claude session uses.

    python job-search/app/studio.py list
    python job-search/app/studio.py show <id>
    python job-search/app/studio.py set-script <id> --file <path>    (UTF-8 text; or --text "...")
"""
import argparse
import json
import sys
from pathlib import Path

from jobboard.core import Problem
from jobboard.features import studio as bv


def main(argv=None):
    p = argparse.ArgumentParser(description="Recorder scripts")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("show").add_argument("id", type=int)
    write = sub.add_parser("set-script")
    write.add_argument("id", type=int)
    source = write.add_mutually_exclusive_group(required=True)
    source.add_argument("--file")
    source.add_argument("--text")
    a = p.parse_args(argv)
    try:
        if a.command == "list":
            for s in bv.scripts():
                print(f"[{s['id']}] {s['title']} ({s.get('purpose')}, {s.get('seconds')} s)")
        elif a.command == "show":
            found = bv.get(a.id)
            if not found:
                raise Problem(f"No script {a.id}.")
            print(json.dumps(found, indent=2, ensure_ascii=False))
        else:
            text = Path(a.file).read_text(encoding="utf-8-sig") if a.file else a.text
            if not text.strip():
                raise Problem("The script is empty.")
            bv.save(a.id, {"text": text})
            print(f"Saved the script of [{a.id}] ({len(text.split())} words).")
    except (Problem, OSError) as e:
        sys.exit(str(e))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
