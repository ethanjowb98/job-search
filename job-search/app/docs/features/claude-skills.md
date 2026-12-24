# Claude skills from the board

## What it does

▶ buttons start Claude Code on a task for a card. The task runs interactively, either inside the board or in a
separate terminal window. The board can start only the skills in its registry. Each prompt is built from the
database, never from text the page sends, except the user's own question for **Ask**.

| Skill id | Button | Cards | Runs when |
|---|---|---|---|
| `job-search` | ▶ Job search (header) | board-wide (`g`) | always; one at a time |
| `job-vet` | Vet / Re-vet | shortlist, application | always |
| `resume-tailor` | Tailor | shortlist, application | always |
| `apply-prefill` | To apply | application | status is Tailored, On hold or Backup |
| `check-mail` | Check email | application | after applying |
| `draft-reply` | Draft reply | application | an email (`contact` event) is logged |
| `close-out` | Clean up materials | application | status is closed and materials aren't deleted |
| `ask` | Ask box | shortlist, application | a question was typed |
| `ask-script` | Write script | shortlist, application | the card has that video ask |
| `video-review` | Review video | shortlist, application | that video ask has a recording |
| `interview-prep` | Prep | application | Screening or Interview |
| `interview-practice` | Practice | application | Screening or Interview |
| `interview-review` | Review recording | application | Screening or Interview, and a recording isn't reviewed |
| `interview-quiz` | Write quiz / Update quiz | application, study pack (`l`) | the folder has prep docs |

## How it works

1. A button posts `POST /api/run` with `{skill, kind, id, where, question}`.
2. `server.post_run()` → `launch()` checks that the skill and card kind are known and that no session is already
   running on the card. It then builds the prompt with `skills.prompt()`. A prompt function that returns `None`
   means the skill can't run on this card, and `can_run()` uses the same check to hide the button.
3. With `where: "board"` and `pywinpty` installed, the prompt runs in a terminal inside the board (see
   [claude-in-board.md](claude-in-board.md)). Otherwise it opens a minimized `claude` window with the prompt.
   The parent session's environment variables are removed (`terminal.PARENT_SESSION_VARS`).
4. From the phone, the session also gets `--remote-control <title>`, so it can be answered in the Claude app.
5. The page shows `skills.started_message()`. An **Ask** on an application also logs a `question` event.
6. A card is "running" until its window closes or the skill changes what it was started to change
   (`server.card_state()`, `running()`). For example, a vet changes the shortlist status, and an interview skill
   changes the prep doc, recording or review. A window left open therefore doesn't hide the card's next step.

**What the longer prompts tell Claude:**

- **To apply** opens the posting in Chrome and fills in the application form from the tailored folder. It never
  enters passwords and **never submits**: it stops on the review page.
- **Check email** reads Gmail for replies, logs `contact` events, and moves the status for clear-cut messages. It
  does the same for every other open application. It never replies and never creates drafts.
- **Draft reply** writes `reply-v<N>.txt` in the materials folder and creates a Gmail draft in the thread. It
  **never sends**.
- **Clean up** follows steps 2–4 of "Closing out an application" in `app/README.md`.
- **Ask** answers the question only. It must not change the tracker, files or accounts.

## Where it lives

| Part | File |
|---|---|
| Registry, prompts, can-run rule, titles, messages | `jobboard/skills.py` `SKILLS`, `Skill`, `Card`, `prompt()`, `can_run()`, `session_title()`, `started_message()` |
| Starting | `jobboard/server.py` `post_run()`, `launch()`, `RUNNING`, `running()`, `card_state()` |
| Buttons | `jobboard/model.py` `actions_for()`, `interview_actions()`, `pack_actions()` |
| Page | `web/js/app.js` `runSkill()`, `runChip()` |
| Endpoint | `POST /api/run` |

## Rules and limits

- Only skills in `SKILLS` can start. An unknown id or card kind is refused.
- There is one session per card at a time.
- A session inside the board needs the board's secret token. Without it, the page is told to reload.

## Tests

`tests/test_board.py` checks every prompt's wording, the can-run rules and the launch refusals.
`tests/test_board_model.py` checks that a button shows exactly when its skill can run.

## Changing it

Write a prompt function in `jobboard/skills.py` that returns `None` where the skill can't run, add a `Skill` to
`SKILLS`, and add its button in `model.actions_for()`. The page needs no change. If the skill's progress should
release the card, make sure `card_state()` covers what it changes.
