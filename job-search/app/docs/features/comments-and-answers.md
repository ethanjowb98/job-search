# Comments and Claude's answers

## What it does

In the reading window, select text in a Markdown document and choose **Comment**, or press **Ask about this
document**. Then either:

- **Ask Claude** (`Ctrl+Enter`): Claude answers in the thread.
- **Save note:** keeps it to yourself.

The passage stays marked, with its thread beside it. You can follow up, edit or delete a thread. Answers arrive
folded and marked **answered**. From any terminal, `app/comments.py` lists comments and adds replies, which is how
skills answer them.

## How it works

- **Storage:** `comments.json` beside the document, holding one list per document (`core.JsonStore`). A comment
  stores the quote with its prefix and suffix, which is how it finds its place again. The document itself is never
  changed. If the passage is later rewritten, the comment stays listed and says the passage can't be found.
- **Changes:** `POST /api/comments` → `Answers.change(body)` (`features/answers.py`) → `features/comments.change()`
  can add, follow up, edit or delete. Asking Claude queues an answer.
- **Answers:** `Answers.run()` runs `claude -p` in the background with Sonnet at medium effort. It sends the
  document (up to `LONGEST_DOC`, 150,000 characters), the passage and the thread (`prompt_for()`), under the
  `SYSTEM` prompt. The tools are only `Read, Grep, Glob, WebSearch`, limited to that document's folder. It loads no
  `CLAUDE.md`, skills, memory or MCP servers. `AT_ONCE` (2) run at a time, and each times out after `TIMEOUT`
  (240 s). **Stop** cancels one.
- **Reading:** `GET /api/comments?path=` → `Answers.for_document()`, which shows which answers are still waiting.
- **Page:** `web/js/comments.js` (`Comments`) works out where each quote is (`flatten`, `locate`), draws the marks
  with the CSS Highlight API, places the threads, and handles the right-click menu, keys and folding.

## Where it lives

| Part | File |
|---|---|
| Threads, limits, command line | `jobboard/features/comments.py` (`STORE`, `LIMITS`, `change`, `reply`, `listing`, `main`); `app/comments.py` |
| Claude answers | `jobboard/features/answers.py` (`Answers`, `TOOLS`, `TIMEOUT`, `AT_ONCE`, `LONGEST_DOC`, `SYSTEM`, `prompt_for`) |
| Endpoints | `GET /api/comments`, `POST /api/comments` |
| Page | `web/js/comments.js` |
| Data | `<folder>/comments.json`, which goes into git with the folder and is deleted with its last comment. Folded state is in browser storage |

## Rules and limits

- Text limits are in `comments.LIMITS`: quote 2,000, note 5,000, reply 20,000 characters.
- **Each answer counts against Claude usage.**
- The answerer has no `WebFetch` and no tool that writes or runs anything, because a web address would be a way for
  text to leave the machine.
- Restarting the board drops answers that were still waiting. Press **Ask Claude** again.

## Tests

`tests/test_board_comments.py` covers storage, limits and the command line. `tests/test_board_answers.py` covers
the answer queue, prompt, tools and stopping.

## Changing it

- **A new comment field:** add it with a limit in `LIMITS` and handle it in `change()`. The page shows it in
  `card()` in `comments.js`.
- **Changes to what the answerer may do:** edit `TOOLS` and `argv()` in `answers.py`, and update the README's
  description of what it can access.
