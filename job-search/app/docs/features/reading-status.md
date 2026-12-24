# Reading status

## What it does

Each document is **To read**, **Reading** or **Read**. You change it in a card's or pack's document list, or at the
top of the reading window (it is hidden in focus mode). The list counts how many documents are read. The status
changes only when you change it.

## How it works

- `POST /api/reading` → `server.post_reading()` → `features/reading.change(body)` stores the new status.
- `status_of(path)` gives one document's status. `iv.prep_docs()` and `iv.folder_docs()` attach it to every
  listed document.
- One `reading.json` per folder maps each document's name to its status. A document at To read isn't stored at all,
  and the file is deleted once everything is back at To read.

## Where it lives

| Part | File |
|---|---|
| Server | `jobboard/features/reading.py` (`STATUSES`, `STORE`, `status_of`, `change`) |
| Endpoint | `POST /api/reading` (limit 10 kB) |
| Page | `web/js/reader.js` (toolbar), `web/js/app.js` (document lists) |
| Data | `<folder>/reading.json` (`core.JsonStore`; in git with the folder) |

## Rules and limits

- The internal values are `todo`, `reading` and `read`. Any other value gets 400.
- Only Markdown documents inside `job-search/` have a status. Anything else gets 403, and a deleted document
  gets 404. Both come back through `Problem`.

## Tests

`tests/test_board.py` (reading endpoint) and `tests/test_board_library.py` (counts in packs).

## Changing it

To add a status, add it to `STATUSES`, give it a label in the reader's and app's status menus, and decide whether
it counts as read.
