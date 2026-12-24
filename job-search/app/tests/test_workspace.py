#!/usr/bin/env python3
"""Tests for workspace.py: which folder holds a person's search. Temp repo only. Run: python test_workspace.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))
import os
import sys
import tempfile
import unittest
from pathlib import Path

import workspace as w


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name)
        (self.repo / "job-search").mkdir()
        self._old = os.environ.pop("JOBSEARCH_WORKSPACE", None)

    def tearDown(self):
        os.environ.pop("JOBSEARCH_WORKSPACE", None)
        if self._old is not None:
            os.environ["JOBSEARCH_WORKSPACE"] = self._old
        self._tmp.cleanup()

    def test_legacy_when_unset(self):
        self.assertEqual(w.root(self.repo), self.repo / "job-search")
        self.assertIsNone(w.name(self.repo))

    def test_env_wins_over_active_file(self):
        w.create("alice", self.repo)
        w.create("bob", self.repo)
        w.set_active("bob", self.repo)
        os.environ["JOBSEARCH_WORKSPACE"] = "alice"
        self.assertEqual(w.root(self.repo), self.repo / "workspaces" / "alice")

    def test_active_file_used(self):
        w.create("bob", self.repo)
        w.set_active("bob", self.repo)
        self.assertEqual(w.name(self.repo), "bob")

    def test_missing_active_falls_back_with_warning(self):
        (self.repo / "workspaces").mkdir()
        (self.repo / "workspaces" / ".active").write_text("ghost")
        with self.assertWarns(UserWarning):
            self.assertEqual(w.root(self.repo), self.repo / "job-search")

    def test_create_makes_subfolders_and_rules_from_template(self):
        path = w.create("alice", self.repo)
        for sub in ("db", "data", "resume", "roles", "interview-prep", "interview-practice"):
            self.assertTrue((path / sub).is_dir(), sub)
        self.assertIn("TODO:", (path / "rules.md").read_text(encoding="utf-8"))
        self.assertEqual(w.list_all(self.repo), ["alice"])

    def test_create_rejects_bad_names(self):
        for bad in ("", "../x", "a/b", ".active", "A B", "x" * 41):
            with self.subTest(bad=bad), self.assertRaises(w.WorkspaceError):
                w.create(bad, self.repo)
        self.assertFalse((self.repo / "x").exists())

    def test_create_existing_raises(self):
        w.create("alice", self.repo)
        with self.assertRaises(w.WorkspaceError):
            w.create("alice", self.repo)

    def test_set_active_unknown_raises(self):
        with self.assertRaises(w.WorkspaceError):
            w.set_active("ghost", self.repo)

    def test_rules_filled(self):
        path = w.create("alice", self.repo)
        self.assertFalse(w.rules_filled(path / "rules.md"))
        (path / "rules.md").write_text("# Identity\nName: A\n", encoding="utf-8")
        self.assertTrue(w.rules_filled(path / "rules.md"))
        self.assertFalse(w.rules_filled(path / "missing.md"))

    def test_template_has_required_sections(self):
        text = (Path(w.__file__).parent / "rules_template.md").read_text(encoding="utf-8")
        for h in ("Identity", "Target", "Scope", "Comp", "Exclusions", "Exit and status", "Voice", "Browser",
                  "Standing preferences"):
            self.assertIn(f"# {h}", text)


class TrackerRoutingTest(unittest.TestCase):
    """tracker.py and the board's paths follow the workspace; with none set they stay where they were."""

    def run_py(self, code, **env):
        import subprocess
        e = {**os.environ, **env}
        e.pop("JOBSEARCH_WORKSPACE", None) if "JOBSEARCH_WORKSPACE" not in env else None
        return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=e,
                              cwd=Path(w.__file__).parent, encoding="utf-8")

    def test_legacy_paths_unchanged(self):
        out = self.run_py("import tracker as t; from jobboard import paths as p; print(t.STORE, p.JOBS, p.DATA)")
        job = Path(w.__file__).resolve().parents[1]
        self.assertEqual(out.stdout.split(), [str(job / "db"), str(job), str(job / "db")], out.stderr)

    def test_tracker_and_board_follow_workspace(self):
        name = "zz-test-" + str(os.getpid())
        path = w.create(name)
        try:
            out = self.run_py("import tracker as t; from jobboard import paths as p; print(t.STORE, t.DATA, p.JOBS, p.DATA)",
                              JOBSEARCH_WORKSPACE=name)
            self.assertEqual(out.stdout.split(), [str(path / "db"), str(path / "data"), str(path), str(path / "db")], out.stderr)
        finally:
            import shutil
            shutil.rmtree(path)


class WorkspaceCommandTest(unittest.TestCase):
    """tracker.py workspace new|list|use|root|rules, run against the real repo with a throwaway name."""

    def tracker(self, *args, **env):
        import subprocess
        e = {**os.environ, **env}
        e.pop("JOBSEARCH_WORKSPACE", None) if "JOBSEARCH_WORKSPACE" not in env else None
        return subprocess.run([sys.executable, str(Path(w.__file__).parent / "tracker.py"), "workspace", *args],
                              capture_output=True, text=True, env=e, encoding="utf-8")

    def test_new_list_use_root_rules_and_bad_name(self):
        import shutil
        name = "zz-cli-" + str(os.getpid())
        path = w.REPO / "workspaces" / name
        active = w.REPO / "workspaces" / ".active"
        before = active.read_text() if active.exists() else None
        try:
            self.assertEqual(self.tracker("new", name).returncode, 0)
            self.assertIn(name, self.tracker("list").stdout.split())
            self.assertEqual(self.tracker("use", name).returncode, 0)
            self.assertEqual(self.tracker("root").stdout.strip(), str(path))
            self.assertEqual(self.tracker("rules").stdout.strip(), str(path / "rules.md"))
            bad = self.tracker("new", "../x")
            self.assertNotEqual(bad.returncode, 0)
            self.assertIn("workspace name", bad.stderr)
            self.assertNotEqual(self.tracker("use", "ghost-" + name).returncode, 0)
        finally:
            shutil.rmtree(path, ignore_errors=True)
            if before is None:
                active.unlink(missing_ok=True)
            else:
                active.write_text(before)
            if not list((w.REPO / "workspaces").glob("*")):
                shutil.rmtree(w.REPO / "workspaces", ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
