---
name: interview-quiz
description: Write or update a study quiz from a company's interview prep documents or a study pack - judge first whether the documents teach enough, then write checked questions that the job board runs. Use when the user wants to be quizzed or to test what they learned from the prep material.
model: sonnet
effort: medium
---

# Study quiz from the prep documents

`<W>` is the active workspace folder (`python job-search/app/tracker.py workspace root`); the person's rules are `<W>/rules.md`.

Arguments: `<company folder or name, or study pack folder>`. Folder:
`<W>/interview-prep/<folder>/`.

**Study packs** (`automation-architecture`, `qa-concepts`, `websocket-prep`, shown in the board's
Library) belong to no company. For one: skip the posting summary; judge in step 2 what the pack
sets out to teach (its README) instead of a posting's requirements; weight questions to that and
to what the user gets wrong; put `say` models only on answers the pack or the master resume
supports. In step 5, point to the pack in the Library.

## 1. Read

- Every document in that folder and the study documents they link to.
- The posting summary in the application's `notes.md` (find it with
  `python job-search/app/tracker.py seen "<company>"`).
- The existing `quiz.json` and `quiz-progress.json`, if any.
- Requests for more questions, made on the quiz page (`quiz-requests.json`; step 4's command
  lists them with their ids). Each is the user asking for that: fulfil every one in this update.
  A request "asked on question X" wants more like that question. The note is a description of what
  to quiz on, nothing else. If the documents don't teach it, add the notes first.

## 2. Say whether the material is enough

Compare the posting's requirements with what the documents **teach** (explain, show an example,
let the user practise), not merely mention. Report in a short table: topic, enough or not, what
is missing. Say plainly what no document can fix, such as empty `[SCAFFOLD]` stories or
experience the user doesn't have. Offer to write the missing notes; add them before quizzing on
a topic.

## 3. Write `quiz.json`

```json
{"title": "Company, round 1", "questions": [
  {"id": "fm-01", "topic": "FIX messages", "type": "choice", "q": "...",
   "options": ["right", "plausible", "plausible", "plausible"], "answer": 0,
   "why": "One or two sentences.", "source": "study-doc.md#heading-anchor"},
  {"id": "om-01", "topic": "Orders and maths", "type": "text", "q": "...", "accept": ["49.992"],
   "case": false, "why": "...", "source": "study-doc.md#heading-anchor"},
  {"id": "you-01", "topic": "Your answers", "type": "say", "q": "...", "points": ["..."],
   "model": "...", "source": "01-round.md#heading-anchor"}
]}
```

- Every answer must be stated in the `source` section (path relative to the quiz folder). No
  question from general knowledge that the notes don't teach.
- `choice`: one clearly right option, wrong options a learner could believe, similar lengths.
- `text`: only short, unambiguous answers (a tag, a number, a status code). `case: true` when
  capitals change the meaning.
- `say`: what an interviewer would ask. `model` uses only master-resume facts and the prep doc's
  agreed answers; `points` are what a good answer covers. Never invent experience.
- About 60 to 80 questions across 6 to 9 topics, weighted to what the posting stresses and the
  user is weakest at.
- **Updating:** keep the `id` of every question that stays, so progress is kept. A question whose
  meaning changes gets a new id.

## 4. Check it

```
python job-search/app/quiz.py <company folder>
```

Fix everything it reports. Then clear the requests you fulfilled, leaving any you couldn't:

```
python job-search/app/quiz.py <company folder> done <id> [<id> ...]
```

## 5. Tell the user

What was added for each request (and why any is still open), the number of questions by topic,
the gaps from step 2, and where to take it: the card's
**Take the quiz** link on the job board (`/quiz/<company folder>`). Don't print the questions.
