"""Claude Code inside the job board: each session is `claude <prompt>` running in a Windows
pseudo-terminal (pywinpty), whose output the page shows with xterm.js. Without pywinpty the board
opens separate terminal windows instead.

Claude Code hooks, passed to each session with --settings, report when it is working, needs an
answer, or has finished its turn (features/notify.py posts that back to the board).

Typing into a session can run commands on this machine, so every terminal request needs the secret
token that board.py creates at start-up and embeds only in its own page.
"""
import collections
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

try:
    from winpty import PtyProcess
except ImportError:  # python -m pip install pywinpty
    PtyProcess = None

HERE = Path(__file__).resolve().parent
NOTIFY = HERE / "notify.py"  # the hook script, run by path
MAX_RUNNING = 8
BUFFER_LIMIT = 2_000_000  # characters of output kept per session, replayed when the page reconnects
STATES = ("working", "waiting", "idle")  # plus "ended"
DEVICE_QUERY, DEVICE_REPLY = "\x1b[c", "\x1b[?1;2c"  # "what terminal are you?" / "a VT100 with colour"
# Set by a parent Claude Code session; a board started from one must not pass them on.
PARENT_SESSION_VARS = {"CLAUDECODE", "CLAUDE_PID", "CLAUDE_AGENT_SDK_VERSION"} | {
    "CLAUDE_CODE_" + name for name in (
        "CHILD_NOTES_DIR", "CHILD_SESSION", "EMIT_STARTUP_TIMING", "ENABLE_SDK_FILE_CHECKPOINTING", "ENABLE_TASKS",
        "ENTRYPOINT", "MESSAGING_SOCKET", "MESSAGING_TOKEN", "QUESTION_PREVIEW_FORMAT", "SESSION_ATTENDED",
        "SESSION_ID", "SSE_PORT", "STARTUP_FAILURE_RESULTS")}


class TerminalError(Exception):
    pass


def hook_settings(python=sys.executable, notify=NOTIFY):
    """Settings that make a session report its state. Hooks add to the user's own; they decide nothing."""
    def run(state, matcher=None):
        command = f'"{Path(python).as_posix()}" "{Path(notify).as_posix()}" {state}'
        entry = {"hooks": [{"type": "command", "command": command, "timeout": 5}]}
        if matcher:
            entry["matcher"] = matcher
        return [entry]

    return {"hooks": {"UserPromptSubmit": run("working"),
                      "PreToolUse": run("waiting", "AskUserQuestion|ExitPlanMode"),
                      "PostToolUse": run("working", "*"),
                      "Notification": run("notification"),
                      "Stop": run("idle")}}


class Session:
    def __init__(self, sid, key, title, hook_key):
        self.id, self.key, self.title, self.hook_key = sid, key, title, hook_key
        self.proc = None
        self.state = "working"
        self.alive = True
        self.phone = False  # Remote Control is on: it can be answered in the Claude app
        self.chunks = collections.deque()  # (number, text)
        self.size = 0
        self.last = 0       # number of the newest chunk
        self.delivered = 0  # newest chunk any page has received: older ones are replays
        self.cond = threading.Condition()
        self.settings_file = None

    # -- output
    def attach(self, proc):
        self.proc = proc
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        greeted = False
        try:
            while True:
                data = self.proc.read(65536)
                # Windows' pseudo-terminal first asks the terminal to identify itself and holds the program
                # back until it hears. Answer here, so a session never waits for a page to be watching.
                if not greeted and DEVICE_QUERY in data:
                    greeted = True
                    self.proc.write(DEVICE_REPLY)
                    data = data.replace(DEVICE_QUERY, "", 1)  # or the page would answer a second time
                if data:
                    self.append(data)
        except (EOFError, OSError, ValueError):
            pass
        finally:
            self.end()

    def append(self, text):
        with self.cond:
            self.last += 1
            self.chunks.append((self.last, text))
            self.size += len(text)
            while self.size > BUFFER_LIMIT and len(self.chunks) > 1:
                self.size -= len(self.chunks.popleft()[1])
            self.cond.notify_all()

    def end(self):
        with self.cond:
            self.alive = False
            settings, self.settings_file = self.settings_file, None  # one caller removes it
            self.cond.notify_all()
        if settings:
            try:
                Path(settings).unlink(missing_ok=True)
            except OSError:
                pass  # still held by the closing process; it is in the temp folder

    def read_since(self, number, timeout):
        """(chunks newer than `number`, still running). Waits up to `timeout` seconds for output."""
        with self.cond:
            if self.last <= number and self.alive:
                self.cond.wait(timeout)
            return [c for c in self.chunks if c[0] > number], self.alive

    # -- input and control
    def write(self, data):
        if not self.alive:
            raise TerminalError("This session has ended.")
        try:
            self.proc.write(data)
        except (EOFError, OSError):
            raise TerminalError("This session has ended.")
        if "\r" in data and self.state != "working":
            self.state = "working"  # an answer was sent; the hooks correct this if not

    def resize(self, cols, rows):
        if self.alive:
            try:
                self.proc.setwinsize(max(5, min(rows, 200)), max(20, min(cols, 500)))
            except (EOFError, OSError):
                pass

    def stop(self):
        """Ends Claude and everything it started (a practice server, say)."""
        if not self.alive:
            return
        pid = getattr(self.proc, "pid", None)
        if pid and sys.platform == "win32":
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        try:
            self.proc.terminate(force=True)
        except (EOFError, OSError):
            pass
        self.end()

    def poll(self):
        """None while running, like subprocess.Popen: the board uses it to release the card."""
        return None if self.alive else 0

    def summary(self):
        return {"id": self.id, "key": self.key, "title": self.title,
                "state": self.state if self.alive else "ended", "alive": self.alive,
                **({"phone": True} if self.phone else {})}


class Manager:
    def __init__(self, command=None, spawn=None):
        """command: argv before the board's own arguments (default: the claude CLI).
        spawn(argv, cwd, env, dimensions): starts the process in a pseudo-terminal."""
        self.command = command
        self.spawn = spawn
        self.sessions = {}
        self.lock = threading.Lock()
        self.counter = 0

    def _command(self):
        if self.command:
            return self.command
        exe = shutil.which("claude")
        return [exe] if exe else None

    @property
    def available(self):
        return bool((self.spawn or PtyProcess) and self._command())

    def start(self, key, title, prompt, cwd, board_url, size=(30, 120), remote_control=False):
        if not self.available:
            raise TerminalError("The in-board terminal needs pywinpty and the claude CLI.")
        with self.lock:
            if sum(s.alive for s in self.sessions.values()) >= MAX_RUNNING:
                raise TerminalError(f"{MAX_RUNNING} sessions are already running. Stop one first.")
            self.counter += 1
            session = Session(str(self.counter), key, title, secrets.token_urlsafe(24))
            handle, session.settings_file = tempfile.mkstemp(prefix="board-hooks-", suffix=".json")
            with os.fdopen(handle, "w", encoding="utf-8") as f:
                json.dump(hook_settings(), f)
            env = {k: v for k, v in os.environ.items() if k.upper() not in PARENT_SESSION_VARS}
            env.update(TERM="xterm-256color", COLORTERM="truecolor",
                       BOARD_NOTIFY_URL=f"{board_url}/api/term/{session.id}/state",
                       BOARD_NOTIFY_KEY=session.hook_key)
            session.phone = remote_control
            control = ["--remote-control", title] if remote_control else []
            argv = self._command() + control + ["--settings", session.settings_file, prompt]
            spawn = self.spawn or (lambda a, c, e, d: PtyProcess.spawn(a, cwd=c, env=e, dimensions=d))
            try:
                proc = spawn(argv, str(cwd), env, size)
            except Exception as e:
                Path(session.settings_file).unlink(missing_ok=True)
                raise TerminalError(f"Couldn't start Claude: {e}")
            self.sessions[session.id] = session
        session.attach(proc)
        return session

    def get(self, sid):
        return self.sessions.get(sid)

    def list(self):
        return [s.summary() for s in list(self.sessions.values())]

    def fingerprint(self):
        return repr([(s["id"], s["state"]) for s in self.list()])

    def set_state(self, sid, hook_key, state):
        session = self.get(sid)
        if not session or not secrets.compare_digest(session.hook_key.encode(), (hook_key or "").encode()):
            return False
        if state in STATES:
            session.state = state
        return True

    def close(self, sid):
        """Stops a session if needed and removes its tab."""
        with self.lock:
            session = self.sessions.pop(sid, None)
        if session:
            session.stop()
        return bool(session)

    def close_all(self):
        for sid in list(self.sessions):
            self.close(sid)
