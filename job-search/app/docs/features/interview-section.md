# Interview section

## What it does

At the top of the panel for cards in **Screening** and **Interview**. Other cards show it only when they have prep
docs or practice sessions, and then without the ▶ buttons. It shows:

- the company's prep documents, with reading status
- the study quiz (see [quiz.md](quiz.md))
- practice sessions, each with date, score, voice and camera ratings, **Review report** and **Recording**
- the ▶ buttons: **Review recording**, **Practice**, **Prep**, **Write quiz** / **Update quiz**
- **↻ Retry** and **Delete** on each session, and **Open recorder** on the phone

## How it works

- **Prep folder:** `iv.prep_folder(company, materials)` takes the `interview-prep/<folder>/` that the
  application's materials name, else the folder named after the company (`same_company()`). `prep_docs()` lists
  its documents.
- **Sessions:** `iv.sessions()` scans `interview-practice/sessions/`. A session belongs to the `tracker_id` in its
  `questions.json`, or, without one, to the company (`sessions_for()`). `latest_score()` also feeds the card chip.
  A session `needs_review` when it has a recording and no `review.md`.
- **Panel:** `iv.panel(app)` gathers docs, sessions, quiz and `can_review`. The server adds the buttons:
  - `model.interview_actions()` gives one primary: Review recording if a take waits, else Prep if there are no
    docs, else Practice.
  - `session_actions()` gives Retry and Delete, with the confirmation text.
  - `recorder_action()` gives Open recorder.
- **↻ Retry:** `POST /api/practice/<folder>/retry` → `retry_practice()`. It makes a retake folder (`pr.retake()`),
  then `show_practice()` reuses or starts a practice server. The server runs on its own, so restarting the board
  doesn't cut a recording. No Claude is involved.
- **Delete:** `POST /api/practice/<folder>/delete` → `delete_practice()`. A reviewed session first loses only its
  video, stills and transcript, keeping the report and score. Otherwise the whole session goes. Either way the files
  go to the Recycle Bin.

## Where it lives

| Part | File |
|---|---|
| Folders, docs, sessions, scores | `jobboard/features/interview.py` `prep_folder()`, `prep_docs()`, `sessions()`, `sessions_for()`, `latest_score()`, `panel()`, `artifacts()` |
| Buttons | `jobboard/model.py` `interview_actions()`, `INTERVIEW_BUTTONS`, `session_actions()`, `when_of()`, `recorder_action()` |
| Prompts | `jobboard/skills.py` `interview_prep()`, `interview_practice()`, `interview_review()`, `interview_quiz()` |
| Practice server | `jobboard/server.py` `start_practice()`, `show_practice()`, `phone_practice()`, `retry_practice()`, `delete_practice()`; `interview-practice/practice.py` |
| Page | `web/js/app.js` `interviewSection()`, `practiceAction()` |
| Endpoints | `POST /api/practice/<folder>/(retry\|delete)` |
| Data | `interview-prep/<folder>/`; `interview-practice/sessions/<folder>/` (`questions.json`, recording, `review.md`) |

## Rules and limits

- Delete is refused while the session is recording or converting (`pr.busy_recording()`), and while an
  `/interview-review` is running on that card.
- A `.webm` untouched for `STALE_RECORDING_S` (120 s) counts as interrupted, not still recording.
- Practice servers use ports 8770–8774, which are the ones forwarded for the phone.
- Keep the Claude session from ▶ Practice running until the practice page says **Recording saved**.

## Tests

`tests/test_board.py` covers the panel, the session ownership rules, retry and delete. `tests/test_board_model.py`
covers which buttons show and which one is primary.

## Changing it

- **A new interview button:** add a row to `INTERVIEW_BUTTONS` and a skill in `skills.py`.
- **A new file type that marks progress:** teach `iv.artifacts()` about it, so the card releases when the skill
  produces it.
