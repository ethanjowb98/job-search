# Job search

A job-search workbench you run with Claude Code: a tracker and kanban board for your applications, plus skills that
find postings, vet them against your rules, tailor a resume and cover letter, reply to recruiters, and prepare you
for interviews. It holds no one's data. Each person gets a **workspace** with their own database, resume and rules,
so several people can share one install and never see each other's search.

## Install

**Windows, quickest:** double-click `install.cmd` in this folder (or run `install.ps1`). It uses winget to install
Python 3.12 and the `markdown` and `pypdf` packages, then asks before adding the optional parts, including a **Job Board** Start menu shortcut. Safe to re-run.
Then install [Claude Code](https://claude.com/claude-code) if you haven't.

**By hand**, by what you want to use:

| You want | Install |
|---|---|
| The board, tracker, skills (required) | Python 3.12+, [Claude Code](https://claude.com/claude-code) |
| PDF export of prep docs, `/md-to-pdf` | `python -m pip install markdown`, and Microsoft Edge (already on Windows) |
| Reading a PDF resume into your profile | `python -m pip install pypdf` |
| Resume and cover-letter PDFs | Node 23.6+, then `npm run setup` in `job-search/resume/tools/` (once; downloads Chromium) |
| Interview practice, review, dictation | [uv](https://docs.astral.sh/uv/), ffmpeg on PATH, Chrome. The speech and video models download on first `/interview-review`; a GPU helps but isn't required |
| Read-aloud voices | `kokoro-v1.0.onnx` and `voices-v1.0.bin` in `job-search/interview-practice/models/` (see its README) |
| Job search from the browser (`/job-search`, `/job-vet`) | The Claude in Chrome extension, signed in to the sites you use |

The board itself uses only the Python standard library, so it runs with just the first row. Check the install with
`python job-search/app/tests/run_all.py`.

## Start

1. Open this folder in Claude Code.
2. Run `/setup-workspace`. It asks for a name, interviews you about the role you want, where you'll work, your pay
   floor, what to avoid, and how to answer "why did you leave", then saves `workspaces/<name>/rules.md` and your
   master resume.
3. Open the board: `python job-search/app/board.py` (it opens in your browser), or double-click `scripts/open-board.cmd`.

## Daily flow

| Step | Command | What it does |
|---|---|---|
| 1 | `/job-search` | Builds search links, reads the feed, shortlists postings |
| 2 | `/job-vet` | Scores one posting against your rules: apply, apply with caveats, or skip |
| 3 | `/resume-tailor` | Tailors your resume and cover letter from your master resume (no invented facts) |
| 4 | `/recruiter-reply` | Drafts replies at the salary and profile stage |
| 5 | `/interview-prep`, `/interview-practice`, `/interview-review`, `/interview-quiz` | Prep docs, recorded mock interviews, review, quizzes |

The board shows every posting and application as a card; drag cards between lanes and open one for its notes,
prep and answers.

## Several people, one install

- `python job-search/app/tracker.py workspace new <name>`, then `/setup-workspace`, adds a person.
- Switch from the dropdown in the board's header, or `python job-search/app/tracker.py workspace use <name>`, or set
  the environment variable `JOBSEARCH_WORKSPACE=<name>` for one terminal.
- Everything personal lives under `workspaces/<name>/` (database, resume, roles, prep, practice sessions,
  `rules.md`). It is git-ignored, so it never reaches a repo you push.
- Close Claude windows opened from the board before switching; the board restarts to switch.

## Your rules

`workspaces/<name>/rules.md` is the one place your preferences live: identity, target roles and stack, where you'll
work, pay floors, exclusions and blocklist, your exit answer, voice, and browser profile. The skills read it and stop
if it is missing or has a `TODO:` left. Change a rule by editing the file (date the line).

## Folders

| Folder | What it is |
|---|---|
| `job-search/app/` | The tracker (`tracker.py`), the board (`board.py`), tests, docs: start with `app/README.md` |
| `job-search/interview-practice/` | The recorder used by `/interview-practice` |
| `job-search/resume/tools/` | The ATS-friendly PDF builder; run `npm run setup` in that folder once |
| `.claude/skills/` | The skills above |
| `workspaces/` | One folder per person (empty here) |
| `scripts/` | Helpers, and `export_template.py`, which rebuilds this template from its source repo |

## Run the tests

`python job-search/app/tests/run_all.py`
