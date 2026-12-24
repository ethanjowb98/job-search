---
name: md-to-pdf
description: Convert one or more Markdown files in this repo to PDF, using the pre-built scripts/md_to_pdf.py converter (no npm/pip install at run time). Use when the user asks to turn a .md doc (resume, one-pager, cover letter, proposal) into a PDF, or wants a PDF version of something they just edited.
model: haiku
effort: low
---

# Convert Markdown to PDF

There is already a ready-to-run converter at `scripts/md_to_pdf.py` (wrapped by
`scripts/md-to-pdf.ps1`). It needs no setup at run time — do not `npm install`,
`pip install`, or otherwise build anything before using it; that was done once
already (see `scripts/README.md`). Just call it.

## Steps

1. **Identify the target file(s).** If the user names a file, use it. If they say
   "the resume I just opened" or similar, resolve that to the actual path (check the
   IDE-open-file system reminder, or ask).
2. **Run the converter** from the repo root:
   ```
   python scripts/md_to_pdf.py path/to/file.md
   ```
   For multiple files: pass them all as separate arguments. For every file under a
   directory: `python scripts/md_to_pdf.py --all path/to/dir`. For a custom output
   path (single file only): `-o path/to/out.pdf`.
3. **Verify the output**: confirm the PDF file now exists (e.g. `ls`) and sanity-check
   it isn't empty/corrupt (page count via a quick `file` check is enough — no need to
   open it visually unless something looks off).
4. **Report the output path(s).** If the PDF is meant for the user to review outside
   this session (not just committed to the repo), send it with `SendUserFile` rather
   than just naming the path.
5. **Don't commit PDFs reflexively.** Generated PDFs are build output, not source —
   leave them untracked/gitignored unless the user asks to keep one in the repo (e.g.
   a resume version to send out). If asked to keep it, check `.gitignore` doesn't
   already exclude `*.pdf` before committing.

## Troubleshooting

- `Missing the 'markdown' package` → run once: `python -m pip install markdown pygments`.
- `Could not find msedge.exe` → Edge isn't at the two standard install paths; either
  install it or add its actual path to `EDGE_CANDIDATES` in `scripts/md_to_pdf.py`.
- Any other Edge/print-to-pdf failure → the script prints Edge's stdout/stderr; read
  that before re-running, it's usually a path or permissions issue, not a real code bug.
