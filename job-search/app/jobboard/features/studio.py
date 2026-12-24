"""The Recorder: your own video scripts, and the takes recorded from them.

Scripts are in job-search/studio/scripts.json. A take is an ordinary practice session folder whose
questions.json names the script (`script_id`), so recording, conversion, review and delete are the practice
recorder's own. A take's name and "best" mark are in take.json beside it.

    change(body)            add, save or delete a script, or rename / mark a take
    takes(script_id)        its recorded takes, newest first
    export(folder)          the take without the calibration seconds, for sending
"""
import json
import os
import shutil
import subprocess
import threading
from datetime import datetime

from jobboard.core import JsonStore, Problem
from jobboard.features import interview as iv

PURPOSES = ("intro", "rehearsal", "other")
TITLE_MAX, BRIEF_MAX, TEXT_MAX = 120, 2000, 20_000
SECONDS = (10, 1800)
STORE = JsonStore("scripts.json", "scripts", kind=dict)
TAKE = "take.json"
_export_lock = threading.Lock()


def home():
    return iv.JOBS / "studio"


def scripts():
    """Every script, newest change first, each with its number as `id`."""
    found = [{**entry, "id": int(key)} for key, entry in STORE.read(home()).items() if key.isdigit()]
    return sorted(found, key=lambda s: (s.get("updated") or "", s["id"]), reverse=True)


def get(script_id):
    entry = STORE.read(home()).get(str(script_id))
    return {**entry, "id": int(script_id)} if entry else None


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _fields(body):
    """The script fields a request may set, checked."""
    out = {}
    for key, limit in (("title", TITLE_MAX), ("brief", BRIEF_MAX), ("text", TEXT_MAX)):
        if key in body:
            value = str(body[key] or "").replace("\r\n", "\n").strip()
            if len(value) > limit:
                raise Problem(f"The {'script' if key == 'text' else key} is longer than {limit} characters.")
            out[key] = value
    if "title" in out and not out["title"]:
        raise Problem("A script needs a title.")
    if "purpose" in body:
        if body["purpose"] not in PURPOSES:
            raise Problem("Purpose must be one of: " + ", ".join(PURPOSES))
        out["purpose"] = body["purpose"]
    if "seconds" in body:
        try:
            seconds = int(body["seconds"])
        except (TypeError, ValueError):
            raise Problem("The limit should be a number of seconds.") from None
        if not SECONDS[0] <= seconds <= SECONDS[1]:
            raise Problem(f"The limit must be between {SECONDS[0]} and {SECONDS[1]} seconds.")
        out["seconds"] = seconds
    return out


def update(script_id, fields, touch=True):
    """Writes already-checked fields into one script."""
    with STORE.lock:
        found = STORE.read(home())
        entry = found.get(str(script_id))
        if entry is None:
            raise Problem("That script is gone.", 404)
        entry.update(fields)
        if touch:
            entry["updated"] = _now()
        STORE.write(home(), found)


def save(script_id, body):
    update(script_id, _fields(body))


def add(body):
    fields = {"title": "New script", "purpose": "intro", "brief": "", "text": "", "seconds": 60, "session": None,
              **_fields(body)}
    with STORE.lock:
        home().mkdir(parents=True, exist_ok=True)
        found = STORE.read(home())
        # a number a take already points at is never reused
        used = [int(k) for k in found if k.isdigit()] + [s["script_id"] for s in iv.sessions() if s["script_id"]]
        number = max(used, default=0) + 1
        found[str(number)] = {**fields, "created": _now(), "updated": _now()}
        STORE.write(home(), found)
    return number


def delete(script_id):
    if takes(script_id):
        raise Problem("This script has takes. Delete them first.", 409)
    with STORE.lock:
        found = STORE.read(home())
        if found.pop(str(script_id), None) is None:
            raise Problem("That script is gone.", 404)
        STORE.write(home(), found)


# ---------------------------------------------------------------- takes

def meta(folder):
    data = iv.read_json(folder / TAKE)
    return {"name": str(data.get("name") or "")[:TITLE_MAX], "best": bool(data.get("best"))}


def _write_meta(folder, data):
    store = folder / TAKE
    if not data["name"] and not data["best"]:
        return store.unlink(missing_ok=True)
    draft = store.with_name(TAKE + ".tmp")
    draft.write_text(json.dumps(data) + "\n", encoding="utf-8")
    os.replace(draft, store)


def span(folder):
    """(start, end) of the speaking part in seconds, from the recorder's events, or None."""
    events = iv.read_json(folder / "events.json").get("events")
    try:
        start = next(float(e["t"]) for e in events if e["type"] == "answer_start")
        end = max(float(e["t"]) for e in events if e["type"] == "answer_end")
    except (StopIteration, ValueError, KeyError, TypeError):
        return None
    return (start, end) if end > start else None


def takes(script_id, found=None):
    """The script's takes, newest first: its sessions with a recording, or a review of one since deleted."""
    out = []
    for s in iv.sessions() if found is None else found:
        if s["script_id"] != int(script_id):
            continue
        folder = iv.sessions_root() / s["id"]
        part = span(folder)
        out.append({**s, **meta(folder), "seconds": round(part[1] - part[0]) if part else None})
    return out


def change_take(body):
    folder = iv.session_folder(body.get("folder"))
    script_id = iv.read_json(folder / "questions.json").get("script_id") if folder else None
    if not script_id:
        raise Problem("That take is gone.", 404)
    data = meta(folder)
    if "name" in body:
        data["name"] = " ".join(str(body["name"] or "").split())[:TITLE_MAX]
    if "best" in body:
        data["best"] = bool(body["best"])
        if data["best"]:  # one best per script
            for other in takes(script_id):
                if other["id"] != folder.name and other["best"]:
                    path = iv.sessions_root() / other["id"]
                    _write_meta(path, {**meta(path), "best": False})
    _write_meta(folder, data)


def change(body):
    """The page's edits. Returns the script's number where there is one."""
    action = body.get("action")
    if action == "add":
        return add(body)
    if action == "take":
        return change_take(body)
    try:
        script_id = int(body.get("id"))
    except (TypeError, ValueError):
        raise Problem("Bad request.") from None
    if action == "save":
        save(script_id, body)
    elif action == "delete":
        delete(script_id)
    else:
        raise Problem("Bad request.")
    return script_id


# ---------------------------------------------------------------- download

def export(folder):
    """The file to send: the recording cut to the speaking part, made on first use. The whole recording
    stays, for the review. Without events to cut by, the recording itself."""
    source, out = folder / "recording.mp4", folder / "export.mp4"
    with _export_lock:
        if not source.is_file():
            raise Problem("There is no finished MP4 for this take.", 404)
        if out.is_file() and out.stat().st_mtime >= source.stat().st_mtime:
            return out
        part = span(folder)
        if not part:
            return source
        ffmpeg = shutil.which("ffmpeg")
        if not ffmpeg:
            raise Problem("ffmpeg isn't on PATH, so the take can't be trimmed.", 503)
        tmp = folder / "export.tmp.mp4"
        run = subprocess.run(
            [ffmpeg, "-y", "-v", "error", "-ss", f"{part[0]:.3f}", "-i", str(source), "-t", f"{part[1] - part[0]:.3f}",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "23", "-pix_fmt", "yuv420p", "-c:a", "aac",
             "-b:a", "128k", "-movflags", "+faststart", str(tmp)], capture_output=True, text=True)
        if run.returncode:
            tmp.unlink(missing_ok=True)
            raise Problem("Couldn't trim the take: " + (run.stderr.strip()[-300:] or "ffmpeg failed"), 500)
        os.replace(tmp, out)
        return out


def fingerprint():
    """Changes when a script or a take's mark changes, so the board refreshes."""
    root = iv.sessions_root()
    marks = sorted(root.glob("*/" + TAKE)) if root.is_dir() else []
    return repr((iv.mtime(STORE.path(home())), [(p.parent.name, iv.mtime(p)) for p in marks]))
