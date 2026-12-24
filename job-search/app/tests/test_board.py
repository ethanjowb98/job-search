#!/usr/bin/env python3
"""Tests for board.py. Works on a temp DB; never touches jobs.db. Run: python test_board.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import gc
import gzip
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jobboard import server as b
import tracker as t
from test_tracker import run

# A request as `tailscale serve` forwards it from the phone.
PHONE = {"Host": "laptop.tail1234.ts.net", "Tailscale-User-Login": "me@example.com",
         "X-Forwarded-For": "100.64.0.2"}


def phone_config(case, folder, setup=True):
    """Points the servers at a test's own remote.json, so this machine's real one never matters."""
    config = folder / "remote.json"
    if setup:
        config.write_text(json.dumps({"host": PHONE["Host"], "login": PHONE["Tailscale-User-Login"]}),
                          encoding="utf-8-sig")
    patch = mock.patch.object(b.ra, "CONFIG", config)
    patch.start()
    case.addCleanup(patch.stop)


class Board(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        phone_config(self, self.dir, setup=False)  # phone access is off unless a test sets it up
        t.DB = self.dir / "jobs.db"
        t.DUMP = self.dir / "dump.sql"
        t.VIEW_TRACKER = self.dir / "job-tracker.md"
        t.VIEW_SHORTLIST = self.dir / "open-shortlist.md"
        t.VIEW_BENEFITS = self.dir / "benefits.md"
        t.VIEW_CHECKS = self.dir / "company-search-log.md"
        run("add-app", "--company", "Acme", "--role", "SDET", "--url", "https://jobs.lever.co/acme/1",
            "--status", "applied", "--applied-on", "2026-11-01", "--next", "Wait", "--fit", "8/12")
        self.app = self.q("SELECT MAX(id) FROM applications")[0][0]
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        gc.collect()
        shutil.rmtree(self.dir, ignore_errors=True)

    def q(self, sql, *params):
        conn = sqlite3.connect(t.DB)
        try:
            return conn.execute(sql, params).fetchall()
        finally:
            conn.close()

    def req(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json", "X-Board": "1"} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_phone_is_refused_until_set_up(self):
        self.assertEqual(self.req("/api/board", headers=PHONE)[0], 403)
        self.assertIsNone(b.ra.url())

    def test_phone_needs_this_address_and_your_login(self):
        phone_config(self, self.dir)
        self.assertEqual(self.req("/api/board", headers=PHONE)[0], 200)
        self.assertEqual(self.req("/api/board")[0], 200)  # the laptop is unaffected
        nobody = {k: v for k, v in PHONE.items() if k != "Tailscale-User-Login"}  # a public (Funnel) visitor
        for headers in (nobody, {**PHONE, "Tailscale-User-Login": "someone@example.com"},
                        {**PHONE, "Host": "other.tail1234.ts.net"},
                        {"Host": "127.0.0.1", "X-Forwarded-For": "100.64.0.9"},  # forwarded, claiming to be local
                        {**PHONE, "Host": "localhost"}):
            self.assertEqual(self.req("/api/board", headers=headers)[0], 403, headers)

    def test_phone_writes_come_from_its_https_address(self):
        phone_config(self, self.dir)
        for origin in (f"http://{PHONE['Host']}", "https://evil.example"):
            code, _ = self.req(f"/api/app/{self.app}", {"status": "interview"}, {**PHONE, "Origin": origin})
            self.assertEqual(code, 403, origin)
        code, _ = self.req(f"/api/app/{self.app}", {"status": "interview"},
                           {**PHONE, "Origin": f"https://{PHONE['Host']}"})
        self.assertEqual(code, 200)
        self.assertEqual(self.q("SELECT status FROM applications WHERE id=?", self.app)[0][0], "interview")

    def test_text_is_compressed_for_the_phone_only(self):
        phone_config(self, self.dir)

        def fetch(headers):
            request = urllib.request.Request(self.base + "/", headers={"Accept-Encoding": "gzip", **headers})
            with urllib.request.urlopen(request) as r:
                return r.headers.get("Content-Encoding"), r.read()

        encoding, plain = fetch({})
        self.assertIsNone(encoding)
        encoding, small = fetch(PHONE)
        self.assertEqual(encoding, "gzip")
        self.assertEqual(gzip.decompress(small), plain)
        self.assertLess(len(small), len(plain) / 2)

    def test_board_lists_apps(self):
        code, data = self.req("/api/board")
        self.assertEqual(code, 200)
        self.assertEqual([a["company"] for a in data["apps"]], ["Acme"])
        self.assertIn("interview", data["statuses"])

    def test_ui_move_writes_db_and_logs_history(self):
        code, _ = self.req(f"/api/app/{self.app}", {"status": "interview"})
        self.assertEqual(code, 200)
        self.assertEqual(self.q("SELECT status FROM applications WHERE id=?", self.app)[0][0], "interview")
        bodies = [r[0] for r in self.q("SELECT body FROM events WHERE application_id=?", self.app)]
        self.assertIn("Status applied -> interview", bodies)
        self.assertIn("interview", t.DUMP.read_text(encoding="utf-8"))  # export ran

    def test_ui_close_uses_close_command(self):
        self.req(f"/api/app/{self.app}", {"status": "rejected", "note": "email from HR"})
        row = self.q("SELECT status, next_action FROM applications WHERE id=?", self.app)[0]
        self.assertEqual(row, ("rejected", None))
        bodies = [r[0] for r in self.q("SELECT body FROM events WHERE application_id=?", self.app)]
        self.assertIn("Closed as rejected", bodies)
        self.assertIn("email from HR", bodies)

    def test_fields_and_dash_values(self):
        self.req(f"/api/app/{self.app}", {"next": "- prep STAR stories", "due": "2026-11-30",
                                          "note": "recruiter called", "event_type": "contact"})
        row = self.q("SELECT next_action, next_due FROM applications WHERE id=?", self.app)[0]
        self.assertEqual(row, ("- prep STAR stories", "2026-11-30"))
        self.assertEqual(self.q("SELECT type FROM events WHERE body='recruiter called'")[0][0], "contact")

    def test_db_change_bumps_version(self):
        v1 = self.req("/api/version")[1]["version"]
        run("update", self.app, "--status", "screening")  # as the CLI / a skill would
        v2 = self.req("/api/version")[1]["version"]
        self.assertNotEqual(v1, v2)
        apps = self.req("/api/board")[1]["apps"]
        self.assertEqual(apps[0]["status"], "screening")

    def test_rejects_bad_input_and_cross_site(self):
        self.assertEqual(self.req(f"/api/app/{self.app}", {"status": "bogus"})[0], 400)
        self.assertEqual(self.req("/api/app/99999", {"status": "applied"})[0], 400)
        self.assertEqual(self.req(f"/api/app/{self.app}", {"status": "offer"}, {"X-Board": "0"})[0], 403)
        self.assertEqual(self.req("/api/board", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.q("SELECT status FROM applications WHERE id=?", self.app)[0][0], "applied")

    def shortlist(self, status, app=None):
        run("sweep-add", "--name", "sweep-t", "--date", "2026-11-20")
        run("shortlist-add", "--sweep", "sweep-t", "--company", "Beta", "--role", "QA",
            "--url", "https://jobs.lever.co/beta/2", "--status", status, "--note", "APPLY WITH CAVEATS 8/12 (x).")
        row = self.q("SELECT MAX(id) FROM shortlist")[0][0]
        if app:
            run("shortlist-set", "--row", row, "--app", app)
        return row

    def test_posting_asks_on_an_application(self):
        self.assertEqual(self.req(f"/api/app/{self.app}", {"asks": "Put PLAYWRIGHT in the subject"})[0], 200)
        d = self.req(f"/api/app/{self.app}")[1]
        self.assertEqual(d["app"]["posting_asks"], "Put PLAYWRIGHT in the subject")
        self.assertEqual(self.req(f"/api/app/{self.app}", {"asks": ""})[0], 200)  # empty clears it
        self.assertIsNone(self.req(f"/api/app/{self.app}")[1]["app"]["posting_asks"])

    def test_posting_asks_on_a_shortlist_row_carry_to_the_application(self):
        run("sweep-add", "--name", "s1", "--date", "2026-12-03")
        run("shortlist-add", "--sweep", "s1", "--company", "Beta", "--role", "QA", "--url", "https://x.example/beta/1")
        row = self.q("SELECT MAX(id) FROM shortlist")[0][0]
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"asks": "Answer: notice period?"})[0], 200)
        self.assertEqual(self.req(f"/api/shortlist/{row}")[1]["posting_asks"], "Answer: notice period?")
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "applied"})[0], 200)
        self.assertEqual(self.q("SELECT posting_asks FROM applications WHERE company='Beta'")[0][0], "Answer: notice period?")

    def test_old_database_gets_the_posting_asks_column(self):
        conn = sqlite3.connect(":memory:")
        for table in ("applications", "shortlist"):
            conn.execute(f"CREATE TABLE {table}(id INTEGER)")
        t.add_missing_columns(conn)
        for table in ("applications", "shortlist"):
            self.assertIn("posting_asks", [r[1] for r in conn.execute(f"PRAGMA table_info({table})")])
        conn.close()

    def add_ask(self, *flags, target=None):
        run("ask-add", *(target or ("--app", self.app)), *flags)
        return self.q("SELECT MAX(id) FROM asks")[0][0]

    def asks(self):
        return self.req(f"/api/app/{self.app}")[1]["asks"]

    def set_asks(self, text):
        code, data = self.req(f"/api/app/{self.app}", {"asks": text})
        self.assertEqual(code, 200, data)

    def labels(self):
        return [a["label"] for a in self.asks()]

    def test_each_line_of_the_asks_text_gets_a_field(self):
        self.set_asks("Why us?\nNotice period? {single: Now | 30 days}\nCan you work nights? {yesno}\nTools {multi: Jira | Figma}")
        got = [(a["label"], a["kind"], a["options"]) for a in self.asks()]
        self.assertEqual(got, [("Why us?", "textarea", []), ("Notice period?", "radio", ["Now", "30 days"]),
                               ("Can you work nights?", "radio", ["Yes", "No"]), ("Tools", "checkbox", ["Jira", "Figma"])])
        self.assertTrue(self.req(f"/api/app/{self.app}")[1]["asks_text_covered"])

    def test_run_on_asks_are_split_like_audreys_board(self):
        self.assertEqual([x[0] for x in t.split_asks("(1) send a CV (2) state your rate")], ["Send a CV", "State your rate"])
        self.assertEqual([x[0] for x in t.split_asks("Include a portfolio. Answer these (rate; notice period).")],
                         ["Include a portfolio", "Answer these", "Rate", "Notice period"])

    def test_editing_the_text_keeps_answers_and_removed_fields_stay_removed(self):
        self.set_asks("Why us?\nRate?\nNotice?")
        why, rate, notice = self.asks()
        self.req("/api/asks", {"id": why["id"], "answer": "Because."})
        self.req("/api/asks", {"action": "remove", "id": notice["id"]})
        self.set_asks("Rate?\nNotice?\nPortfolio?")  # drops the answered line, adds one
        self.assertEqual(self.labels(), ["Why us?", "Rate?", "Portfolio?"])
        self.set_asks("Portfolio?")  # an unanswered field goes with its line
        self.assertEqual(self.labels(), ["Why us?", "Portfolio?"])

    def test_ask_add_with_the_same_wording_sets_the_type_of_the_line_field(self):
        self.set_asks("Expected salary")
        self.add_ask("--label", "Expected salary?", "--kind", "number")
        self.assertEqual([(a["label"], a["kind"]) for a in self.asks()], [("Expected salary?", "number")])

    def test_line_fields_are_not_doubled_when_a_shortlist_row_becomes_an_application(self):
        run("sweep-add", "--name", "s3", "--date", "2026-12-08")
        run("shortlist-add", "--sweep", "s3", "--company", "Delta", "--role", "QA", "--url", "https://x.example/delta/1")
        row = self.q("SELECT MAX(id) FROM shortlist")[0][0]
        self.req(f"/api/shortlist/{row}", {"asks": "Notice period\nRate"})
        notice = self.req(f"/api/shortlist/{row}")[1]["asks"][0]
        self.req("/api/asks", {"id": notice["id"], "answer": "30 days"})
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "applied"})[0], 200)
        app = self.q("SELECT id FROM applications WHERE company='Delta'")[0][0]
        got = self.req(f"/api/app/{app}")[1]["asks"]
        self.assertEqual([(a["label"], a["answer"]) for a in got], [("Notice period", "30 days"), ("Rate", None)])

    def test_asks_of_every_kind_are_answered_and_checked(self):
        text = self.add_ask("--label", "Why us?", "--kind", "textarea")
        radio = self.add_ask("--label", "Work setup", "--kind", "radio", "--options", "Remote|Hybrid")
        boxes = self.add_ask("--label", "Stacks", "--kind", "checkbox", "--options", "Python|Java|Go")
        menu = self.add_ask("--label", "Notice", "--kind", "dropdown", "--options", "Now|30 days")
        num = self.add_ask("--label", "Rate", "--kind", "number", "--optional")
        link = self.add_ask("--label", "Portfolio", "--kind", "link")
        day = self.add_ask("--label", "Start", "--kind", "date")
        ok = lambda i, v: self.req("/api/asks", {"id": i, "answer": v})[0]
        self.assertEqual([ok(text, "Because."), ok(radio, "Hybrid"), ok(boxes, ["Go", "Python"]), ok(menu, "30 days"),
                          ok(num, "1,500"), ok(link, "https://x.example/me"), ok(day, "2026-12-14")], [200] * 7)
        got = {a["id"]: a for a in self.asks()}
        self.assertEqual(got[boxes]["answer"], ["Python", "Go"])  # stored in the listed order
        self.assertEqual(got[radio]["options"], ["Remote", "Hybrid"])
        self.assertFalse(got[num]["required"])
        self.assertEqual([ok(radio, "Onsite"), ok(boxes, ["Rust"]), ok(menu, "Never"), ok(num, "lots"),
                          ok(link, "javascript:alert(1)"), ok(day, "next week")], [400] * 6)
        self.assertEqual(ok(text, ""), 200)  # empty clears
        self.assertIsNone({a["id"]: a for a in self.asks()}[text]["answer"])

    def test_ask_added_from_the_board_and_removed(self):
        code, _ = self.req("/api/asks", {"action": "add", "app": self.app, "label": "Notice", "kind": "radio",
                                          "options": ["Now", "30 days"]})
        self.assertEqual(code, 200)
        self.assertEqual(self.req("/api/asks", {"action": "add", "app": self.app, "label": "Pick", "kind": "radio",
                                                "options": ["Only one"]})[0], 400)
        ask = self.asks()[0]
        self.assertEqual(self.req("/api/asks", {"action": "remove", "id": ask["id"]})[0], 200)
        self.assertEqual(self.asks(), [])

    def test_asks_pasted_from_the_posting(self):
        code, data = self.req("/api/asks", {"action": "paste", "app": self.app,
                                            "text": "Notice period\nWork setup {single: Remote | Hybrid}"})
        self.assertEqual((code, data["message"]), (200, "Added 2 asks"))
        self.assertEqual([(a["label"], a["kind"], a["options"]) for a in self.asks()],
                         [("Notice period", "textarea", []), ("Work setup", "radio", ["Remote", "Hybrid"])])
        code, data = self.req("/api/asks", {"action": "paste", "app": self.app, "text": "notice period.\nWork setup\nRate"})
        self.assertEqual(data["message"], "Added 1 ask; 2 were already there")
        self.assertEqual(self.req("/api/asks", {"action": "paste", "app": self.app, "text": "  "})[0], 400)

    def test_ask_edited_and_an_answer_that_no_longer_fits_is_cleared_only_when_asked(self):
        radio = self.add_ask("--label", "Setup", "--kind", "radio", "--options", "Remote|Hybrid")
        other = self.add_ask("--label", "Notice")
        self.req("/api/asks", {"id": radio, "answer": "Hybrid"})
        edit = lambda **kw: self.req("/api/asks", {"action": "edit", "id": radio, **kw})
        self.assertEqual(edit(label="Work setup", kind="radio", options=["Remote", "Hybrid", "Onsite"],
                              hint="pick one", required=False)[0], 200)
        got = self.asks()[0]
        self.assertEqual((got["label"], got["options"], got["hint"], got["required"], got["answer"]),
                         ("Work setup", ["Remote", "Hybrid", "Onsite"], "pick one", False, "Hybrid"))  # answer still fits
        self.assertEqual(edit(kind="number")[0], 409)  # "Hybrid" isn't a number
        self.assertEqual(self.asks()[0]["kind"], "radio")
        self.assertEqual(edit(kind="number", clear=True)[0], 200)
        self.assertEqual((self.asks()[0]["kind"], self.asks()[0]["answer"]), ("number", None))
        self.assertEqual(self.req("/api/asks", {"action": "edit", "id": other, "label": "work setup"})[0], 400)  # twin
        self.assertEqual(edit(kind="dropdown", options=["Only"])[0], 400)

    def test_asks_reorder(self):
        ids = [self.add_ask("--label", x) for x in ("One", "Two", "Three")]
        self.assertEqual(self.req("/api/asks", {"action": "move", "id": ids[2], "position": 1})[0], 200)
        self.assertEqual(self.labels(), ["Three", "One", "Two"])

    def test_claudes_suggestion_is_used_or_dismissed_and_shows_when_stale(self):
        ask = self.add_ask("--label", "Why us?", "--kind", "textarea")
        self.req("/api/asks", {"id": ask, "answer": "rough draft"})
        run("ask-set", ask, "--suggestion", "A clear draft.")  # as Claude saves it
        got = self.asks()[0]
        self.assertEqual((got["suggestion"], got["stale"], got["answer"]), ("A clear draft.", False, "rough draft"))
        self.req("/api/asks", {"id": ask, "answer": "rough draft, edited"})
        self.assertTrue(self.asks()[0]["stale"])
        self.assertEqual(self.req("/api/asks", {"action": "suggestion", "id": ask, "use": True})[0], 200)
        got = self.asks()[0]
        self.assertEqual((got["answer"], got["suggestion"]), ("A clear draft.", None))
        self.assertEqual(self.req("/api/asks", {"action": "suggestion", "id": ask, "use": True})[0], 400)  # none left
        run("ask-set", ask, "--suggestion", "Another.")
        self.assertEqual(self.req("/api/asks", {"action": "suggestion", "id": ask, "use": False})[0], 200)
        self.assertEqual((self.asks()[0]["answer"], self.asks()[0]["suggestion"]), ("A clear draft.", None))

    def test_card_shows_required_asks_answered_and_a_check_keeps_one_open(self):
        need = self.add_ask("--label", "Notice")
        self.add_ask("--label", "Portfolio", "--optional")
        card = lambda: next(a for a in self.req("/api/board")[1]["apps"] if a["id"] == self.app)
        self.assertEqual((card()["asks_needed"], card()["asks_done"]), (1, 0))
        v1 = self.req("/api/version")[1]["version"]
        self.req("/api/asks", {"id": need, "answer": "[CHECK: weeks] weeks"})
        self.assertNotEqual(self.req("/api/version")[1]["version"], v1)  # an answer alone changes the board
        self.assertEqual(card()["asks_done"], 0)
        self.assertFalse(self.asks()[0]["done"])
        self.req("/api/asks", {"id": need, "answer": "4 weeks"})
        self.assertEqual(card()["asks_done"], 1)
        self.assertIn("dictation", self.req("/api/board")[1])

    def test_polish_prompt_writes_a_suggestion_never_the_answer(self):
        ask = self.add_ask("--label", "Why us?", "--kind", "textarea", "--hint", "Up to 250 words")
        radio = self.add_ask("--label", "Setup", "--kind", "radio", "--options", "Remote|Hybrid")
        prompt = b.skill_prompt("ask-answer", "a", self.app, str(ask))
        self.assertIn(f"ask-set {ask} --suggestion", prompt)
        self.assertIn(f"ask-list --app {self.app}", prompt)
        self.assertIn("[CHECK:", prompt)
        self.assertIn("250 words", prompt)
        self.assertIn("from scratch", prompt)
        self.assertIsNone(b.skill_prompt("ask-answer", "a", self.app, str(radio)))  # choices need no wording
        self.assertIsNone(b.skill_prompt("ask-answer", "a", self.app, "9999"))
        self.req("/api/asks", {"id": ask, "answer": "draft"})
        self.assertIn("keep my meaning", b.skill_prompt("ask-answer", "a", self.app, str(ask)))
        run("close", self.app, "--status", "rejected")
        self.assertIsNone(b.skill_prompt("ask-answer", "a", self.app, str(ask)))

    def test_write_all_prompt_covers_only_unanswered_asks(self):
        text = self.add_ask("--label", "Why us?", "--kind", "textarea")
        radio = self.add_ask("--label", "Setup", "--kind", "radio", "--options", "Remote|Hybrid")
        done = self.add_ask("--label", "Notice", "--kind", "text")
        self.add_ask("--label", "Intro video", "--kind", "video")
        self.req("/api/asks", {"id": done, "answer": "Immediately"})
        prompt = b.skill_prompt("asks-write", "a", self.app)
        self.assertIn(f"asks {text}, {radio} (not answered yet)", prompt)  # not the answered one, not the video
        self.assertIn("--suggestion", prompt)
        self.assertIn("Write EVERY ask", prompt)
        self.assertIn("JSON list", prompt)
        self.req("/api/asks", {"id": text, "answer": "Because."})
        self.req("/api/asks", {"id": radio, "answer": "Remote"})
        self.assertIsNone(b.skill_prompt("asks-write", "a", self.app))  # nothing left to write

    def test_checkbox_suggestion_is_used_as_a_list(self):
        boxes = self.add_ask("--label", "Stacks", "--kind", "checkbox", "--options", "Python|Java|Go")
        run("ask-set", boxes, "--suggestion", '["Go", "Python"]')
        self.assertEqual(self.req("/api/asks", {"action": "suggestion", "id": boxes, "use": True})[0], 200)
        self.assertEqual({a["id"]: a for a in self.asks()}[boxes]["answer"], ["Python", "Go"])
        run("ask-set", boxes, "--suggestion", '["Rust"]')
        self.assertEqual(self.req("/api/asks", {"action": "suggestion", "id": boxes, "use": True})[0], 400)

    def test_polish_reports_which_ask_it_works_on(self):
        first = self.add_ask("--label", "Why us?", "--kind", "textarea")
        self.add_ask("--label", "Why you?", "--kind", "textarea")
        self.req("/api/asks", {"id": first, "answer": "draft"})
        ok, msg = b.launch("ask-answer", "a", self.app, opener=lambda: mock.Mock(poll=lambda: None), question=str(first))
        self.assertTrue(ok, msg)
        self.assertEqual(self.req("/api/board")[1]["running_asks"], {f"a{self.app}": first})
        b.RUNNING.clear()
        self.assertEqual(self.req("/api/board")[1]["running_asks"], {})

    def test_file_ask_lists_the_tailored_folder(self):
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        folder = home / "resume" / "tailored" / "2026-12-01-acme-sdet"
        folder.mkdir(parents=True)
        for name in ("notes.md", "Resume-Acme.pdf", "Cover-Letter-Acme.pdf", "build.ts"):
            (folder / name).write_text("x", encoding="utf-8")
        run("update", self.app, "--materials", "resume/tailored/2026-12-01-acme-sdet/ (resume, letter)")
        self.add_ask("--label", "Resume", "--kind", "file")
        with mock.patch.object(b.iv, "JOBS", home):
            files = [f["name"] for f in self.asks()[0]["files"]]
        self.assertEqual(files, ["Resume-Acme.pdf", "Cover-Letter-Acme.pdf", "notes.md"])

    def test_video_answer_is_the_chosen_take(self):
        ask = self.add_ask("--label", "Intro video", "--kind", "video")
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        sessions = home / "interview-practice" / "sessions"
        takes = []
        for stem in ("2026-12-01-0900-acme-video", "2026-12-02-0900-acme-video-take2"):
            (sessions / stem).mkdir(parents=True)
            (sessions / stem / "questions.json").write_text(json.dumps({"mode": "video-ask", "ask_id": ask}), encoding="utf-8")
            (sessions / stem / "recording.mp4").write_bytes(b"x")
            takes.append(f"interview-practice/sessions/{stem}/recording.mp4")
        with mock.patch.object(b.iv, "JOBS", home):
            got = self.asks()[0]
            self.assertEqual([k["file"] for k in got["takes"]], takes[::-1])
            self.assertEqual((got["answer"], got["done"]), (takes[1], True))  # the newest take, chosen for you
            self.assertEqual(self.req("/api/asks", {"id": ask, "answer": takes[0]})[0], 200)
            self.assertEqual(self.asks()[0]["answer"], takes[0])  # your pick stays
            (home / takes[0]).unlink()
            got = self.asks()[0]
            self.assertEqual((got["answer"], got["done"]), (takes[0], False))  # deleted: not answered any more

    def test_asks_on_a_shortlist_row_follow_it_to_the_application(self):
        run("sweep-add", "--name", "s2", "--date", "2026-12-05")
        run("shortlist-add", "--sweep", "s2", "--company", "Gamma", "--role", "QA", "--url", "https://x.example/gamma/1")
        row = self.q("SELECT MAX(id) FROM shortlist")[0][0]
        ask = self.add_ask("--label", "Notice period", "--kind", "text", target=("--row", row))
        self.req("/api/asks", {"id": ask, "answer": "30 days"})
        self.assertEqual(self.req(f"/api/shortlist/{row}")[1]["asks"][0]["answer"], "30 days")
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "applied"})[0], 200)
        app = self.q("SELECT id FROM applications WHERE company='Gamma'")[0][0]
        self.assertEqual(self.req(f"/api/app/{app}")[1]["asks"][0]["answer"], "30 days")

    def test_video_ask_records_with_the_script_and_gets_a_review_prompt(self):
        ask = self.add_ask("--label", "60-second intro video", "--kind", "video", "--seconds", "60", "--script", "Hello, I am Sam.")
        home = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, home, True)
        sessions = home / 'interview-practice' / 'sessions'
        sessions.mkdir(parents=True)
        with mock.patch.object(b.pr, 'SESSIONS', sessions), mock.patch.object(b.iv, 'JOBS', home), \
                mock.patch.object(b.pr, 'open_page') as opened:
            code, data = self.req("/api/asks/record", {"id": ask})
            self.assertEqual(code, 200, data)
            folder = sessions / urllib.parse.unquote(data["url"].split("/")[-2])
            self.assertEqual(data["url"], f"{self.base}/practice/{folder.name}/")  # on the board, not a port of its own
            opened.assert_called_once_with(data["url"])
            data = json.loads((folder / "questions.json").read_text(encoding="utf-8"))
            self.assertEqual(data["mode"], "video-ask")
            self.assertEqual(data["questions"][0]["script"], "Hello, I am Sam.")
            self.assertEqual(data["questions"][0]["target_seconds"], 60)
            self.assertEqual(self.asks()[0]["session"], folder.name)
            self.assertFalse(self.asks()[0]["video"]["recorded"])
            self.assertIn("Hello, I am Sam.", b.pr.Session(folder).questions()["questions"][0]["script"])
            self.assertIsNone(b.skill_prompt("video-review", "a", self.app, str(ask)))  # nothing recorded yet
            (folder / "recording.mp4").write_bytes(b"x")
            self.assertTrue(self.asks()[0]["video"]["recorded"])
            self.assertIn("VIDEO", b.skill_prompt("video-review", "a", self.app, str(ask)))
        self.assertIn("script", b.skill_prompt("ask-script", "a", self.app, str(ask)))
        self.assertIsNone(b.skill_prompt("ask-script", "a", self.app, "9999"))
        self.assertEqual(self.req("/api/asks", {"action": "script", "id": ask, "script": "New words"})[0], 200)
        self.assertEqual(self.asks()[0]["script"], "New words")

    def test_old_database_gets_the_asks_table(self):
        conn = sqlite3.connect(":memory:")
        for table in ("applications", "shortlist"):
            conn.execute(f"CREATE TABLE {table}(id INTEGER)")
        t.add_missing_columns(conn)
        self.assertIn("answer", [r[1] for r in conn.execute("PRAGMA table_info(asks)")])
        conn.close()

    def test_ask_prompt_carries_the_question_and_stays_read_only(self):
        prompt = b.skill_prompt("ask", "a", self.app, "Does it need a US permit?")
        self.assertIn("Does it need a US permit?", prompt)
        self.assertIn("answer it", prompt)
        self.assertIsNone(b.skill_prompt("ask", "a", self.app, "   "))
        self.assertIsNone(b.skill_prompt("ask", "g", 0, "hi"))
        ok, msg = b.launch("ask", "a", self.app, opener=lambda: mock.Mock(poll=lambda: None), question="Which shift?")
        self.assertTrue(ok, msg)
        b.RUNNING.clear()

    def test_shortlist_lanes(self):
        row = self.shortlist("vetted")
        sl = self.req("/api/board")[1]["shortlist"]
        self.assertEqual([(s["id"], s["lane"], s["fit_score"], s["verdict"]) for s in sl],
                         [(row, "vetted", 8, "APPLY WITH CAVEATS")])
        self.assertEqual(self.req(f"/api/shortlist/{row}")[1]["company"], "Beta")

    def test_tailored_row_shows_as_application_only(self):
        self.shortlist("tailored", app=self.app)
        self.assertEqual(self.req("/api/board")[1]["shortlist"], [])

    def test_ui_shortlist_move_and_db_sync(self):
        row = self.shortlist("to vet")
        v1 = self.req("/api/version")[1]["version"]
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "vetted"})[0], 200)
        self.assertEqual(self.q("SELECT status FROM shortlist WHERE id=?", row)[0][0], "vetted")
        self.assertNotEqual(v1, self.req("/api/version")[1]["version"])
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "tailored"})[0], 400)  # needs /resume-tailor
        run("shortlist-set", "--row", row, "--status", "skipped")  # as /job-vet would
        self.assertEqual(self.req("/api/board")[1]["shortlist"][0]["lane"], "skipped")

    def test_mark_applied_from_tailored(self):
        run("add-app", "--company", "Gamma", "--role", "QA", "--url", "https://jobs.lever.co/gamma/3",
            "--status", "saved", "--next", "Apply via portal")
        app = self.q("SELECT MAX(id) FROM applications")[0][0]
        row = self.shortlist("tailored", app=app)
        code, _ = self.req(f"/api/app/{app}", {"status": "applied", "applied_on": "2026-11-20",
                                               "next": "Wait for reply", "due": "2026-11-30", "note": "via Workday"})
        self.assertEqual(code, 200)
        self.assertEqual(self.q("SELECT status, applied_on, next_action, next_due FROM applications WHERE id=?", app)[0],
                         ("applied", "2026-11-20", "Wait for reply", "2026-11-30"))
        self.assertEqual(self.q("SELECT status FROM shortlist WHERE id=?", row)[0][0], "applied")
        self.assertEqual(self.q("SELECT type FROM events WHERE application_id=? AND body='via Workday'", app)[0][0], "applied")

    def test_applied_date_defaults_to_today(self):
        run("add-app", "--company", "Delta", "--role", "QA", "--url", "https://jobs.lever.co/delta/4", "--status", "saved")
        app = self.q("SELECT MAX(id) FROM applications")[0][0]
        self.req(f"/api/app/{app}", {"status": "applied"})
        self.assertEqual(self.q("SELECT applied_on FROM applications WHERE id=?", app)[0][0], t.today())

    def test_reject_with_date_and_note(self):
        code, _ = self.req(f"/api/app/{self.app}", {"status": "rejected", "date": "2026-11-19",
                                                    "detail": "email after round 2", "note": "wanted more Java"})
        self.assertEqual(code, 200)
        self.assertEqual(self.q("SELECT status, status_detail, next_action FROM applications WHERE id=?", self.app)[0],
                         ("rejected", "email after round 2", None))
        ev = self.q("SELECT event_date, body FROM events WHERE application_id=? AND event_date='2026-11-19' ORDER BY id", self.app)
        self.assertEqual([e[1] for e in ev], ["Closed as rejected: email after round 2", "wanted more Java"])

    def test_close_out_prompt_only_for_closed_apps(self):
        self.assertIsNone(b.skill_prompt("close-out", "a", self.app))  # still open
        run("update", self.app, "--materials", "resume/tailored/2026-11-01-acme-sdet/")
        self.req(f"/api/app/{self.app}", {"status": "rejected"})
        prompt = b.skill_prompt("close-out", "a", self.app)
        self.assertIn(f"tracker ID [{self.app}]", prompt)
        self.assertIn("resume/tailored/2026-11-01-acme-sdet/", prompt)
        self.assertIn("Closing out an application", prompt)
        self.assertIsNone(b.skill_prompt("close-out", "s", 1))

    def test_draft_reply_needs_a_logged_email(self):
        self.assertIsNone(b.skill_prompt("draft-reply", "a", self.app))
        code, _ = self.req(f"/api/app/{self.app}", {"status": "screening", "event_type": "contact", "date": "2026-11-24",
                                                    "note": "Email received (screening invite): Can you do Thu 10am?"})
        self.assertEqual(code, 200)
        self.assertEqual(self.q("SELECT status FROM applications WHERE id=?", self.app)[0][0], "screening")
        prompt = b.skill_prompt("draft-reply", "a", self.app)
        self.assertIn(f"tracker ID [{self.app}]", prompt)
        self.assertIn("DO NOT SEND", prompt)
        self.assertIsNone(b.skill_prompt("draft-reply", "s", 1))

    def test_skipped_lane(self):
        row = self.shortlist("vetted")
        self.req(f"/api/shortlist/{row}", {"status": "skipped"})
        self.assertEqual([(x["id"], x["lane"]) for x in self.req("/api/board")[1]["shortlist"]], [(row, "skipped")])
        self.req(f"/api/shortlist/{row}", {"status": "to vet"})  # un-skip
        self.assertEqual(self.req("/api/board")[1]["shortlist"][0]["lane"], "to_vet")

    def test_apply_prefill_prompt(self):
        self.assertIsNone(b.skill_prompt("apply-prefill", "a", self.app))  # already applied
        run("add-app", "--company", "Eps", "--role", "QA", "--url", "https://jobs.lever.co/eps/5", "--status", "saved",
            "--materials", "resume/tailored/2026-11-21-eps-qa/ (resume.pdf, notes.md)")
        app = self.q("SELECT MAX(id) FROM applications")[0][0]
        prompt = b.skill_prompt("apply-prefill", "a", app)
        self.assertIn("https://jobs.lever.co/eps/5", prompt)
        self.assertIn("job-search/resume/tailored/2026-11-21-eps-qa/", prompt)
        self.assertIn("DO NOT SUBMIT", prompt)
        self.assertIn("Never enter passwords", prompt)
        self.assertIn(f"ask-list --app {app} --format json", prompt)  # the answers recorded on the board
        self.assertIn("never type a [CHECK] placeholder", prompt)
        self.assertIsNone(b.skill_prompt("apply-prefill", "s", 1))
        self.assertNotIn("generic", prompt.lower())

    def test_apply_prefill_jobstreet_uses_generic_resume(self):
        run("add-app", "--company", "Jsx", "--role", "QA", "--url", "https://ph.jobstreet.com/job/123", "--status", "saved",
            "--materials", "resume/tailored/2026-12-13-jsx-qa/ (resume.pdf, notes.md)")
        app = self.q("SELECT MAX(id) FROM applications")[0][0]
        prompt = b.skill_prompt("apply-prefill", "a", app)
        self.assertIn("job-search/resume/generic/", prompt)
        self.assertIn("not the tailored one", prompt)
        self.assertIn("tailored cover letter", prompt)

    def test_job_search_is_board_wide_only(self):
        self.assertTrue(b.skill_prompt("job-search", "g", 0).startswith("/job-search "))
        self.assertIsNone(b.skill_prompt("job-search", "a", self.app))
        self.assertIsNone(b.skill_prompt("job-vet", "g", 0))

        class FakeProc:
            def poll(self):
                return None
        self.assertTrue(b.launch("job-search", "g", 0, opener=lambda: FakeProc())[0])
        self.assertEqual(self.req("/api/board")[1]["running"], {"g0": "job-search"})
        self.assertFalse(b.launch("job-search", "g", 0, opener=lambda: FakeProc())[0])  # one at a time
        b.RUNNING.clear()

    def test_skill_launch(self):
        class FakeProc:
            done = False
            def poll(self):
                return 0 if self.done else None
        row = self.shortlist("vetted")
        proc = FakeProc()
        ok, prompt = b.launch("resume-tailor", "s", row, opener=lambda: proc)
        self.assertTrue(ok)
        self.assertTrue(prompt.startswith("/resume-tailor https://jobs.lever.co/beta/2 "))
        self.assertIn(f"shortlist row {row}", prompt)
        self.assertEqual(self.req("/api/board")[1]["running"], {f"s{row}": "resume-tailor"})
        self.assertFalse(b.launch("job-vet", "s", row, opener=lambda: FakeProc())[0])  # one window per card
        v1 = self.req("/api/version")[1]["version"]
        proc.done = True  # window closed
        self.assertEqual(self.req("/api/board")[1]["running"], {})
        self.assertNotEqual(v1, self.req("/api/version")[1]["version"])

    def test_skill_launch_rejects_other_commands(self):
        self.assertEqual(self.req("/api/run", {"skill": "upwork-proposal", "kind": "s", "id": 1})[0], 400)
        self.assertEqual(self.req("/api/run", {"skill": "job-vet", "kind": "s", "id": 99999})[0], 400)
        self.assertEqual(self.req("/api/run", {"skill": "job-vet", "kind": "s", "id": 1}, {"X-Board": "0"})[0], 403)
        self.assertEqual(b.running(), {})

    def test_location_country(self):
        """The city stays; the country is added only when the text doesn't already name one."""
        self.assertEqual(b.location_country("Makati, on-site"), "Philippines")
        self.assertEqual(b.location_country("Lapu-Lapu (Cebu)"), "Philippines")
        self.assertEqual(b.location_country("Abu Dhabi, hybrid"), "UAE")
        self.assertIsNone(b.location_country("Limassol, Cyprus"))
        self.assertIsNone(b.location_country("Remote (PH)"))
        self.assertIsNone(b.location_country("Remote"))
        self.assertIsNone(b.location_country(None))
        run("sweep-add", "--name", "sweep-loc", "--date", "2026-11-20")
        run("shortlist-add", "--sweep", "sweep-loc", "--company", "X", "--role", "QA", "--location", "Taguig, hybrid",
            "--url", "https://x.test/1", "--status", "to vet")
        row = self.req("/api/board")[1]["shortlist"][0]
        self.assertEqual((row["location"], row["country"]), ("Taguig, hybrid", "Philippines"))
        self.assertEqual((row["countries"], row["setup"]), (["Philippines"], ["hybrid"]))
        self.assertEqual(b.work_setup("Mandaluyong, hybrid 3 days onsite"), ["hybrid"])
        self.assertEqual(b.work_setup("Metro Manila (Remote), periodic Makati onsite"), ["remote", "on-site"])
        self.assertEqual(b.work_setup("Taguig"), [])
        self.assertEqual(b.location_countries("Remote (PH listing, Metro Manila), Warsaw CET hours"), ["Philippines", "Poland"])

    def test_applied_from_shortlist(self):
        """Applied straight from Vetted: creates the application as applied and links the row to it."""
        row = self.shortlist("vetted")
        code, res = self.req(f"/api/shortlist/{row}", {"status": "applied", "applied_on": "2026-11-21",
                                                      "next": "Follow up", "due": "2026-12-01", "note": "via site"})
        self.assertEqual(code, 200, res)
        app = self.q("SELECT application_id, status FROM shortlist WHERE id=?", row)[0]
        self.assertEqual(app[1], "applied")
        got = self.q("SELECT status, applied_on, fit_score, next_action FROM applications WHERE id=?", app[0])[0]
        self.assertEqual(tuple(got), ("applied", "2026-11-21", 8, "Follow up"))
        board = self.req("/api/board")[1]
        self.assertNotIn(row, [x["id"] for x in board["shortlist"]])
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "applied"})[0], 400)  # only once

    def test_skip_with_reason(self):
        """Skip from a card: reason lands in the row's note and in the skipped table, once."""
        row = self.shortlist("to vet")
        code, _ = self.req(f"/api/shortlist/{row}", {"status": "skipped", "reason": "stack: hands-on Java required"})
        self.assertEqual(code, 200)
        status, note, key = self.q("SELECT status, note, url_key FROM shortlist WHERE id=?", row)[0]
        self.assertEqual(status, "skipped")
        self.assertIn("stack: hands-on Java required", note)
        self.assertEqual(self.q("SELECT reason FROM skipped WHERE url_key=?", key),
                         [("stack: hands-on Java required",)] if key else [])
        self.req(f"/api/shortlist/{row}", {"status": "to vet"})
        self.req(f"/api/shortlist/{row}", {"status": "skipped", "reason": "fit: thin", "date": "2026-11-20", "note": "maybe later"})
        self.assertTrue(self.q("SELECT note FROM shortlist WHERE id=?", row)[0][0]
                        .startswith("SKIP (board 2026-11-20): fit: thin | note: maybe later"))
        self.assertEqual(self.req(f"/api/shortlist/{row}", {"status": "decide"})[0], 400)  # no decide status
        self.req(f"/api/shortlist/{row}", {"status": "to vet"})  # undo, then skip again: no duplicate skip row
        self.req(f"/api/shortlist/{row}", {"status": "skipped", "reason": "comp: below floor"})
        if key:
            self.assertEqual(len(self.q("SELECT 1 FROM skipped WHERE url_key=?", key)), 1)

    def test_card_released_when_its_status_changes(self):
        """A vet window left open must not hide the Tailor button once the card has moved to Vetted."""
        class FakeProc:
            def poll(self):
                return None  # window still open
        row = self.shortlist("to vet")
        self.assertTrue(b.launch("job-vet", "s", row, opener=lambda: FakeProc())[0])
        self.assertEqual(b.running(), {f"s{row}": "job-vet"})
        run("shortlist-set", f"--row={row}", "--status=vetted")  # what /job-vet does on APPLY
        self.assertEqual(b.running(), {})
        self.assertTrue(b.launch("resume-tailor", "s", row, opener=lambda: FakeProc())[0])
        self.assertEqual(b.running(), {f"s{row}": "resume-tailor"})
        b.RUNNING.clear()


class Interview(Board):
    """Prep docs, practice sessions and the reading window, on a temporary job-search folder."""

    def setUp(self):
        super().setUp()
        self.jobs = self.dir / "job-search"
        self.old_jobs, b.iv.JOBS = b.iv.JOBS, self.jobs
        patch = mock.patch.object(b.pr, "recycle",  # not the real Recycle Bin
                                  lambda p: shutil.rmtree(p) if p.is_dir() else p.unlink())
        patch.start()
        self.addCleanup(patch.stop)
        self.write("interview-prep/acme/README.md", "# Acme\n\n[Round 1](01-screen.md)")
        self.write("interview-prep/acme/01-screen.md", "﻿# Acme, round 1\n\n## Questions to ask\n\n- [ ] one")
        self.write("interview-prep/step-playbooks.md", "# Playbooks")

    def tearDown(self):
        b.iv.JOBS = self.old_jobs
        b.RUNNING.clear()
        super().tearDown()

    def write(self, rel, text):
        path = self.jobs / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def session(self, name="2026-11-30-1900-acme", tracker_id="app", summary=None):
        base = f"interview-practice/sessions/{name}/"
        asked = {"company": "Acme", "tracker_id": self.app if tracker_id == "app" else tracker_id}
        self.write(base + "questions.json", json.dumps(asked))
        self.write(base + "recording.mp4", "0123456789")
        if summary is not None:
            self.write(base + "review.md", "# Practice review")
            self.write(base + "summary.json", json.dumps(summary))
        return base

    def panel(self):
        return self.req(f"/api/app/{self.app}")[1]["interview"]

    def doc(self, path):
        return self.req("/api/doc?path=" + urllib.parse.quote(path))

    def raw(self, path, headers=None):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, headers=headers or {})) as r:
                return r.status, r.headers.get("Content-Type"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def test_panel_lists_docs_and_shows_buttons_only_in_interview_stages(self):
        self.assertFalse(self.panel()["stage"])  # applied
        self.assertIsNone(b.skill_prompt("interview-practice", "a", self.app))
        run("update", self.app, "--status", "interview")
        got = self.panel()
        self.assertTrue(got["stage"])
        self.assertEqual([d["title"] for d in got["docs"]], ["Overview", "Acme, round 1"])
        self.assertFalse(got["can_review"])
        prompt = b.skill_prompt("interview-practice", "a", self.app)
        self.assertTrue(prompt.startswith("/interview-practice Acme "))
        self.assertIn(f'"tracker_id": {self.app}', prompt)
        self.assertIn("job-search/interview-prep/acme/01-screen.md", prompt)
        self.assertTrue(b.skill_prompt("interview-prep", "a", self.app).startswith("/interview-prep Acme "))
        self.assertIsNone(b.skill_prompt("interview-review", "a", self.app))  # nothing recorded
        self.assertIsNone(b.skill_prompt("interview-prep", "s", 1))

    def test_company_matching_uses_whole_words(self):
        same = b.iv.same_company
        self.assertTrue(same("tp-icap", "TP ICAP"))
        self.assertTrue(same("iscale", "iScale Solutions"))
        self.assertFalse(same("codev", "Codeveloper Inc"))
        self.assertFalse(same("qa-concepts", "Acme"))

    def test_sessions_scores_and_review_button(self):
        run("update", self.app, "--status", "screening")
        v1 = self.req("/api/version")[1]["version"]
        base = self.session()
        self.session("2026-11-29-1000-acme", summary={"content": 3.4, "voice": "Watch", "camera": "Good"})
        self.session("2026-11-28-1000-acme", tracker_id=self.app + 500)  # another application's
        self.assertNotEqual(v1, self.req("/api/version")[1]["version"])
        got = self.panel()
        self.assertEqual([(s["date"], s["time"], s["needs_review"]) for s in got["sessions"]],
                         [("2026-11-30", "19:00", True), ("2026-11-29", "10:00", False)])
        self.assertTrue(got["can_review"])
        self.assertIn(base.rstrip("/"), b.skill_prompt("interview-review", "a", self.app))
        self.assertEqual(self.req("/api/board")[1]["apps"][0]["practice"], {"score": 3.4, "date": "2026-11-29"})
        self.write(base + "review.md", "# done")
        self.write(base + "summary.json", "not json")  # a bad summary must not break the board
        self.assertFalse(self.panel()["can_review"])
        self.assertEqual(self.req("/api/board")[0], 200)

    def test_card_released_when_the_skill_produces_its_result(self):
        class FakeProc:
            def poll(self):
                return None  # window still open
        run("update", self.app, "--status", "interview")
        key = f"a{self.app}"
        self.assertTrue(b.launch("interview-practice", "a", self.app, opener=lambda: FakeProc())[0])
        self.assertEqual(b.running(), {key: "interview-practice"})
        base = self.session()  # recording saved
        self.assertEqual(b.running(), {})
        self.assertTrue(b.launch("interview-review", "a", self.app, opener=lambda: FakeProc())[0])
        self.assertEqual(b.running(), {key: "interview-review"})
        self.write(base + "review.md", "# done")
        self.assertEqual(b.running(), {})

    def test_documents_render_with_working_links(self):
        self.write("resume/My Resume.pdf", "%PDF")
        self.write("notes/reply.txt", "hello <b>")
        self.write("interview-prep/acme/02-links.md", "\n\n".join([
            "# Links", "## Questions to ask",
            "[playbooks](../step-playbooks.md#standing-rules) [folder](../acme/) [top](#questions-to-ask)",
            "[resume](<../../resume/My Resume.pdf>) [web](https://example.com/a) [gone](../../notes/gone.md)",
            "[reply](../../notes/reply.txt)", "| a | b |\n|---|--:|\n| 1 | 2 |", "- [x] done"]))
        code, data = self.doc("interview-prep/acme/02-links.md")
        self.assertEqual((code, data["title"]), (200, "Links"))
        page = data["html"]
        for expected in ('data-doc="interview-prep/step-playbooks.md" data-anchor="standing-rules"',
                         'data-doc="interview-prep/acme"', 'data-anchor="questions-to-ask"',
                         'id="doc-questions-to-ask"', 'href="/file/resume/My%20Resume.pdf" target="_blank"',
                         'href="https://example.com/a" target="_blank"', 'data-doc="notes/gone.md"',
                         "<table>", 'style="text-align: right;"', "☑ done"):
            self.assertIn(expected, page)
        self.assertEqual(self.doc("interview-prep/acme")[1]["title"], "Acme")  # folder -> README
        self.assertEqual(self.doc("notes/reply.txt")[1]["text"], "hello <b>")
        self.assertEqual(self.doc("notes/gone.md")[0], 404)
        self.assertIn("no longer exists", self.doc("notes/gone.md")[1]["error"])

    def test_reading_status(self):
        run("update", self.app, "--status", "interview")
        self.write("interview-prep/acme/01-screen.md", "# Acme, round 1")
        path, store = "interview-prep/acme/01-screen.md", b.iv.JOBS / "interview-prep/acme/reading.json"
        listed = lambda: {d["path"]: d["reading"] for d in self.panel()["docs"]}[path]
        self.assertEqual((listed(), self.doc(path)[1]["reading"]), ("todo", "todo"))
        v1 = self.req("/api/version")[1]["version"]
        for status in ("reading", "read"):
            self.assertEqual(self.req("/api/reading", {"path": path, "status": status})[0], 200)
            self.assertEqual((listed(), self.doc(path)[1]["reading"]), (status, status))
        self.assertNotEqual(v1, self.req("/api/version")[1]["version"])
        self.assertEqual(self.req("/api/reading", {"path": path, "status": "done"})[0], 400)
        self.assertEqual(self.req("/api/reading", {"path": "../outside.md", "status": "read"})[0], 403)
        self.assertEqual(self.req("/api/reading", {"path": "notes/gone.md", "status": "read"})[0], 404)
        self.assertEqual(self.req("/api/reading", {"path": path, "status": "read"}, {"X-Board": "0"})[0], 403)
        store.write_text("not json", encoding="utf-8")  # shown as to read, and left as it is
        self.assertEqual(listed(), "todo")
        self.assertEqual(self.req("/api/reading", {"path": path, "status": "read"})[0], 500)
        self.assertEqual(store.read_text(encoding="utf-8"), "not json")
        store.unlink()
        self.req("/api/reading", {"path": path, "status": "read"})
        self.req("/api/reading", {"path": path, "status": "todo"})
        self.assertFalse(store.exists())

    def test_tables_and_lists_need_no_blank_line_before_them(self):
        self.write("interview-prep/acme/03-tight.md", "\n".join([
            "**Typical meaning:**", "| Level | Meaning |", "|---|---|", "| P0 | Down |", "",
            "Cases where they differ:", "- high", "- low", "",
            "Steps, in order:", "1. first", "2. second", "",
            "Built in", "2024. Not a list.", "",
            "```", "text", "- code", "| a |", "|---|", "```"]))
        page = self.doc("interview-prep/acme/03-tight.md")[1]["html"]
        for expected in ("<p><strong>Typical meaning:</strong></p>", "<th>Level</th>", "<td>P0</td>",
                         "<li>high</li>", "<li>first</li>", "text\n- code\n| a |\n|---|"):
            self.assertIn(expected, page)
        self.assertEqual((page.count("<table>"), page.count("<ul>"), page.count("<ol>")), (1, 1, 1))

    def test_documents_cannot_run_code(self):
        self.write("interview-prep/acme/03-evil.md", "\n\n".join([
            "# <script>alert(1)</script>", '<img src=x onerror="alert(2)">', "<div onclick=alert(3)>x</div>",
            "[a](javascript:alert(4)) [b](JavaScript:alert(5)) [c](data:text/html,x) [d](vbscript:x)",
            "![tracker](https://evil.example/p.png)", '## head {: onclick="alert(6)" }',
            '```{.x onmouseover=alert(7)}\ncode\n```', '[q](https://e.example/"onmouseover="alert(8))']))
        page = self.doc("interview-prep/acme/03-evil.md")[1]["html"]
        parser = _Tags()
        parser.feed(page)
        self.assertFalse({"script", "div", "iframe"} & set(parser.tags))
        self.assertNotIn("img", parser.tags)  # remote image replaced by its description
        self.assertFalse([k for k in parser.attrs if k.startswith("on")], parser.attrs)
        self.assertFalse([h for h in parser.hrefs if h.lower().startswith(("javascript:", "data:", "vbscript:"))])

    def test_only_allowed_files_inside_job_search(self):
        self.write("db/tracker.db", "secret")
        self.write("db/tracker-dump.sql", "secret")
        (self.dir / "outside.md").write_text("secret", encoding="utf-8")
        outside = str(self.dir / "outside.md")
        for path in ("db/tracker.db", "db/tracker-dump.sql", "../outside.md", "..\\outside.md", outside,
                     "//server/share/x.md", "interview-prep/../../outside.md", ""):
            code, data = self.doc(path)
            self.assertEqual(code, 403, path)
            self.assertNotIn("secret", json.dumps(data))
        for url in ("/file/db/tracker.db", "/file/%2e%2e/outside.md", "/file/..%2Foutside.md",
                    "/file/interview-prep/step-playbooks.md"):
            self.assertEqual(self.raw(url)[0], 403, url)
        self.write("interview-prep/acme/04-out.md", "[x](../../../outside.md) [y](../../db/tracker.db)")
        page = self.doc("interview-prep/acme/04-out.md")[1]["html"]
        self.assertEqual(page.count("data-blocked="), 2)

    def test_panel_attaches_the_tailored_pdfs(self):
        folder = "resume/tailored/2026-11-30-acme-qa/"
        for name in ("Cover-Letter-Acme.pdf", "Resume-Acme.pdf", "notes.md"):
            self.write(folder + name, "%PDF")
        self.write("resume/outside.pdf", "%PDF")
        files = lambda: self.req(f"/api/app/{self.app}")[1]["files"]
        self.assertEqual(files(), [])  # no materials recorded
        run("update", self.app, "--materials", f"{folder} (Resume-Acme.pdf, notes.md); resume/tailored/../; resume/tailored/gone/")
        self.assertEqual([(f["title"], f["path"]) for f in files()],
                         [("Resume", folder + "Resume-Acme.pdf"), ("Cover letter", folder + "Cover-Letter-Acme.pdf")])
        path = files()[0]["path"]
        self.assertEqual(self.doc(path)[1]["file"], "/file/" + path)
        self.assertEqual(self.raw("/file/" + path)[:2], (200, "application/pdf"))
        run("update", self.app, "--materials", "deleted 2026-11-30")
        self.assertEqual(files(), [])

    def act(self, base, action, headers=None):
        return self.req(f"/api/practice/{urllib.parse.quote(base.split('/')[-2], safe='')}/{action}", {}, headers)

    def listed(self):
        return {s["id"]: s for s in self.panel()["sessions"]}

    def test_delete_recording_from_the_card(self):
        run("update", self.app, "--status", "interview")
        base = self.session(summary={"content": 3.0})
        name = base.split("/")[-2]
        self.write(base + "analysis/transcript.md", "words")
        folder = self.jobs / base
        self.assertEqual(self.act(base, "delete", {"X-Board": "no"})[0], 403)
        self.assertEqual(self.act(base, "delete", {"Origin": "https://evil.example"})[0], 403)
        self.assertTrue((folder / "recording.mp4").exists())
        before = self.req("/api/version")[1]["version"]
        code, data = self.act(base, "delete")
        self.assertEqual(code, 200, data)
        self.assertIn("Recycle Bin", data["message"])
        self.assertEqual(sorted(p.name for p in folder.iterdir()), ["questions.json", "review.md", "summary.json"])
        got = self.listed()[name]  # the review and score stay on the card
        self.assertEqual((got["video"], got["needs_review"], got["summary"]["content"]), (None, False, 3.0))
        self.assertFalse(self.panel()["can_review"])
        self.assertNotEqual(before, self.req("/api/version")[1]["version"])
        code, data = self.act(base, "delete")  # again: the review goes too, and so does the row
        self.assertEqual((code, data["message"]), (200, "Practice session deleted. It's in the Recycle Bin."))
        self.assertFalse(folder.exists())
        self.assertEqual(self.listed(), {})
        self.assertEqual(self.act(base, "delete")[0], 404)

    def test_deleting_an_unreviewed_recording_removes_the_session(self):
        run("update", self.app, "--status", "interview")
        keep = self.session("2026-11-29-0900-acme")
        base = self.session()
        self.assertEqual(self.act(base, "delete")[0], 200)
        self.assertFalse((self.jobs / base).exists())
        self.assertEqual(list(self.listed()), [keep.split("/")[-2]])
        with mock.patch.object(b.pr, "recycle", side_effect=OSError("in use")), mock.patch.object(b.pr.time, "sleep"):
            code, data = self.act(keep, "delete")
        self.assertEqual(code, 409)
        self.assertIn("open somewhere", data["error"])
        self.assertTrue((self.jobs / keep / "recording.mp4").exists())

    def test_delete_is_refused_while_in_use(self):
        class FakeProc:
            def poll(self):
                return None
        run("update", self.app, "--status", "interview")
        base = self.session()
        self.assertTrue(b.launch("interview-review", "a", self.app, opener=lambda: FakeProc())[0])
        code, data = self.act(base, "delete")
        self.assertEqual(code, 409)
        self.assertIn("review is running", data["error"])
        b.RUNNING.clear()
        self.write(base + "recording.tmp.mp4", "converting")
        self.assertEqual(self.act(base, "delete")[0], 409)
        self.assertTrue((self.jobs / base / "recording.mp4").exists())

    def test_only_session_folders_can_be_named(self):
        self.session()
        self.write("interview-practice/recording.mp4", "x")
        self.write("interview-practice/questions.json", "{}")
        for name in ("..", ".", "%2e%2e", "..%5C..", "nope", "sessions"):
            for action in ("delete", "retry"):
                self.assertIn(self.req(f"/api/practice/{name}/{action}", {})[0], (404,), (name, action))
        self.assertTrue((self.jobs / "interview-practice/recording.mp4").exists())

    def test_retry_from_the_card(self):
        run("update", self.app, "--status", "interview")
        base = self.session()
        with mock.patch.object(b.pr, "open_page") as opened:
            code, data = self.act(base, "retry")
            self.assertEqual(code, 200, data)
            new = data["url"].split("/")[-2]
            self.assertEqual(data["url"], f"{self.base}/practice/{new}/")
            opened.assert_called_once_with(data["url"])
            self.assertNotEqual(new, base.split("/")[-2])
            take = self.jobs / "interview-practice/sessions" / new
            self.assertEqual((take / "questions.json").read_bytes(), (self.jobs / base / "questions.json").read_bytes())
            self.assertTrue((self.jobs / base / "recording.mp4").exists())
            self.assertEqual(list(self.listed()), [base.split("/")[-2]])  # the empty take isn't a second row
            self.assertEqual(self.act(base, "retry")[1]["url"], data["url"])  # clicked again: the same unrecorded take

    def test_retry_from_the_phone(self):
        run("update", self.app, "--status", "interview")
        base = self.session()
        path = f"/api/practice/{base.split('/')[-2]}/retry"
        phone_config(self, self.dir)
        with mock.patch.object(b.pr, "open_page") as opened:
            code, data = self.req(path, {}, PHONE)
            self.assertEqual((code, data["remote"]), (200, True), data)
            self.assertRegex(data["url"], rf"^https://{PHONE['Host']}/practice/[\w-]+/$")  # the board's own address
            opened.assert_not_called()  # nothing opens on the laptop
            name = data["url"].split("/")[-2]
            self.assertEqual(self.raw(f"/practice/{name}/api/status", PHONE)[0], 200)

    def page(self, name, what="", body=None, headers=None, method=None):
        h = {"X-Practice": "1", "X-Board": "1"} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(f"{self.base}/practice/{name}/{what}", data=body, headers=h, method=method)
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, res.headers.get("Content-Type"), res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def test_practice_page_is_served_by_the_board(self):
        name = "2026-12-01-0900-acme"
        self.write(f"interview-practice/sessions/{name}/questions.json", json.dumps(
            {"company": "Acme", "questions": [{"id": 1, "text": "Tell us about you.", "expects": "secret"}]}))
        code, ctype, page = self.page(name)
        self.assertEqual((code, ctype), (200, "text/html; charset=utf-8"))
        self.assertIn(b'src="prompter.js"', page)  # relative: works under /practice/<session>/
        self.assertNotIn(b'"/api/', page)
        self.assertEqual(self.page(name, "prompter.js")[:2], (200, "text/javascript; charset=utf-8"))
        r = urllib.request.Request(f"{self.base}/practice/{name}")
        r.get_method = lambda: "GET"
        opener = urllib.request.build_opener(type("NoRedirect", (urllib.request.HTTPRedirectHandler,),
                                                  {"redirect_request": lambda *a: None}))
        with self.assertRaises(urllib.error.HTTPError) as cm:
            opener.open(r)
        self.assertEqual((cm.exception.code, cm.exception.headers["Location"]), (301, f"/practice/{name}/"))
        asked = json.loads(self.page(name, "api/questions")[2])
        self.assertEqual(asked["questions"][0]["text"], "Tell us about you.")
        self.assertNotIn("secret", json.dumps(asked))  # scoring notes stay on disk
        self.assertEqual(json.loads(self.page(name, "api/status")[2])["state"], "ready")
        self.assertIn("bf_emma", self.page(name, "api/voices")[2].decode())

        self.assertEqual(self.page(name, "api/chunk?seq=0", b"AAA", {"X-Board": "no"})[0], 403)
        self.assertEqual(self.page(name, "api/chunk?seq=0", b"AAA", {"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.page(name, "api/chunk?seq=0", b"AAA")[0], 200)
        self.assertEqual(self.page(name, "api/chunk?seq=1", b"BBB")[0], 200)
        self.assertEqual(self.page(name, "api/chunk?seq=1", b"BBB")[0], 200)  # a resent chunk is accepted once
        self.assertEqual(self.page(name, "api/chunk?seq=5", b"CCC")[0], 409)
        folder = self.jobs / "interview-practice/sessions" / name
        self.assertEqual((folder / "recording.webm").read_bytes(), b"AAABBB")
        events = json.dumps({"events": [{"type": "session_end", "t": 1}]}).encode()
        self.assertEqual(self.page(name, "api/events", events, {"Content-Type": "application/json"})[0], 200)
        self.assertTrue((folder / "events.json").is_file())
        with mock.patch.object(b.pr.Session, "convert", lambda s: setattr(s, "state", "done")):
            self.assertEqual(self.page(name, "api/finish", b"")[0], 200)
        self.assertEqual(json.loads(self.page(name, "api/status")[2])["state"], "done")

        self.assertEqual(self.page(name, f"api/retry?session=other", b"")[0], 409)  # a tab showing another session
        code, _, out = self.page(name, f"api/retry?session={name}&stopped=1", b"")
        self.assertEqual(code, 200, out)
        new = json.loads(out)
        self.assertEqual(new["next"], f"../{new['message']}/")  # the page goes to the new take's address
        self.assertEqual(json.loads(self.page(new["message"], "api/status")[2])["state"], "ready")
        self.assertEqual(self.page(name, f"api/delete?session={name}&stopped=1", b"")[0], 200)
        self.assertFalse((folder / "recording.webm").exists())
        self.assertTrue((folder / "questions.json").exists())

    def test_practice_page_needs_a_real_session(self):
        self.write("interview-practice/questions.json", "{}")
        for name in ("..", "%2e%2e", "nope", "sessions"):
            self.assertEqual(self.page(name)[0], 404, name)
            self.assertEqual(self.page(name, "api/chunk?seq=0", b"x")[0], 404, name)
        self.assertEqual(self.page("x", "api/../../file/x")[0], 404)

    def test_practice_speech_uses_the_boards_voice(self):
        name = "2026-12-01-0900-acme"
        self.write(f"interview-practice/sessions/{name}/questions.json",
                   json.dumps({"questions": [{"id": 1, "text": "Why us?"}]}))
        said = []

        def synth(text, voice, out):
            said.append((text, voice))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(b"RIFF")
        with mock.patch.object(b.SPEECH.voice, "synth", synth):
            self.assertEqual(self.page(name, "api/speech?voice=bf_emma&q=1&part=0")[:2], (200, "audio/wav"))
            self.assertEqual(self.page(name, "api/speech?voice=xx&q=1")[0], 400)
            self.assertEqual(self.page(name, "api/speech?voice=bf_emma&q=9")[0], 404)
        self.assertEqual(said, [("Why us?", "bf_emma")])

    def test_unrecorded_questions_are_offered(self):
        run("update", self.app, "--status", "interview")
        self.assertIsNone(self.panel()["unrecorded"])
        before = self.req("/api/version")[1]["version"]
        name = "2026-11-28-0900-acme"
        self.write(f"interview-practice/sessions/{name}/questions.json",
                   json.dumps({"company": "Acme", "tracker_id": self.app}))
        self.write("interview-practice/sessions/2026-11-29-0900-other/questions.json",
                   json.dumps({"company": "Other", "tracker_id": self.app + 1}))
        self.assertEqual(self.panel()["unrecorded"], name)
        self.assertNotEqual(self.req("/api/version")[1]["version"], before)
        self.write(f"interview-practice/sessions/{name}/recording.mp4", "x")
        self.assertIsNone(self.panel()["unrecorded"])

    def test_sessions_without_a_recording_or_review_are_not_listed(self):
        run("update", self.app, "--status", "interview")
        name = "2026-11-28-0900-acme"
        self.write(f"interview-practice/sessions/{name}/questions.json",
                   json.dumps({"company": "Acme", "tracker_id": self.app}))
        self.assertEqual(self.listed(), {})
        self.assertEqual(b.iv.artifacts("interview-practice", b.application(self.app)), ())
        webm = self.write(f"interview-practice/sessions/{name}/recording.webm", "partial")
        self.assertEqual(self.listed(), {})  # being recorded right now
        then = webm.stat().st_mtime - 3600
        os.utime(webm, (then, then))
        self.assertTrue(self.listed()[name]["interrupted"])

    def test_recording_plays_with_ranges(self):
        base = self.session()
        code, ctype, body = self.raw("/file/" + base + "recording.mp4", {"Range": "bytes=2-5"})
        self.assertEqual((code, ctype, body), (206, "video/mp4", b"2345"))
        self.assertEqual(self.raw("/file/" + base + "recording.mp4")[2], b"0123456789")
        self.assertEqual(self.raw("/file/" + base + "missing.mp4")[0], 404)
        self.assertEqual(self.raw("/file/" + base + "recording.mp4", {"Host": "evil.example"})[0], 403)


class Port(unittest.TestCase):
    def test_board_port_cannot_be_shared(self):
        srv = b.Server(("127.0.0.1", 0), b.Handler)
        port = srv.server_address[1]
        try:
            with self.assertRaises(OSError):
                b.Server(("127.0.0.1", port), b.Handler)
            with self.assertRaises(OSError):  # e.g. `python -m http.server`, which asks to reuse the address
                ThreadingHTTPServer(("127.0.0.1", port), b.Handler)
        finally:
            srv.server_close()
        other = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        try:
            with self.assertRaises(OSError):  # and the board refuses a port someone else holds
                b.Server(("127.0.0.1", other.server_address[1]), b.Handler)
        finally:
            other.server_close()

    def test_board_can_restart_on_its_port(self):
        srv = b.Server(("127.0.0.1", 0), b.Handler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        urllib.request.urlopen(f"http://127.0.0.1:{port}/").read()
        srv.shutdown()
        srv.server_close()
        b.Server(("127.0.0.1", port), b.Handler).server_close()


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags, self.attrs, self.hrefs = [], [], []

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs += [k for k, _ in attrs]
        self.hrefs += [v for k, v in attrs if k in ("href", "src") and v]


def load_tests(loader, tests, pattern):
    """Interview reuses Board's setup; don't run Board's own tests a second time under it."""
    suite = unittest.TestSuite()
    suite.addTests(loader.loadTestsFromTestCase(Board))
    own = [n for n in loader.getTestCaseNames(Interview) if n not in loader.getTestCaseNames(Board)]
    suite.addTests(Interview(n) for n in own)
    suite.addTests(loader.loadTestsFromTestCase(Port))
    return suite


if __name__ == "__main__":
    unittest.main()
