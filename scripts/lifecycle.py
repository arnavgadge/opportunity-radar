"""Listing lifecycle (CLAUDE.md section 5). Pure functions: no network, no files."""
from datetime import datetime, timedelta, timezone


def _d(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def source_key(listing_id):
    return "|".join(listing_id.split("|")[:2])


def _limit(listing, exp):
    """Days a time-limited listing may stay open: email-sourced ones use email_days, feeds use no_signal_days."""
    return exp["email_days"] if listing["id"].startswith("email|") else exp["no_signal_days"]


def is_suspect(prev_count, new_count, ratio=0.7, min_prev=10):
    """True if the source's listing count dropped by more than `ratio` versus the last good run."""
    return bool(prev_count) and prev_count >= min_prev and new_count < prev_count * (1 - ratio)


def deadline_passed(listing, today):
    dl = listing.get("deadline")
    if not dl:
        return False
    d = _d(dl)
    return d is not None and d.date() < today


def merge(prev, results, now, cfg, known_sources, first_fetch_sources=frozenset(), time_limited_sources=frozenset()):
    """prev: listings from the last run. results: {source_key: {"ok", "suspect", "listings"}} for sources processed this run.
    known_sources: keys still configured (a listing whose source vanished from the config is closed).
    first_fetch_sources: keys never fetched before (their listings get baseline=True: never badged NEW).
    time_limited_sources: keys with no 'still listed' signal (feeds/email): closed after no_signal_days.
    Returns (open_or_stale_listings, newly_closed_listings)."""
    exp = cfg["expiry"]
    now_iso = now.isoformat(timespec="seconds")
    today = now.date()
    out, closed = [], []
    prev_by_key = {}
    for l in prev:
        prev_by_key.setdefault(source_key(l["id"]), []).append(l)

    def close(l, reason):
        l = dict(l, status="closed", closed_at=now_iso, closed_reason=reason)
        closed.append(l)

    for key, old in prev_by_key.items():
        if key not in results:
            if key not in known_sources:
                for l in old:
                    close(l, "source removed or dropped")
            else:  # configured but not part of this (partial) run: leave untouched
                out += old
            continue
        r = results[key]
        if not r["ok"] or r.get("suspect"):
            out += [dict(l, status="stale") for l in old]
            continue
        fresh = {l["id"]: l for l in r["listings"]}
        for l in old:
            if l["id"] in fresh:
                continue
            if r.get("partial"):  # incomplete fetch: absence proves nothing
                out.append(dict(l, status="stale"))
                continue
            m = l.get("missing_runs", 0) + 1
            if m >= exp["missing_runs_to_close"]:
                close(l, f"absent from source on {m} consecutive runs")
            else:
                out.append(dict(l, missing_runs=m, status="open"))
    for key, r in results.items():
        if not r["ok"] or r.get("suspect"):
            continue
        old = {l["id"]: l for l in prev_by_key.get(key, [])}
        for l in r["listings"]:
            o = old.get(l["id"])
            if o:
                merged = dict(l, first_seen=o["first_seen"], last_seen=now_iso, missing_runs=0, status="open",
                              baseline=o.get("baseline", False), alt_sources=o.get("alt_sources", []))
            else:
                merged = dict(l, first_seen=now_iso, last_seen=now_iso, missing_runs=0, status="open",
                              baseline=key in first_fetch_sources)
            out.append(merged)
    final = []
    for l in out:
        if deadline_passed(l, today):
            close(l, "deadline passed")
        elif source_key(l["id"]) in time_limited_sources and _d(l["first_seen"]) < now - timedelta(days=_limit(l, exp)):
            close(l, f"no deadline, older than {_limit(l, exp)} days")
        else:
            final.append(l)
    return final, closed


def update_archive(archive, closed, now, cfg, live_ids):
    """Add newly closed, drop entries older than archive_days, and drop ones that came back to life."""
    keep_after = now - timedelta(days=cfg["expiry"]["archive_days"])
    by_id = {l["id"]: l for l in archive}
    for l in closed:
        by_id[l["id"]] = l
    return [l for l in by_id.values() if l["id"] not in live_ids and _d(l["closed_at"]) >= keep_after]
