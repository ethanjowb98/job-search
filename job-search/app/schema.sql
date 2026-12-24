-- Job-search tracker schema. Full guide: README.md in this folder.

CREATE TABLE IF NOT EXISTS applications (
  id            INTEGER PRIMARY KEY AUTOINCREMENT,  -- the tracker ID, shown as [97] in notes and letters
  applied_on    TEXT,                               -- YYYY-MM-DD; NULL until submitted or if never recorded
  company       TEXT NOT NULL,
  role          TEXT NOT NULL,
  source        TEXT,
  url           TEXT,                               -- as captured; sometimes plain text, not a link
  url_key       TEXT,                               -- normalised for matching, e.g. linkedin:4482481965
  comp          TEXT,
  fit_score     INTEGER,                            -- out of 12; latest score when the fit text has several
  fit           TEXT,
  status        TEXT NOT NULL CHECK (status IN (
                  'saved','applied','screening','interview','offer','accepted',
                  'rejected','withdrawn','ghosted','closed','backup','on_hold')),
  status_detail TEXT,                               -- free text, e.g. "round 2 done 2026-10-30"
  next_action   TEXT,                               -- short: only the very next step
  next_due      TEXT,                               -- YYYY-MM-DD, if the next step has a date
  materials     TEXT,                               -- paths under job-search/, or "deleted <date>"
  posting_asks  TEXT                                -- free text: what the posting itself asks of the applicant
);

CREATE TABLE IF NOT EXISTS events (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  application_id INTEGER NOT NULL REFERENCES applications(id) ON DELETE CASCADE,
  event_date     TEXT NOT NULL,
  type           TEXT NOT NULL CHECK (type IN (
                   'applied','status_change','contact','form_answers','tailored','vet',
                   'reputation','gap','question','note','legacy_import')),
  body           TEXT NOT NULL,
  date_inferred  INTEGER NOT NULL DEFAULT 0         -- 1 = the source text gave no date for this line
);

CREATE TABLE IF NOT EXISTS skipped (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  skip_date   TEXT,
  company     TEXT NOT NULL,
  role        TEXT,
  url         TEXT,
  url_key     TEXT,
  reason      TEXT NOT NULL,
  source_file TEXT                                  -- original MD file; NULL for rows added after migration
);

CREATE TABLE IF NOT EXISTS sweeps (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  name       TEXT NOT NULL UNIQUE,                  -- e.g. feed-sweep-2026-11-07
  sweep_date TEXT,
  title      TEXT,
  body       TEXT                                   -- run notes: scope, sources, what was not covered
);

CREATE TABLE IF NOT EXISTS shortlist (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  sweep_id       INTEGER NOT NULL REFERENCES sweeps(id) ON DELETE CASCADE,
  section        TEXT,
  row_no         TEXT,
  company        TEXT,
  role           TEXT,
  location       TEXT,
  url            TEXT,
  url_key        TEXT,
  comp           TEXT,
  note           TEXT,
  status         TEXT,                              -- to vet, vetted, tailored, applied, skipped
  application_id INTEGER REFERENCES applications(id),
  raw            TEXT,                              -- original table row as JSON (migrated rows only)
  posting_asks   TEXT                               -- free text: what the posting asks of the applicant
);

CREATE TABLE IF NOT EXISTS asks (
  id             INTEGER PRIMARY KEY AUTOINCREMENT,
  application_id INTEGER REFERENCES applications(id) ON DELETE CASCADE,
  shortlist_id   INTEGER REFERENCES shortlist(id) ON DELETE CASCADE,  -- an ask recorded before the application existed
  position       INTEGER NOT NULL DEFAULT 0,
  label          TEXT NOT NULL,                     -- the question or request, as the posting words it
  kind           TEXT NOT NULL DEFAULT 'text' CHECK (kind IN (
                   'text','textarea','number','date','link','checkbox','radio','dropdown','file','video')),
  options        TEXT,                              -- JSON list, for checkbox / radio / dropdown
  hint           TEXT,                              -- where it goes, limits, anything the posting says about it
  required       INTEGER NOT NULL DEFAULT 1,
  answer         TEXT,                              -- text; a JSON list for checkbox; a path for file and video
  script         TEXT,                              -- video: the words to follow
  max_seconds    INTEGER,                           -- video: the posting's length limit
  session        TEXT,                              -- video: practice-session folder holding the recording
  suggestion     TEXT,                              -- Claude's proposed answer, waiting for you to use or dismiss it
  suggested_from TEXT,                              -- the answer as it was when the suggestion was written
  gap            TEXT,                              -- what the ask wants that your records don't show (Claude asks you)
  gap_reply      TEXT,                              -- your reply: what you did, for Claude to record in the master resume
  gap_state      TEXT,                              -- NULL open (or replied), 'real': you confirmed it is a real gap
  updated_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_asks_app   ON asks(application_id);
CREATE INDEX IF NOT EXISTS idx_asks_short ON asks(shortlist_id);

CREATE INDEX IF NOT EXISTS idx_app_status   ON applications(status);
CREATE UNIQUE INDEX IF NOT EXISTS idx_app_urlkey ON applications(url_key) WHERE url_key IS NOT NULL;
CREATE INDEX IF NOT EXISTS idx_events_app   ON events(application_id, event_date);
CREATE INDEX IF NOT EXISTS idx_skip_urlkey  ON skipped(url_key);
CREATE INDEX IF NOT EXISTS idx_skip_company ON skipped(company);
CREATE INDEX IF NOT EXISTS idx_short_urlkey ON shortlist(url_key);
CREATE INDEX IF NOT EXISTS idx_short_status ON shortlist(status);

-- Every application plus its calculated last_touch (latest event date).
CREATE VIEW IF NOT EXISTS v_applications AS
SELECT a.*,
       (SELECT MAX(e.event_date) FROM events e WHERE e.application_id = a.id) AS last_touch,
       a.status NOT IN ('rejected','withdrawn','ghosted','closed','accepted') AS is_open
FROM applications a;

-- Live rows only, short columns only.
CREATE VIEW IF NOT EXISTS v_pipeline AS
SELECT id, applied_on, company, role, status, fit_score, last_touch, next_action, next_due
FROM v_applications
WHERE is_open = 1
ORDER BY CASE status WHEN 'offer' THEN 0 WHEN 'interview' THEN 1 WHEN 'screening' THEN 2
                     WHEN 'applied' THEN 3 WHEN 'saved' THEN 4 ELSE 5 END, id;

-- Anything already handled, across all three tables. This replaces the old grep cross-check.
CREATE VIEW IF NOT EXISTS v_seen AS
SELECT 'application' AS kind, id AS ref, COALESCE(applied_on, '') AS seen_date, company, role,
       status AS outcome, url, url_key
FROM applications
UNION ALL
SELECT 'skipped', id, COALESCE(skip_date, ''), company, role, reason, url, url_key
FROM skipped
UNION ALL
SELECT 'shortlist', s.id, COALESCE(w.sweep_date, ''), s.company, s.role,
       COALESCE(s.status, 'listed in ' || w.name), s.url, s.url_key
FROM shortlist s JOIN sweeps w ON w.id = s.sweep_id;

-- Shortlisted postings still waiting on a decision.
CREATE VIEW IF NOT EXISTS v_open_shortlist AS
SELECT s.id, w.sweep_date, w.name AS sweep, s.section, s.company, s.role, s.location, s.url,
       s.comp, s.note, s.status
FROM shortlist s JOIN sweeps w ON w.id = s.sweep_id
WHERE lower(s.status) LIKE 'to vet%' OR lower(s.status) LIKE 'decide%'
ORDER BY w.sweep_date DESC, s.id;

-- Benefits as advertised by employers, kept to compare. Generated view: ../data/benefits.md
CREATE TABLE IF NOT EXISTS benefits (
  id         INTEGER PRIMARY KEY AUTOINCREMENT,
  employer   TEXT NOT NULL,
  role       TEXT,                                  -- with the tracker or shortlist ID, e.g. "SDET [195]"
  seen_date  TEXT,
  health     TEXT,
  leave_days TEXT,
  equipment  TEXT,
  salary     TEXT,
  shift      TEXT,
  heading    TEXT,                                  -- section title in the view; NULL = summary row only
  details    TEXT                                   -- Markdown under that heading: Source line, bullets, questions to ask
);

-- Company career-page checks, grouped by search round. Generated view: ../data/company-search-log.md
CREATE TABLE IF NOT EXISTS search_rounds (
  id      INTEGER PRIMARY KEY AUTOINCREMENT,
  heading TEXT NOT NULL UNIQUE,                     -- e.g. "Round 14 — 2026-12-24 (30 companies)"
  intro   TEXT,                                     -- prose above the table
  outro   TEXT                                      -- prose below it
);

CREATE TABLE IF NOT EXISTS company_checks (
  id       INTEGER PRIMARY KEY AUTOINCREMENT,
  round_id INTEGER NOT NULL REFERENCES search_rounds(id) ON DELETE CASCADE,
  company  TEXT NOT NULL,
  status   TEXT NOT NULL                            -- no role / skipped: <reason> / unverified / free text
);
CREATE INDEX IF NOT EXISTS idx_checks_company ON company_checks(company);
