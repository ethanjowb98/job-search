# Interview practice rubric

Used by `/interview-review`. Edit this file to change how sessions are judged.

## 1. Answer content (per question, follow-ups included)

Six criteria, each 1 to 5.

| Criterion | 1 | 3 | 5 |
|---|---|---|---|
| **Direct** | Never answers the question asked | Gets there after a long build-up | Headline in the first sentence, then support |
| **Structure** | Rambles, no order | Order is followable, one part missing | Complete and clear for the question type (table below) |
| **Specific** | Generic claims only | Some tools or actions named | Your own actions, tools, decisions and an outcome, said as "I" |
| **Accurate** | Claims something the master resume does not support, or breaks a standing rule | Stretched or vague wording | Every claim traceable to the master resume |
| **Technically sound** | Wrong | Right but shallow, no trade-off | Correct, with an example and a trade-off or risk |
| **Concise** | Under half or over double the target time | Within 50% of target | Within about 25% of target, ends cleanly |

**Technically sound** is `n/a` for non-technical questions and is left out of the average.

### Structure expected by question type

From `job-search/interview-prep/question-bank-and-answer-frameworks.md`.

| `type` | Expected shape |
|---|---|
| intro | Present, past, future |
| motivation | Product or mission, team or tech fit, what you bring |
| behavioral | Situation, Task, Action (about half), Result, optional Lesson |
| definition | Define, example, trade-off |
| design | Goal, constraints, design, risks |
| debugging | Reproduce, isolate, hypothesize, fix, prevent |
| testing | Requirements, happy, negative and boundary, data, state, non-functional, automation, priority |
| gap | One honest sentence, then what you would do |
| logistics | Short, truthful, no more than asked |

### Score

- **Question score** = average of the applicable criteria, one decimal.
- **Cap at 2.0** when the answer invents a fact or breaks a standing rule, however well delivered.
- **No answer** or "I don't know" with no reasoning = 1.0. An honest gap plus a method can score 3 or higher.
- **Follow-ups** count inside their question: a weak follow-up lowers the criterion it exposes.
- `expects` in `questions.json` lists what a good answer should use. Report what was missed.

### Standing-rule breaks (always report, quote the words and the time)

The person's own never-say list is in `<W>/rules.md` `Exit and status` (`<W>` = `python job-search/app/tracker.py workspace root`); it wins if this list differs. Add each of its items to the list below when reviewing.

- Invented tool, number, incident or experience.
- Confidential specifics of a current or former employer (product, data, customers, config), or criticism of one.
- Talking about a role that has ended as current ("currently", "present").
- Stating the salary floor, or naming a past employer's pay when `rules.md` says not to.
- "Need", "urgent" or "immediately available" about starting.
- The exit answer volunteered when not asked, or changed in substance.

## 2. Voice delivery (per session, with outliers per answer)

Starting thresholds. Tune them after the first sessions.

| Measure | Good | Watch | Fix |
|---|---|---|---|
| Pace (words per minute, long pauses excluded) | 120–160 | 100–119 or 161–180 | under 100 or over 180 |
| Hesitation fillers per minute (um, uh, er) | under 3 | 3–6 | over 6 |
| Crutch phrases per minute (you know, I mean, kind of, basically, actually) | under 2 | 2–4 | over 4 |
| Delay before speaking | 1–5 s | 5–8 s | over 8 s; under 1 s on a hard question means no thinking pause |
| Pauses over 2 s per answer | 0–1 | 2–3 | 4 or more, or any over 6 s |

Filler counts are a floor: transcription drops some. "Like" is counted separately because many uses
are correct; judge it from the transcript. Volume is relative between answers only (the browser adjusts
the mic level).

## 3. On camera

| Measure | Good | Watch | Fix |
|---|---|---|---|
| Looking toward camera (share of answer time) | 70% or more | 50–69% | under 50% |
| Look-aways over 2 s per answer | 0–1 | 2–3 | 4 or more, or any over 8 s |
| Hand near face (times per answer) | 0 | 1–2 | 3 or more |
| Posture against calibration (slouch share) | under 10% | 10–30% | over 30% |
| Sway (side to side, relative to shoulder width) | steady | some | frequent |
| Face in frame | 95% or more | 80–94% | under 80% |

Also judge from the stills: framing, lighting, background, expression (neutral, smiling), clothing,
distractions, reading from notes.

## 4. Evidence rules

- Every behavior point cites a time and a metric or a frame.
- Describe what is visible or audible. Never infer personality, emotion or confidence level as fact.
- Stills cannot show motion: movement claims need the metrics.
- A measure marked not measurable is reported as such, never guessed.
- Camera and screen position affect eye contact figures. Say so when calibration was poor or missing.
- Odd words in the transcript may be transcription errors. Do not penalize them.

## 5. Priorities in the report

- **Stop** = habits that hurt. **Change** = things to do differently or start doing.
- Pick the three of each that would move the outcome most: rule breaks and wrong or unsupported
  content first, then answer structure, then delivery, then camera behavior.
- At most one **keep** list of three, so strengths are repeated on purpose.


## 4. Video asks (`mode: "video-ask"` in questions.json)

A video the posting asks for, or one of your own from the board's Recorder (`script_id` in questions.json: there is
no posting, so judge it against its own script, time limit and `purpose`: intro, rehearsal or other; "answers what
the posting asked" becomes "covers what the script sets out"). Recorded with the teleprompter. It is not an interview: there is no
interviewer, and the audience is a recruiter who watches it once, cold. Do not use the interview
question table. Score three things, each Good / Watch / Fix, and give a one-line verdict
**Ready to upload / Re-record / Small fix**.

| Area | Check |
|---|---|
| **Quality** | Face lit from the front and centred; head and shoulders in frame; background tidy; audio clear with no echo or noise; steady camera; length within the posting's limit (`max` is `target_seconds`; flag over, and under half). |
| **Delivery** | Eyes at the lens, not at the script (a visible left-right or downward read is a Fix); natural pace (120 to 160 wpm); few fillers; no long pauses; energy and a smile at the start and end; does not sound read. |
| **Content** | Answers exactly what the posting asked (the label and hint); headline first; one specific example with a result; every claim traceable to the master resume; standing-rule breaks from section 1 apply; ends with a clear close. Report where the speaker left the script and whether it helped or hurt. |

Report the exact words and times for anything you flag, and the single change that would most improve a
retake. `summary.json`: `{ "content": <Content as 1-5>, "voice": "<Delivery rating>", "camera": "<Quality rating>" }`.
