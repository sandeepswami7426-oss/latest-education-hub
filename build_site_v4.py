#!/usr/bin/env python3
"""Latest Education Hub: site generator.

One script builds the whole website:
  * downloads public news feeds (govt, India, business, world, education, jobs),
  * reads your own job posts from jobs.json,
  * writes every HTML page, style.css, app.js, sitemap.xml and robots.txt.

Run by GitHub Actions (.github/workflows/update-news.yml). Safe to run by hand:
    python3 update_site.py
Test without internet (needs <feed id>.xml files in a folder):
    python3 update_site.py --from-dir some_folder

Files you edit by hand:  jobs.json  (your job posts)   site.json  (email, links)
Everything else is generated. Do not edit the generated pages, they get overwritten.
"""
import argparse
import hashlib
import html
import json
import re
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
KEEP_PER_FEED = 25
UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/124.0 Safari/537.36")

DEFAULT_SITE = {
    "site_name": "Latest Education Hub",
    "base_url": "https://sandeepswami7426-oss.github.io/latest-education-hub/",
    "email": "latesteducationhub@gmail.com",
    "owner": "Sandeep Swami",
    "alert_form_url": "",
    "whatsapp_url": "",
    "telegram_url": "",
}

# ---------------------------------------------------------------- feeds ----
def F(fid, cat, lang, src, url):
    return {"id": fid, "cat": cat, "lang": lang, "src": src, "url": url}

FEEDS = [
    # government
    F("pib_en", "govt", "en", "PIB", "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=1&Regid=3"),
    F("pib_hi", "govt", "hi", "PIB (हिन्दी)", "https://www.pib.gov.in/RssMain.aspx?ModId=6&Lang=2&Regid=3"),
    F("rbi", "govt", "en", "RBI", "https://www.rbi.org.in/pressreleases_rss.xml"),
    # India
    F("hindu_nat", "india", "en", "The Hindu", "https://www.thehindu.com/news/national/feeder/default.rss"),
    F("ht_india", "india", "en", "Hindustan Times", "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml"),
    F("ie_india", "india", "en", "Indian Express", "https://indianexpress.com/section/india/feed/"),
    F("et_nation", "india", "en", "Economic Times", "https://economictimes.indiatimes.com/news/politics-and-nation/rssfeeds/1052732854.cms"),
    # business and economy
    F("et_econ", "business", "en", "Economic Times", "https://economictimes.indiatimes.com/news/economy/rssfeeds/1373380680.cms"),
    F("et_mkts", "business", "en", "Economic Times", "https://economictimes.indiatimes.com/markets/rssfeeds/1977021501.cms"),
    F("hindu_econ", "business", "en", "The Hindu", "https://www.thehindu.com/business/Economy/feeder/default.rss"),
    F("hindu_bl", "business", "en", "BusinessLine", "https://www.thehindubusinessline.com/feeder/default.rss"),
    F("mint_econ", "business", "en", "Mint", "https://www.livemint.com/rss/economy"),
    # world
    F("bbc_world", "world", "en", "BBC News", "https://feeds.bbci.co.uk/news/world/rss.xml"),
    F("aljazeera", "world", "en", "Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml"),
    F("hindu_world", "world", "en", "The Hindu", "https://www.thehindu.com/news/international/feeder/default.rss"),
    F("ht_world", "world", "en", "Hindustan Times", "https://www.hindustantimes.com/feeds/rss/world-news/rssfeed.xml"),
    F("bbc_hindi", "world", "hi", "BBC हिन्दी", "https://feeds.bbci.co.uk/hindi/rss.xml"),
    # Hindi sources (URLs from public RSS directories; a feed that fails is skipped and shown in data/feed-status.json)
    F("ndtv_hi", "india", "hi", "NDTV इंडिया", "https://feeds.feedburner.com/ndtvkhabar-latest"),
    F("amar_hi", "india", "hi", "अमर उजाला", "https://www.amarujala.com/rss/breaking-news.xml"),
    F("n18_hi", "india", "hi", "News18 हिन्दी", "https://hindi.news18.com/rss/khabar/nation/nation.xml"),
    F("aajtak_hi", "india", "hi", "आज तक", "https://www.aajtak.in/rssfeeds/?id=home"),
    F("n18_biz_hi", "business", "hi", "News18 हिन्दी", "https://hindi.news18.com/rss/khabar/business/business.xml"),
    F("n18_edu_hi", "education", "hi", "News18 हिन्दी", "https://hindi.news18.com/rss/khabar/education-career/education-career.xml"),
    F("cbhaskar_hi", "jobs", "hi", "Career Bhaskar", "https://careerbhaskar.com/feed/"),
    # education
    F("ht_edu", "education", "en", "HT Education", "https://www.hindustantimes.com/feeds/rss/education/rssfeed.xml"),
    F("hindu_edu", "education", "en", "The Hindu", "https://www.thehindu.com/education/feeder/default.rss"),
    # job news
    F("ht_jobs", "jobs", "en", "HT Employment News", "https://www.hindustantimes.com/feeds/rss/education/employment-news/rssfeed.xml"),
    F("et_jobs", "jobs", "en", "Economic Times", "https://economictimes.indiatimes.com/jobs/rssfeeds/107115.cms"),
    # exams / current affairs
    F("ht_exams", "exams", "en", "HT Competitive Exams", "https://www.hindustantimes.com/feeds/rss/education/competitive-exams/rssfeed.xml"),
]

# category: (page file, icon, English name, Hindi name, English intro, Hindi intro)
CATS = {
    "jobs": ("jobs.html", "💼", "Government Jobs", "सरकारी नौकरी",
             "Latest recruitment news and our own job posts with official apply links.",
             "भर्ती की ताज़ा खबरें और हमारी अपनी जॉब पोस्ट, आधिकारिक आवेदन लिंक के साथ।"),
    "results": ("results.html", "📊", "Results and Admit Cards", "रिज़ल्ट और एडमिट कार्ड",
                "Results, admit cards, answer keys and cut-offs picked from our news feeds.",
                "रिज़ल्ट, एडमिट कार्ड, आंसर की और कट-ऑफ की खबरें।"),
    "education": ("education.html", "📘", "Education Updates", "शिक्षा अपडेट",
                  "Boards, universities, admissions and education policy.",
                  "बोर्ड, विश्वविद्यालय, एडमिशन और शिक्षा नीति।"),
    "india": ("india.html", "🇮🇳", "India News", "भारत समाचार",
              "Top national news from leading Indian news sites.",
              "देश के प्रमुख समाचार साइटों से राष्ट्रीय खबरें।"),
    "business": ("business.html", "💹", "Business and Economy", "बिज़नेस और अर्थव्यवस्था",
                 "Economy, markets, RBI and business news.",
                 "अर्थव्यवस्था, शेयर बाज़ार, RBI और बिज़नेस की खबरें।"),
    "world": ("world.html", "🌍", "World News", "दुनिया की खबरें",
              "News from other countries and the world.",
              "दूसरे देशों और दुनिया भर की खबरें।"),
    "govt": ("govt.html", "🏛️", "Government Notices", "सरकारी सूचनाएँ",
             "Press releases from the Government of India (PIB) and the RBI.",
             "भारत सरकार (PIB) और RBI की प्रेस विज्ञप्तियाँ।"),
    "exams": ("current-affairs.html", "📝", "Exam Prep", "परीक्षा तैयारी",
              "News for competitive exam preparation.",
              "प्रतियोगी परीक्षा की तैयारी के लिए खबरें।"),
}
HOME_ORDER = ["education", "results"]
CA_CATS = ["india", "business", "world", "govt", "exams"]
OLD_PAGES = {"india.html": "india", "business.html": "business", "world.html": "world", "govt.html": "govt"}
NAV = [("education.html", "Education Updates", "शिक्षा अपडेट"), ("jobs.html", "Government Jobs", "सरकारी नौकरी"),
       ("current-affairs.html", "Latest News", "ताज़ा खबरें"), ("results.html", "Results", "रिज़ल्ट"),
       ("quizzes.html", "Quizzes", "क्विज़")]
RESULT_RE = re.compile(r"(result|answer key|admit card|hall ticket|scorecard|score card|cut[- ]?off|merit list|"
                       r"परिणाम|रिज़ल्ट|रिजल्ट|एडमिट कार्ड|आंसर की)", re.I)
OFFICIAL_LINKS = [("UPSC", "https://upsc.gov.in"), ("SSC", "https://ssc.gov.in"), ("IBPS", "https://www.ibps.in"),
                  ("Indian Railways", "https://indianrailways.gov.in"), ("National Career Service", "https://www.ncs.gov.in"),
                  ("Employment News", "https://www.employmentnews.gov.in"), ("NTA", "https://nta.ac.in"),
                  ("CBSE", "https://www.cbse.gov.in")]


# -------------------------------------------------------------- helpers ----
def esc(s):
    return html.escape(s or "", quote=True)


def bi(en, hi=None):
    """English + Hindi text; the page's language button shows one of them."""
    if not hi or hi == en:
        return esc(en)
    return f'<span class="en">{esc(en)}</span><span class="hi">{esc(hi)}</span>'


def clean_text(s):
    s = html.unescape(s or "")
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def shorten(s, n=140):
    if len(s) <= n:
        return s
    cut = s[:n].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return cut + "…"


def fmt_date(iso):
    try:
        return datetime.fromisoformat(iso).strftime("%d %b %Y")
    except (TypeError, ValueError):
        return ""


def parse_date(text):
    if not text:
        return None
    text = text.strip()
    try:
        return parsedate_to_datetime(text).astimezone(IST)
    except (TypeError, ValueError):
        pass
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(IST)
    except ValueError:
        return None


def write_text(path, text):
    p = ROOT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")


def read_json(name, default):
    p = ROOT / name
    if not p.exists():
        return default
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except ValueError as exc:
        print(f"WARNING: {name} is not valid JSON ({exc}); ignoring it.", file=sys.stderr)
        return default


def slugify(s):
    s = re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")
    return s[:60].strip("-") or "job"


# ---------------------------------------------------------------- fetch ----
def http_get(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def _lenient(raw):
    text = raw.decode("utf-8", "ignore")
    out = []
    for block in re.findall(r"<item[ >].*?</item>", text, re.S | re.I):
        def tag(name):
            m = re.search(rf"<{name}[^>]*>(.*?)</{name}>", block, re.S | re.I)
            if not m:
                return ""
            return re.sub(r"^\s*<!\[CDATA\[|\]\]>\s*$", "", m.group(1).strip())
        out.append({"title": tag("title"), "link": tag("link"), "date": tag("pubDate"), "desc": tag("description")})
    return out


def parse_feed(raw):
    rows = []
    try:
        root = ET.fromstring(raw)
    except ET.ParseError:
        rows = _lenient(raw)
    else:
        atom = "{http://www.w3.org/2005/Atom}"
        nodes = root.findall(".//item")
        if nodes:
            for n in nodes:
                link = n.findtext("link") or ""
                if not link.strip().startswith("http"):
                    guid = n.findtext("guid") or ""
                    link = guid if guid.startswith("http") else link
                rows.append({"title": n.findtext("title"), "link": link,
                             "date": n.findtext("pubDate") or n.findtext("{http://purl.org/dc/elements/1.1/}date"),
                             "desc": n.findtext("description")})
        else:
            for n in root.findall(f".//{atom}entry"):
                link = ""
                for l in n.findall(f"{atom}link"):
                    if l.get("href") and l.get("rel", "alternate") == "alternate":
                        link = l.get("href")
                        break
                rows.append({"title": n.findtext(f"{atom}title"), "link": link,
                             "date": n.findtext(f"{atom}published") or n.findtext(f"{atom}updated"),
                             "desc": n.findtext(f"{atom}summary")})
    items = []
    for r in rows:
        title = clean_text(r.get("title"))
        link = (r.get("link") or "").strip()
        if len(title) < 8 or not re.match(r"^https?://", link):
            continue
        desc = clean_text(r.get("desc"))
        if desc.lower().startswith(title.lower()[:40]) or desc.lower() == title.lower():
            desc = ""
        dt = parse_date(r.get("date"))
        items.append({"t": title, "l": link, "d": dt.isoformat() if dt else "", "x": shorten(desc)})
    return items


def load_previous():
    data = read_json("data/news.json", {})
    items = data.get("items")
    if isinstance(items, list):
        return data
    return {"updated": "", "items": []}   # old format from the earlier version: start fresh


def collect(from_dir):
    prev = load_previous()
    by_feed = {}
    for it in prev["items"]:
        by_feed.setdefault(it.get("f"), []).append(it)
    status = {}
    now_iso = datetime.now(IST).isoformat()
    for feed in FEEDS:
        fid = feed["id"]
        try:
            raw = (Path(from_dir) / f"{fid}.xml").read_bytes() if from_dir else http_get(feed["url"])
            fresh = parse_feed(raw)
            if not fresh:
                raise ValueError("no items found in feed")
            merged, seen = [], set()
            for it in fresh:
                it.update({"f": fid, "c": feed["cat"], "g": feed["lang"], "s": feed["src"]})
                if not it["d"]:
                    it["d"] = now_iso
            for it in fresh + by_feed.get(fid, []):
                if it["l"] in seen:
                    continue
                seen.add(it["l"])
                merged.append(it)
            merged.sort(key=lambda x: x.get("d", ""), reverse=True)
            by_feed[fid] = merged[:KEEP_PER_FEED]
            status[fid] = {"ok": True, "items": len(fresh)}
            print(f"ok    {fid}: {len(fresh)} items")
        except Exception as exc:   # one broken feed must never break the site
            status[fid] = {"ok": False, "error": str(exc)[:120]}
            print(f"FAIL  {fid}: {exc}", file=sys.stderr)
    items = [it for feed in FEEDS for it in by_feed.get(feed["id"], [])]
    return items, status, prev


# ----------------------------------------------------------------- jobs ----
JOB_FIELDS = [("org", "Organization", "संस्था"), ("posts", "Total posts", "कुल पद"),
              ("qualification", "Eligibility", "योग्यता"), ("age", "Age limit", "आयु सीमा"),
              ("salary", "Salary", "वेतन"), ("fee", "Application fee", "आवेदन शुल्क"),
              ("selection", "Selection process", "चयन प्रक्रिया")]


def jtext(job, key):
    en = str(job.get(key, "") or "").strip()
    hi = str(job.get(key + "_hi", "") or "").strip()
    return en, hi


def jbi(job, key):
    en, hi = jtext(job, key)
    return bi(en or hi, hi if en else None)


def to_date(s):
    try:
        return datetime.strptime(str(s).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def load_jobs():
    data = read_json("jobs.json", {})
    rows = data.get("jobs", []) if isinstance(data, dict) else data
    jobs = []
    for j in rows if isinstance(rows, list) else []:
        if not isinstance(j, dict) or j.get("draft"):
            continue
        title = str(j.get("title", "")).strip()
        link = str(j.get("apply_link", "")).strip()
        if not title or not re.match(r"^https?://", link):
            print(f"WARNING: skipped job without title or valid apply_link: {title!r}", file=sys.stderr)
            continue
        j = dict(j)
        j["_slug"] = "job-" + (slugify(j.get("slug") or title) + "-" +
                               hashlib.sha1(title.encode("utf-8")).hexdigest()[:4])
        j["_file"] = j["_slug"] + ".html"
        j["_last"] = to_date(j.get("last_date"))
        jobs.append(j)
    return jobs


def days_left(job, today):
    return None if not job["_last"] else (job["_last"] - today).days


def days_badge(job, today):
    n = days_left(job, today)
    if n is None:
        return ""
    if n < 0:
        return f'<span class="chip closed">{bi("Closed", "बंद")}</span>'
    if n == 0:
        return f'<span class="chip hot">{bi("Last day today", "आज अंतिम तिथि")}</span>'
    cls = "hot" if n <= 5 else "ok"
    return f'<span class="chip {cls}">{bi(f"{n} days left", f"{n} दिन बाकी")}</span>'


def job_card(j, today):
    last = j["_last"].strftime("%d %b %Y") if j["_last"] else "—"
    posts_en, posts_hi = jtext(j, "posts")
    posts = f'<span>{bi("Posts", "पद")}: <b>{esc(posts_en)}</b></span>' if posts_en else ""
    return (f'<article class="job"><h3><a href="{j["_file"]}">{jbi(j, "title")}</a></h3>'
            f'<p class="muted">{jbi(j, "org")}</p>'
            f'<p class="jmeta">{posts}<span>{bi("Last date", "अंतिम तिथि")}: <b>{last}</b></span>{days_badge(j, today)}</p>'
            f'<a class="btn small" href="{j["_file"]}">{bi("Details and apply link", "विवरण और आवेदन लिंक")}</a></article>')


def host_of(url):
    return urllib.parse.urlparse(url).netloc.replace("www.", "")


def job_page(j, today, site):
    title_en = jtext(j, "title")[0] or jtext(j, "title")[1]
    url = site["base_url"] + j["_file"]
    rows = ""
    for key, en, hi in JOB_FIELDS:
        v_en, v_hi = jtext(j, key)
        if v_en or v_hi:
            rows += f'<tr><th>{bi(en, hi)}</th><td>{jbi(j, key)}</td></tr>'
    for key, en, hi in (("start_date", "Start date", "आवेदन शुरू"), ("last_date", "Last date", "अंतिम तिथि")):
        d = to_date(j.get(key))
        if d:
            extra = f" {days_badge(j, today)}" if key == "last_date" else ""
            rows += f'<tr><th>{bi(en, hi)}</th><td><b>{d.strftime("%d %b %Y")}</b>{extra}</td></tr>'
    steps = ""
    how, how_hi = j.get("how_to_apply") or [], j.get("how_to_apply_hi") or []
    if isinstance(how, list) and how:
        lis = "".join(f"<li>{bi(str(s), str(how_hi[i]) if i < len(how_hi) else None)}</li>" for i, s in enumerate(how))
        steps = f'<section class="card"><h2>{bi("How to apply", "आवेदन कैसे करें")}</h2><ol>{lis}</ol></section>'
    links = ""
    for l in j.get("important_links") or []:
        if isinstance(l, dict) and re.match(r"^https?://", str(l.get("url", ""))):
            links += f'<li><a href="{esc(l["url"])}" target="_blank" rel="noopener noreferrer">{esc(str(l.get("label", "Link")))}</a></li>'
    if links:
        links = f'<section class="card"><h2>{bi("Important links", "ज़रूरी लिंक")}</h2><ul class="links-list">{links}</ul></section>'
    notice = ""
    if re.match(r"^https?://", str(j.get("notification_link", ""))):
        notice = (f'<a class="btn secondary" href="{esc(j["notification_link"])}" target="_blank" '
                  f'rel="noopener noreferrer">{bi("Official notification", "आधिकारिक अधिसूचना")}</a>')
    notes = ""
    n_en, n_hi = jtext(j, "notes")
    if n_en or n_hi:
        notes = f'<div class="note">{jbi(j, "notes")}</div>'
    share = "https://wa.me/?text=" + urllib.parse.quote(f"{title_en} - {url}")
    body = f"""    <p><a href="jobs.html">← {bi("All jobs", "सभी नौकरियाँ")}</a></p>
    <h1 class="page-title">{jbi(j, "title")}</h1>
    <section class="card"><table class="facts">{rows}</table></section>
    <section class="card cta">
      <a class="btn big" href="{esc(j["apply_link"])}" target="_blank" rel="noopener noreferrer">{bi("Apply on the official website", "आधिकारिक वेबसाइट पर आवेदन करें")} ↗</a>
      <p class="muted">{bi("Opens", "खुलेगा")}: {esc(host_of(j["apply_link"]))}</p>
      <p>{notice} <a class="btn secondary" href="{share}" target="_blank" rel="noopener noreferrer">{bi("Share on WhatsApp", "WhatsApp पर शेयर करें")}</a></p>
    </section>
    {notes}
    {steps}
    {links}
    <div class="note">{bi("We do not take any application fee. Apply only on the official website shown above and verify every detail in the official notification.", "हम आवेदन के लिए कोई शुल्क नहीं लेते। सिर्फ ऊपर दिखाई गई आधिकारिक वेबसाइट पर आवेदन करें और हर जानकारी आधिकारिक अधिसूचना से जाँच लें।")}</div>"""
    return shell(j["_file"], f"{title_en}: last date, eligibility, apply link",
                 f"{title_en} - eligibility, last date and official apply link.", "jobs.html", body, site)


# ----------------------------------------------------------- page shell ----
def lang_toggle():
    return ('<div class="lang" role="group" aria-label="Language">'
            '<button class="langbtn" data-l="en" type="button">EN</button>'
            '<button class="langbtn" data-l="hi" type="button">हिं</button></div>')


def shell(file, title, desc, active, body, site, extra_script=""):
    full = f'{title} | {site["site_name"]}' if file != "index.html" else site["site_name"]
    url = site["base_url"] + ("" if file == "index.html" else file)
    nav = "".join(f'<a href="{h}"{" class=active aria-current=page" if h == active else ""}>{bi(en, hi)}</a>'
                  for h, en, hi in NAV)
    links = [("about.html", "About", "हमारे बारे में"), ("contact.html", "Contact", "संपर्क"),
             ("privacy.html", "Privacy Policy", "प्राइवेसी पॉलिसी"), ("search.html", "Search", "खोजें")]
    foot = " · ".join(f'<a href="{h}">{bi(en, hi)}</a>' for h, en, hi in links)
    return f"""<!DOCTYPE html>
<html lang="en" data-lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{esc(full)}</title>
  <meta name="description" content="{esc(desc)}">
  <meta name="theme-color" content="#0f172a">
  <link rel="canonical" href="{esc(url)}">
  <meta property="og:type" content="website">
  <meta property="og:title" content="{esc(full)}">
  <meta property="og:description" content="{esc(desc)}">
  <meta property="og:url" content="{esc(url)}">
  <meta property="og:image" content="{esc(site["base_url"])}logo.png">
  <link rel="icon" href="logo.png" type="image/png">
  <link rel="stylesheet" href="style.css">
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="index.html"><img src="logo.png" alt="" width="30" height="30"><span>{esc(site["site_name"])}</span></a>
      <a class="searchlink" href="search.html" aria-label="Search">🔍</a>
      {lang_toggle()}
    </div>
    <nav class="topbar-nav" aria-label="Main">{nav}</nav>
  </header>

  <main>
{body}
  </main>

  <footer class="site-footer">
    <p>{foot}</p>
    <p>&copy; <span id="year">2026</span> {esc(site["site_name"])} · {esc(site["owner"])}</p>
    <p>{bi("Headlines come from public news feeds and link to the original article. This is not an official government website. Always verify details on the official website before you apply or pay any fee.", "खबरें सार्वजनिक न्यूज़ फ़ीड से ली जाती हैं और हर खबर मूल लेख से जुड़ी है। यह सरकारी वेबसाइट नहीं है। आवेदन करने या कोई शुल्क देने से पहले आधिकारिक वेबसाइट पर जानकारी ज़रूर जाँचें।")}</p>
  </footer>
  <script src="app.js"></script>
{extra_script}
</body>
</html>
"""


def li(i, tag=False, desc=False):
    t = ""
    if tag:
        en, hi = CATS[i["c"]][2], CATS[i["c"]][3]
        t = f'<span class="tag">{bi(en, hi)}</span>'
    d = f'<span class="desc">{esc(i["x"])}</span>' if desc and i.get("x") else ""
    when = f'<time datetime="{esc(i["d"])}">{esc(fmt_date(i["d"]))}</time>' if i.get("d") else ""
    meta = " · ".join(x for x in (esc(i["s"]), when) if x)
    return (f'<li data-l="{i.get("g", "en")}" data-c="{i["c"]}">{t}<a href="{esc(i["l"])}" target="_blank" rel="noopener noreferrer">'
            f'{esc(i["t"])}</a>{d}<span class="meta">{meta}</span></li>')


def news_list(items, n, tag=False, desc=False):
    """Top n English and top n Hindi items; the language button picks which are visible."""
    chosen = []
    for lang in ("en", "hi"):
        chosen += [i for i in items if i.get("g", "en") == lang][:n]
    if not chosen:
        return f'<ul class="news-list"><li class="empty">{bi("Headlines will appear here after the next automatic update.", "अगले ऑटोमैटिक अपडेट के बाद खबरें यहाँ दिखेंगी।")}</li></ul>'
    return '<ul class="news-list">' + "".join(li(i, tag, desc) for i in chosen) + "</ul>"


def updated_line(stamp):
    return f'<p class="muted">{bi("Last updated", "आखिरी अपडेट")}: {esc(stamp)}</p>' if stamp else ""


def dedupe(items):
    seen, out = set(), []
    for i in items:
        k = i["t"].lower()
        if k not in seen:
            seen.add(k)
            out.append(i)
    return out


# ---------------------------------------------------------------- pages ----
FAQ = [
    (("What is Latest Education Hub?", "लेटेस्ट एजुकेशन हब क्या है?"),
     ("A simple site that brings government jobs, results, education, India, business and world news together, with our own job posts and quizzes.",
      "एक आसान साइट जहाँ सरकारी नौकरी, रिज़ल्ट, शिक्षा, भारत, बिज़नेस और दुनिया की खबरें, हमारी अपनी जॉब पोस्ट और क्विज़ एक जगह मिलते हैं।")),
    (("Where do the headlines come from?", "खबरें कहाँ से आती हैं?"),
     ("From public feeds of PIB, RBI, The Hindu, Hindustan Times, Economic Times, Indian Express, Mint, BBC and Al Jazeera. Each headline links to the original article.",
      "PIB, RBI, द हिंदू, हिंदुस्तान टाइम्स, इकोनॉमिक टाइम्स, इंडियन एक्सप्रेस, मिंट, BBC और अल जज़ीरा के सार्वजनिक फ़ीड से। हर खबर मूल लेख से जुड़ी है।")),
    (("How do I apply for a job?", "नौकरी के लिए आवेदन कैसे करें?"),
     ("Open the job post, read the eligibility and dates, and tap the Apply button. It takes you to the official website where you fill the form.",
      "जॉब पोस्ट खोलें, योग्यता और तारीखें पढ़ें और Apply बटन दबाएँ। आप आधिकारिक वेबसाइट पर पहुँचेंगे, जहाँ फ़ॉर्म भरना होता है।")),
    (("How often is the site updated?", "साइट कितनी बार अपडेट होती है?"),
     ("News refreshes automatically every 3 hours. Job posts are added by us as soon as we verify them.",
      "खबरें हर 3 घंटे में अपने आप अपडेट होती हैं। जॉब पोस्ट हम जाँचने के बाद जोड़ते हैं।")),
    (("Is this an official website?", "क्या यह सरकारी वेबसाइट है?"),
     ("No. We are not connected to any government body. Always verify on the official website and never pay anyone for a job.",
      "नहीं। हमारा किसी सरकारी संस्था से संबंध नहीं है। हमेशा आधिकारिक वेबसाइट पर जाँचें और नौकरी के लिए किसी को पैसे न दें।")),
]


def build_pages(items, jobs, stamp, site, today):
    by_cat = {c: dedupe([i for i in items if i["c"] == c]) for c in CATS}
    for c in by_cat:
        by_cat[c].sort(key=lambda x: x.get("d", ""), reverse=True)
    results = dedupe(sorted([i for i in items if i["c"] in ("education", "jobs", "exams")
                             and RESULT_RE.search(i["t"])], key=lambda x: x.get("d", ""), reverse=True))
    by_cat["results"] = results

    open_jobs = sorted([j for j in jobs if j["_last"] is None or j["_last"] >= today],
                       key=lambda j: (j["_last"] is None, j["_last"] or date.max))
    closed_jobs = sorted([j for j in jobs if j["_last"] and j["_last"] < today],
                         key=lambda j: j["_last"], reverse=True)[:12]
    pages = []
    ca_items = []

    # ---- home
    alerts = ""
    if site["alert_form_url"] or site["whatsapp_url"] or site["telegram_url"]:
        b = ""
        if site["alert_form_url"]:
            b += f'<a class="btn" href="{esc(site["alert_form_url"])}" target="_blank" rel="noopener noreferrer">{bi("Get job alerts", "जॉब अलर्ट पाएँ")}</a> '
        if site["whatsapp_url"]:
            b += f'<a class="btn secondary" href="{esc(site["whatsapp_url"])}" target="_blank" rel="noopener noreferrer">WhatsApp</a> '
        if site["telegram_url"]:
            b += f'<a class="btn secondary" href="{esc(site["telegram_url"])}" target="_blank" rel="noopener noreferrer">Telegram</a>'
        alerts = (f'<section class="card"><h2>🔔 {bi("Never miss a job", "कोई नौकरी न छूटे")}</h2>'
                  f'<p class="muted">{bi("Get new job alerts directly.", "नई नौकरियों की सूचना सीधे पाएँ।")}</p><p>{b}</p></section>')
    if open_jobs:
        jobs_block = ('<div class="job-grid">' + "".join(job_card(j, today) for j in open_jobs[:6]) + "</div>")
    else:
        jobs_block = news_list(by_cat["jobs"], 5)
    ca_items = []
    for c in CA_CATS:
        for lang in ("en", "hi"):
            ca_items += [i for i in by_cat[c] if i.get("g", "en") == lang][:15]
    ca_items = dedupe(sorted(ca_items, key=lambda x: x.get("d", ""), reverse=True))
    ticker_src = []
    for lang in ("en", "hi"):
        ticker_src += [i for i in ca_items if i.get("g", "en") == lang][:8]
    ticker = ""
    if ticker_src:
        ticker = ('<div class="ticker" aria-label="Latest headlines"><span class="tk-label">' + bi("LIVE", "ताज़ा") + '</span>'
                  '<div class="tk-wrap"><ul class="tk">' +
                  "".join(f'<li data-l="{i.get("g", "en")}"><a href="{esc(i["l"])}" target="_blank" rel="noopener noreferrer">{esc(i["t"])}</a></li>' for i in ticker_src) +
                  '</ul></div></div>')
    tiles = ""
    for f_, icon, en, hi, d_en, d_hi, cls in [
            ("jobs.html", "💼", "Government Jobs", "सरकारी नौकरी", "Open posts, last dates, apply links", "खुली भर्तियाँ, अंतिम तारीख, आवेदन लिंक", "t-jobs"),
            ("results.html", "📊", "Results", "रिज़ल्ट", "Results, admit cards, answer keys", "रिज़ल्ट, एडमिट कार्ड, आंसर की", "t-res"),
            ("current-affairs.html", "🗞️", "Latest News", "ताज़ा खबरें", "India, business, world, govt", "भारत, बिज़नेस, दुनिया, सरकार", "t-ca"),
            ("education.html", "📘", "Education Updates", "शिक्षा अपडेट", "Boards, admissions, policy", "बोर्ड, एडमिशन, नीति", "t-edu"),
            ("quizzes.html", "🎮", "Quizzes", "क्विज़", "Practice and learn", "अभ्यास करें और सीखें", "t-quiz")]:
        tiles += (f'<a class="tile {cls}" href="{f_}"><span class="ti">{icon}</span><b>{bi(en, hi)}</b>'
                  f'<small>{bi(d_en, d_hi)}</small></a>')
    cards = ""
    f_, icon, en, hi = "current-affairs.html", "🗞️", "Latest News", "ताज़ा खबरें"
    cards += (f'<section class="card"><div class="card-h"><h2>{icon} {bi(en, hi)}</h2>'
              f'<a class="more" href="{f_}">{bi("View all", "सभी देखें")} →</a></div>'
              f'{news_list(ca_items, 8, tag=True)}</section>\n')
    for c in HOME_ORDER:
        f_, icon, en, hi, _, _ = CATS[c]
        cards += (f'<section class="card"><div class="card-h"><h2>{icon} {bi(en, hi)}</h2>'
                  f'<a class="more" href="{f_}">{bi("View all", "सभी देखें")} →</a></div>'
                  f'{news_list(by_cat[c], 5)}</section>\n')
    faq = "".join(f"<details><summary>{bi(*q)}</summary><p>{bi(*a)}</p></details>" for q, a in FAQ)
    home = f"""    <section class="hero">
      <img src="logo.png" alt="{esc(site["site_name"])} logo" width="84" height="84">
      <h1>{esc(site["site_name"])}</h1>
      <p>{bi("Jobs, results, exams and news from India and the world, all in one place", "भारत और दुनिया की नौकरी, रिज़ल्ट, परीक्षा और खबरें, सब एक जगह")}</p>
      <form class="searchbar" action="search.html" method="get" role="search">
        <input type="search" name="q" placeholder="Search jobs, results, news… / खोजें" aria-label="Search">
        <button class="btn" type="submit">{bi("Search", "खोजें")}</button>
      </form>
      <div class="badges"><span class="badge live">🔄 {bi("Auto-updated every 3 hours", "हर 3 घंटे में अपडेट")}</span>
      <span class="badge">🇮🇳 {bi("Hindi + English", "हिंदी + English")}</span></div>
      {updated_line(stamp)}
    </section>
    {ticker}
    <nav class="tiles" aria-label="Sections">{tiles}</nav>

    <section class="card">
      <div class="card-h"><h2>💼 {bi("Latest Government Jobs", "ताज़ा सरकारी नौकरियाँ")}</h2>
      <a class="more" href="jobs.html">{bi("View all", "सभी देखें")} →</a></div>
      {jobs_block}
    </section>
    {alerts}
    <div class="cols">
{cards}    </div>

    <section class="card">
      <h2>🎮 {bi("Practice Quizzes", "प्रैक्टिस क्विज़")}</h2>
      <p class="muted">{bi("5 questions, correct answer and explanation after each one.", "5 सवाल, हर सवाल के बाद सही जवाब और व्याख्या।")}</p>
      <p><a class="btn" href="quizzes.html">{bi("Play now", "अभी खेलें")}</a></p>
    </section>

    <section class="card" id="faq">
      <h2>❓ {bi("How to use this site?", "साइट का उपयोग कैसे करें?")}</h2>
      {faq}
    </section>"""
    pages.append(("index.html", shell("index.html", site["site_name"],
                  "Government jobs, results, current affairs, education updates and quizzes in Hindi and English. Updated every 3 hours.",
                  "index.html", home, site)))

    # ---- category pages
    for c, (f_, icon, en, hi, d_en, d_hi) in CATS.items():
        if c in CA_CATS:
            continue
        body = f'    <h1 class="page-title">{icon} {bi(en, hi)}</h1>\n    <p class="muted">{bi(d_en, d_hi)}</p>\n    {updated_line(stamp)}\n'
        if c == "jobs":
            body += f'    <section class="card"><h2>{bi("Open job posts", "खुली भर्तियाँ")}</h2>'
            if open_jobs:
                body += '<div class="job-grid">' + "".join(job_card(j, today) for j in open_jobs) + "</div>"
            else:
                body += f'<p class="muted">{bi("New job posts are added here soon. Meanwhile see the latest job news below.", "नई जॉब पोस्ट जल्द यहाँ जुड़ेंगी। तब तक नीचे ताज़ा नौकरी की खबरें देखें।")}</p>'
            body += "</section>\n"
            if closed_jobs:
                body += (f'    <section class="card"><details><summary>{bi("Recently closed", "हाल में बंद हुई")}</summary>'
                         '<div class="job-grid">' + "".join(job_card(j, today) for j in closed_jobs) + "</div></details></section>\n")
            body += f'    <section class="card"><h2>{bi("Job news", "नौकरी की खबरें")}</h2>{news_list(by_cat["jobs"], 25, desc=True)}</section>\n'
            body += (f'    <section class="card"><h2>{bi("Official portals", "आधिकारिक पोर्टल")}</h2><ul class="links-list">' +
                     "".join(f'<li><a href="{u}" target="_blank" rel="noopener noreferrer">{n}</a></li>' for n, u in OFFICIAL_LINKS) +
                     "</ul></section>\n")
        else:
            body += f'    <section class="card">{news_list(by_cat[c], 30, tag=(c == "results"), desc=True)}</section>\n'
        body += f'    <div class="note">{bi("Headlines link to the original article. Verify dates and rules on the official website.", "खबरें मूल लेख से जुड़ी हैं। तारीख और नियम आधिकारिक वेबसाइट पर जाँचें।")}</div>'
        pages.append((f_, shell(f_, en, d_en, f_, body, site)))

    # ---- combined Latest News page with filter chips
    ca_list = news_list(ca_items, 300, tag=True, desc=True).replace('<ul class="news-list">', '<ul class="news-list" data-cf="all">', 1)
    chips = [("all", "All", "सभी")] + [(c, CATS[c][2], CATS[c][3]) for c in CA_CATS]
    chip_html = "".join(f'<button type="button" class="chip-f{" on" if c == "all" else ""}" data-f="{c}">{bi(en, hi)}</button>' for c, en, hi in chips)
    body = (f'    <h1 class="page-title">🗞️ {bi("Latest News", "ताज़ा खबरें")}</h1>\n'
            f'    <p class="muted">{bi("India, business, world, government notices and exam prep in one feed.", "भारत, बिज़नेस, दुनिया, सरकारी सूचनाएँ और परीक्षा तैयारी, एक ही फ़ीड में।")}</p>\n'
            f'    {updated_line(stamp)}\n'
            f'    <div class="chips" role="group" aria-label="Filter">{chip_html}</div>\n'
            f'    <section class="card">{ca_list}</section>\n'
            f'    <div class="note">{bi("Headlines link to the original article. Verify dates and rules on the official website.", "खबरें मूल लेख से जुड़ी हैं। तारीख और नियम आधिकारिक वेबसाइट पर जाँचें।")}</div>')
    pages.append(("current-affairs.html", shell("current-affairs.html", "Latest News",
                  "India, business, world and government news plus exam prep in one place.", "current-affairs.html", body, site)))
    for old_file, c in OLD_PAGES.items():
        tgt = f"current-affairs.html#{c}"
        pages.append((old_file, '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="robots" content="noindex">'
                      f'<meta http-equiv="refresh" content="0; url={tgt}"><link rel="canonical" href="{esc(site["base_url"])}current-affairs.html">'
                      f'<title>Redirecting</title></head><body><a href="{tgt}">Latest News</a></body></html>\n'))

    # ---- job detail pages
    for j in jobs:
        pages.append((j["_file"], job_page(j, today, site)))
    return pages, by_cat, open_jobs


QUIZZES = [
    {"id": "gk", "title": "🧠 General Awareness", "questions": [
        {"q": "Which is the largest state of India by area?", "o": ["Madhya Pradesh", "Rajasthan", "Maharashtra", "Uttar Pradesh"], "a": 1, "e": "Rajasthan is the largest Indian state by area."},
        {"q": "Who was the first Prime Minister of India?", "o": ["Sardar Vallabhbhai Patel", "Lal Bahadur Shastri", "Jawaharlal Nehru", "Dr. Rajendra Prasad"], "a": 2, "e": "Jawaharlal Nehru became the first Prime Minister in 1947."},
        {"q": "Which body conducts the Civil Services Examination (CSE)?", "o": ["SSC", "UPSC", "NTA", "IBPS"], "a": 1, "e": "The Union Public Service Commission (UPSC) conducts the CSE."},
        {"q": "Where is the headquarters of the Reserve Bank of India?", "o": ["New Delhi", "Kolkata", "Chennai", "Mumbai"], "a": 3, "e": "The RBI headquarters is in Mumbai."},
        {"q": "In which year was the National Education Policy (NEP) approved by the Union Cabinet?", "o": ["2014", "2017", "2020", "2023"], "a": 2, "e": "The Union Cabinet approved NEP in July 2020."}]},
    {"id": "polity", "title": "📚 Constitution of India", "questions": [
        {"q": "Who is known as the Father of the Indian Constitution?", "o": ["Mahatma Gandhi", "Dr. B. R. Ambedkar", "Jawaharlal Nehru", "Sardar Patel"], "a": 1, "e": "Dr. B. R. Ambedkar chaired the Drafting Committee."},
        {"q": "The Constitution of India came into force on:", "o": ["15 August 1947", "26 November 1949", "26 January 1950", "2 October 1950"], "a": 2, "e": "It came into force on 26 January 1950, celebrated as Republic Day."},
        {"q": "How many Fundamental Rights does the Constitution currently provide?", "o": ["5", "6", "7", "8"], "a": 1, "e": "There are six. The Right to Property was removed from this list by the 44th Amendment."},
        {"q": "Article 21 deals with:", "o": ["Equality before law", "Freedom of speech", "Protection of life and personal liberty", "Right to education"], "a": 2, "e": "Article 21 protects life and personal liberty."},
        {"q": "Who was the permanent Chairman of the Constituent Assembly?", "o": ["Dr. Rajendra Prasad", "Dr. B. R. Ambedkar", "C. Rajagopalachari", "K. M. Munshi"], "a": 0, "e": "Dr. Rajendra Prasad presided over the Constituent Assembly."}]},
    {"id": "physics", "title": "🔬 Class 10 Physics", "questions": [
        {"q": "What is the SI unit of electric current?", "o": ["Volt", "Ohm", "Ampere", "Watt"], "a": 2, "e": "Electric current is measured in amperes (A)."},
        {"q": "According to Ohm's law, at constant temperature the current through a conductor is directly proportional to:", "o": ["Resistance", "Potential difference", "Length", "Power"], "a": 1, "e": "V = IR, so current is proportional to the potential difference."},
        {"q": "Which mirror is used as a rear-view mirror in vehicles?", "o": ["Plane mirror", "Concave mirror", "Convex mirror", "Cylindrical mirror"], "a": 2, "e": "A convex mirror gives a wider field of view and an erect image."},
        {"q": "What is the focal length of a lens whose power is +2 D?", "o": ["2 cm", "20 cm", "50 cm", "200 cm"], "a": 2, "e": "Focal length = 1 / power = 1/2 m = 50 cm."},
        {"q": "The image formed by a plane mirror is:", "o": ["Real and inverted", "Virtual and erect", "Real and erect", "Virtual and inverted"], "a": 1, "e": "A plane mirror forms a virtual, erect image of the same size."}]},
]

QUIZ_JS = """
(function(){
  var Q = __QUIZZES__;
  var box = document.getElementById('quiz-box');
  function esc(s){ var d=document.createElement('div'); d.textContent=s; return d.innerHTML; }
  function showList(){
    var h = '<div class="quiz-pick">';
    Q.forEach(function(z){ h += '<button class="btn" data-id="'+z.id+'">'+esc(z.title)+' <small>(5)</small></button>'; });
    box.innerHTML = h + '</div>';
    box.querySelectorAll('button[data-id]').forEach(function(b){ b.onclick = function(){ start(b.getAttribute('data-id')); }; });
  }
  function start(id){
    var quiz = Q.filter(function(z){ return z.id === id; })[0], i = 0, score = 0;
    function render(){
      var q = quiz.questions[i];
      var h = '<p class="progress">'+esc(quiz.title)+' · '+(i+1)+' / '+quiz.questions.length+'</p><h2>'+esc(q.q)+'</h2>';
      q.o.forEach(function(t, k){ h += '<button class="opt" data-k="'+k+'">'+esc(t)+'</button>'; });
      box.innerHTML = h + '<div id="fb"></div>';
      box.querySelectorAll('.opt').forEach(function(b){ b.onclick = function(){ answer(parseInt(b.getAttribute('data-k'), 10)); }; });
    }
    function answer(k){
      var q = quiz.questions[i];
      box.querySelectorAll('.opt').forEach(function(b, idx){ b.disabled = true; if (idx === q.a) b.classList.add('right'); else if (idx === k) b.classList.add('wrong'); });
      if (k === q.a) score++;
      var last = (i === quiz.questions.length - 1);
      document.getElementById('fb').innerHTML = '<p class="explain">'+(k === q.a ? '✅ ' : '❌ ')+esc(q.e)+'</p><p style="margin-top:10px"><button class="btn" id="next">'+(last ? 'Result' : 'Next')+' →</button></p>';
      document.getElementById('next').onclick = function(){ if (last) finish(); else { i++; render(); } };
    }
    function finish(){
      var n = quiz.questions.length;
      box.innerHTML = '<h2>Score: '+score+' / '+n+'</h2><p style="margin-top:12px"><button class="btn" id="again">Try again</button> <button class="btn secondary" id="all">All quizzes</button></p>';
      document.getElementById('again').onclick = function(){ start(id); };
      document.getElementById('all').onclick = showList;
    }
    render();
  }
  showList();
})();
"""

SEARCH_JS = """
(function(){
  var CATS = __CATS__;
  var p = new URLSearchParams(location.search), q = (p.get('q') || '').trim();
  var input = document.getElementById('sq'), out = document.getElementById('sresults'), info = document.getElementById('sinfo');
  input.value = q;
  function esc(s){ var d=document.createElement('div'); d.textContent=s==null?'':String(s); return d.innerHTML; }
  function attr(s){ return esc(s).replace(/"/g,'&quot;'); }
  if (!q){ info.innerHTML = '<span class="en">Type something to search.</span><span class="hi">खोजने के लिए कुछ लिखें।</span>'; return; }
  fetch('data/search.json').then(function(r){ return r.json(); }).then(function(d){
    var words = q.toLowerCase().split(/\\s+/).filter(Boolean);
    var hits = d.items.filter(function(i){
      var hay = (i.t + ' ' + (i.x || '')).toLowerCase();
      return words.every(function(w){ return hay.indexOf(w) !== -1; });
    }).slice(0, 100);
    if (!hits.length){ info.innerHTML = '<span class="en">No results found.</span><span class="hi">कोई नतीजा नहीं मिला।</span>'; return; }
    info.innerHTML = hits.length + ' <span class="en">results</span><span class="hi">नतीजे</span>';
    out.innerHTML = hits.map(function(i){
      var c = CATS[i.c] || ['', i.c], ext = /^https?:/.test(i.l);
      return '<li data-l="'+attr(i.g || 'en')+'"><span class="tag"><span class="en">'+esc(c[0])+'</span><span class="hi">'+esc(c[1])+'</span></span>' +
        '<a href="'+attr(i.l)+'"'+(ext?' target="_blank" rel="noopener noreferrer"':'')+'>'+esc(i.t)+'</a>' +
        '<span class="meta">'+esc(i.s || '')+(i.d ? ' · <time datetime="'+attr(i.d)+'"></time>' : '')+'</span></li>';
    }).join('');
    if (window.LEH) window.LEH.refresh();
  }).catch(function(){ info.textContent = 'Search is not available right now.'; });
})();
"""


def static_pages(site):
    pages = []
    q = bi("Search", "खोजें")
    pages.append(("quizzes.html", shell("quizzes.html", "Practice Quizzes",
                  "Practice quizzes on general awareness, the Indian Constitution and Class 10 physics.", "quizzes.html",
                  f'    <h1 class="page-title">🎮 {bi("Practice Quizzes", "प्रैक्टिस क्विज़")}</h1>\n'
                  f'    <p class="muted">{bi("Pick a topic and answer 5 questions. You see the correct answer after each one.", "विषय चुनें और 5 सवालों के जवाब दें। हर सवाल के बाद सही जवाब दिखेगा।")}</p>\n'
                  '    <section class="card" id="quiz-box" aria-live="polite"><noscript>Please turn on JavaScript to play.</noscript></section>',
                  site, "<script>" + QUIZ_JS.replace("__QUIZZES__", json.dumps(QUIZZES, ensure_ascii=False)) + "</script>")))
    cats_js = {c: [CATS[c][2], CATS[c][3]] for c in CATS}
    cats_js["jobpost"] = ["Job post", "जॉब पोस्ट"]
    pages.append(("search.html", shell("search.html", "Search", "Search jobs, results and news.", "",
                  f'    <h1 class="page-title">🔍 {q}</h1>\n'
                  f'    <form class="searchbar" action="search.html" method="get" role="search"><input id="sq" type="search" name="q" aria-label="Search" placeholder="Search jobs, results, news… / खोजें"><button class="btn" type="submit">{q}</button></form>\n'
                  '    <p class="muted" id="sinfo"></p>\n    <section class="card"><ul class="news-list" id="sresults"></ul></section>',
                  site, "<script>" + SEARCH_JS.replace("__CATS__", json.dumps(cats_js, ensure_ascii=False)) + "</script>")))
    pages.append(("about.html", shell("about.html", "About Us",
                  "About Latest Education Hub: jobs, results, education and news for India.", "",
                  f"""    <div class="prose">
      <h1 class="page-title">📘 {bi("About Us", "हमारे बारे में")}</h1>
      <p>{bi("Latest Education Hub brings government jobs, results, education, India, business and world news together in Hindi and English.", "लेटेस्ट एजुकेशन हब सरकारी नौकरी, रिज़ल्ट, शिक्षा, भारत, बिज़नेस और दुनिया की खबरें हिंदी और English में एक जगह लाता है।")}</p>
      <h2>{bi("How it works", "यह कैसे काम करता है")}</h2>
      <p>{bi("News headlines are collected automatically every 3 hours from public feeds and always link to the original article. Job posts are written by us from the official notification and always link to the official apply page.", "खबरें हर 3 घंटे में सार्वजनिक फ़ीड से अपने आप जुड़ती हैं और हमेशा मूल लेख से जुड़ी होती हैं। जॉब पोस्ट हम आधिकारिक अधिसूचना से लिखते हैं और हमेशा आधिकारिक आवेदन पेज से जोड़ते हैं।")}</p>
      <h2>{bi("Disclaimer", "अस्वीकरण")}</h2>
      <p>{bi("This is not an official government website. Verify every date, vacancy and result on the official website before you apply. We never take money for jobs.", "यह सरकारी वेबसाइट नहीं है। आवेदन से पहले हर तारीख, पद और रिज़ल्ट आधिकारिक वेबसाइट पर जाँचें। हम नौकरी के लिए कभी पैसे नहीं लेते।")}</p>
      <p>{bi("Built and maintained by", "बनाने और चलाने वाले")} {esc(site["owner"])}.</p>
    </div>""", site)))
    pages.append(("contact.html", shell("contact.html", "Contact",
                  "Contact Latest Education Hub for questions, corrections and feedback.", "",
                  f"""    <div class="prose">
      <h1 class="page-title">📩 {bi("Contact Us", "संपर्क करें")}</h1>
      <p>{bi("Questions, corrections or feedback are welcome.", "सवाल, सुधार या सुझाव का स्वागत है।")}</p>
      <h2>📧 Email</h2>
      <p><a href="mailto:{esc(site["email"])}">{esc(site["email"])}</a></p>
    </div>""", site)))
    pages.append(("privacy.html", shell("privacy.html", "Privacy Policy",
                  "Privacy policy of Latest Education Hub.", "",
                  f"""    <div class="prose">
      <h1 class="page-title">🔒 {bi("Privacy Policy", "प्राइवेसी पॉलिसी")}</h1>
      <p>{bi("We respect your privacy. This site does not ask you to create an account and does not collect personal information directly.", "हम आपकी निजता का सम्मान करते हैं। यह साइट अकाउंट नहीं माँगती और सीधे कोई निजी जानकारी इकट्ठा नहीं करती।")}</p>
      <h2>{bi("Cookies and ads", "कुकीज़ और विज्ञापन")}</h2>
      <p>{bi("We may use third-party services such as Google AdSense or analytics, which use cookies to show relevant ads and measure visits. Your language choice is saved only in your own browser.", "हम Google AdSense या एनालिटिक्स जैसी तीसरे पक्ष की सेवाएँ इस्तेमाल कर सकते हैं, जो प्रासंगिक विज्ञापन दिखाने और विज़िट गिनने के लिए कुकीज़ इस्तेमाल करती हैं। आपकी भाषा की पसंद सिर्फ आपके ब्राउज़र में सहेजी जाती है।")}</p>
      <h2>{bi("Job alerts", "जॉब अलर्ट")}</h2>
      <p>{bi("If you join our job alerts through a form, the details you enter are used only to send you job updates.", "अगर आप फ़ॉर्म से जॉब अलर्ट लेते हैं, तो दी गई जानकारी सिर्फ आपको नौकरी की सूचना भेजने के लिए इस्तेमाल होती है।")}</p>
      <h2>{bi("External links", "बाहरी लिंक")}</h2>
      <p>{bi("We link to news sites and official websites. We are not responsible for their content or privacy practices.", "हम समाचार साइटों और आधिकारिक वेबसाइटों से जुड़ते हैं। उनकी सामग्री या निजता नीति के लिए हम ज़िम्मेदार नहीं हैं।")}</p>
      <p>{bi("Contact", "संपर्क")}: <a href="contact.html">{bi("Contact page", "संपर्क पेज")}</a></p>
    </div>""", site)))
    nf = shell("404.html", "Page not found", "Page not found.", "",
               f'    <h1 class="page-title">404</h1><p>{bi("This page was not found.", "यह पेज नहीं मिला।")} <a href="index.html">{bi("Go to home", "होम पर जाएँ")}</a></p>', site)
    pages.append(("404.html", nf))
    return pages


CSS = """:root{--blue:#1861c6;--blue-dark:#0f4aa3;--ink:#0b1720;--muted:#5b6472;--bg:#f3f4f6;--card:#fff;--line:rgba(148,163,184,.3);--green:#16a34a;--red:#dc2626;--radius:14px}
*{box-sizing:border-box;margin:0;padding:0}
html{-webkit-text-size-adjust:100%}
[hidden]{display:none!important}
html[data-lang="hi"] .en{display:none}
html:not([data-lang="hi"]) .hi{display:none}
body{font-family:"Segoe UI",Roboto,"Noto Sans Devanagari",Arial,sans-serif;background:var(--bg);color:var(--ink);line-height:1.55}
a{color:var(--blue)}
.topbar{position:sticky;top:0;z-index:20;background:#0f172a;color:#e5e7eb;box-shadow:0 2px 12px rgba(15,23,42,.5)}
.topbar-inner{max-width:1000px;margin:0 auto;padding:8px 12px;display:flex;align-items:center;gap:10px}
.brand{display:flex;align-items:center;gap:8px;font-weight:700;font-size:15px;color:#fff;text-decoration:none;white-space:nowrap;margin-right:auto}
.brand img{width:30px;height:30px;border-radius:50%;object-fit:cover;background:#fff}
.searchlink{text-decoration:none;font-size:18px;padding:2px 6px}
.lang{display:flex;border:1px solid rgba(148,163,184,.6);border-radius:999px;overflow:hidden}
.lang button{background:transparent;color:#e5e7eb;border:0;padding:5px 11px;font-size:13px;cursor:pointer;font-family:inherit}
.lang button[aria-pressed="true"]{background:#1d4ed8;color:#fff}
.topbar-nav{max-width:1000px;margin:0 auto;display:flex;gap:6px;overflow-x:auto;white-space:nowrap;scrollbar-width:none;padding:0 12px 8px}
.topbar-nav::-webkit-scrollbar{display:none}
.topbar-nav a{font-size:13px;color:#e5e7eb;text-decoration:none;padding:5px 11px;border-radius:999px;border:1px solid transparent}
.topbar-nav a:hover{border-color:rgba(148,163,184,.7)}
.topbar-nav a.active{background:#1d4ed8;color:#fff}
main{max-width:1000px;margin:0 auto;padding:16px}
.hero{background:linear-gradient(135deg,#fff,#e5f0ff);border-radius:20px;padding:20px 16px;box-shadow:0 10px 30px rgba(15,23,42,.08);border:1px solid var(--line);margin-bottom:16px;text-align:center}
.hero img{width:84px;height:84px;border-radius:50%;object-fit:cover;border:2px solid rgba(24,97,198,.12);margin-bottom:8px;background:#fff}
.hero h1{font-size:28px;color:var(--blue);font-weight:800}
.hero p{margin-top:4px;color:var(--muted);font-size:14px}
.badges{margin-top:10px;display:flex;flex-wrap:wrap;justify-content:center;gap:8px;font-size:12px}
.badge{padding:5px 10px;border-radius:999px;background:#e0edff;color:#1d4ed8}
.badge.live{background:var(--green);color:#fff}
.searchbar{display:flex;gap:8px;max-width:520px;margin:12px auto 0}
.searchbar input{flex:1;min-width:0;padding:11px 14px;border-radius:10px;border:1px solid #cbd5e1;font-size:15px;font-family:inherit}
.page-title{font-size:24px;margin:6px 0 4px}
.muted{color:var(--muted);font-size:.9rem}
.card{background:var(--card);border-radius:var(--radius);padding:16px;box-shadow:0 4px 14px rgba(15,23,42,.06);border:1px solid var(--line);margin:14px 0}
.card h2{font-size:18px}
.card-h{display:flex;align-items:baseline;justify-content:space-between;gap:8px;margin-bottom:4px}
.more{font-size:13px;text-decoration:none;white-space:nowrap}
.cols{display:grid;grid-template-columns:repeat(auto-fit,minmax(310px,1fr));gap:0 14px}
.news-list{list-style:none;margin-top:6px}
.news-list li{padding:10px 0;border-bottom:1px dashed #e5e7eb}
.news-list li:last-child{border-bottom:none}
.news-list a{color:var(--ink);font-weight:600;text-decoration:none}
.news-list a:hover{color:var(--blue);text-decoration:underline}
.news-list .meta{display:block;font-size:12px;color:var(--muted);margin-top:2px}
.news-list .desc{display:block;font-size:13.5px;color:#475569;margin-top:2px}
.news-list .empty{color:var(--muted);font-size:.92rem}
.tag{display:inline-block;font-size:11px;padding:2px 8px;border-radius:999px;background:#eff6ff;color:#1d4ed8;margin-right:6px;font-weight:600;vertical-align:1px}
.job-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:12px;margin-top:10px}
.job{border:1px solid var(--line);border-radius:12px;padding:14px;background:#fbfdff}
.job h3{font-size:16px;line-height:1.35}
.job h3 a{text-decoration:none;color:var(--ink)}
.jmeta{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;font-size:13px;margin:8px 0}
.chip{display:inline-block;font-size:12px;padding:2px 9px;border-radius:999px;font-weight:600}
.chip.ok{background:#dcfce7;color:#166534}.chip.hot{background:#fee2e2;color:#991b1b}.chip.closed{background:#e5e7eb;color:#475569}
.btn{display:inline-block;background:linear-gradient(180deg,var(--blue),var(--blue-dark));color:#fff;border:none;padding:10px 16px;border-radius:10px;font-size:15px;cursor:pointer;text-decoration:none;font-family:inherit}
.btn.secondary{background:#fff;color:var(--blue);border:1px solid var(--blue)}
.btn.small{padding:7px 12px;font-size:13.5px}
.btn.big{display:block;text-align:center;background:linear-gradient(180deg,#22c55e,var(--green));font-size:17px;padding:14px}
.cta p{margin-top:10px}
.facts{width:100%;border-collapse:collapse}
.facts th,.facts td{text-align:left;padding:9px 8px;border-bottom:1px solid #eef0f3;vertical-align:top;font-size:15px}
.facts th{width:36%;color:var(--muted);font-weight:600}
details{border-bottom:1px solid #eef0f3;padding:10px 0}
details:last-child{border-bottom:none}
details>summary{cursor:pointer;font-weight:600}
details p{margin-top:6px;color:var(--muted);font-size:.95rem}
.links-list{list-style:none;margin-top:6px}.links-list li{padding:6px 0}
ol{padding-left:22px;margin-top:6px}ol li{padding:3px 0}
.note{background:#fff8e1;border-left:4px solid #ff9800;border-radius:8px;padding:10px 12px;font-size:.92rem;margin:12px 0}
.prose p,.prose ul{margin:10px 0}.prose h2{margin-top:18px;font-size:18px}
.quiz-pick{display:grid;gap:10px;margin-top:10px}
.opt{display:block;width:100%;text-align:left;margin:8px 0;padding:12px;border-radius:10px;border:1px solid #cbd5e1;background:#fff;font-size:15px;cursor:pointer;font-family:inherit;color:var(--ink)}
.opt:hover:not(:disabled){border-color:var(--blue)}
.opt.right{background:#dcfce7;border-color:var(--green)}.opt.wrong{background:#fee2e2;border-color:var(--red)}
.progress{font-size:13px;color:var(--muted)}.explain{margin-top:8px;font-size:.92rem;color:#334155}
.site-footer{max-width:1000px;margin:20px auto 0;padding:16px;text-align:center;font-size:12px;color:#6b7280}
.site-footer a{color:#4b5563}
.site-footer p{margin:4px 0}
.topbar::after{content:"";display:block;height:3px;background:linear-gradient(90deg,#ff9933 0 33.3%,#fff 33.3% 66.6%,#138808 66.6%)}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin:14px 0}
.tile{display:flex;flex-direction:column;gap:3px;padding:14px;border-radius:16px;color:#fff;text-decoration:none;box-shadow:0 6px 16px rgba(15,23,42,.15);transition:transform .15s}
.tile:hover{transform:translateY(-3px)}
.tile .ti{font-size:26px}.tile b{font-size:16px}.tile small{font-size:12px;opacity:.9;line-height:1.35}
.t-jobs{background:linear-gradient(135deg,#1d4ed8,#3b82f6)}.t-res{background:linear-gradient(135deg,#7c3aed,#a78bfa)}
.t-ca{background:linear-gradient(135deg,#ea580c,#fb923c)}.t-edu{background:linear-gradient(135deg,#059669,#34d399)}
.t-quiz{background:linear-gradient(135deg,#db2777,#f472b6)}
.ticker{display:flex;align-items:center;background:#0f172a;color:#fff;border-radius:12px;overflow:hidden;margin:12px 0}
.tk-label{background:#dc2626;font-weight:800;font-size:12px;letter-spacing:.5px;padding:10px 12px;white-space:nowrap}
.tk-wrap{overflow:hidden;flex:1}
.tk{list-style:none;display:inline-flex;gap:40px;white-space:nowrap;padding-left:100%;animation:tk 90s linear infinite}
.tk:hover{animation-play-state:paused}
.tk li a{color:#e2e8f0;text-decoration:none;font-size:14px}
@keyframes tk{to{transform:translateX(-100%)}}
@media (prefers-reduced-motion:reduce){.tk{animation:none;padding-left:0;overflow-x:auto}}
.chips{display:flex;gap:8px;overflow-x:auto;scrollbar-width:none;margin:12px 0 0;padding-bottom:4px}
.chips::-webkit-scrollbar{display:none}
.chip-f{border:1px solid #cbd5e1;background:#fff;color:var(--ink);border-radius:999px;padding:6px 14px;font-size:13.5px;cursor:pointer;white-space:nowrap;font-family:inherit}
.chip-f.on{background:var(--blue);border-color:var(--blue);color:#fff}
@media (max-width:560px){.t-quiz{grid-column:1/-1}.hero h1{font-size:23px}main{padding:12px}.brand span{display:none}.cols{grid-template-columns:1fr}.facts th{width:42%}}
"""

APP_JS = """(function(){
  var KEY = 'leh_lang';
  function stored(){ try { return localStorage.getItem(KEY); } catch (e) { return null; } }
  function save(l){ try { localStorage.setItem(KEY, l); } catch (e) {} }
  function initial(){
    var s = stored();
    if (s === 'hi' || s === 'en') return s;
    return (navigator.language || '').toLowerCase().indexOf('hi') === 0 ? 'hi' : 'en';
  }
  function ago(iso, l){
    var t = Date.parse(iso); if (isNaN(t)) return null;
    var m = Math.floor((Date.now() - t) / 60000);
    if (m < 0 || m > 60 * 24 * 3) return null;
    if (m < 2) return l === 'hi' ? 'अभी' : 'just now';
    if (m < 60) return l === 'hi' ? m + ' मिनट पहले' : m + ' min ago';
    var h = Math.floor(m / 60);
    if (h < 24) return l === 'hi' ? h + ' घंटे पहले' : h + ' hr ago';
    var d = Math.floor(h / 24);
    return l === 'hi' ? d + ' दिन पहले' : d + ' day' + (d > 1 ? 's' : '') + ' ago';
  }
  var cur = 'en';
  function refresh(){
    document.querySelectorAll('ul.news-list, ul.tk').forEach(function(ul){
      var f = ul.getAttribute('data-cf') || 'all';
      var items = ul.querySelectorAll('li[data-l]'), has = false;
      items.forEach(function(li){ if ((f === 'all' || li.getAttribute('data-c') === f) && li.getAttribute('data-l') === cur) has = true; });
      items.forEach(function(li){
        var inF = f === 'all' || li.getAttribute('data-c') === f;
        li.hidden = !inF || (has && li.getAttribute('data-l') !== cur);
      });
    });
    document.querySelectorAll('time[datetime]').forEach(function(el){
      if (!el.getAttribute('data-orig')) el.setAttribute('data-orig', el.textContent);
      var a = ago(el.getAttribute('datetime'), cur);
      el.textContent = a || el.getAttribute('data-orig') || '';
    });
  }
  function apply(l){
    cur = l;
    document.documentElement.setAttribute('data-lang', l);
    document.documentElement.lang = l === 'hi' ? 'hi' : 'en';
    document.querySelectorAll('.langbtn').forEach(function(b){ b.setAttribute('aria-pressed', b.getAttribute('data-l') === l ? 'true' : 'false'); });
    refresh();
  }
  document.querySelectorAll('.langbtn').forEach(function(b){
    b.addEventListener('click', function(){ var l = b.getAttribute('data-l'); save(l); apply(l); });
  });
  function setChip(f){
    var ul = document.querySelector('ul[data-cf]'); if (!ul) return;
    ul.setAttribute('data-cf', f);
    document.querySelectorAll('.chip-f').forEach(function(b){ b.classList.toggle('on', b.getAttribute('data-f') === f); });
    refresh();
  }
  document.querySelectorAll('.chip-f').forEach(function(b){
    b.addEventListener('click', function(){ var f = b.getAttribute('data-f'); setChip(f); try { history.replaceState(null, '', f === 'all' ? location.pathname : '#' + f); } catch (e) {} });
  });
  var y = document.getElementById('year'); if (y) y.textContent = new Date().getFullYear();
  window.LEH = { refresh: refresh };
  apply(initial());
  var h = (location.hash || '').slice(1); if (h && document.querySelector('.chip-f[data-f="' + h + '"]')) setChip(h);
})();
"""


# ----------------------------------------------------------------- main ----
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-dir", help="read <feed id>.xml files from this folder instead of the internet")
    args = ap.parse_args()

    site = dict(DEFAULT_SITE)
    site.update({k: v for k, v in read_json("site.json", {}).items() if isinstance(v, str)})
    if not site["base_url"].endswith("/"):
        site["base_url"] += "/"
    today = datetime.now(IST).date()

    items, status, prev = collect(args.from_dir)
    if not items:
        print("No headlines available at all; leaving the site as it is.", file=sys.stderr)
        return 1

    key = lambda L: sorted((i["l"], i["f"]) for i in L)
    changed = key(items) != key(prev.get("items", [])) or not prev.get("updated")
    stamp = datetime.now(IST).strftime("%d %b %Y, %I:%M %p IST") if changed else prev["updated"]
    items.sort(key=lambda x: x.get("d", ""), reverse=True)

    jobs = load_jobs()
    pages, by_cat, open_jobs = build_pages(items, jobs, stamp, site, today)
    pages += static_pages(site)

    keep = set()
    for name, text in pages:
        write_text(name, text)
        keep.add(name)
    for old in ROOT.glob("job-*.html"):
        if old.name not in keep:
            old.unlink()

    write_text("style.css", CSS)
    write_text("app.js", APP_JS)
    write_text("data/news.json", json.dumps({"updated": stamp, "items": items}, ensure_ascii=False, separators=(",", ":")) + "\n")
    search_items = [{"t": i["t"], "l": i["l"], "d": i["d"], "s": i["s"], "c": i["c"], "g": i["g"], "x": i.get("x", "")} for i in items]
    for j in jobs:
        search_items.append({"t": jtext(j, "title")[0] or jtext(j, "title")[1], "l": j["_file"], "d": "", "s": "Latest Education Hub",
                             "c": "jobpost", "g": "en", "x": " ".join(filter(None, [jtext(j, "org")[0], jtext(j, "qualification")[0]]))})
    write_text("data/search.json", json.dumps({"items": search_items}, ensure_ascii=False, separators=(",", ":")) + "\n")
    write_text("data/feed-status.json", json.dumps(status, indent=1, sort_keys=True) + "\n")

    base = site["base_url"]
    urls = [base] + [base + n for n, _ in pages if n not in ("index.html", "404.html", "search.html") and n not in OLD_PAGES]
    rows = "\n".join(f"  <url><loc>{esc(u)}</loc><lastmod>{today.isoformat()}</lastmod></url>" for u in urls)
    write_text("sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + rows + "\n</urlset>\n")
    write_text("robots.txt", f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n")

    ok = sum(1 for s in status.values() if s["ok"])
    print(f"Done: {len(items)} headlines, {len(jobs)} job posts, {ok}/{len(status)} feeds working. Updated: {stamp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
