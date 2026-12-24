"""Which folder holds a person's search. Stdlib only: tracker.py imports it without the jobboard package.

Order: env JOBSEARCH_WORKSPACE, then workspaces/.active, else the legacy layout (job-search/ itself)."""
import os
import re
import shutil
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
SUBFOLDERS = ("db", "data", "resume", "roles", "interview-prep", "interview-practice")


class WorkspaceError(Exception):
    pass


def _dir(repo):
    return Path(repo or REPO) / "workspaces"


def list_all(repo=None):
    d = _dir(repo)
    return sorted(p.name for p in d.iterdir() if p.is_dir() and NAME.match(p.name)) if d.is_dir() else []


def name(repo=None):
    """The active workspace, or None for the legacy layout."""
    chosen = os.environ.get("JOBSEARCH_WORKSPACE")
    source = "JOBSEARCH_WORKSPACE"
    if not chosen:
        f = _dir(repo) / ".active"
        chosen, source = (f.read_text(encoding="utf-8").strip() if f.is_file() else None), "workspaces/.active"
    if not chosen:
        return None
    if chosen not in list_all(repo):
        warnings.warn(f"{source} names workspace '{chosen}', which does not exist; using the legacy layout")
        return None
    return chosen


def root(repo=None):
    n = name(repo)
    return _dir(repo) / n if n else Path(repo or REPO) / "job-search"


def rules_path(repo=None):
    return root(repo) / "rules.md"


def rules_filled(path):
    p = Path(path)
    return p.is_file() and "TODO:" not in p.read_text(encoding="utf-8")


def create(new, repo=None):
    if not NAME.match(new or ""):
        raise WorkspaceError(f"workspace name must be 1-40 chars of a-z, 0-9, '-', starting with a letter or digit: {new!r}")
    path = _dir(repo) / new
    if path.exists():
        raise WorkspaceError(f"workspace '{new}' already exists")
    for sub in SUBFOLDERS:
        (path / sub).mkdir(parents=True)
    shutil.copy(Path(__file__).parent / "rules_template.md", path / "rules.md")
    return path


def set_active(new, repo=None):
    if new not in list_all(repo):
        raise WorkspaceError(f"no workspace named '{new}'")
    (_dir(repo) / ".active").write_text(new, encoding="utf-8")
