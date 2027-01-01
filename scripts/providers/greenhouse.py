NAME = "greenhouse"
BOARD = "https://boards-api.greenhouse.io/v1/boards/{}"


def name_request(slug):
    return BOARD.format(slug), None  # {"name": "Stripe", ...} confirms ownership


def request(slug):
    return BOARD.format(slug) + "/jobs?content=true", None


def board_name(data):
    return data.get("name")


def rows(data):
    return [{"title": j["title"], "location": (j.get("location") or {}).get("name", ""), "url": j["absolute_url"]}
            for j in data.get("jobs", [])]

def fetch(slug, ctx=None):
    """Full fetch: one request for the whole board incl. descriptions. Returns {"records", "raw_count"}."""
    import common
    url, _ = request(slug)
    status, data, err = common.get_json(url)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    recs = [{"source_id": str(j["id"]), "title": j["title"], "locations": [(j.get("location") or {}).get("name", "")],
             "url": j["absolute_url"], "posted": j.get("first_published") or "", "deadline": j.get("application_deadline") or "",
             "description": j.get("content", "")} for j in data.get("jobs", [])]
    return {"records": recs, "raw_count": len(recs)}
