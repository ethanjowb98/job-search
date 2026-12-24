"""The Profile: who you are, your search rules (pay by work setup, where you'll work) and your standard
application answers, plus a resume file and a photo. First run walks through it (the page's onboarding).

    get()                        the profile with defaults filled in, its completeness and what's attached
    change({"sections": {...}})  save whole sections; {"finish": true} marks setup done
    read_resume(name, data)      keep the file and return the fields found in it (nothing is saved to the profile)
    set_photo(data) / photo()    the profile picture
    reset()                      delete everything above

Kept in db/profile.json (+ db/profile/ for the two files). Nothing here goes anywhere but your disk.
"""
import io
import json
import re
import zipfile
from datetime import date

from jobboard import paths
from jobboard.core import JsonStore, Problem

FOLDER = paths.DATA
STORE = JsonStore("profile.json", "profile", dict)
FILES = "profile"                       # subfolder for the resume and the photo
RESUME_TYPES = (".pdf", ".docx", ".md", ".txt")
MAX_RESUME, MAX_PHOTO = 5 * 1024 * 1024, 2 * 1024 * 1024
PHOTOS = {b"\x89PNG": ("png", "image/png"), b"\xff\xd8\xff": ("jpg", "image/jpeg"), b"RIFF": ("webp", "image/webp")}

# A new profile starts neutral; the page (or /setup-workspace) fills it in.
DEFAULTS = {
    "personal": {"name": "", "headline": "", "email": "", "phone": "", "location": "", "address": "", "years": "",
                 "linkedin": "", "portfolio": "", "languages": ""},
    "rules": {
        "roles": "", "home": "", "timezone": "any", "parttime": False, "no_pay": "keep",
        "comp": [{"setup": "any", "detail": "", "kind": "min", "amount": None, "tolerance": 0}],
        "setups": ["remote", "hybrid", "onsite"],
        "onsite_places": [], "remote_regions": [], "excluded_regions": [],
        "relocate": False, "countries": [],
        "skip_industries": [], "skip_employers": []},
    "answers": {"current_pay": "", "desired_pay": "", "start": "Immediately", "authorization": "", "last_employer": "",
                "degree": ""},
    "prefs": {"browser_profile": "", "reduce_motion": False},
    "meta": {"onboarded": False, "resume": None, "photo": None},
}
SETUPS, KINDS, TIMEZONES, NO_PAY = {"remote", "hybrid", "onsite", "relocation", "any"}, {"min", "median", "none"}, {"any", "day"}, {"keep", "skip"}
EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _folder():
    return FOLDER / FILES


def _merged(saved):
    return {s: {**d, **saved.get(s, {})} for s, d in DEFAULTS.items()}


def completeness(p):
    """Percent of the things worth having filled in (resume, name, contact, address, a pay rule, start date)."""
    have = [p["meta"]["resume"], p["personal"]["name"], p["personal"]["email"], p["personal"]["phone"],
            p["personal"]["location"], p["personal"]["address"], p["rules"]["comp"], p["answers"]["start"],
            p["meta"]["photo"]]
    return round(100 * sum(bool(x) for x in have) / len(have))


def get():
    with STORE.lock:
        p = _merged(STORE.read(FOLDER))
    return {**p, "completeness": completeness(p)}


# ---------------------------------------------------------------- saving

def _text(v, limit=300):
    return str(v if v is not None else "").strip()[:limit]


def _list(v):
    if not isinstance(v, list):
        raise Problem("expected a list")
    return [x for x in (_text(i) for i in v) if x][:50]


def _money(v, what):
    if v in (None, ""):
        return None
    try:
        n = float(str(v).replace(",", ""))
    except ValueError:
        raise Problem(f"{what}: enter a number") from None
    if n < 0:
        raise Problem(f"{what}: can't be negative")
    return int(n) if n == int(n) else n


def _comp_row(r):
    if not isinstance(r, dict) or r.get("setup") not in SETUPS or r.get("kind") not in KINDS:
        raise Problem("each pay rule needs a work setup and a rule type")
    amount = _money(r.get("amount"), "Amount") if r["kind"] == "min" else None
    if r["kind"] == "min" and not amount:
        raise Problem("a minimum needs an amount above 0")
    tolerance = 0 if r["kind"] == "none" else _money(r.get("tolerance"), "Tolerance") or 0
    return {"setup": r["setup"], "detail": _text(r.get("detail"), 80), "kind": r["kind"], "amount": amount,
            "tolerance": tolerance}


def _clean(section, v):
    """One section's values, cut down to the keys it has and checked. Raises Problem with what to fix."""
    if not isinstance(v, dict):
        raise Problem("bad request")
    keys, out = DEFAULTS[section], {}
    for k in (k for k in v if k in keys):
        out[k] = _text(v[k]) if isinstance(keys[k], str) else v[k]
    if section == "personal":
        if out.get("email") and not EMAIL.match(out["email"]):
            raise Problem("Email: enter an address like name@example.com")
        if out.get("years") and not re.fullmatch(r"\d{1,2}", out["years"]):
            raise Problem("Years of experience: enter a whole number")
    elif section == "rules":
        for k in ("setups", "onsite_places", "remote_regions", "excluded_regions", "countries", "skip_industries",
                  "skip_employers"):
            if k in out:
                out[k] = _list(out[k])
        if "comp" in out:
            if not isinstance(out["comp"], list):
                raise Problem("expected a list")
            out["comp"] = [_comp_row(r) for r in out["comp"]][:30]
        if set(out.get("setups", ())) - {"remote", "hybrid", "onsite"}:
            raise Problem("unknown work setup")
        for k, allowed in (("timezone", TIMEZONES), ("no_pay", NO_PAY)):
            if k in out and out[k] not in allowed:
                raise Problem(f"{k}: unknown choice")
        for k in ("parttime", "relocate"):
            if k in out:
                out[k] = bool(out[k])
    elif section == "prefs" and "reduce_motion" in out:
        out["reduce_motion"] = bool(out["reduce_motion"])
    return out


def change(body):
    """Save whole sections ({"sections": {"personal": {...}}}); "finish": true marks setup done. All or nothing."""
    sections = body.get("sections") or {}
    if not isinstance(sections, dict) or set(sections) - {"personal", "rules", "answers", "prefs"}:
        raise Problem("bad request")
    clean = {s: _clean(s, v) for s, v in sections.items()}
    with STORE.lock:
        saved = STORE.read(FOLDER)
        for s, v in clean.items():
            saved[s] = {**saved.get(s, {}), **v}
        if body.get("finish"):
            saved["meta"] = {**saved.get("meta", {}), "onboarded": True}
        _save(saved)
    return get()


def _save(saved):
    FOLDER.mkdir(parents=True, exist_ok=True)
    STORE.write(FOLDER, saved)


def _meta(**kw):
    with STORE.lock:
        saved = STORE.read(FOLDER)
        saved["meta"] = {**saved.get("meta", {}), **kw}
        _save(saved)


# ---------------------------------------------------------------- resume

def _text_of(name, data):
    """The text of a resume file, or (None, why not). PDFs need the optional pypdf package."""
    ext = name.lower().rsplit(".", 1)[-1]
    try:
        if ext in ("md", "txt"):
            return data.decode("utf-8-sig", "replace"), ""
        if ext == "docx":
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                xml = z.read("word/document.xml").decode("utf-8", "replace")
            return re.sub(r"<[^>]+>", " ", re.sub(r"</w:p>", "\n", xml)), ""
        import pypdf  # shortcut: PDFs are read only when pypdf is installed; scanned PDFs have no text anyway
        return "\n".join(pg.extract_text() or "" for pg in pypdf.PdfReader(io.BytesIO(data)).pages), ""
    except ImportError:
        return None, "This PDF is saved, but reading PDFs needs the pypdf package. Fill the fields in by hand."
    except Exception:
        return None, "That file couldn't be read (damaged, password-protected or scanned). Try another, or fill the fields in by hand."


def fields_from(text):
    """Best-effort name, headline, contact, links and years from the top of a resume. Returns (fields, check),
    where check lists the fields that are guesses."""
    lines = [re.sub(r"[#*_`>]", "", ln).strip() for ln in text.splitlines()]
    lines = [ln for ln in lines if ln and ln.lower() != "header"][:40]
    f, check = {}, []
    head = next((ln for ln in lines if not re.search(r"@|\d{5}", ln) and len(ln) < 160), "")
    parts = re.split(r"\s[—–]\s", head, maxsplit=1)
    name, rest = re.split(r"\s\|\s", parts[0], maxsplit=1)[0], (parts[1] if len(parts) > 1 else "")
    if name and len(name.split()) <= 5:
        f["name"] = name.strip()
        if rest:
            f["headline"] = rest.split("|")[0].strip()
    blob = "\n".join(lines)
    for k, rx in (("email", r"[\w.+-]+@[\w-]+\.[\w.-]+"), ("phone", r"\+?\d[\d ()-]{7,}\d"),
                  ("linkedin", r"(?:https?://)?(?:www\.)?linkedin\.com/in/[\w-]+"),
                  ("portfolio", r"(?:https?://)?(?:www\.)?github\.com/[\w-]+")):
        m = re.search(rx, blob)
        if m:
            f[k] = m.group(0)
    place = next((p.strip() for ln in lines[:8] for p in re.split(r"\s\|\s|\s·\s", ln)
                  if "," in p and "@" not in p and not re.search(r"\d{4}|http|\|", p) and len(p) < 60), "")
    if place:
        f["location"] = place
        check.append("location")
    y = re.search(r"(\d{1,2})\+?\s*years", text, re.I)
    if y:
        f["years"] = y.group(1)
        check.append("years")
    return f, check


def read_resume(name, data):
    """Keep the file as the profile's resume and report what it says. The profile itself isn't changed."""
    name = (name or "").replace("\\", "/").rsplit("/", 1)[-1][:120]
    if not name.lower().endswith(RESUME_TYPES):
        raise Problem("That file type isn't supported. Use PDF, DOCX, Markdown or text.")
    if not data or len(data) > MAX_RESUME:
        raise Problem("That file is empty or over 5 MB. Export a smaller copy and try again.")
    text, note = _text_of(name, data)
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("resume.*"):
        old.unlink()
    (folder / ("resume." + name.rsplit(".", 1)[-1].lower())).write_bytes(data)
    _meta(resume={"name": name, "saved": date.today().isoformat(), "size": len(data)})
    fields, check = fields_from(text) if text else ({}, [])
    return {"fields": fields, "check": check, "note": note, "profile": get()}


def remove_resume():
    for old in _folder().glob("resume.*"):
        old.unlink()
    _meta(resume=None)
    return get()


# ---------------------------------------------------------------- photo

def set_photo(data):
    if not data or len(data) > MAX_PHOTO:
        raise Problem("That image is empty or over 2 MB.")
    kind = next((v for magic, v in PHOTOS.items() if data.startswith(magic)), None)
    if not kind or (kind[0] == "webp" and data[8:12] != b"WEBP"):
        raise Problem("Use a PNG, JPG or WebP image.")
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("photo.*"):
        old.unlink()
    (folder / ("photo." + kind[0])).write_bytes(data)
    _meta(photo=kind[0])
    return get()


def photo():
    """(bytes, content type) of the picture, or None."""
    for ext, ctype in (v for v in PHOTOS.values()):
        path = _folder() / ("photo." + ext)
        if path.is_file():
            return path.read_bytes(), ctype
    return None


def remove_photo():
    for old in _folder().glob("photo.*"):
        old.unlink()
    _meta(photo=None)
    return get()


def reset():
    """Delete the profile, its resume and its photo. Applications and everything else stay."""
    with STORE.lock:
        STORE.write(FOLDER, {})
    for f in _folder().glob("*"):
        f.unlink()
    return get()


def export():
    """The profile as a JSON document, for download."""
    return json.dumps(get(), indent=1, ensure_ascii=False).encode()
