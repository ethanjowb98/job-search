"""The Claude tasks the board can start, one Skill each: its label, what the page calls it, when it may run
and the prompt it runs with. A skill may run exactly when its prompt can be built, so the button the page
shows (board_model.actions_for) and the check the server makes before starting it are the same check.

Prompts are built from the database, never from the request, so the board can only start these tasks.
Card kinds: "s" shortlist row, "a" application, "g" board-wide (only /job-search), "l" a study pack in the
Library (only /interview-quiz), "r" a script in the Recorder.
"""
import re

from jobboard import paths
from jobboard.features import interview as iv
from jobboard.features import quiz as bq
from jobboard.features import studio as bv
import tracker as t
from jobboard.core import db
from jobboard.model import PRE_APPLY

WS = paths.JOBS.relative_to(paths.REPO).as_posix()  # "job-search", or "workspaces/<name>": where this person's files are, for prompts
INTERVIEW_SKILLS = ("interview-prep", "interview-practice", "interview-review", "interview-quiz")


class Card:
    """What a prompt is built from: the card's kind and ID, its database row, and the question asked."""

    def __init__(self, kind, item_id, question=None):
        self.kind, self.id, self.question = kind, item_id, question
        self.row = None
        if kind in ("s", "a"):
            with db() as conn:
                row = conn.execute(f"SELECT * FROM {'shortlist' if kind == 's' else 'applications'} WHERE id = ?",
                                   (item_id,)).fetchone()
            self.row = dict(row) if row else None
        elif kind == "r":  # a Recorder script
            self.row = bv.get(item_id)
        self.ref = f"shortlist row {item_id}" if kind == "s" else f"tracker ID [{item_id}]"

    @property
    def what(self):
        return f"{self.row['company']} - {self.row['role']}"


class Skill:
    def __init__(self, skill_id, label, name, build, kinds=("s", "a"), opened=None):
        self.id = skill_id
        self.label = label      # session tab names: "Acme · Vet"
        self.name = name        # the card's chip: "Claude: /job-vet"
        self.build = build      # Card -> prompt, or None when it can't run on that card
        self.kinds = kinds
        self.opened = opened or "/" + skill_id  # the toast after a separate window opens

    def prompt(self, card):
        if card.kind not in self.kinds or (card.kind in ("s", "a", "r") and not card.row):
            return None
        return self.build(card)


# ---------------------------------------------------------------- helpers

def quiz_requests_wanted(folder):
    asked = len(bq.waiting(folder))
    return f"fulfil the {asked} request(s) for more questions made on the quiz page; " if asked else ""


def video_state(ask):
    """Where a video ask's recording stands: its file, its review, and what the review scored."""
    folder = iv.session_folder(ask["session"]) if ask["session"] else None
    if not folder:
        return None
    found = next((x for x in iv.sessions() if x["id"] == folder.name), None)
    return {"session": folder.name, "recorded": bool(found and found["video"]), "file": found and found["video"],
            "review": found and found["review"], "needs_review": bool(found and found["needs_review"]),
            "summary": found and found["summary"]}


def video_ask(c):
    with db() as conn:
        col = "shortlist_id" if c.kind == "s" else "application_id"
        return conn.execute(f"SELECT * FROM asks WHERE id = ? AND {col} = ? AND kind = 'video'",
                            (int(c.question or 0), c.id)).fetchone()


def written_ask(c):
    """The text or long-text ask named by the card's question, on that card, while the card is still open."""
    if c.kind == "a" and c.row["status"] in t.CLOSED or c.kind == "s" and (c.row["status"] or "").lower().startswith("skipped"):
        return None
    with db() as conn:
        col = "shortlist_id" if c.kind == "s" else "application_id"
        return conn.execute(f"SELECT * FROM asks WHERE id = ? AND {col} = ? AND kind IN ('text', 'textarea')",
                            (int(c.question or 0) if str(c.question or "").isdigit() else 0, c.id)).fetchone()


def ask_list(c):
    """The command that prints a card's asks and recorded answers."""
    return f"python job-search/app/tracker.py ask-list --{'row' if c.kind == 's' else 'app'} {c.id} --format json"


def interview_card(c):
    """True for an application in an interview stage: the interview skills run only there."""
    return c.kind == "a" and c.row["status"] in iv.STAGE


# ---------------------------------------------------------------- prompts

def job_search(c):
    return "/job-search  (started from the job board: new shortlist rows will appear in its To vet column)"


def posting_skill(c, skill_id):
    """/job-vet and /resume-tailor: the skill on the posting's address."""
    row = c.row
    target = t.extract_url(row["url"]) or c.what
    return f"/{skill_id} {target}  ({c.ref}: {c.what}; started from the job board)"


def ask(c):
    question = " ".join((c.question or "").split())[:2000]
    if not question:
        return None
    d = c.row
    known = "; ".join(f"{k}: {d[k]}" for k in ("status", "comp", "location", "materials") if d.get(k))
    return (f"Question about {c.ref} ({d['company']} - {d['role']}), asked from the job board: {question}  "
            f"[Posting: {t.extract_url(d.get('url')) or 'no link recorded'}. {known}. Look in what is already recorded first "
            f"(tracker.py {'show ' + str(c.id) if c.kind == 'a' else 'seen <url>'}, the posting's asks and my answers: `{ask_list(c)}`, "
            "the tailored files, the master resume) and open the posting "
            "in Chrome only if the answer needs it (follow the chrome-profile and browser-token memories). This is a question: "
            "answer it, and don't change the tracker, files or accounts or send anything unless I then tell you to.]")


def ask_script(c):
    ask_row = video_ask(c)
    if not ask_row:
        return None
    d = c.row
    about = f"video ask {ask_row['id']} on {c.ref} ({d['company']} - {d['role']}): \"{ask_row['label']}\""
    return (f"Write the script for {about}, started from the job board. Posting: {t.extract_url(d.get('url')) or 'no link recorded'}; "
            f"hint: {ask_row['hint'] or 'none'}; limit: {ask_row['max_seconds'] or 'none stated'} seconds. Read the posting, the tailored "
            "materials and the master resume (the only source of facts; follow the standing rules in step-playbooks.md section 1 and "
            "the exit-answer memory). Write it to be SPOKEN: short sentences, about 130 words a minute, so it fits the limit "
            "(aim for 85% of it), headline first, one concrete example, a warm close, no stage directions. Save it with "
            f"`python job-search/app/tracker.py ask-set {ask_row['id']} --script \"<script>\"` and set --seconds if the posting states "
            "a limit. Don't record, submit or send anything.")


def ask_answer(c):
    ask_row = written_ask(c)
    if not ask_row:
        return None
    d = c.row
    limit = re.search(r"(\d[\d,]*)\s*words?", ask_row["hint"] or "", re.I)
    materials = f"the tailored materials in {WS}/{d['materials']} (notes.md first)" if d.get("materials") else "no tailored materials yet"
    start = ("I've written a draft: keep my meaning, my examples and my facts, and make it clearer and tighter"
             if (ask_row["answer"] or "").strip() else "I haven't written anything yet: draft it from scratch")
    return (f"Polish my answer to ask {ask_row['id']} on {c.ref} ({d['company']} - {d['role']}): \"{ask_row['label']}\", started "
            f"from the job board. Read my current answer with `{ask_list(c)}` (ask {ask_row['id']}). {start}. "
            f"Posting: {t.extract_url(d.get('url')) or 'no link recorded'}; hint: {ask_row['hint'] or 'none'}. Read the posting, "
            f"{materials} and the master resume. Facts come only from my answer and the master resume (follow the standing "
            "rules in step-playbooks.md section 1 and the exit-answer memory); follow /reply-voice, because the employer reads it. "
            + (f"Stay within {limit[1]} words (aim for about 85% of it). " if limit else "Keep it as short as the question allows. ")
            + "Where it needs a fact you can't back up (a number, a date, a name), write [CHECK: what to fill in] instead of guessing. "
            f"Save it as a SUGGESTION, never as the answer: `python job-search/app/tracker.py ask-set {ask_row['id']} --suggestion \"<text>\"`. "
            "The board shows it beside my answer to use or dismiss. Then tell me in a few lines what you changed and why. "
            "Don't change my answer, submit or send anything.")


def open_asks(c):
    """The card's asks Claude can write in one go: not yet answered (or a [CHECK] left), not videos, card still open."""
    if c.kind == "a" and c.row["status"] in t.CLOSED or c.kind == "s" and (c.row["status"] or "").lower().startswith("skipped"):
        return []
    with db() as conn:
        col = "shortlist_id" if c.kind == "s" else "application_id"
        rows = conn.execute(f"SELECT * FROM asks WHERE {col} = ? AND kind != 'video' ORDER BY position, id", (c.id,)).fetchall()
    return [r for r in rows if not t.ask_answered(r["answer"])]


def asks_write(c):
    todo = open_asks(c)
    if not todo:
        return None
    d = c.row
    materials = f"the tailored materials in {WS}/{d['materials']} (notes.md first)" if d.get("materials") else "no tailored materials yet"
    ids = ", ".join(str(r["id"]) for r in todo)
    return (f"Write answers for the posting asks on {c.ref} ({d['company']} - {d['role']}), started from the job board. "
            f"See them with `{ask_list(c)}`; the ones to write are asks {ids} (not answered yet). Leave every other ask alone. "
            f"Posting: {t.extract_url(d.get('url')) or 'no link recorded'}. Read the posting, {materials}, the master resume and "
            "the memory files (form pay and degree answers, availability, work eligibility, screening answers, last-employer "
            "answers, home address, languages and the rest). Facts come only from those (follow the standing rules in "
            "step-playbooks.md section 1 and the exit-answer memory). Write EVERY ask, never skip one: use the closest "
            "fact in my records, even where a memory says to confirm it with me each time (the board shows the suggestion beside "
            "the field to use or dismiss, so I confirm there) and flag those in the final list. Never invent a fact: where no "
            "record covers a detail, put [CHECK: what to fill in] in a text, or give the safest record-backed value. "
            "Save each one as a SUGGESTION, never as the answer: `python job-search/app/tracker.py ask-set <id> --suggestion \"<value>\"`, "
            "in the form its kind takes: text/textarea in my voice (follow /reply-voice; keep within any word limit in the hint, "
            "aiming for about 85% of it, else as short as the question allows; [CHECK: what to fill in] only for a detail inside "
            "an otherwise answerable text); radio/dropdown exactly one listed option, word for word; checkbox a JSON list of "
            "listed options, e.g. [\"A\", \"B\"]; number digits only; date YYYY-MM-DD; link a full https:// URL; file a path "
            f"under {WS}/ (the tailored folder's files first). The board shows each beside its field to use or dismiss. "
            "End with two short lists: what you suggested (ask, value, source, and a flag where I should check it) and anything you could not write and why. "
            "Don't change any answer, submit or send anything.")


def video_review(c):
    ask_row = video_ask(c)
    if not ask_row or not (video_state(ask_row) or {}).get("recorded"):
        return None
    folder = iv.session_folder(ask_row["session"])
    return (f"/interview-review {WS}/interview-practice/sessions/{folder.name}  (this is a VIDEO the posting asks for, "
            f"not an interview: questions.json has mode \"video-ask\". Judge it with the video-ask section of the rubric, against the "
            f"script in questions.json and the posting's hint \"{ask_row['hint'] or 'none'}\"; started from the job board)")


def studio_script(c):
    d = c.row
    brief = " ".join((d.get("brief") or "").split()) or "none given"
    return (f"Write the script for my video \"{d['title']}\" (Recorder script {c.id}, purpose: {d.get('purpose')}), "
            f"started from the job board. What it should cover: {brief}. Limit: {d.get('seconds') or 60} seconds. "
            f"See what is there now with `python job-search/app/studio.py show {c.id}`. Read the master resume (the only "
            "source of facts; follow the standing rules in step-playbooks.md section 1 and the exit-answer memory). "
            "Write it to be SPOKEN: short sentences, about 130 words a minute, so it fits the limit (aim for 85% of it), "
            "headline first, one concrete example, a warm close, no stage directions. Save it by writing the script to a "
            f"temporary file and running `python job-search/app/studio.py set-script {c.id} --file <path>`. "
            "Don't record, submit or send anything.")


def studio_review(c):
    folder = iv.session_folder(c.question)
    take = next((s for s in bv.takes(c.id) if folder and s["id"] == folder.name), None)
    if not take or not take["video"]:
        return None
    return (f"/interview-review {WS}/interview-practice/sessions/{folder.name}  (this is my own video "
            f"\"{c.row['title']}\", purpose {c.row.get('purpose')}, not an interview and not for one posting: "
            "questions.json has mode \"video-ask\". Judge it with the video-ask section of the rubric, against the script "
            "in questions.json and its time limit; started from the job board)")


def interview_prep(c):
    if not interview_card(c):
        return None
    row = c.row
    return (f"/interview-prep {row['company']}  ({c.ref}: {c.what}; status {row['status']}; started from the job board. "
            "Ask me which round if the tracker and my emails don't say.)")


def interview_practice(c):
    if not interview_card(c):
        return None
    row = c.row
    docs = [d["path"] for d in iv.prep_docs(row["company"], row["materials"])]
    prep = "prep docs: " + ", ".join(WS + "/" + d for d in docs) if docs else "no prep docs yet"
    return (f"/interview-practice {row['company']}  ({c.ref}: {c.what}; {prep}; started from the job board. "
            f"Save \"tracker_id\": {c.id} in questions.json.)")


def interview_quiz(c):
    if c.kind == "l":
        found = iv.pack(c.id)
        if not found:
            return None
        folder = found[0]
        return (f"/interview-quiz {folder.name}  (study pack, not tied to a company or posting; study documents in "
                f"{WS}/{iv.rel(folder)}; {quiz_requests_wanted(folder)}started from the job board)")
    if not interview_card(c):
        return None
    row = c.row
    folder = iv.prep_folder(row["company"], row["materials"])
    if not folder or not iv.prep_docs(row["company"], row["materials"]):
        return None
    return (f"/interview-quiz {folder.name}  ({c.ref}: {c.what}; study documents in {WS}/{iv.rel(folder)}; "
            f"{quiz_requests_wanted(folder)}started from the job board)")


def interview_review(c):
    if not interview_card(c):
        return None
    todo = [s for s in iv.sessions_for(c.row) if s["needs_review"]]
    if not todo:
        return None
    return (f"/interview-review {WS}/interview-practice/sessions/{todo[0]['id']}  "
            f"({c.ref}: {c.what}; started from the job board)")


# Jobstreet applications go in with the generic resume, not the tailored one (the cover letter stays tailored).
def generic_resume():
    pdfs = sorted((paths.JOBS / "resume" / "generic").glob("*.pdf"))
    return f"{WS}/resume/generic/{pdfs[0].name if pdfs else '(the generic resume)'}"


def on_jobstreet(row):
    """Whether the application is made on Jobstreet: by its link, or by its source when no link is recorded."""
    where = t.extract_url(row["url"]) or row["source"] or ""
    return "jobstreet" in where.lower()


def apply_prefill(c):
    row = c.row
    if row["status"] not in PRE_APPLY:
        return None
    url = t.extract_url(row["url"]) or "(no link recorded: find the posting first)"
    materials = f"{WS}/{row['materials'] or '(none recorded)'}"
    files = (f"(this is a Jobstreet posting: use the GENERIC resume {generic_resume()}, not the tailored one; pick it from "
             "Jobstreet's saved resumes if it is already there, else upload it, following the Jobstreet apply-quirks memory; "
             "use the tailored cover letter; read notes.md for the letter and any form answers)"
             if on_jobstreet(row) else
             "(upload the tailored resume and cover letter PDFs; read notes.md for the letter and any form answers)")
    return (f"Prefill the application for {c.ref} ({row['company']} - {row['role']}), started from the job board. "
            f"Open {url} in Chrome (follow the chrome-profile memory), go through to the company's application form, "
            f"and fill it in using the tailored materials in {materials} {files} "
            f"and the master resume for anything else. The posting's asks and the answers I recorded on the board: run `{ask_list(c)}`. "
            f"Use each answer as given, word for word (a file or video answer is a path under {WS}/ to upload); an ask with "
            "answered 0 has no usable answer (empty, or a [CHECK: ...] left in it): never type a [CHECK] placeholder into the form, "
            "leave that field for me and list it. Follow the memory rules on bot checks, screening answers, "
            "availability and pre-filled cover letters. Never enter passwords: if a login or account is needed, stop and let me do it. "
            "DO NOT SUBMIT: stop on the final review page, leave the tab open, and list what you filled, "
            "anything you weren't sure of, and any question you left blank. "
            f"After I submit, I'll mark it applied on the board (or run tracker.py update {c.id} --status applied).")


def check_mail(c):
    row = c.row
    if row["status"] in PRE_APPLY:
        return None
    with db() as conn:
        others = conn.execute("SELECT id, company, role, status FROM applications WHERE id != ? AND status NOT IN (%s) "
                              "ORDER BY id" % ",".join("?" * len(PRE_APPLY + list(t.CLOSED))),
                              (c.id, *PRE_APPLY, *t.CLOSED)).fetchall()
    also = "; ".join(f"[{o['id']}] {o['company']} - {o['role']} ({o['status']})" for o in others) or "none"
    item_id = c.id
    return (f"Check my Gmail for replies to {c.ref} ({row['company']} - {row['role']}, status {row['status']}), started from the job board. "
            f"Run tracker.py show {item_id} first to see what is already logged (and the applied date, recruiter or sender names). "
            "Then search Gmail with the connector (search_threads: by the company name, the recruiter's name or address, the role title, "
            "and the careers/ATS sender, since applied; read the threads with get_thread). Ignore marketing and job-alert mail, and "
            "anything from another company. For each message from them that isn't logged yet, add a history line: "
            f"tracker.py event {item_id} --type contact --date <message date> --body \"<sender, subject, what they asked or said>\". "
            "Then update the card itself when the message is clear-cut: a screening or interview invite -> tracker.py update <id> --status "
            "screening|interview with --next (what I must do, e.g. confirm a slot) and --due; an offer -> --status offer; a rejection -> "
            "tracker.py close <id> --status rejected --detail \"<their reason, if given>\" (leave materials alone; cleanup is a separate button). "
            "If it is ambiguous, log the line and ask me instead. While you are in my inbox, do the same for my other open applications: "
            f"update their cards too (run tracker.py show <id> first to compare). Other open applications: {also}. "
            "Report those separately, by company. Do not reply to anything and do not create drafts; I'll use Draft reply for that. "
            "End with a short list: new replies found on this card, then on other cards (company, gist), or 'nothing new'. If Gmail isn't connected, say so.")


def draft_reply(c):
    with db() as conn:
        ev = conn.execute("SELECT event_date, body FROM events WHERE application_id = ? AND type = 'contact' "
                          "ORDER BY event_date DESC, id DESC LIMIT 1", (c.id,)).fetchone()
    if not ev:
        return None
    row, item_id = c.row, c.id
    return (f"Draft the reply to the email logged on {c.ref} ({row['company']} - {row['role']}, status {row['status']}), "
            f"started from the job board. The email (received {ev['event_date']}) is the latest 'contact' line in its history: "
            f"run tracker.py show {item_id} to read it with the rest of the thread. Follow /reply-voice, and /recruiter-reply if "
            "it asks for salary, notice, availability or a profile sheet. Use only facts from the master resume and the "
            "recorded answers; never contradict an earlier message in the thread. Save the draft as reply-v<N>.txt in "
            f"{WS}/{row['materials'] or 'resume/tailored/<its folder>'} (next free version number; if that folder "
            f"is gone, use {WS}/replies/<date>-<company>/), print it for me, and flag anything that needs my decision. "
            "Then create the reply as a Gmail DRAFT in the original thread with the Gmail connector (search_threads to find the thread by "
            "sender or subject, then create_draft with replyToMessageId set to their latest message id, the sender as recipient and the same subject), and give me the "
            "link https://mail.google.com/mail/u/0/#drafts/<draft id> (or the thread link if the draft id is unavailable) so I can open it. "
            "If the thread can't be found or Gmail isn't connected, say so and leave the .txt as the draft. "
            "DO NOT SEND: create_draft only, never send_message or reply; I send it myself. Then log a 'note' event saying the draft was saved, with the link.")


def close_out(c):
    row = c.row
    if row["status"] not in t.CLOSED:
        return None
    return (f"Close out {c.ref} ({row['company']} - {row['role']}), already marked {row['status']} from the job board. "
            "Follow steps 2-4 of 'Closing out an application' in job-search/app/README.md: delete its materials "
            f"({row['materials'] or 'none recorded'}) after warning me about anything untracked in git, scrub mentions, "
            f"then run tracker.py update {c.id} --materials \"deleted <today>\".")


SKILLS = {s.id: s for s in [
    Skill("job-search", "Job search", "/job-search", job_search, kinds=("g",)),
    Skill("job-vet", "Vet", "/job-vet", lambda c: posting_skill(c, "job-vet")),
    Skill("resume-tailor", "Tailor", "/resume-tailor", lambda c: posting_skill(c, "resume-tailor")),
    Skill("close-out", "Clean up", "close-out", close_out, kinds=("a",), opened="the close-out"),
    Skill("apply-prefill", "To apply", "application prefill", apply_prefill, kinds=("a",)),
    Skill("draft-reply", "Draft reply", "draft reply", draft_reply, kinds=("a",), opened="the reply draft"),
    Skill("check-mail", "Check email", "email check", check_mail, kinds=("a",), opened="the email check"),
    Skill("ask", "Ask", "your question", ask),
    Skill("ask-script", "Write script", "the video script", ask_script),
    Skill("ask-answer", "Polish answer", "the answer polish", ask_answer, opened="the answer polish"),
    Skill("asks-write", "Write answers", "the answer writing", asks_write, opened="the answer writing"),
    Skill("video-review", "Review video", "the video review", video_review),
    Skill("studio-script", "Script", "the script", studio_script, kinds=("r",)),
    Skill("studio-review", "Review", "the take review", studio_review, kinds=("r",)),
    Skill("interview-prep", "Prep", "/interview-prep", interview_prep, kinds=("a",)),
    Skill("interview-practice", "Practice", "/interview-practice", interview_practice, kinds=("a",)),
    Skill("interview-review", "Review", "/interview-review", interview_review, kinds=("a",)),
    Skill("interview-quiz", "Quiz", "/interview-quiz", interview_quiz, kinds=("a", "l")),
]}


# ---------------------------------------------------------------- what the server uses

def prompt(skill_id, kind, item_id, question=None):
    """The prompt to start `skill_id` on a card with, or None when it can't run there."""
    skill = SKILLS.get(skill_id)
    if not skill or kind not in skill.kinds:
        return None
    return skill.prompt(Card(kind, item_id, question))


def can_run(skill_id, card):
    """Whether the skill would start on this Card (for the panel's buttons)."""
    skill = SKILLS.get(skill_id)
    return bool(skill and card.kind in skill.kinds and skill.prompt(card))


def session_title(skill_id, kind, item_id):
    """Tab name for a session inside the board."""
    label = SKILLS[skill_id].label
    if kind == "g":
        return label
    if kind == "l":
        return f"{iv.pack(item_id)[1]} · {label}"
    row = Card(kind, item_id).row
    if kind == "r":
        return f"{row['title'] if row else 'Recorder'} · {label}"
    company = re.sub(r"\s*\(.*", "", row["company"]) if row else f"{kind.upper()}{item_id}"
    return f"{company} · {label}"


def started_message(skill_id, kind, item_id, inside):
    """What the page says once a skill has started, inside the board or in a separate window."""
    if inside:
        if skill_id == "interview-practice":
            return "Claude started. It writes the questions, then the practice page opens in a new tab, served by the board."
        if kind == "g":
            return "Job search started. Click Job search in the header to see it."
        if kind == "l":
            return "Claude started. Open it from the Library's Claude tab or the Sessions menu."
        if kind == "r":
            return "Claude started. Open it from the script's Claude tab or the Sessions menu."
        return "Claude started. Open it from the card's Claude tab or the Sessions menu."
    if kind == "g":
        return "Opened Claude on /job-search. New shortlist rows appear in To vet as it saves them."
    if kind == "r":
        return f"Opened Claude on {SKILLS[skill_id].opened}. It appears in the Recorder when it's saved."
    if kind == "l":
        return "Opened Claude on /interview-quiz for this pack. The quiz appears in the Library when it's saved."
    if skill_id == "interview-practice":
        return f"Opened Claude for #{item_id}. It writes the questions, then the practice page opens in a new tab, served by the board."
    if skill_id in ("interview-review", "interview-prep", "interview-quiz"):
        return f"Opened Claude on /{skill_id} for #{item_id}. The result appears on the card when it's saved."
    return (f"Opened Claude on {SKILLS[skill_id].opened} for {'S' if kind == 's' else '#'}{item_id}. "
            "The card updates when the skill writes to the tracker.")


def for_page():
    """{skill id: {label, name}} for the page's chips and button titles."""
    return {s.id: {"label": s.label, "name": s.name} for s in SKILLS.values()}
