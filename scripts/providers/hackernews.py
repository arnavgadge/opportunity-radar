"""Hacker News 'Ask HN: Who is hiring?' via the public Algolia HN Search API (https://hn.algolia.com/api/v1).
The latest thread is found from the user whoishiring; each top-level comment is one hiring post (type=post). Nothing is parsed out of the
comment: the title is its first line (people write 'Company | Location | Role | REMOTE'), the text is the full comment, and the link is the comment on news.ycombinator.com.
A post is kept only if its first line names India / an Indian city, or says REMOTE together with India / worldwide / anywhere."""
import re

NAME = "hackernews"
API = "https://hn.algolia.com/api/v1"
MAX_PAGES = 6


def request(ref=None):
    return f"{API}/search_by_date?tags=story,author_whoishiring&hitsPerPage=5", None


def rows(data):
    return [{"title": h["title"], "location": "", "url": f"https://news.ycombinator.com/item?id={h['objectID']}"} for h in data["hits"]]


def board_name(data):
    return "Hacker News"


def latest_thread(data):
    for h in data["hits"]:
        if re.match(r"Ask HN: Who is hiring\?", h.get("title", ""), re.I):
            return h
    return None


def to_record(c, html_to_text, INDIA):
    text = html_to_text(c.get("comment_text") or "")
    first = next((ln.strip() for ln in text.splitlines() if ln.strip()), "")
    remote = bool(re.search(r"\bremote\b", first, re.I))
    m = INDIA.search(first)  # what is shown as the location: the India place named on the first line, else just "Remote"
    return {"source_id": str(c["objectID"]), "title": first[:160], "company": "", "locations": [first] if first else [], "remote": remote,
            "location_display": m.group(0) if m else ("Remote" if remote else ""),
            "url": f"https://news.ycombinator.com/item?id={c['objectID']}", "posted": c.get("created_at", ""), "deadline": "",
            "description": text, "requirements": "", "type": "post"}


def fetch(ref, ctx):
    import common
    import rules
    status, data, err = common.get_json(f"{API}/search_by_date?tags=story,author_whoishiring&hitsPerPage=10")
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    thread = latest_thread(data)
    if not thread:
        raise RuntimeError("no 'Ask HN: Who is hiring?' thread found in the latest stories of whoishiring")
    tid = str(thread["objectID"])
    recs, raw = [], 0
    for page in range(MAX_PAGES):
        status, d, err = common.get_json(f"{API}/search_by_date?tags=comment,story_{tid}&hitsPerPage=1000&page={page}")
        if d is None:
            raise RuntimeError(f"HTTP {status} {err}")
        for c in d["hits"]:
            if str(c.get("parent_id")) != tid or not c.get("comment_text"):
                continue  # replies to posts, deleted comments
            raw += 1
            r = to_record(c, rules.html_to_text, rules.INDIA)
            if r["title"]:
                recs.append(r)
        if page + 1 >= d.get("nbPages", 1):
            break
    return {"records": recs, "raw_count": raw, "note": f"thread: {thread['title']}"}
