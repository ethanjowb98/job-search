"""The job board's server: a Python standard library web app over the tracker database.

    jobboard/core.py      database access, the Problem error, JSON files beside documents
    jobboard/model.py     lanes, drag rules, and which buttons each card shows
    jobboard/skills.py    the Claude tasks the board can start
    jobboard/server.py    HTTP routes and card changes
    jobboard/features/    one module per feature (interview, quiz, comments, speech, terminal, ...)

Importing the package makes its neighbours importable: tracker.py (job-search/app), the practice recorder
(job-search/interview-practice) and study_pdf.py (scripts/).
"""
import sys

from . import paths

for _folder in (paths.APP, paths.PRACTICE, paths.SCRIPTS):
    if str(_folder) not in sys.path:
        sys.path.append(str(_folder))
