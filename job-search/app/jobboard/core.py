"""What every part of the job board's server shares: database access, the error a request can get, and
the JSON files kept beside documents (comments, highlights, reading status, quiz progress and requests).

    with db() as conn: ...            a read-only connection, closed afterwards
    one(sql, *args) / rows(sql, ...)  a single query
    raise Problem("message", 404)     refuse a request; the server turns it into that HTTP status
    STORE = JsonStore("x.json", "items")
    with STORE.lock: items = STORE.read(folder); ...; STORE.write(folder, items)
"""
import contextlib
import json
import os
import threading

from jobboard.features import interview as iv
import tracker as t


class Problem(ValueError):
    """A request the board refuses, with the HTTP status to answer it with. A ValueError, so code that
    already catches bad input catches this too."""

    def __init__(self, message, code=400):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- database

@contextlib.contextmanager
def db(readonly=True):
    conn = t.connect(readonly=readonly)
    try:
        yield conn
    finally:
        conn.close()


def one(sql, *args):
    """The first row of a read-only query, or None."""
    with db() as conn:
        return conn.execute(sql, args).fetchone()


def rows(sql, *args):
    """Every row of a read-only query."""
    with db() as conn:
        return conn.execute(sql, args).fetchall()


# ---------------------------------------------------------------- JSON files beside documents

def shown_path(path):
    """A path as messages show it: relative to job-search/ when it is inside."""
    try:
        return iv.rel(path)
    except ValueError:
        return path.name


class JsonStore:
    """One kind of JSON file kept in a folder, such as comments.json: {key: [objects]} or {key: {name: object}}.

    * A file that can't be read is reported (Problem, 500) and never overwritten, unless read(lenient=True),
      which treats it as empty and drops entries that aren't objects.
    * Writes go to a temporary file first, so a crash never leaves half a file.
    * The file is deleted when it has nothing left in it.
    Hold `lock` around a read followed by a write."""

    def __init__(self, filename, key, kind=list):
        self.filename, self.key, self.kind = filename, key, kind
        self.lock = threading.RLock()

    def path(self, folder):
        return folder / self.filename

    def _entries(self, listed):
        return listed if self.kind is list else listed.values()

    def read(self, folder, lenient=False):
        store = self.path(folder)
        if not store.is_file():
            return self.kind()
        try:
            listed = json.loads(store.read_text(encoding="utf-8-sig"))[self.key]
            if not isinstance(listed, self.kind):
                raise ValueError(f"{self.key} must be a {'list' if self.kind is list else 'mapping'} of objects")
            if not all(isinstance(e, dict) for e in self._entries(listed)):
                if not lenient:
                    raise ValueError(f"{self.key} must hold objects only")
                listed = ([e for e in listed if isinstance(e, dict)] if self.kind is list
                          else {k: v for k, v in listed.items() if isinstance(v, dict)})
        except (OSError, ValueError, KeyError, TypeError) as e:
            if lenient:
                return self.kind()
            raise Problem(f"{shown_path(store)} can't be read, so nothing was changed: {e}", 500) from None
        return listed

    def write(self, folder, items):
        store = self.path(folder)
        if not items:
            store.unlink(missing_ok=True)
            return
        draft = store.with_name(store.name + ".tmp")
        draft.write_text(json.dumps({self.key: items}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(draft, store)
