"""Read aloud for the job board's reading window, in Kokoro voices generated on this machine. It uses
the same worker as the interview practice page (interview-practice/voice.py and its models), started on
the first request. Each sentence becomes a WAV file.

Sentences asked for while reading go to the temp folder, cleared when the board starts the voice. A
document prepared in advance ("Prepare audio") goes to db/audio/, which is kept across restarts and
capped in size. One document is prepared at a time, and a sentence someone is waiting to hear goes first.
"""
import hashlib
import os
import re
import shutil
import tempfile
import threading
import time
from pathlib import Path

from jobboard import paths

import practice as pr

CLIPS = Path(tempfile.gettempdir()) / "job-board-speech"
PREPARED = paths.DATA / "audio"
KEEP = 200  # newest clips kept in the temp folder, a few tens of MB
PREPARED_LIMIT = 700_000_000  # bytes; a long prep doc is about 50 MB in one voice
LONGEST = 600  # characters in one sentence; the page sends them split
MOST = 4000  # sentences in one document
# Kokoro's better English voices; the first is the default. "a" is American, "b" British.
VOICES = [("af_heart", "Heart (US, female)"), ("af_bella", "Bella (US, female)"),
          ("am_michael", "Michael (US, male)"), ("am_fenrir", "Fenrir (US, male)"),
          ("bf_emma", "Emma (UK, female)"), ("bf_isabella", "Isabella (UK, female)"),
          ("bm_george", "George (UK, male)"), ("bm_fable", "Fable (UK, male)")]


def clip_name(text, voice):
    return hashlib.sha1(f"{voice}\0{text}".encode()).hexdigest() + ".wav"


class Job:
    def __init__(self, voice, texts, done):
        self.voice, self.todo, self.total, self.done = voice, texts, done + len(texts), done
        self.state, self.error = "queued", None
        self.spent, self.made, self.left = 0.0, 0, sum(map(len, texts))  # seconds, characters made, characters left

    def info(self):
        left = self.spent / self.made * self.left if self.made else None  # seconds, at the pace so far
        return {"state": self.state, "done": self.done, "total": self.total, "left": left, "error": self.error}


class Reader:
    def __init__(self, command=None, clips=None, port=0, prepared=None):
        self.voice, self.command = pr.Voice(command), command
        self.clips = Path(clips) if clips else CLIPS / str(port)
        beside = self.clips.with_name(self.clips.name + "-prepared") if clips else PREPARED
        self.root = Path(prepared) if prepared else beside
        self.folder = None  # inside root, one for each version of the voice script
        self.lock = threading.Lock()
        self.cleared = False
        self.jobs = {}  # (document, voice) -> Job, in the order they are worked on
        self.changed = threading.Condition()  # guards jobs and live
        self.live = 0  # sentences someone is waiting to hear
        self.worker = None
        self.closed = False

    def unavailable(self):
        """Why nothing can be spoken, or None."""
        if self.command:
            return None
        if not shutil.which("uv"):
            return "Read aloud needs uv, which isn't on PATH."
        models = pr.VOICE_SCRIPT.parent / "models"
        missing = [n for n in ("kokoro-v1.0.onnx", "voices-v1.0.bin") if not (models / n).is_file()]
        return f"Read aloud needs {' and '.join(missing)} in {models}." if missing else None

    def info(self):
        return {"voices": [{"id": i, "name": n} for i, n in VOICES], "problem": self.unavailable()}

    # ---- folders ----
    def prepared(self):
        """The folder for prepared clips. A changed voice script (a respelled word) starts a new one."""
        with self.lock:
            if self.folder is None:
                try:
                    version = hashlib.sha1(pr.VOICE_SCRIPT.read_bytes()).hexdigest()[:8]
                except OSError:
                    version = "0" * 8
                if self.root.is_dir():
                    for old in self.root.iterdir():
                        if old.is_dir() and re.fullmatch(r"[0-9a-f]{8}", old.name) and old.name != version:
                            shutil.rmtree(old, ignore_errors=True)
                self.folder = self.root / version
            return self.folder

    def temporary(self):
        with self.lock:
            if not self.cleared:  # clips from an earlier run may predate a change to the voice script
                shutil.rmtree(self.clips, ignore_errors=True)
                self.cleared = True
            self.clips.mkdir(parents=True, exist_ok=True)
        return self.clips

    def check_voice(self, voice):
        if voice not in {i for i, _ in VOICES}:
            raise ValueError("unknown voice")

    @staticmethod
    def check_text(text):
        if not isinstance(text, str) or not text.strip() or len(text) > LONGEST:
            raise ValueError(f"text must be 1 to {LONGEST} characters")

    # ---- reading ----
    def say(self, text, voice):
        """The clip's file name for these words, generating it if needed. ValueError for a bad request,
        practice.VoiceError when the voice can't run."""
        self.check_text(text)
        self.check_voice(voice)
        name = clip_name(text, voice)
        kept = self.prepared() / name
        if kept.is_file():
            self.touch(kept)
            return name
        problem = self.unavailable()
        if problem:
            raise pr.VoiceError(problem)
        path = self.temporary() / name
        if not path.is_file():
            with self.changed:
                self.live += 1
            try:
                self.voice.synth(text, voice, path)
            finally:
                with self.changed:
                    self.live -= 1
                    self.changed.notify_all()
            self.prune()
        return name

    @staticmethod
    def touch(path):
        try:
            os.utime(path)  # the least recently used go first when the folder is full
        except OSError:
            pass

    def prune(self):
        with self.lock:
            try:
                old = sorted(self.clips.glob("*.wav"), key=lambda p: p.stat().st_mtime_ns, reverse=True)[KEEP:]
                for path in old:
                    path.unlink(missing_ok=True)
            except OSError:
                pass  # a clip being played or removed; the next request tries again

    def clip(self, name):
        """The bytes of a generated clip, or None."""
        if not re.fullmatch(r"[0-9a-f]{40}\.wav", name):
            return None
        for folder in (self.prepared(), self.clips):
            try:
                return (folder / name).read_bytes()
            except OSError:
                pass
        return None

    # ---- preparing a document in advance ----
    def prepare(self, body):
        """{"action": "check" | "start" | "stop" | "status", "doc", "voice", "texts" (check and start)}.
        Returns {"state": "idle" | "queued" | "preparing" | "ready" | "failed", "done", "total", "left", "error"}."""
        if not isinstance(body, dict) or not isinstance(body.get("doc"), str) or len(body["doc"]) > 500:
            raise ValueError("bad request")
        action, voice = body.get("action"), body.get("voice")
        self.check_voice(voice)
        key = (body["doc"], voice)
        nothing = {"state": "idle", "done": 0, "total": 0, "left": None, "error": None}
        if action in ("status", "stop"):
            with self.changed:
                if action == "stop":
                    self.jobs.pop(key, None)
                    self.changed.notify_all()
                job = self.jobs.get(key)
                return job.info() if job else nothing
        if action not in ("check", "start"):
            raise ValueError("unknown action")
        texts = body.get("texts")
        if not isinstance(texts, list) or not 0 < len(texts) <= MOST:
            raise ValueError(f"texts must be a list of 1 to {MOST} sentences")
        for text in texts:
            self.check_text(text)
        texts = list(dict.fromkeys(texts))
        folder = self.prepared()
        todo = [t for t in texts if not (folder / clip_name(t, voice)).is_file()]
        done = len(texts) - len(todo)
        with self.changed:
            job = self.jobs.get(key)
            if job and (job.state != "failed" or action == "check"):
                return job.info()
            if not todo:
                self.jobs.pop(key, None)
                return {**nothing, "state": "ready", "done": done, "total": done}
            if action == "check":
                return {**nothing, "done": done, "total": len(texts)}
            problem = self.unavailable()
            if problem:
                raise pr.VoiceError(problem)
            self.jobs.pop(key, None)  # a failed one starts again, at the back
            job = self.jobs[key] = Job(voice, todo, done)
            if not self.worker:
                self.worker = threading.Thread(target=self.work, daemon=True)
                self.worker.start()
            return job.info()

    def work(self):
        while True:
            with self.changed:
                key, job = next(((k, j) for k, j in self.jobs.items() if j.state != "failed"), (None, None))
                if self.closed or not job:
                    self.worker = None
                    return
                job.state = "preparing"
            try:
                if self.generate(key, job):
                    with self.changed:
                        if self.jobs.get(key) is job:
                            del self.jobs[key]
                self.trim()
            except Exception as e:  # shown on the button; there is nowhere else to report it
                job.state, job.error = "failed", str(e) or type(e).__name__

    def generate(self, key, job):
        """True when every sentence of the job is there, False when it was stopped."""
        folder = self.prepared()
        folder.mkdir(parents=True, exist_ok=True)
        for text in job.todo:
            with self.changed:
                self.changed.wait_for(lambda: self.closed or not self.live or self.jobs.get(key) is not job)
                if self.closed or self.jobs.get(key) is not job:
                    return False
            name = clip_name(text, job.voice)
            path, heard = folder / name, self.clips / name
            began = time.monotonic()
            if not path.is_file():
                if self.cleared and heard.is_file():  # already generated while reading
                    shutil.copyfile(heard, path.with_suffix(".copy"))
                    os.replace(path.with_suffix(".copy"), path)
                else:
                    self.voice.synth(text, job.voice, path)
                    job.spent += time.monotonic() - began
                    job.made += len(text)
            job.done += 1
            job.left -= len(text)
        return True

    def trim(self):
        try:
            clips = sorted(((p, p.stat()) for p in self.prepared().glob("*.wav")),
                           key=lambda c: c[1].st_mtime_ns, reverse=True)
            total = 0
            for path, found in clips:
                total += found.st_size
                if total > PREPARED_LIMIT:
                    path.unlink(missing_ok=True)
        except OSError:
            pass

    def close(self):
        with self.changed:
            self.closed = True
            self.jobs.clear()
            self.changed.notify_all()
        self.voice.close()
