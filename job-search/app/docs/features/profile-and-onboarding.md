# Profile, resume drop and settings (design)

Status: **built** (not yet wired into the skills, see below). Page: `/profile` (`web/profile.html`, `web/js/profile.js`, `web/css/profile.css`, tokens from `design/design.css`). Server: `jobboard/features/profile.py`, routes `GET/POST /api/profile`, `/api/profile/resume`, `/api/profile/photo`, `/api/profile/export`, `/api/profile/reset`. Data: `db/profile.json`, `db/profile/` (resume, photo). Tests: `tests/test_board_profile.py`. Design mock: [../../design/profile-onboarding.html](../../design/profile-onboarding.html).

First run: the board opens `/profile` until setup is finished or skipped. After that the board header has a **Profile** button; `/profile#rules` opens a tab directly.

### Built vs. not yet
- **Not built:** AC-11 (before/after preview when replacing the resume; the new file replaces the old one), the unsaved-changes prompt of AC-10 (the browser's leave-page warning is used instead), reading PDFs without the optional `pypdf` package (the file is kept, the fields are filled by hand), AC-24 and AC-28 (no skill reads this profile yet), skills in the review step.
- **AC-12 is open:** the pay rules and location preferences here are a second copy of `01-target-and-comp.md` and the memory rules. `/job-search` and `/job-vet` still read those, not this page.

## What it is

First run asks for a resume, fills a profile from it, and asks for the few search rules the board needs. After that the
same data lives on a Profile page with settings. Scope is deliberately small: one user, local data, no accounts.

## Screens

1. **Onboarding, 3 steps:** Resume drop → Check details → Search rules. Step indicator on top, focus moves to each step's heading.
2. **Profile and settings:** header (name, headline, completeness meter, Replace resume) and six sections: Resume, Personal details, Search rules, Application answers, App preferences, Data and privacy.

## Settings found in this repo's rules (starting list)

| Section | Settings |
|---|---|
| Personal details | name, headline, email, phone, home address, LinkedIn, portfolio/GitHub, languages |
| Search rules: compensation | ordered rule table (work setup + shift/place/role type → minimum, market median or no floor, plus tolerance), part-time pro-rata, pay-not-listed behavior |
| Search rules: location | home base, usable time zones, work setups in preference order, on-site/hybrid places, remote regions (incl. excluded ones), relocation with visa sponsorship, countries of interest |
| Search rules: skip list | skipped industries, skipped employers |
| Application answers | current and desired pay, availability/start date, work authorization, last-employer wording, degree answer, years of AI experience |
| App preferences | theme, browser profile for applying, reduced motion |
| Data and privacy | export, reset |

Open question: some of these live today in memory files and `01-target-and-comp.md`. Decide the single source before building (see Acceptance criteria AC-12).

## Acceptance criteria

**Resume drop**
- AC-1. The drop zone accepts a file by drag-and-drop **and** by click/keyboard (Tab to focus, Enter or Space opens the picker). Dragging is never the only way.
- AC-2. Accepted types: PDF, DOCX, Markdown, text. Max 5 MB. Anything else shows an inline error next to the drop zone naming the problem and the fix, announced to screen readers (`role="alert"`). Continue stays disabled.
- AC-3. After a valid file: filename, a progress bar with a value, and a status line ("Reading…", then what was found). Remove clears it and returns to the empty state.
- AC-4. "Skip, I'll fill it in by hand" is always available and leads to empty fields in step 2.
- AC-5. If the file cannot be read (scanned image, corrupt, password), the page says so and offers Try another file or Skip. No data is lost and nothing is partially saved.

**Check details**
- AC-6. Every extracted field is editable. Fields read with low confidence carry a visible "Check" note (text, not colour alone).
- AC-7. Nothing is written to the profile until the user presses Continue/Finish. Back never loses typed values.
- AC-8. Email and URL fields validate on blur with an inline message tied to the field (`aria-describedby`). Required: name only.

**Search rules and settings**
- AC-9. Setup can be completed in under 2 minutes with defaults, and every step 3 value is editable later in Settings.
- AC-10. Each settings section has explicit Save and Discard. Unsaved changes prompt before leaving the section. A saved change shows a toast and persists after reload.
- AC-11. Replace resume shows what changed (added, removed, edited) before overwriting. Cancel keeps the old resume.
- AC-12. One source of truth per setting: the Profile page reads and writes the same store the board and skills read. No second copy that can drift.
- AC-13. Reset requires a confirmation dialog that names what will be cleared and what stays (applications). Export downloads one file.
- AC-14. Pay and address stay local. Nothing from the profile is sent to an outside service without an explicit action.

**Compensation rules**
- AC-20. Rules are a table; each row has a condition (work setup, optionally shift, place or role type), a rule type (Minimum, Market median, No floor), an amount with currency and period when it is a Minimum, and a tolerance.
- AC-21. Rows are evaluated top to bottom and the first match wins. Order changes by dragging the grip, or by focusing the grip and pressing Up or Down (no drag-only). A posting that matches no row falls back to "Pay not listed"/no-rule handling, shown in the verdict as "no rule matched".
- AC-22. Adding a row requires a work setup; an amount must be a positive number. Errors appear inline on the row. Two rows with identical conditions warn that the lower one never applies.
- AC-23. Part-time and contract roles are judged pro-rata against the matching row when the toggle is on; skipped when off.
- AC-24. Every verdict that uses a rule says which row it used and by how much the posting passes or misses it.

**Location preferences**
- AC-25. Work setups (remote, hybrid, on-site) are ranked; the rank orders shortlists and does not exclude lower choices.
- AC-26. On-site/hybrid places and remote regions are separate lists. A region can be marked as excluded (for example EU-only hiring when you have no eligibility); excluded entries are skipped on sight, with the reason shown.
- AC-27. Relocation abroad is its own toggle with an optional country-of-interest list; turning it off hides abroad postings that need relocation.
- AC-28. Changing any rule or location preference writes a one-line receipt ("Saved: …") and updates the same store the job-search and job-vet skills read (see AC-12).

**Profile photo**
- AC-29. The avatar shows initials until a photo is set. Clicking the avatar (camera badge) opens the picker; "Remove" appears once a photo exists and returns to initials.
- AC-30. PNG, JPG or WebP, 2 MB max; otherwise an inline, announced error and the old photo stays. The image has alt text and is cropped to a circle without distortion.
- AC-31. The photo is stored locally and used only where a form asks for one. Standard resume PDFs stay photo-free.
- AC-32. The header has no separate Replace resume button; resume replacement lives in the Resume tab only.

**Quality bar (applies to all)**
- AC-15. Keyboard only: every control reachable, visible focus ring, logical order, settings tabs operable with arrow keys.
- AC-16. Text contrast at least 4.5:1 in light and dark; status never conveyed by colour alone.
- AC-17. Touch targets at least 44px on narrow screens; layout works at 375, 768, 1024 and 1440px with no horizontal scroll (settings nav becomes a horizontal strip below 720px).
- AC-18. Motion respects `prefers-reduced-motion`. Progress and errors are announced via live regions.
- AC-19. First paint of the page shows no layout shift when the file card or error appears (space reserved or inserted below the zone).

## Not decided

- Where the profile is stored (SQLite in `db/` vs a file). Needs a decision before AC-12 can be built.
- How resume parsing works (Claude call vs local parser). The mock fakes it.
