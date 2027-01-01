"""Runs every source, filters, applies the lifecycle rules and writes web/data/*.json.
Usage:  python scripts/fetch.py [--only provider|company substring]
Reads:   sources.json (written by discover.py, read-only here), custom.json, config.json, previous web/data/*.json
Writes:  web/data/listings.json, archive.json, status.json, debug/rejected_titles.txt, .cache/fetch/*
It never writes sources.json or .cache/discover.json, so it is safe to run while discover.py is running.
"""
import datetime
import json
import os
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
import dedupe  # noqa: E402
import lifecycle  # noqa: E402
import rules  # noqa: E402
from providers import (amazon, ashby, greenhouse, himalayas, hackernews, jooble, lever, mailbox_alerts, programs, recruitee,  # noqa: E402
                       remoteok, unstop, workable, workday, wwr)

PROVIDERS = {m.NAME: m for m in (greenhouse, lever, ashby, workable, recruitee, workday, amazon, unstop, programs,
                                 remoteok, wwr, himalayas, hackernews, jooble, mailbox_alerts)}
ATS_HOSTS = ("jobs.lever.co", "jobs.ashbyhq.com", "myworkdayjobs.com")
CFG = rules.CFG
ROOT = common.ROOT
FETCH_CACHE = ROOT / ".cache" / "fetch"
DESC_CAP = 9000
WORKDAY_DETAIL_BUDGET = 40  # new Workday detail calls per run, across all tenants
NOT_CONFIGURED = []  # keyed sources whose environment variables are missing: no request is made; shown as 'not configured'
DISABLED = []  # custom.json sources switched off on purpose; shown on the Sources tab
VERIFY_MIN_SHARE = 0.3  # share of postings that must mention the company name


# ---------------------------------------------------------------- sources
def load_sources():
    """Returns (sources, dropped). Unconfirmed low-confidence matches are dropped here (slug is only part of the name)."""
    raw = None
    for attempt in range(5):  # discover.py may be replacing the file right now
        try:
            raw = common.load_json("sources.json", {"companies": {}})
            break
        except ValueError:
            time.sleep(2)
    if raw is None:
        raise RuntimeError("sources.json is unreadable (invalid JSON after 5 tries)")
    sources, dropped = [], []
    for company, entries in raw.get("companies", {}).items():
        for e in entries:
            key = f"{e['provider']}|{company}"
            ref = e["ref"]
            tenant = ref["tenant"] if isinstance(ref, dict) else ref
            if not e.get("confirmed") and common.norm(tenant) != common.norm(company):
                dropped.append({"key": key, "company": company, "provider": e["provider"],
                                "reason": f"low confidence: slug '{tenant}' is only part of the company name"})
                continue
            sources.append({"key": key, "company": company, "provider": e["provider"], "ref": ref, "confirmed": bool(e.get("confirmed"))})
    seen = {s["key"] for s in sources}
    for c in common.load_json("custom.json", {}).get("sources", []):
        key = f"{c['provider']}|{c['company']}"
        if c.get("enabled", True) is False:
            DISABLED.append({"key": key, "company": c["company"], "provider": c["provider"], "reason": c.get("disabled_reason", "disabled in custom.json")})
            continue
        missing = [v for v in getattr(PROVIDERS.get(c["provider"]), "ENV", []) if not os.environ.get(v)]
        if missing:
            NOT_CONFIGURED.append({"key": key, "company": c["company"], "provider": c["provider"], "missing": missing})
            continue
        if key not in seen:
            sources.append({"key": key, "company": c["company"], "provider": c["provider"], "ref": c.get("ref"), "confirmed": True})
    return sources, dropped


def name_regex(company):
    base = re.sub(r"\([^)]*\)", " ", company)
    base = common._SUFFIX.sub(" ", base)
    words = re.findall(r"[A-Za-z0-9]+", base) or re.findall(r"[A-Za-z0-9]+", company)
    return re.compile(r"(?<![A-Za-z0-9])" + r"\W{0,3}".join(re.escape(w) for w in words) + r"(?![A-Za-z0-9])", re.I)


def verify(company, texts):
    """Company name must appear in the postings' own text (or apply URLs on the company's own domain)."""
    if not texts:
        return False, "no postings to check"
    rx = name_regex(company)
    hits = sum(1 for t in texts if rx.search(t))
    share = hits / len(texts)
    return share >= VERIFY_MIN_SHARE, f"name found in {hits}/{len(texts)} postings"


def raw_texts(raw_records):
    out = []
    for r in raw_records:
        t = rules.html_to_text(r.get("description", ""))
        host = re.sub(r"^https?://([^/]+).*", r"\1", r.get("url", ""))
        if not any(host.endswith(h) for h in ATS_HOSTS):
            t += " " + r.get("url", "")
        out.append(t)
    return out


# ---------------------------------------------------------------- normalisation
def normalise(raw, src, now, rejected):
    """raw record -> listing dict, or None (reason appended to `rejected` when the TITLE filter is what rejected it)."""
    locs = [x for x in raw.get("locations", []) if x]
    online_ok = src["provider"] == "unstop" and CFG.get("unstop", {}).get("online_counts_as_india") and raw.get("work_mode") in ("wfh", "online")
    if not (raw.get("curated") or rules.india_ok(locs, raw.get("remote", False), raw.get("country_codes", ())) or online_ok):
        return None
    ok, why = (True, "") if raw.get("skip_title_filter") else rules.title_ok(raw["title"])
    if not ok:
        rejected.append(f"{src['company']} | {raw['title']} | {'; '.join(locs)[:80]} | {why}")
        return None
    desc = rules.html_to_text(raw.get("description", ""))
    req = rules.html_to_text(raw.get("requirements", "")) or rules.extract_requirements(desc)
    kind = raw.get("type")  # aggregator sources say what each item is; ATS sources do not
    level = "" if kind == "program" else rules.level_of(raw["title"], raw.get("is_intern", False) or kind == "internship")
    india_loc = raw.get("location_display") or next((l for l in locs if rules.INDIA.search(l)), locs[0] if locs else ("Online" if online_ok else ""))
    listing = {
        "id": f"{src['provider']}|{src['company']}|{raw['source_id']}",
        "type": kind or ("internship" if level == "intern" else "job"),
        "title": raw["title"].strip(), "company": raw.get("company") or src["company"], "location": india_loc,
        "is_remote": bool(raw.get("remote")), "url": raw["url"].strip() if raw.get("keep_url") else rules.clean_url(raw["url"]),
        "source": src["company"].lower() if src["provider"] == "email" else src["provider"],
        "posted": rules.iso(raw.get("posted")), "deadline": rules.iso(raw.get("deadline")),
        "stipend": raw.get("stipend", ""), "duration": "", "level": level,
        "tags": rules.tags_of(raw["title"], desc) + (["online"] if raw.get("work_mode") in ("wfh", "online") else []), "requirements": req[:DESC_CAP], "description": desc[:DESC_CAP],
        "first_seen": "", "last_seen": "", "missing_runs": 0, "status": "open", "alt_sources": [],
    }
    if raw.get("program_status"):
        listing["program_status"] = raw["program_status"]  # open / upcoming / closed / unknown, from the official page
    if lifecycle.deadline_passed(listing, now.date()):
        return None
    return listing


# ---------------------------------------------------------------- one source
def run_source(src, prev_status, shared, verdicts, now):
    mod = PROVIDERS[src["provider"]]
    st = {"key": src["key"], "company": src["company"], "provider": src["provider"], "confirmed": src["confirmed"],
          "last_attempt": now.isoformat(timespec="seconds")}
    out = {"status": st, "ok": False, "listings": [], "rejected": [], "dropped": None}
    prev = prev_status.get(src["key"], {})
    try:
        ctx = dict(shared, need_verify=not src["confirmed"] and src["key"] not in verdicts)
        res = mod.fetch(src["ref"], ctx)
        if res.get("note") and not res["records"]:
            st["note"] = res["note"]  # nothing to show, so nothing to verify
        elif not src["confirmed"] and not verdicts.get(src["key"]):
            texts = res.get("verify_texts") if src["provider"] == "workday" else raw_texts(res["records"])
            if src["provider"] == "workday" and not texts:  # no posting text yet (detail calls pending): show nothing, retry next run
                st.update(status="pending", error="waiting for detail calls to verify the company; nothing shown yet",
                          details_pending=res.get("details_pending", 0))
                out["cache_keys"] = res.get("cache_keys", [])
                return out
            good, detail = verify(src["company"], texts or [])
            if not good:
                out["dropped"] = {"key": src["key"], "company": src["company"], "provider": src["provider"], "reason": f"not verified: {detail}"}
                st.update(status="dropped", error=out["dropped"]["reason"])
                return out
            verdicts[src["key"]] = detail
        seen = set()
        for raw in res["records"]:
            l = normalise(raw, src, now, out["rejected"])
            if l and l["id"] not in seen:
                seen.add(l["id"])
                out["listings"].append(l)
        out["ok"] = True
        if res.get("partial"):
            out["partial"] = True
        out["cache_keys"] = res.get("cache_keys", [])
        st.update(status="partial" if res.get("partial") else "ok", error=res.get("partial", ""), details_pending=res.get("details_pending", 0), last_success=st["last_attempt"], raw_count=res["raw_count"], kept=len(out["listings"]))
        if lifecycle.is_suspect(prev.get("raw_count"), res["raw_count"], CFG["expiry"]["suspect_drop_ratio"]):
            out["suspect"] = True
            st.update(status="suspect", raw_count=prev["raw_count"], error=f"listing count fell from {prev['raw_count']} to {res['raw_count']} (>70% drop); previous listings kept")
    except Exception as e:  # visible failure: real error text on the Sources tab
        st.update(status="failed", error=f"{type(e).__name__}: {e}"[:300])
    if not out["ok"] or out.get("suspect"):
        for k in ("last_success", "raw_count", "kept"):
            if k in prev and k not in st or (out.get("suspect") and k == "last_success"):
                st[k] = prev[k]
    return out


# ---------------------------------------------------------------- main
def main():
    now = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
    only = sys.argv[sys.argv.index("--only") + 1].lower() if "--only" in sys.argv else None
    FETCH_CACHE.mkdir(parents=True, exist_ok=True)
    detail_cache = json.loads((FETCH_CACHE / "workday_detail.json").read_text(encoding="utf-8")) if (FETCH_CACHE / "workday_detail.json").exists() else {}
    verdicts = json.loads((FETCH_CACHE / "verdicts.json").read_text(encoding="utf-8")) if (FETCH_CACHE / "verdicts.json").exists() else {}

    prev_doc = common.load_json("web/data/listings.json", {"listings": []})
    prev_listings = prev_doc["listings"]
    archive = common.load_json("web/data/archive.json", {"listings": []})["listings"]
    prev_status_doc = common.load_json("web/data/status.json", {"sources": []})
    prev_status = {s["key"]: s for s in prev_status_doc["sources"]}

    import threading
    shared = {"unstop_cfg": CFG.get("unstop", {}), "title_ok": rules.title_ok, "is_india_text": lambda t: bool(rules.INDIA.search(t)), "cache": detail_cache,
              "budget": {"left": WORKDAY_DETAIL_BUDGET, "refused": 0, "lock": threading.Lock()}}
    sources, dropped = load_sources()
    skip = sys.argv[sys.argv.index("--skip") + 1].lower().split(",") if "--skip" in sys.argv else []
    todo = [s for s in sources if (not only or only in s["key"].lower()) and s["provider"] not in skip]
    gap_h = {f"{c['provider']}|{c['company']}": c["min_interval_hours"] for c in common.load_json("custom.json", {}).get("sources", []) if c.get("min_interval_hours")}
    too_soon = set()
    for s in ([] if "--force" in sys.argv else list(todo)):  # politeness: e.g. Unstop at most once a day (--force: first deploy / manual run)
        last = prev_status.get(s["key"], {}).get("last_success")
        if s["key"] in gap_h and last and (now - datetime.datetime.fromisoformat(last)).total_seconds() < gap_h[s["key"]] * 3600:
            todo.remove(s)
            too_soon.add(s["key"])
            print(f"  skipped  {s['key']} (fetched less than {gap_h[s['key']]} h ago)", flush=True)
    print(f"{len(todo)} sources to fetch ({len(dropped)} dropped as low confidence)", flush=True)
    results, statuses, rejected, results_all = {}, [], [], {}

    def job(s):
        r = run_source(s, prev_status, shared, verdicts, now)
        print(f"  {r['status']['status']:<8} {s['key']:<45} raw={r['status'].get('raw_count', '-')} kept={len(r['listings'])} pending={r['status'].get('details_pending', 0)} {r['status'].get('error', '')[:90]}", flush=True)
        return s, r
    with ThreadPoolExecutor(max_workers=8) as ex:
        for s, r in ex.map(job, todo):
            statuses.append(r["status"])
            results_all[s["key"]] = r
            rejected += r["rejected"]
            if r["dropped"]:
                dropped.append(r["dropped"])
            elif r["status"]["status"] not in ("dropped", "pending"):
                results[s["key"]] = {"ok": r["ok"], "suspect": r.get("suspect", False), "partial": r.get("partial", False), "listings": r["listings"]}

    if only or skip or too_soon:  # partial run: untouched sources keep their previous state
        ran = {s["key"] for s in todo}
        statuses += [v for k, v in prev_status.items() if k not in ran and k in {s["key"] for s in sources}]
        have = {d["key"] for d in dropped}
        dropped += [d for d in prev_status_doc.get("dropped", []) if d["key"] not in ran and d["key"] not in have]  # keep earlier verdicts
    known = {s["key"] for s in sources} - {d["key"] for d in dropped}
    first_fetch = {k for k in results if k not in prev_status}
    listings, closed = lifecycle.merge(prev_listings, results, now, CFG, known, first_fetch,
                                       {s["key"] for s in sources if s["provider"] == "email"})
    live_ids = {l["id"] for l in listings}
    archive = lifecycle.update_archive(archive, closed, now, CFG, live_ids)
    dedupe.apply(listings)
    listings.sort(key=lambda l: (l["posted"] or l["first_seen"]), reverse=True)

    kept_by_key = {}
    for l in listings:
        kept_by_key[lifecycle.source_key(l["id"])] = kept_by_key.get(lifecycle.source_key(l["id"]), 0) + 1
    for st in statuses:
        st["kept"] = kept_by_key.get(st["key"], 0)
    for d in dropped:
        d.setdefault("company", "")
    for d in NOT_CONFIGURED:
        statuses.append({"key": d["key"], "company": d["company"], "provider": d["provider"], "status": "not_configured",
                         "error": "not configured: set " + " and ".join(d["missing"]) + " (GitHub Secret / environment variable); no request was made", "kept": 0})
    for d in DISABLED:
        statuses.append({"key": d["key"], "company": d["company"], "provider": d["provider"], "status": "disabled", "error": d["reason"], "kept": 0})
    statuses.sort(key=lambda s: (s["status"] in ("ok", "dropped", "disabled"), s["status"] != "failed", s["key"].lower()))
    gen = now.isoformat(timespec="seconds")
    common.save_json("web/data/listings.json", {"generated": gen, "listings": listings})
    common.save_json("web/data/archive.json", {"generated": gen, "listings": archive})
    common.save_json("web/data/status.json", {"generated": gen, "sources": statuses, "dropped": dropped,
                                              "totals": {"open": sum(1 for l in listings if l["status"] == "open"),
                                                         "stale": sum(1 for l in listings if l["status"] == "stale"),
                                                         "internships": sum(1 for l in listings if l["type"] == "internship"),
                                                         "jobs": sum(1 for l in listings if l["type"] == "job")}})
    if not (only or skip or too_soon):  # a partial run must not overwrite the full review file
        (ROOT / "debug").mkdir(exist_ok=True)
        common.write_atomic(ROOT / "debug" / "rejected_titles.txt", "\n".join(sorted(set(rejected))) + "\n")
    # keep cached details for every posting the tenants still list (shown or not), and for tenants we could not list this run
    seen_keys = set()
    ok_hosts = set()
    for key, r in results_all.items():
        if r.get("cache_keys") is not None and r["ok"]:
            seen_keys.update(r["cache_keys"])
            ok_hosts.update(k.split("/", 1)[0] for k in r["cache_keys"])
    pruned = {k: v for k, v in detail_cache.items() if k in seen_keys or k.split("/", 1)[0] not in ok_hosts}
    common.write_atomic(FETCH_CACHE / "workday_detail.json", json.dumps(pruned))
    common.write_atomic(FETCH_CACHE / "verdicts.json", json.dumps(verdicts))
    bad = [s for s in statuses if s["status"] in ("failed", "suspect", "partial")]
    print(f"\nlistings={len(listings)} (internships={sum(1 for l in listings if l['type']=='internship')}) closed_now={len(closed)} "
          f"archive={len(archive)} sources_ok={sum(1 for s in statuses if s['status']=='ok')} failing={len(bad)} dropped={len(dropped)} rejected_titles={len(set(rejected))}")
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:  # visible on the Actions run page; failures are warnings, never a failed workflow
        lines = [f"### Opportunity Radar: {len(listings)} listings, {len(bad)} source(s) need attention\n"]
        for s_ in bad + [x for x in statuses if x["status"] == "not_configured"]:
            lines.append(f"- **{s_['key']}**: {s_['status']} {s_.get('error', '')[:160]}")
            if s_["status"] in ("failed", "suspect"):
                print(f"::warning title=Source {s_['key']} {s_['status']}::{s_.get('error', '')[:160]}")
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    try:
        with common.run_lock("fetch"):
            sys.exit(main())
    except common.LockBusy as e:
        sys.exit(f"fetch.py is already running: {e}")
