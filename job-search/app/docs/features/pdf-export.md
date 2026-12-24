# Download PDF

## What it does

Under a card's or pack's documents, **Download PDF** makes one file of all that folder's documents. Beside
**Take the quiz**, it makes the quiz as a PDF: questions first, then the answer key.

## How it works

- `GET /pdf/<folder>` or `GET /pdf/<folder>/quiz` → `server.get_pdf()` runs `scripts/study_pdf.py` on the folder,
  freshly each time. It sends the result as a download.
- `study_pdf.py` renders the Markdown with the `markdown` package and prints it to PDF with Microsoft Edge. It
  imports `jobboard.features.interview` for the document list and paths.

## Where it lives

| Part | File |
|---|---|
| Endpoint | `GET /pdf/<folder>[/quiz]` in `jobboard/server.py` `get_pdf()` |
| Generator | `scripts/study_pdf.py` (also runs on its own: `python scripts/study_pdf.py [folder ...]`) |
| Page | links in `web/js/app.js` |

## Rules and limits

- It needs the `markdown` package and Microsoft Edge.
- Folder names must match `[\w-]+`.

## Tests

None in `app/tests/`. To check by hand, run `python scripts/study_pdf.py <folder>` and open the PDF.

## Changing it

The layout lives in `scripts/study_pdf.py`. The board only calls it.
