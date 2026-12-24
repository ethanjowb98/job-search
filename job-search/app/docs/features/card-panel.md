# Card panel and its buttons

## What it does

Clicking a card opens the side panel. From top to bottom it shows:

- the title, with the status and a **Posting ↗** link
- **Next step** with its due date
- the **Interview** section (see [interview-section.md](interview-section.md))
- the tabs **Details**, **History** and **Update**
- an action bar that stays at the bottom

The **Details** tab also lists the application's resume and cover-letter PDFs. Clicking one opens it in the
reading window.

## How it works

1. `openCard(key)` in `web/js/app.js` loads `GET /api/app/<id>` (`server.detail()`) or `GET /api/shortlist/<id>`
   (`server.shortlist_detail()`).
2. The server works out the card's buttons with `card_actions()` → `model.actions_for(card, can_run)`. It offers
   a skill button only when `skills.can_run()` says the skill would start. So the page never shows a button that the
   server would then refuse.
   So the panel does not wait on a phone connection, the page keeps each answer in `detailCache`. A card opened
   again is drawn from it at once, then redrawn only if the fetched answer differs and nothing is being typed.
   A card not opened before shows the basics from the board's list (`showLoading()`) until the answer arrives.
3. The answer carries `actions`, grouped by where each button sits:

   | Slot | Where on the page |
   |---|---|
   | `close` | the red **Close ▾** menu on the left of the action bar |
   | `secondary`, `primary` | the right of the action bar, with at most one primary (filled) button |
   | `more` | the **⋯** menu on the right |
   | `panel` | the "Move to" row in the panel body (shortlist rows only) |

4. `renderActions()` draws them. Each button is `data-act="name[:arg]"`, or `data-skill` for a ▶ button.
   `bindActions({...})` in `renderAppDetail()` and `renderShortlistDetail()` connects each `act` to its handler.
   A button with `ask` shows that confirmation first.

**Current buttons**, from `model.actions_for()`:

| Card | Close / left | Right (primary last) | ⋯ / panel |
|---|---|---|---|
| To vet | Skip, Posting closed | Mark applied, **▶ Vet** | Move to: Mark vetted |
| Vetted | Skip, Posting closed | ▶ Re-vet, **▶ Tailor** | ⋯ Mark applied; Move to: To vet |
| Skipped | | **▶ Re-vet** | Move to: To vet, Mark vetted |
| Tailored, On hold, Backup | Rejected, Withdrawn, Ghosted, Closed | Mark applied, **▶ To apply** | |
| Applied (and similar), no email logged | the closed statuses | Log email, **▶ Check email** | |
| Applied, email logged | the closed statuses | Reply sent, **▶ Draft reply** | ⋯ Log email, ▶ Check email |
| Screening, Interview | the closed statuses | Log email or Reply sent; no primary here, because the Interview section holds it | ⋯ Draft reply, Log email, Check email |
| Closed, materials not deleted | | **▶ Clean up materials** | |

While a Claude session runs on a card, a "Claude: …" chip replaces its skill buttons (`model.RUNNING`).

## Where it lives

| Part | File |
|---|---|
| Which buttons, and in which slot | `jobboard/model.py` `actions_for()`, `button()`, `skill()` |
| Whether a skill may run | `jobboard/skills.py` `can_run()` (the skill's prompt function returns `None` when it can't run) |
| Panel data | `jobboard/server.py` `detail()`, `shortlist_detail()`, `card_actions()` |
| Drawing and handlers | `web/js/app.js` `openCard()`, `renderAppDetail()`, `renderShortlistDetail()`, `renderActions()`, `bindActions()` |
| Application PDFs | `features/interview.py` `material_pdfs()` |
| Endpoints | `GET /api/app/<id>`, `GET /api/shortlist/<id>` |

## Rules and limits

- One filled (primary) button per view. Outlined buttons are secondary. Red buttons end something and sit on the
  left. ▶ means it starts Claude.
- The page never decides which buttons show. If the page and the server disagree, the server is right and the page
  has a bug.

## Tests

`tests/test_board_model.py` fixes the button list for every status and lane, as in the table above.
`tests/test_board.py` checks that `detail()` returns them.

## Changing it

- **A new button:** add it in `actions_for()` in the right slot. A skill button needs nothing more. Any other
  button needs a handler under its `act` name in `bindActions({...})` in `web/js/app.js`. Then add it to
  `test_board_model.py`.
- `README.md` still has an older copy of this table that doesn't list Check email or the closed-status menu.
  Treat `actions_for()` as the source of truth.
