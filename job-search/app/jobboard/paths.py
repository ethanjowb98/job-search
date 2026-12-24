"""Where everything is. Every module finds files through these, never from its own location."""
from pathlib import Path

import workspace

APP = Path(__file__).resolve().parent.parent  # job-search/app: the software
JOBS = workspace.root()                       # job-search/ (legacy) or workspaces/<name>/: resumes, prep docs, practice sessions
REPO = APP.parent.parent                           # business/: where Claude Code finds .claude/skills
DATA = JOBS / "db"                            # the data: jobs.db, tracker-dump.sql, remote.json, audio/
WEB = APP / "web"                             # what the browser loads
PRACTICE = APP.parent / "interview-practice"  # the practice recorder code (practice.py, remote_access.py); sessions live under JOBS
SCRIPTS = REPO / "scripts"                    # study_pdf.py
