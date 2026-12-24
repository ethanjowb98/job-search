# Job board feature docs

One file per feature, for whoever changes the board's code. Each file covers what the feature does, how it works,
which files and endpoints it uses, its rules and limits, its tests, and where to start a change.

For using the board, see [../../README.md](../../README.md). For the overall structure and the rules about where code
goes, see [../../ARCHITECTURE.md](../../ARCHITECTURE.md).

| Area | Feature | Doc |
|---|---|---|
| Board | Lanes, cards, chips, live sync | [board-and-lanes.md](board-and-lanes.md) |
| | Search and filters | [filters.md](filters.md) |
| Cards | The side panel and its buttons | [card-panel.md](card-panel.md) |
| | Status changes from forms: applied, skip, close, email | [card-changes.md](card-changes.md) |
| | Drag and drop between lanes | [drag-and-drop.md](drag-and-drop.md) |
| | What the posting asks of the applicant, including video asks | [posting-asks.md](posting-asks.md) |
| Claude | Skill buttons and the prompts behind them | [claude-skills.md](claude-skills.md) |
| | Claude terminals inside the board, session states, the Sessions menu | [claude-in-board.md](claude-in-board.md) |
| Interview | The Interview section: prep docs, practice sessions, Retry, Delete | [interview-section.md](interview-section.md) |
| | Study quiz | [quiz.md](quiz.md) |
| | Recorder: your video scripts and takes | [recorder.md](recorder.md) |
| | Library of study packs | [library.md](library.md) |
| Reading | The reading window | [reading-window.md](reading-window.md) |
| | Comments and Claude's answers | [comments-and-answers.md](comments-and-answers.md) |
| | Highlights | [highlights.md](highlights.md) |
| | Reading status | [reading-status.md](reading-status.md) |
| | Focus and full screen | [focus-and-full-screen.md](focus-and-full-screen.md) |
| | Read aloud and Prepare audio | [read-aloud.md](read-aloud.md) |
| Profile | First-run setup, resume drop, photo, pay and location rules, application answers | [profile-and-onboarding.md](profile-and-onboarding.md) |
| Other | Download PDF | [pdf-export.md](pdf-export.md) |
| | Phone access | [phone-access.md](phone-access.md) |

Design notes: [posting-asks-design.md](posting-asks-design.md) (why Posting asks works as it does; built 2026-12-13).

## Writing a new one

Copy the headings of any doc here: **What it does**, **How it works**, **Where it lives**, **Rules and limits**,
**Tests**, **Changing it**. Name files and functions so a reader can grep for them. Don't copy code. When a rule
already has an owner (see "Where each concept lives" in ARCHITECTURE.md), point to that owner and don't restate
the rule. When you change a feature, update its doc in the same commit.
