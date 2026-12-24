#!/usr/bin/env python3
"""Tests for features/answers.py, with a stand-in for Claude. Run: python test_board_answers.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import sys
import time
import unittest
from unittest import mock

from jobboard import server as b
import test_board_comments as tc

# Writes down what it was given, then answers. Words in the question change what it does.
STAND_IN = r'''
import json, os, sys, time
sys.stdin.reconfigure(encoding="utf-8")
prompt = sys.stdin.read()
with open(sys.argv[1], "a", encoding="utf-8") as log:
    log.write(json.dumps({"prompt": prompt, "cwd": os.getcwd(), "claude": os.environ.get("CLAUDECODE")}) + "\n")
last = prompt.split("<conversation>")[1].rsplit("Reader: ", 1)[1]
if "SLOW" in last:
    time.sleep(30)
if "FAIL" in last:
    print(json.dumps({"is_error": True, "result": "Usage limit reached"}))
    sys.exit(1)
if "JUNK" in last:
    sys.exit("something broke")
print(json.dumps({"is_error": False, "result": "Because **\u20b1** <script>x()</script>:\n- one"}))
'''


class Answering(unittest.TestCase):
    setUp_files, tearDown_files = tc.Comments.setUp, tc.Comments.tearDown
    write, req, get, post, add = tc.Comments.write, tc.Comments.req, tc.Comments.get, tc.Comments.post, tc.Comments.add

    def setUp(self):
        self.setUp_files()
        self.log = self.jobs.parent / "asked.jsonl"
        script = self.jobs.parent / "stand_in.py"
        script.write_text(STAND_IN, encoding="utf-8")
        self.answers = b.ba.Answers([sys.executable, str(script), str(self.log)])
        self.patch = mock.patch.object(b, "ANSWERS", self.answers)
        self.patch.start()

    def tearDown(self):
        self.answers.close()
        self.patch.stop()
        time.sleep(0.2)  # let a stopped process leave the folder
        self.tearDown_files()

    def asked(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines()] if self.log.exists() else []

    def until(self, test, what="the answer"):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            found = self.get()[1]["comments"]
            if test(found):
                return found
            time.sleep(0.05)
        self.fail("timed out waiting for " + what)

    def settled(self):
        return self.until(lambda cs: cs and not cs[-1].get("pending"))[-1]

    def test_asking_adds_an_unread_answer_to_the_thread(self):
        with mock.patch.dict("os.environ", {"CLAUDECODE": "1"}):
            code, data = self.add(note="What does it mean?", ask=True)
            self.assertEqual(code, 200)
            self.assertTrue(data["comments"][0]["pending"])
            c = self.settled()
        self.assertTrue(c["unread"])
        self.assertEqual([m["from"] for m in c["thread"]], ["claude"])
        html = c["thread"][0]["html"]
        self.assertIn("<strong>₱</strong>", html)
        self.assertIn("<li>one</li>", html)  # a list straight under a line still shows as a list
        self.assertNotIn("<script>", html)
        given = self.asked()[0]
        self.assertEqual(given["cwd"].lower(), str(self.doc.parent.resolve()).lower())
        self.assertIsNone(given["claude"])  # not treated as a child of another Claude session
        for part in ("Say **why** you left.", "why you left\n</passage>", 'heading "Round 1"', "Reader: What does it mean?"):
            self.assertIn(part, given["prompt"])

    def test_a_note_is_not_asked(self):
        self.add(ask=False)
        self.add()
        time.sleep(0.3)
        self.assertEqual(self.asked(), [])
        self.assertEqual([c["thread"] for c in self.get()[1]["comments"]], [[], []])
        cid = self.get()[1]["comments"][0]["id"]
        self.assertEqual(self.post("ask", id=cid)[0], 200)  # asked later
        self.until(lambda cs: cs[0]["thread"])
        self.assertEqual(len(self.asked()), 1)

    def test_follow_ups_carry_the_conversation(self):
        cid = self.add(note="First?", ask=True)[1]["comments"][0]["id"]
        self.settled()
        code, data = self.post("read", id=cid)
        self.assertNotIn("unread", data["comments"][0])
        self.assertNotIn("edited", data["comments"][0])
        self.assertEqual(self.post("followup", id=cid, note="  ", ask=True)[0], 400)
        self.assertEqual(self.post("followup", id=cid, note="And then?", ask=True)[0], 200)
        c = self.until(lambda cs: len(cs[0]["thread"]) == 3)[0]
        self.assertEqual([m["from"] for m in c["thread"]], ["claude", "you", "claude"])
        prompt = self.asked()[-1]["prompt"]
        talk = prompt.split("<conversation>")[1]
        self.assertLess(talk.index("Reader: First?"), talk.index("You: Because"))
        self.assertLess(talk.index("You: Because"), talk.index("Reader: And then?"))
        self.assertIn("follow-up: And then?", b.bc.listing())

    def test_a_question_about_the_whole_document(self):
        code, data = self.post("add", about="document", note="Sum it up", ask=True)
        self.assertEqual((code, data["comments"][0]["quote"]), (200, ""))
        self.settled()
        self.assertIn("about the document as a whole", self.asked()[0]["prompt"])
        self.assertNotIn("<passage>", self.asked()[0]["prompt"])

    def test_stopping_and_deleting_end_the_question(self):
        cid = self.add(note="SLOW one", ask=True)[1]["comments"][0]["id"]
        self.until(lambda cs: self.asked(), "the process")
        proc = self.answers.jobs[(self.doc.resolve(), cid)]["proc"]
        self.assertEqual(self.post("followup", id=cid, note="more", ask=True)[0], 409)
        self.post("ask", id=cid)  # asking again while waiting does nothing
        code, data = self.post("stop", id=cid)
        self.assertEqual((code, data["comments"][0].get("pending")), (200, None))
        self.assertIsNotNone(proc.wait(timeout=10))
        time.sleep(0.2)
        self.assertEqual(self.get()[1]["comments"][0]["thread"], [])
        self.assertEqual(len(self.asked()), 1)
        self.post("ask", id=cid)
        self.until(lambda cs: len(self.asked()) == 2, "the second process")
        proc = self.answers.jobs[(self.doc.resolve(), cid)]["proc"]
        self.assertEqual(self.post("delete", id=cid), (200, {"comments": []}))
        self.assertIsNotNone(proc.wait(timeout=10))
        self.assertEqual(self.post("ask", id=cid)[0], 404)

    def test_failures_show_on_the_comment_and_can_be_retried(self):
        for note, said in (("FAIL please", "Usage limit reached"), ("JUNK please", "something broke")):
            self.add(note=note, ask=True)
            c = self.settled()
            self.assertIn(said, c["problem"], note)
            self.assertEqual(c["thread"], [])
            self.post("delete", id=c["id"])
        cid = self.add(note="FAIL again", ask=True)[1]["comments"][0]["id"]
        self.settled()
        self.post("edit", id=cid, note="Works now?")
        self.post("ask", id=cid)
        self.assertNotIn("problem", self.until(lambda cs: cs[0]["thread"])[0])

    def test_no_claude_is_reported_and_the_note_kept(self):
        self.answers.command = None
        with mock.patch.object(b.ba.shutil, "which", return_value=None):
            self.add(note="Hello?", ask=True)
            self.assertIn("isn't on PATH", self.settled()["problem"])

    def test_an_answer_from_before_threads_still_shows(self):
        old = {"id": "aa", "doc": "01-screen.md", "quote": "why", "note": "?", "reply": "Old answer",
               "replied_at": "2026-11-28 10:00", "at": "2026-11-28 09:00"}
        self.store.write_text(json.dumps({"comments": [old]}), encoding="utf-8")
        c = self.get()[1]["comments"][0]
        self.assertEqual((c["thread"][0]["text"], c.get("reply"), c.get("unread")), ("Old answer", None, None))
        b.bc.reply("aa", "Newer")
        kept = json.loads(self.store.read_text(encoding="utf-8"))["comments"][0]
        self.assertEqual([m["text"] for m in kept["thread"]], ["Old answer", "Newer"])
        self.assertNotIn("reply", kept)

    def test_claude_can_only_look(self):
        with mock.patch.object(b.ba.shutil, "which", return_value="claude"):
            argv = b.ba.Answers().argv()
        after = lambda flag: argv[argv.index(flag) + 1]
        for flag in ("-p", "--restricted", "--safe-mode", "--strict-mcp-config", "--no-session-persistence"):
            self.assertIn(flag, argv)
        self.assertEqual(after("--tools"), "Read,Grep,Glob,WebSearch")
        self.assertEqual(after("--allowedTools"), after("--tools"))
        self.assertEqual(after("--permission-mode"), "dontAsk")
        self.assertNotIn("--dangerously-skip-permissions", argv)

    def test_list_spacing_leaves_code_alone(self):
        self.assertEqual(b.ba.loose_lists("a:\n- b\n- c"), "a:\n\n- b\n- c")
        code = "```\nkey:\n- x\n```"
        self.assertEqual(b.ba.loose_lists(code), code)


if __name__ == "__main__":
    unittest.main()
