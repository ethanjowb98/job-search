"""Highlights on the documents shown in the job board's reading window. They are kept in `highlights.json`
beside the document, so the document itself is never changed. A highlight finds its passage the way a
comment does (features/comments.py): by the passage's text as shown, plus a few characters on each side.

Highlights never overlap: the page replaces the ones a new highlight runs into with one covering them all.
"""
import secrets

from jobboard.features import comments as bc
from jobboard.core import JsonStore

FILE = "highlights.json"
STORE = JsonStore(FILE, "highlights")
COLORS = ("yellow", "green", "blue", "pink")
MAX_QUOTE = 5000


def read(store):
    """Every highlight in one highlights.json. A file that can't be read is reported, never overwritten."""
    return STORE.read(store.parent)


def write(store, highlights):
    STORE.write(store.parent, highlights)


def for_document(relpath):
    path = bc.document(relpath)
    with STORE.lock:
        return [h for h in read(path.parent / FILE) if h.get("doc") == path.name]


def added(body, name):
    """The new highlight the page described, or Problem."""
    quote, color, start = body.get("quote"), body.get("color"), body.get("start")
    if color not in COLORS:
        raise bc.Problem("Unknown color.")
    if not isinstance(quote, str) or not quote.strip():
        raise bc.Problem("The quote is empty.")
    if len(quote) > MAX_QUOTE:
        raise bc.Problem(f"Select a shorter passage (up to {MAX_QUOTE:,} characters).")
    return {"id": secrets.token_hex(4), "doc": name, "color": color, "quote": quote,
            "prefix": bc.field(body, "prefix"), "suffix": bc.field(body, "suffix"),
            "start": start if type(start) is int and start >= 0 else 0, "at": bc.now()}


def change(body):
    """Apply one change from the page and return the document's highlights afterwards.
    {"path", "action": "add", "color", "quote", ..., "replace": [ids]} or {"path", "action": "delete", "ids": [ids]}."""
    if not isinstance(body, dict) or not isinstance(body.get("path"), str):
        raise bc.Problem("Bad request.")
    path, action = bc.document(body["path"]), body.get("action")
    if action not in ("add", "delete"):
        raise bc.Problem("Unknown action.")
    gone = body.get("replace" if action == "add" else "ids", [])
    if not isinstance(gone, list) or not all(isinstance(i, str) for i in gone):
        raise bc.Problem("Bad request.")
    new = [added(body, path.name)] if action == "add" else []
    store = path.parent / FILE
    with STORE.lock:
        kept = [h for h in read(store) if not (h.get("doc") == path.name and h.get("id") in gone)] + new
        write(store, kept)
        return [h for h in kept if h.get("doc") == path.name]
