---
name: interview-review
description: Review a recorded practice interview - transcribe it, measure speech and on-camera behavior, score each answer against the rubric, and report what to stop and change. Use after a /interview-practice session, or on any session folder with a recording.
model: opus
effort: high
---

# Review a practice interview

`<W>` is the active workspace folder (`python job-search/app/tracker.py workspace root`); the person's rules are `<W>/rules.md`.

Argument: a session folder under `<W>/interview-practice/sessions/` (default: the latest one
with a recording).

## 1. Analyze

```
uv run --script <W>/interview-practice/analyze.py "<session folder>"
```

Use a 10-minute timeout, or run it in the background: a long session takes several minutes, and the
first run downloads models. Without internet add `--offline` after `uv run`. If `recording.webm` is
all there is, the session was interrupted; analyze it anyway and say so. If `analysis/` is already
newer than the recording, skip this step.

## 2. Read

- `rubric.md` (next to this skill): follow it for every score.
- In the session: `questions.json`, `analysis/transcript.md`, `analysis/metrics.json`, and **every
  image in `analysis/sheets/`** with the Read tool (one sheet per question plus `flagged.jpg`; labels
  are recording times).
- `<W>/resume/master-resume.md`, `<W>/interview-prep/step-playbooks.md` section 1, and
  the prep doc named in `questions.json`.
- `<W>/interview-practice/progress.md` and the previous session's `review.md`.

Check `warnings`, `baseline.source` and any "not measurable" before relying on figures. If a flagged
moment on the sheet contradicts a metric (a gesture counted as a face touch, say), trust the frame
and say so.

If `questions.json` has `"mode": "video-ask"`, this is a video for a job posting, not a mock interview:
judge it with rubric section 4, and write a shorter `review.md` (verdict, Quality, Delivery, Content, the
one change for a retake). Skip step 4 (`progress.md`): it tracks interview practice only.

## 3. Write `<session>/review.md`

```
# Practice review: <company> · <date> · <length>

## Scorecard
Content average, voice and camera rating (Good / Watch / Fix), one-line verdict.
Table: question | score | direct | structure | specific | accurate | technical | concise
Table: measure | value | rating   (voice, then camera)

## Rule breaks            (omit if none; quote + time)
## Stop                   (3, most costly first: evidence with time, why it hurts, what to do instead)
## Change                 (3, same shape)
## Keep                   (up to 3)
## Answer by answer       (per question: score, a short quote, what was missing from `expects`,
                           a tighter answer outline from master-resume facts only)
## Drill for next time    (one exercise, 10 minutes or less)
## Since last session     (omit for the first)
## What could not be measured
```

Rules:
- The evidence rules in `rubric.md` apply. Be direct and specific; no praise as padding.
- Outlines use only master-resume facts. If a good answer needs a story that isn't there, mark it
  `[SCAFFOLD]` and ask the user for the real incident.

Then write `<session>/summary.json`, which the job board shows on the application's card. `content`
is the scorecard's content average (a number, one decimal); `voice` and `camera` are the scorecard
ratings, or `"Not measured"`:

```json
{ "content": 3.4, "voice": "Watch", "camera": "Good" }
```

Links in `review.md` are relative paths inside `job-search/`, so they open in the board's reading
window. Don't link the recording: the board lists it beside the report.

## 4. Update `progress.md`

Add one row to the sessions table and rewrite the open items: carry unresolved ones, close those not
seen this session, list weak questions to repeat.

## 5. Reply

Overall score, rule breaks, the three to stop and three to change in a few lines each, the drill,
and links to `review.md` and the recording. Offer to start the next session.
