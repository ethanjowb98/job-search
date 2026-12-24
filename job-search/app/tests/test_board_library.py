#!/usr/bin/env python3
"""Tests for the job board's Library of study packs. Works on a temp job-search folder.
Run: python test_board_library.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import types
import unittest
import urllib.request
from unittest import mock

from jobboard import server as b
import study_pdf
import test_board_comments as base

PACK = "interview-prep/qa-concepts"
QUIZ = ('{"title": "QA", "questions": [{"id": "a", "topic": "T", "type": "choice", "q": "?", '
        '"options": ["x", "y"], "answer": 0, "why": "w", "source": "README.md"}]}')


class Library(unittest.TestCase):
    setUp, tearDown = base.Comments.setUp, base.Comments.tearDown
    write, req = base.Comments.write, base.Comments.req

    def test_lists_only_the_packs_that_have_documents(self):
        self.assertEqual(self.req("/api/library"), (200, {"packs": []}))
        self.write(PACK + "/01-metrics.md", "# Metrics")
        self.write(PACK + "/README.md", "# QA concepts: study pack")
        code, data = self.req("/api/library")
        self.assertEqual(code, 200)
        pack, = data["packs"]  # the company folder isn't a pack, and the other packs are empty
        self.assertEqual((pack["key"], pack["folder"], pack["name"], pack["quiz"]),
                         ("l2", "qa-concepts", "QA concepts", None))
        self.assertEqual([(d["title"], d["reading"]) for d in pack["docs"]], [("Overview", "todo"), ("Metrics", "todo")])
        self.write(PACK + "/quiz.json", QUIZ)
        self.assertEqual(self.req("/api/library")[1]["packs"][0]["quiz"]["total"], 1)

    def test_only_the_quiz_skill_runs_on_a_pack_and_the_pack_is_freed_when_it_is_saved(self):
        self.assertIsNone(b.skill_prompt("interview-quiz", "l", 2))  # no documents yet
        self.write(PACK + "/README.md", "# QA concepts")
        prompt = b.skill_prompt("interview-quiz", "l", 2)
        self.assertTrue(prompt.startswith("/interview-quiz qa-concepts  ("), prompt)
        self.assertEqual(b.session_title("interview-quiz", "l", 2), "QA concepts · Quiz")
        for skill, number in (("interview-prep", 2), ("job-vet", 2), ("job-search", 2), ("interview-quiz", 0),
                              ("interview-quiz", 99)):
            self.assertIsNone(b.skill_prompt(skill, "l", number), (skill, number))
        window = types.SimpleNamespace(poll=lambda: None)
        self.addCleanup(b.RUNNING.pop, "l2", None)
        self.assertTrue(b.launch("interview-quiz", "l", 2, opener=lambda: window)[0])
        self.assertEqual(b.running().get("l2"), "interview-quiz")
        self.write(PACK + "/quiz.json", QUIZ)
        self.assertNotIn("l2", b.running())

    def test_the_documents_and_the_quiz_download_as_pdfs(self):
        self.assertEqual(self.req("/pdf/qa-concepts")[0], 404)
        self.write(PACK + "/00-ste-writing-rules.md", "# Rules")
        self.write(PACK + "/01-quality-vs-delivery-answers.md", "# Answers")
        self.write(PACK + "/99-new.md", "# Added later")
        self.assertEqual(self.req("/pdf/qa-concepts/quiz")[0], 404)
        self.write(PACK + "/quiz.json", QUIZ)
        made = []

        def fake(name, title, body):  # stands in for Edge
            made.append(body)
            return self.write(f"interview-prep/pdf/{name}.pdf", "%PDF")

        with mock.patch.object(study_pdf, "write_pdf", fake):
            for path, name in (("/pdf/qa-concepts", "QA-Concepts"), ("/pdf/qa-concepts/quiz", "QA-Concepts-Quiz")):
                with urllib.request.urlopen(self.base + path) as res:
                    self.assertEqual((res.headers["Content-Type"], res.headers["Content-Disposition"], res.read()),
                                     ("application/pdf", f'attachment; filename="{name}.pdf"', b"%PDF"))
        self.assertIn("Added later", made[0])
        self.assertNotIn("Rules", made[0])
        self.assertIn("Answer key", made[1])
        with mock.patch.object(study_pdf, "write_pdf", side_effect=SystemExit("Could not find msedge.exe")):
            code, data = self.req("/pdf/qa-concepts")
        self.assertEqual(code, 500)
        self.assertIn("msedge", data["error"])


if __name__ == "__main__":
    unittest.main()
