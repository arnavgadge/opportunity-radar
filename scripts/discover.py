"""Finds which job platform each company in companies.txt uses.
Usage:  python scripts/discover.py [--limit N]      (resumable: results cached in .cache/discover.json)
Writes: sources.json, discover_report.txt
Providers probed: greenhouse, lever, ashby, workable, recruitee (slug guessing) and workday (tenant guess +
site name read from the tenant's robots.txt). SmartRecruiters is NOT probed: its robots.txt disallows crawlers.
Only Greenhouse/Workable/Recruitee name the company, so only those are 'confirmed'; the rest go on the spot-check list.
"""
import datetime
import json
import re
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from providers import ashby, greenhouse, lever, recruitee, workable, workday  # noqa: E402

CACHE = common.ROOT / ".cache" / "discover.json"
SLUG_PROVIDERS = [greenhouse, lever, ashby, workable, recruitee]
WD_CLUSTERS = [5, 1, 3, 12, 103, 501]
INDIA = common.india_regex()
cache_lock = threading.Lock()
cache = {}


def cached(key, fn):
    with cache_lock:
        if key in cache:
            return cache[key]
    val = fn()
    with cache_lock:
        cache[key] = val
        if len(cache) % 25 == 0:
            save_cache()
    return val


def save_cache():
    CACHE.parent.mkdir(exist_ok=True)
    common.write_atomic(CACHE, json.dumps(cache))


def summarize(mod, data):
    rows = mod.rows(data)
    total = mod.total(data) if hasattr(mod, "total") else len(rows)
    india = sum(1 for r in rows if INDIA and INDIA.search(r["location"])) if mod is not workday else None
    return {"count": total, "india": india, "sample": rows[0]["title"] if rows else ""}


def probe_slug(mod, company):
    """Try slug variants; return a dict describing the first board found (or None)."""
    rejected = []
    for slug in common.slug_variants(company):
        url, body = mod.request(slug)
        if mod is greenhouse:
            url = url.replace("?content=true", "")  # discovery needs names and counts only
            status, nd, _ = common.get_json(*greenhouse.name_request(slug))
            if nd is None:
                continue
            found = greenhouse.board_name(nd)
            if not common.names_match(company, found):
                rejected.append({"slug": slug, "board_name": found})
                continue
        status, data, err = common.get_json(url, body)
        if data is None:
            if status in (200, 0):  # 200-but-bad-JSON or network error: keep trying other slugs
                continue
            continue
        bname = found if mod is greenhouse else mod.board_name(data)
        if mod in (workable, recruitee):
            if bname is None or not common.names_match(company, bname):
                rejected.append({"slug": slug, "board_name": bname})
                continue
        info = summarize(mod, data)
        if info["count"] == 0 and mod is not greenhouse:
            continue  # empty board: Workable echoes any slug back as its name, others are indistinguishable from a miss
        info.update({"provider": mod.NAME, "ref": slug, "board_name": bname, "confirmed": bname is not None})
        return info
    return {"rejected": rejected} if rejected else None


def probe_workday(company):
    tenants = common.slug_variants(company)[:2]
    for tenant in dict.fromkeys(t.replace("-", "") for t in tenants):
        for n in WD_CLUSTERS:
            host = f"{tenant}.wd{n}.myworkdayjobs.com"
            status, text = common.http(f"https://{host}/robots.txt", timeout=8)
            if status != 200:
                continue
            site = workday.site_from_robots(text)
            if not site:
                continue
            ref = {"host": host, "tenant": tenant, "site": site}
            url, body = workday.request(ref)
            st, data, err = common.get_json(url, body)
            if data is None:
                continue
            info = summarize(workday, data)
            if info["count"] == 0:
                continue
            info.update({"provider": "workday", "ref": ref, "board_name": None, "confirmed": False})
            return info
    return None


def run_company_provider(mod, company):
    fn = (lambda: probe_workday(company)) if mod is workday else (lambda: probe_slug(mod, company))
    return cached(f"{mod.NAME}|{company}", fn)


def main():
    limit = int(sys.argv[sys.argv.index("--limit") + 1]) if "--limit" in sys.argv else None
    companies = [c.strip() for c in (common.ROOT / "companies.txt").read_text(encoding="utf-8").splitlines() if c.strip()]
    if limit:
        companies = companies[:limit]
    if CACHE.exists():
        cache.update(json.loads(CACHE.read_text(encoding="utf-8")))
    results = {c: [] for c in companies}
    rejected = {}
    done = [0]

    def worker(mod):
        # one thread per slug provider keeps us at <= 1 request/s per host; workday hits a different host each time
        for c in companies:
            r = run_company_provider(mod, c)
            with cache_lock:
                if r and "provider" in r:
                    results[c].append(r)
                elif r and r.get("rejected"):
                    rejected.setdefault(c, []).extend({"provider": mod.NAME, **x} for x in r["rejected"])
                done[0] += 1
                if done[0] % 100 == 0:
                    print(f"  ...{done[0]} probes done", flush=True)

    def wd_worker(c):
        r = run_company_provider(workday, c)
        with cache_lock:
            if r:
                results[c].append(r)

    with ThreadPoolExecutor(max_workers=len(SLUG_PROVIDERS) + 4) as ex:
        futs = [ex.submit(worker, m) for m in SLUG_PROVIDERS]
        if "--no-workday" not in sys.argv:  # Workday needs ~15 s per company (shared 2.5 s rate limit): run it separately
            futs += [ex.submit(wd_worker, c) for c in companies]
        else:
            wd_cached = [c for c in companies if f"workday|{c}" in cache]
            futs += [ex.submit(wd_worker, c) for c in wd_cached]
        for f in futs:
            f.result()
    save_cache()

    for s in common.load_json("custom.json", {}).get("sources", []):
        pass  # custom sources are merged by fetch.py (Phase 1); listed in the report below

    out = {"generated": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
           "companies": {c: v for c, v in results.items() if v}}
    common.save_json("sources.json", out)
    write_report(companies, results, rejected)


def write_report(companies, results, rejected):
    L = []
    found = {c: v for c, v in results.items() if v}
    L.append(f"DISCOVERY REPORT  ({datetime.date.today().isoformat()})  companies in companies.txt: {len(companies)}")
    L.append(f"Companies with at least one board found: {len(found)}   NOT FOUND: {len(companies) - len(found)}\n")
    L.append("== Found per provider (boards | total listings | listings whose location text matches India) ==")
    for mod in SLUG_PROVIDERS + [workday]:
        rs = [r for v in found.values() for r in v if r["provider"] == mod.NAME]
        conf = sum(1 for r in rs if r["confirmed"])
        ind = "n/a (Workday: 'N Locations' needs detail call)" if mod is workday else sum(r["india"] or 0 for r in rs)
        L.append(f"  {mod.NAME:<11} boards={len(rs):<4} confirmed-by-name={conf:<4} listings={sum(r['count'] for r in rs):<7} india-matching={ind}")
    wd_done = sum(1 for c in companies if f"workday|{c}" in cache)
    L.append(f"  workday: probed {wd_done}/{len(companies)} companies so far (slow: shared 2.5 s rate limit, ~15 s/company). Run 'python scripts/discover.py' again to resume.")
    L.append("  amazon      custom.json (own search API), not guessed")
    L.append("  smartrecruiters  NOT probed: api.smartrecruiters.com/robots.txt disallows all crawlers except LinkedInBot\n")
    L.append("== SPOT-CHECK list (board exists but the API does not name the company; confirm the company/board match) ==")
    for c, v in found.items():
        for r in v:
            if not r["confirmed"]:
                tenant = r["ref"] if isinstance(r["ref"], str) else r["ref"]["tenant"]
                low = "" if common.norm(tenant) == common.norm(c) else "  [LOW CONFIDENCE: slug is only part of the name]"
                ref = r["ref"] if isinstance(r["ref"], str) else f"{r['ref']['host']}/{r['ref']['site']}"
                L.append(f"  {c:<32} {r['provider']:<10} {ref:<45} {r['count']} listings, e.g. {r['sample']!r}{low}")
    L.append("\n== REJECTED guesses (a board exists at the slug but it names a different company) ==")
    for c, v in rejected.items():
        for x in v:
            L.append(f"  {c:<32} {x['provider']:<10} slug={x['slug']} board says {x['board_name']!r}")
    L.append("\n== NOT FOUND ==")
    L.append("  " + "; ".join(c for c in companies if not results[c]))
    common.write_atomic("discover_report.txt", "\n".join(L) + "\n")
    print("\n".join(L[:12]))


if __name__ == "__main__":
    try:
        with common.run_lock("discover"):
            main()
    except common.LockBusy as e:
        sys.exit(f"discover.py is already running: {e}")
