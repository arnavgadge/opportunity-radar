import re

NAME = "workday"
MAX_NEW_DETAILS = 40  # uncached detail calls per tenant per run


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


def fetch(ref, ctx):
    """ctx: {"title_ok": fn(title)->(bool,reason), "cache": dict, "need_verify": bool}.
    Lists only jobs that have an India location (tenant's own location facet), then fetches the detail
    call for the ones whose title passes the filter (description, all locations, start date, apply URL)."""
    import common
    base = f"https://{ref['host']}/wday/cxs/{ref['tenant']}/{ref['site']}"
    lst = base + "/jobs"

    def post(body):
        st, d, e = common.get_json(lst, body)
        if d is None:
            raise RuntimeError(f"HTTP {st} {e}")
        return d
    first = post({"appliedFacets": {}, "limit": 1, "offset": 0, "searchText": ""})
    facets = _india_facets(first.get("facets"))
    if not facets:
        return {"records": [], "raw_count": 0, "verify_texts": [], "note": "tenant has no India location facet"}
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

    def detail(p):
        key = ref["host"] + p["externalPath"]
        cache = ctx["cache"]
        if key not in cache:
            st, d, e = common.get_json(base + p["externalPath"])
            if d is None:
                raise RuntimeError(f"detail HTTP {st} {e}")
            ji = d["jobPostingInfo"]
            cache[key] = {k: ji.get(k) for k in ("jobReqId", "title", "jobDescription", "location", "additionalLocations", "startDate", "externalUrl", "country")}
        return cache[key]
    recs, texts, failed, fresh_calls = [], [], [], 0
    for p in postings:
        if not ctx["title_ok"](p["title"])[0]:
            continue
        if ref["host"] + p["externalPath"] not in ctx["cache"]:
            if len(failed) >= 2:  # Workday is refusing detail calls (429): stop, do not keep hammering it
                failed.append("skipped after repeated refusals")
                continue
            if fresh_calls >= MAX_NEW_DETAILS:  # spread the first-time load over several daily runs
                failed.append("per-run detail budget reached")
                continue
            fresh_calls += 1
        try:
            ji = detail(p)
        except RuntimeError as e:  # one bad detail call must not lose the whole tenant; it is retried next run
            failed.append(str(e))
            continue
        locs = [ji.get("location") or ""] + list(ji.get("additionalLocations") or [])
        recs.append({"source_id": ji["jobReqId"], "title": ji["title"], "locations": locs,
                     "url": ji["externalUrl"], "posted": ji.get("startDate") or "", "description": ji.get("jobDescription") or ""})
        if len(texts) < 5:
            texts.append(ji.get("jobDescription") or "")
    if not texts and ctx.get("need_verify"):
        texts = [detail(p).get("jobDescription") or "" for p in postings[:3]]
    out = {"records": recs, "raw_count": total or 0, "verify_texts": texts}
    if failed:
        out["partial"] = f"{len(failed)} detail calls failed (last: {failed[-1]}); they are retried on the next run"
    return out
