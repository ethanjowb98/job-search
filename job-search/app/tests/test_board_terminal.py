#!/usr/bin/env python3
"""Tests for the in-board terminal. No Claude is started. Run: python test_board_terminal.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import json
import os
import queue
import subprocess
import sys
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

from jobboard import server as b
from jobboard.features import notify as notify
from jobboard.features import terminal as bt
from test_board import PHONE, Board, phone_config
from test_tracker import run


class FakePty:
    """Behaves like pywinpty's PtyProcess; the test feeds its output."""

    def __init__(self, argv, cwd, env, size):
        self.argv, self.cwd, self.env, self.size = argv, cwd, env, size
        self.out = queue.Queue()
        self.written = []
        self.pid = None

    def read(self, n):
        item = self.out.get()
        if item is None:
            raise EOFError
        return item

    def write(self, data):
        self.written.append(data)

    def setwinsize(self, rows, cols):
        self.size = (rows, cols)

    def terminate(self, force=False):
        self.out.put(None)


def until(condition, seconds=5):
    end = time.time() + seconds
    while time.time() < end:
        if condition():
            return True
        time.sleep(0.01)
    return False


class Terminal(Board):
    def setUp(self):
        super().setUp()
        self.procs = []

        def spawn(*args):
            self.procs.append(FakePty(*args))
            return self.procs[-1]
        self.old_terms, b.TERMS = b.TERMS, bt.Manager(command=["claude"], spawn=spawn)
        run("update", self.app, "--status", "interview")

    def tearDown(self):
        b.TERMS.close_all()
        b.TERMS = self.old_terms
        b.RUNNING.clear()
        super().tearDown()

    def call(self, path, body=None, token=True, headers=None, raw=False):
        h = {"X-Board": "1", "Content-Type": "application/json"}
        if token:
            h["X-Term-Token"] = b.TOKEN
        h.update(headers or {})
        request = urllib.request.Request(self.base + path, headers=h,
                                         data=None if body is None else json.dumps(body).encode())
        try:
            response = urllib.request.urlopen(request, timeout=20)
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())
        if raw:
            return response.status, response
        with response:
            return response.status, json.loads(response.read())

    def start(self, skill="interview-practice"):
        code, data = self.call("/api/run", {"skill": skill, "kind": "a", "id": self.app, "where": "board"})
        self.assertEqual(code, 200, data)
        return data["terminal"], self.procs[-1]

    def test_skill_starts_inside_the_board(self):
        sid, proc = self.start()
        self.assertEqual(proc.argv[0], "claude")
        self.assertEqual(proc.argv[1], "--settings")
        self.assertTrue(proc.argv[-1].startswith("/interview-practice Acme "))
        self.assertEqual(proc.cwd, str(b.ROOT))
        self.assertEqual(proc.env["BOARD_NOTIFY_URL"], f"{self.base}/api/term/{sid}/state")
        self.assertNotIn("CLAUDECODE", proc.env)
        hooks = json.loads(Path(proc.argv[2]).read_text(encoding="utf-8"))["hooks"]
        self.assertIn("notify.py", hooks["Stop"][0]["hooks"][0]["command"])
        board = self.call("/api/board")[1]
        self.assertEqual(board["terms"], [{"id": sid, "key": f"a{self.app}", "title": "Acme · Practice",
                                           "state": "working", "alive": True}])
        self.assertEqual(board["running"], {f"a{self.app}": "interview-practice"})

    def test_a_session_started_from_the_phone_has_remote_control(self):
        phone_config(self, self.dir)
        code, data = self.call("/api/run", {"skill": "interview-practice", "kind": "a", "id": self.app,
                                            "where": "board"}, headers=PHONE)
        self.assertEqual(code, 200, data)
        proc = self.procs[-1]
        self.assertEqual(proc.argv[1:4], ["--remote-control", "Acme · Practice", "--settings"])
        self.assertTrue(proc.argv[-1].startswith("/interview-practice Acme "))
        self.assertEqual(proc.env["BOARD_NOTIFY_URL"], f"{self.base}/api/term/{data['terminal']}/state")
        self.assertTrue(self.call("/api/board", headers=PHONE)[1]["terms"][0]["phone"])

    def test_a_window_opened_from_the_phone_has_remote_control(self):
        phone_config(self, self.dir)
        opened = []
        with mock.patch.object(b.subprocess, "Popen", lambda argv, **k: opened.append(argv) or FakeWindow()), \
                mock.patch.object(b.shutil, "which", lambda name: "claude"):
            code, data = self.call("/api/run", {"skill": "interview-prep", "kind": "a", "id": self.app}, headers=PHONE)
        self.assertEqual(code, 200, data)
        self.assertEqual(opened[0][:3], ["claude", "--remote-control", "Acme · Prep"])

    def test_without_pywinpty_a_window_opens_instead(self):
        b.TERMS = bt.Manager(command=["claude"], spawn=None)
        old, bt.PtyProcess = bt.PtyProcess, None
        opened = []
        real_popen, b.subprocess.Popen = b.subprocess.Popen, lambda *a, **k: opened.append(a) or FakeWindow()
        try:
            code, data = self.call("/api/run", {"skill": "interview-prep", "kind": "a", "id": self.app, "where": "board"})
        finally:
            b.subprocess.Popen, bt.PtyProcess = real_popen, old
        self.assertEqual((code, data["terminal"]), (200, None))
        self.assertEqual(len(opened), 1)

    def test_terminal_requests_need_the_token(self):
        code, _ = self.call("/api/run", {"skill": "interview-prep", "kind": "a", "id": self.app, "where": "board"},
                            token=False)
        self.assertEqual((code, self.procs), (403, []))
        sid, proc = self.start()
        for action, body in (("input", {"data": "rm\r"}), ("resize", {"cols": 80, "rows": 24}), ("stop", {}),
                             ("close", {})):
            self.assertEqual(self.call(f"/api/term/{sid}/{action}", body, token=False)[0], 403, action)
            self.assertEqual(self.call(f"/api/term/{sid}/{action}", body, token=False,
                                       headers={"X-Term-Token": "guess"})[0], 403, action)
        self.assertEqual(self.call(f"/api/term/{sid}/stream", token=False)[0], 403)
        self.assertEqual(proc.written, [])
        self.assertTrue(b.TERMS.get(sid).alive)

    def test_other_sites_are_refused_even_with_the_token(self):
        sid, proc = self.start()
        for headers in ({"Origin": "https://evil.example"}, {"Origin": "http://127.0.0.1:1"},
                        {"Host": "evil.example"}, {"X-Board": "0"}):
            self.assertEqual(self.call(f"/api/term/{sid}/input", {"data": "x"}, headers=headers)[0], 403, headers)
        own = {"Origin": self.base}
        self.assertEqual(self.call(f"/api/term/{sid}/input", {"data": "y"}, headers=own)[0], 200)
        self.assertEqual(proc.written, ["y"])

    def test_page_carries_the_token_and_cannot_be_framed(self):
        with urllib.request.urlopen(self.base + "/") as r:
            page, headers = r.read().decode(), r.headers
        self.assertIn(f'content="{b.TOKEN}"', page)
        self.assertNotIn("__TERM_TOKEN__", page)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        self.assertEqual(headers["X-Frame-Options"], "DENY")
        for asset in ("/sessions.js", "/filters.js", "/vendor/xterm.js", "/vendor/xterm.css", "/vendor/addon-fit.js"):
            with urllib.request.urlopen(self.base + asset) as r:
                self.assertEqual(r.status, 200, asset)
        self.assertNotIn(b.TOKEN, json.dumps(self.call("/api/board")[1]))

    def test_input_resize_and_bad_requests(self):
        sid, proc = self.start()
        self.assertEqual(self.call(f"/api/term/{sid}/input", {"data": "hello\r"})[0], 200)
        self.assertEqual(proc.written, ["hello\r"])
        self.call(f"/api/term/{sid}/resize", {"cols": 9999, "rows": 1})
        self.assertEqual(proc.size, (5, 500))
        self.assertEqual(self.call(f"/api/term/{sid}/input", {"data": 5})[0], 400)
        self.assertEqual(self.call(f"/api/term/{sid}/resize", {"cols": "x", "rows": 1})[0], 400)
        self.assertEqual(self.call("/api/term/999/input", {"data": "x"})[0], 404)

    def lines(self, response, wanted):
        got = []
        while len(got) < wanted:
            line = json.loads(response.readline())
            if line:
                got.append(line)
        return got

    def test_stream_sends_new_output_and_marks_replays(self):
        sid, proc = self.start()
        proc.out.put("one")
        self.assertTrue(until(lambda: b.TERMS.get(sid).last == 1))
        _, first = self.call(f"/api/term/{sid}/stream", raw=True)
        self.assertEqual(self.lines(first, 1), [{"n": 1, "d": "one", "old": False}])
        proc.out.put("two ✓")
        self.assertEqual(self.lines(first, 1), [{"n": 2, "d": "two ✓", "old": False}])
        first.close()
        _, again = self.call(f"/api/term/{sid}/stream", raw=True)  # a reload replays, marked as old
        self.assertEqual([(x["n"], x["old"]) for x in self.lines(again, 2)], [(1, True), (2, True)])
        again.close()
        _, later = self.call(f"/api/term/{sid}/stream", raw=True, headers={"X-Term-From": "2"})
        proc.out.put("three")
        proc.out.put(None)  # Claude exits
        self.assertEqual(self.lines(later, 2), [{"n": 3, "d": "three", "old": False}, {"end": True}])
        later.close()

    def test_old_output_is_trimmed(self):
        session = bt.Session("1", "a1", "x", "k")
        old, bt.BUFFER_LIMIT = bt.BUFFER_LIMIT, 10
        try:
            for text in ("aaaaaa", "bbbbbb", "cc"):
                session.append(text)
        finally:
            bt.BUFFER_LIMIT = old
        self.assertEqual([c[1] for c in session.read_since(0, 0)[0]], ["bbbbbb", "cc"])

    def test_hook_reports_state_with_its_own_key_only(self):
        sid, proc = self.start()
        v1 = self.call("/api/version")[1]["version"]
        path = f"/api/term/{sid}/state"
        self.assertEqual(self.call(path, {"state": "waiting"}, token=False)[0], 403)
        self.assertEqual(self.call(path, {"state": "waiting"}, token=True)[0], 403)  # the page token isn't a hook key
        self.assertEqual(self.call(path, {"state": "waiting"}, token=False, headers={"X-Hook-Key": "no"})[0], 403)
        env = {**os.environ, **proc.env}
        hook = [sys.executable, str(bt.NOTIFY)]
        done = subprocess.run(hook + ["waiting"], input=b'{"tool_name":"AskUserQuestion"}', env=env,
                              capture_output=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, b""))  # silent: it must not steer Claude
        self.assertEqual(b.TERMS.get(sid).state, "waiting")
        self.assertNotEqual(v1, self.call("/api/version")[1]["version"])
        self.call(f"/api/term/{sid}/input", {"data": "1"})
        self.assertEqual(b.TERMS.get(sid).state, "waiting")  # not sent yet
        self.call(f"/api/term/{sid}/input", {"data": "\r"})
        self.assertEqual(b.TERMS.get(sid).state, "working")
        subprocess.run(hook + ["idle"], input=b"not json", env=env, timeout=30, check=True)
        self.assertEqual(b.TERMS.get(sid).state, "idle")
        env["BOARD_NOTIFY_URL"] = "http://127.0.0.1:9/gone"
        self.assertEqual(subprocess.run(hook + ["idle"], input=b"{}", env=env, timeout=30).returncode, 0)

    def test_only_permission_notifications_mean_blocked(self):
        self.assertEqual(notify.state_for("notification", {"message": "Claude needs your permission to use Bash"}), "waiting")
        self.assertEqual(notify.state_for("notification", {"notification_type": "permission_prompt"}), "waiting")
        self.assertIsNone(notify.state_for("notification", {"message": "Claude is waiting for your input"}))
        self.assertEqual(notify.state_for("idle", {}), "idle")

    def test_stop_then_close(self):
        sid, proc = self.start()
        key = f"a{self.app}"
        self.assertEqual(self.call("/api/board")[1]["running"], {key: "interview-practice"})
        self.assertEqual(self.call(f"/api/term/{sid}/stop", {})[0], 200)
        board = self.call("/api/board")[1]
        self.assertEqual((board["running"], board["terms"][0]["state"]), ({}, "ended"))
        self.assertFalse(Path(proc.argv[2]).exists())  # the hook settings file is removed
        self.assertEqual(self.call(f"/api/term/{sid}/input", {"data": "x"})[0], 409)
        self.assertEqual(self.call(f"/api/term/{sid}/close", {})[0], 200)
        self.assertEqual(self.call("/api/board")[1]["terms"], [])

    def test_session_limit(self):
        old, bt.MAX_RUNNING = bt.MAX_RUNNING, 1
        try:
            self.start()
            code, data = self.call("/api/run", {"skill": "job-search", "kind": "g", "id": 0, "where": "board"})
        finally:
            bt.MAX_RUNNING = old
        self.assertEqual(code, 400)
        self.assertIn("already running", data["error"])
        self.assertEqual(len(self.procs), 1)


class FakeWindow:
    def poll(self):
        return None


@unittest.skipUnless(sys.platform == "win32" and bt.PtyProcess, "needs Windows and pywinpty")
class RealPty(unittest.TestCase):
    """A real pseudo-terminal, running Python in place of Claude."""

    def test_arguments_input_and_exit(self):
        child = ("import sys, json; print('ARGS ' + json.dumps(sys.argv[3:])); "
                 "print('GOT ' + input('? ')); print('tty', sys.stdout.isatty())")
        manager = bt.Manager(command=[sys.executable, "-c", child])
        prompt = '/interview-practice Acme  (tracker ID [1]: save "tracker_id": 1 & more; 100% | done)'
        session = manager.start("a1", "x", prompt, Path(__file__).parent, "http://127.0.0.1:1", size=(30, 300))
        text = lambda: "".join(c[1] for c in session.read_since(0, 0)[0])  # noqa: E731
        try:
            self.assertTrue(until(lambda: "ARGS" in text() and "? " in text().split("ARGS", 1)[1], 20), text())
            self.assertIn(json.dumps([prompt])[2:60], text())
            session.write("héllo\r")
            self.assertTrue(until(lambda: not session.alive, 20), text())
            self.assertIn("GOT héllo", text())
            self.assertIn("tty True", text())
        finally:
            manager.close_all()

    def test_stop_ends_the_whole_process_tree(self):
        child = ("import subprocess, sys, time; p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
                 " print('CHILD', p.pid, 'END', flush=True); time.sleep(60)")
        manager = bt.Manager(command=[sys.executable, "-c", child])
        session = manager.start("a1", "x", "prompt", Path(__file__).parent, "http://127.0.0.1:1")
        text = lambda: "".join(c[1] for c in session.read_since(0, 0)[0])  # noqa: E731
        try:
            self.assertTrue(until(lambda: "END" in text(), 20), text())
            pid = text().split("CHILD ")[1].split()[0]
            session.stop()
            alive = lambda: pid in subprocess.run(["tasklist", "/FI", f"PID eq {pid}"], capture_output=True, text=True).stdout  # noqa: E731
            self.assertTrue(until(lambda: not alive(), 15))
        finally:
            manager.close_all()


def load_tests(loader, tests, pattern):
    suite = unittest.TestSuite()
    own = [n for n in loader.getTestCaseNames(Terminal) if n not in loader.getTestCaseNames(Board)]
    suite.addTests(Terminal(n) for n in own)
    suite.addTests(loader.loadTestsFromTestCase(RealPty))
    return suite


if __name__ == "__main__":
    unittest.main()
