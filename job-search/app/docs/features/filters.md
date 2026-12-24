# Search and filters

## What it does

One bar in the header. Typing searches the cards. Clicking the bar, or pressing `/`, opens a list of filter groups:
**Location** (countries), **Work setup** (Remote, Hybrid, On-site), **Listed** (how long ago a shortlist card was
swept) and **Show closed**. Picks become chips in the bar. A match count and **Clear** show while anything
narrows the board.

## How it works

- Everything runs in the browser. `Finder` in `web/js/filters.js` reads the cards the page already has. It never
  asks the server.
- The country and work setup come from the server, which reads each card's free-text location
  (`location_countries()`, `work_setup()` in `jobboard/server.py`). Both offer "Not stated" when the text names
  neither.
- **Listed** sorts shortlist cards by sweep date (`ageBucket()`). Applications are unaffected.
- Picks in the same group widen the results (OR). Picks in different groups narrow them (AND). Each option's
  count is what you'd get with the other groups' picks applied.
- While you type, matching filter options appear under the text search. Picking one turns it into a chip and
  clears the text.

## Where it lives

| Part | File |
|---|---|
| Filter bar, list, chips, keyboard | `web/js/filters.js` (`Finder`: `build`, `options`, `choose`, `apply`, `clear`) |
| Country and setup per card | `jobboard/server.py` `CITY_COUNTRY`, `COUNTRY_NAMES`, `SETUPS`, `add_place()` |
| Memory | browser storage: `board.showClosed`, `board.filterOpen` (open groups) and the picks |

## Rules and limits

- Keyboard: arrows and `Enter` in the list, `Esc` closes it, and `Backspace` in an empty box removes the last chip.
  Chips after the second show as **+N**.
- Picks are kept per browser, not per user and not on the server. A phone keeps its own picks.

## Tests

None automated for the page side. The country and setup parsing is covered in `tests/test_board.py`.

## Changing it

- **A new group:** add its options in `Finder.build()`, plus a field on each card from `board()` if the data isn't
  already sent.
- **A country that isn't detected:** add the city to `CITY_COUNTRY`, or an alias to `COUNTRY_NAMES`.
