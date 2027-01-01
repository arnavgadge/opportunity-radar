NAME = "ashby"


def request(slug):
    return f"https://api.ashbyhq.com/posting-api/job-board/{slug}", None


def board_name(data):
    return None  # not in the response: owner spot-check


def rows(data):
    return [{"title": j["title"], "location": j.get("location", ""), "url": j["jobUrl"]}
            for j in data.get("jobs", []) if j.get("isListed", True)]

def fetch(slug, ctx=None):
    import common
    url, _ = request(slug)
    status, data, err = common.get_json(url)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    recs = []
    for j in data.get("jobs", []):
        if not j.get("isListed", True):
            continue
        locs = [j.get("location", "")] + [x.get("location", "") for x in j.get("secondaryLocations") or []]
        country = (((j.get("address") or {}).get("postalAddress")) or {}).get("addressCountry", "")
        recs.append({"source_id": j["id"], "title": j["title"], "locations": locs + ([country] if country else []),
                     "remote": bool(j.get("isRemote")), "url": j["jobUrl"], "posted": j.get("publishedAt") or "",
                     "description": j.get("descriptionHtml", "")})
    return {"records": recs, "raw_count": len(recs)}
