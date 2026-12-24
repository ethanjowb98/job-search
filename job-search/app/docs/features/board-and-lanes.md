# Board, lanes and live sync

## What it does

The board shows the whole funnel as columns, left to right: To vet, Vetted, Tailored, Applied, Screening,
Interview, Offer, Accepted, On hold, Backup, then the closed lanes (Rejected, Withdrawn, Ghosted, Closed) when
**Show closed** is ticked, and finally Skipped. The cards only show information; actions are in the side panel (see
[card-panel.md](card-panel.md)). The page stays in sync with the database: when a skill, `tracker.py` or a SQLite
tool changes something, the changed cards flash within about 2 seconds.

## How it works

1. The page loads `GET /api/board`. It returns the lanes and drag rules (`model.page_model()`), every application
   (from `v_applications`), every shortlist row with status `to vet`, `vetted` or `skipped`, the running Claude
   sessions, and the skill labels.
2. `render()` in `web/js/app.js` puts each card in its lane. Shortlist cards (`S375`, dashed border) go in the
   `kind: "s"` lanes by shortlist status. Application cards (`#66`) go in the `kind: "a"` lanes by status. A tailored
   shortlist row is not shown, because its application is already in Tailored.
3. Every 2 s, `poll()` calls `GET /api/version`. `server.version()` hashes the applications, the shortlist,
   the event count, the running sessions and the prep and practice folders (`iv.fingerprint()`). When the hash
   changes, the page fetches `/api/board` again and flashes the cards that changed.
4. The header dot is green while polls succeed. If they fail, it shows that the server is offline.

**Card chips**, built by `appCard()` and `slCard()`:

| Chip | Comes from |
|---|---|
| Due date and next action (red when overdue, amber within 2 days) | `next_due`, `next_action` |
| Fit | `fit_score` / the shortlist note |
| Practice score | `iv.latest_score()`, screening and interview cards only |
| Card layout | name and role, a row of badges (due, fit, state), the next action, then location and age on one quiet line |
| Location and country, work setup | `server.add_place()`: `location_country()` from `CITY_COUNTRY` and `COUNTRY_NAMES`, `work_setup()` from `SETUPS` |
| Age | applied date or sweep date |
| Claude state | `runChip()`, from `running` and `terms` |

**Around the lanes** (`render()` in `web/js/app.js`):

- **Fold a lane** with the ‹ button in its header. A folded lane is a 44px rail that is still a drop target. Folds are kept
  in this browser (`laneFold`).
- **Bell** (`#alerts`, `renderAlerts()`): open cards that are overdue or due within two days, oldest first. A row opens the card.
- **Tools ▾** holds Recorder and Library. **Job search** is the one filled button in the header.
- **Look**: colours, spacing, radii and type sizes come from `web/css/tokens.css`, shared with the quiz page. A badge always
  carries an icon or a word, never colour alone. Mockups of every page are in `design/index.html`.

## Where it lives

| Part | File |
|---|---|
| Lanes, labels, hints, which lanes are closed | `jobboard/model.py` `LANES` |
| Statuses | `tracker.py` `STATUSES`, `CLOSED` (enforced by `schema.sql`) |
| Board data | `jobboard/server.py` `board()`, `SHORTLIST_SQL`, `shortlist_row()`, `add_place()` |
| Change detection | `jobboard/server.py` `version()`; `features/interview.py` `fingerprint()`; `features/terminal.py` `Manager.fingerprint()` |
| Tokens | `web/css/tokens.css` |
| Drawing | `web/js/app.js` `render()`, `appCard()`, `slCard()`, `runChip()`, `poll()` |
| Endpoints | `GET /api/board`, `GET /api/version` |
| Data | `db/jobs.db` |

## Rules and limits

- Every application status needs exactly one lane. `model.py` asserts this at import, so the board won't start
  until `LANES` and `tracker.STATUSES` agree. The closed lanes must also match `tracker.CLOSED` in order.
- The 1,700 feed-triage skips in the `skipped` table are not on the board. Only shortlist rows are.
- `version()` takes about 20 ms and runs once every 2 s for each open tab. It is not cached.
- Cards don't drag on a touch screen (`onTouch`). On a phone, the panel buttons do the same job.

## Tests

`tests/test_board.py` covers the board data, version changes and location parsing. `tests/test_board_model.py`
covers the lane and status agreement.

## Changing it

- **A new status:** add it to `tracker.STATUSES` and the `schema.sql` CHECK constraint, then add its lane to
  `model.LANES`. The page reads lanes from the server, so no JS changes.
- **A city whose chip shows no country:** add it to `CITY_COUNTRY` in `jobboard/server.py`.
- **A new chip:** add the field in `board()` (server), then draw it in `appCard()` or `slCard()`. If it should flash
  when it changes, make sure `version()` covers its source.
