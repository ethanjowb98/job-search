---
name: recruiter-reply
description: Draft the reply to a recruiter or agency asking for salary, benefits, notice, or a profile sheet before submission - optimizing for the probability of an offer worth taking, not the probability of any offer. Use whenever a recruiter thread reaches the comp/profile-detail stage, inbound or outbound.
model: opus
effort: medium
---

# Reply to a recruiter at the comp/profile gate

Runs any time from step 2 of `job-search/README.md` onward, including on inbound threads
that never went through `/job-search` or `/resume-tailor`. One draft per reply, versioned.

## Inputs

- The recruiter's message verbatim, and the thread so far (what has already been said,
  asked, conceded, or declined — never contradict an earlier message in the same thread).
- The per-role job doc in `<W>/roles/<date>-<company>-<role>/job.md`, including the recorded comp floors.
- `<W>/rules.md` (`W` = `python job-search/app/tracker.py workspace root`): `Comp`, `Scope`, `Exit and status`. If it is
  missing or has a `TODO:` left, stop and tell the user to run `/setup-workspace`.
- The agreed exit answer and the motivation lines in `rules.md` `Exit and status`.
- Only the facts in `<W>/resume/master-resume.md` — same no-invented-facts rule as
  `/resume-tailor`.

## The objective: an offer worth taking, not an offer

The reply that maximizes the probability of *any* offer is not the one to send. It answers
every field, anchors low with "negotiable", drops every question back, and lands an offer
at or below the recorded walk-away floor — a high probability of an offer the user
declines, which is worth nothing. **Optimize for the probability of an offer above the
recorded floor, and for reaching the technical loop where the offer is actually decided.**

State the tradeoff to the user explicitly when the two objectives diverge. Do not quietly
pick one.

## Who you are writing to

An agency recruiter is a gate, not the decider. Two consequences:

- **They are usually paid a percentage of first-year salary, so they are aligned with a
  high number, not against it.** What they are against is a dead submission. A number near
  the client's band gets negotiated; a number far above it gets quietly dropped. So the
  risk of a firm number is narrower than it feels — price it, then stop defending it.
- **They have to sell the candidate internally.** A reply that manages the recruiter rather
  than enlists them costs more than it looks. Give them something to carry.

The offer itself is decided later by the hiring team on technical depth. Every move that
raises the chance of reaching that loop is worth more than a point of comp positioning.

## Two gates, two different filters

Separate them before drafting, because a move that helps at one can hurt at the other.

| Gate | Who | Filters on |
|---|---|---|
| Submission | The recruiter | Comp band fit, notice period, shift/location fit, and whether the profile reads easy to place |
| Offer | The hiring team | Technical depth in the stack they named, the evidence behind the headline skill, the gaps on the CV, and any tenure/why-now question |

## Ranked levers on the outcome

Rank every candidate edit against this list before arguing about wording:

1. **The comp number.** The only item that can end the process before anyone technical sees
   the candidate. It is also the item that decides whether a resulting offer is worth taking,
   so it is where the objective above actually bites.
2. **Concrete evidence of the headline skill.** The largest lift in the probability of
   reaching the technical loop, and it costs nothing in comp positioning. Usually the biggest
   thing missing from a draft. See the section below.
3. **Aggregate friction on the profile sheet.** A declined field, a long notice period and a
   question back are each individually defensible; stacked, they read as "hard to place".
   Budget them — spend on the ones that protect real ground and drop the rest.
4. **Warmth.** Cheap, and it decides whether the recruiter champions the candidate or merely
   forwards them.

Some signs are counterintuitive — audit each element on its own rather than assuming:

- **"No other applications" helps at the submission gate** (no competing deadline, low risk
  of a wasted process) while costing negotiating leverage later. Net positive here.
- **Declining the current basic costs friction but prevents an offer anchored on it.** Worth
  paying when the current basic is unrepresentative.
- **A cheap-disqualifier question reads as diligence; a band question reads as difficulty.**
  Both are "a question back".

## When the user asks what maximizes the chance of getting it

Read `max-probability.md` (next to this file) and answer in its three-part format.

## Give the total, withhold the breakdown

Most exploitable detail is not a secret — it is a **breakdown of an answer the user already
gave willingly**. The total is neutral; the split is a lever. Answer at the granularity asked
and stop there.

The example that keeps coming up: leave is **"20 days"**, never "20 days, 7 of which I keep for
the year-end holidays." The total is a benefits fact. The earmark is a fixed
unavailable block, and on the sheet it becomes a start-date lever, a concession to extract
("you'd take those unpaid in year one"), or a quiet filter decided without the user in the
room. It is free to say after an offer, where it is scheduling rather than screening.

| Give | Withhold |
|---|---|
| Total leave entitlement | Committed days, planned dates, unavailable blocks |
| The benefits list | Which benefit the user depends on |
| Earliest true start date (as `rules.md` `Exit and status` states it) | Financial pressure, that the number is soft |
| Earliest true start date | The constraints behind it |
| The expectation range | The walk-away floor, that the bottom is negotiable |
| "Not applying elsewhere", reframed as no pressure | Financial pressure, urgency, any deadline |

**The test:** if they repeated this line back later as a reason to pay less, start later, or
not submit — would it work? If yes, cut it and keep the total.

**Do not overexplain.** Volunteered reasons are the main leak: a number plus its justification
hands over the breakdown the number was protecting. One line per field. If they push for the
breakdown, restate the total once, add that dates are easy to sort out once there is something
concrete to plan around, and move on — a defended refusal marks the thing as worth digging into.

## Per-field disclosure rules

| They ask | Default |
|---|---|
| Current basic | **Decline, with a reason, not a stall** — and only if the expectation is given plainly in the same message. A decline plus a number is credible; a decline plus a dodge is not. Use the strongest true structural reason (e.g. an outsourcing/BPO basic is priced against a provider margin, not against a direct-entity hire). **Fallback:** if the recruiter or form makes it a hard requirement to proceed, give the true current basic from `rules.md` `Comp` and put the expected range in the same sentence. Never state a false or inflated figure — payslip/employment verification at offer stage can pull the offer. Never volunteer prior-employer pay unless `rules.md` says to. |
| Benefits / allowances | Give the list. They do not let anyone back out the basic. Not which one the user actually relies on — that one gets offered back instead of cash. |
| Leave | The **total only** — "20 days". Never the allocation: not which days are earmarked (e.g. 7 held for the year-end holidays), not planned dates, not that any of it is fixed. |
| Notice period | Follow `rules.md` `Exit and status`: if employment has ended there is no notice to serve; give the real earliest start date (e.g. "available to start within two weeks"), never a made-up notice period. If still employed, state the true notice. Say nothing about urgency or finances. |
| Start date / availability | The earliest date that is true, and nothing about what constrains it. Holiday blocks, trips and household logistics are post-offer scheduling, not pre-submission filters. |
| Active applications | Answer honestly: "a few active processes, focused on <the target role in `rules.md` `Target`>". Never invent a competing process, and never imply an exploding offer. Don't volunteer the urgency. |
| Salary expectation | The recorded range, stated as a range whose **bottom is what gets offered**. The private walk-away floor is never spoken. |
| Age, marital status, photo, anything optional | Omit the line rather than answering "prefer not to say", which draws more attention than a number. |
| Motivation / why they left | Use the agreed exit answer in `rules.md` `Exit and status` (verbatim-ish, identical on every channel). Never criticize the company. Never use older motivation lines that `rules.md` no longer lists. |
| Employment status | Answer truthfully and briefly with the exit answer; never claim to be currently employed if not, and use the date wording in `rules.md` `Exit and status` (never "present" for a role that has ended). |

Answer every field they asked for, in **their numbering**, including a gap where a field
is deliberately omitted — renumbering makes the next answer appear to answer the skipped
question.

## The move that is usually left on the table

If the posting invites evidence ("tell us how you actually use X", "show us something you
built"), **claim the problem** — name the hard problem the user has actually worked on, in the
posting's own terms. This is normally the largest available lift in the probability of reaching
the technical loop, and it costs nothing in comp positioning. Most candidates at this gate
have nothing to claim.

**Claim the problem, not the mechanism.** Ask the user before describing how anything works,
and default to withholding. Two separate reasons, each sufficient on its own:

1. **An offer to demo is a promise that gets called in.** Never offer to walk anyone through
   something unfinished. Confirm the state of the artifact with the user first; if it is not
   ready, offer the *conversation* ("the part I'd want to get into properly with the team"),
   never a walkthrough, a demo, or a repo.
2. **Detail spent now cannot be spent later.** The technical round with the client is where a
   mechanism converts. Keep it for the room where the decider is present.

Other guardrails: describe own-time work as own-time work, never as client work. No client
names, no provider names, no earnings.

**Cheapest safe version:** reuse the phrasing from a message the user has already sent. If an
earlier reply in the thread already staked the claim at some level of detail, restating it
discloses nothing incremental and is automatically in voice.

## Questions back — budget: one or two, never three

Rank candidate questions by *cheapest disqualifier first*: a question whose answer could
end the process (onsite-vs-remote, shift window, contract type) earns its place; a question
that asks the recruiter to pre-negotiate before they have even submitted the candidate
usually does not. Asking the client's internal band is the common trap — it buys a read on
the band and spends goodwill at the gate, and the same information arrives free if they
push back on the number.

Do not offer a call in the same message as a pointed question. It hands them a route to
answer verbally and off the record, where "we'll sort comp out later" is far easier to say
than to write.

## Tone pass — run it as a separate read

Apply `/reply-voice` here (receiver-centred, gaps framed as the reader's call, forward-looking
close, no "thinking of me" or "hope the search goes well"). Its rules win over this section
where they overlap.

Each item can be fine and the aggregate still read as cold. Read the whole message as the
recruiter: a declined field, a credentials block, a number, and questions back stack into
managing them. Fixes that cost nothing:

- Concede the cost of a decline ("I know that leaves a gap on your sheet").
- Make shared-interest lines mutual ("better we know now" over "I'd rather know now").
- Cut any sentence that asserts a conclusion at them when the point already landed.
- Never claim anything about other candidates — that is theirs to say, not the user's.
- Watch the verbal tic count: three of the same construction ("I'd rather…") reads as
  preferences imposed.
- End on appreciation, not an ask — without offering a channel.

## Accuracy pass — run it last, after any trimming

**Before drafting anything, match the inbound against the tracker: `python job-search/app/tracker.py seen "<company>"`** (company, role, stack). If the same role is already marked skip, say so and cut the effort: a role skipped on a core-stack gap rarely reverses (four drafts into a role already skipped is wasted effort). Do not volunteer a gap on a secondary item at this gate; see `/reply-voice` rule 2.

Compression is where false claims get introduced. Re-read every credential sentence against
the master resume and the job doc's fit notes:

- A hedge removed by trimming ("with Playwright and TypeScript" → "mostly TypeScript") can
  become a claim the technical screen will test.
- A domain named next to a list of the user's own credentials reads as one of them. If the
  fit notes record the domain as absent, phrase it as the **role's** environment, not the
  user's background.

## De-AI pass — measure against the user's own sent messages, not against a tell list

The message has to read as written by the user. **The baseline is what the user has already
sent in this thread**, not an abstract rule about good prose. Before changing a single
stylistic habit, measure it in the earlier drafts and in anything already sent:

    w=$(wc -w < FILE); echo "em:$(grep -o '—' FILE|wc -l) semi:$(grep -o ';' FILE|wc -l) en:$(grep -o '–' FILE|wc -l)"

Compare the new draft's density per word against the sent ones. A habit already present at
the same rate in a message the recruiter has *read* is not a tell — it is the voice, and
"fixing" it is what creates the anomaly. Only the deviations get touched.

What to look for, in order of how much it gives away:

1. **Structural repetition the user does not do.** Consecutive rule-of-three lists, semicolon
   chains, uniform paragraph lengths, every numbered item built the same way. Semicolon count
   is the usual giveaway in correspondence — most people use almost none. Fix by breaking the
   chain into plain sentences, which also reads better.
2. **Typographic artifacts nobody types in a chat or email client.** An en dash in a date
   range ("December–January"), curly quotes, a non-breaking space. Use "to" or a hyphen.
3. **Inconsistent contractions.** One uncontracted "that is" in a message that contracts
   everywhere else is a visible edit seam. Usually left behind by a late fix.
4. **Stacked enthusiasm boilerplate.** Three of "Happy to / Glad to / I'd be delighted to" in
   one message. Keep one.
5. **Vocabulary the user never uses.** leverage, robust, seamless, delve, landscape,
   underscore, testament, "it's not just X, it's Y", "that said". Check against the master
   resume and prior messages rather than guessing.
6. **Too-even register.** Every sentence the same length and temperature. A short blunt
   sentence among longer ones is how people actually write.

Do not sand off the user's real habits to hit some neutral average. Report the measurement,
say which items were deviations and which were baseline, and leave the baseline alone.

## Output

1. The draft at `<W>/roles/<role-folder>/reply-to-<recruiter>-v<N>.txt`.
   **Never overwrite the previous version** — the thread history is the working record.
2. Append a dated section to the role's job doc: what changed from the prior version and
   why, each substantive decision with its reasoning, and anything deliberately deferred.
   Update the doc's Status line and mark the superseded version superseded.
3. State plainly what the draft optimizes for, and what it gives up.
4. Flag any follow-up question the draft invites (e.g. volunteering an employment structure
   invites "so who is the employer?") so the user has that answer decided before sending.
5. Run the repeated-back-later test over the finished draft. Name anything cut for it, in one
   line, so the user knows it was a decision and not an omission.
6. Do not send anything. The user sends it.
