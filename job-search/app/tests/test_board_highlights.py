#!/usr/bin/env python3
"""Tests for features/highlights.py. Works on a temp job-search folder. Run: python test_board_highlights.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import unittest
import urllib.parse

import test_board_comments as base

DOC = base.DOC


class Highlights(unittest.TestCase):
    setUp, tearDown = base.Comments.setUp, base.Comments.tearDown
    write, req = base.Comments.write, base.Comments.req

    def get(self, doc=DOC):
        return self.req("/api/highlights?path=" + urllib.parse.quote(doc))

    def post(self, action, doc=DOC, headers=None, **more):
        return self.req("/api/highlights", {"path": doc, "action": action, **more}, headers)

    def add(self, **more):
        return self.post("add", **{"quote": "why you left", "color": "yellow", **more})

    def test_add_replace_and_delete_leave_the_document_alone(self):
        store, before = self.doc.parent / "highlights.json", self.doc.read_bytes()
        self.assertEqual(self.get(), (200, {"highlights": []}))
        code, data = self.add(prefix="Say ", suffix=".", start=12)
        self.assertEqual(code, 200)
        first = data["highlights"][0]
        self.assertEqual((first["quote"], first["color"], first["start"]), ("why you left", "yellow", 12))
        self.assertEqual(self.get()[1]["highlights"], [first])
        self.assertEqual(self.get("interview-prep/acme/02-other.md")[1]["highlights"], [])
        code, data = self.add(quote="Say why you left", color="green", replace=[first["id"]])
        self.assertEqual([h["color"] for h in data["highlights"]], ["green"])
        self.assertEqual(self.post("delete", ids=[data["highlights"][0]["id"]]), (200, {"highlights": []}))
        self.assertFalse(store.exists())  # no empty file left behind
        self.assertEqual(self.doc.read_bytes(), before)

    def test_one_documents_change_leaves_the_others_highlights(self):
        other = "interview-prep/acme/02-other.md"
        kept = self.add(doc=other, quote="Other")[1]["highlights"][0]
        self.assertEqual(self.post("delete", ids=[kept["id"]])[0], 200)  # asked through the wrong document
        self.assertEqual(self.get(other)[1]["highlights"], [kept])

    def test_bad_requests_change_nothing(self):
        for bad in ({"color": "red"}, {"quote": "  "}, {"quote": "x" * 5001}, {"replace": "abc"}, {"prefix": 3}):
            self.assertEqual(self.add(**bad)[0], 400, bad)
        self.assertEqual(self.post("paint")[0], 400)
        self.assertEqual(self.add(doc="../outside.md")[0], 403)
        self.assertEqual(self.add(headers={"X-Board": "0"})[0], 403)
        self.assertEqual(self.get()[1]["highlights"], [])

    def test_a_damaged_file_is_reported_not_overwritten(self):
        store = self.doc.parent / "highlights.json"
        store.write_text("{oops", encoding="utf-8")
        self.assertEqual(self.get()[0], 500)
        self.assertEqual(self.add()[0], 500)
        self.assertEqual(store.read_text(encoding="utf-8"), "{oops")


if __name__ == "__main__":
    unittest.main()
