"""The practice page, served by the job board at /practice/<session folder>/, so recording a practice
interview or a video needs no server of its own. The page and its API are the ones practice.py serves
(interview-practice/), which still runs on its own when the board isn't up.

Each session folder gets one practice.Session, made on first use and kept while the board runs: it holds
the recording's progress (the next chunk expected). Restarting the board mid-recording loses that, and the
page then says the recording is not being saved; what arrived so far is converted to a video at the
board's next start (practice.recover_interrupted).

The interviewer's voice is the board's read-aloud worker (features/speech.py), so one Kokoro model is
loaded, not two.
"""
import threading
from urllib.parse import quote

from jobboard.core import Problem
from jobboard.features import interview as iv

import practice as pr

PAGE_HEADERS = {  # blob: and data: for the interviewer's voice clips; the camera needs no source
    "Content-Security-Policy": "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' "
                               "'unsafe-inline'; img-src 'self' data:; media-src 'self' blob: data:; "
                               "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'",
    "X-Frame-Options": "DENY"}


def path(session_id):
    """The page's address on the board, from its root."""
    return f"practice/{quote(session_id)}/"


class Host:
    def __init__(self):
        self.sessions = {}  # folder name -> practice.Session
        self.lock = threading.Lock()
        self.switching = threading.Lock()  # one delete or retry at a time, as in practice.py

    def get(self, session_id):
        """The Session for a session folder named in the address, or Problem 404."""
        folder = iv.session_folder(session_id)
        if not folder:
            raise Problem(pr.GONE, 404)
        with self.lock:
            session = self.sessions.get(folder.name)
            if not session or session.folder != folder.resolve():
                session = self.sessions[folder.name] = pr.Session(folder)
            return session

    def forget(self, session_id):
        with self.lock:
            self.sessions.pop(session_id, None)

    # ---- the page's calls; each returns (code, payload) as the board's routes do

    def chunk(self, session_id, seq, data):
        if not 0 < len(data) <= pr.MAX_CHUNK:
            raise Problem("bad chunk size")
        return self._answer(*self.get(session_id).add_chunk(int(seq), data))

    def events(self, session_id, body):
        if not self.get(session_id).save_events(body):
            raise Problem("bad events")
        return {"ok": True, "message": "saved"}

    def finish(self, session_id):
        return self._answer(*self.get(session_id).finish())

    def delete_or_retry(self, session_id, action, shown, stopped):
        """`shown`: the session the page says it is showing. An old tab must not act on another recording."""
        with self.switching:
            session = self.get(session_id)
            if shown != session.folder.name:
                raise Problem("This tab shows an earlier session. Reload the page.", 409)
            if action == "delete":
                return self._answer(*session.discard(stopped))
            code, msg, new = pr.retry_session(session, stopped)
            if not new:
                return self._answer(code, msg)
            with self.lock:
                self.sessions[new.folder.name] = new
            return {"ok": True, "message": msg, "next": "../" + quote(new.folder.name) + "/"}

    @staticmethod
    def _answer(code, msg):
        if code != 200:
            raise Problem(msg, code)
        return {"ok": True, "message": msg}
