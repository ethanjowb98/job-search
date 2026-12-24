#!/usr/bin/env python3
"""Fetch job postings from sources with a public API or RSS feed.

    python job-search/scripts/fetch_jobs.py                 # last 7 days, all sources
    python job-search/scripts/fetch_jobs.py --days 2
    python job-search/scripts/fetch_jobs.py --sources kalibrr,himalayas
    python job-search/scripts/fetch_jobs.py --include-seen

Writes job-search/data/fetched-jobs.md (overwritten each run). It only reads the
tracker database, to drop postings already applied to, skipped or shortlisted.
Triage is still /job-search: this script does not judge stack, pay or sponsorship.

Not covered (no usable public API): LinkedIn, Jobstreet, Indeed, Wellfound, SEEK.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import html
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
import tracker  # noqa: E402

OUT = ROOT / "data" / "fetched-jobs.md"

QA_TITLE = re.compile(
    r"\b(qa|qe|sdet|quality assurance|quality engineer(ing)?|test(ing)? automation|"
    r"automation (test|qa)|software test(er|ing)?|test engineer|tester)\b", re.I)
ADJACENT_TITLE = re.compile(
    r"\b(release engineer|build (and|&) release|dev ?ops|site reliability|sre|automation engineer|"
    r"developer (tools|productivity|experience)|ai (evaluation|verification|integration|support)|"
    r"(technical )?support engineer|implementation engineer)\b", re.I)
# A location that takes someone working from the Philippines.
OPEN_PLACE = re.compile(
    r"philippines|manila|cebu|makati|taguig|pasig|quezon|davao|\bapac\b|\basia\b|"
    r"south ?east asia|worldwide|anywhere|global", re.I)


def get(url, as_json=True):
    req = urllib.request.Request(url, headers={"User-Agent": "job-fetch/1.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        body = r.read()
    return json.loads(body) if as_json else body


def day(value):
    """Epoch seconds, ISO text or an RSS date -> date, or None."""
    if not value:
        return None
    try:
        if str(value).isdigit():
            n = int(value)
            return dt.datetime.fromtimestamp(n / 1000 if n > 1e11 else n, dt.timezone.utc).date()
        if "," in str(value):
            return parsedate_to_datetime(value).date()
        return dt.date.fromisoformat(str(value)[:10])
    except (ValueError, OverflowError, OSError):
        return None


def pay(low, high, currency="", period=""):
    nums = []
    for v in (low, high):
        try:
            if v and float(v) > 0:
                nums.append(f"{float(v):,.0f}")
        except ValueError:
            pass
    return " ".join(filter(None, [currency or "", "-".join(nums), period or ""])) if nums else ""


def job(source, company, title, location, url, posted, salary="", note=""):
    clean = lambda s: " ".join(html.unescape(str(s or "")).split())
    return dict(source=source, company=clean(company), title=clean(title), location=clean(location),
                url=str(url or ""), posted=day(posted), pay=salary, note=note)


# ---- sources ----

def himalayas():
    seen = set()
    for q in ("qa", "sdet", "test automation", "quality engineer", "devops", "release engineer",
              "automation engineer", "support engineer"):
        for scope in ("country=PH", "worldwide=true"):
            url = f"https://himalayas.app/jobs/api/search?q={urllib.parse.quote(q)}&{scope}&sort=recent"
            for j in get(url).get("jobs", []):
                if j["guid"] in seen:
                    continue
                seen.add(j["guid"])
                places = j.get("locationRestrictions") or []
                places = [p.get("name", "") if isinstance(p, dict) else str(p) for p in places]
                yield job("Himalayas", j.get("companyName"), j.get("title"), ", ".join(places) or "Worldwide",
                          j.get("applicationLink") or j["guid"], j.get("pubDate"),
                          pay(j.get("minSalary"), j.get("maxSalary"), j.get("currency"), j.get("salaryPeriod")))


def remoteok():
    for j in get("https://remoteok.com/api")[1:]:  # first item is the legal notice
        yield job("RemoteOK", j.get("company"), j.get("position"), j.get("location") or "Remote",
                  j.get("url"), j.get("date"), pay(j.get("salary_min"), j.get("salary_max"), "USD", "yearly"))


def remotive():
    for j in get("https://remotive.com/api/remote-jobs").get("jobs", []):
        yield job("Remotive", j.get("company_name"), j.get("title"), j.get("candidate_required_location") or "Remote",
                  j.get("url"), j.get("publication_date"), j.get("salary") or "")


def jobicy():
    seen = set()
    for extra in ("&tag=qa", "&tag=devops", "&tag=automation", "&geo=apac", "&geo=philippines"):
        try:
            rows = get("https://jobicy.com/api/v2/remote-jobs?count=50" + extra).get("jobs", [])
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):  # Jobicy answers this way when a filter matches nothing
                continue
            raise
        for j in rows:
            if j["id"] not in seen:
                seen.add(j["id"])
                yield job("Jobicy", j.get("companyName"), j.get("jobTitle"), j.get("jobGeo") or "Remote",
                          j.get("url"), j.get("pubDate"),
                          pay(j.get("salaryMin"), j.get("salaryMax"), j.get("salaryCurrency"), j.get("salaryPeriod")))


def wwr():
    seen = set()
    for feed in ("remote-devops-sysadmin-jobs", "remote-back-end-programming-jobs",
                 "remote-full-stack-programming-jobs", "remote-customer-support-jobs", "all-other-remote-jobs"):
        root = ET.fromstring(get(f"https://weworkremotely.com/categories/{feed}.rss", as_json=False))
        for item in root.iter("item"):
            link = item.findtext("link")
            if link not in seen:
                seen.add(link)
                company, _, title = (item.findtext("title") or "").partition(": ")
                yield job("WeWorkRemotely", company, title or company, item.findtext("region") or "Remote",
                          link, item.findtext("pubDate"))


def arbeitnow():
    """Europe (mostly Germany); only postings flagged as offering visa sponsorship."""
    url = "https://www.arbeitnow.com/api/job-board-api?visa_sponsorship=true"
    for _ in range(5):
        data = get(url)
        for j in data.get("data", []):
            yield job("Arbeitnow", j.get("company_name"), j.get("title"), j.get("location"),
                      j.get("url"), j.get("created_at"), note="visa sponsorship (site flag, verify)")
        url = (data.get("links") or {}).get("next")
        if not url:
            break


def kalibrr():
    """The endpoint kalibrr.com's own search page calls; undocumented, so it may change."""
    seen = set()
    for q in ("qa", "sdet", "test automation", "quality assurance engineer", "devops",
              "release engineer", "automation engineer", "implementation engineer"):
        url = f"https://www.kalibrr.com/kjs/job_board/search?limit=50&offset=0&text={urllib.parse.quote(q)}"
        for j in get(url).get("jobs", []):
            if j["id"] in seen:
                continue
            seen.add(j["id"])
            place = (j.get("google_location") or {}).get("address_components") or {}
            code = (j.get("company") or {}).get("code", "")
            setup = "remote" if j.get("is_work_from_home") else "hybrid" if j.get("is_hybrid") else "on-site"
            yield job("Kalibrr", j.get("company_name"), j.get("name"),
                      ", ".join(filter(None, [place.get("city"), place.get("country"), setup])),
                      f"https://www.kalibrr.com/c/{code}/jobs/{j['id']}/{j.get('slug', '')}",
                      j.get("activation_date"),
                      pay(j.get("base_salary"), j.get("maximum_salary"), j.get("salary_currency"),
                          j.get("salary_interval")))


def ats():
    """Greenhouse, Lever and Ashby boards for the company list kept in ats_scan.py."""
    text = (ROOT / "scripts" / "ats_scan.py").read_text(encoding="utf-8")
    slugs = dict.fromkeys(re.search(r'slugs="""(.*?)"""', text, re.S).group(1).split())

    def board(slug):
        found = []
        for kind, url in (("Greenhouse", f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs"),
                          ("Lever", f"https://api.lever.co/v0/postings/{slug}?mode=json"),
                          ("Ashby", f"https://api.ashbyhq.com/posting-api/job-board/{slug}")):
            try:
                data = get(url)
                if kind == "Greenhouse":
                    found += [job(kind, slug, j["title"], j["location"]["name"], j["absolute_url"],
                                  j.get("first_published") or j.get("updated_at")) for j in data.get("jobs", [])]
                elif kind == "Lever":
                    found += [job(kind, slug, j["text"], (j.get("categories") or {}).get("location"),
                                  j["hostedUrl"], j.get("createdAt")) for j in data]
                else:
                    found += [job(kind, slug, j["title"],
                                  (j.get("location") or "") + (" (remote)" if j.get("isRemote") else ""),
                                  j["jobUrl"], j.get("publishedAt")) for j in data.get("jobs", [])]
            except Exception:  # most slugs don't exist on most platforms
                pass
        return found

    with cf.ThreadPoolExecutor(12) as pool:
        for found in pool.map(board, slugs):
            yield from found


SOURCES = {f.__name__: f for f in (himalayas, remoteok, remotive, jobicy, wwr, arbeitnow, kalibrr, ats)}


# ---- filtering ----

def location_ok(j):
    if j["source"] == "Arbeitnow":  # already limited to visa sponsorship
        return True
    if j["source"] == "Kalibrr":
        return "Philippines" in j["location"] or "remote" in j["location"]
    place = j["location"]
    if OPEN_PLACE.search(place):
        return True
    # "Remote" with no country named: keep it and let triage check.
    return bool(re.fullmatch(r"\W*(fully )?remote( job)?\W*( \(remote\))?", place, re.I))


def norm(text):
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def seen_index():
    conn = tracker.connect(readonly=True)
    rows = conn.execute("SELECT company, role, url_key FROM v_seen").fetchall()
    return ({r["url_key"] for r in rows if r["url_key"]},
            {(norm(r["company"]), norm(r["role"])) for r in rows})


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--days", type=int, default=7, help="only postings this recent (default 7)")
    p.add_argument("--sources", help="comma list of: " + ", ".join(SOURCES))
    p.add_argument("--include-seen", action="store_true", help="keep postings already in the tracker")
    p.add_argument("--out", type=Path, default=OUT)
    a = p.parse_args()

    names = a.sources.split(",") if a.sources else list(SOURCES)
    unknown = [n for n in names if n not in SOURCES]
    if unknown:
        p.error("unknown source: " + ", ".join(unknown))

    def run(name):
        try:
            return name, list(SOURCES[name]()), None
        except Exception as e:  # one broken source must not lose the others
            return name, [], f"{type(e).__name__}: {e}"

    cutoff = dt.date.today() - dt.timedelta(days=a.days)
    keys, pairs = seen_index()
    kept, dupes, stats, failed = [], set(), [], []
    with cf.ThreadPoolExecutor(len(names)) as pool:
        for name, rows, error in pool.map(run, names):
            if error:
                failed.append(f"{name}: {error}")
                continue
            matched = seen = new = 0
            for j in rows:
                core = bool(QA_TITLE.search(j["title"]))
                if not (core or ADJACENT_TITLE.search(j["title"])) or not location_ok(j):
                    continue
                if j["posted"] and j["posted"] < cutoff:
                    continue
                pair = (norm(j["company"]), norm(j["title"]))
                if pair in dupes:
                    continue
                dupes.add(pair)
                matched += 1
                if not a.include_seen and (tracker.url_key(j["url"]) in keys or pair in pairs):
                    seen += 1
                    continue
                j["group"] = "QA" if core else "Adjacent"
                kept.append(j)
                new += 1
            stats.append(f"{name}: {len(rows)} fetched, {matched} matched, {seen} already seen, {new} new")

    cell = lambda s: str(s).replace("|", "/")
    lines = [f"# Fetched postings, {dt.date.today().isoformat()} (last {a.days} days)", "",
             "Generated by `job-search/scripts/fetch_jobs.py`; overwritten each run. Not triaged.", ""]
    lines += [f"- {s}" for s in stats] + [f"- FAILED {f}" for f in failed]
    for group in ("QA", "Adjacent"):
        rows = sorted((j for j in kept if j["group"] == group),
                      key=lambda j: j["posted"] or dt.date.min, reverse=True)
        lines += ["", f"## {group} titles ({len(rows)})", ""]
        if rows:
            lines += ["| Posted | Company | Role | Location | Pay | Source | Note |", "|---|---|---|---|---|---|---|"]
            lines += [f"| {j['posted'] or '?'} | {cell(j['company'])} | [{cell(j['title']).replace('[', '(').replace(']', ')')}]"
                      f"({j['url']}) | {cell(j['location'])} | {cell(j['pay'])} | {j['source']} | {j['note']} |"
                      for j in rows]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print("\n".join(stats + [f"FAILED {f}" for f in failed]))
    print(f"{len(kept)} new postings -> {a.out}")
    return 1 if failed and len(failed) == len(names) else 0


if __name__ == "__main__":
    sys.exit(main())
