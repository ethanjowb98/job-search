"""Reading status of the documents shown in the job board: to read, reading or read. Kept in
`reading.json` beside the documents, so a document is never changed. A document that isn't listed is
"to read"; the file goes away with its last entry.
"""
import datetime

from jobboard.features import interview as iv
from jobboard.core import JsonStore, Problem

STATUSES = ("todo", "reading", "read")
STORE = JsonStore(iv.READING, "documents", dict)
LOCK = STORE.lock


def read(store):
    """{document name: {"status", "at"}} from one reading.json. A file that can't be read is reported,
    never overwritten."""
    return STORE.read(store.parent)


def status_of(path):
    """The document's status. An unreadable file shows as "to read" rather than breaking the page."""
    try:
        status = read(path.parent / iv.READING).get(path.name, {}).get("status")
    except Problem:
        return "todo"
    return status if status in STATUSES else "todo"


def change(body):
    """Apply {"path", "status"} from the page and return the status now kept."""
    if not isinstance(body, dict) or not isinstance(body.get("path"), str):
        raise Problem("Bad request.")
    status = body.get("status")
    if status not in STATUSES:
        raise Problem(f"Reading status must be one of: {', '.join(STATUSES)}")
    try:
        path = iv.resolve(body["path"])
    except iv.Refused:
        raise Problem("Only documents inside job-search have a reading status.", 403) from None
    if path.suffix.lower() != ".md":
        raise Problem("Only Markdown documents have a reading status.", 403)
    if not path.is_file():
        raise Problem("This document no longer exists.", 404)
    store = path.parent / iv.READING
    with LOCK:
        listed = read(store)
        if status == "todo":
            listed.pop(path.name, None)
        else:
            listed[path.name] = {"status": status, "at": datetime.date.today().isoformat()}
        STORE.write(path.parent, listed)
    return status
