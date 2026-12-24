---
name: resume-tailor
description: Turn a vetted job posting into a tailored resume summary/bullets plus a cover letter, using the master resume as the only source of facts, then log it to the job tracker. Use after /job-vet returns APPLY or APPLY WITH CAVEATS.
model: opus
effort: medium
---

# Tailor a resume + cover letter

Step 3 of `job-search/README.md`. `<W>` is the active workspace folder
(`python job-search/app/tracker.py workspace root`); the person's rules are `<W>/rules.md`. If it is
missing or has a `TODO:` left, stop and tell the user to run `/setup-workspace`. Only run this on a posting `/job-vet` cleared. If it
wasn't vetted, run `/job-vet` first.

## Inputs

- The posting text + the `/job-vet` output (verdict, score, tailoring hooks).
- The facts, and *only* the facts, in `<W>/resume/master-resume.md`.

## The one hard rule: no invented facts

Tailoring may re-order, re-word, cut, or shift emphasis. It may **not**:
- add a tool/framework not in the master resume's Technical Skills list, even if the
  posting asks for it — instead, name the closest real experience (see cover letter
  part 3 for when, if ever, the letter mentions the gap).
- invent or round a metric that isn't in the master resume.
- change a job title, date range, or scope (e.g. team size led) from what's on record.

If the posting needs something the master resume doesn't support, say so and ask the
user rather than filling the gap.

## Resume tailoring

1. **Summary (2–3 sentences):** rewrite the professional summary to lead with whatever
   the posting cares most about, picked from the strengths in the master resume —
   using the tailoring-hooks steer from `/job-vet`. The underlying facts don't change,
   only which ones come first.
2. **Bullet selection/order:** for each role, keep bullets that map to the posting's
   requirements; cut or de-prioritize ones that don't. Don't reword a bullet's substance,
   only trim it or adjust phrasing to mirror the posting's terminology (e.g. "test
   automation framework" vs "automation infrastructure") where that's just a synonym.
3. **Skills section:** reorder to put the posting's named tools first, but don't drop
   tools — a reader may still search on them.
4. Output the tailored resume content as a clean block (summary + reordered bullets per
   role + reordered skills).

## Cover letter — 200–300 words, 4 parts

Apply `/reply-voice` to the letter: open on the reader's needs, don't pre-disqualify
(rule 2), close forward on the next step.

1. **Opening hook** (1–2 sentences): the posting's actual problem in your words, not "I'm
   writing to apply for X". If a screening question or specific ask is up front in the
   posting, address it here.
2. **Matched proof** (2–3 sentences): the specific relevant experience, mapped to their
   need — whichever of the user's strongest areas in the master resume the posting
   weights most.
3. **Gaps: don't open the door to a no** (same as `/reply-voice`
   rule 2). Leave secondary gaps out of the letter entirely: years asked vs. held, a
   nice-to-have tool, domain experience, a missing metric. They are tested at interview,
   not confessed up front. Only when the gap is the headline requirement (the core stack
   named first) may the letter touch it, and then as a plain fact about the user's own
   stack ("My frameworks have been in <the user's real stack>"), never as a confession and
   never with an exit line ("whether that's close enough is your call", "if X is a
   must-have, I understand"). Record every gap in `notes.md` as interview prep instead.
   Most letters therefore have three parts, not four.
4. **Close**: availability framing from `rules.md` `Exit and status` (current employment
   status and notice; don't overcommit to a start date unless the user says otherwise),
   and one question back about the team, stack, or role's top priority.

Style: plain, short sentences, no "I am confident that I would be a great fit". Delete any
sentence that would read unchanged on another company's letter. Read it once as the
hiring manager — does it prove this person read the posting, not just the title?

## Discretion check before finishing

Per `rules.md` `Exit and status`: don't add anything that would surface
this application to the current employer, if the person is still employed (no "eager to leave my
current role" framing that reads badly if forwarded, no naming the current manager as a
reference here), and never contradict the agreed exit answer.

## Output

1. **The tailored resume block** (summary + bullets + skills) and **the cover letter**.
2. Create one folder per application at
   `<W>/resume/tailored/YYYY-MM-DD-<company>-<role-slug>/` and save:
   - `notes.md` — the tailored resume content + cover letter + `/job-vet` verdict/score +
     posting URL. This is the source of truth/working record, not the submission file.
3. **Generate the actual submission-ready PDFs into the same folder** — don't leave this
   for the user to do by hand. Use `job-search/resume/tools/make-resume-pdf.ts`
   (`buildResume` / `buildCoverLetter`, rendered with Playwright Chromium; run
   `npm run setup` in that folder if `node_modules/` is missing). Write a `build.ts` driver in the
   application folder (copy the newest `build.ts` under `<W>/resume/tailored/` if there is one;
   otherwise write it from the types in `make-resume-pdf.ts`, taking name, contact line, education and
   roles from the master resume) that passes in this application's tailored content, run it with `node <folder>/build.ts`
   (Node runs .ts directly), and confirm the output renders correctly (Read
   the PDF back) before calling it done. Output two separate files in the folder — resume
   and cover letter are different documents, never bundle them into one PDF:
   - `<Prefix>-Resume-<Company>-<Role>.pdf` (company + role in the name so the upload is identifiable on job sites)
   - `<Prefix>-Cover-Letter-<Company>-<Role>.pdf`
   (`<Prefix>` is the file-name prefix in `rules.md` `Identity`.)
   The generator is deliberately plain (single column, standard fonts, plain section
   headers, one bullet per line, no tables/graphics) because that's what stays
   ATS-parseable — don't add visual flourishes that break parsing. Never let the resume
   PDF show YAML frontmatter, `[FILL]` placeholders, or any other working-file metadata —
   the PDF must open on the candidate's name and contact line, nothing else above it. If
   the master resume's Education section is still `[FILL]` (unresolved), omit the
   Education section from the PDF entirely rather than showing a placeholder — flag the
   gap to the user separately instead.
4. **The tracker row** — add it to the database (guide: `job-search/app/README.md`); it prints the
   new ID, so don't pick one yourself:

   `python job-search/app/tracker.py add-app --company "<company>" --role "<role>" --source "<source>" --url "<posting URL>"
   --comp "<comp>" --fit "<fit>/12 (job-vet <date>)" --status saved --next "<short next step>"
   --materials "resume/tailored/<folder>/" --note "<what was tailored, gaps named, first-contact questions>"
   --asks "<what the posting itself asks of the applicant>"`

   `--asks` is for explicit asks in the posting (a keyword for the subject line, questions to answer, a
   notice period to state, a portfolio link). Leave it off when there are none. The board shows it as a
   "Posting asks" card on the application. If the shortlist row already has asks they carry over; check them.

Write the `--asks` text with one question or request per line: each line gets its own long-text field on the
board. Where a line needs another kind of field, run `ask-add` with the same wording, which changes that
field instead of adding a second one. The board shows a field for each on the posting's details
(`T` = `python job-search/app/tracker.py`; use `--row <id>` before an application exists, `--app <id>` after):

`T ask-add --row <id> --label "<as the posting words it>" --kind <kind> [--options "A|B|C"] [--hint "<limit, where it goes>"] [--optional]`

Pick the kind that matches the form: `text` (one line), `textarea` (long answer; put a word limit in the hint),
`number`, `date`, `link`, `radio` (one of), `dropdown` (one of, long list), `checkbox` (several of),
`file` (CV, certificate, sample), `video` (add `--seconds <limit>`). Never fill in an answer yourself: the
user answers on the board. For a `video` ask, don't write the script here: the board's "Write script" button does it.


   Use `--status applied --applied-on <date>` if the user has already submitted. For an existing
   row, `python job-search/app/tracker.py update <id>` instead. Keep `--next` to the single next step; history goes in events
   (`python job-search/app/tracker.py event <id> --type form_answers --body "..."`).

   Add the full letter to `<W>/data/tracker/archive-current.md` (newest first,
   using the template at the top of that file).
   Also update the posting's shortlist row: `python job-search/app/tracker.py shortlist-set --url "<url>" --status tailored
   --app <id>` (or `--status applied`); shortlisted postings are always tracked.

5. Status changes go through `python job-search/app/tracker.py update <id>`. Remind the user to run `/interview-prep` once a
   round is scheduled. On a rejection, withdrawal or closed posting, follow "Closing out an
   application" in `job-search/app/README.md` (close the row, delete the materials, scrub mentions).
