import re

NAME = "workday"


def request(ref):
    """ref = {"host": "nvidia.wd5.myworkdayjobs.com", "tenant": "nvidia", "site": "NVIDIAExternalCareerSite"}"""
    url = f"https://{ref['host']}/wday/cxs/{ref['tenant']}/{ref['site']}/jobs"
    return url, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}


def board_name(data):
    return None


def rows(data):
    # locationsText can be "2 Locations": Phase 1 must resolve it from the detail call.
    return [{"title": j["title"], "location": j.get("locationsText", ""), "url": j.get("externalPath", "")}
            for j in data.get("jobPostings", [])]


def total(data):
    return data.get("total", 0)


def site_from_robots(text):
    """Workday tenants publish their career-site names in robots.txt 'Allow:' / 'Sitemap:' lines."""
    sites = re.findall(r"^Sitemap:\s*https://[^/]+/([^/\s]+)/siteMap\.xml", text, re.M | re.I)
    return sites[0] if sites else None

def _india_facets(facets):
    """Find the facet ids for India (country level if the tenant has one, else India's cities)."""
    found = []  # (param, descriptor, id)

    def walk(node):
        param = node.get("facetParameter")
        for v in node.get("values", []):
            if "values" in v:
                walk(v)
            elif param and re.match(r"India\b", v.get("descriptor", "")):
                found.append((param, v["descriptor"], v["id"]))
    for f in facets or []:
        walk(f)
    exact = [x for x in found if x[1] == "India"]
    chosen = exact or found
    out = {}
    for param, _, i in chosen:
        out.setdefault(param, []).append(i)
    return out


_N_LOCATIONS = re.compile(r"^\d+\s+Locations?$", re.I)


def _detail(base, host, path, ctx):
    """One detail call, or None. Never raises: a refused detail call (429) only leaves the posting 'pending'.
    Shared per-run budget; stops for the whole run after 2 refusals in a row (Workday is telling us to slow down)."""
    import common
    key = host + path
    cache, b = ctx["cache"], ctx["budget"]
    if key in cache:
        return cache[key]
    with b["lock"]:
        if b["left"] <= 0 or b["refused"] >= 2:
            return None
        b["left"] -= 1
    st, d, e = common.get_json(base + path, retry_429=False)  # no retry loop: try again on the next run
    with b["lock"]:
        b["refused"] = 0 if d is not None else b["refused"] + 1
    if d is None:
        return None
    ji = d["jobPostingInfo"]
    cache[key] = {k: ji.get(k) for k in ("jobReqId", "title", "jobDescription", "location", "additionalLocations", "startDate", "externalUrl", "country")}
    return cache[key]


def fetch(ref, ctx):
    """ctx: {"title_ok": fn, "is_india_text": fn(str)->bool, "cache": dict, "budget": {"left","refused","lock"}, "need_verify": bool}.
    Only a refused LIST call raises (the source then fails and keeps its old listings, marked stale).
    Lists postings that have an India location (the tenant's own location facet). For postings whose title passes:
      - cached/fresh detail -> full record (description, all locations, start date, apply URL)
      - no detail yet and a single explicit India location -> record from the list data (no description)
      - no detail yet and 'N Locations' -> held back and counted in details_pending. Never guessed."""
    import common
    host = ref["host"]
    base = f"https://{host}/wday/cxs/{ref['tenant']}/{ref['site']}"
    lst = base + "/jobs"

    def post(body):
        st, d, e = common.get_json(lst, body, retry_429=False)
        if d is None:
            raise RuntimeError(f"list call refused: HTTP {st} {e}")
        return d
    first = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    facets = _india_facets(first.get("facets"))
    if not facets:
        return {"records": [], "raw_count": 0, "verify_texts": [], "note": "tenant has no India location facet", "cache_keys": []}
    postings, off, total = [], 0, None
    while True:
        d = post({"appliedFacets": facets, "limit": 20, "offset": off, "searchText": ""})
        if total is None:
            total = d.get("total", 0)
        page = d.get("jobPostings", [])
        postings += page
        off += 20
        if not page or off >= total or off >= 600:
            break
    recs, texts, pending = [], [], 0
    for p in postings:
        if not ctx["title_ok"](p["title"])[0]:
            continue
        sid = (p.get("bulletFields") or [""])[0] or p["externalPath"].rsplit("_", 1)[-1]
        ji = _detail(base, host, p["externalPath"], ctx)
        if ji:
            recs.append({"source_id": ji.get("jobReqId") or sid, "title": ji["title"],
                         "locations": [ji.get("location") or ""] + list(ji.get("additionalLocations") or []),
                         "url": ji["externalUrl"], "posted": ji.get("startDate") or "", "description": ji.get("jobDescription") or ""})
            if len(texts) < 5:
                texts.append(ji.get("jobDescription") or "")
        elif not _N_LOCATIONS.match(p.get("locationsText", "")) and ctx["is_india_text"](p.get("locationsText", "")):
            recs.append({"source_id": sid, "title": p["title"], "locations": [p["locationsText"]],
                         "url": f"https://{host}/{ref['site']}{p['externalPath']}", "posted": "", "description": ""})
        else:
            pending += 1
    if not texts and ctx.get("need_verify"):  # company verification needs some real posting text
        for p in postings[:3]:
            ji = _detail(base, host, p["externalPath"], ctx)
            if ji:
                texts.append(ji.get("jobDescription") or "")
    return {"records": recs, "raw_count": total or 0, "verify_texts": texts, "details_pending": pending,
            "cache_keys": [host + p["externalPath"] for p in postings]}
