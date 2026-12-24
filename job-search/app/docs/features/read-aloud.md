# Read aloud and Prepare audio

## What it does

- **▶ Listen** in the reading window reads the document aloud from what's on screen. It highlights each sentence
  and scrolls along.
- **▶ Read from here**, in the right-click menu, starts from a selection.
- **Pause**, **Stop**, speed and voice are in the **▾** menu. Speed and voice are remembered.
- **Prepare audio** generates the whole document ahead of time, so later listening has no waits. It shows progress
  and keeps going after the tab closes.

The voices are Kokoro, generated on the laptop, so no text leaves it.

## How it works

- **Page (`web/js/speech.js`, `Speech`):**
  - `collect()` gathers readable blocks, skipping code blocks and other focus sections.
  - `sentences()` splits them with `Intl.Segmenter`.
  - `clip(i)` fetches each sentence's audio and plays them in order. The next ones are fetched ahead while one
    plays.
- **Server (`features/speech.py`, `Reader`):**
  - `POST /api/speech` (`say()`) generates one sentence and returns its clip name.
  - `GET /api/speech/<name>` serves the audio.
  - `GET /api/speech` (`info()`) lists the voices and the progress of any preparing.
  - Generation uses the interview practice page's voice worker (`interview-practice/voice.py`), its models and
    `uv`.
  - A clip's name is a hash of the text and voice (`clip_name()`), so an edited document needs only its changed
    sentences.
- **Prepare audio:** `POST /api/speech/prepare` queues a `Job` for the whole document. One background worker
  (`work()`, `generate()`) makes the clips one document at a time. A sentence you're listening to goes first.
  Clips are saved in `db/audio/`.

## Where it lives

| Part | File |
|---|---|
| Server | `jobboard/features/speech.py` (`Reader`, `Job`, `VOICES`, `CLIPS`, `PREPARED`, `KEEP`, `PREPARED_LIMIT`, `LONGEST`, `MOST`) |
| Endpoints | `GET /api/speech`, `GET /api/speech/<clip>`, `POST /api/speech` (limit 10 kB), `POST /api/speech/prepare` (limit 2 MB) |
| Page | `web/js/speech.js`; settings in browser storage `board.speech.*` |
| Voice engine | `interview-practice/voice.py` (respellings for words it reads wrongly) |
| Data | temp clips in `%TEMP%/job-board-speech/` (newest `KEEP` = 200); prepared clips in `db/audio/` (not in git) |

## Rules and limits

- A sentence can be up to `LONGEST` (600) characters, and a document up to `MOST` (4,000) sentences.
- `db/audio/` is capped at `PREPARED_LIMIT` (700 MB). The least recently used clips are dropped first.
- When the voice worker is unavailable, requests get 503 (`VoiceError`), and the page says so.
- Changing `voice.py` starts every voice's audio afresh.
- The first sentence waits a few seconds while the model loads. A busy processor makes generation slower than
  speech.

## Tests

`tests/test_board_speech.py` covers clip naming, limits, pruning, the prepare queue and the endpoints, using a
fake voice command.

## Changing it

- **A new voice:** add it to `VOICES`. It needs no other change, but it gets its own audio.
- **A word read wrongly:** respell it in `interview-practice/voice.py`.
