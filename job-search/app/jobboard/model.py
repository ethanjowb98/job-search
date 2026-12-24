"""The board's model: its lanes, the statuses behind them, which drags do what, and which buttons each card
shows. The page draws all of this from what the server sends (/api/board, /api/app/<id>, /api/shortlist/<id>),
so a rule is written here once and nowhere else. Statuses themselves belong to tracker.py.
"""
import datetime as dt

import tracker as t

PRE_APPLY = ["saved", "on_hold", "backup"]       # tailored but not sent: "Mark applied" moves on from these
STAGE = ("screening", "interview")               # statuses with the interview section's Prep / Practice / Review
SHORTLIST_STATUSES = ["to vet", "vetted", "skipped"]
# Days without a touch before an in-flight card shows a badge: (stale, likely ghosted). None: never ghosted.
STALE = {"applied": (14, 30), "screening": (7, None), "interview": (7, None)}

# Lanes, left to right. kind "s": shortlist rows (no application yet); "a": applications by status.
LANES = [
    {"key": "to_vet", "label": "To vet", "hint": "shortlisted · run /job-vet", "kind": "s"},
    {"key": "vetted", "label": "Vetted", "hint": "passed /job-vet · run /resume-tailor", "kind": "s"},
    {"key": "saved", "label": "Tailored", "hint": "materials ready · not applied", "kind": "a"},
    {"key": "applied", "label": "Applied", "hint": "submitted · waiting to hear", "kind": "a"},
    {"key": "screening", "label": "Screening", "hint": "first contact / screen", "kind": "a"},
    {"key": "interview", "label": "Interview", "hint": "interview rounds", "kind": "a"},
    {"key": "offer", "label": "Offer", "hint": "offer on the table", "kind": "a"},
    {"key": "accepted", "label": "Accepted", "hint": "offer accepted", "kind": "a"},
    {"key": "on_hold", "label": "On hold", "hint": "paused", "kind": "a"},
    {"key": "backup", "label": "Backup", "hint": "kept in reserve", "kind": "a"},
    # shown only with "Show closed"
    {"key": "rejected", "label": "Rejected", "hint": "they said no", "kind": "a", "closed": True},
    {"key": "withdrawn", "label": "Withdrawn", "hint": "you pulled out", "kind": "a", "closed": True},
    {"key": "ghosted", "label": "Ghosted", "hint": "no reply", "kind": "a", "closed": True},
    {"key": "closed", "label": "Closed", "hint": "posting ended", "kind": "a", "closed": True},
    # always last
    {"key": "skipped", "label": "Skipped", "hint": "shortlisted, then skipped", "kind": "s"},
]
assert {l["key"] for l in LANES if l["kind"] == "a"} == set(t.STATUSES), "every application status needs a lane"
assert [l["key"] for l in LANES if l.get("closed")] == t.CLOSED, "closed lanes follow tracker.CLOSED"
LABEL = {l["key"]: l["label"] for l in LANES}

# What dropping a card on a lane does, checked in order; the first match wins. from/to are lane keys or "*";
# kind "s"/"a" is the card's. do: "skill:<id>" starts it, "form:<name>" opens a form, "move" changes status,
# "refuse" shows the message ({id} and {company} are filled in).
MOVES = [
    {"kind": "s", "from": "*", "to": "applied", "unless_from": "skipped", "do": "form:slApply"},
    {"kind": "s", "from": "to_vet", "to": "vetted", "do": "skill:job-vet"},
    {"kind": "s", "from": "vetted", "to": "saved", "do": "skill:resume-tailor"},
    {"kind": "s", "from": "to_vet", "to": "a:*", "do": "refuse", "say": "Vet S{id} {company} first: drag it to Vetted."},
    {"kind": "s", "from": "*", "to": "a:*", "do": "refuse",
     "say": "S{id} {company} has no application yet. Drag a Vetted card to Tailored to create one."},
    {"kind": "s", "from": "*", "to": "skipped", "unless_from": "skipped", "do": "form:skip"},
    {"kind": "s", "from": "*", "to": "*", "do": "move"},
    {"kind": "a", "from": "*", "to": "s:*", "do": "refuse", "say": "#{id} is already an application. Use its status instead."},
    {"kind": "a", "from": "pre_apply", "to": "applied", "do": "form:apply"},
    {"kind": "a", "from": "open", "to": "closed:*", "do": "form:close"},
    {"kind": "a", "from": "*", "to": "*", "do": "move"},
]


def is_closed(status):
    return status in t.CLOSED


def staleness(status, last_touch, today):
    """How long an in-flight card has gone quiet: {"days", "level": "stale" | "ghost"}, or None when it is fresh,
    has no touch, or its status isn't watched (STALE). `last_touch` and `today` are ISO dates."""
    if status not in STALE or not last_touch:
        return None
    days = (dt.date.fromisoformat(today) - dt.date.fromisoformat(last_touch[:10])).days
    stale, ghost = STALE[status]
    if ghost is not None and days >= ghost:
        return {"days": days, "level": "ghost"}
    return {"days": days, "level": "stale"} if days >= stale else None


def needs_cleanup(app):
    materials = app.get("materials") or ""
    return is_closed(app["status"]) and bool(materials) and not materials.lower().startswith("deleted")


# ---------------------------------------------------------------- buttons

def button(act, label, title="", style=""):
    """A button the page handles itself (a form, or a change it posts). `act` names its handler in web/js/app.js."""
    return {"act": act, "label": label, "title": title, "style": style}


def skill(skill_id, label, title="", style=""):
    """A ▶ button that starts Claude on a skill."""
    return {"skill": skill_id, "label": label, "title": title, "style": style}


RUNNING = {"running": True}  # the card's Claude chip, in place of its skill buttons


def actions_for(card, can_run):
    """The buttons of a card's panel, by where they sit:
      close     the "Close ▾" menu on the left of the action bar
      more      the "⋯" menu on the right
      secondary, primary   the right of the action bar (at most one primary)
      panel     the "Move to" row in the panel body (shortlist rows)
    `card`: for an application {"kind": "a", "status", "materials", "has_contact", "stale", "running"}; for a shortlist
    row {"kind": "s", "id", "lane", "status", "running"}. `can_run(skill)` says whether the skill may start
    on this card (board_skills), so a button is never shown that the server would refuse."""
    out = {"close": [], "more": [], "secondary": [], "primary": [], "panel": []}
    running = card.get("running")

    def run(skill_id, label, title="", style=""):
        return [] if running or not can_run(skill_id) else [skill(skill_id, label, title, style)]

    if card["kind"] == "s":
        lane, sid = card["lane"], card["id"]
        open_ = lane != "skipped"
        current = (card.get("status") or "").lower()
        out["panel"] = [button(f"move:{st}", label, f"Set S{sid} to {st}")
                        for st, label in (("to vet", "↩ To vet"), ("vetted", "✓ Mark vetted")) if not current.startswith(st)]
        if open_:
            out["close"] = [button("skip", "✕ Skip", f"Skip S{sid} with a reason", "danger"),
                            button("posting-closed", "⊘ Posting closed",
                                   f"The posting no longer takes applications: moves S{sid} to Skipped", "danger")]
        applied = button("slApply", "✓ Mark applied",
                         "You applied without tailoring: creates the application and moves it to Applied")
        if lane == "vetted":
            if running:
                out["primary"] = [RUNNING]
            else:
                out["more"] = [applied]
                out["primary"] = run("job-vet", "Re-vet") + run("resume-tailor", "Tailor", style="primary")
        else:
            if lane == "to_vet":
                out["secondary"] = [applied]
            out["primary"] = [RUNNING] if running else run("job-vet", "Vet" if open_ else "Re-vet", style="primary")
        return out

    status, staged = card["status"], card["status"] in STAGE
    closed, live = is_closed(status), not is_closed(status) and status != "accepted"
    log = button("logEmail", "Log email", "Paste an email you received")
    sent = button("replySent", "✓ Reply sent", "Log that you sent your reply, and set a follow-up in 5 days")
    draft = run("draft-reply", "Draft reply", "Open Claude to draft a reply to the latest logged email (never sent)",
                "" if staged else "primary")
    check = run("check-mail", "Check email", "Open Claude to look in Gmail for replies to this application, and to your "
                "other open ones, and log them (sends nothing)", "" if staged or card.get("has_contact") else "primary")
    if status in PRE_APPLY:
        out["secondary"] = [button("apply", "✓ Mark applied")]
        out["primary"] = run("apply-prefill", "To apply", "Open Claude to fill in the application form without submitting",
                             "primary")
    elif card.get("has_contact") and live:
        out["secondary"] = [sent]
        out["primary"] = [] if staged else draft
        out["more"] = (draft if staged else []) + [log] + check
    elif live:
        out["secondary"] = [log]
        out["primary"] = check
    elif not closed:
        out["more"] = check
    if needs_cleanup(card):
        out["primary"] = run("close-out", "Clean up materials", style="primary") + out["primary"]
    if running and not staged:  # in interview stages the interview section shows the session instead
        out["primary"] = [RUNNING] + out["primary"]
    if (card.get("stale") or {}).get("level") == "ghost":
        days = card["stale"]["days"]
        out["secondary"] = [button("ghost", "✕ Mark ghosted", f"No reply in {days} days: closes it as ghosted "
                                   "(drag it back to undo)", "danger")] + out["secondary"]
    if live:
        out["close"] = [button(f"close:{st}", f"✕ {LABEL[st]}", style="danger") for st in t.CLOSED]
    return out


INTERVIEW_BUTTONS = [  # (skill, label, title), in the order shown after the primary
    ("interview-review", "Review recording", "Open Claude to transcribe and score the newest recording"),
    ("interview-practice", "Practice", "Open Claude to start a recorded practice interview"),
    ("interview-prep", "Prep", "Open Claude to write the prep doc for the next round"),
    ("interview-quiz", "Write quiz", "Open Claude to write quiz questions from the study documents"),
]


def interview_actions(panel, running, can_run):
    """The ▶ buttons at the top of a card's Interview section (iv.panel plus "quiz"). Only in interview stages.
    One primary: score a waiting recording, else write a missing prep doc, else practise."""
    if not panel["stage"]:
        return []
    if running:
        return [RUNNING]
    first = "interview-review" if panel["can_review"] else "interview-prep" if not panel["docs"] else "interview-practice"
    out = []
    for skill_id, label, title in INTERVIEW_BUTTONS:
        if skill_id == "interview-review" and not panel["can_review"]:
            continue
        if skill_id == "interview-quiz" and not panel["docs"]:
            continue
        if not can_run(skill_id):
            continue
        if skill_id == "interview-quiz" and panel.get("quiz"):
            label = "Update quiz"
        out.append(skill(skill_id, label, title, "primary" if skill_id == first else ""))
    return sorted(out, key=lambda a: a["skill"] != first)  # stable: the primary first, the rest in order


def when_of(session):
    """How the page names a practice session: "Dec 3, 14:05", or its folder name when it has no date."""
    if not session.get("date"):
        return session["id"]
    y, m, d = (int(x) for x in session["date"].split("-"))
    month = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()[m - 1]
    return f"{month} {d}" + (f", {session['time']}" if session.get("time") else "")


def session_actions(session):
    """Retry and delete for one practice session. A reviewed recording is deleted on its own (the report and
    score stay); anything else takes the whole session with it. `ask` is the confirmation the page shows."""
    when, keeps = when_of(session), bool(session.get("video") and session.get("review"))
    ask = (f"Delete the recording from {when}?\n\nThe video, still frames and transcript go to the Recycle Bin. "
           "The questions, review report and score are kept." if keeps else
           f"Delete the practice session from {when}?\n\n"
           f"{'Its recording and questions go' if session.get('video') else 'Its review report, score and questions go'}"
           " to the Recycle Bin.")
    return [button(f"retry:{session['id']}", "↻ Retry", "Record the same questions again. Nothing is overwritten."),
            {**button(f"delete:{session['id']}", "Delete recording" if keeps else "Delete session", style="danger"),
             "ask": ask}]


def recorder_action(panel):
    """On the phone, questions written but not yet recorded get a button to open the recorder."""
    return button(f"retry:{panel['unrecorded']}", "Open recorder") if panel.get("unrecorded") else None


def pack_actions(pack, can_run):
    """A study pack's button in the Library: write its quiz, or update it."""
    if not can_run("interview-quiz"):
        return []
    return [skill("interview-quiz", "Update quiz" if pack.get("quiz") else "Write quiz",
                  "Open Claude to write quiz questions from this pack's documents")]


def studio_actions(script, running, can_run):
    """A Recorder script's buttons: Claude writing it, and recording a take."""
    write = [RUNNING] if running else [] if not can_run("studio-script") else [skill(
        "studio-script", "Rewrite script" if script.get("text") else "Write script",
        "Open Claude to draft the script from your master resume and the notes above")]
    record = button("record", "● Record take", "Opens the recorder with the script over your camera", "primary")
    return {"write": write, "record": record}


def take_actions(take, running, can_run):
    """The buttons of one Recorder take. A reviewed recording is deleted on its own (the report stays)."""
    when, keeps = when_of(take), bool(take.get("video") and take.get("review"))
    out = []
    if take.get("video") and not running and can_run("studio-review"):
        label = "Review" if not take.get("review") else "Review again"
        out.append({**skill("studio-review", label, "Open Claude to check the quality, delivery and content",
                            "primary" if take.get("needs_review") else ""), "question": take["id"]})
    out.append(button(f"best:{take['id']}", "★ Best" if take.get("best") else "☆ Best",
                      "Unmark" if take.get("best") else "Mark as the best take"))
    out.append(button(f"rename:{take['id']}", "Rename"))
    ask = (f"Delete the recording from {when}?\n\nThe video goes to the Recycle Bin. The script and the review "
           "report are kept." if keeps else f"Delete the take from {when}?\n\nIt goes to the Recycle Bin. "
           "The script is kept.")
    out.append({**button(f"delete:{take['id']}", "Delete", style="danger"), "ask": ask})
    return out


def page_model():
    """What the page needs to draw lanes and handle drags, sent with /api/board."""
    return {"lanes": LANES, "moves": MOVES, "pre_apply": PRE_APPLY, "closed": t.CLOSED, "stale_statuses": list(STALE),
            "app_statuses": [l["key"] for l in LANES if l["kind"] == "a"]}
