#!/usr/bin/env python3
"""Tests for features/comments.py. Works on a temp job-search folder. Run: python test_board_comments.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jobboard import server as b

DOC = "interview-prep/acme/01-screen.md"


class Comments(unittest.TestCase):
    def setUp(self):
        self.jobs = Path(tempfile.mkdtemp()) / "job-search"
        self.old_jobs, b.iv.JOBS = b.iv.JOBS, self.jobs
        self.doc = self.write(DOC, "# Round 1\n\nSay **why** you left.")
        self.write("interview-prep/acme/02-other.md", "# Other")
        self.store = self.doc.parent / "comments.json"
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        b.iv.JOBS = self.old_jobs
        shutil.rmtree(self.jobs.parent, ignore_errors=True)

    def write(self, rel, text):
        path = self.jobs / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def req(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json", "X-Board": "1"} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def get(self, doc=DOC):
        return self.req("/api/comments?path=" + urllib.parse.quote(doc))

    def post(self, action, doc=DOC, headers=None, **more):
        return self.req("/api/comments", {"path": doc, "action": action, **more}, headers)

    def add(self, **more):
        return self.post("add", **{"quote": "why you left", "note": "Shorter? ₱", "heading": "Round 1", **more})

    def test_add_edit_delete_leaves_the_document_alone(self):
        before = self.doc.read_bytes()
        self.assertEqual(self.get(), (200, {"comments": []}))
        code, data = self.add(prefix="Say ", suffix=".", start=12)
        self.assertEqual(code, 200)
        saved = data["comments"][0]
        self.assertEqual((saved["quote"], saved["note"], saved["start"]), ("why you left", "Shorter? ₱", 12))
        self.assertEqual(self.get()[1]["comments"], [saved])
        self.assertEqual(saved["thread"], [])
        self.assertEqual(self.get("interview-prep/acme/02-other.md")[1]["comments"], [])
        code, data = self.post("edit", id=saved["id"], note="  Cut it  ")
        self.assertEqual((code, data["comments"][0]["note"]), (200, "Cut it"))
        self.assertIn("edited", data["comments"][0])
        self.assertEqual(self.post("delete", id=saved["id"]), (200, {"comments": []}))
        self.assertFalse(self.store.exists())  # no empty file left behind
        self.assertEqual(self.doc.read_bytes(), before)

    def test_documents_in_one_folder_share_a_file_without_mixing(self):
        first = self.add()[1]["comments"][0]
        self.post("add", doc="interview-prep/acme/02-other.md", quote="Other", note="mine")
        self.assertEqual(len(json.loads(self.store.read_text(encoding="utf-8"))["comments"]), 2)
        self.assertEqual(len(self.get()[1]["comments"]), 1)
        # a comment can't be changed through another document
        self.assertEqual(self.post("delete", doc="interview-prep/acme/02-other.md", id=first["id"])[0], 404)

    def test_bad_requests_are_refused(self):
        for wrong in ({"note": "  "}, {"quote": ""}, {"note": "x" * 5001}, {"quote": "x" * 2001}, {"note": 5}):
            self.assertEqual(self.add(**wrong)[0], 400, wrong)
        self.assertEqual(self.post("shred")[0], 400)
        self.assertEqual(self.post("edit", id="nope", note="x")[0], 404)
        self.assertEqual(self.req("/api/comments", ["not", "an", "object"])[0], 400)
        self.assertEqual(self.add(headers={"X-Board": "no"})[0], 403)
        self.assertEqual(self.add(headers={"Origin": "https://evil.example"})[0], 403)
        self.assertFalse(self.store.exists())

    def test_only_markdown_inside_job_search(self):
        self.write("notes/reply.txt", "hi")
        (self.jobs.parent / "outside.md").write_text("secret", encoding="utf-8")
        for doc, code in (("../outside.md", 403), ("notes/reply.txt", 403), ("db/tracker.db", 403),
                          ("notes/gone.md", 404), ("", 403)):
            self.assertEqual(self.get(doc)[0], code, doc)
            self.assertEqual(self.post("add", doc=doc, quote="q", note="n")[0], code, doc)
        self.assertFalse((self.jobs.parent / "comments.json").exists())

    def test_a_damaged_file_is_reported_not_overwritten(self):
        for damaged in ("{oops", '{"comments": 3}', "[]"):
            self.store.write_text(damaged, encoding="utf-8")
            self.assertEqual(self.get()[0], 500, damaged)
            self.assertEqual(self.add()[0], 500, damaged)
            self.assertEqual(self.store.read_text(encoding="utf-8"), damaged)

    def test_claude_lists_and_answers(self):
        self.assertEqual(b.bc.listing(), "No comments.")
        saved = self.add()[1]["comments"][0]
        self.assertEqual(b.bc.reply(saved["id"], "Two sentences."), DOC)
        text = b.bc.listing("ACME")
        for expected in (f"job-search/{DOC}", f"[{saved['id']}]", 'under "Round 1"', "on: why you left",
                         "comment: Shorter?", "reply: Two sentences."):
            self.assertIn(expected, text)
        self.assertEqual(b.bc.listing("globex"), "No comments.")
        self.assertEqual(self.get()[1]["comments"][0]["thread"][0]["text"], "Two sentences.")
        with self.assertRaises(b.bc.Problem):
            b.bc.reply("nope", "x")

    def test_a_reply_can_come_from_a_file(self):
        saved = self.add()[1]["comments"][0]
        answer = self.jobs.parent / "answer.txt"
        lines = ["Line one", "", "Line ₱ two"]
        answer.write_text("\n".join(lines) + "\n", encoding="utf-8-sig")  # with the BOM Windows tools add
        with mock.patch("builtins.print"):
            self.assertEqual(b.bc.main(["x", "reply", saved["id"], f"@{answer}"]), 0)
            self.assertEqual(b.bc.main(["x", "reply", saved["id"], "@missing.txt"]), 1)
        self.assertEqual(self.get()[1]["comments"][0]["thread"][0]["text"], "\n".join(lines))

    def test_the_page_loads_the_script(self):
        with urllib.request.urlopen(self.base + "/comments.js") as r:
            self.assertIn(b"window.Comments", r.read())


if __name__ == "__main__":
    unittest.main()
