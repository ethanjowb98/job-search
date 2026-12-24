# Card changes: applied, skip, close, email

## What it does

The panel's forms change a card's state. The changes are:

- **Mark applied:** an application goes from Tailored, On hold or Backup to Applied.
- **✓ Applied:** for a To vet or Vetted row you applied to without tailoring.
- **✕ Skip** and **⊘ Posting closed:** a shortlist row goes to Skipped.
- **Close:** an application goes to Rejected, Withdrawn, Ghosted or Closed.
- **Log email** and **Reply sent.**
- Editing fields in the Update tab.

## How it works

The page posts the form to `POST /api/app/<id>` or `POST /api/shortlist/<id>`. The server never writes SQL for
these: each change runs a `tracker.py` command in-process through `run_tracker()`. So the history line, the
`tracker-dump.sql` refresh and the generated views (`data/job-tracker.md`, `data/open-shortlist.md`) happen
exactly as they would from the command line. `WRITE_LOCK` serialises the writes.

| Change | Server function | Tracker commands |
|---|---|---|
| Move status, Mark applied, Close, Log email, Reply sent, edit fields | `apply_change()` → `_apply_change()` | `update`, `close`, `event` |
| Mark applied also updates the posting's shortlist row | `mark_shortlist_applied()` | `shortlist-set --status applied` |
| ✓ Applied from the shortlist | `apply_from_shortlist()` | `add-app --status applied` (source `shortlist S<id>`), then `shortlist-set --app <id> --status applied` |
| Skip, Posting closed | `skip_shortlist()` | `shortlist-set --status skipped` with `SKIP (board <date>): <tag>: <why>` in the note, then `skip` |
| Move a shortlist row (To vet ↔ Vetted, un-skip) | `apply_shortlist_change()` | `shortlist-set --status` |

Details:

- **Mark applied** asks for the applied date (today by default), the next action, a follow-up date (10 days out
  by default) and a note. It records `applied_on` and an `applied` history line.
- **Log email** saves a `contact` history line. For a screening or interview invite, an offer or a rejection, it
  also sets the status. A rejection closes the card.
- **Reply sent** logs that you replied and sets a follow-up 5 days out.
- **Close** asks for the outcome, the date and a detail ("reported by user <date>" if blank). It runs `close`. If
  the card still has materials, the form can open the Clean up session (`close-out` skill).

## Where it lives

| Part | File |
|---|---|
| Server | `jobboard/server.py` `apply_change()`, `_apply_change()`, `apply_shortlist_change()`, `apply_from_shortlist()`, `skip_shortlist()`, `mark_shortlist_applied()`, `run_tracker()`, `changed()` |
| Forms | `web/js/app.js` (`openApplyForm`, `openSlApplyForm`, `openSkipForm`, the close and email forms in the Update tab) |
| Endpoints | `POST /api/app/<id>`, `POST /api/shortlist/<id>` |
| Data | `db/jobs.db` through `tracker.py`, then `db/tracker-dump.sql` and the generated views |

## Rules and limits

- Board to database always goes through `tracker.py`. A change that `tracker.py` can't make, the board can't
  make either.
- Closing a card doesn't delete materials. That is the Clean up skill's job (`skills.close_out`), following
  "Closing out an application" in `app/README.md`.
- A request that fails a check comes back as `Problem` (400 with a message) and the form shows it.

## Tests

`tests/test_board.py` covers each change on a temporary copy of the database. `tests/test_tracker.py` covers the
commands underneath.

## Changing it

- **A new kind of change:** add the `tracker.py` command (or flag) first, then call it from `_apply_change()` or
  `apply_shortlist_change()`. Add its button in `model.actions_for()` (see [card-panel.md](card-panel.md)) and its
  form in `web/js/app.js`.
