# Phone access

## What it does

The board stays on the laptop, and the phone reaches it over a private Tailscale network. From the phone:

- skill buttons start sessions with Remote Control, so they can be answered in the Claude app
- the practice pages open on the phone, and the recording uploads as you go
- the reading window fits above the on-screen keyboard

Setup steps are in [../../README.md](../../README.md#on-your-phone).

## How it works

- The board and practice servers listen on `127.0.0.1` only. `tailscale serve` forwards HTTPS on the laptop's
  Tailscale name to them.
- `interview-practice/remote_access.py`:
  - reads `db/remote.json`, which holds the host name and the user's Tailscale login
  - `kind(headers)` classifies each request as `local`, `remote` or refused (`None`)
  - `origin_ok()` checks a POST's origin
  - `url()` and `practice_url()` build the phone's addresses
- `server.Handler` refuses any GET whose host isn't known, and any POST that also lacks a same-site origin or the
  `X-Board: 1` header.
- Requests from `remote`:
  - start Claude with `--remote-control` (see [claude-skills.md](claude-skills.md))
  - get practice addresses on forwarded ports through `phone_practice()`
  - get JSON and text over 1 kB gzipped (`_send`)
- On the page, `onPhone` in `app.js` (any host other than localhost) turns on the phone layout and the
  **Open recorder** button.

## Where it lives

| Part | File |
|---|---|
| Who may connect, addresses | `job-search/interview-practice/remote_access.py` (`config`, `kind`, `origin_ok`, `url`, `practice_url`, `PRACTICE_PORTS`) |
| Request checks, gzip | `jobboard/server.py` `Handler.do_GET`, `do_POST`, `_send` |
| Practice on the phone | `jobboard/server.py` `phone_practice()` |
| Page | `web/js/app.js` `onPhone`, `onTouch` |
| Data | `db/remote.json` (not in git; delete it to turn phone access off) |

## Rules and limits

- **Anyone who can open the board can run commands on the laptop.** Only `tailscale serve` from your own login is
  accepted. Never use Tailscale Funnel.
- Practice ports are 8770–8774 (`PRACTICE_PORTS`). If all of them are busy, the phone is told to close an old
  practice page.
- The laptop must be on and awake, with the board running.

## Tests

`tests/test_board.py` covers the host, origin and header checks and the remote address building.

## Changing it

- **A new port for the phone:** forward it with `tailscale serve` and add it to `PRACTICE_PORTS`.
- **A new endpoint:** it is covered by the same checks automatically, as long as it goes through `ROUTES`.
