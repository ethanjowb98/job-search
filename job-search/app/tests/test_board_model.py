"""Tests for jobboard/model.py: which buttons each card shows, lanes, and drag rules.
Run: python job-search/app/tests/test_board_model.py

The expected buttons were frozen from the board as it was before they moved to the server (README's table of
action bars, and board.html's renderAppDetail / renderShortlistDetail), so a change here is a change users see.
"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import sys
import unittest
from pathlib import Path

from jobboard import model as bm  # noqa: E402
from jobboard import skills as sk  # noqa: E402
import tracker as t  # noqa: E402

ANY = lambda skill: True  # noqa: E731  every skill may run


def names(actions):
    """{slot: [labels]} with ▶ for skills and (P) for the primary style, slots that are empty left out."""
    out = {}
    for slot, items in actions.items():
        shown = []
        for a in items:
            if a.get("running"):
                shown.append("<running>")
            else:
                shown.append(("▶ " if "skill" in a else "") + a["label"] + (" (P)" if a.get("style") == "primary" else ""))
        if shown:
            out[slot] = shown
    return out


def app(status, **kw):
    return names(bm.actions_for({"kind": "a", "id": 1, "status": status, **kw}, kw.pop("can", ANY)))


def row(lane, status=None, **kw):
    status = status or {"to_vet": "to vet", "vetted": "vetted", "skipped": "skipped"}[lane]
    return names(bm.actions_for({"kind": "s", "id": 5, "lane": lane, "status": status, **kw}, ANY))


CLOSE = ["✕ Rejected", "✕ Withdrawn", "✕ Ghosted", "✕ Closed"]


class ShortlistButtons(unittest.TestCase):
    def test_to_vet(self):
        self.assertEqual(row("to_vet"), {"close": ["✕ Skip", "⊘ Posting closed"], "secondary": ["✓ Mark applied"],
                                         "primary": ["▶ Vet (P)"], "panel": ["✓ Mark vetted"]})

    def test_vetted(self):
        self.assertEqual(row("vetted"), {"close": ["✕ Skip", "⊘ Posting closed"], "more": ["✓ Mark applied"],
                                         "primary": ["▶ Re-vet", "▶ Tailor (P)"], "panel": ["↩ To vet"]})

    def test_skipped(self):
        self.assertEqual(row("skipped"), {"primary": ["▶ Re-vet (P)"], "panel": ["↩ To vet", "✓ Mark vetted"]})

    def test_running_hides_skill_buttons(self):
        self.assertEqual(row("vetted", running=True)["primary"], ["<running>"])
        self.assertNotIn("more", row("vetted", running=True))
        self.assertEqual(row("to_vet", running=True)["primary"], ["<running>"])


class ApplicationButtons(unittest.TestCase):
    def test_before_applying(self):
        for status in ("saved", "on_hold", "backup"):
            self.assertEqual(app(status), {"close": CLOSE, "secondary": ["✓ Mark applied"], "primary": ["▶ To apply (P)"]})

    def test_applied_without_email(self):
        self.assertEqual(app("applied"), {"close": CLOSE, "secondary": ["Log email"], "primary": ["▶ Check email (P)"]})

    def test_applied_with_email(self):
        self.assertEqual(app("applied", has_contact=True),
                         {"close": CLOSE, "secondary": ["✓ Reply sent"], "primary": ["▶ Draft reply (P)"],
                          "more": ["Log email", "▶ Check email"]})

    def test_interview_stages_leave_the_primary_to_the_interview_section(self):
        for status in ("screening", "interview"):
            self.assertEqual(app(status), {"close": CLOSE, "secondary": ["Log email"], "primary": ["▶ Check email"]})
            self.assertEqual(app(status, has_contact=True),
                             {"close": CLOSE, "secondary": ["✓ Reply sent"],
                              "more": ["▶ Draft reply", "Log email", "▶ Check email"]})
            self.assertNotIn("<running>", app(status, running=True).get("primary", []))

    def test_accepted(self):
        self.assertEqual(app("accepted"), {"more": ["▶ Check email (P)"]})

    def test_closed(self):
        self.assertEqual(app("rejected", materials="resume/tailored/x/"), {"primary": ["▶ Clean up materials (P)"]})
        self.assertEqual(app("rejected", materials="deleted 2026-12-01"), {})
        self.assertEqual(app("ghosted"), {})

    def test_running_shows_the_chip_first(self):
        self.assertEqual(app("applied", running=True), {"close": CLOSE, "secondary": ["Log email"], "primary": ["<running>"]})

    def test_skills_that_would_not_start_are_not_offered(self):
        refuse = lambda skill: skill != "draft-reply"  # noqa: E731  e.g. no contact line in the history
        self.assertNotIn("primary", app("applied", has_contact=True, can=refuse))


def interview(running=False, can=ANY, **panel):
    panel = {"stage": True, "docs": [], "sessions": [], "can_review": False, "quiz": None, **panel}
    return names({"primary": bm.interview_actions(panel, running, can)}).get("primary", [])


class Staleness(unittest.TestCase):
    def test_thresholds_by_status(self):
        st = lambda status, touch: bm.staleness(status, touch, "2026-12-13")  # noqa: E731
        self.assertIsNone(st("applied", "2026-11-30"))                      # 13 days
        self.assertEqual(st("applied", "2026-11-29"), {"days": 14, "level": "stale"})
        self.assertEqual(st("applied", "2026-11-13"), {"days": 30, "level": "ghost"})
        self.assertIsNone(st("interview", "2026-12-07"))                    # 6 days
        self.assertEqual(st("screening", "2026-12-06"), {"days": 7, "level": "stale"})
        self.assertEqual(st("interview", "2026-09-01")["level"], "stale")   # never "ghost" once you've talked
        for status in ("saved", "offer", "on_hold", "ghosted"):
            self.assertIsNone(st(status, "2026-01-01"))
        self.assertIsNone(st("applied", None))

    def test_likely_ghosted_offers_mark_ghosted_first(self):
        got = app("applied", stale={"days": 40, "level": "ghost"})
        self.assertEqual(got["secondary"], ["✕ Mark ghosted", "Log email"])
        self.assertEqual(app("applied", stale={"days": 20, "level": "stale"}), app("applied"))


class InterviewButtons(unittest.TestCase):
    DOC = [{"path": "interview-prep/acme/01.md"}]

    def test_no_prep_doc_yet_makes_prep_the_primary(self):
        self.assertEqual(interview(), ["▶ Prep (P)", "▶ Practice"])

    def test_with_docs_practice_is_the_primary_and_the_quiz_can_be_written(self):
        self.assertEqual(interview(docs=self.DOC), ["▶ Practice (P)", "▶ Prep", "▶ Write quiz"])
        self.assertEqual(interview(docs=self.DOC, quiz={"total": 3})[-1], "▶ Update quiz")

    def test_a_waiting_recording_makes_review_the_primary(self):
        self.assertEqual(interview(docs=self.DOC, can_review=True),
                         ["▶ Review recording (P)", "▶ Practice", "▶ Prep", "▶ Write quiz"])

    def test_outside_interview_stages_and_while_running(self):
        self.assertEqual(interview(stage=False, docs=self.DOC), [])
        self.assertEqual(interview(running=True), ["<running>"])

    def test_skills_that_would_not_start_are_not_offered(self):
        self.assertEqual(interview(docs=self.DOC, can=lambda s: s != "interview-quiz"), ["▶ Practice (P)", "▶ Prep"])

    def test_session_buttons(self):
        reviewed = {"id": "2026-12-03-1405-acme", "date": "2026-12-03", "time": "14:05", "video": "v.mp4", "review": "r.md"}
        retry, delete = bm.session_actions(reviewed)
        self.assertEqual((retry["act"], delete["act"], delete["label"]),
                         ("retry:2026-12-03-1405-acme", "delete:2026-12-03-1405-acme", "Delete recording"))
        self.assertTrue(delete["ask"].startswith("Delete the recording from Dec 3, 14:05?"))
        unreviewed = bm.session_actions({"id": "x", "video": "v.mp4", "review": None})[1]
        self.assertEqual(unreviewed["label"], "Delete session")
        self.assertIn("Delete the practice session from x?\n\nIts recording and questions go", unreviewed["ask"])

    def test_library_pack(self):
        self.assertEqual(names({"p": bm.pack_actions({"quiz": None}, ANY)})["p"], ["▶ Write quiz"])
        self.assertEqual(names({"p": bm.pack_actions({"quiz": {"total": 1}}, ANY)})["p"], ["▶ Update quiz"])


class Model(unittest.TestCase):
    def test_lanes_cover_every_status_once(self):
        keys = [l["key"] for l in bm.LANES if l["kind"] == "a"]
        self.assertEqual(sorted(keys), sorted(t.STATUSES))
        self.assertEqual([l["key"] for l in bm.LANES if l.get("closed")], t.CLOSED)
        self.assertEqual(bm.LANES[-1]["key"], "skipped")

    def test_every_skill_has_a_label_and_name(self):
        for skill in sk.SKILLS.values():
            self.assertTrue(skill.label and skill.name and skill.kinds, skill.id)
        self.assertEqual(set(sk.for_page()), set(sk.SKILLS))

    def test_only_job_search_runs_board_wide(self):
        self.assertEqual([s.id for s in sk.SKILLS.values() if "g" in s.kinds], ["job-search"])
        self.assertEqual([s.id for s in sk.SKILLS.values() if "l" in s.kinds], ["interview-quiz"])

    def test_started_messages(self):
        self.assertIn("Sessions menu", sk.started_message("job-vet", "s", 3, True))
        self.assertEqual(sk.started_message("close-out", "a", 9, False),
                         "Opened Claude on the close-out for #9. The card updates when the skill writes to the tracker.")
        self.assertEqual(sk.started_message("job-vet", "s", 3, False),
                         "Opened Claude on /job-vet for S3. The card updates when the skill writes to the tracker.")


class Recorder(unittest.TestCase):
    def test_a_script_offers_writing_and_recording(self):
        got = bm.studio_actions({"text": ""}, False, lambda s: True)
        self.assertEqual((got["write"][0]["label"], got["record"]["act"]), ("Write script", "record"))
        self.assertEqual(bm.studio_actions({"text": "Hi"}, False, lambda s: True)["write"][0]["label"], "Rewrite script")
        self.assertEqual(bm.studio_actions({"text": "Hi"}, True, lambda s: True)["write"], [bm.RUNNING])

    def test_a_take_without_a_video_cannot_be_reviewed_and_keeps_its_report(self):
        take = {"id": "2026-12-12-1405-intro-video", "date": "2026-12-12", "time": "14:05", "video": None,
                "review": "r.md", "needs_review": False, "best": False}
        got = bm.take_actions(take, False, lambda s: True)
        self.assertNotIn("studio-review", [a.get("skill") for a in got])
        self.assertIn("Delete the take", got[-1]["ask"])
        take["video"] = "v.mp4"
        got = bm.take_actions(take, False, lambda s: True)
        self.assertEqual((got[0]["skill"], got[0]["label"], got[0]["question"]), ("studio-review", "Review again", take["id"]))
        self.assertIn("report are kept", got[-1]["ask"])


if __name__ == "__main__":
    unittest.main()
