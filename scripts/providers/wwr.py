"""We Work Remotely public RSS: https://weworkremotely.com/categories/remote-programming-jobs.rss
The site's RSS page says anyone may use the feed if links are attributed to We Work Remotely (Apply goes to its posting; source badge 'wwr').
robots.txt allows /. Titles in the feed look like 'Company: Job title'; <region> says where the role is open."""
import xml.etree.ElementTree as ET

NAME = "wwr"
FEEDS = ["https://weworkremotely.com/categories/remote-programming-jobs.rss"]


def request(ref=None):
    return FEEDS[0], None


def _items(text):
    return ET.fromstring(text).findall("./channel/item")


def rows(data):
    return [{"title": i.findtext("title"), "location": i.findtext("region") or "", "url": i.findtext("link")} for i in _items(data)]


def board_name(data):
    return "We Work Remotely"


def to_record(i):
    full = (i.findtext("title") or "").strip()
    company, title = full.split(": ", 1) if ": " in full else ("", full)
    region = (i.findtext("region") or "").strip()
    guid = i.findtext("guid") or i.findtext("link") or ""
    return {"source_id": guid.rstrip("/").rsplit("/", 1)[-1], "title": title, "company": company,
            "locations": [region] if region else [], "remote": True, "url": i.findtext("link") or guid,
            "posted": _rfc822(i.findtext("pubDate")), "deadline": i.findtext("expires") or "",
            "description": i.findtext("description") or "", "requirements": "", "type": None}


def _rfc822(s):
    if not s:
        return ""
    from email.utils import parsedate_to_datetime
    try:
        return parsedate_to_datetime(s).isoformat(timespec="seconds")
    except (TypeError, ValueError):
        return ""


def fetch(ref, ctx):
    import common
    recs, seen = [], set()
    for url in FEEDS:
        status, text = common.http(url)
        if status != 200:
            raise RuntimeError(f"HTTP {status} {' '.join(str(text).split())[:150]}")
        try:
            items = _items(text)
        except ET.ParseError as e:
            raise RuntimeError(f"invalid RSS: {e}")
        for i in items:
            r = to_record(i)
            if r["source_id"] and r["title"] and r["url"] and r["source_id"] not in seen:
                seen.add(r["source_id"])
                recs.append(r)
    return {"records": recs, "raw_count": len(recs)}
