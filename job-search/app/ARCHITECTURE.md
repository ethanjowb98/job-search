# Job board: architecture and feature map

For whoever changes the board's code. How to *use* the board is in [README.md](README.md).

The board is a local web app: a Python standard library HTTP server (`jobboard/server.py`, started by
`board.py`) serves one page, `web/board.html`, plus plain JavaScript modules. No build step, no packages beyond
the optional `markdown` and `pywinpty`. The tracker command line (`tracker.py`) owns the database; the board
writes only through it.

## Folder structure

```
job-search/
├── app/                        the software: nothing in here is data
│   ├── tracker.py              command line, and the only code that writes the database
│   ├── board.py                starts the board          ┐
│   ├── comments.py             comments from a terminal  ├ entry points: what you and the skills run
│   ├── quiz.py                 quiz checks from a terminal│
│   ├── studio.py               Recorder scripts, from a terminal ┘
│   ├── schema.sql              tables and views
│   ├── jobboard/               the board's server, a Python package
│   │   ├── paths.py            where every folder is
│   │   ├── core.py             db(), Problem, JsonStore
│   │   ├── model.py            lanes, drag rules, which buttons each card shows
│   │   ├── skills.py           the Claude tasks the board can start
│   │   ├── server.py           HTTP routes and card changes
│   │   └── features/           one module per feature
│   │       interview.py profile.py studio.py quiz.py comments.py answers.py highlights.py reading.py speech.py terminal.py notify.py
│   ├── web/                    everything the browser loads, served as is
│   │   ├── board.html quiz.html reader.html
│   │   ├── js/                 core.js first, then one file per feature, app.js last
│   │   ├── css/
│   │   └── vendor/xterm/       third-party, kept in the repo so the board works offline
│   ├── tests/                  run_all.py + one test file per module
│   ├── tools/                  one-off scripts kept for the record
│   └── docs/features/          one doc per feature
└── db/                         the data: jobs.db, tracker-dump.sql (the copy in git), remote.json, audio/
```

**Rules that keep it that way**

- **Code and data never share a folder.** `app/` can be deleted and checked out again without losing anything. `db/` holds nothing that is code.
- **Imports go one way:** entry points → `server` → `model`, `skills` → `features` → `core` → `tracker`. A feature never imports `server`, and `core` imports no feature except `interview`, for document paths.
- **Paths come from `jobboard/paths.py`.** `tracker.py` is the exception: it runs without the package, so it finds `db/` itself.
- **New code goes in the folder for its kind:** a feature module in `features/`, a page script in `web/js/`, a command people run in `app/` beside `tracker.py`, and its test in `tests/`.
- **URLs stay flat:** the page asks for `/app.js` and `/reader.css`, and `ASSETS` in `server.py` maps those addresses to `web/`. Files can move without the pages changing.

## Where each concept lives

Each concept has one owner, the module that defines it. Everything else imports it, or reads it from the
server's JSON. If you find a second copy, that copy is a bug.

| Concept | Owner | Who reads it |
|---|---|---|
| Application statuses, closed statuses, event types, ask kinds | `tracker.py` (`STATUSES`, `CLOSED`, `EVENT_TYPES`, `ASK_KINDS`), enforced by `schema.sql` | `jobboard/model.py` |
| Lanes, the closed lanes and their hints, shortlist lanes, drag rules | `jobboard/model.py` (`LANES`, `MOVES`) | sent in `/api/board` as `lanes`, `moves` |
| Which buttons a card shows, and where | `jobboard/model.py` (`actions_for`) | sent in `/api/app/<id>` and `/api/shortlist/<id>` as `actions` |
| The Interview section's ▶ buttons, a practice session's Retry / Delete (with the confirmation), Open recorder, a Library pack's quiz button | `jobboard/model.py` (`interview_actions`, `session_actions`, `recorder_action`, `pack_actions`) | sent as `interview.actions`, `sessions[].actions`, `interview.recorder`, `packs[].actions` |
| Skills the board can start: label, when allowed, prompt, toast | `jobboard/skills.py` (`SKILLS`) | `jobboard/server.py` `/api/run`; `actions_for` |
| Running Claude sessions | `jobboard/server.py` `RUNNING` (separate windows) and `features/terminal.Manager` (inside the board) | sent in `/api/board` as `running`, `terms`; merged on the page by `runChip()` |
| Database access | `core.db()` over `tracker.connect()` | every server module |
| Recorder scripts, takes and their marks | `features/studio.py` (`job-search/studio/scripts.json`, `take.json`) | `jobboard/server.py`, `jobboard/skills.py`, `studio.py` |
| A new recording's session folder | `server.new_take()` | `record_video()`, `record_script()` |
| Writes to the database | `tracker.py` commands, run in-process by `server.run_tracker()` | `jobboard/server.py` |
| JSON files kept beside documents | `core.JsonStore` | comments, highlights, reading, quiz progress, quiz requests |
| Errors a request can get | `core.Problem(message, code)` | every server module; `jobboard/server.py` maps it to HTTP |
| HTTP routes, body limits, error → status | `jobboard/server.py` `ROUTES`, `Handler._dispatch` | — |
| The practice page for a session (opened in Chrome, or its phone address) | `server.show_practice()` | retry, video asks |
| Browser helpers: `$`, `esc`, storage, headers, `post` | `web/js/core.js` (`Board`) | every page module, board and quiz pages |

## Features

One doc per feature, with its flow, files, endpoints, limits and tests: [docs/features/](docs/features/README.md).

| Area | Feature | Server | Page | Kept in |
|---|---|---|---|---|
| Board | Lanes from To vet to Skipped, closed lanes behind **Show closed** | `board()` → `GET /api/board` | `web/js/app.js` `render()` | `jobs.db` |
| | Live sync: poll every 2 s, flash changed cards | `version()` → `GET /api/version` | `poll()` | — |
| | Card chips: due, fit, practice score, location + country, age, Claude state | `add_place()`, `iv.latest_score()` | `appCard()`, `slCard()` | — |
| Filters | Text search, Location, Work setup, Listed, Show closed | country/setup from `CITY_COUNTRY`, `SETUPS` | `web/js/filters.js` (`Finder`) | browser storage |
| Card panel | Header, next step, Details / History / Update tabs, action bar | `detail()`, `shortlist_detail()` | `renderAppDetail()`, `renderShortlistDetail()` | — |
| Card changes | Move status, Mark applied, Applied from shortlist, Skip, Posting closed, Close (rejected…), Log email, Reply sent, edit fields | `apply_change()`, `apply_shortlist_change()` → `POST /api/app/<id>`, `/api/shortlist/<id>` | forms in `web/js/app.js` | `jobs.db` via `tracker.py` |
| | Drag and drop between lanes (some drops start a skill) | `model.MOVES` | drop handler, `fromMatches`/`laneMatches` | — |
| Posting asks | Ask list with typed answers, own asks, video asks (script, record, review) | `apply_ask_change()`, `record_video()` → `POST /api/asks`, `/api/asks/record` | `asksPanel()`, `bindAsks()` | `asks` table |
| Claude | Skill buttons, Ask box, Job search button | `launch()`, `skill_prompt()` → `POST /api/run` | `runSkill()` | — |
| | Terminal inside the board, session states via hooks, Sessions menu | `features/terminal.py`, `features/notify.py` → `/api/term/<id>/…` | `web/js/sessions.js` | memory (ends with the board) |
| | Separate terminal windows, Remote Control from the phone | `launch()` | — | — |
| Interview | Prep docs, practice sessions, score, review report, ▶ Prep/Practice/Review | `features/interview.py` (`panel`, `sessions`) | `interviewSection()` | `interview-prep/`, `interview-practice/sessions/` |
| | Retry practice, delete session/recording | `retry_practice()`, `delete_practice()` → `POST /api/practice/<id>/…` | `practiceAction()` | sessions folder |
| | The practice page itself (camera, upload, interviewer voice) | `features/practice_host.py` → `/practice/<id>/…` (same API as `practice.py`) | `interview-practice/practice.html` | sessions folder |
| Recorder | Your own video scripts, takes, trimmed download, Claude write and review | `features/studio.py` → `/api/studio…` | `web/js/studio.js`; `practice.html` + `prompter.js` | `studio/scripts.json`, sessions folder |
| Quiz | Quiz page, progress, Ask for more | `features/quiz.py` → `/quiz/<f>`, `/api/quiz/<f>`, `/api/quiz/<f>/requests` | `quiz.html` | `quiz.json`, `quiz-progress.json`, `quiz-requests.json` |
| Library | Study packs with docs, reading status and quiz | `library()` → `GET /api/library` | `showLibrary()` | `iv.PACKS` |
| Reading window | Markdown render, links, back trail, PDFs, text files | `iv.document()` → `GET /api/doc`, `/file/<path>` | `web/js/reader.js` | — |
| | Comments with Claude answers | `features/comments.py`, `features/answers.py` → `/api/comments` | `web/js/comments.js` | `comments.json` |
| | Highlights | `features/highlights.py` → `/api/highlights` | `web/js/comments.js` | `highlights.json` |
| | Reading status | `features/reading.py` → `POST /api/reading` | `web/js/reader.js` | `reading.json` |
| | Focus, full screen | — | `web/js/focus.js` | — |
| | Read aloud, Prepare audio | `features/speech.py` → `/api/speech…` | `web/js/speech.js` | `job-search/db/audio/` |
| Profile | First-run setup, resume drop, photo, pay and location rules, answers | `features/profile.py` → `/api/profile…` | `web/profile.html`, `web/js/profile.js` | `db/profile.json`, `db/profile/` |
| Export | Download PDF of a folder or its quiz | `scripts/study_pdf.py` → `GET /pdf/<folder>[/quiz]` | links | — |
| Phone | Tailscale access, gzip, Remote Control | `interview-practice/remote_access.py` | `onPhone` | `remote.json` |

## How to add something

- **A status or lane:** add it to `tracker.STATUSES` and the `schema.sql` CHECK constraint, then its lane in `model.LANES` (an assert stops the board starting until they agree). The page reads lanes from the server.
- **A drag rule:** add a line to `model.MOVES`. The first rule that matches wins.
- **A button on a card:** add it in `model.actions_for()` with `button("<act>", label)` or `skill(...)`, in the slot it belongs to. A skill button needs nothing more. Any other button needs a handler under its `<act>` name in the `bindActions({...})` call of `renderAppDetail` or `renderShortlistDetail` in `web/js/app.js`. Then add it to `test_board_model.py`.
- **A skill:** write its prompt function in `jobboard/skills.py`. It returns `None` where the skill can't run, which is also what hides its button. Then add a `Skill` to `SKILLS`.
- **A JSON file beside documents:** make a `core.JsonStore`. Don't write a new read/write/lock.
- **An endpoint:** add a line to `ROUTES` in `jobboard/server.py`. Give it a function that returns `(code, payload)`, or raises `Problem` to refuse the request.

## Tests

`python job-search/app/tests/run_all.py` runs every file, each in its own process; or run one file on its own. `test_board.py` covers the server; each feature module has its own `test_board_<module>.py`; `test_board_model.py` locks down which buttons each card shows; `test_tracker.py` covers the command-line tool. Tests import from `app/` (one `sys.path` line at the top of each file) and never touch `db/`.

## Not centralized yet

- **Two registries of running Claude sessions.** `RUNNING` in `jobboard/server.py` holds windows and the card-release rule; `features/terminal.Manager` holds terminals inside the board. The page merges them in `runChip()`. Merging them on the server would touch most of `test_board_terminal.py`.
- **The quiz page's own script** is still inline in `quiz.html`. It uses `web/js/core.js` but nothing else is shared with the board.
