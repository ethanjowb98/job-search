#!/usr/bin/env python3
"""Tests for features/dictate.py and POST /api/asks/dictate, with a stand-in worker (no speech model needed).
Run: python test_board_dictate.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from jobboard import server as b
from jobboard.core import Problem
from jobboard.features import dictate as bd

# Speaks dictate_worker.py's protocol. The "transcript" says how many bytes it got and whether the file existed,
# and it logs each path so a test can check the audio was deleted afterwards.
WORKER = """
import json, os, sys
from pathlib import Path
print(json.dumps({"ready": "cpu"}), flush=True)
for line in sys.stdin:
    path = json.loads(line)["path"]
    with open(Path(__file__).parent / "paths.txt", "a", encoding="utf-8") as log:
        log.write(path + "\\n")
    data = open(path, "rb").read()
    if data == b"boom":
        print(json.dumps({"error": "bad audio"}), flush=True)
    elif data == b"quiet":
        print(json.dumps({"text": "   "}), flush=True)
    else:
        print(json.dumps({"text": "  I have   " + str(len(data)) + " bytes " + os.path.splitext(path)[1]}), flush=True)
"""


class Dictation(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        worker = self.dir / "worker.py"
        worker.write_text(WORKER, encoding="utf-8")
        self.d = bd.Dictation(command=[sys.executable, "-u", str(worker)])
        self.addCleanup(self.d.close)

    def test_transcribes_and_deletes_the_audio(self):
        self.assertIsNone(self.d.unavailable())
        self.assertEqual(self.d.transcribe(b"12345", "audio/webm;codecs=opus"), "I have 5 bytes .webm")
        self.assertEqual(self.d.transcribe(b"123", "audio/mp4"), "I have 3 bytes .m4a")  # same worker, kept loaded
        for path in (self.dir / "paths.txt").read_text(encoding="utf-8").split():
            self.assertFalse(os.path.exists(path))

    def test_silence_empty_audio_and_worker_errors(self):
        self.assertEqual(self.d.transcribe(b"quiet"), "")
        with self.assertRaises(Problem):
            self.d.transcribe(b"")
        with self.assertRaises(OSError):
            self.d.transcribe(b"boom")

    def test_one_dictation_at_a_time(self):
        self.d.lock.acquire()
        try:
            with self.assertRaises(Problem) as e:
                self.d.transcribe(b"x")
            self.assertEqual(e.exception.code, 409)
        finally:
            self.d.lock.release()

    def test_missing_model_or_library_is_reported(self):
        real = bd.Dictation(models=self.dir / "nothing")
        self.addCleanup(real.close)
        self.assertIn("Dictation needs", real.unavailable())
        with self.assertRaises(Problem) as e:
            real.transcribe(b"x")
        self.assertEqual(e.exception.code, 503)


class Endpoint(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir, True)
        worker = self.dir / "worker.py"
        worker.write_text(WORKER, encoding="utf-8")
        fake = bd.Dictation(command=[sys.executable, "-u", str(worker)])
        self.addCleanup(fake.close)
        patch = mock.patch.object(b, "DICTATION", fake)
        patch.start()
        self.addCleanup(patch.stop)
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), b.Handler)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def post(self, data, headers):
        r = urllib.request.Request(self.base + "/api/asks/dictate", data=data, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_audio_in_text_out(self):
        code, data = self.post(b"abcdef", {"Content-Type": "audio/webm", "X-Board": "1"})
        self.assertEqual((code, data["text"]), (200, "I have 6 bytes .webm"))
        code, data = self.post(b"quiet", {"Content-Type": "audio/webm", "X-Board": "1"})
        self.assertEqual((code, data["text"]), (200, ""))
        self.assertIn("Didn't catch anything", data["message"])

    def test_writes_need_the_board_header(self):
        self.assertEqual(self.post(b"abc", {"Content-Type": "audio/webm"})[0], 403)

    def test_too_large_is_refused(self):
        with mock.patch.object(bd, "MAX_BYTES", 10):
            route = next(r for r in b.ROUTES if r.rx.pattern == r"/api/asks/dictate")
            with mock.patch.object(route, "limit", 10):
                self.assertEqual(self.post(b"x" * 11, {"Content-Type": "audio/webm", "X-Board": "1"})[0], 400)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    unittest.main(verbosity=1)
