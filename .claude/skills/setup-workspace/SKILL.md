---
name: setup-workspace
description: Create a person's job-search workspace and interview them to fill in rules.md (identity, target, scope, comp, exclusions, exit answer, voice, browser) and their master resume. Use the first time someone uses this system, to add another person, or when /job-search or /job-vet says rules.md is missing or unfilled.
model: sonnet
effort: medium
---

# Set up a workspace

A workspace is one person's search: their own database, resume, roles, prep and `rules.md`. Several people
can share one install. Every other skill reads `rules.md` and stops until it has no `TODO:` left.

`<W>` below is the workspace folder, `python job-search/app/tracker.py workspace root`.

## 1. Pick or create the workspace

- `python job-search/app/tracker.py workspace list` shows what exists. If the person already has one with a
  `TODO:` left in `rules.md`, continue it (step 2). Otherwise create one.
- Ask for a short name (lowercase letters, digits, `-`; e.g. a first name). Run
  `python job-search/app/tracker.py workspace new <name>` then `workspace use <name>`.
- If the name is refused, say why and ask again. Never create folders by hand.

## 2. Interview them, one section at a time

Open `<W>/rules.md`. For each section in order — Identity, Target, Scope, Comp, Exclusions, Exit and status,
Voice, Browser, Standing preferences — ask one question at a time, in plain language, and write the answer
into that section, replacing its `TODO:` line. Don't batch questions, and don't invent answers: if they are
unsure, write down what they said and mark it `(to confirm)`, never leave a guess as fact.

Prompts that matter most (the other skills depend on them):

- **Target:** which job titles, how senior, which tools or languages they want to use; these become the search
  query and the skill-fit check.
- **Scope:** where they will work (remote, which cities or countries), shift hours, whether they need a visa.
- **Comp:** currency and whether pay is monthly or yearly; the lowest number they would accept per work type
  (remote, on-site in their city, abroad); how far under it they'd still consider. Offer: "abroad = market
  median for the role there" if they have no number.
- **Exclusions:** industries they won't work in, companies to skip on sight, and whether a competitor of their
  employer matters.
- **Exit and status:** are they employed now? If a job ended, agree one short, true answer to "why did you leave"
  with them, and the date wording to use. This answer is used word for word everywhere.
- **Voice:** greeting, sign-off, anything they dislike in messages to recruiters.
- **Browser:** which browser profile to use for applying.

Date each answer-bearing section ("as of <today>") so a stale rule gets noticed.

## 3. Resume and profile

Ask for their current resume (file or pasted text). Save it as `<W>/resume/master-resume.md`, plain text, facts
only: keep every employer, date, title and number exactly as given, and ask when something is unclear instead of
filling it in. This file is the only source of facts for `/resume-tailor` and `/interview-prep`.

## 4. Finish

- Check `rules.md` has no `TODO:` left. List any `(to confirm)` items back to the person.
- Tell them the next step: `/job-search`. Mention the board (`python job-search/app/board.py`) and its workspace
  switcher if more than one person uses this install.
