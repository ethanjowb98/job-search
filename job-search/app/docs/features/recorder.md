# Recorder

## What it does

**Recorder** in the header opens your own video scripts in the side panel: an intro or pitch, a rehearsal, anything
you read to camera. Each script has:

- **Write script / Rewrite script:** Claude drafts it from the master resume and your notes, to the time limit.
- **● Record take:** opens the practice page with the script over your camera.
- **Takes:** **▶ Play**, **Download**, **▶ Review**, **Review report**, **☆ Best**, **Rename**, **Delete**.

The list also shows the video asks of postings still in play, with **● Record** and a link to the card.

## How it works

- Scripts are in `job-search/studio/scripts.json`. `features/studio.py` is the only code that writes it; Claude saves
  through `python job-search/app/studio.py set-script <id> --file <path>`.
- A take is a practice session folder whose `questions.json` has `mode: "video-ask"` and `script_id`, with no company
  or tracker ID, so it never appears on a card. `server.new_take()` makes the folder, for scripts and posting asks
  alike: a folder never recorded is reused; otherwise a new one, so each take keeps the script it was read from.
- A take's name and best mark are in `take.json` in its folder. There is one best per script.
- **Download** is the speaking part only. A take records nothing during its 3-2-1 count-in, which shows over the camera. Takes made before that change start with about 4.5 s of "Get ready" and calibration, and Download cuts those seconds off.
- **↻ Retry**, while recording, throws the take away (to the Recycle Bin) and counts you in again.
  `studio.export()` cuts from `answer_start` to `answer_end` into `export.mp4` the first time it is asked for.
- Delete is the practice sessions' delete (`/api/practice/<folder>/delete`): a reviewed take loses its video and
  keeps the report.

## The recording page

In video mode `interview-practice/practice.html` shows the camera full width with the script over it, at the top,
under the lens. The overlay is page elements only, so it is not in the recording. Sliders set speed, text size
(16 to 56 px, 22 by default) and the background behind the text (0, transparent, by default).

`interview-practice/prompter.js` scrolls the script, on a timer that finishes at the time limit, or following your
voice:

- **Follow my voice** uses the browser's speech recognition. Recognized words are matched a little way ahead of the
  current one, so it only moves forward, and silence or ad-libbing holds it.
- Where the browser can recognize speech on this computer (`processLocally`), it does; the first tick may download the
  model. Otherwise the box says the audio goes to Google and stays off until ticked.
- Not offered on the phone.

## Where it lives

| Part | File |
|---|---|
| Scripts, takes, marks, trimmed download | `jobboard/features/studio.py`; command line `app/studio.py` |
| Server | `jobboard/server.py` `studio_list()`, `studio_script()`, `record_script()`, `new_take()`, `video_asks()` |
| Buttons | `jobboard/model.py` `studio_actions()`, `take_actions()` |
| Prompts | `jobboard/skills.py` `studio_script()`, `studio_review()` (card kind `r`) |
| Page | `web/js/studio.js`; `web/js/app.js` `openDetail()` (keys `r0`, `r<id>`) |
| Endpoints | `GET /api/studio[/<id>]`, `POST /api/studio`, `POST /api/studio/record`, `GET /api/studio/take/<folder>/download` |

## Rules and limits

- A script can't be deleted while it has takes.
- A script is at most 20,000 characters and 10 to 1,800 seconds.
- Voice following listens to the browser's default microphone when the browser can't be handed the chosen one.

## Tests

`tests/test_board_studio.py` (scripts, takes, record, download, prompts), `tests/test_board_model.py` (buttons),
`interview-practice/test_practice.py` `VideoModeTest` (the matcher, the script file, delete). Voice following with a
real voice is checked by hand.

## Changing it

- **A new script field:** check it in `studio._fields()`, and give it an input with `data-field` in `studio.js`.
- **A new take button:** add it in `model.take_actions()` and handle it in `studio.js` `bindActions()`.
