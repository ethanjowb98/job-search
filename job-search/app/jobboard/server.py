#!/usr/bin/env python3
"""Kanban board for the job-search tracker. Python standard library only.

Run from anywhere:  python job-search/app/board.py            (opens http://127.0.0.1:8765)
                    python job-search/app/board.py --port 9000 --no-open

Two-way sync:
  * Board -> DB: every change goes through tracker.py's own `update` / `close` / `event`
    commands, so the status change is logged in events and the dump + views are re-exported.
  * DB -> board: the page polls /api/version every 2 s. The version is a fingerprint of the
    data, so a change made by tracker.py, a skill, or a SQLite tool shows up within seconds.

Listens on 127.0.0.1 only. Writes require the X-Board header (blocks cross-site form posts)
and a localhost Host header (blocks DNS rebinding), or, once phone access is set up, this machine's
Tailscale address and your Tailscale login (interview-practice/remote_access.py).

The practice page (camera, mic, interviewer voice) is served here too, at /practice/<session>/
(features/practice_host.py). A practice recording can be deleted, or its questions recorded again, from the
card's panel.
Passages of a document in the reading window can be commented on (features/comments.py), with answers and
follow-ups from Claude run read-only in the background (features/answers.py), and documents read aloud
(features/speech.py). Passages can be highlighted (features/highlights.py), and each document marked to read,
reading or read (features/reading.py).

Skill buttons run Claude inside the board (features/terminal.py) or in a separate window. Everything
that reaches a terminal also needs the token created at start-up and embedded in the board's page.
"""
import argparse
import contextlib
import gzip
import hashlib
import io
import json
from datetime import datetime
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

from jobboard import paths  # noqa: E402  (importing jobboard puts tracker, practice and study_pdf on the path)
import tracker as t  # noqa: E402
import workspace  # noqa: E402
from jobboard.core import Problem, db, one  # noqa: E402
from jobboard import model as bm  # noqa: E402
from jobboard import skills as sk  # noqa: E402
from jobboard.features import interview as iv  # noqa: E402
from jobboard.features import comments as bc  # noqa: E402
from jobboard.features import answers as ba  # noqa: E402
from jobboard.features import quiz as bq  # noqa: E402
from jobboard.features import reading as br  # noqa: E402
from jobboard.features import highlights as bh  # noqa: E402
from jobboard.features import studio as bv  # noqa: E402
from jobboard.features import terminal as bt  # noqa: E402
from jobboard.features import dictate as bd  # noqa: E402
from jobboard.features import practice_host as bp  # noqa: E402
import practice as pr  # noqa: E402
import remote_access as ra  # noqa: E402
from jobboard.features import speech as bs  # noqa: E402
from jobboard.features import profile as bpf  # noqa: E402

WEB = paths.WEB
PAGE = WEB / "board.html"
QUIZ_PAGE = WEB / "quiz.html"
PROFILE_PAGE = WEB / "profile.html"
READER = WEB / "reader.html"  # the reading window, put into both pages
TOKEN = secrets.token_urlsafe(32)  # new at every start
TERMS = bt.Manager()
SPEECH = bs.Reader()
ANSWERS = ba.Answers()
DICTATION = bd.Dictation()
PRACTICE = bp.Host()
pr.SESSIONS = iv.sessions_root()  # the recorder code is shared; each workspace keeps its own sessions
PRACTICE_PAGE = paths.PRACTICE / "practice.html"
PROMPTER = paths.PRACTICE / "prompter.js"
# Files the page loads besides itself: the address the page asks for -> the file. Scripts are web/js/<name>.js.
ASSETS = {**{f"{name}.js": WEB / "js" / f"{name}.js"
             for name in ("core", "app", "sessions", "filters", "comments", "speech", "focus", "reader", "studio", "profile")},
          "reader.css": WEB / "css" / "reader.css",
          "profile.css": WEB / "css" / "profile.css",
          "design.css": paths.APP / "design" / "design.css",
          "tokens.css": WEB / "css" / "tokens.css",
          "vendor/xterm.js": WEB / "vendor" / "xterm" / "xterm.js",
          "vendor/xterm.css": WEB / "vendor" / "xterm" / "xterm.css",
          "vendor/addon-fit.js": WEB / "vendor" / "xterm" / "addon-fit.js"}
PAGE_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
                               "'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                               "base-uri 'none'",
    "X-Frame-Options": "DENY"}
def html_page(path):
    """A page as served: its file, with the reading window put where it asks for it."""
    return path.read_bytes().replace(b"<!--reader-->", READER.read_bytes())


# Shortlist rows on the board: waiting to be vetted, or vetted but not yet tailored into an application.
# Once tailored, a row links to an application and shows as that application's card instead.
SHORTLIST_STATUSES = bm.SHORTLIST_STATUSES
SHORTLIST_SQL = """
SELECT s.id, w.sweep_date, w.name AS sweep, s.section, s.company, s.role, s.location, s.url, s.comp,
       s.note, s.status
FROM shortlist s JOIN sweeps w ON w.id = s.sweep_id
WHERE s.application_id IS NULL
  AND (lower(s.status) LIKE 'to vet%' OR lower(s.status) = 'vetted'
       OR lower(s.status) LIKE 'skipped%')"""


# Locations are free text, mostly a city ("Makati, on-site"). The board adds the country when the text
# doesn't already name one. Keys are matched as whole words, case-insensitive.
CITY_COUNTRY = {
    "Philippines": ["Metro Manila", "Manila", "NCR", "Makati", "Taguig", "Bonifacio", "BGC", "Ortigas", "Pasig",
                    "Mandaluyong", "Quezon City", "QC", "Eastwood", "Pasay", "Pateros", "Muntinlupa", "Muntinglupa",
                    "Alabang", "Cebu", "Lapu-Lapu", "Mactan", "Mandaue", "Davao", "Lucena", "Bacoor", "Cavite",
                    "Santa Rosa", "Laguna", "Iloilo", "Bacolod", "Cagayan de Oro", "Baguio", "Clark", "Paranaque",
                    "Parañaque", "Las Pinas", "Las Piñas", "Marikina", "Caloocan", "San Juan"],
    "UAE": ["Dubai", "Abu Dhabi", "Sharjah"],
    "Saudi Arabia": ["Riyadh", "Jeddah", "Mecca", "Dammam"],
    "Qatar": ["Doha"],
    "Malaysia": ["Kuala Lumpur", "Petaling Jaya", "Subang Jaya", "Cyberjaya", "Penang"],
    "Cyprus": ["Limassol", "Nicosia", "Larnaca"],
    "Germany": ["Munich", "Berlin", "Hamburg", "Frankfurt"],
    "Spain": ["Madrid", "Barcelona"],
    "Portugal": ["Lisbon", "Porto"],
    "Finland": ["Helsinki"],
    "Poland": ["Gdańsk", "Gdansk", "Kraków", "Krakow", "Warsaw", "Wrocław", "Wroclaw"],
    "Netherlands": ["Eindhoven", "Amsterdam", "Rotterdam", "Utrecht"],
    "Denmark": ["Copenhagen"],
    "Thailand": ["Chiang Mai", "Bangkok"],
    "New Zealand": ["Auckland", "Napier", "Wellington", "Christchurch"],
    "Lithuania": ["Vilnius", "Kaunas"],
    "Indonesia": ["Jakarta"],
    "Australia": ["Sydney", "Melbourne", "Brisbane", "Perth"],
    "UK": ["London", "Manchester"],
    "Japan": ["Tokyo", "Osaka"],
    "Vietnam": ["Ho Chi Minh", "Hanoi"],
    "India": ["Bangalore", "Bengaluru", "Hyderabad", "Pune"],
}
# Text that already names a country (or a city-state), so nothing is added. Value = name used in the filter.
COUNTRY_NAMES = {c: c for c in [
    "Philippines", "Singapore", "Hong Kong", "Malaysia", "UAE", "Saudi Arabia", "Qatar", "Cyprus", "Germany", "Spain",
    "Portugal", "Finland", "Poland", "Netherlands", "Denmark", "Thailand", "New Zealand", "Lithuania", "Indonesia",
    "Luxembourg", "Australia", "UK", "Japan", "Vietnam", "India", "Mexico", "USA", "Canada", "Ireland", "Brazil"]}
COUNTRY_NAMES.update({"PH": "Philippines", "MY": "Malaysia", "United Kingdom": "UK"})
_word = lambda w: r"(?<![\w-])" + re.escape(w) + r"(?!\w)"
_NAMED = [(re.compile(_word(alias), re.I if len(alias) > 3 else 0), country) for alias, country in COUNTRY_NAMES.items()]
_CITY = [(re.compile(_word(city), re.I), country) for country, cities in CITY_COUNTRY.items() for city in cities]


def _matches(loc, table):
    found = []
    for rx, country in table:
        if country not in found and rx.search(loc):
            found.append(country)
    return found


def location_country(loc):
    """Country to show next to a location, or None when the text already names one or no city is known."""
    if not loc or _matches(loc, _NAMED):
        return None
    return " / ".join(_matches(loc, _CITY)) or None


def location_countries(loc):
    """Every country a location points at, named or from its city (for the board's Location filter)."""
    if not loc:
        return []
    named = _matches(loc, _NAMED)
    return named + [c for c in _matches(loc, _CITY) if c not in named]


# Work setup, read from the same free text. A row can mention more than one ("Remote, periodic Makati onsite").
SETUPS = [("remote", r"remote|wfh|work from home|anywhere|worldwide"), ("hybrid", r"hybrid"),
          ("on-site", r"on-?site|office")]
_SETUP = [(name, re.compile(r"\b(?:" + rx + ")", re.I)) for name, rx in SETUPS]


def work_setup(loc):
    found = [name for name, rx in _SETUP if loc and rx.search(loc)]
    if "hybrid" in found and "on-site" in found:  # "hybrid 3 days onsite" is hybrid
        found.remove("on-site")
    return found


def add_place(d):
    """Adds country (chip suffix), countries and setup (filters) to a board row that has a location."""
    loc = d.get("location")
    d["country"] = location_country(loc)
    d["countries"] = location_countries(loc)
    d["setup"] = work_setup(loc)
    return d


def shortlist_row(r):
    d = dict(r)
    st = (d["status"] or "").lower()
    d["lane"] = "vetted" if st == "vetted" else "skipped" if st.startswith("skipped") else "to_vet"
    add_place(d)
    d["fit_score"] = t.fit_score(d["note"])
    m = re.match(r"\s*(APPLY WITH CAVEATS|APPLY|SKIP)\b", d["note"] or "")
    d["verdict"] = m.group(1) if m else None
    return d
WRITE_LOCK = threading.Lock()
ROOT = paths.REPO  # business/: where Claude Code finds .claude/skills
SKILLS = {k: skill.label for k, skill in sk.SKILLS.items()}  # labels, for anything that only needs a name
INTERVIEW_SKILLS = sk.INTERVIEW_SKILLS
PRE_APPLY = bm.PRE_APPLY
RESTART_DELAY = 0.5  # seconds, so the switch reply reaches the page first
SERVER = None  # the listening server, so restart() can free its port
RUNNING = {}  # "s230" / "a66" -> (skill, Popen, card state at launch) for Claude windows opened from the board
RUN_ASK = {}  # card key -> the ask a running "Polish answer" works on, so only that field shows Claude working
RUN_LOCK = threading.Lock()
PRACTICE_LOCK = threading.Lock()  # one new take at a time


def card_state(key, skill=None):
    """What a skill changes when it finishes: status (+ linked application for shortlist rows), or for the
    interview skills the document, recording or review they produce, and for a study pack's quiz the quiz.
    None for board-wide."""
    kind, item_id = key[0], int(key[1:])
    if kind == "l":
        found = iv.pack(item_id)
        return (iv.mtime(found[0] / iv.QUIZ),) if found else None
    if kind == "r":  # a Recorder script: its words, or its takes' reviews
        script = bv.get(item_id)
        if not script:
            return None
        if skill == "studio-review":
            return tuple((s["id"], iv.mtime(iv.JOBS / s["review"]) if s["review"] else 0) for s in bv.takes(item_id))
        return (script.get("text"),)
    if kind not in ("s", "a"):
        return None
    if skill in INTERVIEW_SKILLS:
        app = application(item_id)
        return iv.artifacts(skill, app) if app else None
    with db() as conn:
        sql = ("SELECT status, application_id FROM shortlist WHERE id = ?" if kind == "s"
               else "SELECT status FROM applications WHERE id = ?")
        row = conn.execute(sql, (item_id,)).fetchone()
        return tuple(row) if row else None


def application(app_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        return dict(row) if row else None


def running():
    """Cards with a Claude window still working on them. A card is released when its window closes, or when
    its status changes (the skill did its job), so a window left open doesn't hide the card's next step."""
    with RUN_LOCK:
        for key in [k for k, (skill, proc, state) in RUNNING.items()
                    if proc.poll() is not None or (state is not None and card_state(k, skill) != state)]:
            del RUNNING[key]
        return {k: skill for k, (skill, _, _) in RUNNING.items()}


def running_asks():
    """Card key -> id of the ask its running answer polish works on."""
    now = running()
    return {k: v for k, v in RUN_ASK.items() if now.get(k) == "ask-answer"}


quiz_requests_wanted = sk.quiz_requests_wanted
session_title = sk.session_title
video_state = sk.video_state


def skill_prompt(skill, kind, item_id, question=None):
    """The prompt for a skill on a card, or None when it can't run there (board_skills)."""
    return sk.prompt(skill, kind, item_id, question)


def launch(skill, kind, item_id, opener=None, board_url=None, remote=False, question=None):
    """Start Claude Code interactively on the skill: inside the board when board_url is given, otherwise in
    a new terminal window. `remote`: asked from the phone, so Remote Control is on and the session can be
    answered in the Claude app. Returns (ok, message)."""
    if skill not in SKILLS or kind not in ("s", "a", "g", "l", "r") or (skill == "ask" and kind not in ("s", "a")):
        return False, "Unknown skill or card type."
    key = f"{kind}{item_id}"
    if key in running():
        return False, "A Claude window is already open for this card."
    prompt = skill_prompt(skill, kind, item_id, question)
    if not prompt:
        return False, "Type a question first." if skill == "ask" and question is not None and not question.strip() else "No such card."
    if opener is None and board_url:
        opener = lambda: TERMS.start(key, session_title(skill, kind, item_id), prompt, ROOT, board_url,  # noqa: E731
                                     remote_control=remote)
    if opener is None:
        exe = shutil.which("claude")
        if not exe:
            return False, "Claude Code CLI ('claude') isn't on PATH."
        flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
        env = {k: v for k, v in os.environ.items() if k.upper() not in bt.PARENT_SESSION_VARS}
        quiet = None
        if hasattr(subprocess, "STARTUPINFO"):  # Windows: the window opens minimized and doesn't take focus
            quiet = subprocess.STARTUPINFO(dwFlags=subprocess.STARTF_USESHOWWINDOW, wShowWindow=7)  # SW_SHOWMINNOACTIVE
        control = ["--remote-control", session_title(skill, kind, item_id)] if remote else []
        opener = lambda: subprocess.Popen([exe, *control, prompt], cwd=ROOT, creationflags=flags,  # noqa: E731
                                          env=env, startupinfo=quiet)
    state = card_state(key, skill)
    with RUN_LOCK:
        try:
            RUNNING[key] = (skill, opener(), state)
            if skill == "ask-answer" and str(question or "").isdigit():
                RUN_ASK[key] = int(question)
            else:
                RUN_ASK.pop(key, None)
        except bt.TerminalError as e:
            return False, str(e)
    return True, prompt


def retry_practice(folder, remote=False, port=None):
    """Opens the practice page to record a session's questions again. Returns its address.
    `remote`: for the phone, so nothing opens on this machine and the address is the phone's."""
    with PRACTICE_LOCK:
        target = pr.retake(folder)
        return show_practice(target, remote, port)


def show_practice(target, remote=False, port=None):
    """The practice page for session folder `target`, on this board: opened in Chrome here, or for the phone
    only its address (a tab the phone opens after waiting would be blocked). Returns the address."""
    if remote:
        root = ra.url()
        if not root:
            raise OSError("phone access isn't set up")
        return root + bp.path(target.name)
    url = f"http://127.0.0.1:{port or 8765}/" + bp.path(target.name)
    pr.open_page(url)
    return url


def delete_practice(folder):
    """Deletes a session's recording. A reviewed session keeps its report and score; otherwise (or when
    only those are left) the whole session goes. Returns (ok, message)."""
    for key, skill in running().items():
        if skill == "studio-review" and any(s["id"] == folder.name for s in bv.takes(int(key[1:]))):
            return False, "A review is running for this script. Let it finish, or stop it first."
        if skill == "interview-review":
            app = application(int(key[1:]))
            if app and any(s["id"] == folder.name for s in iv.sessions_for(app)):
                return False, "A review is running for this card. Let it finish, or stop it first."
    if pr.busy_recording(folder):
        return False, "This session is still being recorded or converted. Try again in a couple of minutes."
    keep_review = (folder / "review.md").is_file() and pr.has_recording(folder)
    try:
        (pr.delete_recording if keep_review else pr.delete_session)(folder)
    except pr.DeleteError as e:
        return False, str(e)
    if not keep_review:
        PRACTICE.forget(folder.name)
    return True, f"{'Recording' if keep_review else 'Practice session'} deleted. It's in the Recycle Bin."


def version():
    """Fingerprint of everything the board shows. Changes whenever any of it changes."""
    with db() as conn:
        h = hashlib.sha1()
        for row in conn.execute("SELECT * FROM applications ORDER BY id"):
            h.update(repr(tuple(row)).encode())
        h.update(repr(tuple(conn.execute("SELECT COUNT(*), MAX(id) FROM events").fetchone())).encode())
        h.update(repr(sorted(running().items())).encode())
        h.update(iv.fingerprint().encode())
        h.update(TERMS.fingerprint().encode())
        h.update(bv.fingerprint().encode())
        for row in conn.execute("SELECT id, status, note, application_id, company, role FROM shortlist ORDER BY id"):
            h.update(repr(tuple(row)).encode())
        for row in conn.execute("SELECT * FROM asks ORDER BY id"):  # an answer adds no event, so hash the asks too
            h.update(repr(tuple(row)).encode())
        return h.hexdigest()[:16]


def workspaces():
    return {"active": workspace.name(), "all": workspace.list_all()}


def restart_env():
    """The environment for the board that replaces this one: the new workspace comes from workspaces/.active."""
    return {k: v for k, v in os.environ.items() if k != "JOBSEARCH_WORKSPACE"}


def restart():
    """Start the same board again and stop this one. Paths are fixed when the board starts, so this is how a
    workspace switch takes effect. Windows cannot replace a process in place, so start a copy and exit."""
    SERVER.server_close()  # frees the port for the copy
    subprocess.Popen([sys.executable, *sys.argv], env=restart_env(), cwd=os.getcwd())
    os._exit(0)


def switch_workspace(body):
    if running():
        raise Problem("Claude windows are still running; close them before switching workspace.", 409)
    chosen = str(body.get("name", ""))
    try:
        workspace.set_active(chosen)
    except workspace.WorkspaceError as e:
        raise Problem(str(e)) from None
    threading.Timer(RESTART_DELAY, restart).start()  # after this reply has gone out
    return {"active": chosen}  # not workspace.name(): this board is pinned to its own until it restarts


def board():
    with db() as conn:
        apps = [dict(r) for r in conn.execute("SELECT * FROM v_applications ORDER BY id")]
        links = conn.execute(
            """SELECT s.application_id AS app, s.location FROM shortlist s
               WHERE s.application_id IS NOT NULL AND s.location IS NOT NULL ORDER BY s.id""")
        loc = {r["app"]: r["location"] for r in links}
        practised, today = iv.sessions(), t.today()
        for a in apps:
            a["stale"] = bm.staleness(a["status"], a["last_touch"], today)
            a["location"] = loc.get(a["id"])
            add_place(a)
            a["practice"] = iv.latest_score(a, practised) if a["status"] in iv.STAGE else None
        shortlist = [shortlist_row(r) for r in conn.execute(SHORTLIST_SQL + " ORDER BY w.sweep_date DESC, s.id DESC")]
        counts = ask_counts(conn)
        for a in apps:
            a["asks_needed"], a["asks_done"] = counts.get(("application_id", a["id"]), (0, 0))
        for r in shortlist:
            r["asks_needed"], r["asks_done"] = counts.get(("shortlist_id", r["id"]), (0, 0))
        return {"version": version(), **bm.page_model(), "statuses": t.STATUSES,
                "event_types": t.EVENT_TYPES, "apps": apps, "shortlist": shortlist,
                "running": running(), "running_asks": running_asks(), "skills": sk.for_page(),
                "terms": TERMS.list(), "terminal": TERMS.available,
                "dictation": DICTATION.unavailable()}


def card_actions(kind, item_id, **facts):
    """The buttons of a card's panel (board_model.actions_for), offering only skills that would start."""
    card = sk.Card(kind, item_id)
    facts.update(kind=kind, id=item_id, running=f"{kind}{item_id}" in running())
    return bm.actions_for(facts, lambda skill: sk.can_run(skill, card))


def library():
    """The study packs: their documents with reading status, and their quiz."""
    packs = []
    for number in range(1, len(iv.PACKS) + 1):
        found = iv.pack(number)
        if not found:
            continue
        folder, name = found
        docs = iv.folder_docs(folder)
        for doc in docs:
            doc["reading"] = br.status_of(iv.JOBS / doc["path"])
        pack = {"key": f"l{number}", "folder": folder.name, "name": name, "docs": docs, "quiz": bq.summary(folder)}
        card = sk.Card("l", number)
        pack["actions"] = bm.pack_actions(pack, lambda s: sk.can_run(s, card))
        packs.append(pack)
    return {"packs": packs}


ASK_ANSWER_MAX = 8000


def ask_done(ask):
    """Whether an ask counts as answered: some answer, no [CHECK: ...] left in it, and for a video, a
    recording that still exists."""
    answer = ask["answer"]
    if not t.ask_answered(answer):
        return False
    if ask["kind"] == "video" and isinstance(answer, str) and not re.match(r"https?://", answer):
        return (iv.JOBS / answer).is_file()
    return True


def ask_counts(conn):
    """{(owner column, id): (required asks, required asks answered)} for every card, from one query."""
    out = {}
    for r in conn.execute("SELECT application_id, shortlist_id, kind, answer FROM asks WHERE required = 1"):
        key = ("application_id", r["application_id"]) if r["application_id"] else ("shortlist_id", r["shortlist_id"])
        need, done = out.get(key, (0, 0))
        out[key] = (need + 1, done + ask_done(r))
    return out


def video_takes(ask_id, found=None):
    """A video ask's recorded takes, newest first."""
    return [{"session": s["id"], "date": s["date"], "time": s["time"], "file": s["video"], "review": s["review"],
             "needs_review": s["needs_review"], "summary": s["summary"]}
            for s in (iv.sessions() if found is None else found) if s.get("ask_id") == ask_id and s["video"]]


def asks_for(conn, column, ref, materials=None):
    """The posting's asks for one application or shortlist row, in order, with options and checkbox answers
    decoded, whether each counts as answered, the files a file ask can pick from, and a video ask's takes."""
    out, found, files = [], None, None
    for r in conn.execute(f"SELECT * FROM asks WHERE {column} = ? ORDER BY position, id", (ref,)):
        d = dict(r)
        d["options"] = json.loads(d["options"]) if d["options"] else []
        d["required"] = bool(d["required"])
        if d["kind"] == "checkbox":
            d["answer"] = json.loads(d["answer"]) if d["answer"] else []
        d["video"] = video_state(d) if d["kind"] == "video" else None
        if d["kind"] == "video":
            found = iv.sessions() if found is None else found
            d["takes"] = video_takes(d["id"], found)
        if d["kind"] == "file":
            files = tailored_files(materials) if files is None else files
            d["files"] = files
        d["done"] = ask_done(d)
        d["stale"] = bool(d["suggestion"]) and (d["suggested_from"] or "") != (r["answer"] or "")
        out.append(d)
    return out


def tailored_files(materials):
    """Files a file ask can be answered with: everything in the tailored folders the materials name, PDFs first."""
    root, out = iv.JOBS / "resume" / "tailored", []
    pdfs = iv.material_pdfs(materials)
    seen = {f["path"] for f in pdfs}
    out += [{"path": f["path"], "name": f["name"]} for f in pdfs]
    for name in dict.fromkeys(re.findall(r"resume/tailored/([\w.-]+)", materials or "")):
        folder = root / name.rstrip(".")
        if name.rstrip(".") and folder.is_dir():
            for f in sorted(folder.iterdir()):
                path = iv.rel(f)
                if f.is_file() and path not in seen and f.suffix.lower() in (".pdf", ".docx", ".doc", ".png", ".jpg", ".txt", ".md"):
                    seen.add(path)
                    out.append({"path": path, "name": f.name})
    return out


def choose_newest_takes(asks):
    """A video ask with no answer yet takes its newest recording as the answer (you can pick another)."""
    for a in asks:
        if a["kind"] == "video" and not a["answer"] and a.get("takes"):
            ok, _ = run_tracker("ask-set", a["id"], f"--answer={a['takes'][0]['file']}")
            if ok:
                a["answer"], a["done"] = a["takes"][0]["file"], True
    return asks


def text_covered(text, asks):
    """True when every ask written in the text has its own field, so the panel needn't repeat the text."""
    have = {t.ask_key(a["label"]) for a in asks}
    lines = t.split_asks(text)
    return bool(lines) and all(t.ask_key(x[0]) in have for x in lines)


def record_video(ask_id, remote=False, port=None):
    """Opens the practice page, with the ask's script on its teleprompter, to record the video the posting
    asks for. A new recording of the same ask opens a new take; earlier takes and reviews stay."""
    with db() as conn:
        ask = conn.execute("SELECT * FROM asks WHERE id = ? AND kind = 'video'", (ask_id,)).fetchone()
        owner = None
        if ask and ask["application_id"]:
            owner = conn.execute("SELECT id, company, role FROM applications WHERE id = ?", (ask["application_id"],)).fetchone()
        elif ask:
            owner = conn.execute("SELECT NULL AS id, company, role FROM shortlist WHERE id = ?", (ask["shortlist_id"],)).fetchone()
    if not ask or not owner:
        raise OSError("That video ask is gone.")
    questions = video_questions(ask["label"], ask["script"], ask["max_seconds"], tracker_id=owner["id"],
                                company=owner["company"], round=f"Video: {owner['role']}", ask_id=ask_id)
    with PRACTICE_LOCK:
        target = new_take(ask["session"], owner["company"], questions)
        ok, msg = run_tracker("ask-set", ask_id, f"--session={target.name}")
        if not ok:
            raise OSError(msg)
        return show_practice(target, remote, port)


def video_questions(label, script, seconds, **about):
    """questions.json for a video read from a teleprompter: one "question" holding the script."""
    return {**about, "mode": "video-ask",
            "questions": [{"id": 1, "type": "video-ask", "text": label, "script": script or "",
                           "target_seconds": seconds or 90, "follow_ups": []}]}


def new_take(previous, name, questions):
    """The session folder for a new recording: a retake of session `previous` when it still exists (its own
    questions.json is left as it was recorded), else a new one named after `name`. Call with PRACTICE_LOCK held."""
    folder = iv.session_folder(previous) if previous else None
    if folder:
        target = pr.retake(folder)
    else:
        slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40].strip("-") or "video"
        stem = f"{datetime.now():%Y-%m-%d-%H%M}-{slug}-video"
        target, n = pr.SESSIONS / stem, 2
        while target.exists():
            target, n = pr.SESSIONS / f"{stem}-take{n}", n + 1
        target.mkdir(parents=True)
    (target / "questions.json").write_text(json.dumps(questions, indent=2), encoding="utf-8")
    return target


# ---------------------------------------------------------------- the Recorder (features/studio.py)

def record_script(script_id, remote=False, port=None):
    """Opens the practice page with one of your own scripts on its teleprompter. Each recording is a new take."""
    script = bv.get(script_id)
    if not script:
        raise Problem("That script is gone.", 404)
    if not script.get("text"):
        raise Problem("Write the script first.")
    questions = video_questions(script["title"], script["text"], script.get("seconds"), tracker_id=None,
                                company=None, round=f"Video: {script['title']}", script_id=script_id,
                                purpose=script.get("purpose"))
    with PRACTICE_LOCK:
        target = new_take(script.get("session"), script["title"], questions)
        bv.update(script_id, {"session": target.name}, touch=False)
        return show_practice(target, remote, port)


def video_asks(conn):
    """Posting video asks on cards still in play, for the Recorder's list."""
    out = []
    rows = conn.execute(
        """SELECT k.*, a.company, a.role, a.status AS app_status, s.company AS row_company, s.role AS row_role,
                  s.status AS row_status
           FROM asks k LEFT JOIN applications a ON a.id = k.application_id
                       LEFT JOIN shortlist s ON s.id = k.shortlist_id
           WHERE k.kind = 'video' ORDER BY k.id DESC""")
    for r in rows:
        if r["application_id"]:
            if r["app_status"] in t.CLOSED:
                continue
            key, company, role = f"a{r['application_id']}", r["company"], r["role"]
        else:
            if (r["row_status"] or "").lower().startswith("skipped"):
                continue
            key, company, role = f"s{r['shortlist_id']}", r["row_company"], r["row_role"]
        out.append({"id": r["id"], "card": key, "company": company, "role": role, "label": r["label"],
                    "seconds": r["max_seconds"], "has_script": bool(r["script"]), "video": video_state(dict(r))})
    return out


def studio_list():
    sessions = iv.sessions()
    scripts = bv.scripts()
    for s in scripts:
        s["takes"] = bv.takes(s["id"], sessions)
    with db() as conn:
        asks = video_asks(conn)
    return {"scripts": scripts, "asks": asks}


def studio_script(script_id):
    script = bv.get(script_id)
    if not script:
        raise Problem("That script is gone.", 404)
    card = sk.Card("r", script_id)
    busy = running().get(f"r{script_id}")
    takes = bv.takes(script_id)
    for take in takes:
        ask_card = sk.Card("r", script_id, take["id"])
        take["actions"] = bm.take_actions(take, bool(busy), lambda s: sk.can_run(s, ask_card))
    return {"script": script, "takes": takes, "running": busy, "purposes": bv.PURPOSES,
            "actions": bm.studio_actions(script, bool(busy), lambda s: sk.can_run(s, card))}


def clean_answer(ask, value):
    """What may be stored as the answer to one ask: (ok, stored text or error). Empty clears it."""
    kind, options = ask["kind"], json.loads(ask["options"] or "[]")
    if kind == "checkbox":
        if value in (None, "", []):
            return True, None
        if not isinstance(value, list) or any(v not in options for v in value):
            return False, "Pick only from the listed choices."
        return True, json.dumps([o for o in options if o in value])
    value = ("" if value is None else str(value)).strip()
    if not value:
        return True, None
    if len(value) > ASK_ANSWER_MAX:
        return False, f"That answer is longer than {ASK_ANSWER_MAX} characters."
    if kind in ("radio", "dropdown") and value not in options:
        return False, "Pick one of the listed choices."
    if kind == "number":
        try:
            float(value.replace(",", ""))
        except ValueError:
            return False, "That should be a number."
    if kind == "date" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return False, "That should be a date."
    if kind == "link" and not re.match(r"https?://\S+$", value):
        return False, "That should be a web link starting with http:// or https://."
    return True, value


def paste_asks(body):
    """Asks pasted from the posting, one per line: each new one becomes a field; ones already there are skipped."""
    owner = ("application_id", "--app", body.get("app")) if body.get("app") else ("shortlist_id", "--row", body.get("row"))
    if not owner[2]:
        return False, "Paste the asks into a posting."
    lines = t.split_asks(body.get("text"))
    if not lines:
        return False, "Paste the posting's asks, one per line."
    with db() as conn:
        have = {t.ask_key(r["label"]) for r in conn.execute(f"SELECT label FROM asks WHERE {owner[0]} = ?", (int(owner[2]),))}
    added = 0
    for label, kind, options in lines:
        if t.ask_key(label) in have:
            continue
        args = ["ask-add", f"{owner[1]}={int(owner[2])}", f"--label={label}", f"--kind={kind}"]
        if options:
            args.append("--options=" + "|".join(options))
        ok, msg = run_tracker(*args)
        if not ok:
            return False, msg
        have.add(t.ask_key(label))
        added += 1
    skipped = len(lines) - added
    return True, (f"Added {added} ask{'' if added == 1 else 's'}" if added else "Nothing new to add") + \
        (f"; {skipped} {'was' if skipped == 1 else 'were'} already there" if skipped else "")


def edit_ask(ask, body):
    """Change an ask's wording, kind, choices, note, time limit or whether it is required. An answer that won't
    fit the new kind or choices is refused unless `clear` says to drop it."""
    label = " ".join(str(body.get("label") or ask["label"]).split())
    kind = body.get("kind") or ask["kind"]
    if kind not in t.ASK_KINDS or not label:
        return False, "An ask needs a question and a kind."
    options = [str(o).strip() for o in body["options"] if str(o).strip()] if body.get("options") is not None \
        else json.loads(ask["options"] or "[]")
    if kind in t.ASK_CHOICE and len(options) < 2:
        return False, "Give at least two choices."
    owner = ("application_id", ask["application_id"]) if ask["application_id"] else ("shortlist_id", ask["shortlist_id"])
    with db() as conn:
        twin = conn.execute(f"SELECT label FROM asks WHERE {owner[0]} = ? AND id != ?", (owner[1], ask["id"])).fetchall()
    if any(t.ask_key(r["label"]) == t.ask_key(label) for r in twin):
        return False, "Another ask already has this wording."
    clear = False
    if ask["answer"] and (kind != ask["kind"] or options != json.loads(ask["options"] or "[]")):
        stored = json.loads(ask["answer"]) if ask["kind"] == "checkbox" else ask["answer"]
        ok, _ = clean_answer({"kind": kind, "options": json.dumps(options)}, stored)
        if not ok and not body.get("clear"):
            raise Problem("The answer doesn't fit the new kind or choices. Save again to clear it.", 409)
        clear = not ok
    args = ["ask-set", ask["id"], f"--label={label}", f"--kind={kind}", f"--hint={(body.get('hint') or '').strip()}",
            "--optional" if body.get("required") is False else "--required"]
    if kind in t.ASK_CHOICE:
        args.append("--options=" + "|".join(options))
    if kind == "video" and body.get("seconds"):
        args.append(f"--seconds={int(body['seconds'])}")
    if clear:
        args.append("--answer=")
    return run_tracker(*args)


def apply_ask_change(body):
    """The board's edits to asks: answer one, add, paste, edit, move or remove one, or use or dismiss Claude's
    suggested answer."""
    action = body.get("action", "answer")
    if action == "paste":
        return paste_asks(body)
    if action == "add":
        label, kind = (body.get("label") or "").strip(), body.get("kind") or "text"
        owner = ("--app", body.get("app")) if body.get("app") else ("--row", body.get("row"))
        if not label or kind not in t.ASK_KINDS or not owner[1]:
            return False, "An ask needs a label, a kind and the posting it belongs to."
        args = ["ask-add", f"{owner[0]}={int(owner[1])}", f"--label={label}", f"--kind={kind}"]
        if body.get("options"):
            args.append("--options=" + "|".join(str(o) for o in body["options"]))
        if body.get("hint"):
            args.append(f"--hint={body['hint']}")
        if body.get("optional"):
            args.append("--optional")
        if body.get("seconds"):
            args.append(f"--seconds={int(body['seconds'])}")
        return run_tracker(*args)
    with db() as conn:
        ask = conn.execute("SELECT * FROM asks WHERE id = ?", (int(body.get("id") or 0),)).fetchone()
    if not ask:
        return False, "That ask is gone."
    if action == "remove":
        return run_tracker("ask-rm", ask["id"])
    if action == "script":
        return run_tracker("ask-set", ask["id"], f"--script={(body.get('script') or '').strip()}")
    if action == "edit":
        return edit_ask(ask, body)
    if action == "move":
        return run_tracker("ask-set", ask["id"], f"--position={max(1, int(body.get('position') or 1))}")
    if action == "gap":  # your answer to a possible gap: what you did, or that it is a real gap
        if not ask["gap"]:
            return False, "This ask has no gap to answer."
        if body.get("real") is not None:
            return run_tracker("ask-set", ask["id"], f"--gap-state={'real' if body['real'] else ''}")
        reply = " ".join(str(body.get("reply") or "").split())
        if len(reply) > ASK_ANSWER_MAX:
            return False, f"That is longer than {ASK_ANSWER_MAX} characters."
        return run_tracker("ask-set", ask["id"], f"--gap-reply={reply}")
    if action == "suggestion":
        if not ask["suggestion"]:
            return False, "There is no suggestion to use."
        if not body.get("use"):
            return run_tracker("ask-set", ask["id"], "--suggestion=")
        value = ask["suggestion"]
        if ask["kind"] == "checkbox":  # Claude saves a checkbox suggestion as a JSON list of the choices
            try:
                value = json.loads(value)
            except ValueError:
                value = [v.strip() for v in value.split("|") if v.strip()]
        ok, stored = clean_answer(ask, value)
        if not ok:
            return False, stored
        return run_tracker("ask-set", ask["id"], f"--answer={stored}", "--suggestion=")
    ok, stored = clean_answer(ask, body.get("answer"))
    if not ok:
        return False, stored
    return run_tracker("ask-set", ask["id"], f"--answer={stored or ''}")


def detail(app_id):
    with db() as conn:
        row = conn.execute("SELECT * FROM v_applications WHERE id = ?", (app_id,)).fetchone()
        if not row:
            return None
        events = conn.execute(
            """SELECT id, event_date, type, body, date_inferred FROM events
               WHERE application_id = ? AND type <> 'legacy_import'
               ORDER BY event_date DESC, id DESC""", (app_id,)).fetchall()
        interview = iv.panel(dict(row))
        interview["quiz"] = bq.summary(iv.prep_folder(row["company"], row["materials"]))
        for doc in interview["docs"]:
            doc["reading"] = br.status_of(iv.JOBS / doc["path"])
        asks = asks_for(conn, "application_id", app_id, row["materials"])
    choose_newest_takes(asks)
    actions = card_actions("a", app_id, status=row["status"], materials=row["materials"],
                           has_contact=any(e["type"] == "contact" for e in events),
                           stale=bm.staleness(row["status"], row["last_touch"], t.today()))
    card = sk.Card("a", app_id)
    interview["actions"] = bm.interview_actions(interview, f"a{app_id}" in running(), lambda s: sk.can_run(s, card))
    interview["recorder"] = bm.recorder_action(interview)
    for session in interview["sessions"]:
        session["actions"] = bm.session_actions(session)
    return {"app": dict(row), "events": [dict(e) for e in events], "interview": interview,
            "files": iv.material_pdfs(row["materials"]), "asks": asks,
            "asks_text_covered": text_covered(row["posting_asks"], asks), "actions": actions}


def shortlist_detail(row_id):
    with db() as conn:
        r = conn.execute(
            """SELECT s.*, w.sweep_date, w.name AS sweep FROM shortlist s JOIN sweeps w ON w.id = s.sweep_id
               WHERE s.id = ?""", (row_id,)).fetchone()
        if not r:
            return None
        d = shortlist_row(r)
        d.pop("raw", None)
        seen = conn.execute(
            "SELECT kind, ref, seen_date, outcome FROM v_seen WHERE url_key = ? AND NOT (kind = 'shortlist' AND ref = ?)",
            (r["url_key"], row_id)).fetchall() if r["url_key"] else []
        d["also_seen"] = [dict(x) for x in seen]
        d["asks"] = asks_for(conn, "shortlist_id", row_id)
        d["asks_text_covered"] = text_covered(d.get("posting_asks"), d["asks"])
    choose_newest_takes(d["asks"])
    d["actions"] = card_actions("s", row_id, lane=d["lane"], status=d["status"])
    return d


def apply_shortlist_change(row_id, body):
    status = body.get("status")
    if status == "applied":
        return apply_from_shortlist(row_id, body)
    if status is None and body.get("asks") is not None:
        return run_tracker("shortlist-set", f"--row={row_id}", f"--asks={body['asks'].strip()}")
    if status not in SHORTLIST_STATUSES:
        return False, f"Shortlist status must be one of: {', '.join(SHORTLIST_STATUSES)}"
    reason = (body.get("reason") or "").strip()
    if status == "skipped" and reason:
        return skip_shortlist(row_id, reason, body.get("date"), (body.get("note") or "").strip())
    return run_tracker("shortlist-set", f"--row={row_id}", f"--status={status}")


def apply_from_shortlist(row_id, body):
    """Applied straight from To vet / Vetted (no /resume-tailor): creates the application as applied, links the
    shortlist row to it, and marks the row applied. The card then shows in the Applied column."""
    with db() as conn:
        row = conn.execute("SELECT * FROM shortlist WHERE id = ? AND application_id IS NULL", (row_id,)).fetchone()
    if not row:
        return False, f"S{row_id} is gone or already has an application."
    applied_on = body.get("applied_on") or t.today()
    score = t.fit_score(row["note"])
    args = ["add-app", f"--company={row['company']}", f"--role={row['role'] or '(role not recorded)'}",
            "--status=applied", f"--applied-on={applied_on}", f"--source=shortlist S{row_id}",
            "--detail=applied from the board without tailored materials"]
    for key, val in (("--url", row["url"]), ("--comp", row["comp"]), ("--fit", f"{score}/12" if score is not None else None),
                     ("--next", body.get("next")), ("--due", body.get("due")), ("--note", (body.get("note") or "").strip()),
                     ("--asks", row["posting_asks"])):
        if val:
            args.append(f"{key}={val}")
    ok, msg = run_tracker(*args)
    if not ok:
        return ok, msg
    app_id = int(re.search(r"\[(\d+)\]", msg).group(1))
    ok, msg2 = run_tracker("shortlist-set", f"--row={row_id}", f"--app={app_id}", "--status=applied")
    return ok, (f"{msg}; S{row_id} linked" if ok else msg2)


def skip_shortlist(row_id, reason, date=None, extra=""):
    """Skip with a reason, as /job-vet does on SKIP: the row moves to Skipped with the reason in its note,
    and the posting is logged in the skipped table (once per URL) so later sweeps recognise it."""
    with db() as conn:
        row = conn.execute("SELECT company, role, url, url_key, note FROM shortlist WHERE id = ?", (row_id,)).fetchone()
        logged = row and row["url_key"] and conn.execute(
            "SELECT 1 FROM skipped WHERE url_key = ?", (row["url_key"],)).fetchone()
    if not row:
        return False, f"No shortlist row {row_id}."
    old = (row["note"] or "").strip()
    note = (f"SKIP (board {date or t.today()}): {reason}" + (f" | note: {extra}" if extra else "")
            + (f" | earlier: {old}" if old else ""))
    ok, msg = run_tracker("shortlist-set", f"--row={row_id}", "--status=skipped", f"--note={note}")
    if not ok or logged:
        return ok, msg
    args = ["skip", f"--company={row['company']}", f"--reason={reason}"]
    if row["role"]:
        args.append(f"--role={row['role']}")
    if row["url"]:
        args.append(f"--url={row['url']}")
    logged_ok, log_msg = run_tracker(*args)
    return True, log_msg if logged_ok else msg  # already tracked elsewhere (e.g. an old application): the row move stands


def run_tracker(*args):
    """Run a tracker.py command in-process. Returns (ok, message)."""
    out = io.StringIO()
    with WRITE_LOCK, contextlib.redirect_stdout(out):
        try:
            parsed = t.parser().parse_args([str(a) for a in args])
            parsed.fn(parsed)
        except SystemExit as e:
            msg = e.code if isinstance(e.code, str) else "tracker.py refused the change"
            return False, msg
    return True, out.getvalue().strip()


def apply_change(app_id, body):
    """body: {status?, detail?, next?, due?, applied_on?, note?, event_type?}"""
    status = body.get("status")
    cur = one("SELECT status, applied_on FROM applications WHERE id = ?", app_id)
    if not cur:
        return False, f"No application with ID {app_id}."
    was = cur["status"]
    if status == "applied" and was != "applied" and not body.get("applied_on") and not cur["applied_on"]:
        body = {**body, "applied_on": t.today()}  # applying always records the date
    ok, msg = _apply_change(app_id, body)
    if ok and status == "applied" and was != "applied":
        mark_shortlist_applied(app_id)
    return ok, msg


def mark_shortlist_applied(app_id):
    """The posting's shortlist row follows its application: tailored -> applied (as /resume-tailor would)."""
    with db() as conn:
        rows = [r[0] for r in conn.execute(
            "SELECT id FROM shortlist WHERE application_id = ? AND lower(status) IN ('tailored', 'vetted', 'to vet')", (app_id,))]
    for row in rows:
        run_tracker("shortlist-set", f"--row={row}", "--status=applied")


def _apply_change(app_id, body):
    status = body.get("status")
    if status is not None and status not in t.STATUSES:
        return False, f"Unknown status {status!r}"
    note = (body.get("note") or "").strip()
    event_type = body.get("event_type") or "note"

    if status in t.CLOSED:
        cur = one("SELECT status FROM applications WHERE id = ?", app_id)
        if cur and cur["status"] != status:
            args = ["close", app_id, f"--status={status}"]
            for key, flag in (("detail", "--detail"), ("date", "--date")):
                if body.get(key):
                    args.append(f"{flag}={body[key]}")
            ok, msg = run_tracker(*args)
            if not ok or not note:
                return ok, msg
            args = ["event", app_id, f"--type={event_type}", f"--body={note}"]
            if body.get("date"):
                args.append(f"--date={body['date']}")
            return run_tracker(*args)

    args = ["update", app_id]
    if body.get("asks") is not None:
        args.append(f"--asks={body['asks'].strip()}")
    for key, flag in (("status", "--status"), ("detail", "--detail"), ("next", "--next"), ("due", "--due"),
                      ("applied_on", "--applied-on")):
        if body.get(key) is not None:
            args.append(f"{flag}={body[key]}")  # flag=value form: values may start with "-"
    if note and event_type == "note":
        args.append(f"--note={note}")
    if len(args) > 2:
        ok, msg = run_tracker(*args)
        if not ok:
            return ok, msg
    else:
        ok, msg = True, ""
    if note and event_type != "note":
        return run_tracker("event", app_id, f"--type={event_type}", f"--body={note}")
    if len(args) == 2 and not note:
        return False, "Nothing to update."
    return ok, msg


# ---------------------------------------------------------------- HTTP
# Every address the board answers is one line in ROUTES. A route's function gets (handler, match, body) and
# returns what to send: a dict (200 JSON), (code, dict), a Reply, or None when it wrote the answer itself.
# It refuses a request by raising Problem. Errors are turned into answers in one place, Handler._dispatch.

class Reply:
    """An answer that isn't plain JSON: bytes with their content type and headers."""

    def __init__(self, data, ctype, headers=None, code=200):
        self.data, self.ctype, self.headers, self.code = data, ctype, headers or {}, code


class Route:
    def __init__(self, method, pattern, fn, limit=100_000, token=False, failed=None, raw=False):
        self.method, self.rx, self.fn = method, re.compile(pattern), fn
        self.limit = limit      # most bytes the body may have (POST)
        self.raw = raw          # the body is passed on as bytes (audio), not parsed as JSON
        self.token = token      # needs the token the page was served with (anything that reaches a terminal)
        self.failed = failed    # what an OSError's message starts with, e.g. "Couldn't save"


def query(h, name):
    return parse_qs(urlsplit(h.path).query).get(name, [""])[0]


def changed(ok_msg):
    """The answer to a change made through tracker.py: (ok, message) -> 200 with the new version, or 400."""
    ok, msg = ok_msg
    if not ok:
        raise Problem(msg)
    return {"ok": True, "message": msg, "version": version()}


# ---- GET

def get_page(h, m, body):
    page = html_page(PAGE).replace(b"__TERM_TOKEN__", TOKEN.encode())
    return Reply(page, "text/html; charset=utf-8", PAGE_HEADERS)


def get_profile_page(h, m, body):
    return Reply(PROFILE_PAGE.read_bytes(), "text/html; charset=utf-8", PAGE_HEADERS)


def get_photo(h, m, body):
    found = bpf.photo()
    if found is None:
        raise Problem("not found", 404)
    return Reply(found[0], found[1], {"Cache-Control": "no-cache"})


def post_resume(h, m, body):
    from urllib.parse import unquote
    return bpf.read_resume(unquote(h.headers.get("X-Filename") or ""), body)


def get_asset(h, m, body):
    path = ASSETS[m.group(1)]
    return Reply(path.read_bytes(), "text/css" if path.suffix == ".css" else "text/javascript; charset=utf-8")


def get_doc(h, m, body):
    code, payload = iv.document(query(h, "path"))
    if code == 200 and payload["path"].lower().endswith(".md"):
        payload["reading"] = br.status_of(iv.JOBS / payload["path"])
    return code, payload


def get_clip(h, m, body):
    clip = SPEECH.clip(m.group(1))
    if clip is None:
        raise Problem("not found", 404)
    return Reply(clip, "audio/wav")


def get_detail(h, m, body):
    d = (detail if m.group(1) == "app" else shortlist_detail)(int(m.group(2)))
    if not d:
        raise Problem("not found", 404)
    return d


def get_quiz(h, m, body):
    folder = bq.folder_for(unquote(m.group(2)))
    if not folder:
        raise Problem("There is no quiz for this company yet.", 404)
    if m.group(1):
        return bq.page_data(folder)
    return Reply(html_page(QUIZ_PAGE), "text/html; charset=utf-8", PAGE_HEADERS)


def get_stream(h, m, body):
    h._stream(m.group(1))


def get_file(h, m, body):
    h._send_file(unquote(m.group(1)))


def get_pdf(h, m, body):
    try:
        import study_pdf  # on demand: it needs the `markdown` package, which the board does without
    except (ImportError, SystemExit) as e:
        raise Problem(f"Couldn't make the PDF: {e}", 503) from None
    try:
        path = study_pdf.build(m.group(1), bool(m.group(2)))
    except study_pdf.Problem as e:
        raise Problem(str(e), e.code) from None
    return Reply(path.read_bytes(), "application/pdf", {"Content-Disposition": f'attachment; filename="{path.name}"'})


# ---- POST

def post_term(h, m, body):
    sid, action = m.groups()
    if action == "state":  # from the session's own hook, which holds that session's key only
        if not TERMS.set_state(sid, h.headers.get("X-Hook-Key"), body.get("state")):
            raise Problem("forbidden", 403)
        return {"ok": True}
    if not h._token_ok():
        raise Problem("forbidden", 403)
    session = TERMS.get(sid)
    if not session:
        raise Problem("no such session", 404)
    try:
        if action == "input":
            if not isinstance(body.get("data"), str):
                raise Problem("bad request")
            session.write(body["data"])
        elif action == "resize":
            session.resize(int(body["cols"]), int(body["rows"]))
        elif action == "stop":
            session.stop()
        else:
            TERMS.close(sid)
    except bt.TerminalError as e:
        raise Problem(str(e), 409) from None
    return {"ok": True}


def post_run(h, m, body):
    inside = body.get("where") == "board"
    if inside and not h._token_ok():
        raise Problem("The board restarted. Reload the page.", 403)
    inside = inside and TERMS.available  # otherwise fall back to a separate window
    try:
        skill, kind, item_id = body.get("skill"), body.get("kind"), int(body.get("id"))
    except (TypeError, ValueError):
        raise Problem("Bad request.") from None
    key = f"{kind}{item_id}"
    try:
        ok, msg = launch(skill, kind, item_id,
                         board_url=f"http://127.0.0.1:{h.server.server_address[1]}" if inside else None,
                         remote=h._from() == "remote", question=body.get("question"))
    except OSError as e:
        raise Problem(f"Couldn't open Claude: {e}") from None
    if not ok:
        raise Problem(msg)
    if skill == "ask" and kind == "a":  # the question goes in the card's history
        run_tracker("event", item_id, "--type=question",
                    f"--body=Asked Claude from the board: {' '.join(str(body.get('question')).split())[:500]}")
    return {"ok": True, "prompt": msg, "terminal": RUNNING[key][1].id if inside else None,
            "message": sk.started_message(skill, kind, item_id, bool(inside))}


def post_card(h, m, body):
    fn = apply_change if m.group(1) == "app" else apply_shortlist_change
    return changed(fn(int(m.group(2)), body))


def post_asks(h, m, body):
    return changed(apply_ask_change(body))


def post_dictate(h, m, body):
    text = DICTATION.transcribe(body, h.headers.get("Content-Type") or "")
    return {"text": text, "message": "" if text else "Didn't catch anything. Try again a little closer to the microphone."}


def post_record(h, m, body):
    remote = h._from() == "remote"
    url = record_video(int(body.get("id")), remote, h.server.server_address[1])
    return {"ok": True, "url": url, "remote": remote, "version": version(),
            "message": "Recorder ready: open it from the card" if remote else f"Recorder opening in a new tab ({url})"}


def get_studio(h, m, body):
    return studio_script(int(m.group(1))) if m.group(1) else studio_list()


def get_export(h, m, body):
    folder = iv.session_folder(unquote(m.group(1)))
    script_id = iv.read_json(folder / "questions.json").get("script_id") if folder else None
    if not script_id:
        raise Problem("That take is gone.", 404)
    path = bv.export(folder)
    title = (bv.get(script_id) or {}).get("title", "")
    title = " ".join(re.sub(r"[^A-Za-z0-9 ._-]+", " ", title).split()) or "video"
    h._send_file(iv.rel(path), download=f"{title} {folder.name[:10]}.mp4")


def post_studio(h, m, body):
    script_id = bv.change(body)
    return {"ok": True, "id": script_id, "version": version()}


def post_studio_record(h, m, body):
    remote = h._from() == "remote"
    url = record_script(int(body.get("id")), remote, h.server.server_address[1])
    return {"ok": True, "url": url, "remote": remote, "version": version(),
            "message": "Recorder ready: open it from the script" if remote else f"Recorder opening in a new tab ({url})"}


def post_practice(h, m, body):
    folder = iv.session_folder(unquote(m.group(1)))
    if not folder:
        raise Problem("This practice session no longer exists.", 404)
    action = m.group(2)
    try:
        if action == "delete":
            ok, msg = delete_practice(folder)
            if not ok:
                raise Problem(msg, 409)
            return {"ok": True, "message": msg}
        remote = h._from() == "remote"
        url = retry_practice(folder, remote, h.server.server_address[1])
    except OSError as e:
        raise Problem(f"Couldn't {action}: {e}", 500) from None
    message = "Practice page ready: open it from the card" if remote else f"Practice page opening in a new tab ({url})"
    return {"ok": True, "message": message, "url": url, "remote": remote}


# ---- the practice page (features/practice_host.py)

def get_practice(h, m, body):
    sid, what = unquote(m.group(1)), m.group(2)
    if what is None:  # the page's addresses are relative to the folder: it needs the slash
        return Reply(b"", "text/plain", {"Location": "/" + bp.path(sid)}, 301)
    session = PRACTICE.get(sid)
    if what == "api/questions":
        session.discarded = False  # a page is setting this session up (again)
    if what == "":
        return Reply(PRACTICE_PAGE.read_bytes(), "text/html; charset=utf-8", bp.PAGE_HEADERS)
    if what == "prompter.js":
        return Reply(PROMPTER.read_bytes(), "text/javascript; charset=utf-8")
    if what == "api/questions":
        return session.questions()
    if what == "api/status":
        return session.status()
    if what == "api/voices":
        return {"default": pr.VOICES[0][0], "voices": [{"id": i, "label": label} for i, label in pr.VOICES]}
    if what == "api/speech":
        code, out, ctype = pr.speech_reply(session, SPEECH.voice, urlsplit(h.path).query)
        return Reply(out, ctype, code=code) if isinstance(out, bytes) else (code, out)
    if not session.mp4.is_file():  # api/recording
        raise Problem("no recording yet", 404)
    h._send_file(iv.rel(session.mp4))


def post_practice_page(h, m, body):
    sid, what = unquote(m.group(1)), m.group(2)
    if what == "chunk":
        return PRACTICE.chunk(sid, query(h, "seq"), body)
    if what == "events":
        return PRACTICE.events(sid, body)
    if what == "finish":
        return PRACTICE.finish(sid)
    return PRACTICE.delete_or_retry(sid, what, query(h, "session"), query(h, "stopped") == "1")


def quiz_folder(m):
    folder = bq.folder_for(unquote(m.group(1)))
    if not folder:
        raise Problem("This quiz no longer exists.", 404)
    return folder


def post_quiz(h, m, body):
    return {"ok": True, "saved": bq.record(quiz_folder(m), body.get("results"))}


def post_quiz_request(h, m, body):
    return {"ok": True, "requests": bq.ask(quiz_folder(m), body)}


def post_reading(h, m, body):
    return {"ok": True, "reading": br.change(body)}


def post_speech(h, m, body):
    return {"url": "/api/speech/" + SPEECH.say(body.get("text"), body.get("voice"))}


ROUTES = [
    Route("GET", r"/(?:index\.html)?", get_page),
    Route("GET", r"/(" + "|".join(re.escape(k) for k in ASSETS) + ")", get_asset),
    Route("GET", r"/profile", get_profile_page),
    Route("GET", r"/api/profile", lambda h, m, b: bpf.get()),
    Route("GET", r"/api/profile/photo", get_photo),
    Route("GET", r"/api/profile/export",
          lambda h, m, b: Reply(bpf.export(), "application/json", {"Content-Disposition": 'attachment; filename="profile.json"'})),
    Route("GET", r"/api/version", lambda h, m, b: {"version": version()}),
    Route("GET", r"/api/board", lambda h, m, b: board()),
    Route("GET", r"/api/workspaces", lambda h, m, b: workspaces()),
    Route("GET", r"/api/(app|shortlist)/(\d+)", get_detail),
    Route("GET", r"/api/library", lambda h, m, b: library()),
    Route("GET", r"/api/doc", get_doc),
    Route("GET", r"/api/studio(?:/(\d+))?", get_studio, failed="Couldn't use the Recorder"),
    Route("GET", r"/api/studio/take/([^/]+)/download", get_export, failed="Couldn't make the download"),
    Route("GET", r"/api/comments", lambda h, m, b: {"comments": ANSWERS.for_document(query(h, "path"))},
          failed="Couldn't use the comments file"),
    Route("GET", r"/api/highlights", lambda h, m, b: {"highlights": bh.for_document(query(h, "path"))},
          failed="Couldn't use the highlights file"),
    Route("GET", r"/api/speech", lambda h, m, b: SPEECH.info()),
    Route("GET", r"/api/speech/(.+)", get_clip),
    Route("GET", r"/(api/)?quiz/([^/]+)", get_quiz),
    Route("GET", r"/api/term/(\d+)/stream", get_stream, token=True),
    Route("GET", r"/file/(.+)", get_file),
    Route("GET", r"/pdf/([\w-]+)(/quiz)?", get_pdf),
    Route("GET", r"/practice/([^/]+)(?:/(|prompter\.js|api/(?:questions|status|voices|speech|recording)))?", get_practice),

    Route("POST", r"/api/workspace", lambda h, m, b: switch_workspace(b), failed="Couldn't switch"),
    Route("POST", r"/api/profile", lambda h, m, b: bpf.change(b), limit=60_000, failed="Couldn't save"),
    Route("POST", r"/api/profile/resume", post_resume, limit=bpf.MAX_RESUME + 1, raw=True, failed="Couldn't save"),
    Route("POST", r"/api/profile/photo", lambda h, m, b: bpf.set_photo(b), limit=bpf.MAX_PHOTO + 1, raw=True,
          failed="Couldn't save"),
    Route("POST", r"/api/profile/(resume|photo)/remove",
          lambda h, m, b: (bpf.remove_resume if m.group(1) == "resume" else bpf.remove_photo)(), failed="Couldn't save"),
    Route("POST", r"/api/profile/reset", lambda h, m, b: bpf.reset(), failed="Couldn't reset"),
    Route("POST", r"/api/run", post_run),
    Route("POST", r"/api/(app|shortlist)/(\d+)", post_card),
    Route("POST", r"/api/asks", post_asks),
    Route("POST", r"/api/studio", post_studio, failed="Couldn't save"),
    Route("POST", r"/api/studio/record", post_studio_record, failed="Couldn't open the recorder"),
    Route("POST", r"/api/asks/record", post_record, failed="Couldn't open the recorder"),
    Route("POST", r"/api/asks/dictate", post_dictate, limit=bd.MAX_BYTES, raw=True, failed="Couldn't transcribe"),
    Route("POST", r"/api/term/(\d+)/(input|resize|stop|close|state)", post_term, limit=1_000_000),
    Route("POST", r"/api/comments", lambda h, m, b: {"comments": ANSWERS.change(b)},
          failed="Couldn't use the comments file"),
    Route("POST", r"/api/highlights", lambda h, m, b: {"highlights": bh.change(b)},
          failed="Couldn't use the highlights file"),
    Route("POST", r"/api/reading", post_reading, limit=10_000, failed="Couldn't save"),
    Route("POST", r"/api/speech", post_speech, limit=10_000),
    Route("POST", r"/api/speech/prepare", lambda h, m, b: SPEECH.prepare(b), limit=2_000_000),
    Route("POST", r"/api/quiz/([^/]+)", post_quiz, failed="Couldn't save"),
    Route("POST", r"/api/quiz/([^/]+)/requests", post_quiz_request, limit=10_000, failed="Couldn't save"),
    Route("POST", r"/api/practice/([^/]+)/(retry|delete)", post_practice, limit=10_000),
    Route("POST", r"/practice/([^/]+)/api/(chunk)", post_practice_page,
          limit=pr.MAX_CHUNK, raw=True, failed="Couldn't save the recording"),
    Route("POST", r"/practice/([^/]+)/api/(events|finish|delete|retry)", post_practice_page, limit=pr.MAX_JSON,
          failed="Couldn't save the recording"),
]


class Handler(BaseHTTPRequestHandler):
    server_version = "JobBoard/1"

    def log_message(self, fmt, *args):  # quiet: only log writes, never terminal traffic (it is what you type)
        if self.command == "POST" and not self.path.startswith("/api/term/"):
            sys.stderr.write("%s %s\n" % (self.command, self.path))

    def _from(self):
        return ra.kind(self.headers)  # "local", "remote" (the phone) or None

    def _token_ok(self):
        return secrets.compare_digest((self.headers.get("X-Term-Token") or "").encode(), TOKEN.encode())

    def do_GET(self):
        if self._from() is None:
            return self._send(403, {"error": "bad host"})
        self._dispatch("GET")

    def do_POST(self):
        # Writes need a known host, a same-site origin and the X-Board header (a cross-site form can't set it).
        if self._from() is None or not ra.origin_ok(self.headers, self._from()) or self.headers.get("X-Board") != "1":
            return self._send(403, {"error": "forbidden"})
        self._dispatch("POST")

    def _body(self, limit, raw=False):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            raise Problem("bad request") from None
        if not 0 <= length <= limit:
            raise Problem("too large")
        if raw:
            return self.rfile.read(length)
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except ValueError:
            raise Problem("bad request") from None
        if not isinstance(body, dict):
            raise Problem("bad request")
        return body

    def _dispatch(self, method):
        path = urlsplit(self.path).path
        route = m = None
        for r in ROUTES:
            if r.method == method:
                m = r.rx.fullmatch(path)
                if m:
                    route = r
                    break
        try:
            if not route:
                raise Problem("not found", 404)
            if route.token and not self._token_ok():
                raise Problem("forbidden", 403)
            body = self._body(route.limit, route.raw) if method == "POST" else None
            out = route.fn(self, m, body)
            if out is None:
                return  # the route wrote its own answer
            if isinstance(out, Reply):
                return self._send(out.code, out.data, out.ctype, out.headers)
            code, payload = out if isinstance(out, tuple) else (200, out)
            self._send(code, payload)
        except ConnectionError:
            pass  # the page reloaded or stopped waiting
        except Problem as e:
            self._send(e.code, {"error": str(e)})
        except pr.VoiceError as e:
            self._send(503, {"error": str(e)})
        except ValueError as e:
            self._send(400, {"error": str(e) or "bad request"})
        except (TypeError, KeyError, AttributeError):
            self._send(400, {"error": "bad request"})
        except OSError as e:
            self._send(500, {"error": f"{route.failed}: {e}" if route and route.failed else str(e)})
        except Exception as e:  # keep the server alive on anything else
            self._send(500, {"error": str(e)})

    def _send(self, code, payload, ctype="application/json", headers=None):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        headers = dict(headers or {})
        # Over the phone's connection, text goes compressed: the board's list shrinks to about a sixth.
        if (len(data) > 1024 and ctype.startswith(("application/json", "text/"))
                and "gzip" in (self.headers.get("Accept-Encoding") or "") and self._from() == "remote"):
            data = gzip.compress(data, 6)
            headers["Content-Encoding"] = "gzip"
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _send_file(self, relpath, download=None):
        """A PDF, image or recording from job-search/, with Range support so video can seek."""
        try:
            path = iv.resolve(relpath)
        except iv.Refused:
            return self._send(403, {"error": "not allowed"})
        ctype = iv.FILE_TYPES.get(path.suffix.lower())
        if not ctype:
            return self._send(403, {"error": "not allowed"})
        if not path.is_file():
            return self._send(404, {"error": "This file no longer exists."})
        size = path.stat().st_size
        rng = pr.parse_range(self.headers.get("Range"), size)
        start, end = rng or (0, size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("X-Content-Type-Options", "nosniff")
        if download:
            self.send_header("Content-Disposition", f'attachment; filename="{download}"')
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        try:
            offset = start
            while offset <= end:
                with open(path, "rb") as f:  # reopened per block: a paused player must not block deleting
                    f.seek(offset)
                    block = f.read(min(end - offset + 1, 1 << 20))
                if not block:
                    break
                self.wfile.write(block)
                offset += len(block)
        except (ConnectionError, FileNotFoundError):
            pass  # the video player drops ranges it no longer needs, or the recording was just deleted

    def _stream(self, sid):
        """A session's output as one JSON object per line, from after chunk X-Term-From, until it ends."""
        session = TERMS.get(sid)
        if not session:
            return self._send(404, {"error": "no such session"})
        try:
            sent = int(self.headers.get("X-Term-From") or 0)
        except ValueError:
            return self._send(400, {"error": "bad request"})
        replay_up_to = session.delivered
        self.send_response(200)
        self.send_header("Content-Type", "application/x-ndjson")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        try:
            while True:
                chunks, alive = session.read_since(sent, timeout=10)
                lines = [{"n": n, "d": text, "old": n <= replay_up_to} for n, text in chunks]
                if chunks:
                    sent = chunks[-1][0]
                    session.delivered = max(session.delivered, sent)
                if not alive:
                    lines.append({"end": True})
                payload = "".join(json.dumps(line) + "\n" for line in lines) or "{}\n"  # {} keeps it alive
                self.wfile.write(payload.encode())
                self.wfile.flush()
                if not alive or TERMS.get(sid) is not session:
                    return
        except (ConnectionError, OSError):
            pass  # the page switched tabs or closed


class Server(ThreadingHTTPServer):
    """Holds its port alone. By default on Windows two servers can listen on one port and requests then
    reach either of them, so a clash shows up as the wrong page instead of an error."""
    allow_reuse_address = sys.platform != "win32"
    # The page asks for about ten files at once. With the default of 5 waiting connections some are refused,
    # which the phone sees as scripts that failed to load and a board with no columns.
    request_queue_size = 128

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows only
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def main():
    p = argparse.ArgumentParser(description="Kanban board for the job-search tracker")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--no-open", action="store_true", help="don't open a browser")
    a = p.parse_args()
    t.connect(readonly=False).close()  # rebuild jobs.db from the dump if it's missing
    global SPEECH
    SPEECH = bs.Reader(port=a.port)  # a clip folder per port, so two boards don't clear each other's
    url = f"http://127.0.0.1:{a.port}/"
    global SERVER
    if workspace.name():
        os.environ["JOBSEARCH_WORKSPACE"] = workspace.name()  # the Claude windows started from here use the same workspace
    try:
        srv = SERVER = Server(("127.0.0.1", a.port), Handler)
    except OSError as e:
        sys.exit(f"Port {a.port} is already in use ({e}). If the board is running, open {url} ; "
                 "otherwise stop the other server or pass --port.")
    print(f"Job board on {url}  (Ctrl+C to stop)")
    # A recording cut off by a closed tab or a board restart becomes a video, as practice.py does at its start.
    threading.Thread(target=pr.recover_interrupted, args=(pr.SESSIONS,), daemon=True).start()
    if ra.url():
        print(f"On your phone: {ra.url()}")
    if not a.no_open:
        threading.Timer(0.5, webbrowser.open, (url,)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        TERMS.close_all()  # sessions inside the board end with it
        SPEECH.close()
        DICTATION.close()
        ANSWERS.close()


if __name__ == "__main__":
    main()
