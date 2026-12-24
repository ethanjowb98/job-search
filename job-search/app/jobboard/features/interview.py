"""Interview data for the job board: prep documents, practice sessions, and a safe reader for the
files they link to. Read-only. Python standard library, plus the `markdown` package when installed
(without it, documents show as plain text).

Documents can contain text pasted from outside sources (job postings, company decks), and the board
page can start Claude, so rendered HTML is rebuilt from an allowlist: no raw HTML, scripts or event
handlers, and links only to the web or to allowed files inside job-search/.
"""
import html
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path

from jobboard import paths
from urllib.parse import quote, unquote

try:
    import markdown
except ImportError:  # the reader falls back to plain text
    markdown = None

JOBS = paths.JOBS  # job-search/
STAGE = ("screening", "interview")  # statuses that get the Prep / Practice / Review buttons
TEXT_TYPES = {".md", ".txt", ".ts", ".js", ".py", ".json", ".csv"}  # shown in the reading window
FILE_TYPES = {".pdf": "application/pdf", ".mp4": "video/mp4", ".webm": "video/webm",  # opened in a new tab
              ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg"}
MAX_TEXT = 2 * 1024 * 1024
STALE_RECORDING_S = 120  # a .webm untouched this long was interrupted, not still recording
QUIZ = "quiz.json"  # a prep folder's study quiz (see features/quiz.py)
READING = "reading.json"  # which of a folder's documents are being read or done (see features/reading.py)
# Prep folders that belong to no company, shown in the board's Library: (folder, name). Add new ones at the
# end: a pack's position is its number in a running quiz session.
PACKS = (("automation-architecture", "Automation architecture"), ("qa-concepts", "QA concepts"),
         ("websocket-prep", "WebSockets"))


def prep_root():
    return JOBS / "interview-prep"


def sessions_root():
    return JOBS / "interview-practice" / "sessions"


def rel(path):
    return path.relative_to(JOBS).as_posix()


def mtime(path):
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return 0


def norm(text):
    return re.sub(r"[^a-z0-9]", "", (text or "").lower())


def same_company(name, company):
    """True when `name` (a folder or a session's company) is the company, or its leading words:
    "iscale" matches "iScale Solutions", "tp-icap" matches "TP ICAP", "codev" not "Codeveloper"."""
    words = re.findall(r"[a-z0-9]+", (company or "").lower())
    target = norm(name)
    return bool(target) and any("".join(words[:k]) == target for k in range(1, len(words) + 1))


# ---------------------------------------------------------------- prep documents

def prep_folder(company, materials):
    root = prep_root()
    named = re.search(r"interview-prep/([\w.-]+)/", materials or "")
    if named and (root / named.group(1)).is_dir():
        return root / named.group(1)
    if not root.is_dir():
        return None
    found = [d for d in root.iterdir() if d.is_dir() and same_company(d.name, company)]
    return max(found, key=lambda d: len(norm(d.name))) if found else None


def title_of(path):
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:  # Windows tools may add a BOM
            for line in f:
                if line.startswith("# "):
                    return line[2:].strip()
    except OSError:
        pass
    return path.stem.replace("-", " ")


def prep_docs(company, materials):
    folder = prep_folder(company, materials)
    return folder_docs(folder) if folder else []


def folder_docs(folder):
    docs = sorted(folder.glob("*.md"), key=lambda p: (p.name.lower() != "readme.md", p.name.lower()))
    return [{"path": rel(p), "title": "Overview" if p.name.lower() == "readme.md" else title_of(p)}
            for p in docs]


# ---------------------------------------------------------------- study packs

def pack(number):
    """(folder, name) of the study pack with this number, counted from 1, or None when it has no documents."""
    if not 1 <= number <= len(PACKS):
        return None
    folder, name = PACKS[number - 1]
    folder = prep_root() / folder
    return (folder, name) if folder.is_dir() and folder_docs(folder) else None


# ---------------------------------------------------------------- application files

def material_pdfs(materials):
    """The PDFs in the tailored folders an application's materials name: resume, cover letter, then others."""
    root = JOBS / "resume" / "tailored"
    found = []
    for name in dict.fromkeys(re.findall(r"resume/tailored/([\w.-]+)", materials or "")):
        name = name.rstrip(".")  # a sentence's full stop; also rules out "." and ".."
        if not name or not (root / name).is_dir():
            continue
        for p in sorted((root / name).iterdir()):
            if p.suffix.lower() == ".pdf" and p.is_file():
                rank = 1 if re.search(r"(?i)cover", p.name) else 0 if re.search(r"(?i)resume", p.name) else 2
                found.append((rank, {"path": rel(p), "name": p.name,
                                     "title": ("Resume", "Cover letter", "PDF")[rank]}))
    return [f for _, f in sorted(found, key=lambda x: x[0])]


# ---------------------------------------------------------------- practice sessions

def read_json(path):
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_summary(path):
    data = read_json(path)
    score = data.get("content")
    out = {"content": score if isinstance(score, (int, float)) and 0 <= score <= 5 else None}
    for key in ("voice", "camera"):
        out[key] = str(data[key])[:20] if data.get(key) else None
    return out


def sessions():
    """Practice sessions, newest first: those with a recording, and reviewed ones whose recording was
    deleted. A recording still being written is left out."""
    root = sessions_root()
    out = []
    for folder in sorted(root.iterdir(), reverse=True) if root.is_dir() else []:
        if not (folder / "questions.json").is_file():
            continue
        mp4, webm, review = folder / "recording.mp4", folder / "recording.webm", folder / "review.md"
        reviewed = review.is_file()
        if mp4.is_file():
            video = mp4
        elif webm.is_file():
            if time.time() - webm.stat().st_mtime <= STALE_RECORDING_S:
                continue
            video = webm
        elif reviewed:
            video = None
        else:
            continue
        asked = read_json(folder / "questions.json")
        when = re.match(r"(\d{4}-\d{2}-\d{2})(?:-(\d{2})(\d{2}))?", folder.name)
        out.append({
            "id": folder.name,
            "tracker_id": asked.get("tracker_id"),
            "mode": asked.get("mode"),
            "script_id": asked.get("script_id") if type(asked.get("script_id")) is int else None,  # a Recorder take
            "ask_id": asked.get("ask_id"),
            "company": asked.get("company"),
            "date": when.group(1) if when else None,
            "time": f"{when.group(2)}:{when.group(3)}" if when and when.group(2) else None,
            "video": rel(video) if video else None,
            "interrupted": video == webm,
            "review": rel(review) if reviewed else None,
            "needs_review": bool(video) and (not reviewed or mtime(review) < mtime(video)),
            "summary": read_summary(folder / "summary.json") if reviewed else None,
        })
    return out


def session_folder(session_id):
    """The folder of a session named by the page, or None. Only a session folder itself qualifies."""
    root = sessions_root()
    if not re.fullmatch(r"[\w-][\w.-]*", session_id or ""):
        return None
    folder = root / session_id
    if folder.resolve().parent != root.resolve() or not (folder / "questions.json").is_file():
        return None
    return folder


def sessions_for(app, found=None):
    """A session belongs to the application named by its tracker_id; without one, to the company."""
    return [s for s in (sessions() if found is None else found)
            if (s["tracker_id"] == app["id"] if s["tracker_id"] is not None
                else same_company(s["company"], app["company"]))]


def latest_score(app, found):
    for s in sessions_for(app, found):
        if s["summary"] and s["summary"]["content"] is not None:
            return {"score": s["summary"]["content"], "date": s["date"]}
    return None


def unrecorded(app):
    """The newest session whose questions are still waiting to be recorded, or None. The phone has no
    other way back to it: its practice page opened on the laptop."""
    root = sessions_root()
    for folder in sorted(root.iterdir(), reverse=True) if root.is_dir() else []:
        if not (folder / "questions.json").is_file() or any(
                (folder / name).exists() for name in ("recording.mp4", "recording.webm", "review.md")):
            continue
        asked = read_json(folder / "questions.json")
        if sessions_for(app, [{"tracker_id": asked.get("tracker_id"), "company": asked.get("company")}]):
            return folder.name
    return None


def panel(app):
    """What the card's side panel shows under Interview."""
    mine = sessions_for(app)
    stage = app["status"] in STAGE
    return {"stage": stage, "docs": prep_docs(app["company"], app.get("materials")), "sessions": mine,
            "unrecorded": unrecorded(app), "can_review": stage and any(s["needs_review"] for s in mine)}


def artifacts(skill, app):
    """What an interview skill produces. The card is released when this changes."""
    if skill == "interview-prep":
        return tuple((d["path"], mtime(JOBS / d["path"])) for d in prep_docs(app["company"], app.get("materials")))
    if skill == "interview-practice":
        return tuple(s["id"] for s in sessions_for(app))
    if skill == "interview-quiz":
        folder = prep_folder(app["company"], app.get("materials"))
        return (mtime(folder / QUIZ),) if folder else ()
    return tuple((s["id"], mtime(JOBS / s["review"]) if s["review"] else 0) for s in sessions_for(app))


def fingerprint():
    """Changes when a prep document or a practice result changes, so the board refreshes."""
    docs = sorted(prep_root().glob("*/*.md")) if prep_root().is_dir() else []
    if prep_root().is_dir():
        docs += sorted(prep_root().glob("*/quiz*.json"))  # the quiz and the answers given so far
        docs += sorted(prep_root().glob("*/" + READING))
    root = sessions_root()
    asked = sorted(p.parent.name for p in root.glob("*/questions.json")) if root.is_dir() else []
    return repr(([(p.as_posix(), mtime(p)) for p in docs], asked,
                 [(s["id"], s["video"], s["needs_review"], s["summary"]) for s in sessions()]))


# ---------------------------------------------------------------- reading files

class Refused(Exception):
    pass


def resolve(relpath):
    """Absolute path for a job-search relative path, or Refused. The file may not exist."""
    relpath = (relpath or "").replace("\\", "/")
    if not relpath or relpath.startswith("/") or ":" in relpath or "\0" in relpath:
        raise Refused()
    path = (JOBS / relpath).resolve()
    if not path.is_relative_to(JOBS.resolve()):
        raise Refused()
    if path.is_dir():
        path = path / "README.md"
    if path.suffix.lower() not in TEXT_TYPES and path.suffix.lower() not in FILE_TYPES:
        raise Refused()
    return path


def link_target(href, base):
    """Attributes for a link found in a document that lives in folder `base`."""
    if re.match(r"(?i)(https?|mailto):", href):
        return {"href": href, "target": "_blank", "rel": "noopener noreferrer"}
    if href.startswith("#"):
        return {"href": "#", "data-anchor": unquote(href[1:])}
    path_part, _, anchor = href.partition("#")
    raw = unquote(path_part)
    if re.match(r"(?i)[a-z][a-z0-9+.-]*:", raw) or raw.startswith(("/", "\\")):
        return {"href": "#", "data-blocked": raw}
    target = (base / raw).resolve()
    if not target.is_relative_to(JOBS.resolve()):
        return {"href": "#", "data-blocked": raw}
    relpath = target.relative_to(JOBS.resolve()).as_posix()
    try:
        final = resolve(relpath)
    except Refused:
        return {"href": "#", "data-blocked": relpath}
    if final.suffix.lower() in FILE_TYPES and final.is_file():
        return {"href": "/file/" + quote(relpath), "target": "_blank", "rel": "noopener"}
    out = {"href": "#", "data-doc": relpath}
    if anchor:
        out["data-anchor"] = unquote(anchor)
    return out


class Clean(HTMLParser):
    """Rebuilds the converter's HTML from allowed tags and attributes only."""
    TAGS = {"h1", "h2", "h3", "h4", "h5", "h6", "p", "ul", "ol", "li", "table", "thead", "tbody", "tr", "th",
            "td", "a", "strong", "em", "b", "i", "code", "pre", "blockquote", "hr", "br", "img", "del", "sup"}
    VOID = {"hr", "br", "img"}

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base, self.out, self.open = base, [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.TAGS:
            return
        given = {k: v or "" for k, v in attrs}
        keep = {}
        if tag == "a" and "href" in given:
            keep = link_target(given["href"], self.base)
        elif tag == "img":
            target = link_target(given.get("src", ""), self.base)
            if not target.get("href", "").startswith("/file/"):  # no remote or missing images
                self.out.append(html.escape(given.get("alt", "")))
                return
            keep = {"src": target["href"], "alt": given.get("alt", "")}
        elif tag.startswith("h") and "id" in given:
            keep = {"id": "doc-" + given["id"]}  # prefixed so headings can't collide with board ids
        elif tag in ("th", "td") and re.fullmatch(r"text-align: (left|right|center);?", given.get("style", "")):
            keep = {"style": given["style"]}
        elif tag == "ol" and given.get("start", "").isdigit():
            keep = {"start": given["start"]}
        attributes = "".join(f' {k}="{html.escape(v)}"' for k, v in keep.items())
        self.out.append(f"<{tag}{attributes}>")
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open:
                last = self.open.pop()
                self.out.append(f"</{last}>")
                if last == tag:
                    break

    def handle_data(self, data):
        self.out.append(html.escape(data, quote=False))

    def result(self):
        self.close()
        return "".join(self.out) + "".join(f"</{t}>" for t in reversed(self.open))


def spaced(text):
    """Adds the blank line the converter needs before a table or list written straight under a line
    of text, which GitHub and editors show without one. Code blocks are left alone."""
    lines = text.split("\n")
    out, fence, first = [], None, ""  # first: the line that opened the current block
    for i, line in enumerate(lines):
        mark = re.match(r"\s*(```+|~~~+)", line)
        if fence:
            if mark and mark.group(1).startswith(fence):
                fence, first = None, ""
        elif mark:
            fence = mark.group(1)
        elif not line.strip() or line.startswith("#"):
            first = ""
        else:
            under = lines[i + 1] if i + 1 < len(lines) else ""
            table = line.startswith("|") and re.fullmatch(r"\|[\s:|-]*-[\s:|-]*", under)
            items = re.match(r"(?:[-*+]|1\.) +\S", line) and not re.match(r"\s|[-*+] |\d+\. |\||>", first)
            if first and (items or (table and not first.startswith("|"))):
                out.append("")
                first = line
            first = first or line
        out.append(line)
    return "\n".join(out)


def render_markdown(text, base):
    md = markdown.Markdown(extensions=["tables", "fenced_code", "sane_lists", "toc"])
    md.preprocessors.deregister("html_block")  # raw HTML is shown as text
    md.inlinePatterns.deregister("html")
    text = re.sub(r"(?m)^(\s*(?:[-*+]|\d+\.) )\[ \] ", "\\1\u2610 ", text)
    text = re.sub(r"(?m)^(\s*(?:[-*+]|\d+\.) )\[[xX]\] ", "\\1\u2611 ", text)
    cleaner = Clean(base)
    cleaner.feed(md.convert(spaced(text)))
    return cleaner.result()


def document(relpath):
    """(http_code, payload) for the reading window."""
    try:
        path = resolve(relpath)
    except Refused:
        return 403, {"error": "The board only opens documents, text files, PDFs and recordings inside job-search.",
                     "path": relpath}
    if not path.is_file():
        return 404, {"error": "This file no longer exists.", "path": relpath}
    shown = rel(path)
    if path.suffix.lower() in FILE_TYPES:
        return 200, {"path": shown, "title": path.name, "file": "/file/" + quote(shown)}
    if path.stat().st_size > MAX_TEXT:
        return 403, {"error": "This file is too large to show here.", "path": shown}
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    if path.suffix.lower() == ".md" and markdown:
        return 200, {"path": shown, "title": title_of(path), "html": render_markdown(text, path.parent)}
    return 200, {"path": shown, "title": path.name, "text": text}
