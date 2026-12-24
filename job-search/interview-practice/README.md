# Interview practice

A recorded mock interview with scores and coaching.

1. `/interview-practice <company>` writes the questions and opens the practice page.
2. Allow camera and mic, pick devices, look into the lens for calibration, answer. `Space` moves
   on, `R` repeats the question, `V` hides your video, `T` hides the text.
3. `/interview-review` transcribes, measures and scores the session and writes `review.md`.

The same three steps are buttons on the job board (`python job-search/app/board.py`): open a card in
Screening or Interview. Prep docs, reports and recordings are listed there too
([board notes](../app/README.md)).

The job board serves the practice page at `http://127.0.0.1:8765/practice/<session folder>/` (and the
same path on the phone's address), so there's no second server or port. Don't restart the board while
recording: the page then stops saving, and what was uploaded becomes a video at the board's next start.

Without the board, `practice.py` serves the page itself on port 8770, or the next free one. A finished
session hands its port to the next one, and that server stops 30 minutes after the page is closed
(`--linger` changes that). `--standalone` uses its own server even when the board is up.

Criteria: [rubric.md](../../.claude/skills/interview-review/rubric.md). Trend: [progress.md](progress.md).

## Videos read from a script

A posting's video ask and the job board's **Recorder** open the same page in video mode: the camera fills it and the
script sits over it, under the lens (`prompter.js`). **Follow my voice** scrolls as you speak. It uses the browser's
speech recognition, on this laptop where the browser supports that; otherwise the box says the audio goes to Google
and stays off until ticked.

## Retry and delete

| You want to | On the practice page | On the job board (card's **Interview** section) |
|---|---|---|
| Record the same questions again | **↻ Retry these questions**, after the interview, after stopping early, or on reopening a recorded session | **↻ Retry** on the session |
| Remove a recording | **Delete recording**, same places | **Delete session** (no review yet) or **Delete recording** (reviewed) |

- **Retry keeps the earlier recording.** It starts a new session folder with the same questions. A
  take that was never recorded, or was deleted before any review, is reused instead.
- A retry from the board needs no Claude session: the board serves the new take's page itself.
- **Delete recording** moves the video, `analysis/` (stills, transcript) and `events.json` to the
  Recycle Bin. The questions are kept, as are `review.md` and the score.
- **Delete session** (board) moves the whole session folder to the Recycle Bin and removes its row. On
  a reviewed session it appears once the recording is gone.
- A tab closed mid-interview: reopen the address and press **Retry**; what was recorded is saved as a
  video.

## Where things are

```
sessions/<date-time>-<company>/
  recording.mp4    the video (about 20 MB per minute)
  questions.json   questions and scoring notes
  events.json      when each answer started and ended
  voice/           the questions as spoken audio
  analysis/        transcript.md, metrics.json, sheets/ (still frames)
  review.md        scores and coaching
models/            voice, speech and video models
```

Video, stills, event logs, voice audio and models are git-ignored. To remove a whole session, review
included, use **Delete session** on the board, or delete its folder.

**Privacy:** recording and measurements happen on this laptop (for voice following, see above). During a review, Claude reads the
transcript, the measurements and the sampled still frames.

## Interviewer voice

[Kokoro](https://github.com/thewh1teagle/kokoro-onnx) text-to-speech with British voices (Emma by default),
generated on this laptop by `voice.py` (the job board's read aloud uses it too). Pick a voice on the setup screen and press **Hear it**. It needs
`kokoro-v1.0.onnx` and `voices-v1.0.bin` in `models/`. Here they are hard links to the copies in the
`dusk-replays` project (no extra disk space, and deleting that project leaves these in place). On another
machine, download both from the Kokoro ONNX releases page.

## Without the skills

```
python job-search/interview-practice/practice.py "<session folder with questions.json>"
uv run --script job-search/interview-practice/analyze.py ["<session folder>"]
```

Needs Python, ffmpeg and uv. Offline: `uv run --offline --script …` once the first run has
downloaded everything.

## If something goes wrong

| Problem | Fix |
|---|---|
| Camera not listed | Plug it in, press **Rescan devices**. Close apps that may hold it (Teams, OBS, DroidCam). |
| "Access is blocked" | Click the icon left of the address, allow camera and microphone, rescan. |
| No interviewer voice | Check `models/voice.log`. Questions still show as text; or untick **Read questions aloud**. |
| A term is mispronounced | Add a respelling to `RESPELL` in `voice.py`, then delete the session's `voice/` folder. |
| Only `recording.webm` | The session was interrupted before conversion. The next practice session converts it; analysis also works on it as it is. |
| GPU error during analysis | It falls back to the CPU by itself; `--cpu` skips the GPU. |

## Tests

```
python job-search/interview-practice/test_practice.py
```
