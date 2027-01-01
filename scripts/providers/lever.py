NAME = "lever"


def request(slug):
    return f"https://api.lever.co/v0/postings/{slug}?mode=json", None


def board_name(data):
    return None  # Lever never names the company: owner spot-check


def rows(data):
    return [{"title": j["text"], "location": (j.get("categories") or {}).get("location", ""), "url": j["hostedUrl"]}
            for j in data]

def fetch(slug, ctx=None):
    import common
    url, _ = request(slug)
    status, data, err = common.get_json(url)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    recs = []
    for j in data:
        cats = j.get("categories") or {}
        locs = list(cats.get("allLocations") or []) or [cats.get("location", "")]
        body = j.get("descriptionBody") or j.get("description") or ""
        sections = "".join(f"<h3>{l.get('text','')}</h3><ul>{l.get('content','')}</ul>" for l in j.get("lists") or [])
        sr = j.get("salaryRange") or {}
        stipend = f"{sr.get('min')}-{sr.get('max')} {sr.get('currency','')} {sr.get('interval','')}".strip() if sr.get("min") else ""
        recs.append({"source_id": j["id"], "title": j["text"], "locations": locs, "remote": j.get("workplaceType") == "remote",
                     "country_codes": [j["country"]] if j.get("country") else [], "url": j["hostedUrl"],
                     "posted": j.get("createdAt"), "description": body + sections + (j.get("additional") or ""), "stipend": stipend})
    return {"records": recs, "raw_count": len(recs)}
