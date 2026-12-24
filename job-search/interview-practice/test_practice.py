#!/usr/bin/env python3
"""Tests for the practice server and the analysis logic. Standard library only.

Run:  python job-search/interview-practice/test_practice.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import analyze as an
import practice as pr

QUESTIONS = {"company": "Acme", "round": "Round 1", "vocabulary": ["Acme"], "questions": [
    {"id": 1, "type": "intro", "text": "Tell me about yourself.", "target_seconds": 60,
     "follow_ups": [{"text": "Why QA?", "expects": "SECRET follow-up note"}], "expects": "SECRET note"}]}


# Stands in for voice.py: "speaks" by writing the voice and words into the file.
FAKE_WORKER = """
import json, pathlib, sys
print("library noise that isn't a reply", flush=True)
print(json.dumps({"ready": True}), flush=True)
for line in sys.stdin:
    r = json.loads(line)
    if r["voice"] == "bm_daniel":
        sys.exit(1)
    if r["voice"] == "bm_lewis":
        print(json.dumps({"error": "no such style"}), flush=True)
        continue
    out = pathlib.Path(r["out"])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes((r["voice"] + "|" + r["text"]).encode())
    print(json.dumps({"ok": True}), flush=True)
"""


def remove_for_good(path):
    """Stands in for the Recycle Bin, so tests don't fill it."""
    shutil.rmtree(path) if path.is_dir() else path.unlink()


def make_old(path, seconds=3600):
    then = path.stat().st_mtime - seconds
    os.utime(path, (then, then))


class ServerTest(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(pr, "recycle", remove_for_good)
        patch.start()
        self.addCleanup(patch.stop)
        self.root = Path(tempfile.mkdtemp())
        self.dir = self.root / "2026-11-28-1000-acme"
        self.dir.mkdir()
        (self.dir / "questions.json").write_text(json.dumps(QUESTIONS), encoding="utf-8")
        self.session = pr.Session(self.dir)
        self.voice = pr.Voice([sys.executable, "-c", FAKE_WORKER])
        self.srv = pr.serve(self.session, 8870, self.voice)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        self.voice.close()
        shutil.rmtree(self.root, ignore_errors=True)

    def request(self, path, data=None, headers=None):
        req = urllib.request.Request(self.base + path, data=data, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def post(self, path, data=b""):
        return self.request(path, data, {"X-Practice": "1"})

    def test_page_and_questions_without_scoring_notes(self):
        self.assertEqual(self.request("/")[0], 200)
        code, body = self.request("/api/questions")
        self.assertEqual(code, 200)
        self.assertNotIn(b"SECRET", body)
        self.assertEqual(json.loads(body)["questions"][0]["follow_ups"], ["Why QA?"])

    def test_foreign_host_and_missing_header_refused(self):
        self.assertEqual(self.request("/api/questions", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.request("/api/chunk?seq=0", b"abc")[0], 403)
        self.assertEqual(self.request("/api/chunk?seq=0", b"abc", {"X-Practice": "1", "Host": "evil.example"})[0], 403)
        self.assertFalse(self.session.webm.exists())

    def test_phone_needs_setting_up_and_your_login(self):
        phone = {"Host": "laptop.tail1234.ts.net:8770", "Tailscale-User-Login": "me@example.com",
                 "X-Forwarded-For": "100.64.0.2"}
        config = self.root / "remote.json"
        with mock.patch.object(pr.ra, "CONFIG", config):
            self.assertEqual(self.request("/api/questions", headers=phone)[0], 403)
            config.write_text(json.dumps({"host": "laptop.tail1234.ts.net", "login": "me@example.com"}),
                              encoding="utf-8")
            self.assertEqual(self.request("/api/questions", headers=phone)[0], 200)
            self.assertEqual(self.request("/api/chunk?seq=0", b"AA", {**phone, "X-Practice": "1"})[0], 200)
            for headers in ({**phone, "Tailscale-User-Login": "someone@example.com"},
                            {**phone, "Host": "127.0.0.1"}, {"Host": phone["Host"]}):
                self.assertEqual(self.request("/api/questions", headers=headers)[0], 403, headers)

    def test_chunks_append_in_order(self):
        self.assertEqual(self.post("/api/chunk?seq=1", b"BB")[0], 409)  # nothing started yet
        self.assertEqual(self.post("/api/chunk?seq=0", b"AA")[0], 200)
        self.assertEqual(self.post("/api/chunk?seq=2", b"CC")[0], 409)  # gap
        self.assertEqual(self.post("/api/chunk?seq=1", b"BB")[0], 200)
        self.assertEqual(self.post("/api/chunk?seq=1", b"BB")[0], 200)  # resend is not appended twice
        self.assertEqual(self.session.webm.read_bytes(), b"AABB")

    def test_existing_recording_is_never_overwritten(self):
        for name in ("recording.mp4", "recording.webm"):
            (self.dir / name).write_bytes(b"old")
            self.srv.session = self.session = pr.Session(self.dir)
            self.assertEqual(self.post("/api/chunk?seq=0", b"new")[0], 409)
            self.assertEqual((self.dir / name).read_bytes(), b"old")
            (self.dir / name).unlink()

    def test_events_saved_and_validated(self):
        self.assertEqual(self.post("/api/events", b'{"nope": 1}')[0], 400)
        self.assertEqual(self.post("/api/events", b"not json")[0], 400)
        self.assertEqual(self.post("/api/events", b'{"events": [{"type": "session_end", "t": 12}]}')[0], 200)
        self.assertEqual(self.session.expected_seconds(), 12)

    def test_recording_range_request(self):
        self.assertEqual(self.request("/api/recording")[0], 404)
        self.session.mp4.write_bytes(b"0123456789")
        code, body = self.request("/api/recording", headers={"Range": "bytes=2-5"})
        self.assertEqual((code, body), (206, b"2345"))
        self.assertEqual(self.request("/api/recording")[1], b"0123456789")

    def test_british_voices_only(self):
        listed = json.loads(self.request("/api/voices")[1])
        self.assertEqual(listed["default"], "bf_emma")
        self.assertTrue(all(v["id"][:2] in ("bf", "bm") for v in listed["voices"]))
        self.assertEqual(self.request("/api/speech?voice=af_heart&q=1")[0], 400)

    def test_speech_says_the_question_from_the_file(self):
        self.assertEqual(self.request("/api/speech?voice=bf_emma&q=1&part=0&text=INJECTED"),
                         (200, b"bf_emma|Tell me about yourself."))
        self.assertEqual(self.request("/api/speech?voice=bm_george&q=1&part=1"), (200, b"bm_george|Why QA?"))
        self.assertIn(pr.SAMPLE_TEXT.encode(), self.request("/api/speech?voice=bf_emma&sample=1")[1])
        for bad, code in (("q=1&part=2", 404), ("q=9&part=0", 404), ("q=1&part=-1", 404), ("q=1&part=x", 400)):
            self.assertEqual(self.request("/api/speech?voice=bf_emma&" + bad)[0], code, bad)
        self.assertEqual(self.request("/api/speech?voice=bf_emma&q=1", headers={"Host": "evil.example"})[0], 403)

    def test_speech_is_generated_once_and_the_worker_recovers(self):
        url = "/api/speech?voice=bf_emma&q=1"
        self.request(url)
        clip = next((self.dir / "voice").glob("bf_emma-*.wav"))
        clip.write_bytes(b"cached")
        self.assertEqual(self.request(url)[1], b"cached")
        code, body = self.request("/api/speech?voice=bm_lewis&q=1")
        self.assertEqual((code, json.loads(body)["error"]), (503, "no such style"))
        self.assertEqual(self.request("/api/speech?voice=bm_daniel&q=1")[0], 503)  # the worker dies
        self.assertEqual(self.request("/api/speech?voice=bm_george&q=1")[0], 200)  # and is restarted

    def test_missing_model_is_reported(self):
        self.srv.voice = pr.Voice([sys.executable, "-c", "import json; print(json.dumps({'error': 'Missing model'}))"])
        code, body = self.request("/api/speech?voice=bf_emma&q=1")
        self.assertEqual((code, json.loads(body)["error"]), (503, "Missing model"))

    def test_finished_session_gives_up_its_port(self):
        port = self.srv.server_address[1]
        self.assertFalse(pr.retire_finished(port))  # not finished: left alone
        self.assertEqual(self.post("/api/shutdown")[0], 409)
        self.assertEqual(self.request("/api/shutdown", b"")[0], 403)
        self.session.state, self.session.discarded = "ready", True  # recording deleted, nothing left to do
        self.assertEqual(pr.serving(self.base + "/"), self.dir.name)
        self.assertTrue(pr.retire_finished(port))
        with self.assertRaises(OSError):
            urllib.request.urlopen(self.base + "/api/status", timeout=2)

    def test_stops_once_the_page_is_gone(self):
        self.request("/api/status")
        self.assertFalse(pr.idle_too_long(self.srv, 60))  # just used
        self.srv.last_request -= 61
        self.assertTrue(pr.idle_too_long(self.srv, 60))
        self.session.state = "converting"  # never in the middle of writing the video
        self.assertFalse(pr.idle_too_long(self.srv, 60))

    def act(self, action, session=None, extra=""):
        name = session or self.srv.session.folder.name
        code, body = self.post(f"/api/{action}?session={name}{extra}")
        return code, json.loads(body)

    def status(self):
        return json.loads(self.request("/api/status")[1])

    def recorded(self, review=False):
        for name, text in (("recording.mp4", "video"), ("events.json", "{}"), ("analysis/sheets/q01.jpg", "still"),
                           ("voice/bf_emma-1.wav", "clip")) + ((("review.md", "# r"),) if review else ()):
            path = self.dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        self.srv.session = self.session = pr.Session(self.dir)

    def names(self, folder):
        return sorted(p.name for p in folder.iterdir())

    def test_delete_removes_the_footage_and_keeps_the_rest(self):
        self.recorded(review=True)
        self.assertEqual(self.request(f"/api/delete?session={self.dir.name}", b"")[0], 403)  # no header
        self.assertEqual(self.act("delete", "some-other-session")[0], 409)
        self.assertTrue(self.session.mp4.exists())
        self.assertEqual(self.act("delete")[0], 200)
        self.assertEqual(self.names(self.dir), ["questions.json", "review.md", "voice"])
        self.assertEqual((self.status()["state"], self.status()["finished"]), ("ready", True))
        self.assertEqual(self.request("/api/recording")[0], 404)
        code, body = self.act("delete")
        self.assertEqual((code, body["error"]), (409, "This session has no recording."))

    def test_a_live_recording_is_protected(self):
        self.post("/api/chunk?seq=0", b"AA")
        self.assertEqual(self.act("delete")[0], 409)  # another tab is sending it
        self.assertEqual(self.act("retry")[0], 409)
        self.assertTrue(self.session.webm.exists())
        self.assertEqual(self.act("delete", extra="&stopped=1")[0], 200)  # the page that made it has stopped
        self.assertEqual(self.post("/api/chunk?seq=0", b"BB")[0], 200)  # and can record again
        self.assertEqual(self.session.webm.read_bytes(), b"BB")
        self.assertFalse(self.status()["finished"])
        make_old(self.session.webm, 30)  # abandoned: the tab was closed
        self.assertEqual(self.act("delete")[0], 200)

    def test_a_file_that_cannot_be_deleted_keeps_everything(self):
        self.recorded()
        with mock.patch.object(pr, "recycle", side_effect=OSError("in use")), mock.patch.object(pr.time, "sleep"):
            code, body = self.act("delete")
        self.assertEqual(code, 409)
        self.assertIn("open somewhere", body["error"])
        self.assertEqual(self.names(self.dir), ["analysis", "events.json", "questions.json", "recording.mp4", "voice"])
        self.assertEqual(self.status()["state"], "done")

    def test_deleting_from_elsewhere_is_noticed(self):
        self.recorded()
        self.assertEqual(self.status()["state"], "done")
        pr.delete_recording(self.dir)  # as the job board does
        self.assertEqual(self.status()["state"], "ready")
        self.assertEqual(self.post("/api/chunk?seq=0", b"new")[0], 200)

    def test_a_session_deleted_on_the_board_says_so(self):
        self.recorded()
        pr.delete_session(self.dir)
        self.assertFalse(self.dir.exists())
        self.assertEqual(self.status()["state"], "ready")
        for code, body in (self.post("/api/chunk?seq=0", b"new"), self.post(f"/api/retry?session={self.dir.name}")):
            self.assertEqual((code, json.loads(body)["error"]), (409, pr.GONE))
        self.assertFalse(self.dir.exists())

    def test_retry_makes_a_new_take_and_keeps_the_old_one(self):
        self.recorded()
        old = self.dir.name
        self.assertEqual(self.act("retry")[0], 200)
        new = self.srv.session.folder
        self.assertNotEqual(new.name, old)
        self.assertRegex(new.name, r"^\d{4}-\d{2}-\d{2}-\d{4}-acme(-take\d+)?$")
        self.assertTrue((self.dir / "recording.mp4").exists())
        self.assertEqual((new / "questions.json").read_bytes(), (self.dir / "questions.json").read_bytes())
        self.assertEqual(self.names(new), ["questions.json", "voice"])
        self.assertEqual((self.status()["id"], self.status()["state"]), (new.name, "ready"))
        self.assertEqual(self.act("delete", old)[0], 409)  # a tab still showing the old take
        self.assertEqual(pr.retake(self.dir), new.resolve())  # unused takes don't pile up
        self.assertEqual(pr.retake(new), new.resolve())
        self.post("/api/chunk?seq=0", b"AA")
        self.assertTrue((new / "recording.webm").exists())

    def test_retry_reuses_a_deleted_take_unless_it_was_reviewed(self):
        self.recorded()
        self.act("delete")
        self.act("retry")
        self.assertEqual(self.srv.session.folder, self.dir.resolve())
        self.assertFalse(self.status()["finished"])
        self.recorded(review=True)
        self.act("delete")
        self.act("retry")
        self.assertNotEqual(self.srv.session.folder, self.dir.resolve())  # the old review stays as it was

    def test_retry_after_an_abandoned_session_saves_what_there_is(self):
        self.post("/api/chunk?seq=0", b"AA")
        make_old(self.session.webm, 30)
        with mock.patch.object(pr.Session, "finish") as finish:
            self.assertEqual(self.act("retry")[0], 200)
        finish.assert_called_once()
        self.assertTrue(self.session.webm.exists())
        self.assertNotEqual(self.srv.session.folder, self.dir.resolve())

    def test_second_server_takes_another_port(self):
        other = pr.serve(self.session, self.srv.server_address[1])
        try:
            self.assertNotEqual(other.server_address[1], self.srv.server_address[1])
        finally:
            other.server_close()


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "ffmpeg not installed")
class BoardHandOffTest(unittest.TestCase):
    """With the job board running, practice.py opens the page there instead of serving it."""

    def serve(self, version, answer):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class Fake(BaseHTTPRequestHandler):
            server_version = version

            def log_message(self, *a):
                pass

            def do_GET(self):
                self.seen = self.path
                data = json.dumps(answer(self.path)).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return srv.server_address[1]

    def test_the_board_serves_the_page_when_it_knows_the_session(self):
        folder = Path("x") / "2026-12-13-0900-acme"
        port = self.serve("JobBoard/1", lambda path: {"id": path.split("/")[2]})
        self.assertEqual(pr.board_page(folder, port), f"http://127.0.0.1:{port}/practice/2026-12-13-0900-acme/")

    def test_otherwise_practice_py_serves_it(self):
        folder = Path("x") / "2026-12-13-0900-acme"
        other = self.serve("SomethingElse/1", lambda path: {"id": path.split("/")[2]})
        self.assertIsNone(pr.board_page(folder, other))  # not the board on that port
        stale = self.serve("JobBoard/1", lambda path: {"error": "gone"})
        self.assertIsNone(pr.board_page(folder, stale))  # a board on another job-search folder
        self.assertIsNone(pr.board_page(folder, other + 1 if other < 65535 else 1))  # nothing listening


class VideoModeTest(unittest.TestCase):
    def test_the_page_is_served_its_teleprompter(self):
        d = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, d, ignore_errors=True)
        (d / "questions.json").write_text('{"questions": [{"id": 1, "text": "q"}]}', encoding="utf-8")
        srv = pr.Server(("127.0.0.1", 0), pr.Session(d))
        self.addCleanup(srv.server_close)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        with urllib.request.urlopen(f"http://127.0.0.1:{srv.server_address[1]}/prompter.js") as r:
            self.assertIn("javascript", r.headers["Content-Type"])
            self.assertEqual(r.read(), pr.PROMPTER.read_bytes())

    def test_delete_takes_the_trimmed_copy_too(self):
        self.assertIn("export.mp4", pr.RECORDING_ITEMS)

    @unittest.skipUnless(shutil.which("node"), "needs node")
    def test_voice_following_keeps_its_place(self):
        script = ("Hi, I'm Alex, a QA automation engineer. I build test suites that teams actually trust. "
                  "In my last role I led the automation work.")
        js = ("const P = require(process.argv[1]); const s = P.tokens(process.argv[2]); const m = P.matcher(s);"
              "console.log(JSON.stringify(process.argv.slice(3).map(said => m.hear(said))))")
        said = ["hi I'm Alex", "um so yeah", "a QA automation engineer", "hi", "I build test",
                "suites that teams really trust", "I led the automation"]
        run = subprocess.run(["node", "-e", js, str(pr.PROMPTER), script, *said], capture_output=True, text=True, check=True)
        self.assertEqual(json.loads(run.stdout), [3, 3, 7, 7, 10, 15, 23])


class ConvertTest(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.session = pr.Session(self.dir)
        subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=320x240:rate=15:duration=2",
                        "-f", "lavfi", "-i", "sine=duration=2", "-c:v", "libvpx", "-c:a", "libopus",
                        str(self.session.webm)], check=True)

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_mp4_replaces_webm(self):
        self.session.convert()
        self.assertEqual((self.session.state, self.session.error), ("done", None))
        self.assertTrue(self.session.mp4.exists())
        self.assertFalse(self.session.webm.exists())

    def test_interrupted_recordings_are_finished_later(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        for name in ("old", "live", "no-questions"):
            (root / name).mkdir()
            shutil.copy(self.session.webm, root / name / "recording.webm")
            (root / name / "recording.tmp.mp4").write_bytes(b"half written")
            if name != "no-questions":
                (root / name / "questions.json").write_text("{}", encoding="utf-8")
        long_ago = (root / "old" / "recording.webm").stat().st_mtime - 3600
        for name in ("old", "no-questions"):
            os.utime(root / name / "recording.webm", (long_ago, long_ago))
        os.utime(root / "live" / "recording.webm")
        self.assertEqual(pr.recover_interrupted(root), ["old"])
        self.assertTrue((root / "old" / "recording.mp4").exists())
        self.assertFalse((root / "old" / "recording.webm").exists())
        self.assertFalse((root / "old" / "recording.tmp.mp4").exists())
        for name in ("live", "no-questions"):  # still recording, or not a session
            self.assertFalse((root / name / "recording.mp4").exists())

    def test_short_mp4_keeps_the_webm(self):
        self.session.save_events({"events": [{"type": "session_end", "t": 600}]})
        self.session.convert()
        self.assertEqual(self.session.state, "error")
        self.assertTrue(self.session.webm.exists())
        self.assertFalse(self.session.mp4.exists())


class AnalysisTest(unittest.TestCase):
    EVENTS = [{"type": "calibration_start", "t": 1}, {"type": "calibration_end", "t": 4},
              {"type": "question_shown", "t": 5, "q": 1, "part": 0, "text": "A?"},
              {"type": "answer_start", "t": 8, "q": 1, "part": 0},
              {"type": "answer_end", "t": 40, "q": 1, "part": 0},
              {"type": "question_shown", "t": 40, "q": 1, "part": 1, "text": "B?"},
              {"type": "answer_start", "t": 43, "q": 1, "part": 1}]

    def test_segments_including_cut_off_answer(self):
        segs = an.segments_from_events(self.EVENTS, 60.0)
        self.assertEqual([(s["part"], s["text"], s["start"], s["end"]) for s in segs],
                         [(0, "A?", 8, 40), (1, "B?", 43, 60.0)])
        self.assertEqual(an.calibration_window(self.EVENTS), (1, 4))

    def test_no_events_is_one_segment(self):
        self.assertEqual(an.segments_from_events([], 30.0)[0]["end"], 30.0)

    def test_speech_metrics(self):
        text = "Um, so you know I built the, uh, framework like this. Then basically done."
        words, t = [], 12.0
        for w in text.split():
            words.append({"w": w, "s": t, "e": t + 0.3})
            t += 0.5 if w != "this." else 3.5
        m = an.speech_metrics(words, 10.0, 40.0)
        self.assertEqual(m["delay_before_speaking_s"], 2.0)
        self.assertEqual(m["hesitations"], 2)
        self.assertEqual(m["crutch_phrases"], {"you know": 1, "basically": 1})
        self.assertEqual(m["like_count"], 1)
        self.assertEqual([p["seconds"] for p in m["long_pauses"]], [3.2])
        # 15 words over 10.3 s, 3.2 s of it one long pause; a lone "." changes nothing
        self.assertEqual(m["words_per_minute"], round(15 / ((10.3 - 3.2) / 60)))
        self.assertEqual(an.speech_metrics(words + [{"w": ".", "s": 30, "e": 30.1}], 10.0, 40.0), m)

    def test_silent_answer(self):
        self.assertFalse(an.speech_metrics([], 0, 10)["spoke"])

    def test_stretches(self):
        flags = [0] * 5 + [1] * 6 + [0] + [1] * 6 + [0] * 5 + [1] * 3 + [0] * 3
        samples = [(i / an.FPS, bool(f)) for i, f in enumerate(flags)]
        self.assertEqual(an.stretches(samples, 2.0), [(1.0, 2.6)])  # one-frame gap bridged, short run dropped
        gap = [(i / an.FPS, True) for i in range(5)] + [(100 + i / an.FPS, True) for i in range(5)]
        self.assertEqual(len(an.stretches(gap, 0.8)), 2)  # separate answers don't merge

    def frame(self, t, **change):
        base = dict(yaw=0.0, pitch=0.0, eye_x=0.0, eye_y=0.0, smile=0.1, face_lum=120.0, frame_lum=100.0,
                    face_h=0.35, face_cy=0.4, torso=0.6, tilt=0.0, shoulder_w=300.0, shoulder_x=480.0,
                    hands=0, hand_at_face=False)
        return {"t": t, **base, **change}

    def test_video_metrics_catch_look_away_slouch_and_hand(self):
        frames = []
        for i in range(100):  # 20 s: look away 4-8 s, slouch 10-16 s, hand at face 17-18 s
            t = i / an.FPS
            frames.append(self.frame(t, yaw=35.0 if 4 <= t < 8 else 0.0, torso=0.45 if 10 <= t < 16 else 0.6,
                                     hand_at_face=17 <= t < 18))
        base, source = an.baseline_from(frames, (0, 3))
        self.assertEqual(source, "calibration")
        m = an.video_metrics(frames, base)
        self.assertEqual(m["looking_at_camera_pct"], 80)
        self.assertEqual(m["look_aways"], [{"t": 4.0, "seconds": 4.0}])
        self.assertEqual(m["posture"]["slouch_pct"], 30)
        self.assertEqual(m["hand_near_face"], [{"t": 17.0, "seconds": 1.0}])
        self.assertEqual(an.flagged_moments([{"video": m}])[0], (6.0, "look away"))

    def test_video_not_measurable_without_a_face(self):
        frames = [{"t": i / an.FPS, "frame_lum": 20.0, "hands": 0} for i in range(20)]
        base, source = an.baseline_from(frames, None)
        m = an.video_metrics(frames, base)
        self.assertTrue(source.startswith("fallback"))
        self.assertIn("not measurable", m["gaze"])
        self.assertIn("not measurable", m["posture"])

    def test_transcript_and_spread(self):
        segs = an.segments_from_events(self.EVENTS, 60.0)
        segs[0]["word_list"] = [{"w": "Hello.", "s": 9, "e": 9.5}, {"w": "Bye", "s": 15, "e": 15.4}]
        text = an.transcript_markdown(segs)
        self.assertIn("## Q1: A?", text)
        self.assertIn("*(pause 5.5s)*", text)
        self.assertIn("no speech detected", text)
        times = an.spread(segs, 12)
        self.assertEqual(len(times), 12)
        self.assertTrue(all(8 <= t <= 40 or 43 <= t <= 60 for t in times))


if __name__ == "__main__":
    unittest.main()
