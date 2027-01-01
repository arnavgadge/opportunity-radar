"""Validate programs.json and optionally re-open every official page.
Usage:  python scripts/programs.py              # schema check only (offline)
        python scripts/programs.py --check-live # also request each official URL (robots.txt respected, 1 s per host)"""
import datetime
import re
import sys
import urllib.parse
import urllib.robotparser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402

STATUSES = {"open", "upcoming", "closed", "unknown"}
REQUIRED = ("id", "name", "organizer", "url", "leads_to", "eligibility", "status", "status_basis", "dates_text", "source", "verified_on", "evidence")


def validate(data):
    errs, ids = [], set()
    for p in data.get("programs", []):
        for k in REQUIRED:
            if not p.get(k):
                errs.append(f"{p.get('id', '?')}: missing {k}")
        if p.get("status") not in STATUSES:
            errs.append(f"{p.get('id')}: bad status {p.get('status')!r}")
        for k in ("opens", "deadline"):
            if p.get(k) and not re.fullmatch(r"\d{4}-\d\d-\d\d", p[k]):
                errs.append(f"{p.get('id')}: {k} must be YYYY-MM-DD or empty (never guessed)")
        if p.get("status") in ("open", "upcoming", "closed") and not p.get("status_basis"):
            errs.append(f"{p.get('id')}: a status needs a basis")
        if p.get("id") in ids:
            errs.append(f"duplicate id {p.get('id')}")
        ids.add(p.get("id"))
        if not p.get("url", "").startswith("https://"):
            errs.append(f"{p.get('id')}: url must be https")
    return errs


def check_live(data):
    bad = 0
    for p in data["programs"]:
        if p["source"] != "official page":
            print(f"SKIP {p['id']:<24} date source is the Unstop API, not a page")
            continue
        host = urllib.parse.urlparse(p["url"]).netloc
        st, t = common.http(f"https://{host}/robots.txt", timeout=15)
        rp = urllib.robotparser.RobotFileParser()
        rp.parse(t.splitlines() if st == 200 else [])
        if st == 200 and not rp.can_fetch(common.USER_AGENT, p["url"]):
            print(f"SKIP {p['id']:<24} robots.txt disallows it")
            continue
        st, t = common.http(p["url"], timeout=30)
        m = re.search(r"(?is)<title[^>]*>(.*?)</title>", t)
        title = re.sub(r"\s+", " ", m.group(1)).strip() if m else ""
        ok = st == 200
        bad += not ok
        print(f"{'OK  ' if ok else 'FAIL'} {p['id']:<24} HTTP {st} title={title[:60]!r} (stored {p['title_seen'][:40]!r})")
    return bad


if __name__ == "__main__":
    data = common.load_json("programs.json")
    errs = validate(data)
    print(f"{len(data['programs'])} programs, {len(data.get('unverified', []))} unverified, {len(data.get('dropped', []))} dropped; schema errors: {len(errs)}")
    [print("  ", e) for e in errs]
    bad = check_live(data) if "--check-live" in sys.argv else 0
    sys.exit(1 if errs or bad else 0)
