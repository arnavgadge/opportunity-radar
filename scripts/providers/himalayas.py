"""Himalayas Remote Jobs API (free, no key): https://himalayas.app/jobs/api/search?country=India&q=...
robots.txt allows /jobs/api. API terms (himalayas.app/terms, 'Terms and Conditions for API Users') allow showing jobs on your own site if:
 (a) every Apply uses the supplied applicationLink (kept unchanged, including its utm_source=api), (b) Himalayas is credited
 (source badge 'himalayas' + the link goes to himalayas.app), (c) shown only on sites you operate, (d) cache and stay in limits,
 remove expired jobs (expiryDate becomes the deadline).
A job passes only if locationRestrictions is empty (worldwide) or names India; the normal India filter decides that."""
NAME = "himalayas"
API = "https://himalayas.app/jobs/api/search"
QUERIES = ["software engineer", "developer", "machine learning", "data scientist", "backend", "frontend", "full stack", "intern"]
MAX_PAGES = 3


def request(ref=None):
    return f"{API}?country=India&q=software+engineer", None


def rows(data):
    return [{"title": j["title"], "location": ", ".join(j.get("locationRestrictions") or []), "url": j["applicationLink"]} for j in data["jobs"]]


def board_name(data):
    return "Himalayas"


def to_record(j):
    restr = j.get("locationRestrictions") or []
    return {"source_id": j["guid"], "title": j["title"], "company": j.get("companyName", ""),
            "locations": restr if restr else ["Worldwide"], "remote": True, "url": j["applicationLink"], "keep_url": True,
            "posted": j.get("pubDate") or "", "deadline": j.get("expiryDate") or "", "description": j.get("description") or j.get("excerpt") or "",
            "requirements": "", "type": None}


def fetch(ref, ctx):
    import common
    from urllib.parse import quote_plus
    recs, seen, raw = [], set(), 0
    for q in QUERIES:
        for page in range(1, MAX_PAGES + 1):
            status, data, err = common.get_json(f"{API}?country=India&q={quote_plus(q)}&page={page}", retry_429=False)
            if data is None:
                if recs and status == 429:  # rate limited part-way: keep what we have and say so
                    return {"records": recs, "raw_count": raw or len(recs), "partial": f"rate limited (HTTP 429) after {len(recs)} jobs; remaining queries skipped"}
                raise RuntimeError(f"HTTP {status} {err}")
            jobs = data.get("jobs")
            if not isinstance(jobs, list):
                raise RuntimeError("unexpected response shape (no jobs list)")
            for j in jobs:
                raw += 1
                if j.get("guid") and j.get("title") and j.get("applicationLink") and j["guid"] not in seen:
                    seen.add(j["guid"])
                    recs.append(to_record(j))
            if len(jobs) < data.get("limit", 20):
                break
    return {"records": recs, "raw_count": len(recs)}
