# Claude inside the board

## What it does

With **Claude in board** ticked in the **⋯** menu (the default), a skill button runs Claude Code in a terminal inside
the board instead of in a separate window. A card with a session gets **Job** and **Claude** tabs at the top of its
panel. The **Sessions** menu in the header lists every session, and the **Job search** button opens its own.

Each session has a state:

- **working**
- **needs you** (a question, plan or permission prompt)
- **your turn** (Claude finished replying)
- **ended**

A session waiting on you turns the header amber and tags its card.

## How it works

1. `launch()` calls `TERMS.start(key, title, prompt, cwd, board_url)`. `Manager.start()` in
   `features/terminal.py` starts `claude` in a pseudo-terminal through `pywinpty`. It passes hook settings
   (`hook_settings()`) that run `features/notify.py`, with `BOARD_NOTIFY_URL` and a hook key that belongs to this
   session only.
2. Claude Code's hooks run `notify.py working|waiting|idle|notification`. The script posts the state to
   `POST /api/term/<id>/state` with that session's `X-Hook-Key`. A notification counts as **needs you** only when
   it is a permission request. The script prints nothing and always exits 0, so it never changes what Claude does.
3. The page streams output from `GET /api/term/<id>/stream`. Up to `BUFFER_LIMIT` (2 MB) of output is kept per
   session and replayed on reconnect. Keys go to `POST /api/term/<id>/input`. There are also `resize`, `stop`
   (End session: stops Claude and everything it started) and `close` (Remove session).
4. `/api/board` sends `terms` (`Manager.list()`) and `terminal` (whether `pywinpty` is available).
   `web/js/sessions.js` keeps one xterm.js terminal per session. `runChip()` in `app.js` merges these terminals
   with the separate windows in `running`.

## Where it lives

| Part | File |
|---|---|
| Sessions, pseudo-terminal, buffer, states | `jobboard/features/terminal.py` `Manager`, `Session`, `hook_settings()`, `MAX_RUNNING`, `BUFFER_LIMIT` |
| Hook script | `jobboard/features/notify.py` |
| Endpoints | `GET /api/term/<id>/stream`; `POST /api/term/<id>/(input\|resize\|stop\|close\|state)` in `jobboard/server.py` `post_term()`, `get_stream()` |
| Page | `web/js/sessions.js` (`Sessions`: `create`, `show`, `hide`, `drop`, `sync`); `web/js/app.js` `renderSessionButtons()`, `runChip()` |
| Terminal component | `web/vendor/xterm/` (kept in the repo, so it works offline) |
| Setting | browser storage `board.inBoard` |

## Rules and limits

- At most `MAX_RUNNING` (8) sessions run at once.
- Sessions live in the board's memory. Reloading the tab keeps them, but **stopping or restarting the board ends
  them**. A lost session can be resumed with `claude --resume` in `business/`.
- **Security:**
  - Terminal requests need `X-Term-Token`, a secret made at each board start and present only in the board's page.
  - Every POST needs a known host, a same-site origin and the `X-Board: 1` header.
  - The state endpoint takes only the session's own hook key.
  - What you type is never logged: `Handler.log_message` skips `/api/term/`.
- Without `pywinpty`, or with the setting unticked, sessions open in separate windows.

## Tests

`tests/test_board_terminal.py` covers starting, the session limit, the buffer and replay, state changes from the
hook, the token checks, and ending sessions.

## Changing it

- There are still two session registries: `server.RUNNING` for windows and `terminal.Manager` for terminals. See
  "Not centralized yet" in ARCHITECTURE.md before adding a third kind.
- **A new state:** add it to `terminal.STATES`, map it in `notify.state_for()`, and add its label in
  `Sessions.LABEL`.
