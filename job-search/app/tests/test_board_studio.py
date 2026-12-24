#!/usr/bin/env python3
"""Tests for the Recorder (features/studio.py and its routes). Temp files only. Run: python test_board_studio.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app
import json
import shutil
import subprocess
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import studio as cli
import test_board
from jobboard import server as b


class Studio(test_board.Board):
    def setUp(self):
        super().setUp()
        self.jobs = self.dir / "job-search"
        self.sessions = self.jobs / "interview-practice" / "sessions"
        self.sessions.mkdir(parents=True)
        self.opened = []
        for patch in (mock.patch.object(b.iv, "JOBS", self.jobs), mock.patch.object(b.pr, "SESSIONS", self.sessions),
                      mock.patch.object(b, "show_practice", lambda target, remote=False, port=None: self.opened.append(target) or "http://x/")):
            patch.start()
            self.addCleanup(patch.stop)

    def new(self, **fields):
        code, data = self.req("/api/studio", {"action": "add", **fields})
        self.assertEqual(code, 200, data)
        return data["id"]

    def record(self, script_id):
        code, data = self.req("/api/studio/record", {"id": script_id})
        self.assertEqual(code, 200, data)
        return self.opened[-1]

    def film(self, folder, start=4.0, end=10.0):
        """Gives a take a recording and the events the recorder would have written."""
        (folder / "recording.mp4").write_bytes(b"video")
        events = [{"type": "answer_start", "t": start}, {"type": "answer_end", "t": end}]
        (folder / "events.json").write_text(json.dumps({"events": events}), encoding="utf-8")

    def detail(self, script_id):
        code, data = self.req(f"/api/studio/{script_id}")
        self.assertEqual(code, 200, data)
        return data

    def test_add_save_delete_and_refusals(self):
        one = self.new(title="Intro", seconds=60)
        self.assertEqual(self.req("/api/studio", {"action": "save", "id": one, "text": "Hello there."})[0], 200)
        self.assertEqual(self.detail(one)["script"]["text"], "Hello there.")
        for bad in ({"title": " "}, {"purpose": "x"}, {"seconds": 5}, {"seconds": "soon"}, {"text": "x" * 20_001}):
            self.assertEqual(self.req("/api/studio", {"action": "save", "id": one, **bad})[0], 400, bad)
        self.assertEqual(self.detail(one)["script"]["text"], "Hello there.")
        self.assertEqual(self.req("/api/studio", {"action": "delete", "id": one})[0], 200)
        self.assertEqual(self.req(f"/api/studio/{one}")[0], 404)

    def test_record_writes_the_script_and_each_take_keeps_its_own(self):
        one = self.new(title="Intro", seconds=45)
        self.assertEqual(self.req("/api/studio/record", {"id": one})[0], 400)  # nothing to read yet
        self.req("/api/studio", {"action": "save", "id": one, "text": "First words."})
        first = self.record(one)
        asked = json.loads((first / "questions.json").read_text(encoding="utf-8"))
        self.assertEqual((asked["mode"], asked["script_id"], asked["company"]), ("video-ask", one, None))
        self.assertEqual((asked["questions"][0]["script"], asked["questions"][0]["target_seconds"]), ("First words.", 45))
        self.assertEqual(self.record(one), first)  # never recorded: the same folder again
        self.film(first)
        self.req("/api/studio", {"action": "save", "id": one, "text": "Second words."})
        second = self.record(one)
        self.assertNotEqual(second, first)
        self.assertIn("First words.", (first / "questions.json").read_text(encoding="utf-8"))
        self.assertIn("Second words.", (second / "questions.json").read_text(encoding="utf-8"))

    def test_takes_best_name_and_delete(self):
        one = self.new(title="Intro")
        self.req("/api/studio", {"action": "save", "id": one, "text": "Words."})
        first = self.record(one)
        self.film(first)
        second = self.record(one)
        self.film(second, 4.5, 40)
        takes = self.detail(one)["takes"]
        self.assertEqual({t["id"] for t in takes}, {first.name, second.name})
        self.assertEqual(sorted(t["seconds"] for t in takes), [6, 36])
        acts = [a.get("skill") or a["act"].split(":")[0] for a in takes[0]["actions"]]
        self.assertEqual(acts, ["studio-review", "best", "rename", "delete"])
        for folder in (first, second):
            self.req("/api/studio", {"action": "take", "folder": folder.name, "best": True})
        self.req("/api/studio", {"action": "take", "folder": first.name, "name": "Calm one"})
        got = {t["id"]: (t["best"], t["name"]) for t in self.detail(one)["takes"]}
        self.assertEqual(got, {first.name: (False, "Calm one"), second.name: (True, "")})
        self.assertEqual(self.req("/api/studio", {"action": "delete", "id": one})[0], 409)  # it has takes
        with mock.patch.object(b.pr, "recycle", shutil.rmtree):
            for folder in (first, second):
                self.assertEqual(self.req(f"/api/practice/{folder.name}/delete", {})[0], 200)
        self.assertEqual(self.req("/api/studio", {"action": "delete", "id": one})[0], 200)

    def test_takes_stay_off_the_cards(self):
        one = self.new(title="Intro")
        self.req("/api/studio", {"action": "save", "id": one, "text": "Words."})
        self.film(self.record(one))
        self.assertEqual(self.req(f"/api/app/{self.app}")[1]["interview"]["sessions"], [])

    def test_claude_prompts_and_the_terminal_command(self):
        one = self.new(title="Intro", brief="testing", seconds=60)
        self.assertIn(f"set-script {one} --file", b.skill_prompt("studio-script", "r", one))
        self.assertIsNone(b.skill_prompt("studio-script", "r", 999))
        self.assertIsNone(b.skill_prompt("job-vet", "r", one))
        source = self.dir / "s.txt"
        source.write_bytes("Café words.\r\nSecond line.".encode("utf-8-sig"))
        cli.main(["set-script", str(one), "--file", str(source)])
        self.assertEqual(self.detail(one)["script"]["text"], "Café words.\nSecond line.")
        take = self.record(one)
        self.assertIsNone(b.skill_prompt("studio-review", "r", one, take.name))  # not recorded
        self.film(take)
        self.assertIn(take.name, b.skill_prompt("studio-review", "r", one, take.name))
        self.assertIsNone(b.skill_prompt("studio-review", "r", self.new(title="Other"), take.name))  # not its take

    def test_posting_video_asks_are_listed(self):
        ask = self.add_ask("--label", "Intro video", "--kind", "video", "--seconds", "60", "--script", "Hi.")
        got = self.req("/api/studio")[1]["asks"]
        self.assertEqual([(a["id"], a["card"], a["has_script"]) for a in got], [(ask, f"a{self.app}", True)])

    def download(self, folder):
        try:
            with urllib.request.urlopen(f"{self.base}/api/studio/take/{folder}/download") as r:
                return r.status, r.headers.get("Content-Disposition"), r.read()
        except urllib.error.HTTPError as e:
            return e.code, None, e.read()

    def test_download_needs_a_recorder_take(self):
        self.assertEqual(self.download("..")[0], 404)
        other = self.sessions / "2026-01-01-acme"
        other.mkdir()
        (other / "questions.json").write_text('{"company": "Acme"}', encoding="utf-8")
        (other / "recording.mp4").write_bytes(b"v")
        self.assertEqual(self.download(other.name)[0], 404)  # an interview session, not a take

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "needs ffmpeg")
    def test_download_cuts_off_the_calibration(self):
        one = self.new(title="My intro: v2")
        self.req("/api/studio", {"action": "save", "id": one, "text": "Words."})
        take = self.record(one)
        self.film(take, 2.0, 5.0)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=8:s=160x90:r=10", "-f", "lavfi",
                        "-i", "sine=d=8", "-shortest", str(take / "recording.mp4")], check=True)
        code, disposition, data = self.download(take.name)
        self.assertEqual(code, 200)
        self.assertIn('filename="My intro v2 ', disposition)
        self.assertGreater(len(data), 1000)
        length = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                 str(take / "export.mp4")], capture_output=True, text=True, check=True).stdout
        self.assertAlmostEqual(float(length), 3.0, delta=0.4)


# Only the Recorder's own tests run here; the board's are in test_board.py.
for name in [n for n in dir(test_board.Board) if n.startswith("test_")]:
    setattr(Studio, name, None)


if __name__ == "__main__":
    unittest.main()
