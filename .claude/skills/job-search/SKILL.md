---
name: job-search
description: Build or refresh the job-search deep links for the roles in the workspace's rules, triage the feed, and output a shortlist of postings worth vetting. Use at the start of a job-search session, or when the feed has gone stale or thin.
model: sonnet
effort: medium
---

# Search for full-time roles

Step 1 of the workflow in `job-search/README.md`. Produces links + a shortlist; it does
**not** decide whether to apply — that's `/job-vet`.

**Paths:** `<W>` below is the active workspace folder. Get it with
`python job-search/app/tracker.py workspace root`. Rules live in `<W>/rules.md`.

## First, check the rules are current

Read `<W>/rules.md`. If it is missing or any `TODO:` is left, stop and tell the user to run
`/setup-workspace`. Without the comp floor and scope, `/job-vet` can't screen postings.

**Print the scope first.** Use only the `Scope`, `Comp` and `Exclusions` sections of
`rules.md`, not older notes or memory. Open the reply with them in 2–3 lines, e.g.
*"Scope (as of <date in rules.md>): <where>; <visa rule>. Floors: <per work type>. Say if
any of this is out of date."* This is how a stale rule gets caught in one session instead of
silently skipping postings for weeks.

## Produce the deep links

The current ready-to-click links live in **`<W>/data/job-search-links.md`**. Read
that file first — output what's there unless the user asks for a change. If it does not
exist yet, build it from the `Target` section of `rules.md` (one link per job board below).

Default filters (from `rules.md` `Target` and `Scope` — keep it and
`data/job-search-links.md` in sync):

- Query: the role titles joined with OR, AND the stack keywords joined with OR, both from
  `rules.md` `Target`.
- Adjacent titles, **every sweep**, if `rules.md` `Standing preferences` lists any: same pay
  floors, own section in `data/job-search-links.md`.
- LinkedIn: remote only (`f_WT=2`), sorted by most recent
- Indeed: same keywords, `l=Remote`
- RemoteOK / We Work Remotely: broader remote-board fallback
- Regional job boards listed in `data/job-search-links.md` (or named in `rules.md`): run them every sweep

Output all the links ready to click. If the user asks for a variant (on-site included,
region lock, seniority filter, specific tool), build it by adjusting params, explain the
one knob you turned, and write the change back to `data/job-search-links.md`.

## Fetch the feed yourself

Don't wait for the user to paste postings — pull them with the `claude-in-chrome` browser
tools. If those tools are deferred, load them in one batched `ToolSearch` call first (see
the `claude-in-chrome` MCP instructions for the exact query), then:

0. **Use the browser profile named in `rules.md` `Browser`.** If a browser tool reports
   several connected browsers, ask the user which one it is rather than picking one yourself.
   To just open links for the user (no automation), run
   `.\scripts\open-in-chrome.ps1 -File <W>\data\job-search-links.md` instead.

1. Open each deep link (A first; add B if A is thin; C/D only if both are thin — they're
   low-signal per the notes in `data/job-search-links.md`) in a new tab with
   `tabs_create_mcp`.
2. Pull the listing text with `get_page_text` (preferred over screenshots — it's
   structured enough to parse title/company/comp/location directly, and cheaper than
   `read_page`/`computer` for a results list).
3. Parse out each posting's title, company, comp (if shown), remote/on-site, and posting
   URL — **capture the URL for every posting you open, not just the ones you shortlist**.
   For LinkedIn, the tab URL after clicking a card carries `currentJobId=<id>`; convert it
   to the canonical, shareable form `https://www.linkedin.com/jobs/view/<id>/` rather than
   keeping the whole search-query URL. For Indeed/RemoteOK/WWR, use the posting's own
   permalink. This URL is not optional metadata — carry it through to every output below
   (shortlist table, Skipped-table row) so `/job-vet` and `/resume-tailor` never have to
   ask "what's the link" or leave a `[FILL — paste job URL]` placeholder in the tracker.
4. If a site demands login to show results (LinkedIn does past the first page or so),
   use whatever session is already active in that tab — don't attempt to log in or enter
   credentials yourself. If the page shows a login wall with no session, **pause and ask
   the user to sign in** (see "When you get stuck" below) rather than trying to work
   around it or moving on.
5. Go easy on request pace — one tab/page load at a time, no rapid-fire pagination. If a
   site starts serving CAPTCHAs, a Cloudflare "Just a moment" / "Additional Verification"
   page, blank results, or anything that looks like bot detection, **pause and ask the
   user to clear it** (see "When you get stuck" below). Don't retry, solve it, or work
   around it yourself.
6. Close tabs you opened (`tabs_close_mcp`) once you've pulled the text you need — but
   **not** a tab that is waiting on the user to fix a login or bot check (see below).

### Token rule and getting stuck

- Read pages with `get_page_text`/`find` first; screenshot only when layout matters.
  Batch steps with `browser_batch`.
- On a login wall, Cloudflare or CAPTCHA: follow the `Browser` rule in `rules.md` — stop, leave
  the tab open on the stuck page, tell the user the site/URL/blocker and what you'll do
  next, and wait for "resume". Log a site as "not covered" only if the user says skip.

The user can still paste postings directly (e.g. from a job alert email) — treat those the
same as fetched ones, just skip the fetch step for that batch.

## Drop what's already been seen

Before triaging, cross-check every posting against the tracker database. Guide:
`job-search/app/README.md`. Don't read files: run `python job-search/app/tracker.py seen "<company, or posting URL>"` for each
posting. A URL matches across link variants (LinkedIn, Jobstreet and Indeed job IDs). For a big
batch, use one `sql` query on `v_seen` (match on company + role, and posting URL when you have
one; titles get re-posted with minor wording changes):

- `kind = application`, open status → don't shortlist it again; note it's in-flight instead.
- `kind = application`, closed status → applied before and ended; don't re-shortlist. When the
  user reports a rejection/withdrawal at any point, close it out per "Closing out an
  application" in `job-search/app/README.md`.
- `kind = skipped` → don't re-triage or re-log it, even if the current pass would
  have picked a different reason. Silently exclude it from the output (a one-line "N
  postings excluded as already-seen" in the summary is enough — don't list them again).
- `kind = shortlist` → already listed in an earlier sweep; check its status before listing again.

This is what makes the skipped table's own purpose ("so they aren't re-vetted") actually
hold across sessions.

## Triage the feed

Once you have the raw postings (fetched or pasted) and filtered out already-seen ones, do
a 10-second pass on each remaining posting and bucket it:

- **Shortlist** — plausible skill match against the Technical Skills list in
  `<W>/resume/master-resume.md`, comp looks at/above the floor in `rules.md` `Comp` (or
  undisclosed but company/role signals it's plausible), remote/location fits. Needs full
  `/job-vet`.
- **Skip now** — clear comp-floor miss, wrong stack entirely (e.g. a role with none of the
  stack keywords in `rules.md` `Target`, or a stack with zero overlap), on-site-only in a location that's not
  viable, or a match on the `Exclusions` blocklist in `rules.md`. Log it with
  `python job-search/app/tracker.py skip --company "..." --role "..." --url "..." --reason "..."`, always with the
  one-line reason **and the posting URL** — the URL is what lets a future pass match on
  it, not just company+role text, per the cross-check step above. **Start the reason with
  its tag** from the scope block (`location-only:`, `comp:`, `stack:`, `industry:`,
  `blocklist:`, `contract:`, `fit N/12:`). Use `location-only:` only when every other gate
  passes, so a later location-rule change can reopen exactly those rows.
- **Unclear** — ask the user for the missing piece (usually comp — LinkedIn/Indeed
  postings often omit it; check the company's other listings or Glassdoor/Levels.fyi if
  the user wants that dug up).

## Output

1. The deep links.
2. A shortlist table: `# | company | role | source | posting URL | comp (if shown) | remote/on-site | why shortlisted`
   — every row carries its own deeplink, not just the search-feed link from step 1.
3. A one-line recommendation on how many to carry into `/job-vet` — pace this to the
   hours per week the user has for the search (ask once if `rules.md` doesn't say) and to
   interview prep already booked.
4. If the feed was thin, suggest the single filter to loosen (see "If the feed is thin"
   in `data/job-search-links.md`) and give the adjusted link.
5. Log skips yourself with `python job-search/app/tracker.py skip`, or `skip-bulk <file.json>` for a batch (you already have
   the postings in hand — no need to ask the user to do it).
   **Then report the rule-driven skips in one line:** counts by tag
   for the skips the user might disagree with, e.g. *"Skipped 23 on rules alone: 15
   location-only, 6 comp, 2 industry. Say if any rule is wrong."* Never
   let a gate skip postings without the user seeing the count.
6. **Always record the shortlist.** Every run, before replying, save it to the database. Never leave the shortlist
   only in chat:
   - `python job-search/app/tracker.py sweep-add --name feed-sweep-<YYYY-MM-DD> --title "..." --body-file <notes.md>` (add `-b`,
     `-c` for a second run the same day). The notes hold date, scope, sources run and what wasn't
     covered; write them to the scratchpad first.
   - One `python job-search/app/tracker.py shortlist-add --sweep <name> --company ... --role ... --location ... --url ... --comp ...
     --note "<why shortlisted>"` per posting (status starts at `to vet`). For
     "needs your decision" items (industry, scope), keep `to vet` and start the note with the open question.
     There is no `decide` status.
   - Saving refreshes `<W>/data/open-shortlist.md`, the file the user reads. Status moves
     `to vet` → `vetted` → `tailored` → `applied` / `skipped`.
   - Mention `<W>/data/open-shortlist.md` in the reply, as a markdown link.
