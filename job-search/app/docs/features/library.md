# Library

## What it does

The **Library** button in the header opens the study packs that belong to no company in the side panel (automation
architecture, QA concepts, WebSockets, and so on). Each pack shows:

- its documents, with reading status and a read count
- its quiz, once it has one
- **▶ Write quiz** / **Update quiz**
- **Download PDF**

Documents open in the same reading window as on a card.

## How it works

- A pack is a folder in `interview-prep/` that is listed in `PACKS` in `features/interview.py`. `iv.pack(number)`
  turns a pack number (1-based, in `PACKS` order) into its folder and name.
- `GET /api/library` → `server.library()` returns each pack: its documents with reading status
  (`folder_docs()` + `features/reading.py`), the quiz summary, and its button (`model.pack_actions()`).
- A pack's ▶ button starts `interview-quiz` with card kind `l` and the pack number. Its Claude session is keyed
  `l<number>` and shows in the Library's Claude tab. `card_state()` watches the pack's `quiz.json`, so the session
  releases when the quiz is saved.

## Where it lives

| Part | File |
|---|---|
| Pack list | `jobboard/features/interview.py` `PACKS`, `pack()`, `folder_docs()` |
| Server | `jobboard/server.py` `library()` |
| Button | `jobboard/model.py` `pack_actions()`; `jobboard/skills.py` `interview_quiz()` (kind `l`) |
| Page | `web/js/app.js` `showLibrary()` |
| Endpoint | `GET /api/library` |

## Rules and limits

- A pack's number is its position in `PACKS`. Add new packs **at the end**, or running sessions and links will point
  at the wrong pack.

## Tests

`tests/test_board_library.py`.

## Changing it

To add a pack, create the folder under `interview-prep/` and append `(folder, name)` to `PACKS`.
