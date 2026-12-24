# Posting asks: design

Status: **built**, 2026-12-13 (proposed 2026-12-12). P1–P9 are in; how it works now: [posting-asks.md](posting-asks.md).
Where the build differs from this proposal, see **As built** at the end. This doc keeps the reasons: how it was built
before, what didn't work well, and the changes made. The visual mockups are
on the [Posting asks design canvas](https://claude.ai/artifact/7WE6THizzBo5UMfbPBCPVa) (private to its owner).

## Goal

Some postings ask the applicant for something specific, beyond the resume and cover letter. When that happens,
each ask should be:

- **captured** once, in the posting's own words, as early as the shortlist
- **answered** in a field that fits the ask (choice, date, link, long text, file, video)
- **visible** while you work: you can see from the card what is still open, without opening it
- **used** by Claude when it fills in the application form, so the same answer isn't typed twice

Not in scope: submitting answers to the employer's form (the board never submits), and reading the asks from the
posting automatically (`/job-vet` and `/resume-tailor` record them).

## How it is built today

### Data

One row per ask in `asks` (`app/schema.sql`):

| Column | Meaning |
|---|---|
| `application_id` / `shortlist_id` | the owner. A shortlist row's asks move to the application when it is tailored (`shortlist-set --app`) |
| `position` | the order shown |
| `label` | the ask, as the posting words it. `ask_key(label)` (case, spaces and end punctuation ignored) identifies it |
| `kind` | `text`, `textarea`, `number`, `date`, `link`, `checkbox`, `radio`, `dropdown`, `file`, `video` |
| `options` | JSON list, for the three choice kinds |
| `hint` | the posting's limits or where the answer goes. A "250 words" in it drives the word counter |
| `required` | 1 unless added as optional |
| `answer` | text; a JSON list for checkbox; a path for file and video |
| `script`, `max_seconds`, `session` | video only: the words to say, the time limit, the practice session holding the takes |

Alongside the table, `posting_asks` on `applications` and `shortlist` keeps the asks as free text, one per line,
with optional type marks: `{yesno}`, `{single: A | B}`, `{multi: A | B}`. Saving the text runs `sync_asks()`:

- a new line gets a field
- a dropped line takes its field with it, unless something was filled in
- a field you removed stays removed

### Flows

| Flow | Path |
|---|---|
| Record asks | `/job-vet` or `/resume-tailor` → `tracker.py shortlist-set --asks` or `add-app --asks` (free text), or `ask-add` (typed fields) |
| Answer | field change → debounce 900 ms → `POST /api/asks {id, answer}` → `clean_answer()` → `ask-set --answer` → "Saved" |
| Add or remove | "+ Add an ask" → `POST /api/asks {action: "add"}` → `ask-add`; "Remove" → confirm → `ask-rm` |
| Tailor | `shortlist-set --app` moves the posting's asks to the application and drops the application's untouched duplicates |
| Video | ▶ Write script → `ask-script` session → `ask-set --script`; ● Record → `POST /api/asks/record` → new take folder → practice page with teleprompter; ▶ Review video → `/interview-review` with the video-ask rubric |

### Video ask states

```
no script ──▶ Write script / type it ──▶ script ready ──● Record──▶ recorded, not reviewed
                                              ▲                          │ ▶ Review video
                                              └──── Record another take ◀─ reviewed (content, voice, camera)
```

Every take is a new session folder, and earlier takes and reviews stay. The pace line estimates the spoken length
at 130 words a minute and turns red past `max_seconds`.

## What doesn't work well

1. **Two editors for the same list.** The panel shows the fields and "+ Add an ask". Separately, the free-text
   "Posting asks" box sits lower on a shortlist row and in the Update tab of an application. Edits to the text
   change fields according to `sync_asks()` rules that the page doesn't explain: deleting a line removes a field
   only if it is empty.
2. **An ask can't be edited after it's added.** Label, kind, options, hint and required can't be changed on the
   page, though `ask-set` supports all of them. The add form also has no Required/Optional switch, though the
   server accepts `optional`. Every ask added from the page is required.
3. **File and video answers are typed paths.** A file ask is a text box ("File name or where you saved it"), even
   though the tailored folder's PDFs are already listed in Details (`material_pdfs()`). A video ask shows a path box
   *and* the recording block, and recording doesn't fill the answer. So a recorded, reviewed video still counts as
   unanswered.
4. **Progress is hidden.** "2 of 5 required answered" shows only in the open panel. A card waiting on asks looks
   the same as one that isn't.
5. **Claude doesn't see the answers.** `apply-prefill` (▶ To apply) reads `notes.md` and the master resume, not
   the `asks` table. `ask` passes only the free text. Answers typed on the board are retyped, or guessed, when the
   form is filled.
6. **No reordering.** `position` exists, but new asks always go last.
7. **Answers can only be typed.** Long answers ("Why do you want to join?", 250 words) are quicker to say than to
   type, and the board has no way to speak an answer.
8. **The section can't be collapsed.** With 7 or more asks it fills the panel, and stays that way after every
   answer is in, pushing Details and the Interview section down.
9. **No help with the wording.** A video ask gets **▶ Write script** from Claude; a written answer gets nothing.
   A rough or dictated draft has to be polished by hand, or in a separate Claude session that doesn't know the ask.

## Proposal

Listed in order of value (P1–P6), then the three added later (P7–P9). Each change is independent.

### P1. Answers reach the form filler (fixes 5)

`skills.apply_prefill()` adds: "The posting's asks and the answers recorded on the board: run
`tracker.py asks <id>`, use each answer as given, and list any required ask that has no answer." This needs a
read-only `asks` command in `tracker.py` that prints label, kind, answer and hint. `skills.ask()` gets the same
line in place of the free text.

### P2. One editor: fields only (fixes 1)

- The panel's field list is the only editor. The free-text box goes from the shortlist body and the Update tab.
- "+ Add an ask" gains **Paste from the posting**, a textarea. It runs the same `split_asks()` and adds one field
  per line, showing what it made ("Added 4 asks; 1 was already there").
- `posting_asks` stays in the schema and on the command line, so skills keep working, and the page stops showing
  it once every line has a field (as `text_covered()` does now).

### P3. Edit an ask (fixes 2)

Each ask's meta row gets **Edit** beside **Remove**. Edit opens the same form as Add, filled in, including
**Required / Optional**. Saving runs `ask-set` with the changed flags. Changing the kind of an answered ask asks
first, because the answer may not fit the new kind (`clean_answer()` refuses it, and the old answer is cleared).

### P4. File and video answers from what exists (fixes 3)

- **File:** a picker listing the tailored folder's files (`material_pdfs()` plus other files in the folder), and
  "Other…" for a typed path. The answer stays a path under `job-search/`.
- **Video:** no path box. The answer is the chosen take: after a take is recorded, the newest one is chosen
  (`answer` = its file), shown as "Take 2 · Dec 3 · reviewed 8/10 ✓". With several takes, a small list lets you
  pick which one to send. A video ask counts as answered once a take is chosen.

### P5. Progress on the card (fixes 4)

When an open card has required asks without answers, the card shows an **asks 3/5** chip, amber. The chip goes
once all are answered. `board()` adds `asks_needed` and `asks_done` per card from one grouped query.
`version()` doesn't read the `asks` table today, and an answer adds no event, so it must also hash the number of
answered asks per owner. Otherwise a chip won't update when an answer is saved from the command line or another
tab.

### P6. Reorder (fixes 6)

Drag handles in the panel, or ↑ ↓ buttons on touch. `POST /api/asks {action: "move", id, position}` →
`ask-set --position`. Lowest value of P1–P6.

### P7. Dictate an answer (fixes 7)

A **🎤 Dictate** button on `text` and `textarea` asks. Not on number, date, link or choice asks, where speech saves
nothing.

- **Who starts it:** you, by clicking. Click again to stop; it stops by itself at 3 minutes. Esc throws the
  recording away.
- **Where the words come from:** this laptop. The page records with `MediaRecorder` and posts the audio to
  `POST /api/asks/dictate`. The server runs the Whisper model the practice tools already use
  (`faster-whisper`, `large-v3-turbo`, already downloaded under `interview-practice/models/whisper/`, on the GPU)
  and returns the text. The audio is deleted once transcribed and never leaves the laptop.
- **Not the browser's speech recognition:** Chrome's `webkitSpeechRecognition` usually sends the audio to Google's
  servers (the practice prompter already checks for this, `engine()` in `prompter.js`). Whisper is also better
  with names like "Playwright" and "SDET".
- **What it does to the answer:** the text goes in at the cursor (or at the end), lightly highlighted, and saves
  through the normal autosave, so it is checked by `clean_answer()` like typing. **Undo** removes just what was
  added. Claude isn't involved: the words are yours, unedited.
- **Keeping the board light:** the board stays stdlib-only. A small worker process (`jobboard/features/dictate.py`
  starts it, like `speech.py` does for read-aloud) loads the model on first use, keeps it loaded, and exits after
  10 idle minutes. The first dictation takes longer while the model loads. One dictation runs at a time.
- **When it can't run:** no microphone, microphone permission refused, or `faster-whisper` missing. The button
  is hidden and the panel says why in one line, like Listen does for read-aloud.
- **Phone:** works, because phone access is HTTPS through `tailscale serve`, and browsers allow the microphone
  only on HTTPS. Transcription still runs on the laptop.

### P8. Collapse the section (fixes 8)

The section title becomes a button (▾ / ▸, `aria-expanded`, Enter or Space toggles).

- **Collapsed** shows one line: the count ("5 of 7 required answered"), and the required asks still open by name
  ("Still open: Expected monthly salary, Which shifts can you work?"). When all are answered, the count turns green
  with ✓.
- **Default:** expanded while a required ask is unanswered; collapsed once all are answered.
- **Your choice wins** and is remembered per card in the browser (`store`, key `asksOpen:<a|s><id>`), like the
  other panel preferences. It is a display setting only, so the server doesn't store it.

### P9. Polish an answer with Claude (fixes 9)

A **✦ Polish with Claude** button on `text` and `textarea` asks; with an empty field it reads **✦ Write with
Claude** and drafts from scratch. It is the written twin of the video ask's **▶ Write script**.

- **Who starts it:** you, by clicking. It runs as a new skill, `ask-answer`, in the board's terminal like every
  other skill, with the same running chip on the card. Nothing runs on its own.
- **What Claude reads:** the ask's label and hint, your current answer, the posting, the tailored `notes.md` and
  the master resume. The master resume and your answer are the only sources of facts (as in `/resume-tailor`),
  and it follows the `/reply-voice` rules, because the reader is the employer.
- **What Claude writes:** a **suggestion**, not the answer. It saves with
  `tracker.py ask-set <id> --suggestion "<text>"` (new column `suggestion`) and also stores the answer it started
  from (`suggested_from`). It keeps your meaning and your examples, aims for 85% of a stated word limit, and marks
  anything it can't back up as `[CHECK: …]` instead of inventing it (a number, a date, a name).
- **What you see:** "Claude's version" under the field, with its word count and **Use this**, **Use and edit**
  and **Dismiss**. Use this copies it into the answer through the normal `POST /api/asks` save, with **Undo** back
  to your draft. Dismiss clears the suggestion. Either way the suggestion is gone afterwards.
- **If you edited meanwhile:** when your answer no longer matches `suggested_from`, the suggestion says "Based on
  your answer from 10:42. You've changed it since." with **Polish again**. You can still use it.
- **`[CHECK]` blocks the ask:** an answer that still contains `[CHECK` doesn't count as answered (panel count, P5
  chip), and P1 lists it as unanswered, so ▶ To apply never types a placeholder into an employer's form.
- **With P7:** dictate a rough answer, then polish it. The two buttons sit together.
- **Guard (`skills.py`):** the prompt returns None (button hidden) for other kinds, on closed cards, and while a
  polish of the same ask is running. One button per ask, so the prompt names the ask id, like `ask_script`.

## API changes

| Change | Endpoint | Tracker |
|---|---|---|
| P1 | none | new `asks <id>` (read-only) |
| P2 | `POST /api/asks {action: "paste", app\|row, text}` | `ask-add` per line, through `split_asks()` |
| P3 | `POST /api/asks {action: "edit", id, label?, kind?, options?, hint?, required?}` | `ask-set` (has the flags) plus `--required/--optional` |
| P4 | `POST /api/asks {id, answer}` (unchanged); `asks_for()` adds `takes` to video asks and `files` to file asks | none |
| P5 | `/api/board` adds `asks_needed`, `asks_done` | none |
| P6 | `POST /api/asks {action: "move", id, position}` | `ask-set --position` |
| P7 | `POST /api/asks/dictate` (raw audio, at most 3 minutes / 20 MB) → `{text}`; nothing saved by it | none |
| P8 | none (browser only) | none |
| P9 | `POST /api/run {skill: "ask-answer", ask}`; `POST /api/asks {action: "suggestion", id, use: true\|false}` | new columns `suggestion`, `suggested_from`; `ask-set --suggestion` |

All of these go through `run_tracker()` like today, so the dump and views stay in step. `/api/asks/dictate`
writes nothing: the answer is saved by the normal `POST /api/asks` once the text is in the field. Like every POST,
it needs the same-site origin and `X-Board: 1`.

## Edge cases

- **Shortlist → application:** asks move with the posting (existing rule). P5's chip moves with them.
- **The same ask added twice:** `ask-add` already merges into an untouched field with the same `ask_key`, and
  refuses one that has an answer. P2's paste reports both cases.
- **Recording deleted from the Interview section:** a video answer pointing at a deleted take must clear. P4
  checks the file exists in `video_state()`. If it's gone, the ask shows as unanswered and the chosen take as
  "deleted".
- **Closed cards:** the asks panel is read-only (today it is hidden). Answers stay in the database for a repost.
- **Phone:** recording uses the phone's practice address (existing `phone_practice()`). The file picker shows
  names only.
- **Dictating while a video take records:** both want the microphone. Dictate is disabled while the practice page
  is recording, and the other way round.
- **Dictating into a full answer:** if the text would pass the hint's word limit, it is still added and the
  counter turns red, as with typing. It is refused only past `ASK_ANSWER_MAX`.
- **Silence or noise only:** "Didn't catch anything" and the field is unchanged.
- **Polish on a shortlist row:** allowed. There are no tailored notes yet, so Claude uses the posting and the
  master resume only. The suggestion moves with the ask when the row is tailored.
- **Ask removed while Claude works:** `ask-set` fails on the missing id and Claude reports it; nothing is saved.

## Tests

- `test_board.py`: the paste action, the edit action (and the kind-change refusal), the video answer set from a
  take, the card counts, and `version()` changing on an answer.
- `test_tracker.py`: `asks <id>`, `--position`, `--required`.
- `test_board_model.py` doesn't change, because asks have no action-bar buttons.
- `test_dictate.py`: the endpoint's size and length limits, the origin check, "unavailable" without
  `faster-whisper`, and a short recorded WAV fixture transcribed to known words (skipped when the model is
  missing). The worker is replaced by a fake in the board tests.
- `test_board.py` (P9): the `ask-answer` prompt (names the ask, the sources, the [CHECK] rule, the word target),
  its guard (hidden for choice kinds, closed cards, and while running), use and dismiss, the stale check, and
  `[CHECK` keeping an ask unanswered. `version()` must change when a suggestion is saved, as for P5.
- `test_tracker.py`: `ask-set --suggestion` and the migration adding the two columns.

## Open questions

1. When a newer take of a video ask is recorded, should it become the answer only once reviewed, or straight away?
   The proposal says straight away (newest wins), and you can switch back.
2. Should an ask the posting marks optional show at all in the card chip count? The proposal counts required asks
   only, as the panel does now.
3. Should P1 also write back? When Claude meets a form question that isn't on the board, it could add it as an
   ask with the answer it gave, so the board matches what was sent. The proposal keeps P1 read-only.
4. Dictation in English only, or also Cebuano and Tagalog? Whisper can do both, but answers to employers are
   English; the proposal fixes the language to English, which also makes it faster.
5. Should P9 show what changed (a word-level diff) instead of Claude's whole version? The proposal shows the whole
   version, which reads better for short answers; a diff could come later for long ones.

## As built (2026-12-13)

- **P1:** no new `asks` command was needed: `tracker.py ask-list --app|--row <id> --format json` already existed. It
  now also prints `options`, `hint` and `answered`. The `ask` prompt points at it too.
- **P2:** the free-text boxes are gone from the page. Uncovered text shows with **Make answer fields from this text**,
  which runs the same paste.
- **P3:** `ask-set` already had `--required`/`--optional`. A kind change that doesn't fit the answer gets a 409 and the
  page asks before clearing it.
- **P4:** a video ask with no answer gets its newest take saved when the card is opened (the server can't tell when
  a recording finishes). Takes are found by `ask_id` in each session's `questions.json`.
- **P5:** `version()` hashes the whole `asks` table (a small table), not counts.
- **P6:** ↑ ↓ buttons only, no drag handles: they work the same on touch.
- **P7:** the worker runs through `uv` with the GPU libraries pinned (as `analyze.py`), because this Python's CUDA
  libraries are missing and the CPU took about 17 s per short dictation. It decodes with ffmpeg: faster-whisper's
  own decoder fails with the installed PyAV. Not done: disabling Dictate while a practice recording runs (the
  browser shares the microphone, so it isn't needed); no highlight of added words in the field (the added text is
  selected instead).
- **P9:** as proposed. Open question 5 (diff vs whole version) stays open: the whole version is shown.
- **Closed cards:** unchanged (the asks stay hidden, the free text shows), not the read-only panel proposed.
