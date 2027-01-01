NAME = "amazon"
BASE = "https://www.amazon.jobs"


def request(ref=None):
    return BASE + "/en/search.json?base_query=software&loc_query=India&country=IND&result_limit=100&offset=0", None


def board_name(data):
    return "Amazon"


def rows(data):
    return [{"title": j["title"], "location": j.get("normalized_location") or j.get("location", ""), "url": BASE + j["job_path"]}
            for j in data.get("jobs", [])]


def total(data):
    return data.get("hits", 0)

QUERIES = ["software development engineer", "software engineer", "machine learning", "data engineer", "backend", "full stack", "intern"]
PAGE = 100
MAX_PAGES = 12


def fetch(ref=None, ctx=None):
    import json
    import common
    seen, recs, raw = set(), [], 0
    for q in QUERIES:
        for page in range(MAX_PAGES):
            url = f"{BASE}/en/search.json?base_query={q.replace(' ', '+')}&loc_query=India&country=IND&result_limit={PAGE}&offset={page * PAGE}"
            status, data, err = common.get_json(url)
            if data is None:
                raise RuntimeError(f"HTTP {status} {err}")
            jobs = data.get("jobs", [])
            for j in jobs:
                if j["id_icims"] in seen:
                    continue
                seen.add(j["id_icims"])
                raw += 1
                locs = [j.get("normalized_location") or j.get("location", "")]
                for s in j.get("locations") or []:
                    try:
                        locs.append(json.loads(s).get("normalizedLocation", ""))
                    except ValueError:
                        pass
                req = (j.get("basic_qualifications") or "")
                if j.get("preferred_qualifications"):
                    req += "<br/><br/>Preferred qualifications<br/>" + j["preferred_qualifications"]
                recs.append({"source_id": j["id_icims"], "title": j["title"], "locations": locs, "country_codes": [j.get("country_code", "")],
                             "url": BASE + j["job_path"], "posted": j.get("posted_date") or "", "description": j.get("description", ""),
                             "requirements": req, "is_intern": bool(j.get("is_intern"))})
            if len(jobs) < PAGE:
                break
    return {"records": recs, "raw_count": raw}
