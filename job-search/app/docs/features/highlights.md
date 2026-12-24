# Highlights

## What it does

Select text in a Markdown document, right-click (on a touch screen the menu appears by itself) and pick **yellow**,
**green**, **blue** or **pink**. Click a highlight to change its color or remove it. A selection that runs into a
highlight merges with it.

## How it works

- `POST /api/highlights` → `features/highlights.change(body)` adds, recolors or removes a highlight. `added()`
  validates the new one and merges any overlaps.
- `GET /api/highlights?path=` → `for_document()`.
- Highlights are stored like comments: the quote with its prefix and suffix, which is how each finds its place
  again. If the passage is rewritten, the highlight stops showing. The document itself is never changed.
- The page side shares the selection, right-click menu and placement code with comments in `web/js/comments.js`,
  and draws highlights with the CSS Highlight API.

## Where it lives

| Part | File |
|---|---|
| Server | `jobboard/features/highlights.py` (`STORE`, `COLORS`, `MAX_QUOTE`, `change`, `added`, `for_document`) |
| Endpoints | `GET /api/highlights`, `POST /api/highlights` |
| Page | `web/js/comments.js` |
| Data | `<folder>/highlights.json` (`core.JsonStore`; in git with the folder) |

## Rules and limits

- Colors come from `COLORS`. A quote can be up to `MAX_QUOTE` (5,000) characters.
- Highlights work only in Markdown documents, not in PDFs.

## Tests

`tests/test_board_highlights.py`.

## Changing it

To add a color, add it to `COLORS` and give it a CSS rule in `web/css/reader.css` (`::highlight(...)`).
