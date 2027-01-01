NAME = "workable"


def request(slug):
    return f"https://apply.workable.com/api/v1/widget/accounts/{slug}", None


def board_name(data):
    return data.get("name")


def rows(data):
    out = []
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        out.append({"title": j["title"], "location": loc, "url": j["url"]})
    return out

def fetch(slug, ctx=None):
    import common
    url, _ = request(slug)
    status, data, err = common.get_json(url)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    recs = []
    for j in data.get("jobs", []):
        locs = [", ".join(x for x in (l.get("city"), l.get("region"), l.get("country")) if x) for l in j.get("locations") or []] or \
               [", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)]
        recs.append({"source_id": j["shortcode"], "title": j["title"], "locations": locs, "remote": bool(j.get("telecommuting")),
                     "url": j["url"], "posted": j.get("published_on") or "", "description": j.get("description", "")})
    return {"records": recs, "raw_count": len(recs)}
