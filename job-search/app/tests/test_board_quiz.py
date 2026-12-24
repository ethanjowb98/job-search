"""python job-search/app/tests/test_board_quiz.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jobboard import server as b
from jobboard.features import quiz as q

CHOICE = {"id": "a", "topic": "T", "type": "choice", "q": "Pick", "options": ["yes", "no"], "answer": 0,
          "why": "because", "source": "notes.md#first-part"}
TYPED = {"id": "b", "topic": "T", "type": "text", "q": "Type", "accept": ["8"], "why": "because", "source": "notes.md"}
SAY = {"id": "c", "topic": "U", "type": "say", "q": "Say", "points": ["one"], "model": "words",
       "source": "../other/more.md#deep"}


class Quiz(unittest.TestCase):
    def setUp(self):
        self.jobs = Path(tempfile.mkdtemp()).resolve()
        self.old_jobs, q.iv.JOBS = q.iv.JOBS, self.jobs
        self.folder = self.jobs / "interview-prep" / "acme"
        self.folder.mkdir(parents=True)
        (self.folder / "notes.md").write_text("# Notes\n\n## First part\n\ntext\n", encoding="utf-8")
        other = self.jobs / "interview-prep" / "other"
        other.mkdir()
        (other / "more.md").write_text("# More\n\n## Deep\n\ntext\n", encoding="utf-8")
        self.write([CHOICE, TYPED, SAY])

    def tearDown(self):
        q.iv.JOBS = self.old_jobs
        shutil.rmtree(self.jobs, ignore_errors=True)

    def write(self, questions):
        (self.folder / "quiz.json").write_text(json.dumps({"title": "Acme", "questions": questions}), encoding="utf-8")

    def test_good_quiz(self):
        title, questions, problems = q.load(self.folder)
        self.assertEqual((title, len(questions), problems), ("Acme", 3, []))
        sources = [x["source"] for x in q.page_data(self.folder)["questions"]]
        self.assertEqual(sources[0], {"path": "interview-prep/acme/notes.md", "anchor": "first-part"})
        self.assertEqual(sources[2], {"path": "interview-prep/other/more.md", "anchor": "deep"})

    def test_broken_questions_are_left_out(self):
        bad = [CHOICE, dict(CHOICE), {**CHOICE, "id": "d", "answer": 2}, {**TYPED, "id": "e", "accept": []},
               {**SAY, "id": "f", "points": []}, {**TYPED, "id": "g", "type": "essay"},
               {**TYPED, "id": "h", "source": "gone.md"}, {**TYPED, "id": "i", "source": "../../../secret.md"}, "text"]
        if q.iv.markdown:
            bad.append({**TYPED, "id": "j", "source": "notes.md#no-such-heading"})
        self.write(bad)
        _, questions, problems = q.load(self.folder)
        self.assertEqual([x["id"] for x in questions], ["a"])
        self.assertEqual(len(problems), len(bad) - 1)

    def test_unreadable_file(self):
        (self.folder / "quiz.json").write_text("{", encoding="utf-8")
        _, questions, problems = q.load(self.folder)
        self.assertEqual(questions, [])
        self.assertEqual(len(problems), 1)

    def test_folder_names(self):
        self.assertEqual(q.folder_for("acme"), self.folder)
        for name in ("", "..", "../acme", "acme/..", "other", "nobody", ".hidden"):
            self.assertIsNone(q.folder_for(name), name)

    def test_progress(self):
        self.assertEqual(q.summary(self.folder), {"folder": "acme", "total": 3, "known": 0, "missed": 0,
                                                  "new": 3, "problems": 0, "requests": 0})
        kept = q.record(self.folder, [{"id": "a", "ok": False}, {"id": "b", "ok": True}, {"id": "zz", "ok": True},
                                      {"id": "c", "ok": "yes"}, None])
        self.assertEqual(kept, 2)
        q.record(self.folder, [{"id": "a", "ok": True}])
        saved = q.progress(self.folder)
        self.assertEqual((saved["a"]["right"], saved["a"]["wrong"], saved["a"]["last"]), (1, 1, "right"))
        self.assertEqual((q.summary(self.folder)["known"], q.summary(self.folder)["new"]), (2, 1))
        with self.assertRaises(ValueError):
            q.record(self.folder, "a")
        self.assertIsNone(q.summary(self.jobs / "interview-prep" / "other"))
        self.assertIsNone(q.summary(None))

    def test_requests_for_more_questions(self):
        store = self.folder / "quiz-requests.json"
        q.ask(self.folder, {"action": "add", "topic": "T", "note": " harder ones ", "question": "a"})
        first, second = q.ask(self.folder, {"action": "add", "topic": "", "note": "something new"})
        self.assertEqual((first["topic"], first["note"], first["question"]), ("T", "harder ones", "a"))
        self.assertEqual((q.summary(self.folder)["requests"], len(q.page_data(self.folder)["requests"])), (2, 2))
        for bad in (None, {"action": "edit"}, {"action": "add"}, {"action": "add", "topic": 1},
                    {"action": "add", "note": "x" * 1001}):
            with self.assertRaises(ValueError):
                q.ask(self.folder, bad)
        self.assertEqual(q.ask(self.folder, {"action": "delete", "id": first["id"]}), [second])
        self.assertEqual(q.main(["x", "acme", "done", second["id"]]), 0)
        self.assertFalse(store.exists())
        store.write_text("{", encoding="utf-8")  # reported, never overwritten
        with self.assertRaises(ValueError):
            q.ask(self.folder, {"action": "add", "topic": "T"})
        self.assertEqual((q.summary(self.folder)["requests"], q.main(["x", "acme"])), (0, 1))
        self.assertEqual(store.read_text(encoding="utf-8"), "{")

    def test_over_http(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        base = f"http://127.0.0.1:{server.server_address[1]}"

        def call(path, body=None, **headers):
            request = urllib.request.Request(base + path, data=body, headers=headers)
            try:
                with urllib.request.urlopen(request, timeout=10) as r:
                    return r.status, r.read(), r.headers
            except urllib.error.HTTPError as e:
                with e:
                    return e.code, e.read(), e.headers

        try:
            status, page, headers = call("/quiz/acme")
            self.assertEqual(status, 200)
            self.assertIn(b"Study Quiz", page)
            self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
            for shown in (page, call("/")[1]):  # both pages get the same reading window and what runs it
                self.assertEqual(shown.count(b'<dialog id="reader"'), 1)
                for asset in (b"/reader.css", b"/comments.js", b"/speech.js", b"/focus.js", b"/reader.js"):
                    self.assertIn(asset, shown)
                    self.assertEqual(call(asset.decode())[0], 200)
            data = json.loads(call("/api/quiz/acme")[1])
            self.assertEqual(len(data["questions"]), 3)
            self.assertEqual(call("/quiz/other")[0], 404)
            self.assertEqual(call("/api/quiz/..%2Facme")[0], 404)
            answer = json.dumps({"results": [{"id": "a", "ok": True}]}).encode()
            self.assertEqual(call("/api/quiz/acme", answer)[0], 403)  # no X-Board header
            self.assertEqual(call("/api/quiz/acme", answer, **{"X-Board": "1", "Origin": "http://evil.example"})[0], 403)
            self.assertEqual(call("/api/quiz/acme", b"[]", **{"X-Board": "1"})[0], 400)
            self.assertEqual(call("/api/quiz/acme", answer, **{"X-Board": "1"})[0], 200)
            self.assertEqual(q.progress(self.folder)["a"]["last"], "right")
            wanted = json.dumps({"action": "add", "topic": "T"}).encode()
            self.assertEqual(call("/api/quiz/acme/requests", wanted)[0], 403)
            self.assertEqual(call("/api/quiz/other/requests", wanted, **{"X-Board": "1"})[0], 404)
            self.assertEqual(call("/api/quiz/acme/requests", b"[]", **{"X-Board": "1"})[0], 400)
            self.assertEqual(call("/api/quiz/acme/requests", wanted, **{"X-Board": "1"})[0], 200)
            self.assertEqual([r["topic"] for r in json.loads(call("/api/quiz/acme")[1])["requests"]], ["T"])
        finally:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    unittest.main()
