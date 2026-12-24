# Posting asks

## What it does

Some postings ask the applicant for something specific: a keyword in the subject line, answers to questions, a
notice period, a portfolio link, a file, or a recorded video. The card's **Posting asks** section lists each ask
with a field for the answer, saved as you type. From the section you can:

- **Add** an ask, or **paste** several from the posting (one per line), **edit** one (wording, kind, choices,
  note, Required/Optional), **move** it up or down, and **remove** it.
- **Fold** the section by clicking its title. Folded, it names the required asks still open. It starts open while
  a required ask is unanswered and folded once all are; your own choice is remembered per card in the browser.
- On a written ask (short or long text):
  - **🎤 Dictate:** speak the answer; it is transcribed on this laptop and added where the cursor was. **Undo**
    removes it.
  - **✦ Polish with Claude** (once there is an answer): Claude saves a suggested version, shown under your answer
    with **Use this**, **Use and edit** and **Dismiss**. Your answer is never replaced until you choose. Only that
    ask shows **Claude is working…**.
- **✦ Write with Claude** in the section's header: one Claude session suggests answers for every ask not answered
  yet (videos aside), of any kind, from the master resume, memory and tailored notes. Asks its records don't
  cover are left blank and listed in the session. Each suggestion waits under its field to use or dismiss; a
  checkbox suggestion is a JSON list of the choices. One Claude session runs per card, so the other buttons wait.
- **End session** on a card's Claude tab redraws the card, so its busy markers clear straight away.
- On a **file** ask: pick from the files in the tailored folder, or "Other…" for a path or link.
- On a **video** ask: **▶ Write script**, **● Record** (practice page with the script on its teleprompter),
  **▶ Review video**, and a list of takes. The chosen take is the answer; the newest is chosen for you.

The board card shows an amber **asks 2/5** chip while required asks are unanswered. **▶ To apply** gives Claude
your answers, to use word for word on the form.

## How it works

- Asks live in the `asks` table. Each belongs to an application (`application_id`) or, before tailoring, to a
  shortlist row (`shortlist_id`). An ask has `kind`, `label`, `options`, `required`, `answer`, `hint`, `position`,
  `suggestion` and `suggested_from` (Claude's version and the answer it was written from), and for video asks
  `script`, `max_seconds` and `session`.
- **Answered** means: some answer, no `[CHECK: …]` placeholder left in it (`tracker.ask_answered()`), and for a
  video, a recording that still exists (`server.ask_done()`). The panel count, the card chip and `ask-list`'s
  `answered` column all use this rule.
- The free-text `posting_asks` column (from `--asks` on `add-app` or `shortlist-set`) is split into asks by
  `tracker.split_asks()`. The page no longer edits it. Text not yet covered by fields shows above the asks with
  **Make answer fields from this text**.
- `GET /api/app/<id>` and `/api/shortlist/<id>` include the asks (`server.asks_for()`): decoded checkbox answers,
  `done`, `stale` (your answer changed since Claude's suggestion), `files` for file asks (`tailored_files()`) and
  `takes` for video asks (`video_takes()`). A video ask with no answer gets its newest take saved as the answer
  (`choose_newest_takes()`).
- `/api/board` adds `asks_needed` and `asks_done` per card (`ask_counts()`), and `dictation`: why dictation can't
  run, or null. `version()` hashes the `asks` table, so an answer saved anywhere refreshes open pages.
- Edits go to `POST /api/asks`, handled by `server.apply_ask_change()`. Actions: `answer` (the default), `add`,
  `paste` (`paste_asks()`), `edit` (`edit_ask()`), `move`, `remove`, `script`, `suggestion` (`use: true` copies
  it into the answer; false dismisses it). Each runs a tracker command (`ask-add`, `ask-set`, `ask-rm`).
  `clean_answer()` validates by kind:
  - choices must come from the listed options
  - a number must parse
  - a date must be `YYYY-MM-DD`
  - a link must start with `http://` or `https://`
  - an answer is at most `ASK_ANSWER_MAX` (8,000) characters

  An edit whose new kind or choices don't fit the current answer gets a 409; the page asks, then resends with
  `clear: true`.
- **Dictate:** the page records with `MediaRecorder` and posts the audio to `POST /api/asks/dictate` (raw body, at
  most 20 MB; stops itself at 3 minutes). `features/dictate.py` runs `dictate_worker.py` through `uv` (its script
  header pins the GPU libraries, as `interview-practice/analyze.py` does), else on this Python. The worker loads
  Whisper `large-v3-turbo` from `interview-practice/models/whisper/` once, decodes audio with ffmpeg, and answers
  one dictation at a time. The audio file is deleted straight after. The worker stops after 10 idle minutes.
- **Polish:** the `ask-answer` skill (`skills.ask_answer()`). Claude reads the answer with `tracker.py ask-list`
  and saves its version with `ask-set <id> --suggestion`, which also stores `suggested_from`.
- **Record** goes to `POST /api/asks/record`, handled by `server.record_video()`. It writes a `questions.json` with
  `mode: "video-ask"` and `ask_id` into a new practice session folder, or a retake folder of the earlier session
  (`new_take()`), saves the session name with `ask-set --session`, then opens the practice page (`show_practice()`).

## Where it lives

| Part | File |
|---|---|
| Table | `app/schema.sql` `asks`; `tracker.py` `ASK_KINDS`, `split_asks()`, `ask_key()`, `ask_answered()`, `move_ask()`, commands `ask-add`, `ask-set`, `ask-rm`, `ask-list` |
| Server | `jobboard/server.py` `asks_for()`, `ask_done()`, `ask_counts()`, `video_takes()`, `tailored_files()`, `choose_newest_takes()`, `text_covered()`, `clean_answer()`, `paste_asks()`, `edit_ask()`, `apply_ask_change()`, `record_video()`, `post_dictate()` |
| Dictation | `jobboard/features/dictate.py` (`Dictation`), `jobboard/features/dictate_worker.py` |
| Skills | `jobboard/skills.py` `ask_answer()`, `written_ask()`, `ask_list()`, `apply_prefill()`, `ask_script()`, `video_review()`, `video_ask()`, `video_state()` |
| Page | `web/js/app.js` `asksPanel()`, `askItem()`, `askEditForm()`, `bindAsks()`, `asksChip()`; styles in `web/board.html` |
| Endpoints | `POST /api/asks`, `POST /api/asks/record`, `POST /api/asks/dictate` |
| Data | `asks` table; recordings in `interview-practice/sessions/<folder>/`; the fold per card in the browser (`board.asksOpen.<key>`) |

## Rules and limits

- Claude never writes an answer. Polish saves a suggestion; Write script saves a script. Neither records, submits
  or sends anything.
- ▶ To apply uses the recorded answers word for word and never types a `[CHECK]` placeholder; it lists those
  fields for you.
- Facts in a polished answer come only from your answer and the master resume; a gap becomes `[CHECK: …]`.
- Dictation never leaves the laptop and keeps no audio. English only.
- Every recording is a new take. Earlier takes and their reviews stay.
- The Recorder lists video asks too, with its own **● Record** ([recorder.md](recorder.md)).
- The video review uses the video-ask section of the `/interview-review` rubric, not the interview scoring.
- Closed cards show only the free text, as before.

## Tests

- `tests/test_board.py`: parsing, answers by kind, add, paste, edit (and the 409 on a misfit), move, remove,
  suggestions (use, dismiss, stale), the card counts and `version()`, the Polish and To apply prompts, file
  choices, video takes.
- `tests/test_board_dictate.py`: the worker protocol with a stand-in worker, audio deletion, one at a time, the
  endpoint's header and size checks.
- `tests/test_tracker.py`: `ask-set --suggestion` and `--position`, `ask-list`'s `answered`, the column migration.
- Manual: dictation with the real model (about 20 s the first time on the GPU while it loads, then about 2 s).

## Changing it

- **A new ask kind:** add it to `tracker.ASK_KINDS` and to the `schema.sql` CHECK. Validate it in `clean_answer()`
  and give it an input in `askField()`.
- **A new place that counts answers:** use `tracker.ask_answered()` / `server.ask_done()`, never your own check.

Design and the reasons behind it: [posting-asks-design.md](posting-asks-design.md).
