NAME = "recruitee"


def request(slug):
    return f"https://{slug}.recruitee.com/api/offers/", None


def board_name(data):
    offers = data.get("offers") or []
    return offers[0].get("company_name") if offers else None


def rows(data):
    return [{"title": o["title"], "location": o.get("location", ""), "url": o["careers_url"]}
            for o in data.get("offers", [])]

def fetch(slug, ctx=None):
    import common
    url, _ = request(slug)
    status, data, err = common.get_json(url)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    recs = []
    for o in data.get("offers", []):
        if o.get("status", "published") != "published":
            continue
        locs = [l.get("name", "") for l in o.get("locations") or []] + [o.get("location", "")]
        sal = o.get("salary") or {}
        stipend = f"{sal.get('min')}-{sal.get('max')} {sal.get('currency','')} {sal.get('period','')}".strip() if sal.get("min") else ""
        recs.append({"source_id": str(o["id"]), "title": o["title"], "locations": locs,
                     "country_codes": [l.get("country_code") for l in o.get("locations") or [] if l.get("country_code")],
                     "remote": bool(o.get("remote")), "url": o["careers_url"], "posted": o.get("published_at") or "",
                     "deadline": o.get("close_at") or "", "description": o.get("description", ""),
                     "requirements": o.get("requirements", ""), "stipend": stipend})
    return {"records": recs, "raw_count": len(recs)}
