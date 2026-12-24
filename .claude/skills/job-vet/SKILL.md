---
name: job-vet
description: Analyze one job posting and return a scored apply / apply-with-caveats / skip verdict - checks the client blocklist, comp floor, stack/skill fit, remote/location viability, contract red flags, and Glassdoor reviews. Use on each shortlisted posting before tailoring a resume.
model: opus
effort: medium
---

# Vet one job posting

Step 2 of `job-search/README.md`. `<W>` is the active workspace folder
(`python job-search/app/tracker.py workspace root`); the rules are `<W>/rules.md`. If it is missing or
has a `TODO:` left, stop and tell the user to run `/setup-workspace`. Decides whether the posting is worth the time to
tailor and apply. Be honest about fit — a bad-fit application wastes both sides' time.

## Input needed

Ask for whatever's missing:

- **Full posting text** (title, description, required/nice-to-have skills, comp if
  shown, location/remote policy, seniority, team size if mentioned).
- **Company signal**, if available: size, funding stage, Glassdoor/review-site rating,
  how long the posting has been up, whether it's a recruiter/agency post vs. direct.
  (Glassdoor is looked up by the skill itself, see "Reputation check"; only ask if the
  user already has it.)

## Hard gates — fail ANY one → verdict is SKIP

**Gate values come only from `<W>/rules.md` (`Scope`, `Comp`, `Exclusions`)** — not from
older notes or memory. Start the reply with a one-line scope check, e.g.
*"Scope (as of <date in rules.md>): <where>; floor applied: <which>."*

Check in this order and stop at the first failure:

1. **Blocklist.** Compare company/recruiter name to the blocklist in `rules.md` `Exclusions`. Any
   match → skip, no further analysis.
2. **Comp floor** (`rules.md` `Comp`):
   - Pick the floor by **work type** (remote day / remote night / on-site city / abroad), using the
     figures in `rules.md`. Where `rules.md` says "abroad = market median", look up the median pay
     for the same role and level in that country/city (cite the source), plus visa/relocation
     support or a clear path. State which floor was applied in the output.
   - **Tolerance** (`rules.md` `Comp`, if set): a band top within the stated tolerance of the
     floor passes this gate; score the Comp row 0 and note the gap in Flags.
   - posted band's top is more than the tolerance below the applicable floor → skip, unless the posting is silent
     on comp and the role/company otherwise looks strong (then flag as "comp unknown, ask
     early" rather than a hard skip), or the role is a big title/scope jump.
   - "competitive salary" with zero number and a company that looks thin (no funding
     info, vague "fast-growing startup") → treat as a red flag, not an automatic skip.
3. **Location/remote viability.** Apply `rules.md` `Scope`: which places and work types are in scope, shift hours,
   work eligibility and visa rules. Skip when remote but restricted to a country/region the user
   isn't in and can't credibly claim, or when an abroad role gives no
   visa/work-authorization path where `Scope` requires one. A location-only skip is always shown
   to the user, never silent. Note the location class for the comp floor in step 2.
4. **Stack mismatch.** Required (not nice-to-have) skills with zero overlap against the
   Technical Skills list in `<W>/resume/master-resume.md` (e.g. a mandatory stack the resume
   shows no evidence of) → skip, unless the
   user says they want to stretch for it anyway.
5. **Contract-shape red flags:** unpaid multi-day "trial project" beyond a reasonable
   take-home; "equity only" or wildly below-market pay dressed as "growth opportunity";
   a "contract-to-hire" that's really indefinite 1099/contractor status for what should be
   an employee role *when it's paired with another bad sign (undisclosed or low pay, bad
   reviews, unpaid work)*; job posting that's been reposted repeatedly (high turnover
   signal) — any of these → skip or flag hard in caveats.
   **Not a red flag on its own unless `rules.md` says otherwise:** contract,
   fixed-term or project-based work of any length (flag the end date; don't skip or
   down-score for it), or a contractor/freelancer role that
   requires the user's own business entity and self-paid taxes, even with fixed hours or a
   probation period. Never skip on that alone. Instead
   note it in Flags ("contractor, no benefits, own taxes"), judge the pay as a contractor
   rate against the floor (no benefits to offset it), and, if comp is undisclosed, make the
   rate the "Question to ask early".

If all five pass, run the reputation check, then score fit.

## Reputation check (Glassdoor) — after the gates pass, before scoring

Skip this for postings that already failed a gate (don't spend browser time on a SKIP).
For the rest, look the company up on Glassdoor, using the Chrome tools (`/claude-in-chrome`)
in a new tab in the browser profile named in `rules.md` `Browser` (if several browsers are
connected, ask which one it is), or WebSearch (`"<company>" glassdoor reviews`) if the page is login-walled.
If a recruiter/agency posts for an undisclosed end client, check the agency and note that
the end client is unchecked.

Capture, with the date:

- **Overall rating + review count.** Under ~20 reviews: say "thin data" and don't lean on
  the number. Note the rating's recency (a 3.9 from 2021 means little).
- **General reviews only.** Judge reputation
  on the company's general reviews: the overall rating and themes across all roles and
  countries. Do NOT filter or search by the job title or by country, and do not mark the
  check down for lacking local or role-specific reviews. Mention such reviews only if they
  turn up unprompted. The location-specific lookup is for salary (below).
- **Recurring themes in the last 12–24 months:** management/turnover, mass layoffs, pay
  late or below market, forced overtime, "interview process is a scam/ghosted", visa/EOR
  or contractor-misclassification complaints, and any comments about the user's own function (is it
  respected or a dumping ground?).
- **Interview tab:** process length, take-home scope (flag unpaid multi-day work), and
  reported offer/ghosting patterns.
- **Salary tab:** the one lookup that IS location-specific. Use
  the user's home location from `rules.md` `Scope` and look at pay for ALL job titles at the company
  (developers, support, admin, etc.), not just the user's role, to get a feel for how well the
  company pays overall (Glassdoor, Indeed, JobStreet, etc.). Report the spread and where
  the posted role likely sits. Use it to fill in comp when the posting is silent, labeled as
  unverified.
- **Authenticity:** note when reviews look planted (a burst of 5-star reviews, near-identical
  wording) or when the company has none (new or a front).

How it counts:

- Feeds the **Company quality** row of the fit score: clearly bad recent reviews → 0,
  mixed or thin data → 1, solid and consistent → 2.
- It is **not a hard gate** on rating alone, since reviews are noisy and self-selected.
  But recurring reports of unpaid wages, scam interviews, or contractor misclassification
  → treat as contract-shape red flag #5 (skip or flag hard) and add the company to
  the `Exclusions` blocklist in `rules.md` if the evidence is strong.
- Never quote reviews at length; summarize the themes and name the sources.
- If Glassdoor can't be reached or shows nothing, write "reputation: unchecked" in Flags.
  Do NOT score Company quality as 2 on silence.

## Fit score (0–2 each)

| Factor | 0 | 1 | 2 |
|---|---|---|---|
| Skill match | generic version of the role, none of the `Target` stack keywords named | some overlap, some gaps | names several of the `Target` stack keywords |
| Role clarity | vague "wear many hats" JD | reasonably scoped | specific team, specific product area, named tools/stack |
| Company quality | no info, or bad recent Glassdoor reviews | ok, unremarkable, or thin review data | funded/stable, decent recent company-wide reviews, reasonable tenure signals |
| Comp | at/below floor or undisclosed+risky | meets floor | comfortably above floor, in the target band from `rules.md` `Comp` |
| Growth/leverage | dead-end IC role with no story | lateral, learns something | leverages the user's strongest story from the master resume into a step up |
| Discretion fit | conflicts with the `Exit and status` rules in `rules.md` (e.g. immediate reference check before they are ready) | neutral | can proceed quietly through screening before any employer-facing exposure |

- **10–12 → APPLY**
- **7–9 → APPLY WITH CAVEATS** (note the weak factor)
- **≤6 → SKIP**

## Also flag, don't gate

- **Non-compete proximity:** flag a competitor of the current/last employer only if
  `rules.md` `Exclusions` says it matters; otherwise score it like any other posting.
- **Recruiter/agency posting** with an undisclosed end client — note it; ask the end
  client's name before investing in tailoring, since the vet can't be finished blind.

## Output

```
VERDICT: APPLY / APPLY WITH CAVEATS / SKIP  (fit score X/12)

Gates:        [blocklist ✓] [comp floor ✓ (<which floor applied>)] [location ✓] [stack ✓] [contract shape ✓]
              — or: FAILED <gate> because <one line>  → SKIP

Fit:          <the 6-row table with the picked value per row>

Reputation:   Glassdoor <rating>/5 from <N> reviews (<date checked>; company-wide)
              Themes: <2–3 bullets from the last 12–24 months>  Interview: <process/take-home note>
              Salary signal: <figure for the role and location, unverified — or "none">
              — or: "reputation: unchecked" + why

Flags:        <red / green bullets that matter, including competitor/agency flags above>

If APPLY — tailoring hooks:
  1. <the specific angle to lead the resume summary with>
  2. <the matched experience bullet(s) to foreground>
  3. <the main gap to prepare for at interview, if any (goes in notes.md, not the cover letter; see /resume-tailor part 3)>
  Comp to open with: <number or range, from rules.md `Comp`>
  Question to ask early: <one — usually the comp range if undisclosed>
```

## Posting asks

If the posting itself asks something of the applicant (a keyword for the subject line, questions to answer,
a notice period or rate to state, a portfolio link), record it on the shortlist row with
`python job-search/app/tracker.py shortlist-set --url "<url>" --asks "<the asks, short>"`. The board shows it
on the posting's details. Skip this when the posting asks nothing special.

Write the `--asks` text with one question or request per line: each line gets its own long-text field on the
board. Where a line needs another kind of field, run `ask-add` with the same wording, which changes that
field instead of adding a second one. The board shows a field for each on the posting's details
(`T` = `python job-search/app/tracker.py`; use `--row <id>` before an application exists, `--app <id>` after):

`T ask-add --row <id> --label "<as the posting words it>" --kind <kind> [--options "A|B|C"] [--hint "<limit, where it goes>"] [--optional]`

Pick the kind that matches the form: `text` (one line), `textarea` (long answer; put a word limit in the hint),
`number`, `date`, `link`, `radio` (one of), `dropdown` (one of, long list), `checkbox` (several of),
`file` (CV, certificate, sample), `video` (add `--seconds <limit>`). Never fill in an answer yourself: the
user answers on the board. For a `video` ask, don't write the script here: the board's "Write script" button does it.


## Always log the verdict — do this before replying, every run

Whatever the verdict, write it to the tracker database yourself (guide:
`job-search/app/README.md`). Don't ask, don't tell the user to do it — just do it and mention it
in one line at the end.

- **SKIP** → `python job-search/app/tracker.py skip --company "..." --role "..." --url "..." --reason "<tag>: <one-line why>"`,
  starting the reason with its tag (`location-only:`, `comp:`, `stack:`,
  `industry:`, `blocklist:`, `contract:`, `fit N/12:`).
- **APPLY / APPLY WITH CAVEATS** → don't log a skip (`/resume-tailor` owns adding the
  application). Leave the user the tailoring hooks and tell them to run `/resume-tailor`.
- **Shortlist row (every verdict):** if the posting has a shortlist row
  (`python job-search/app/tracker.py seen "<url>"`), run `python job-search/app/tracker.py shortlist-set --url "<url>" --status vetted` (or `skipped`), then put
  the verdict + score + one-line caveat in its note with
  `python job-search/app/tracker.py sql "UPDATE shortlist SET note = '...' WHERE id = <row>" --write`. A posting vetted from
  outside a sweep (pasted, inbound) goes in as a new row under today's sweep (`sweep-add` if it
  doesn't exist yet, then `shortlist-add --status vetted`), so every shortlisted posting is tracked.
- If the company/recruiter is bad-faith (scam posting, unpaid-labor take-home, obvious
  bait-and-switch on comp), also add it to the `Exclusions` blocklist in `rules.md` (company, one-line reason), not just
  the tracker.
