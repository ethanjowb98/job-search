"""Study quizzes for the job board: `interview-prep/<company>/quiz.json`, written from that folder's
study documents, with the answers you gave kept beside it in `quiz-progress.json` and your requests for
more questions (made on the quiz page, fulfilled by /interview-quiz) in `quiz-requests.json`.

Check a quiz and list the requests:  python job-search/app/quiz.py <company folder>
Clear requests that are fulfilled:   python job-search/app/quiz.py <company folder> done <id> [<id> ...]
"""
import datetime
import json
import posixpath
import re
import secrets
import sys

from jobboard.features import interview as iv
from jobboard.core import JsonStore

QUIZ, PROGRESS, REQUESTS = iv.QUIZ, "quiz-progress.json", "quiz-requests.json"
PROGRESS_STORE = JsonStore(PROGRESS, "questions", dict)
REQUEST_STORE = JsonStore(REQUESTS, "requests")
TYPES = ("choice", "text", "say")
LIMITS = {"topic": 100, "note": 1000, "question": 100}
MAX_REQUESTS = 50
LOCK = REQUEST_STORE.lock
HEADINGS = {}  # document path -> (modified time, its heading anchors): rendering takes a while


def folder_for(name):
    """The prep folder with a quiz that the page named, or None."""
    if not re.fullmatch(r"[\w-][\w.-]*", name or ""):
        return None
    folder = iv.prep_root() / name
    if folder.resolve().parent != iv.prep_root().resolve() or not (folder / QUIZ).is_file():
        return None
    return folder


def text(value):
    return isinstance(value, str) and bool(value.strip())


def texts(value, least):
    return isinstance(value, list) and len(value) >= least and all(text(v) for v in value)


def source(folder, value):
    """(job-search relative path, anchor) for a question's source, which is relative to the quiz folder."""
    path, _, anchor = value.partition("#")
    return posixpath.normpath(posixpath.join(iv.rel(folder), path)), anchor


def headings(path):
    """The heading anchors of a study document (job-search relative), or None when it can't be shown."""
    stamp = (str(iv.JOBS), iv.mtime(iv.JOBS / path))
    if path not in HEADINGS or HEADINGS[path][0] != stamp:
        code, doc = iv.document(path)
        HEADINGS[path] = stamp, None if code != 200 else set(re.findall(r'<h\d id="doc-([^"]+)"', doc.get("html", "")))
    return HEADINGS[path][1]


def check(folder, question, seen):
    """What is wrong with one question, or None."""
    if not isinstance(question, dict):
        return "not an object"
    qid = question.get("id")
    if not text(qid) or qid in seen:
        return "needs an id that no other question has"
    seen.add(qid)
    for key in ("topic", "q", "source"):
        if not text(question.get(key)):
            return f"needs {key}"
    kind = question.get("type")
    if kind not in TYPES:
        return f"type must be one of {', '.join(TYPES)}"
    if kind == "choice":
        options, answer = question.get("options"), question.get("answer")
        if not texts(options, 2) or len(options) > 6 or len(set(options)) != len(options):
            return "needs 2 to 6 different options"
        if type(answer) is not int or not 0 <= answer < len(options):
            return "answer must be the position of the right option, from 0"
    if kind == "text" and not texts(question.get("accept"), 1):
        return "needs a list of accepted answers"
    if kind == "say" and not (text(question.get("model")) and texts(question.get("points"), 1)):
        return "needs a model answer and points"
    if kind != "say" and not text(question.get("why")):
        return "needs why"
    path, anchor = source(folder, question["source"])
    anchors = headings(path)
    if anchors is None:
        return f"source file not found: {path}"
    if anchor and iv.markdown and anchor not in anchors:
        return f"no heading #{anchor} in {path}"
    return None


def load(folder):
    """(title, usable questions, problems). A broken question is left out and reported."""
    try:
        data = json.loads((folder / QUIZ).read_text(encoding="utf-8-sig"))
        listed = data["questions"]
        assert isinstance(listed, list)
    except (OSError, ValueError, KeyError, TypeError, AssertionError) as e:
        return folder.name, [], [f"{QUIZ} can't be read: {e!r}"]
    good, problems, seen = [], [], set()
    for position, question in enumerate(listed, 1):
        wrong = check(folder, question, seen)
        if wrong:
            name = question.get("id") if isinstance(question, dict) else None
            problems.append(f"question {name or position}: {wrong}")
        else:
            good.append(question)
    return str(data.get("title") or folder.name), good, problems


def progress(folder):
    """{question id: {"right": n, "wrong": n, "last": "right" | "wrong", "at": date}}"""
    return PROGRESS_STORE.read(folder, lenient=True)


def record(folder, results):
    """Adds answers, [{"id": ..., "ok": bool}], to the saved progress. Returns how many were kept."""
    if not isinstance(results, list):
        raise ValueError("results must be a list")
    known = {q["id"] for q in load(folder)[1]}
    today = datetime.date.today().isoformat()
    with PROGRESS_STORE.lock:
        saved, kept = progress(folder), 0
        for r in results:
            if not (isinstance(r, dict) and r.get("id") in known and isinstance(r.get("ok"), bool)):
                continue
            entry = saved.setdefault(r["id"], {})
            outcome = "right" if r["ok"] else "wrong"
            entry.update({outcome: int(entry.get(outcome) or 0) + 1, "last": outcome, "at": today})
            kept += 1
        if kept:
            PROGRESS_STORE.write(folder, saved)
    return kept


def requests(folder):
    """What was asked for, oldest first: [{"id", "topic", "note", "question", "at"}]. A file that can't be
    read raises Problem (a ValueError), so it is never overwritten."""
    return REQUEST_STORE.read(folder)


def keep_requests(folder, listed):
    REQUEST_STORE.write(folder, listed)


def ask(folder, body):
    """One change from the quiz page, {"action": "add", "topic", "note", "question"} or
    {"action": "delete", "id"}. Returns the requests afterwards."""
    if not isinstance(body, dict) or body.get("action") not in ("add", "delete"):
        raise ValueError("Bad request.")
    with LOCK:
        listed = requests(folder)
        if body["action"] == "delete":
            listed = [r for r in listed if r.get("id") != body.get("id")]
        else:
            new = {}
            for key, limit in LIMITS.items():
                value = body.get(key, "")
                if not isinstance(value, str) or len(value) > limit:
                    raise ValueError(f"The {key} must be text of up to {limit:,} characters.")
                new[key] = value.strip()
            if not new["topic"] and not new["note"]:
                raise ValueError("Pick a topic or say what you want more of.")
            if len(listed) >= MAX_REQUESTS:
                raise ValueError(f"There are already {MAX_REQUESTS} requests. Update the quiz first.")
            listed.append({"id": secrets.token_hex(4), **new, "at": datetime.date.today().isoformat()})
        keep_requests(folder, listed)
    return listed


def fulfilled(folder, ids):
    """Removes the requests with these ids. Returns how many were removed."""
    with LOCK:
        listed = requests(folder)
        left = [r for r in listed if r.get("id") not in ids]
        keep_requests(folder, left)
    return len(listed) - len(left)


def waiting(folder):
    """The requests, or none when the file can't be read (the checker reports that)."""
    try:
        return requests(folder)
    except ValueError:
        return []


def summary(folder):
    """What the card shows, or None when the folder has no quiz."""
    if not folder or not (folder / QUIZ).is_file():
        return None
    _, questions, problems = load(folder)
    saved = progress(folder)
    last = [saved.get(q["id"], {}).get("last") for q in questions]
    return {"folder": folder.name, "total": len(questions), "known": last.count("right"),
            "missed": last.count("wrong"), "new": sum(x is None for x in last), "problems": len(problems),
            "requests": len(waiting(folder))}


def page_data(folder):
    title, questions, problems = load(folder)
    out = []
    for q in questions:
        path, anchor = source(folder, q["source"])
        out.append({**q, "source": {"path": path, "anchor": anchor}})
    return {"title": title, "questions": out, "progress": progress(folder), "problems": problems,
            "requests": waiting(folder)}


def main(argv):
    if len(argv) != 2 and not (len(argv) > 3 and argv[2] == "done"):
        print(__doc__)
        return 2
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    folder = folder_for(argv[1])
    if not folder:
        print(f"No {QUIZ} in {iv.prep_root() / argv[1]}")
        return 1
    if len(argv) > 2:
        try:
            print(f"Cleared {fulfilled(folder, argv[3:])} request(s).")
        except (ValueError, OSError) as e:
            print(e)
            return 1
        return 0
    _, questions, problems = load(folder)
    try:
        for r in requests(folder):
            about = f" (asked on question {r['question']})" if r.get("question") else ""
            print(f"Request [{r.get('id')}] {r.get('at')}, topic: {r.get('topic') or 'not set'}{about}"
                  + (f": {r['note']}" if r.get("note") else ""))
    except ValueError as e:
        problems.append(str(e))
    for p in problems:
        print(p)
    topics = {}
    for q in questions:
        topics[q["topic"]] = topics.get(q["topic"], 0) + 1
    print(f"{len(questions)} usable questions: " + ", ".join(f"{t} {n}" for t, n in topics.items()))
    if not iv.markdown:
        print("Headings weren't checked: the markdown package isn't installed.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
