#!/usr/bin/env python3
"""Tests for features/profile.py and its routes. Works on a temp folder. Run: python test_board_profile.py"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parents[1]))  # job-search/app: tracker.py and the jobboard package
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from jobboard import server as b
from jobboard.features import profile as pf
import test_board_comments as base

RESUME = ("# Jane Roe — QA Engineer | Python | CI\n\nManila, Philippines | +63 917 123 4567 | jane@example.com\n"
          "linkedin.com/in/jane-roe | github.com/janeroe\n\n5+ years of experience in test automation.\n")
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 20


class Profile(unittest.TestCase):
    write, req = base.Comments.write, base.Comments.req

    def setUp(self):
        base.Comments.setUp(self)
        self.old, pf.FOLDER = pf.FOLDER, self.jobs / "db"

    def tearDown(self):
        pf.FOLDER = self.old
        base.Comments.tearDown(self)

    def raw(self, path, data, headers):
        r = urllib.request.Request(self.base + path, data=data, headers={"X-Board": "1", **headers})
        try:
            with urllib.request.urlopen(r) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()
        except OSError:  # an oversized body is refused before it is read, so the sender may see the connection drop
            return 0, b""

    def resume(self, name, data):
        import json
        code, out = self.raw("/api/profile/resume", data, {"X-Filename": name, "Content-Type": "application/octet-stream"})
        return code, json.loads(out)

    def test_defaults_before_anything_is_saved(self):
        code, p = self.req("/api/profile")
        self.assertEqual(code, 200)
        self.assertFalse(p["meta"]["onboarded"])
        self.assertIsNone(p["rules"]["comp"][0]["amount"])
        self.assertEqual(p["personal"]["name"], "")

    def test_save_sections_and_finish(self):
        code, p = self.req("/api/profile", {"sections": {"personal": {"name": " Jane ", "email": "jane@example.com", "junk": 1}},
                                            "finish": True})
        self.assertEqual(code, 200)
        self.assertEqual(p["personal"]["name"], "Jane")
        self.assertNotIn("junk", p["personal"])
        self.assertTrue(p["meta"]["onboarded"])
        self.assertEqual(self.req("/api/profile")[1]["personal"]["email"], "jane@example.com")
        self.assertEqual(p["rules"]["home"], "")  # untouched sections keep defaults

    def test_bad_input_is_refused_and_nothing_is_saved(self):
        for sections in ({"personal": {"email": "nope"}}, {"personal": {"years": "ten"}}, {"nothing": {}},
                         {"rules": {"comp": [{"setup": "remote", "kind": "min", "amount": ""}]}},
                         {"rules": {"comp": [{"setup": "moon", "kind": "min", "amount": 1}]}},
                         {"rules": {"comp": [{"setup": "remote", "kind": "min", "amount": "-5"}]}},
                         {"rules": {"setups": ["remote", "teleport"]}}):
            code, out = self.req("/api/profile", {"sections": {"answers": {"start": "Monday"}, **sections}})
            self.assertEqual(code, 400, sections)
            self.assertIn("error", out)
        self.assertEqual(self.req("/api/profile")[1]["answers"]["start"], "Immediately")

    def test_pay_rules_are_cleaned_and_kept_in_order(self):
        rows = [{"setup": "onsite", "detail": " Manila ", "kind": "min", "amount": "110,000", "tolerance": "5000"},
                {"setup": "relocation", "kind": "median", "amount": 5, "tolerance": 3},
                {"setup": "any", "kind": "none", "amount": 9, "tolerance": 9}]
        code, p = self.req("/api/profile", {"sections": {"rules": {"comp": rows}}})
        self.assertEqual(code, 200)
        self.assertEqual(p["rules"]["comp"], [
            {"setup": "onsite", "detail": "Manila", "kind": "min", "amount": 110000, "tolerance": 5000},
            {"setup": "relocation", "detail": "", "kind": "median", "amount": None, "tolerance": 3},
            {"setup": "any", "detail": "", "kind": "none", "amount": None, "tolerance": 0}])

    def test_resume_is_kept_and_read_but_the_profile_is_not_changed(self):
        code, out = self.resume("jane.md", RESUME.encode())
        self.assertEqual(code, 200)
        self.assertEqual(out["fields"]["name"], "Jane Roe")
        self.assertEqual(out["fields"]["headline"], "QA Engineer")
        self.assertEqual((out["fields"]["email"], out["fields"]["years"]), ("jane@example.com", "5"))
        self.assertIn("location", out["check"])
        self.assertEqual(out["profile"]["meta"]["resume"]["name"], "jane.md")
        self.assertEqual(out["profile"]["personal"]["name"], "")
        self.assertTrue((pf.FOLDER / "profile" / "resume.md").is_file())
        code, p = self.req("/api/profile/resume/remove", {})
        self.assertIsNone(p["meta"]["resume"])
        self.assertFalse((pf.FOLDER / "profile" / "resume.md").exists())

    def test_resume_rejects_wrong_type_and_empty_and_big_files(self):
        self.assertEqual(self.resume("cv.exe", b"x")[0], 400)
        self.assertEqual(self.resume("cv.md", b"")[0], 400)
        self.assertIn(self.raw("/api/profile/resume", b"x" * (pf.MAX_RESUME + 2), {"X-Filename": "a.md"})[0], (0, 400))
        self.assertIsNone(self.req("/api/profile")[1]["meta"]["resume"])

    def test_unreadable_resume_is_kept_with_a_note(self):
        code, out = self.resume("scan.docx", b"not a zip")
        self.assertEqual(code, 200)
        self.assertEqual(out["fields"], {})
        self.assertIn("couldn't be read", out["note"])

    def test_photo_roundtrip_and_rules(self):
        self.assertEqual(self.req("/api/profile/photo")[0], 404)
        self.assertEqual(self.raw("/api/profile/photo", b"hello", {"Content-Type": "image/png"})[0], 400)
        self.assertIn(self.raw("/api/profile/photo", PNG + b"0" * (pf.MAX_PHOTO), {"Content-Type": "image/png"})[0], (0, 400))
        code, out = self.raw("/api/profile/photo", PNG, {"Content-Type": "image/png"})
        self.assertEqual(code, 200)
        with urllib.request.urlopen(self.base + "/api/profile/photo") as res:
            self.assertEqual((res.headers["Content-Type"], res.read()), ("image/png", PNG))
        self.assertEqual(self.req("/api/profile/photo/remove", {})[1]["meta"]["photo"], None)
        self.assertEqual(self.req("/api/profile/photo")[0], 404)

    def test_reset_clears_everything_here(self):
        self.req("/api/profile", {"sections": {"personal": {"name": "Jane"}}, "finish": True})
        self.resume("jane.md", RESUME.encode())
        p = self.req("/api/profile/reset", {})[1]
        self.assertEqual((p["personal"]["name"], p["meta"]), ("", pf.DEFAULTS["meta"]))
        self.assertEqual(list((pf.FOLDER / "profile").glob("*")), [])

    def test_page_assets_and_export_are_served(self):
        for path, needle in (("/profile", b"Profile"), ("/profile.js", b"Board"), ("/profile.css", b".shell"),
                             ("/design.css", b"--accent")):
            with urllib.request.urlopen(self.base + path) as res:
                self.assertIn(needle, res.read(), path)
        with urllib.request.urlopen(self.base + "/api/profile/export") as res:
            self.assertIn("attachment", res.headers["Content-Disposition"])

    def test_completeness_counts_what_is_filled(self):
        self.assertEqual(self.req("/api/profile")[1]["completeness"], 22)  # comp rules + start date
        p = self.req("/api/profile", {"sections": {"personal": {"name": "J", "email": "j@x.io", "phone": "1", "location": "L", "address": "A"}}})[1]
        self.assertEqual(p["completeness"], 78)


if __name__ == "__main__":
    unittest.main()
