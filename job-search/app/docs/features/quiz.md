# Study quiz

## What it does

When a prep folder or study pack has a `quiz.json`, its card or pack shows what you know, what to review, and
**Take the quiz**. The quiz page (`/quiz/<folder>`) asks multiple-choice, typed and spoken questions. It saves
each answer, lets you go back through the round, and links each question to the place in the study notes where
it is covered. **Ask for more** saves a request for more questions on a topic. The next **▶ Update quiz** run
(`/interview-quiz`) writes those questions and clears the requests.

## How it works

- `bq.folder_for(name)` finds the folder: a prep folder or a pack.
- `bq.load(folder)` reads `quiz.json` and checks every question (`check()`). A question has a type in `TYPES`
  (`choice`, `text`, `say`), text, answers, and a `source` pointing at a document and heading in that folder.
  `headings()` checks that the heading exists, caching each document's headings by its modified time.
- `GET /quiz/<folder>` serves `web/quiz.html`. `GET /api/quiz/<folder>` returns `page_data()`: the quiz, your
  progress and the waiting requests.
- `POST /api/quiz/<folder>` saves results (`record()`) to `quiz-progress.json`.
  `POST /api/quiz/<folder>/requests` saves a request (`ask()`) to `quiz-requests.json`.
- `skills.interview_quiz()` tells `/interview-quiz` how many requests are waiting (`quiz_requests_wanted()`). The
  skill marks them done with `quiz.py`, which calls `fulfilled()`.
- **Read this in the study notes** opens the same reading window as the board (see
  [reading-window.md](reading-window.md)).

## Where it lives

| Part | File |
|---|---|
| Quiz rules, progress, requests | `jobboard/features/quiz.py` (`load`, `check`, `progress`, `record`, `ask`, `fulfilled`, `waiting`, `summary`, `page_data`) |
| Command line | `app/quiz.py <folder>`: checks a quiz and lists its requests |
| Page | `web/quiz.html` (its script is inline); uses `web/js/core.js` and the reading window |
| Card summary | `bq.summary()`, shown by `interviewSection()` and the Library |
| Endpoints | `GET /quiz/<folder>`, `GET /api/quiz/<folder>`, `POST /api/quiz/<folder>`, `POST /api/quiz/<folder>/requests` |
| Data | `<folder>/quiz.json` (in git); `quiz-progress.json` and `quiz-requests.json` (not committed), both through `core.JsonStore` |

## Rules and limits

- `MAX_REQUESTS` is 50 per folder. Text limits are in `LIMITS`: topic 100, note 1,000, question 100 characters.
- An answer stays as given. Only a typed answer still offering **I was right** can be overruled later.
- A question whose source heading has gone fails the check, and `quiz.py` says so.

## Tests

`tests/test_board_quiz.py` covers loading and checking, progress, requests and the endpoints.

## Changing it

- **A new question type:** add it to `TYPES`, check it in `check()`, and draw it in `quiz.html`. Then update
  `/interview-quiz`'s skill file so it can write that type.
- The quiz page's script is still inline (see "Not centralized yet" in ARCHITECTURE.md). Moving it to
  `web/js/quiz.js` is the next step if it grows.
