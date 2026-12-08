#!/usr/bin/env python3
"""Refresh the headline lists on the site from public RSS feeds.

Run by .github/workflows/update-news.yml. It:
  1. downloads the feeds (keeps the old headlines if a download fails),
  2. saves them to data/news.json,
  3. rewrites the marked sections inside the HTML pages,
  4. refreshes sitemap.xml.

Nothing is written when the headlines have not changed, so the repo does not
fill up with empty commits.

Test without internet:  python3 update_site.py --from-dir some_folder
(the folder needs education.xml, jobs.xml and current.xml)
"""
import argparse
import html
import json
import re
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
SITE = "https://sandeepswami7426-oss.github.io/latest-education-hub/"

FEEDS = {
    "education": ("HT Education", "https://www.hindustantimes.com/feeds/rss/education/rssfeed.xml"),
    "jobs": ("HT Employment News", "https://www.hindustantimes.com/feeds/rss/education/employment-news/rssfeed.xml"),
    "current": ("HT Competitive Exams", "https://www.hindustantimes.com/feeds/rss/education/competitive-exams/rssfeed.xml"),
}
TAGS = {"education": "Education", "jobs": "Jobs", "current": "Current Affairs", "results": "Result"}
PAGES = {"jobs": "jobs.html", "education": "education.html", "current": "current-affairs.html", "results": "results.html"}
ALL_PAGES = ["index.html", "jobs.html", "results.html", "education.html", "current-affairs.html",
             "quizzes.html", "about.html", "contact.html", "privacy.html"]
RESULT_WORDS = re.compile(r"result|answer key|scorecard|score card|cut[- ]?off|merit list", re.I)
KEEP_PER_CATEGORY = 15
USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
              "Chrome/124.0 Safari/537.36")


def clean(text):
    return re.sub(r"\s+", " ", html.unescape(text or "")).strip()


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def parse(raw, source):
    items = []
    root = ET.fromstring(raw)
    for it in root.findall("./channel/item"):
        title = clean(it.findtext("title"))
        link = clean(it.findtext("link"))
        if not title or not re.match(r"^https?://", link):
            continue
        try:
            when = parsedate_to_datetime(it.findtext("pubDate")).astimezone(IST).isoformat()
        except (TypeError, ValueError):
            when = ""
        items.append({"title": title, "link": link, "date": when, "source": source})
    return items


def load_previous():
    path = ROOT / "data" / "news.json"
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"updated": "", "items": {k: [] for k in FEEDS}}


def merge(new, old):
    seen, merged = set(), []
    for item in new + old:
        if item["link"] in seen:
            continue
        seen.add(item["link"])
        merged.append(item)
    merged.sort(key=lambda x: x["date"], reverse=True)
    return merged[:KEEP_PER_CATEGORY]


def fmt_date(iso):
    if not iso:
        return ""
    return datetime.fromisoformat(iso).strftime("%d %b %Y")


def tag_for(item, fallback):
    """Pick a small label from the article's own section in its URL."""
    link = item["link"]
    if "/employment-news/" in link:
        return "Jobs"
    if "/exam-results/" in link or RESULT_WORDS.search(item["title"]):
        return "Result"
    if "/competitive-exams/" in link:
        return "Exams"
    return TAGS[fallback]


def li(item, tag=None):
    badge = f'<span class="tag">{html.escape(tag)}</span>' if tag else ""
    meta = " · ".join(x for x in (html.escape(item["source"], quote=False), fmt_date(item["date"])) if x)
    return (f'<li>{badge}<a href="{html.escape(item["link"], quote=True)}" target="_blank" rel="noopener noreferrer">'
            f'{html.escape(item["title"], quote=False)}</a><span class="meta">{meta}</span></li>')


def dedupe_by_title(items):
    seen, out = set(), []
    for item in items:
        key = item["title"].lower()
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out


def replace_region(text, key, content):
    pattern = re.compile(rf"(<!--{key}:start-->).*?(<!--{key}:end-->)", re.S)
    if not pattern.search(text):
        return text, False
    return pattern.sub(lambda m: f"{m.group(1)}\n        {content}\n        {m.group(2)}", text, count=1), True


def build_sections(items):
    sections = {}
    for key in FEEDS:
        sections[key] = "\n        ".join(li(i) for i in dedupe_by_title(items[key])[:12])
    every = []
    for key in FEEDS:
        for i in items[key]:
            every.append((i, key))
    every.sort(key=lambda p: p[0]["date"], reverse=True)

    results, seen = [], set()
    for i, _ in every:
        if RESULT_WORDS.search(i["title"]) and i["title"].lower() not in seen:
            seen.add(i["title"].lower())
            results.append(i)
    sections["results"] = "\n        ".join(li(i) for i in results[:12])

    home, seen = [], set()
    for i, key in every:
        if i["title"].lower() not in seen:
            seen.add(i["title"].lower())
            home.append(li(i, tag_for(i, key)))
    sections["home"] = "\n        ".join(home[:8])
    return sections


def write_pages(sections, stamp):
    for name in ALL_PAGES:
        path = ROOT / name
        if not path.exists():
            continue
        text = path.read_text(encoding="utf-8")
        original = text
        for key, body in sections.items():
            if body:
                text, _ = replace_region(text, f"NEWS:{key}", body)
        text, _ = replace_region(text, "UPDATED", f"Last updated: {stamp}")
        if text != original:
            path.write_text(text, encoding="utf-8")


def write_sitemap(day):
    urls = [SITE] + [SITE + p for p in ALL_PAGES if p != "index.html"]
    rows = "\n".join(f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{day}</lastmod>\n  </url>" for u in urls)
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + "\n</urlset>\n",
        encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-dir", help="read education.xml, jobs.xml, current.xml from this folder instead of the internet")
    args = ap.parse_args()

    previous = load_previous()
    items = {}
    failures = 0
    for key, (source, url) in FEEDS.items():
        old = previous.get("items", {}).get(key, [])
        try:
            raw = (Path(args.from_dir) / f"{key}.xml").read_bytes() if args.from_dir else fetch(url)
            fresh = parse(raw, source)
            if not fresh:
                raise ValueError("feed had no items")
            items[key] = merge(fresh, old)
            print(f"{key}: {len(fresh)} items fetched")
        except Exception as exc:  # keep the old headlines if one feed is down
            failures += 1
            items[key] = old
            print(f"{key}: could not update ({exc}); keeping {len(old)} old items", file=sys.stderr)

    if failures == len(FEEDS) and not any(items.values()):
        print("No headlines available at all; nothing written.", file=sys.stderr)
        return 1

    if items == previous.get("items") and previous.get("updated"):
        print("Headlines unchanged; nothing to write.")
        return 0

    now = datetime.now(IST)
    stamp = now.strftime("%d %b %Y, %I:%M %p IST")
    (ROOT / "data").mkdir(exist_ok=True)
    (ROOT / "data" / "news.json").write_text(
        json.dumps({"updated": stamp, "items": items}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    write_pages(build_sections(items), stamp)
    write_sitemap(now.strftime("%Y-%m-%d"))
    print(f"Site updated: {stamp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
