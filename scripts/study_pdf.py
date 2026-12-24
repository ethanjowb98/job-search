#!/usr/bin/env python
"""
study_pdf.py - one downloadable PDF per study set: the study documents of a company or study pack,
and each quiz (questions first, answer key at the end).

Usage:
    python scripts/study_pdf.py                  # all sets below
    python scripts/study_pdf.py tp-icap          # one folder or set

Output: job-search/interview-prep/pdf/ (*.pdf is gitignored). Rerun after the notes or quiz change.
The job board's "Download PDF" links call build(), which also covers any other prep folder.
Needs the same things as md_to_pdf.py: the `markdown` package and Microsoft Edge.
"""
import html
import json
import random
import re
import subprocess
import shutil
import sys
import tempfile
import threading
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "scripts"), str(REPO / "job-search" / "app")]

from jobboard.features import interview as iv  # noqa: E402  (same safe Markdown rendering as the job board)
from md_to_pdf import find_edge  # noqa: E402

SKIP = {"00-ste-writing-rules.md"}  # for whoever writes the notes, not study material
LOCK = threading.Lock()  # the board serves requests in parallel; one PDF is made at a time

# set name: (file name, title, documents in reading order, relative to interview-prep/)
# Documents added to a folder later follow the listed ones; a folder not listed here takes all of its own.
SETS = {
    "tp-icap": ("TP-ICAP-Study-Materials", "TP ICAP, round 1: study materials", [
        "tp-icap/01-first-round-2026-12-02.md",
        "tp-icap/fix-explained-simply.md",
        "tp-icap/fix-and-trade-lifecycle.md",
        "tp-icap/api-testing-and-fix-flows.md",
        "tp-icap/lab/README.md",
        "tp-icap/lab/SPEC.md",
        "tp-icap/lab/tdd/README.md",
    ]),
    "macquarie": ("Macquarie-Study-Materials", "Macquarie, HR screen: study materials", [
        "macquarie/01-hr-screen-2026-12-03.md",
        "macquarie/job-posting.md",
        "macquarie/fx-basics-for-testers.md",
        "macquarie/test-planning.md",
    ]),
    "automation-architecture": ("Automation-Architecture","Automation architecture", [
        f"automation-architecture/{name}.md" for name in (
            "README", "01-study-checklist", "02-general-architecture", "03-framework-design",
            "04-ai-in-automation", "05-testing-ai-systems", "06-interview-qa", "07-labs",
            "08-deep-dives-architecture", "09-deep-dives-ai", "10-ai-integration-qa-and-teams")
    ]),
    "qa-concepts": ("QA-Concepts", "QA concepts", [
        f"qa-concepts/{name}.md" for name in (
            "README", "01-quality-vs-delivery-answers", "02-risk-based-testing-and-good-enough",
            "03-dora-metrics", "04-testing-concepts-glossary", "05-study-checklist", "06-deep-dives",
            "07-severity-and-priority-examples")
    ]),
    "websocket-prep": ("WebSockets", "WebSocket testing", [
        f"websocket-prep/{name}.md" for name in (
            "README", "01-protocol-and-lifecycle", "02-testing-model", "03-failure-modes",
            "04-playwright-websockets", "05-interview-answers", "lab/README")
    ]),
    "general": ("General-Interview-Prep", "General interview prep", [
        "question-bank-and-answer-frameworks.md",
        "step-playbooks.md",
        "intro-video-script-general.md",
    ]),
}

CSS = """
@page { size: A4; margin: 16mm 14mm 18mm;
        @bottom-center { content: counter(page) " / " counter(pages); font: 8pt Segoe UI, sans-serif; color: #666; } }
body { font: 11pt/1.5 Segoe UI, Helvetica, Arial, sans-serif; color: #1a1a1a; margin: 0; overflow-wrap: anywhere; }
h1, h2, h3, h4 { line-height: 1.25; margin: 1.3em 0 .5em; break-after: avoid; }
h1 { font-size: 19pt; border-bottom: 1px solid #ccc; padding-bottom: .2em; }
h2 { font-size: 15pt; border-bottom: 1px solid #eee; }
h3 { font-size: 12.5pt; }
section { break-before: page; }
section > h1:first-child { margin-top: 0; }
code { font-family: Consolas, monospace; background: #f3f3f3; padding: 0 .25em; border-radius: 3px; font-size: .9em; }
pre { background: #f6f6f6; border: 1px solid #ddd; border-radius: 4px; padding: .6em .7em;
      white-space: pre-wrap; font-size: 8pt; line-height: 1.35; }
pre code { background: none; padding: 0; font-size: inherit; }
table { border-collapse: collapse; width: 100%; margin: 1em 0; font-size: 9.5pt; }
th, td { border: 1px solid #ccc; padding: .35em .5em; text-align: left; vertical-align: top; overflow-wrap: break-word; }
th { background: #f3f3f3; }
tr, li { break-inside: avoid; }
blockquote { border-left: 3px solid #ccc; margin-left: 0; padding-left: 1em; color: #555; }
a { color: #0b5fff; text-decoration: none; }
a:not([href]) { color: inherit; }
.q { break-inside: avoid; margin: 0 0 1.1em; }
.q p { margin: .2em 0; }
.opts { list-style: upper-alpha; margin: .3em 0; }
.line { border-bottom: 1px solid #999; height: 1.8em; }
.note { color: #555; font-size: 9.5pt; }
"""


def esc(text):
    return html.escape(str(text))


def slug(doc):
    return re.sub(r"[^a-z0-9]+", "-", doc.lower().removesuffix(".md")).strip("-")


class Problem(Exception):
    def __init__(self, message, code=500):
        super().__init__(message)
        self.code = code


def documents(key):
    """A set's documents: the listed ones in reading order, then the folder's others."""
    prep = iv.prep_root()
    listed = [d for d in SETS.get(key, ("", "", []))[2] if (prep / d).is_file()]
    found = [d["path"].removeprefix("interview-prep/") for d in iv.folder_docs(prep / key)]
    extra = [d for d in found if d not in listed and Path(d).name not in SKIP
             and not (listed and Path(d).name == "README.md")]  # a listed set leaves its index out on purpose
    return listed + extra


def section(doc, included):
    """One document as a section, with its links pointing inside this PDF (or shown as plain text)."""
    path = iv.prep_root() / doc
    body = iv.render_markdown(path.read_text(encoding="utf-8-sig"), path.parent)
    body = re.sub(r'(<h\d) id="doc-', rf'\1 id="{slug(doc)}--', body)

    def link(match):
        attrs = dict(re.findall(r'([\w-]+)="([^"]*)"', match.group(1)))
        if re.match(r"(?i)(https?|mailto):", attrs.get("href", "")):
            return f'<a href="{attrs["href"]}">'
        target = attrs.get("data-doc", "").removeprefix("interview-prep/") if "data-doc" in attrs else None
        if target is None and "data-anchor" in attrs:
            target = doc
        if target in included:
            anchor = attrs.get("data-anchor")
            return f'<a href="#{slug(target)}{"--" + anchor if anchor else ""}">'
        return "<a>"

    return f'<section id="{slug(doc)}">{re.sub(r"<a ([^>]*)>", link, body)}</section>'


def study_html(title, docs):
    contents = "".join(f'<li><a href="#{slug(d)}">{esc(iv.title_of(iv.prep_root() / d))}</a></li>' for d in docs)
    return (f'<h1>{esc(title)}</h1><p class="note">Made {date.today()}</p><h2>Contents</h2><ol>{contents}</ol>'
            + "".join(section(d, set(docs)) for d in docs))


def quiz_html(quiz):
    topics = {}
    for q in quiz["questions"]:
        topics.setdefault(q["topic"], []).append(q)
    asked, key, number = [], [], 0
    for topic, questions in topics.items():
        asked.append(f"<h2>{esc(topic)}</h2>")
        key.append(f"<h2>{esc(topic)}</h2>")
        for q in questions:
            number += 1
            block = f'<div class="q"><p><strong>{number}. {esc(q["q"])}</strong></p>'
            if q["type"] == "choice":
                # The file mostly lists the right option first; shuffle, the same way on every run.
                order = list(range(len(q["options"])))
                random.Random(q["id"]).shuffle(order)
                block += '<ol class="opts">' + "".join(f"<li>{esc(q['options'][i])}</li>" for i in order) + "</ol>"
                answer = f"<p><strong>{'ABCDEFGH'[order.index(q['answer'])]}.</strong> {esc(q['options'][q['answer']])}</p>"
            elif q["type"] == "text":
                block += '<div class="line"></div>'
                answer = f"<p><strong>{esc(' or '.join(q['accept']))}</strong></p>"
            else:
                block += '<p class="note">Answer out loud.</p>'
                answer = "<p>A good answer covers:</p><ul>" + "".join(f"<li>{esc(p)}</li>" for p in q["points"]) + "</ul>"
                if q.get("model"):
                    answer += f"<p><em>Model answer:</em> {esc(q['model'])}</p>"
            asked.append(block + "</div>")
            why = f"<p>{esc(q['why'])}</p>" if q.get("why") else ""
            key.append(f'<div class="q"><p><strong>{number}. {esc(q["q"])}</strong></p>{answer}{why}</div>')
    return (f'<h1>{esc(quiz["title"])}: quiz</h1><p class="note">{number} questions. The answer key starts on '
            f'a new page after the last one. Made {date.today()}.</p>' + "".join(asked)
            + "<section><h1>Answer key</h1>" + "".join(key) + "</section>")


def write_pdf(name, title, body):
    edge = find_edge()
    out = iv.prep_root() / "pdf" / f"{name}.pdf"
    page = f'<!doctype html><meta charset="utf-8"><title>{esc(title)}</title><style>{CSS}</style><body>{body}</body>'
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        source, made = Path(tmp) / f"{name}.html", Path(tmp) / f"{name}.pdf"
        source.write_text(page, encoding="utf-8")
        result = subprocess.run(
            [edge, "--headless=new", "--disable-gpu", f"--user-data-dir={Path(tmp) / 'edge'}", "--no-pdf-header-footer",
             "--generate-pdf-document-outline", f"--print-to-pdf={made}", source.as_uri()],
            capture_output=True, text=True, errors="replace", timeout=180)
        if result.returncode != 0 or not made.exists():
            raise Problem(f"Edge PDF export failed for {name}\n{result.stderr}")
        out.parent.mkdir(exist_ok=True)
        shutil.move(made, out)
    return out


def build(key, quiz=False):
    """Makes the PDF of one set's study documents, or of its quiz, and returns its path."""
    if not re.fullmatch(r"[\w-]+", key):
        raise Problem("There is no such study set.", 404)
    prep = iv.prep_root()
    listed = SETS.get(key)
    source = prep / key / iv.QUIZ
    if quiz and not source.is_file():
        raise Problem("There is no quiz for this folder yet.", 404)
    if not quiz and not documents(key):
        raise Problem("There are no study documents for this folder.", 404)
    try:
        with LOCK:
            if quiz:
                data = json.loads(source.read_text(encoding="utf-8-sig"))
                name = listed[0].removesuffix("-Study-Materials") if listed else key
                return write_pdf(f"{name}-Quiz", data["title"], quiz_html(data))
            if listed:
                name, title = listed[:2]
            else:
                index = prep / key / "README.md"
                name, title = key, iv.title_of(index) if index.is_file() else key.replace("-", " ")
            return write_pdf(name, title, study_html(title, documents(key)))
    except (SystemExit, OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired) as e:
        raise Problem(f"Couldn't make the PDF: {e}") from e  # SystemExit: md_to_pdf found no Edge


def main(wanted):
    quizzes = [p.parent.name for p in sorted(iv.prep_root().glob(f"*/{iv.QUIZ}"))]
    keys = list(dict.fromkeys([*SETS, *quizzes]))
    unknown = [w for w in wanted if w not in keys and not documents(w)]
    if unknown:
        sys.exit(f"Unknown set: {', '.join(unknown)}. Choose from: {', '.join(keys)}, or any prep folder")
    for key in wanted or keys:
        for quiz in (False, True):
            if (key in quizzes) if quiz else documents(key):
                try:
                    out = build(key, quiz)
                except Problem as e:
                    sys.exit(str(e))
                pages = len(re.findall(rb"/Type\s*/Page\b", out.read_bytes()))
                print(f"{out}  ({pages} pages, {out.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main(sys.argv[1:])
