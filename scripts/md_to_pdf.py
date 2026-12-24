#!/usr/bin/env python
"""
md_to_pdf.py — convert one or more Markdown files to PDF.

Pipeline: Markdown -> styled HTML (python-markdown) -> PDF (headless Edge print-to-pdf).
No per-run installs: this repo assumes `pip install markdown pygments` has already
been run once (see scripts/README.md), and that Microsoft Edge is present on the
machine (bundled with Windows 11).

Usage:
    python scripts/md_to_pdf.py FILE.md [FILE2.md ...]
    python scripts/md_to_pdf.py FILE.md -o out.pdf
    python scripts/md_to_pdf.py --all some/dir     # every .md under a directory

Output PDF is written next to each source .md file (same name, .pdf extension)
unless -o/--output is given (only valid with a single input file).
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

try:
    import markdown
except ImportError:
    sys.exit(
        "Missing the 'markdown' package.\n"
        "Run once: python -m pip install markdown pygments"
    )

EDGE_CANDIDATES = [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
]

HTML_TEMPLATE = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>{title}</title>
<style>
  @page {{ margin: 20mm 18mm; }}
  body {{
    font-family: -apple-system, Segoe UI, Helvetica, Arial, sans-serif;
    font-size: 11pt;
    line-height: 1.5;
    color: #1a1a1a;
    max-width: 100%;
  }}
  h1, h2, h3, h4 {{ line-height: 1.25; margin-top: 1.4em; margin-bottom: 0.5em; }}
  h1 {{ font-size: 20pt; border-bottom: 1px solid #ddd; padding-bottom: 0.2em; }}
  h2 {{ font-size: 16pt; border-bottom: 1px solid #eee; padding-bottom: 0.15em; }}
  h3 {{ font-size: 13pt; }}
  code {{
    font-family: Consolas, "Courier New", monospace;
    background: #f3f3f3;
    padding: 0.1em 0.35em;
    border-radius: 3px;
    font-size: 0.9em;
  }}
  pre {{
    background: #f6f6f6;
    border: 1px solid #e0e0e0;
    border-radius: 5px;
    padding: 0.8em 1em;
    overflow-x: auto;
    font-size: 9.5pt;
  }}
  pre code {{ background: none; padding: 0; }}
  blockquote {{
    border-left: 3px solid #ccc;
    margin-left: 0;
    padding-left: 1em;
    color: #555;
  }}
  table {{ border-collapse: collapse; width: 100%; margin: 1em 0; }}
  th, td {{ border: 1px solid #ccc; padding: 0.4em 0.6em; text-align: left; }}
  th {{ background: #f3f3f3; }}
  a {{ color: #0b5fff; text-decoration: none; }}
  img {{ max-width: 100%; }}
  hr {{ border: none; border-top: 1px solid #ddd; margin: 1.5em 0; }}
</style>
</head>
<body>
{body}
</body>
</html>
"""

MD_EXTENSIONS = [
    "extra",         # tables, fenced code, footnotes, etc.
    "codehilite",    # syntax highlighting via pygments
    "sane_lists",
    "toc",
]


def find_edge() -> str:
    for path in EDGE_CANDIDATES:
        if Path(path).exists():
            return path
    found = shutil.which("msedge")
    if found:
        return found
    sys.exit(
        "Could not find msedge.exe. Install Microsoft Edge, or edit "
        "EDGE_CANDIDATES in scripts/md_to_pdf.py with its path."
    )


def convert_one(md_path: Path, out_path: Path, edge_exe: str) -> None:
    text = md_path.read_text(encoding="utf-8")
    body = markdown.markdown(text, extensions=MD_EXTENSIONS)
    html = HTML_TEMPLATE.format(title=md_path.stem, body=body)

    with tempfile.TemporaryDirectory() as tmp:
        html_path = Path(tmp) / (md_path.stem + ".html")
        html_path.write_text(html, encoding="utf-8")

        out_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            edge_exe,
            "--headless=new",
            "--disable-gpu",
            "--no-pdf-header-footer",
            f"--print-to-pdf={out_path.resolve()}",
            html_path.resolve().as_uri(),
        ]
        result = subprocess.run(cmd, capture_output=True, text=True)
        if result.returncode != 0 or not out_path.exists():
            sys.exit(
                f"Edge PDF export failed for {md_path}\n"
                f"stdout: {result.stdout}\nstderr: {result.stderr}"
            )
    print(f"  {md_path} -> {out_path}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", help="Markdown file(s) or, with --all, directory(ies)")
    parser.add_argument("-o", "--output", help="Output PDF path (single-file mode only)")
    parser.add_argument("--all", action="store_true", help="Treat inputs as directories; convert every .md under each")
    args = parser.parse_args()

    edge_exe = find_edge()

    md_files: list[Path] = []
    if args.all:
        for d in args.inputs:
            md_files.extend(sorted(Path(d).rglob("*.md")))
    else:
        md_files = [Path(p) for p in args.inputs]

    if args.output and len(md_files) != 1:
        sys.exit("-o/--output can only be used with exactly one input .md file")

    if not md_files:
        sys.exit("No .md files found.")

    print(f"Converting {len(md_files)} file(s) via {edge_exe}")
    for md_path in md_files:
        if not md_path.exists():
            print(f"  SKIP (not found): {md_path}")
            continue
        out_path = Path(args.output) if args.output else md_path.with_suffix(".pdf")
        convert_one(md_path, out_path, edge_exe)


if __name__ == "__main__":
    main()
