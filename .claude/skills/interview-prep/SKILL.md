---
name: interview-prep
description: Build a prep doc for one scheduled interview round - company/role recap, likely questions mapped to STAR stories from the master resume, questions to ask back, and comp-negotiation anchors. Use once an interview is scheduled, once per round.
model: opus
effort: medium
---

# Prep for one interview

Step 5 of `job-search/README.md`. `<W>` is the active workspace folder
(`python job-search/app/tracker.py workspace root`); the rules are `<W>/rules.md` — if it is missing or has a
`TODO:` left, stop and tell the user to run `/setup-workspace`. Run once a round is on the calendar; run again for each
later round — a recruiter screen, a technical round, and an onsite/final need different
prep.

## Inputs

- The posting text + the application record (`python job-search/app/tracker.py seen "<company>"` to find the ID, then
  `python job-search/app/tracker.py show <id>` for its timeline; the sent cover letters are in
  `<W>/data/tracker/archive-*.md`), including which resume version was sent
  (`<W>/resume/tailored/…`).
- Which round this is (recruiter screen / hiring-manager / technical / panel / final) —
  ask if not given, since prep differs a lot by round.
- Anything the user already knows about the interviewer(s) or format.

## Company/role recap (short)

Pull from the posting + tracker: what the product does, team size/structure if known,
why this role exists (growth, backfill, new function), and the one or two things the
tailored resume led with — so the user walks in remembering their own pitch.

## Likely questions, mapped to real stories

Build a table: `question type → the master-resume fact that answers it`. Draw only from
`<W>/resume/master-resume.md` — same no-invented-facts rule as `/resume-tailor`.

| Likely ask | Story to use |
|---|---|
| "Tell me about a complex bug/issue you found" | Ask the user for a real incident if the master resume doesn't have one written up yet — don't fabricate one (mark any placeholder `[SCAFFOLD — replace before the interview]`) |
| "Describe your automation / main-skill experience" | The role in the master resume that built it from scratch: stack, pipeline, environments |
| "How have you used AI tools in your work?" | The master-resume entry where AI tooling changed how the work was done: tools, workflows, results |
| "Tell me about leading a team" | The master-resume entry with team size, roadmap and standards the user owned |
| "Why are you looking to leave/move now?" | The agreed exit answer in `rules.md` `Exit and status`, word for word; steer to growth/scope, never disparage a past employer |
| Round-specific technical questions (coding/system design/test design) | Flag as out of master-resume scope — this is where the user should practice separately; the skill's job is story-mapping, not a coding-interview drill |

Adjust rows to the actual posting's likely emphasis (from `/job-vet`'s tailoring hooks).

## Comp negotiation anchor

Pull the floor/target band from `rules.md` `Comp`. If
this round is the one likely to raise comp (recruiter screen or an offer call), give the
user the number to open with and the floor to not go below, in the currency appropriate
to the employer's market.

## Questions to ask back (3–5)

At least one about the role's real day-to-day, one about the team/stack, one about why
the role is open, and — only in a later round — one about growth path. Avoid anything
answerable from the posting itself.

**Leadership roles (lead / manager / head / principal with reports or ownership):** always
include these three, in this order, on top of the others — they pin down what success
looks like so the user can keep a scoreboard from day one:

1. "What do I need to accomplish to be successful in my first 90 days?" — forces the
   hiring manager to name the top priorities.
2. "What decisions do I have autonomy to make on my own?" — push for about five concrete
   ones, including hiring and firing, and what authority the user can delegate.
3. "What information do you need from me, and how often?" — the reporting cadence and
   content the manager expects.

Ask them of the hiring manager or whoever the role reports to (not a recruiter screen,
where they won't have the answers). Write the answers into the prep folder's notes so
they become the first-90-days scoreboard.

## Discretion note

Per `rules.md` `Exit and status`: if the person is still employed, remind the user to keep the interview off work
hours/devices, and not to name the current manager as a reference this early.

## Output

1. The company/role recap (short).
2. The question/story-mapping table, with any `[SCAFFOLD]` flagged for the user to fill
   with a real story before the interview.
3. The comp anchor.
4. The questions to ask back.
5. Save to `<W>/interview-prep/<company>/NN-<round>-YYYY-MM-DD.md` (`NN` = round
   number; leave the date off until the round is scheduled). New company folder: add a
   short `README.md` and a row in `<W>/interview-prep/README.md`. Links from the doc
   to other job-search files start with `../../`; to `step-playbooks.md`, `../`.
6. Update the tracker yourself: `python job-search/app/tracker.py update <id> --status interview --detail "round N"
   --next "<next step>" --due <date>`, and add the prep folder with `--materials` if it's new.
   If the user reports a rejection, do not keep prepping: follow "Closing out an application"
   in `job-search/app/README.md` (closes the row, deletes this prep folder and the tailored
   materials, scrubs mentions).
7. Offer a quiz on the material (`/interview-quiz <company>`) and a rehearsal:
   `/interview-practice <company>`.
