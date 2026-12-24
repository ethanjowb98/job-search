---
name: reply-voice
description: Writing style and voice rules for messages the user sends to recruiters, hiring contacts and other outside readers - receiver-centred, warm but not personal, forward-looking close. Use when drafting or revising any outbound message (LinkedIn, email, chat), alongside /recruiter-reply and /resume-tailor cover letters.
---

# Voice for outbound messages

The person's own greeting, sign-off and mechanics live in `<W>/rules.md` `Voice`
(`<W>` = `python job-search/app/tracker.py workspace root`); where it says something, it wins over the
defaults below. If `rules.md` is missing, use the defaults.
Content rules (what to disclose, comp, floors) live in `/recruiter-reply`. This skill only
governs how the message sounds. Apply it as a separate read after the content is settled.

## Core principle: write it as the receiver will read it

The first draft of a message is usually organised around the user's own position: what they
can and can't do, what they need to know, what they'd prefer. Read it as the recipient, who
sees a stranger listing constraints. Rewrite so it opens with the recipient's situation and
asks, and every sentence answers "what does this give her?".

## Rules

1. **Lead with the receiver.** Open by thanking them and responding to what they said (the
   role, their timing). The user's own details (location, start date) go in as answers to
   their needs, not as announcements.
2. **Do not pre-disqualify.** The recruiter's gate checks fit and ease of placing; whether the user can work in a given language or tool is tested at the technical interview, by the team. So do not volunteer a gap on a secondary item, and never add an exit line like "If Y is a firm must-have, I completely understand". Name the user's own stack as a fact ("My frameworks have been in <the user's real stack>") and let the reader judge. Answer plainly if asked directly. Never claim what the CV does not support. If the gap is the headline requirement of the JD (the stack named first as core), expect a hard stop: keep the reply to one short message instead of drafting versions.
3. **Lead the credentials with what matches**, then the one thing that differs. Never claim
   what the master resume does not support (see `/recruiter-reply` accuracy pass).
4. **Explain why you ask.** A question back gets a short reason ("That would help me give
   you a proper answer"), so it reads as moving things forward, not as screening them.
5. **Warm, not personal.** Cut phrases that imply a closeness that isn't there:
   - "thinking of me" -> "reaching out"
   - No personal well-wishes to a stranger.
6. **Close forward, never shut the door.** End on appreciation plus the next step, e.g.
   "Thanks again for reaching out. I look forward to hearing more about the role."
   Banned closers, because they read as ending the conversation: "I hope the search goes
   well", "hope this helps", "good luck", "no hard feelings", "feel free to reach out".
7. **No urgency or pressure words** (need, urgent, immediately available). Availability is
   stated as a plain fact: "can start within two weeks".

## Mechanics (defaults; `rules.md` `Voice` overrides, and the person's sent messages are the baseline)

- Plain sentences. No em dashes, en dashes or semicolons in short messages; in a longer email a few
  em dashes are tolerable, in chat none.
- Use the Oxford comma in lists of three or more ("Python, Docker, CI/CD pipelines, and API testing") and no comma before "and" when it joins two verbs ("reaching out and for sharing").
- Contract consistently ("I'm", "I've", "it's").
- Short paragraphs, 120-170 words for an inbound-recruiter reply. One question back.
- Sign off with the sign-off in `rules.md` `Voice` (default: "Best," and the person's first name from `Identity`).

## Grammar and phrasing checks (from the v2 review)

- **No doubled quantifiers:** "over 4+ years" -> "over 4 years" or "4+ years".
- **Make the person the subject** of a match: "I've worked with most of your list", not "your
  list matches what I've worked with".
- **Split long sentences that trail a clause** ("..., plus X, over N years that include Y").
  Give the experience claim its own sentence: "That's over 4 years of experience, including...".
- Idioms like "bring the framework design across" and "give you a proper answer" are fine for
  a reader in the person's own region; leave them.

## Presenting the draft in chat

Show the message as plain text, not a blockquote (no `>` prefix on any line) and not
indented, so the user can copy and paste it with no stray characters. Put it between two
`---` lines, with the explanation and notes outside them. Applies to every draft produced
under `/recruiter-reply` and cover letters shown in chat.

## Self-check before handing over

- Does the first sentence respond to them, not introduce the user?
- Is every "I" sentence paired with something the receiver gains or decides?
- Any line that sounds like closing the conversation, or like intimacy with a stranger?
- Any gap volunteered, confessed, or paired with an exit line? (Name the stack as a fact; leave depth to the interview.)
- Any doubled quantifier, backwards subject, or trailing clause (see Grammar checks)?

## Worked example (before -> after)

Before: "On the stack, I'll be straight with you. ... I haven't used C# ... if C# is a hard
requirement it's better we both know now. ... Thanks again for thinking of me."

After: "The one piece that differs is the core stack. My frameworks have been in Python and
TypeScript, so I haven't used C# or RestAssured.Net professionally. If the team is open to
someone who can bring the framework design across, I'd love to be considered. If C# is a
firm must-have, I completely understand. ... Thanks again for reaching out. I look forward
to hearing more about the role."

