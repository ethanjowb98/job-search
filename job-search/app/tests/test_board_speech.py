#!/usr/bin/env python3
"""Tests for features/speech.py, with a stand-in voice worker. Run: python test_board_speech.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import shutil
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from jobboard import server as b

# Speaks the protocol of voice.py; the "audio" is the request, so a test can see what was asked.
WORKER = """
import json, sys, time
from pathlib import Path
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    r = json.loads(line)
    with open(Path(__file__).parent / "made.txt", "a", encoding="utf-8") as log:
        log.write(r["text"] + "\\n")
    if r["text"].startswith("slow"):
        time.sleep(0.4)
    if r["text"] == "boom":
        print(json.dumps({"error": "bad word"}), flush=True)
        continue
    open(r["out"], "w", encoding="utf-8").write(r["voice"] + ": " + r["text"])
    print(json.dumps({"ok": True}), flush=True)
"""


class Speech(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        script = self.dir / "worker.py"
        script.write_text(WORKER, encoding="utf-8")
        self.old = b.SPEECH
        b.SPEECH = b.bs.Reader([sys.executable, str(script)], self.dir / "clips")
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        b.SPEECH.close()
        b.SPEECH = self.old
        shutil.rmtree(self.dir, ignore_errors=True)

    def req(self, path, body=None, headers=None):
        h = {"Content-Type": "application/json", "X-Board": "1"} if body is not None else {}
        h.update(headers or {})
        r = urllib.request.Request(self.base + path, data=None if body is None else json.dumps(body).encode(), headers=h)
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, res.headers.get("Content-Type"), res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get("Content-Type"), e.read()

    def say(self, text="Hello there.", voice="af_heart", headers=None):
        code, _, data = self.req("/api/speech", {"text": text, "voice": voice}, headers)
        return code, json.loads(data)

    def test_a_sentence_becomes_a_playable_clip(self):
        code, data = self.say()
        self.assertEqual(code, 200)
        code, ctype, clip = self.req(data["url"])
        self.assertEqual((code, ctype, clip), (200, "audio/wav", b"af_heart: Hello there."))
        self.assertEqual(self.say()[1], data)  # the same words and voice: the same clip
        self.assertNotEqual(self.say(voice="bf_emma")[1], data)

    def test_voices_are_listed(self):
        code, _, data = self.req("/api/speech")
        info = json.loads(data)
        self.assertEqual((code, info["problem"], info["voices"][0]["id"]), (200, None, "af_heart"))

    def test_bad_requests_are_refused(self):
        for text, voice in (("", "af_heart"), ("  ", "af_heart"), ("x" * 601, "af_heart"), (7, "af_heart"),
                            ("hi", "nobody"), ("hi", None)):
            self.assertEqual(self.say(text, voice)[0], 400, (text, voice))
        self.assertEqual(self.say(headers={"X-Board": "no"})[0], 403)
        self.assertEqual(self.say(headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.req("/api/speech", ["x"])[0], 400)

    def test_only_generated_clips_are_served(self):
        self.say()
        (self.dir / "secret.wav").write_text("secret", encoding="utf-8")
        for name in ("../secret.wav", "..%2Fsecret.wav", "0" * 40 + ".wav", "worker.py"):
            code, _, data = self.req("/api/speech/" + name)
            self.assertEqual(code, 404, name)
            self.assertNotIn(b"secret", data)

    def test_a_voice_failure_is_reported_and_the_next_request_works(self):
        code, data = self.say("boom")
        self.assertEqual((code, data["error"]), (503, "bad word"))
        self.assertEqual(self.say()[0], 200)

    def test_old_clips_are_removed(self):
        keep, b.bs.KEEP = b.bs.KEEP, 2
        self.addCleanup(setattr, b.bs, "KEEP", keep)
        for i in range(4):
            self.say(f"Sentence {i}.")
        self.assertEqual(len(list((self.dir / "clips").glob("*.wav"))), 2)

    # ---- preparing a document in advance ----
    def prepare(self, action, texts=None, doc="a.md", voice="af_heart", headers=None):
        body = {"action": action, "doc": doc, "voice": voice, **({"texts": texts} if texts is not None else {})}
        code, _, data = self.req("/api/speech/prepare", body, headers)
        return code, json.loads(data)

    def made(self):
        log = self.dir / "made.txt"
        return log.read_text(encoding="utf-8").splitlines() if log.exists() else []

    def until(self, state, doc="a.md"):
        end = time.monotonic() + 20
        while time.monotonic() < end:
            info = self.prepare("status", doc=doc)[1]
            if info["state"] == state:
                return info
            time.sleep(0.05)
        self.fail("never became " + state)

    def test_a_document_is_prepared_and_kept_across_restarts(self):
        texts = ["One.", "Two.", "One.", "Three."]
        self.assertEqual(self.prepare("check", texts)[1], {"state": "idle", "done": 0, "total": 3, "left": None, "error": None})
        self.assertEqual(self.made(), [])  # looking generates nothing
        code, info = self.prepare("start", texts)
        self.assertEqual((code, info["total"]), (200, 3))
        self.until("idle")
        self.assertEqual(self.made(), ["One.", "Two.", "Three."])
        self.assertEqual(self.prepare("check", texts)[1]["state"], "ready")
        self.assertEqual(self.prepare("check", texts, voice="bf_emma")[1]["state"], "idle")
        b.SPEECH.close()  # the board restarts
        b.SPEECH = b.bs.Reader([sys.executable, str(self.dir / "worker.py")], self.dir / "clips")
        url = self.say("Two.")[1]["url"]
        self.assertEqual(self.req(url)[2], b"af_heart: Two.")
        self.assertEqual(len(self.made()), 3)  # served from what was prepared
        info = self.prepare("check", texts + ["Four."])[1]  # an edited document: only the new sentence is missing
        self.assertEqual((info["state"], info["done"], info["total"]), ("idle", 3, 4))

    def test_preparing_stops_and_resumes(self):
        texts = [f"slow {i}." for i in range(6)]
        self.prepare("start", texts)
        end = time.monotonic() + 20
        while not self.prepare("status")[1]["done"] and time.monotonic() < end:
            time.sleep(0.05)
        info = self.prepare("status")[1]
        self.assertEqual(info["state"], "preparing")
        # 0.4 s a sentence in the stand-in, so the estimate is a few seconds, not minutes
        self.assertTrue(0 < info["left"] < 10, info["left"])
        self.assertEqual(self.prepare("start", texts)[1]["state"], "preparing")  # no second run
        self.assertEqual(self.prepare("stop")[1]["state"], "idle")
        time.sleep(1.2)
        count = len(self.made())
        self.assertLess(count, 6)
        time.sleep(0.6)
        self.assertEqual(len(self.made()), count)
        info = self.prepare("check", texts)[1]
        self.assertEqual((info["state"], info["done"]), ("idle", count))
        self.prepare("start", texts)
        self.until("idle")
        self.assertEqual(sorted(self.made()), texts)  # none twice

    def test_documents_take_turns_and_a_listener_goes_first(self):
        self.prepare("start", [f"slow a{i}." for i in range(5)])
        self.assertEqual(self.prepare("start", ["b one."], doc="b.md")[1]["state"], "queued")
        end = time.monotonic() + 20
        while not self.made() and time.monotonic() < end:
            time.sleep(0.05)
        self.assertEqual(self.say("slow listener.")[0], 200)
        self.assertLessEqual(self.made().index("slow listener."), 2)  # after at most what was already under way
        self.until("idle")
        self.until("idle", "b.md")
        self.assertEqual(self.made()[-1], "b one.")

    def test_a_failure_while_preparing_is_shown_and_can_be_retried(self):
        self.prepare("start", ["Fine.", "boom"])
        info = self.until("failed")
        self.assertEqual((info["error"], info["done"]), ("bad word", 1))
        info = self.prepare("check", ["Fine.", "boom"])[1]
        self.assertEqual(info["state"], "failed")
        self.assertNotEqual(self.prepare("start", ["Fine.", "boom"])[1]["state"], "ready")
        self.until("failed")
        self.assertEqual(self.made(), ["Fine.", "boom", "boom"])

    def test_bad_prepare_requests_are_refused(self):
        for action, texts, more in (("start", None, {}), ("start", [], {}), ("start", [""], {}), ("start", ["x" * 601], {}),
                                    ("start", "abc", {}), ("shred", ["a"], {}), ("start", ["a"], {"voice": "nobody"}),
                                    ("start", ["a"], {"doc": 7})):
            self.assertEqual(self.prepare(action, texts, **more)[0], 400, (action, texts, more))
        self.assertEqual(self.prepare("start", ["a"], headers={"X-Board": "no"})[0], 403)
        self.assertEqual(self.prepare("start", ["a"], headers={"Origin": "https://evil.example"})[0], 403)
        self.assertEqual(self.made(), [])

    def test_the_prepared_folder_is_capped_and_follows_the_voice_script(self):
        old = b.SPEECH.root / "abcdef12"
        old.mkdir(parents=True)
        (b.SPEECH.root / "keep-me").mkdir()
        limit, b.bs.PREPARED_LIMIT = b.bs.PREPARED_LIMIT, 30  # room for one of these clips
        self.addCleanup(setattr, b.bs, "PREPARED_LIMIT", limit)
        self.prepare("start", ["First one.", "Second one."])
        self.until("idle")
        time.sleep(0.2)
        self.assertEqual(len(list(b.SPEECH.prepared().glob("*.wav"))), 1)
        self.assertFalse(old.exists())
        self.assertTrue((b.SPEECH.root / "keep-me").exists())


if __name__ == "__main__":
    unittest.main()
