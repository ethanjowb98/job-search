# Drag and drop

## What it does

Dragging a card to another lane does the same as the matching panel button:

- it moves the card,
- opens a form (applied, skip, close),
- starts a skill (To vet → Vetted runs `/job-vet`; Vetted → Tailored runs `/resume-tailor`),
- or refuses with a message.

Holding a card near the board's left or right edge scrolls the board, faster the closer you get.

## How it works

1. `model.MOVES` is an ordered list of rules. The server sends it in `/api/board` as `moves`.
2. On drop, `web/js/app.js` takes the first rule whose `kind` (card type), `from` and `to` match. Matching uses
   `fromMatches()` and `laneMatches()`, and `unless_from` excludes a source lane.
3. The rule's `do` says what happens:
   - `move` posts the new status
   - `form:<name>` opens that form from `DROP_FORMS` (`slApply`, `skip`, `apply`, `close`)
   - `skill:<id>` starts that skill, as the panel's ▶ button would
   - `refuse` shows `say`, with `{id}` and `{company}` filled in
4. A skill drop leaves the card where it is. The card moves only when the skill writes to the tracker.

**Patterns:**

| Pattern | Matches |
|---|---|
| `*` | any lane |
| `a:*` | any application lane |
| `s:*` | any shortlist lane |
| `closed:*` | any closed lane |
| `pre_apply` | Tailored, On hold, Backup |
| `open` | any application lane that isn't closed |

**Current rules**, in order:

| Card | From → to | Does |
|---|---|---|
| shortlist | any except Skipped → Applied | form `slApply` |
| shortlist | To vet → Vetted | `/job-vet` |
| shortlist | Vetted → Tailored | `/resume-tailor` |
| shortlist | To vet → any application lane | refuse: vet first |
| shortlist | any → any application lane | refuse: no application yet |
| shortlist | any except Skipped → Skipped | form `skip` |
| shortlist | any → any | move |
| application | any → any shortlist lane | refuse |
| application | pre_apply → Applied | form `apply` |
| application | open → a closed lane | form `close` |
| application | any → any | move |

## Where it lives

| Part | File |
|---|---|
| Rules | `jobboard/model.py` `MOVES` |
| Matching, drop handling, edge scroll | `web/js/app.js` `fromMatches()`, `laneMatches()`, `DROP_FORMS`, `pan()` (`EDGE`, `FASTEST`) |

## Rules and limits

- The first matching rule wins, so specific rules go above general ones.
- Drags don't work on touch screens. Use the panel buttons there.

## Tests

No automated tests cover `MOVES` or the matching. To check by hand, drag one card for each row of the table above
on a board started on a spare port (`python job-search/app/board.py --port 8799 --no-open`). That board uses the
real data: a drop that opens a form changes nothing until you submit it, a refused drop changes nothing, but a plain
`move` does change the card, so drag it back afterwards. A test that runs each rule through a Python copy of
`laneMatches()` would close this gap.

## Changing it

Add a line to `MOVES` in the right place. A new `form:<name>` also needs an entry in `DROP_FORMS` in
`web/js/app.js`. A new pattern word needs handling in `laneMatches()` or `fromMatches()`.
