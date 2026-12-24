---
name: interview-practice
description: Start a recorded mock interview - write the questions for a company (or a general round) and open the practice page that shows them, records camera and mic, and saves an MP4. Use when the user wants to practice or rehearse an interview. Review the result with /interview-review.
model: sonnet
effort: medium
---

# Start a practice interview

`<W>` is the active workspace folder (`python job-search/app/tracker.py workspace root`); the person's rules are `<W>/rules.md`.

Arguments: `[company] [--count N]`. No company: a general round. Default 8 questions.

Tool and files: `<W>/interview-practice/` (see its `README.md`).

## 1. Read

- The company's prep docs in `<W>/interview-prep/<company>/` (newest round first), if any.
  If an interview is scheduled and there is no prep doc, suggest `/interview-prep`, then continue.
- `<W>/interview-prep/question-bank-and-answer-frameworks.md`
- `<W>/interview-prep/step-playbooks.md` (standing rules, step types)
- `<W>/resume/master-resume.md` (the only source of facts)
- `<W>/interview-practice/progress.md`: open stop/change items and weak questions.

## 2. Write `questions.json`

Folder: `<W>/interview-practice/sessions/<YYYY-MM-DD-HHMM>-<company or general>/`.

```json
{
  "tracker_id": 153,
  "company": "TP ICAP",
  "round": "Round 1: hiring team",
  "prep_doc": "<W>/interview-prep/acme/01-first-round-2026-01-15.md",
  "vocabulary": ["Playwright", "FIX", "ICAP"],
  "questions": [
    {
      "id": 1,
      "type": "intro",
      "text": "To start, tell us about yourself.",
      "target_seconds": 75,
      "follow_ups": [{ "text": "...", "expects": "..." }],
      "expects": "Facts and shape a good answer should use."
    }
  ]
}
```

- `tracker_id`: the application this practice is for, so the job board shows it on that card. The
  board's prompt names it; otherwise find it with `python job-search/app/tracker.py seen "<company>"`.
  Ask if two open applications match. Leave it out for a general round.
- `id`: 1, 2, 3… `type`: intro, motivation, behavioral, definition, design, debugging, testing, gap
  or logistics (the rubric picks the expected structure from it).
- `text`: spoken wording, one question at a time, under about 35 words. Written the way an
  interviewer talks, since the page reads it aloud. Spell out anything a voice would misread.
- `target_seconds`: 30 to 60 definitions, 60 to 90 behavioral and intro, up to 150 design.
- `follow_ups`: 0 to 2, only where a real interviewer would dig. They are fixed in advance, so make
  them fit any reasonable answer ("What would you do differently?", "How did you verify that?").
- `expects`: never shown to the user. Only master-resume facts and the prep doc's agreed answers.
- `vocabulary`: names and terms likely to be spoken, to help transcription.
- Mix: open with the intro, order like the real round, include at least one gap question and one
  from the prep doc that has a `[SCAFFOLD]` or no rehearsed story.
- Repeat up to 2 weak questions from `progress.md`, reworded.

## 3. Start the page

Run in the background (Bash or PowerShell `run_in_background`):

```
python <W>/interview-practice/practice.py "<session folder>"
```

When the job board is running (the usual case), it opens Chrome on the board's address,
`http://127.0.0.1:8765/practice/<session folder name>/`, and exits at once: the board serves the
page, so this conversation can end without cutting off the recording. Otherwise it serves the page
itself on port 8770 (or the next free one) and stops 30 minutes after the page is closed; then keep
this conversation running until the page says **Recording saved**.

## 4. Tell the user, briefly

- The address, the number of questions and the rough length. If the server printed `On your phone:`,
  give that address too, as a link.
- Allow camera and mic, pick devices, check the level bar, use headphones.
- Look into the lens during the 3-second calibration. `Space` moves on.
- Afterwards: `/interview-review`. The page can also retry the same questions or delete the recording.

**Do not print the questions or the expected answers in chat**: the practice should be
unrehearsed. Show them only if the user asks.

If the session was never recorded, reuse its folder next time and don't leave empty folders behind.
