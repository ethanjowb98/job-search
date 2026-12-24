#!/usr/bin/env python3
"""Tests for the board's workspace switcher. Temp repo; the restart is replaced. Run: python test_board_workspace.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import workspace as w
from jobboard import server as b
import test_board_comments as base


class Switcher(unittest.TestCase):
    write, req = base.Comments.write, base.Comments.req

    def setUp(self):
        base.Comments.setUp(self)
        self.repo = Path(tempfile.mkdtemp())
        self._old = os.environ.pop("JOBSEARCH_WORKSPACE", None)
        self.patches = [mock.patch.object(w, "REPO", self.repo), mock.patch.object(b, "restart"), mock.patch.object(b, "RESTART_DELAY", 0)]
        self.restart = [p.start() for p in self.patches][1]
        w.create("alice")
        w.create("bob")

    def tearDown(self):
        mock.patch.stopall()
        if self._old:
            os.environ["JOBSEARCH_WORKSPACE"] = self._old
        shutil.rmtree(self.repo, ignore_errors=True)
        base.Comments.tearDown(self)

    def test_lists_workspaces(self):
        self.assertEqual(self.req("/api/workspaces"), (200, {"active": None, "all": ["alice", "bob"]}))

    def test_switch_writes_active_and_restarts(self):
        os.environ["JOBSEARCH_WORKSPACE"] = "alice"  # the running board pins its own workspace; the reply must still name the new one
        self.assertEqual(self.req("/api/workspace", {"name": "bob"}), (200, {"active": "bob"}))
        self.assertEqual((w._dir(None) / ".active").read_text(), "bob")
        time.sleep(0.3)
        self.restart.assert_called_once()

    def test_unknown_or_bad_name_is_refused(self):
        for bad in ("ghost", "../x", ""):
            code, _ = self.req("/api/workspace", {"name": bad})
            self.assertEqual(code, 400, bad)
        self.restart.assert_not_called()

    def test_refused_while_claude_windows_are_running(self):
        with mock.patch.dict(b.RUNNING, {"a1": ("job-vet", object(), None)}), \
                mock.patch.object(b, "running", return_value={"a1": "job-vet"}):
            code, data = self.req("/api/workspace", {"name": "bob"})
        self.assertEqual(code, 409)
        self.assertIn("running", data["error"].lower())
        self.assertIsNone(w.name())

    def test_restart_environment_drops_the_pinned_workspace(self):
        with mock.patch.dict(os.environ, {"JOBSEARCH_WORKSPACE": "alice", "KEEP": "1"}):
            env = b.restart_env()
        self.assertNotIn("JOBSEARCH_WORKSPACE", env)
        self.assertEqual(env["KEEP"], "1")


if __name__ == "__main__":
    unittest.main()
