#!/usr/bin/env python3
"""Tests for tracker.py. Works on a temp copy; never touches jobs.db. Run: python test_tracker.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import contextlib
import gc
import io
import json
import shutil
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

import tracker as t

REAL_DB = t.DB


def run(*args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        parsed = t.parser().parse_args([str(a) for a in args])
        parsed.fn(parsed)
    gc.collect()  # release file handles so Windows lets a test delete the DB
    return out.getvalue()


class UrlKey(unittest.TestCase):
    def test_same_job_across_url_forms(self):
        self.assertEqual(t.url_key("https://www.linkedin.com/jobs/view/4482481965/"), "linkedin:4482481965")
        self.assertEqual(t.url_key("https://ph.linkedin.com/jobs/view/qa-engineer-at-acme-4482481965?trk=x"), "linkedin:4482481965")
        self.assertEqual(t.url_key("https://www.linkedin.com/jobs/search/?currentJobId=4482481965"), "linkedin:4482481965")
        self.assertEqual(t.url_key("https://ph.jobstreet.com/job/95378229?ref=a"), "jobstreet:95378229")
        self.assertEqual(t.url_key("https://ph.indeed.com/viewjob?jk=6bcc2f04384ef10a&from=x"), "indeed:6bcc2f04384ef10a")

    def test_non_links(self):
        self.assertIsNone(t.url_key("not captured"))
        self.assertIsNone(t.url_key(None))

    def test_generic_host(self):
        self.assertEqual(t.url_key("https://Jobs.Lever.co/Acme/abc/"), "jobs.lever.co/acme/abc")


class Fit(unittest.TestCase):
    def test_uses_latest_score(self):
        self.assertEqual(t.fit_score("11/12 → 9–10/12 after reputation flag"), 9)
        self.assertEqual(t.fit_score("8/12 (job-vet 2026-11-03)"), 8)
        self.assertIsNone(t.fit_score(""))


class Commands(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        t.DB = self.dir / "jobs.db"
        t.DUMP = self.dir / "dump.sql"
        t.VIEW_TRACKER = self.dir / "job-tracker.md"
        t.VIEW_SHORTLIST = self.dir / "open-shortlist.md"
        t.VIEW_BENEFITS = self.dir / "benefits.md"
        t.VIEW_CHECKS = self.dir / "company-search-log.md"
        run("add-app", "--company", "Acme", "--role", "SDET", "--url", "https://jobs.lever.co/acme/1",
            "--status", "applied", "--applied-on", "2026-11-01", "--next", "Wait", "--fit", "8/12")
        self.app = self.q("SELECT MAX(id) FROM applications")[0][0]

    def tearDown(self):
        t.DB = REAL_DB
        shutil.rmtree(self.dir, ignore_errors=True)

    def q(self, sql, *params):
        with contextlib.closing(sqlite3.connect(t.DB)) as conn:
            return conn.execute(sql, params).fetchall()

    def test_company_check_and_benefit_flow(self):
        run("check-add", "--round", "Round 1", "--company", "Zeta Corp", "--status", "no role")
        run("check-add", "--round", "Round 1", "--company", "Eta Ltd", "--status", "unverified")
        self.assertEqual(self.q("SELECT COUNT(*) FROM search_rounds")[0][0], 1)
        self.assertIn("Zeta Corp", run("seen", "Zeta"))
        self.assertIn("| Eta Ltd | unverified |", t.VIEW_CHECKS.read_text(encoding="utf-8"))
        run("benefit-add", "--employer", "Acme", "--role", "SDET [1]", "--health", "HMO day 1",
            "--heading", "Acme - SDET [1]", "--details", "- 20 leave days")
        view = t.VIEW_BENEFITS.read_text(encoding="utf-8")
        self.assertIn("| Acme | SDET [1] |", view)
        self.assertIn("## Acme - SDET [1]\n\n- 20 leave days", view)

    def test_duplicate_url_is_refused(self):
        with self.assertRaises(SystemExit):
            run("add-app", "--company", "Acme", "--role", "Other", "--url", "https://jobs.lever.co/acme/1/")

    def test_status_change_logs_event_and_refreshes_view(self):
        run("update", self.app, "--status", "interview", "--detail", "round 1", "--next", "Prep", "--due", "2026-11-20")
        self.assertEqual(self.q("SELECT status, next_due FROM applications")[0], ("interview", "2026-11-20"))
        self.assertTrue(self.q("SELECT 1 FROM events WHERE type = 'status_change'"))
        self.assertIn("Prep", t.VIEW_TRACKER.read_text(encoding="utf-8"))

    def test_empty_string_clears_a_field(self):
        run("update", self.app, "--next", "")
        self.assertIsNone(self.q("SELECT next_action FROM applications")[0][0])

    def test_close_leaves_pipeline_but_stays_seen(self):
        run("close", self.app, "--status", "rejected", "--detail", "by email", "--materials-deleted")
        self.assertEqual(self.q("SELECT COUNT(*) FROM v_pipeline")[0][0], 0)
        self.assertIn("rejected", run("seen", "Acme"))
        self.assertTrue(self.q("SELECT materials FROM applications")[0][0].startswith("deleted"))

    def test_skip_dedupes_on_url(self):
        run("skip", "--company", "Beta", "--reason", "Onsite only", "--url", "https://www.linkedin.com/jobs/view/1234567/")
        with self.assertRaises(SystemExit):
            run("skip", "--company", "Beta", "--reason", "Again", "--url", "https://ph.linkedin.com/jobs/view/qa-1234567")
        self.assertIn("Beta", run("seen", "https://ph.linkedin.com/jobs/view/qa-1234567"))

    def test_shortlist_flow(self):
        run("sweep-add", "--name", "feed-sweep-x", "--date", "2026-11-07", "--title", "T", "--body", "notes")
        run("shortlist-add", "--sweep", "feed-sweep-x", "--company", "Gamma", "--role", "QA", "--url", "https://a.io/j/1")
        self.assertIn("Gamma", t.VIEW_SHORTLIST.read_text(encoding="utf-8"))
        run("shortlist-set", "--url", "https://a.io/j/1", "--status", "applied", "--app", self.app)
        self.assertNotIn("Gamma", t.VIEW_SHORTLIST.read_text(encoding="utf-8"))

    def test_filter_stacks_conditions(self):
        run("add-app", "--company", "Beta", "--role", "QA Lead", "--url", "https://b.io/1", "--fit", "5/12")
        run("event", self.app, "--body", "Recruiter said fully remote")
        self.assertIn("Beta", run("filter", "--fit-max", 6))
        self.assertNotIn("Acme", run("filter", "--fit-max", 6))
        self.assertIn("Acme", run("filter", "--text", "fully remote"))  # history text counts
        self.assertNotIn("Acme", run("filter", "--exclude", "fully remote"))
        self.assertIn("Beta", run("filter", "--company", "Acme,Beta", "--role", "Lead"))
        self.assertNotIn("Acme", run("filter", "--company", "!Acme"))
        self.assertIn("(no rows)", run("filter", "--status", "applied", "--fit-min", 9))

    def test_filter_shortlist_and_bad_flag(self):
        run("sweep-add", "--name", "s1", "--date", "2026-11-07", "--title", "T", "--body", "n")
        run("shortlist-add", "--sweep", "s1", "--company", "Gamma", "--role", "QA", "--location", "Dubai")
        run("shortlist-add", "--sweep", "s1", "--company", "Delta", "--role", "QA", "--location", "Manila")
        out = run("filter", "shortlist", "--location", "!manila")
        self.assertIn("Gamma", out)
        self.assertNotIn("Delta", out)
        with self.assertRaises(SystemExit):
            run("filter", "skipped", "--fit-min", 5)

    def test_sql_is_read_only_without_flag(self):
        with self.assertRaises(sqlite3.OperationalError):
            run("sql", "DELETE FROM applications")
        self.assertEqual(self.q("SELECT COUNT(*) FROM applications")[0][0], 1)

    def test_invalid_status_is_rejected_by_the_database(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with contextlib.closing(sqlite3.connect(t.DB)) as conn:
                conn.execute("UPDATE applications SET status = 'nope'")

    def test_dump_restores_everything_including_quotes_and_unicode(self):
        run("event", self.app, "--body", "It's ₱120k; line one\nجاذر إن -- not a comment")
        before = self.q("SELECT * FROM events ORDER BY id")
        run("restore", "--force")
        self.assertEqual(self.q("SELECT * FROM events ORDER BY id"), before)
        t.DB.unlink()
        self.assertIn("Acme", run("pipeline"))  # missing DB rebuilds itself

    def ask(self, label, *flags):
        run("ask-add", "--app", self.app, "--label", label, *flags)
        return self.q("SELECT MAX(id) FROM asks")[0][0]

    def test_ask_suggestion_remembers_the_answer_it_was_written_from(self):
        ask = self.ask("Why us?", "--kind", "textarea")
        run("ask-set", ask, "--answer", "my draft")
        run("ask-set", ask, "--suggestion", "A clearer draft. [CHECK: years]")
        self.assertEqual(self.q("SELECT answer, suggestion, suggested_from FROM asks")[0],
                         ("my draft", "A clearer draft. [CHECK: years]", "my draft"))
        run("ask-set", ask, "--suggestion", "")
        self.assertEqual(self.q("SELECT suggestion, suggested_from FROM asks")[0], (None, None))

    def test_ask_moves_and_the_list_is_renumbered(self):
        ids = [self.ask(x) for x in ("One", "Two", "Three")]
        run("ask-set", ids[2], "--position", "1")
        self.assertEqual([r[0] for r in self.q("SELECT label FROM asks ORDER BY position")], ["Three", "One", "Two"])
        run("ask-set", ids[2], "--position", "9")  # past the end: last
        self.assertEqual(self.q("SELECT label, position FROM asks ORDER BY position"), [("One", 1), ("Two", 2), ("Three", 3)])

    def test_ask_list_says_which_asks_are_answered(self):
        done, check, empty = self.ask("Notice"), self.ask("Rate"), self.ask("Start")
        run("ask-set", done, "--answer", "30 days")
        run("ask-set", check, "--answer", "[CHECK: your figure] PHP")
        rows = json.loads(run("ask-list", "--app", self.app, "--format", "json"))
        self.assertEqual([(r["id"], r["answered"]) for r in rows], [(done, 1), (check, 0), (empty, 0)])
        self.assertIn("hint", rows[0])

    def test_old_asks_table_gets_the_suggestion_columns(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE applications(id INTEGER)")
        conn.execute("CREATE TABLE shortlist(id INTEGER)")
        conn.execute("CREATE TABLE asks(id INTEGER PRIMARY KEY, application_id INTEGER, shortlist_id INTEGER, label TEXT)")
        t.add_missing_columns(conn)
        cols = [r[1] for r in conn.execute("PRAGMA table_info(asks)")]
        self.assertIn("suggestion", cols)
        self.assertIn("suggested_from", cols)
        conn.close()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    unittest.main(verbosity=1)
