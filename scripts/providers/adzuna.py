"""Adzuna jobs API, country India. Needs a free key: env ADZUNA_APP_ID and ADZUNA_APP_KEY (GitHub Secrets). Without them the source shows
'not configured' and no request is made. The key is in the URL, so it is removed from every error text before it can be shown or logged.
STATUS: written from Adzuna's official docs page (developer.adzuna.com/docs/search), NOT yet checked against a live response because no key
was available. The first real run with a key must be checked by a person; an unexpected shape fails loudly instead of guessing."""
import os

NAME = "adzuna"
ENV = ["ADZUNA_APP_ID", "ADZUNA_APP_KEY"]
API = "https://api.adzuna.com/v1/api/jobs/in/search"
TERMS = ["software engineer", "software developer", "machine learning", "backend developer", "full stack developer", "python developer", "software intern"]
PER_PAGE = 50
MAX_PAGES = 3


def request(ref=None):
    return None, None


def to_record(x):
    loc = x.get("location") or {}
    area = [a for a in loc.get("area") or [] if a]
    locs = [", ".join(area)] if area else ([loc["display_name"]] if loc.get("display_name") else [])
    return {"source_id": str(x["id"]), "title": (x.get("title") or "").strip(), "company": (x.get("company") or {}).get("display_name", ""),
            "locations": locs, "remote": False, "url": x["redirect_url"], "posted": x.get("created", ""), "deadline": "",
            "description": x.get("description") or "", "requirements": "", "type": None}


def fetch(ref, ctx):
    import common
    from urllib.parse import quote_plus
    app_id, app_key = os.environ.get("ADZUNA_APP_ID", ""), os.environ.get("ADZUNA_APP_KEY", "")

    def scrub(s):
        for secret in (app_id, app_key):
            if secret:
                s = s.replace(secret, "***")
        return s
    recs, seen, raw = [], set(), 0
    for term in TERMS:
        for page in range(1, MAX_PAGES + 1):
            url = f"{API}/{page}?app_id={app_id}&app_key={app_key}&results_per_page={PER_PAGE}&what={quote_plus(term)}&content-type=application/json"
            try:
                status, data, err = common.get_json(url)
            except Exception as e:
                raise RuntimeError(scrub(str(e)))
            if data is None:
                raise RuntimeError(scrub(f"HTTP {status} {err}"))
            results = data.get("results")
            if not isinstance(results, list):
                raise RuntimeError("unexpected response shape (no 'results' list); parser was written from the docs and needs checking against a real response")
            for x in results:
                raw += 1
                if x.get("id") and x.get("title") and x.get("redirect_url") and str(x["id"]) not in seen:
                    seen.add(str(x["id"]))
                    recs.append(to_record(x))
            if len(results) < PER_PAGE:
                break
    return {"records": recs, "raw_count": len(recs)}
