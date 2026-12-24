"""Dictation for posting asks: speech in, text out, on this laptop.

The page records the microphone and posts the audio. A worker process (dictate_worker.py) runs the Whisper
model the practice tools already downloaded, so the board itself stays standard-library only and starts fast.
The worker runs through uv, like interview-practice/analyze.py, so it gets the GPU libraries; without uv, or if
that fails, it runs on this Python (on the CPU when the GPU libraries are missing: slower).
The worker loads the model on the first dictation, keeps it loaded, and is stopped after IDLE_S without use.
The audio is written to a temporary file for the worker and deleted as soon as it is transcribed.
"""
import importlib.util
import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from jobboard import paths
from jobboard.core import Problem

MAX_BYTES = 20_000_000        # about 3 minutes of browser audio is well under 5 MB
IDLE_S = 600                  # the model is released after 10 minutes without a dictation
LOAD_S = 240                  # first use: loading the model onto the GPU
RUN_S = 180                   # one dictation's transcription
MODELS = paths.PRACTICE / "models" / "whisper"
WORKER = Path(__file__).with_name("dictate_worker.py")
SUFFIX = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3", "audio/wav": ".wav"}


class Dictation:
    def __init__(self, command=None, models=MODELS):
        self.command = command    # tests give a fake worker; None = this Python running dictate_worker.py
        self.models = models
        self.proc, self.lines, self.last, self.device = None, None, 0.0, None
        self.lock = threading.Lock()
        self._stop = threading.Event()
        threading.Thread(target=self._idle, daemon=True).start()

    def commands(self):
        """Ways to start the worker, best first."""
        if self.command:
            return [self.command]
        uv = shutil.which("uv")
        plain = [sys.executable, "-u", str(WORKER), str(self.models)]
        found = [[uv, "run", "--quiet", "--script", str(WORKER), str(self.models)]] if uv else []
        return found + ([plain] if importlib.util.find_spec("faster_whisper") else [])

    def unavailable(self):
        """Why dictation can't run here, or None when it can."""
        if self.command:
            return None
        if not self.commands():
            return "Dictation needs uv, or faster-whisper installed for this Python."
        if not shutil.which("ffmpeg"):
            return "Dictation needs ffmpeg on PATH."
        if not any(self.models.glob("models--*whisper-large-v3-turbo/snapshots/*")):
            return "Dictation needs the speech model: run interview-practice/analyze.py once to download it."
        return None

    def transcribe(self, audio, content_type=""):
        if not audio:
            raise Problem("No audio was recorded.")
        problem = self.unavailable()
        if problem:
            raise Problem(problem, 503)
        if not self.lock.acquire(blocking=False):
            raise Problem("Another dictation is being transcribed. Try again in a moment.", 409)
        path = None
        try:
            suffix = SUFFIX.get(content_type.split(";")[0].strip().lower(), ".webm")
            fd, path = tempfile.mkstemp(prefix="dictation-", suffix=suffix)
            with os.fdopen(fd, "wb") as f:
                f.write(audio)
            self._start()
            self.proc.stdin.write(json.dumps({"path": path}) + "\n")
            self.proc.stdin.flush()
            reply = self._read(RUN_S)
            if "error" in reply:
                raise OSError(reply["error"])
            return " ".join(str(reply.get("text") or "").split())
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass
            self.last = time.monotonic()
            self.lock.release()

    def _start(self):
        if self.proc and self.proc.poll() is None:
            return
        error = None
        for cmd in self.commands():
            try:
                self._open(cmd)
                ready = self._read(LOAD_S)
            except OSError as e:
                error = str(e)
                continue
            if "error" not in ready:
                self.device = ready.get("ready")
                return
            error = ready["error"]
            self.close()
        raise OSError(error or "couldn't start the speech model")

    def _open(self, cmd):
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     text=True, encoding="utf-8", creationflags=flags)
        self.lines = queue.Queue()
        out, lines = self.proc.stdout, self.lines

        def pump():
            for line in out:
                lines.put(line)
            lines.put(None)  # the worker ended
        threading.Thread(target=pump, daemon=True).start()

    def _read(self, timeout):
        """The worker's next answer. A worker that stops or doesn't answer in time is shut down."""
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = self.lines.get(timeout=max(0.1, deadline - time.monotonic()))
            except queue.Empty:
                self.close()
                raise OSError("the speech model didn't answer in time") from None
            if line is None:
                self.close()
                raise OSError("the speech model stopped")
            try:
                return json.loads(line)
            except ValueError:
                if time.monotonic() > deadline:  # noise on stdout from a library: skip it, within the time
                    self.close()
                    raise OSError("the speech model didn't answer in time") from None

    def _idle(self):
        while not self._stop.wait(30):
            if self.proc and self.proc.poll() is None and time.monotonic() - self.last > IDLE_S \
                    and self.lock.acquire(blocking=False):
                try:
                    self.close()
                finally:
                    self.lock.release()

    def close(self):
        proc, self.proc = self.proc, None
        if proc and proc.poll() is None:
            try:
                proc.stdin.close()
                proc.wait(5)
            except (OSError, subprocess.TimeoutExpired):
                proc.kill()
