# Job-search tracker and job board

Applications, their history, skipped postings and feed sweeps live in one SQLite database. It replaced the Markdown tracker on 2026-11-07.

Run every command below from the `business/` folder. There's nothing to install: it needs Python 3.9 or later and no packages.

```
python job-search/app/tracker.py pipeline
```

## What's where

Paths are under `job-search/`. Code lives in `app/`, data in `db/`; [ARCHITECTURE.md](ARCHITECTURE.md) maps the code.

| Path | What it is | Edit it? |
|---|---|---|
| `app/tracker.py` | The command-line tool | |
| `app/board.py` | Starts the job board | |
| `app/comments.py`, `app/quiz.py` | Comments and quizzes from the command line | |
| `app/schema.sql` | Table and view definitions | Only to change the structure |
| `app/jobboard/` | The board's server (Python package) | |
| `app/web/` | The board's pages, scripts and styles | |
| `app/tests/` | Tests, all on temp copies, never on real data. `python job-search/app/tests/run_all.py` runs them all | |
| `app/docs/features/` | One doc per board feature, for whoever changes the code | When the feature changes |
| `app/tools/migrate.py`, `verify_migration.py` | One-off import from Markdown and its checks. Kept for the record | No need to run again |
| `db/jobs.db` | The database. Ignored by git | Through `tracker.py` |
| `db/tracker-dump.sql` | Text copy of all the data, rewritten after every change. **This is the copy in git** | No |
| `db/remote.json`, `db/audio/` | Phone access settings; prepared read-aloud audio. Ignored by git | |
| `data/job-tracker.md` | Generated view of the live pipeline | No, it gets overwritten |
| `data/open-shortlist.md` | Generated view of shortlisted postings awaiting a decision | No, it gets overwritten |
| `data/benefits.md`, `data/company-search-log.md` | Generated views of the `benefits`, `search_rounds` and `company_checks` tables | No, they get overwritten |
| `data/migrated-md-2026-11-07/` | The original Markdown files, unchanged | No, reference only |

Resumes, cover letters, `notes.md` and interview prep stay as files. The database stores their paths in `applications.materials`.

## Everyday commands

Short name used below: `T` means `python job-search/app/tracker.py`.

**Look things up** (these never change data)

| Command | Answers |
|---|---|
| `T pipeline` | What's open? Add `--status applied` to filter |
| `T show 66` | Everything about one application, with its timeline, newest first |
| `T seen "Binance"` | Have we handled this company, role or URL? Searches applications, skips and sweeps |
| `T seen "<posting URL>"` | Same, and matches the same job across link variants |
| `T due` | Which next actions are due or overdue? Add `--days 7` to look ahead |
| `T stale --days 14` | In-flight rows with no touch for 14 days |
| `T search "Lever"` | Search all history text |
| `T stats` | Counts by status and by week |
| `T filter shortlist --location "remote,Cebu" --since 2026-11-01` | Rows matching every condition given. Lists: `apps` (default), `shortlist`, `skipped`, `all`. A comma means "any of", a leading `!` means "none of". Also `--fit-min`, `--open`, `--untouched-days 21`, `--text`, `--exclude`, `--sort -fit_score`. See `T filter -h`, or ask me in plain English |

In `show`, a `~` after the date means the original text gave no date for that line, so it took the date of the line before it.

Output options for lookups: `--format json`, `--format csv`, and `--width 0` to stop long cells being cut off.

**Change things** (each one refreshes the dump and the generated views)

| Command | Does |
|---|---|
| `T add-app --company "Acme" --role "SDET" --url "..." --fit "8/12" --next "Apply" --materials "resume/tailored/<folder>/"` | Adds an application and prints its new ID. Refuses a URL already tracked |
| `T update 66 --status interview --detail "round 3" --next "Prep" --due 2026-11-20` | Changes fields. A status change is logged in the history automatically |
| `T update 66 --next ""` | An empty value clears a field |
| `T event 66 --type contact --body "Zak replied" --date 2026-11-08` | Adds a history line. The date defaults to today |
| `T close 20 --status ghosted --detail "no reply after two follow-ups"` | Closes a row. Add `--materials-deleted` if the files are gone |
| `T skip --company "Acme" --role "QA" --url "..." --reason "Onsite only"` | Logs a skipped posting |
| `T skip-bulk skips.json` | Logs a batch: a JSON list of `{company, role, url, reason, date}` |
| `T sweep-add --name feed-sweep-2026-11-08 --title "..." --body-file notes.md` | Records a sweep run |
| `T shortlist-add --sweep feed-sweep-2026-11-08 --company "Acme" --role "QA" --url "..." --note "why"` | Adds a shortlist row. For items needing your call, keep `to vet` and start the note with the question |
| `T shortlist-set --url "..." --status tailored --app 99` | Updates a shortlist row and links its tracker ID |

Normally you don't need to run these yourself: `/job-search`, `/job-vet`, `/resume-tailor`, `/interview-prep` and `/recruiter-reply` all use them. You can also just ask Claude, for example "who hasn't replied in 3 weeks?".

## Kanban board

How the board's code is laid out, and where to add a status, button, skill or endpoint: [ARCHITECTURE.md](ARCHITECTURE.md). One doc per feature: [docs/features/](docs/features/README.md).

```
python job-search/app/board.py        # opens http://127.0.0.1:8765
```

Once on a new machine, for Claude inside the board and formatted documents:
`python -m pip install pywinpty markdown`.

Every column is the same width. From left to right, the columns follow the whole funnel:

- **To vet:** shortlist rows with status `to vet`.
- **Vetted:** shortlist rows that passed `/job-vet` but aren't tailored yet. Shortlist cards have dashed borders, IDs like `S375`, and show the verdict and fit.
- **Tailored:** applications with status `saved`. A tailored shortlist row always links to one of these, so it isn't shown twice.
- **Applied → Backup:** the other open application statuses.
- **Rejected, Withdrawn, Ghosted, Closed:** hidden until you tick **Show closed** at the bottom of the filter list.
- **Skipped:** shortlist rows that were skipped, always shown last. This means the ~200 postings that made a shortlist and were then skipped. The 1,700 feed-triage skips in the `skipped` table aren't on the board. Query them with `T filter skipped ...`.

The header has a **▶ Job search** button. It starts Claude on `/job-search`, and the new shortlist rows appear in To vet as the skill saves them. Only one search session can run at a time. While one runs inside the board, the button reads **Job search: working**, **needs you** or **your turn**, and clicking it opens the session in the side panel.

Cards only show information, with no buttons. A card's location chip shows the place as written, plus the country when the text doesn't name one ("Makati, on-site · Philippines"). The country comes from a city lookup in `jobboard/server.py` (`CITY_COUNTRY`), so add a city there if a chip shows none.

**Search and filters** are one bar in the header (`web/js/filters.js`). Typing searches the cards. Click the bar (or press `/`) for the filter list, with the collapsible groups **Location** (countries), **Work setup** (Remote, Hybrid, On-site) and **Listed** (how long ago a shortlist card was swept; applications aren't affected), and **Show closed**. Location and Work setup also offer "Not stated", read from the same free-text location. While you type, matching filters are offered under the text search; picking one turns it into a chip and clears the text. Choices within a group widen the results, different groups narrow them, and each option's number is what you'd get with the other groups' picks applied. Remove a chip with **✕** or `Backspace` in an empty box; picks past the second show as **+N**. Arrows and `Enter` work in the list, `Esc` closes it. While anything narrows the board, the match count and **Clear** appear beside the bar. The board remembers your picks and open groups in this browser.

The rest of the header: **▶ Job search**, **Sessions** (below), the **⋯** menu (the **Claude in board** setting and the card counts) and a dot that is green while the page is in sync (hover for the time; words appear if the server is offline).

To act on a card, click it and use the buttons in its panel. You can also drag a card to another column: shortlist cards move between To vet, Vetted and Skipped, and application cards move between application columns. Dropping a To vet or Vetted card on Applied opens the Applied form. Two drops start a Claude session at once, the same as the panel's buttons: **To vet → Vetted** runs `/job-vet`, and **Vetted → Tailored** runs `/resume-tailor`. The card stays where it is until the skill writes to the tracker (an APPLY verdict moves it to Vetted; tailoring creates the application in Tailored). To move a card to Vetted without vetting, use **Mark vetted** in its panel. Dragging a Skipped card back to Vetted only restores it. A To vet card can't be dropped into Tailored. To reach a column that's off screen, hold the card near the board's left or right edge and the board scrolls, faster the closer you get.

**Cards** lead with the company and role (text in brackets moves to the panel; hover shows it all), then the due date with the next action, then fit, practice score, location and age. A red edge means overdue, amber means due within two days, and the open card is outlined.

**Panel layout**, top to bottom: title with status and a **Posting ↗** link; **Next step** with its due date; the **Interview** section (below); tabs **Details**, **History** (long entries fold, **Show more** opens them) and **Update** (the email and status forms); and an **action bar** that stays at the bottom.

**Button rules:** one filled (primary) button per view; outlined buttons are secondary; red text buttons end something and sit on the left of the action bar; **▶** means it opens a Claude window. Forms with few options (email kind, close outcome) show them all as radio choices. One-off forms (applied, skip, close) put **Cancel** and the submit button in the action bar.

The server decides each card's buttons (`jobboard/model.py` `actions_for`); `test_board_model.py` checks they match this table.

| Card | Action bar, left | Action bar, right (primary in bold) | In the panel |
|---|---|---|---|
| To vet | Skip, Posting closed | Mark applied, **▶ Vet** | Move to: Mark vetted |
| Vetted | Skip, Posting closed | Mark applied, ▶ Re-vet, **▶ Tailor** | Move to: To vet |
| Skipped | | **▶ Re-vet** | Move to: To vet, Mark vetted (un-skip) |
| Tailored, On hold, Backup | Rejected | Mark applied, **▶ To apply** | |
| Applied, no email logged | Rejected | Log email | |
| Applied, email logged | Rejected | Log email, Reply sent, **▶ Draft reply** | |
| Screening, Interview | Rejected | Log email (plus Reply sent and ▶ Draft reply once an email is logged) | Interview section holds the primary: **▶ Review recording**, else **▶ Prep** when there's no prep doc, else **▶ Practice** |
| Closed, materials not deleted | | **▶ Clean up materials** | |

- **▶ buttons** each start Claude Code interactively in `business/`, inside the board or in a separate window (see below). Chrome, bot-check pauses and questions all work either way. While a session is running on a card, the card shows a "Claude: …" tag and its button can't be clicked again. The board builds every prompt from the database and can only start these tasks (plus Job search):
  - **Vet / Re-vet:** `/job-vet <posting url>`.
  - **Tailor:** `/resume-tailor <posting url>`.
  - **To apply:** opens the posting in Chrome, goes through to the company's application form, and fills it in from the tailored folder (resume and cover-letter PDFs, `notes.md`) and the master resume. It follows the memory rules on the Chrome profile, bot checks, screening answers, availability and pre-filled letters. It never types passwords: it stops if a login is needed. **It never submits.** It stops on the review page, leaves the tab open and lists what it filled and what it wasn't sure of. You submit it yourself, then click **Mark applied**.
  - **Clean up:** steps 2–4 of "Closing out an application" below.
- **Email received:** the **Update** tab of any open application (or **Log email** in the action bar) has a form to paste an employer's email. Pick what it is (reply, screening invite, interview invite, offer, rejection), the received date, and optionally a next action and due date. **Log email** saves it as a `contact` history line and sets the status for screening, interview, offer or rejection (a rejection closes the card). **Log + ▶ Draft reply** does the same, then opens a Claude window that reads the thread with `tracker.py show`, drafts the reply following `/reply-voice` (and `/recruiter-reply` for comp or profile asks), saves it as `reply-v<N>.txt` in the materials folder, prints it, and creates a Gmail draft in the original thread, giving you the link to open it. It never sends. Once an application has a logged email, the panel also shows a **▶ Draft reply** button.
- **Mark applied:** dragging a Tailored, On hold or Backup card into Applied opens the same form. It asks for the applied date (today by default), the next action, a follow-up date (10 days out by default) and an optional note. Confirming sets the status to `applied`, records `applied_on`, logs an `applied` history line, and moves the posting's shortlist row to `applied`. Cancel leaves everything as it was.
- **✓ Applied (To vet / Vetted):** for a posting you applied to without `/resume-tailor`. It asks for the same fields as Mark applied, then creates the application as `applied` (source `shortlist S<id>`, with the fit, comp and URL from the row and no materials), links the row to it and sets the row to `applied`. The card moves to the Applied column.
- **✕ Skip:** dragging a To vet or Vetted card into Skipped opens the same form. It asks for the reason type (the skip-reason tag), why (required), the date (today by default) and an optional note. Confirming moves the row to Skipped with `SKIP (board <date>): <tag>: <why>` in its note and logs the posting in `skipped`.
- **⊘ Posting closed:** the posting stopped taking applications before you applied. It opens the Skip form with the `posting-closed` tag and a reason already filled in. The row moves to Skipped and the posting is logged in `skipped`.
- **Rejected:** dragging a card into a closed column opens the same form. It asks for the outcome, the date, the detail ("reported by user <date>" if left blank) and an optional note. Confirming runs `close`. If the card still has materials, a ticked checkbox then opens the Clean up window.
- **Board to DB:** every change runs through this tool's `update`, `close`, `event` or `shortlist-set` commands, so the history line, dump and generated views update just as they do from the command line. Closing a card runs `close`. Deleting the materials is left to the Claude cleanup window.
- **DB to board:** the page checks for changes every 2 seconds. Updates from `tracker.py`, a skill or a SQLite tool show up on their own, and the changed cards flash.
- The server listens only on this machine ([phone access](#on-your-phone) forwards to it over your private network). Stop it with Ctrl+C. Tests: `python job-search/app/tests/test_board.py`.
- The board holds its port alone: if 8765 is taken, it says so and stops (`--port` picks another).

**Claude in the board** (`features/terminal.py`, `web/js/sessions.js`). With **Claude in board** ticked in the **⋯** menu (the default), a skill button starts Claude inside the board, and the side panel stays as it was. A card with a session gets two tabs at the top of its panel, **Job** and **Claude**; **Claude** shows the terminal, in a panel of the same width. Job search has no card, so its panel is the terminal alone. Untick **Claude in board** to open separate terminal windows instead, which start minimized; the board also falls back to windows when `pywinpty` isn't installed.

- **Using it:** it is the normal Claude Code screen. Click in it and type; answer a question with the arrow keys and `Enter`, or a number key. `Shift+Enter` makes a new line, `Ctrl+V` pastes, `Ctrl+C` copies a selection (with none, it goes to Claude). `Esc` goes to Claude while the terminal has focus.
- **Finding sessions:** a card's **Claude** tag, the **Job search** button and the **Sessions** menu in the header (shown while any session exists) each open one. States are **working**, **needs you** (a question, plan or permission prompt), **your turn** (Claude finished replying) or **ended**. A session waiting on you turns the header buttons amber, tags its card **Claude needs you**, and counts in the window title. The states come from Claude Code hooks the board passes to its own sessions only (`features/notify.py`). A card with more than one session lists them above the terminal.
- **Controls:** the panel's **✕** only hides it. **End session** below the terminal stops Claude and everything it started, in one click (**Remove session** once it has ended). Up to 8 run at once.
- **Lifetime:** reloading or closing the browser tab doesn't end sessions; the board reconnects and replays them. **Stopping or restarting the board ends them.** Resume a lost one with `claude --resume` in `business/`.
- **Security:** typing into a session can run commands on this machine, so terminal requests need a secret created at each board start and present only in the board's own page, requests from other sites are refused, the page can't be framed or load outside scripts, and what you type is never logged. Only the board's listed skills can start a session.
- Terminal component: [xterm.js](web/vendor/xterm/README.md), stored in the repo so it works offline. Tests: `python job-search/app/tests/test_board_terminal.py`.

**Application files.** The **Details** tab lists the PDFs in the application's tailored folder (`resume/tailored/<folder>/`, as named in its materials): resume first, then cover letter. Click one to read it in the browser's PDF viewer inside the reading window; the **New tab ↗** tag beside the file name opens it on its own. The list is hidden when no such PDF is on disk.

**Recorder.** The **Recorder** button in the header holds your own video scripts (an intro, a pitch, a rehearsal) and the video asks of open postings. Write a script or press **▶ Write script** for Claude to draft it, then **● Record take**: the practice page opens with the script over your camera, scrolling on a timer or, with **Follow my voice**, as you speak. Takes can be played, downloaded (without the calibration seconds), reviewed, renamed, marked best and deleted. Scripts are in `job-search/studio/scripts.json`; details in [docs/features/recorder.md](docs/features/recorder.md).

**Library.** The **Library** button in the header opens the study packs that belong to no company (automation architecture, QA concepts, WebSockets) in the side panel: each pack's documents with reading status and a read count, its quiz once it has one, and **▶ Write quiz / Update quiz**. The documents open in the same reading window, so comments, highlights, focus and read aloud work as on a card. A pack is a folder in `interview-prep/` listed in `PACKS` in `features/interview.py`; add new ones at the end of that list. Tests: `python job-search/app/tests/test_board_library.py`.

**Download PDF.** Under a card's or a pack's documents, **Download PDF** makes one file of all that folder's documents;
beside **Take the quiz** it makes the quiz, questions first and the answer key after. Each is made fresh by
[`scripts/study_pdf.py`](../../scripts/study_pdf.py) (needs the `markdown` package and Microsoft Edge), which also runs
on its own: `python scripts/study_pdf.py [folder ...]`.

**Interview section** (`features/interview.py`). Cards in **Screening** and **Interview** have it at the top of the panel. Other cards show it only when they have prep docs or practice sessions, without the action buttons.

- **Documents:** the company's prep docs. The folder is the one the application's materials name (`interview-prep/<folder>/`), or the folder named after the company.
- **Highlights:** select text in a Markdown document, right-click (on a touch screen the menu appears by itself) and pick **yellow**, **green**, **blue** or **pink**. Click or tap a highlight to change its color or **Remove highlight**. A selection that runs into a highlight merges with it in the color you pick. Saved in `highlights.json` beside the documents (it goes into git with the folder); the document is never changed. If a highlighted passage is rewritten, its highlight stops showing. Not for PDFs. Tests: `python job-search/app/tests/test_board_highlights.py`.
- **Reading status:** each document is **To read**, **Reading** or **Read**; change it in the list or at the top of the reading window (not shown in focus mode). The list counts how many are read. It changes only when you change it. Saved in `reading.json` beside the documents (it goes into git with the folder, and goes away when everything is back to **To read**).
- **▶ Prep / ▶ Practice / ▶ Review:** Claude sessions on `/interview-prep`, `/interview-practice` and `/interview-review`. Review appears only when a recording hasn't been reviewed. The practice page opens in its own tab, served by the board at `/practice/<session>/` (no separate port), so the Claude session can end once the page is open.
- **Study quiz:** when a prep folder has a `quiz.json`, the card shows what you know, what to review and **Take the quiz** (`/quiz/<folder>`, a page of its own). Answers are saved to `quiz-progress.json` in that folder (not committed). **‹ Previous question** goes back through the round, showing each question as you left it. An answer stays as given; only a typed answer still offering **I was right** can be overruled when you come back to it. **Read this in the study notes** opens the document in the same reading window as the board, with everything below (comments, highlights, reading status, read aloud, focus, full screen). **▶ Write quiz / Update quiz** runs `/interview-quiz`. To ask for more questions, use **Ask for more** on the quiz page (while answering, per topic on the result screen, or under the start screen), pick a topic and say what you want. Requests are saved to `quiz-requests.json` (not committed), counted on the card, and written when you next run **Update quiz**, which then clears them. Check a quiz and list its requests with `python job-search/app/quiz.py <folder>`; tests: `python job-search/app/tests/test_board_quiz.py`.
- **Practice sessions:** date, score, voice and camera ratings, **Review report** and **Recording**. A session belongs to the `tracker_id` in its `questions.json` (without one, to the company). The latest score also shows on the card.
- **↻ Retry:** opens the practice page on the same questions, without Claude. The earlier recording is kept (a new take gets its own folder). Don't restart the board mid-recording: the page stops saving, and what was uploaded is turned into a video at the board's next start.
- **Delete session / Delete recording:** asks first; everything deleted goes to the Recycle Bin. An unreviewed session is removed entirely (**Delete session**). A reviewed one first loses only its video, stills and transcript (**Delete recording**) and keeps its report and score; **Delete session** then removes the rest. Refused while that session is recording, converting or under review.
- **Comments:** in the reading window, highlight text in a Markdown document, right-click and choose **Comment**, or open the panel and press **Ask about this document**. **Ask Claude** (**Ctrl+Enter**) gets an answer in the thread; **Save note** keeps it to yourself (**Esc** cancels). The passage stays highlighted with its thread beside it; click either one to find the other. An answer arrives folded, marked **answered**, so it waits until you're ready; click **▾ Claude** above an answer to collapse it to its first line (remembered in this browser), **Follow up** continues the thread, and a thread can be edited (your first note) or deleted. Threads are saved in `comments.json` beside the document, which is never changed (the file goes into git with the folder, and goes away with its last comment). If the passage is later rewritten, the comment stays listed and says so. From any session, `python job-search/app/comments.py [part of a path]` lists them and `... reply <id> "text"` (or `@file` for several lines) adds to a thread. Tests: `python job-search/app/tests/test_board_comments.py`.
- **How answers are produced:** the board runs `claude -p` in the background (`features/answers.py`; Sonnet, medium effort, about 10 seconds), sending the document, the passage and the thread. **Each answer counts against your Claude usage.** It can only read files in that document's folder and search the web: it has no tool that writes or runs anything, can't fetch web addresses, and loads no `CLAUDE.md`, skills, memory or MCP servers. It runs two at a time; **Stop** cancels one, and restarting the board drops any still waiting (press **Ask Claude** again). Tests: `python job-search/app/tests/test_board_answers.py`.
- **Focus:** the **Focus** button in the reading window goes full screen and shows one section at a time (**3 of 8**), with everything dimmed except the paragraph you're on. The light follows scrolling, a click, **↑ ↓**, or the voice while reading aloud; **← →** or **‹ ›** change section. The comments panel is hidden: it appears only while you write a comment, or when you press the **answered** button. **Esc** or **Exit focus** leaves.
- **Full screen:** the **Full screen** button fills the screen with the whole document or PDF: nothing is dimmed or split, and comments, read aloud and reading status stay. It stays on as you follow links or go **Back**. **Focus** works from inside it, and **Exit focus** returns to full screen. **Esc** or **Exit full screen** leaves (in the browser's full screen, **Esc** leaves focus too).
- **Read aloud:** **▶ Listen** in the reading window reads the document from what's on screen, highlighting each sentence and scrolling along. To start somewhere in particular, highlight from that point, right-click and choose **▶ Read from here** (or press Listen); it reads from there to the end. The right-click menu on highlighted text also has **Copy**; hold **Shift** while right-clicking for the browser's own menu. **Pause** and resume, **Stop**, and pick the speed and voice (both remembered) in the **▾** menu next to Listen. Code blocks are skipped. The voices are [Kokoro](https://github.com/thewh1teagle/kokoro-onnx), generated on this laptop (`features/speech.py`) with the interview practice page's worker, models and `uv`, so no text leaves it. The first sentence takes a few seconds while the model loads; speeds above 1.25× may pause between sentences. A busy processor (a game, for example) makes it generate slower than it speaks, with long pauses. In focus mode it stops at the end of a section and prepares the next one's first sentences. Words it reads wrongly can be respelled in `interview-practice/voice.py`. Tests: `python job-search/app/tests/test_board_speech.py`.
- **Prepare audio** (in the **▾** menu, which is highlighted while it works): generates the whole open document in the selected voice ahead of time, so reading it later has no waits. The button shows how many sentences are done and roughly how long is left; press it again to stop, and again later to carry on. It keeps going if you close the document or the tab, while the board is running and the laptop is awake. One document is prepared at a time (others wait their turn), and a sentence you're listening to goes first. **✓ Audio ready** means the whole document is there. The audio is kept in `db/audio/` (not in git, capped at 700 MB, least recently used dropped first), survives board restarts, and an edited document only needs its changed sentences. Another voice needs its own audio, and changing `interview-practice/voice.py` starts it afresh. The button is hidden in focus mode.
- **Reading window:** documents and reports open formatted, over the board or the quiz page (one window for both: `web/reader.html`, `.css` and `.js`). The toolbar has back and the title on the left, then reading status, read aloud, **Focus** and **Full screen**, then **Comments** and close. Links to other documents open in the same window (**←** retraces them), folders open their `README.md`, PDFs, recordings and websites open in a new tab, text files show as plain text, and deleted files say so. Only documents, text files, PDFs, images and recordings inside `job-search/` open; anything else, including the database, is refused. Formatting needs the `markdown` package (`python -m pip install markdown`); without it documents show as plain text.

## On your phone

The board stays on the laptop. [Tailscale](https://tailscale.com/pricing) (free Personal plan) lets your phone reach it over a private network. Nothing calls the Claude API: sessions and comment answers run the `claude` CLI on the laptop, on your subscription. **The laptop must be on and awake, with the board running.**

### Set up once

1. Install Tailscale on the laptop and the phone and sign in to the same account. Turn on two-factor sign-in for that account.
2. In the Tailscale admin console, give the laptop a neutral machine name, then enable **MagicDNS** and **HTTPS certificates**. Certificate names are publicly logged, so the name shouldn't identify you.
3. On the laptop, forward the board (`--bg` keeps it across restarts). The practice page is served by the board, so it needs nothing more:

   ```powershell
   tailscale serve --bg 8765
   ```

   A practice page that `practice.py` serves on its own (port 8770, when the board isn't running) isn't reachable from the phone.

   `tailscale serve status` shows what is forwarded; `tailscale serve reset` removes it.
4. Create `job-search/db/remote.json` (not in git) with the laptop's full Tailscale name and the login `tailscale status` shows for you:

   ```json
   {"host": "<machine>.<tailnet>.ts.net", "login": "you@example.com"}
   ```
5. Restart the board. It prints `On your phone: https://...`. Open that address on the phone.
6. Install the Claude app on the phone and sign in to the same Claude account.
7. Keep the laptop awake while plugged in (Windows power settings: no sleep, and nothing on closing the lid). `scripts/start-board.ps1` starts the board minimized; its first lines say how to run it at sign-in.

### Using it

- **Claude:** a skill button tapped on the phone starts the session with [Remote Control](https://code.claude.com/docs/en/remote-control), so it appears in the Claude app under the card's session name. Answer questions and permission prompts there. The card still shows the terminal. For a session started on the laptop, type `/remote-control` in it.
- **Chrome skills** (Job search, To apply) drive the laptop's Chrome. A login or CAPTCHA has to be cleared at the laptop.
- **Cards** don't drag on a touch screen; use the buttons in the card's panel.
- **Typing a comment** fits the reading window above the on-screen keyboard: the toolbar and other comments are hidden until you save, cancel or tap the document.
- **Slow to respond?** The first tap after the phone has been idle can take a few seconds while Tailscale reconnects. Set the Tailscale app's Android battery setting to **Unrestricted** so it isn't put to sleep.
- **Comments:** select text in a document and the menu appears under it.
- **Practice:** **Open recorder** or **↻ Retry** on the card, then tap **Open practice page**. After **▶ Practice**, Claude gives the phone link in its reply. The recording uploads to the laptop as you go, at about 20 MB a minute. Keep the screen on and the browser in front; landscape gives a wider picture.

### Security

Anyone who can open the board can run commands on the laptop. The servers accept the phone only through `tailscale serve`, under the laptop's Tailscale name, from your login (`interview-practice/remote_access.py`). Keep only your own devices on the tailnet, lock the phone, and **never use Tailscale Funnel**, which publishes to the whole internet. To turn phone access off, delete `remote.json`.

## Accessing the SQL

**1. Through the tool (recommended).** Read-only unless you add `--write`, so a typo can't damage anything:

```
python job-search/app/tracker.py sql "SELECT company, status FROM applications WHERE status = 'interview'"
```

To change data with raw SQL, add `--write`. The exports refresh automatically:

```
python job-search/app/tracker.py sql "UPDATE shortlist SET note = 'APPLY 8/12' WHERE id = 170" --write
```

**2. The SQLite shell.** Good for exploring:

```
sqlite3 job-search/db/jobs.db
.tables
.schema applications
.mode box
SELECT * FROM v_pipeline LIMIT 5;
.quit
```

**3. A visual tool.** Open `job-search/db/jobs.db` in [DB Browser for SQLite](https://sqlitebrowser.org/) or the VS Code "SQLite Viewer" extension to browse it like a spreadsheet.

**If you change data in option 2 or 3,** run `python job-search/app/tracker.py export` afterwards. Those tools can't refresh the dump or views, and until you do, the change isn't in the copy that git keeps.

### Useful queries

```sql
-- Interview pipeline, furthest along first
SELECT id, company, status, next_action FROM v_pipeline WHERE status IN ('offer','interview','screening');

-- Applied but no touch in 3 weeks
SELECT id, company, last_touch FROM v_pipeline
WHERE status = 'applied' AND last_touch <= date('now', '-21 days') ORDER BY last_touch;

-- Saved with materials ready, best fit first
SELECT id, company, role, fit_score FROM v_pipeline WHERE status = 'saved' ORDER BY fit_score DESC;

-- Which share of submitted applications got past "applied"?
SELECT COUNT(*) AS submitted,
       SUM(status IN ('screening','interview','offer','accepted')) AS progressed,
       ROUND(100.0 * SUM(status IN ('screening','interview','offer','accepted')) / COUNT(*), 1) AS pct
FROM applications WHERE applied_on IS NOT NULL;

-- What's the most common reason for a skip?
SELECT CASE WHEN reason LIKE '%location%' THEN 'location'
            WHEN reason LIKE '%floor%' OR reason LIKE '%comp%' THEN 'pay'
            WHEN reason LIKE '%manual%' THEN 'manual QA'
            ELSE 'other' END AS why, COUNT(*) AS n
FROM skipped GROUP BY why ORDER BY n DESC;

-- Every question to ask a company at first contact
SELECT body FROM events WHERE application_id = 66 AND type = 'question';

-- Full timeline for one application
SELECT event_date, type, body FROM events
WHERE application_id = 66 AND type <> 'legacy_import' ORDER BY event_date DESC, id;
```

## Schema

```
applications 1 ──── many events
applications 1 ──── many shortlist (optional link)
sweeps       1 ──── many shortlist
skipped      (stands alone)
```

### `applications`: one row per application, current state only

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | The tracker ID, as in `[97]`. Assigned automatically, never reused |
| `applied_on` | TEXT | `YYYY-MM-DD`. Empty until submitted, or if never recorded |
| `company` | TEXT, required | |
| `role` | TEXT, required | |
| `source` | TEXT | Where it was found |
| `url` | TEXT | As captured; a few are notes such as "not captured" |
| `url_key` | TEXT, unique | Normalised for matching, such as `linkedin:4482481965` |
| `comp` | TEXT | Posted pay and target, free text |
| `fit_score` | INTEGER | Out of 12. The latest score when `fit` has several |
| `fit` | TEXT | Original fit text |
| `status` | TEXT, required | One of the values below |
| `status_detail` | TEXT | Free text, such as "round 2 done 2026-10-30" |
| `next_action` | TEXT | Short: only the very next step |
| `next_due` | TEXT | `YYYY-MM-DD`, if the step has a date |
| `materials` | TEXT | Paths under `job-search/`, or "deleted <date>" |

**Status values:** `saved`, `applied`, `screening`, `interview`, `offer`, `accepted`, `rejected`, `withdrawn`, `ghosted`, `closed`, `backup`, `on_hold`. The database refuses anything else. `closed` means the posting ended, or it was closed without a decision either way.

### `events`: the history, one row per thing that happened

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | |
| `application_id` | INTEGER, required | Links to `applications.id` |
| `event_date` | TEXT, required | `YYYY-MM-DD` |
| `type` | TEXT, required | One of the values below |
| `body` | TEXT, required | Free text, any length |
| `date_inferred` | INTEGER | `1` when the source text gave no date for this line |

**Event types:** `applied`, `status_change`, `contact`, `form_answers`, `tailored`, `vet`, `reputation`, `gap`, `question`, `note`, `legacy_import`.

### `skipped`: postings rejected before applying

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | |
| `skip_date` | TEXT | |
| `company` | TEXT, required | |
| `role` | TEXT | |
| `url`, `url_key` | TEXT | As in `applications`, but not unique: some postings were logged twice |
| `reason` | TEXT, required | |
| `source_file` | TEXT | Original MD file; empty for newer rows |

### `sweeps`: one row per feed-sweep run

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | |
| `name` | TEXT, required, unique | Such as `feed-sweep-2026-11-07` |
| `sweep_date` | TEXT | |
| `title` | TEXT | |
| `body` | TEXT | Run notes. For migrated sweeps, the whole original file |

### `shortlist`: rows from sweep tables

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | |
| `sweep_id` | INTEGER, required | Links to `sweeps.id` |
| `section` | TEXT | Heading the row sat under |
| `row_no` | TEXT | The `#` in the sweep |
| `company`, `role`, `location`, `comp`, `note` | TEXT | |
| `url`, `url_key` | TEXT | |
| `status` | TEXT | `to vet`, `vetted`, `tailored`, `applied`, `skipped`. Empty on the older sweeps, and free text on some |
| `application_id` | INTEGER | Links to `applications.id` once tailored |
| `raw` | TEXT | Original row as JSON. Migrated rows only |

### `benefits`: advertised employer benefits, for comparing

| Column | Type | Notes |
|---|---|---|
| `id` | INTEGER, primary key | |
| `employer`, `role`, `seen_date` | TEXT | `role` carries the tracker or shortlist ID, e.g. `SDET [195]` |
| `health`, `leave_days`, `equipment`, `salary`, `shift` | TEXT | The summary-table columns |
| `heading`, `details` | TEXT | The employer's section in the view: title, and Markdown (Source line, bullets, questions to ask). Empty heading = summary row only |

Add with `tracker.py benefit-add --employer ... [--details-file f.md]`; change with `tracker.py sql --write "UPDATE benefits ..."`.

### `search_rounds` and `company_checks`: career-page checks

One round per search pass (`heading`, plus `intro` and `outro` prose); one check per company (`company`, `status`: `no role`, `skipped: <reason>`, `unverified` or free text). Add with `tracker.py check-add --round "Round 14 — 2026-12-24" --company X --status "no role"` (the round is created on first use). `tracker.py seen <name>` lists a company's checks.

### Views: saved queries you can treat as tables

| View | Gives |
|---|---|
| `v_applications` | Every application plus `last_touch` (latest event date) and `is_open` |
| `v_pipeline` | Open applications, short columns, furthest along first |
| `v_seen` | Applications, skips and shortlist rows in one list, for duplicate checks |
| `v_open_shortlist` | Shortlist rows with status `to vet` |

## Closing out an application

When an application is rejected, withdrawn, ghosted or its posting closes, do all of this in one pass:

1. **Close the row:** `T close <id> --status rejected --detail "reported by user <date>" --materials-deleted`. Its history stays in the database, and `T seen` will still recognise a repost.
2. **Delete the materials:** `resume/tailored/<folder>/`, `interview-prep/<company>/` and the company's entry in `data/tracker/archive-*.md`. Warn the user first if any of those are untracked in git, because they can't be recovered.
3. **Scrub mentions** (`grep -rli "<company>" job-search .claude`, ignoring `db/`, `app/` and `data/migrated-md-2026-11-07/`): status lines in `01-target-and-comp.md`, `data/company-search-log.md`, the `interview-prep/README.md` row and the folder list in `interview-prep/step-playbooks.md`. Leave any note about a *different* open role at the same company, reworded to say the earlier application was rejected.
4. Don't add the company to the `client-blocklist` memory unless it was a scam or bad-faith process.

There are no counts to fix any more.

## Backups and recovery

- **Git keeps `tracker-dump.sql`, not `jobs.db`.** Your data is only backed up once that file is committed.
- **If `jobs.db` is lost or damaged:** just run any command. A missing database rebuilds itself from the dump. To force a rebuild of one that exists: `T restore --force`.
- **To undo a bad change:** restore the dump from git (`git checkout -- job-search/db/tracker-dump.sql`), then run `T restore --force`. This returns to the last commit, so anything since then is lost.

## Changing the structure

To add a column or table, change `schema.sql` and apply the same `ALTER TABLE` with `T sql "..." --write`. New columns are picked up by the dump automatically. New tables also need adding to `TABLES` in `tracker.py`.

After changing `tracker.py`, run `python job-search/app/tests/test_tracker.py`.

## How the migration worked

- **Imported:** 82 live and 11 closed applications, 443 skipped postings, 14 sweeps and 182 shortlist rows.
- **History:** each live row's long cell was split at sentence boundaries, and neighbouring lines of the same type were merged. The wording is unchanged, and `verify_migration.py` confirms the text matches the original for all 82 rows. The `next_action` values were written by hand.
- **Event types and inferred dates are best guesses.** The split and the `type` come from keyword rules, so a line can be filed under the wrong type. Where it matters, `T show <id> --legacy` shows the original cell.
- **Closed rows** keep their text as a single `note` event, as they were already condensed.
- **ID change:** Foundry for Good (closed) moved from 57 to 98, because it shared 57 with Tether (live). Tether keeps 57. The 2026-10-29 sweep notes still say "closed #57".
- **`applied_on`** was filled in from each row's history where the original cell was blank. ID 53 stays empty because the date was never recorded.
- **Search** uses plain `LIKE`. The data is small enough that full-text search isn't needed.
