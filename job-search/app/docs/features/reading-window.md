# Reading window

## What it does

Documents, reports and application files open formatted in one window over the board or the quiz page. The
toolbar has, left to right:

- back and the title
- reading status
- read aloud
- **Focus** and **Full screen**
- **Comments** and close

Links to other documents open in the same window, and **←** retraces them. Folders open their `README.md`. PDFs,
recordings and websites open in a new tab, text files show as plain text, and deleted files say so.

## How it works

1. `Reader.open(path, anchor)` in `web/js/reader.js` loads `GET /api/doc?path=...`. The server calls
   `iv.document(relpath)`.
2. `iv.resolve()` checks the path. It must be inside `job-search/` and of an allowed type (`TEXT_TYPES`,
   `FILE_TYPES`, images). Anything else, including the database, raises `Refused`.
3. Markdown is rendered with the `markdown` package (`render_markdown()`). The HTML then goes through the `Clean`
   parser, which keeps safe tags only and rewrites links with `link_target()`, so they open in the reader or a new
   tab. Without the package, documents show as plain text.
4. Files such as PDFs, videos and images are served by `GET /file/<path>`, with range requests for video.
5. After loading, the reader hands the document to the other reading features: comments, highlights, reading
   status, read aloud and focus. Each of these modules is optional (`window.X?.`), so the quiz page and older pages
   still work without them.
6. While the reader is open, comments refresh every 2 s.

## Where it lives

| Part | File |
|---|---|
| Resolve, render, sanitise, links | `jobboard/features/interview.py` `resolve()`, `Refused`, `document()`, `render_markdown()`, `Clean`, `link_target()`, `TEXT_TYPES`, `FILE_TYPES`, `MAX_TEXT` |
| Endpoints | `GET /api/doc`, `GET /file/<path>` (`jobboard/server.py` `get_doc()`, `get_file()`) |
| Page | `web/reader.html` (put into both the board and the quiz page), `web/css/reader.css`, `web/js/reader.js` (`Reader`) |

## Rules and limits

- Only files under `job-search/` open. Text files are capped at `MAX_TEXT` (2 MB).
- Paths shown to the page are relative to `job-search/` (`core.shown_path()`).
- The page can't be framed and can't load outside scripts (`PAGE_HEADERS`).

## Tests

`tests/test_board.py` covers path refusal, rendering, link rewriting and the file endpoint.

## Changing it

- **A new file type:** add it to `TEXT_TYPES` (shown in the reader) or `FILE_TYPES` (opened in a new tab, with its
  content type).
- **A new reader feature:** make it its own `window.X` module in `web/js/`, and call it from `Reader.open()` with
  `window.X?.show(...)` and from the clear-down with `window.X?.clear()`.
