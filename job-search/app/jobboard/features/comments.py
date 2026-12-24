"""Comments on passages of the documents shown in the job board's reading window. They are kept in
`comments.json` beside the document, so the document itself is never changed. A comment starts a thread:
your note, then Claude's answers (features/answers.py) and your follow-ups.

A comment is tied to its passage by the passage's text as shown (not the Markdown source), plus a few
characters on each side to tell repeats apart. If the passage is rewritten, the comment is still listed.
One with an empty passage is about the document as a whole.

  python job-search/app/comments.py                    list every comment
  python job-search/app/comments.py tp-icap            only documents whose path contains this
  python job-search/app/comments.py reply <id> "text"  add an answer to a thread; the board shows it
                                                            (for more than one line, which a Windows shell
                                                            can cut off, put it in a UTF-8 file: @path)
"""
import datetime
import os
import secrets
import sys
from pathlib import Path

from jobboard.features import interview as iv
from jobboard.core import JsonStore, Problem  # noqa: F401  (Problem: callers use bc.Problem)

FILE = "comments.json"
STORE = JsonStore(FILE, "comments")
LIMITS = {"quote": 2000, "note": 5000, "reply": 20000, "heading": 200, "prefix": 100, "suffix": 100}
LOCK = STORE.lock


def document(relpath):
    """The Markdown file named by the page, or Problem."""
    try:
        path = iv.resolve(relpath)
    except iv.Refused:
        raise Problem("Comments only work on documents inside job-search.", 403) from None
    if path.suffix.lower() != ".md":
        raise Problem("Comments only work on Markdown documents.", 403)
    if not path.is_file():
        raise Problem("This document no longer exists.", 404)
    return path


def read(store):
    """Every comment in one comments.json. A file that can't be read is reported, never overwritten."""
    return STORE.read(store.parent)


def write(store, comments):
    STORE.write(store.parent, comments)


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M")


def field(given, key, required=False):
    value = given.get(key, "")
    if not isinstance(value, str):
        raise Problem(f"{key} must be text.")
    if required and not value.strip():
        raise Problem(f"The {key} is empty.")
    if len(value) > LIMITS[key]:
        raise Problem(f"The {key} is too long (up to {LIMITS[key]:,} characters).")
    return value


def thread(comment):
    """What was said after the note: [{"from": "claude" | "you", "text", "at"}]."""
    listed = comment.get("thread")
    if isinstance(listed, list):
        return [m for m in listed if isinstance(m, dict)]
    if comment.get("reply"):  # a comment answered before threads
        return [{"from": "claude", "text": comment["reply"], "at": comment.get("replied_at", "")}]
    return []


def say(comment, who, text):
    comment["thread"] = thread(comment) + [{"from": who, "text": text, "at": now()}]
    comment.pop("reply", None)
    comment.pop("replied_at", None)


def for_document(relpath):
    path = document(relpath)
    with LOCK:
        return [c for c in read(path.parent / FILE) if c.get("doc") == path.name]


def change(body):
    """Apply one change from the page ({"path", "action": "add" | "edit" | "followup" | "read" | "delete", ...})
    and return the document's comments afterwards, a new one last."""
    if not isinstance(body, dict) or not isinstance(body.get("path"), str):
        raise Problem("Bad request.")
    path, action = document(body["path"]), body.get("action")
    store = path.parent / FILE
    with LOCK:
        comments = read(store)
        if action == "add":
            start = body.get("start")
            whole = body.get("about") == "document"
            comments.append({
                "id": secrets.token_hex(4), "doc": path.name,
                "quote": "" if whole else field(body, "quote", required=True), "prefix": field(body, "prefix"),
                "suffix": field(body, "suffix"), "heading": field(body, "heading"),
                "start": start if type(start) is int and start >= 0 else 0,
                "note": field(body, "note", required=True).strip(), "at": now()})
        elif action in ("edit", "followup", "read", "delete"):
            found = next((c for c in comments if c.get("doc") == path.name and c.get("id") == body.get("id")), None)
            if not found:
                raise Problem("This comment no longer exists.", 404)
            if action == "delete":
                comments.remove(found)
            elif action == "edit":
                found.update(note=field(body, "note", required=True).strip(), edited=now())
            else:
                if action == "followup":
                    say(found, "you", field(body, "note", required=True).strip())
                found.pop("unread", None)
        else:
            raise Problem("Unknown action.")
        write(store, comments)
        return [c for c in comments if c.get("doc") == path.name]


def stores():
    for folder, below, files in os.walk(iv.JOBS):
        below[:] = sorted(d for d in below if d not in ("node_modules", "vendor", ".git"))
        if FILE in files:
            yield Path(folder) / FILE


def reply(comment_id, text):
    """Add Claude's answer to a comment's thread, marked unread. Returns the document it is on."""
    answer = field({"reply": text}, "reply", required=True).strip()
    with LOCK:
        for store in stores():
            comments = read(store)
            for c in comments:
                if c.get("id") == comment_id:
                    say(c, "claude", answer)
                    c["unread"] = True
                    write(store, comments)
                    return iv.rel(store.parent / str(c.get("doc")))
    raise Problem(f"No comment with id {comment_id}.", 404)


def listing(match=""):
    """The comments as text, grouped by document."""
    out = []
    for store in stores():
        by_doc = {}
        for c in read(store):
            by_doc.setdefault(str(c.get("doc")), []).append(c)
        for name, comments in sorted(by_doc.items()):
            relpath = iv.rel(store.parent / name)
            if match.lower() not in relpath.lower():
                continue
            gone = "" if (store.parent / name).is_file() else "  (this document no longer exists)"
            out.append(f"job-search/{relpath}{gone}")
            for c in sorted(comments, key=lambda c: c.get("start") or 0):
                under = f" under \"{c['heading']}\"" if c.get("heading") else ""
                out.append(f"  [{c.get('id')}] {c.get('at')}{under}")
                said = [("on", c.get("quote")), ("comment", c.get("note"))]
                said += [("reply" if m.get("from") == "claude" else "follow-up", m.get("text")) for m in thread(c)]
                for label, words in said:
                    if words:
                        out.append(f"    {label}: " + str(words).replace("\n", "\n      "))
    return "\n".join(out) if out else "No comments."


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    args = argv[1:]
    if args[:1] in (["-h"], ["--help"]) or (args[:1] == ["reply"] and len(args) != 3) or (
            args[:1] != ["reply"] and len(args) > 1):
        print(__doc__)
        return 2
    try:
        if args[:1] == ["reply"]:
            text = Path(args[2][1:]).read_text(encoding="utf-8-sig") if args[2].startswith("@") else args[2]
            print(f"Replied to {args[1]} on job-search/{reply(args[1], text)}")
        else:
            print(listing(args[0] if args else ""))
    except (Problem, OSError, UnicodeError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
