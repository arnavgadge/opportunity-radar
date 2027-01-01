"""Unstop: the public JSON the site's own pages load (https://unstop.com/api/public/opportunity/search-result).
robots.txt for unstop.com explicitly allows /api/public/* (it disallows the rest of /api/*). Terms: see README / phase report.
Listings: opportunity=internships|jobs (type internship/job) and hackathons|competitions (type program).
Only opportunities Unstop itself marks open (oppstatus=open) are requested."""
import re

NAME = "unstop"
API = "https://unstop.com/api/public/opportunity/search-result"
PER_PAGE = 50
MAX_PAGES = 20
SEARCH_TERMS = ["software", "developer", "engineer", "machine learning", "data", "python", "web", "backend", "frontend", "full stack", "ai", "java"]
PROGRAM_KINDS = ["hackathons", "competitions"]
TECH = re.compile(r"\b(hack\w*|cod(e|ing)|developer|software|engineer\w*|tech\w*|ai|ml|machine learning|data|cyber\w*|cloud|app|web|programming|robotics|iot|blockchain|devops|open source|gsoc)\b", re.I)


def request(ref=None):
    return f"{API}?opportunity=internships&per_page=3&page=1&oppstatus=open", None


def rows(data):
    return [{"title": x["title"], "location": ", ".join(x.get("jobDetail", {}).get("locations", []) if x.get("jobDetail") else []), "url": x["seo_url"]}
            for x in data["data"]["data"]]


def board_name(data):
    return "Unstop"


def _money(jd):
    if not jd or jd.get("not_disclosed") or (jd.get("min_salary") is None and jd.get("max_salary") is None):
        return ""
    lo, hi = jd.get("min_salary"), jd.get("max_salary")
    amount = f"{lo}" if lo == hi else f"{lo}-{hi}"
    cur = "INR" if "rupee" in (jd.get("currency") or "") else (jd.get("currency") or "")
    return f"{amount} {cur} {jd.get('pay_in') or ''}".strip()


def _locations(x):
    locs = []
    for l in x.get("locations") or []:
        locs.append(", ".join(v for v in (l.get("city"), l.get("state"), l.get("country")) if v))
    locs += (x.get("jobDetail") or {}).get("locations", []) or []
    a = x.get("address_with_country_logo") or {}
    country = a.get("country")
    country = country.get("name") if isinstance(country, dict) else country
    addr = ", ".join(v for v in (a.get("city"), a.get("state"), country) if v)
    if addr:
        locs.append(addr)
    return list(dict.fromkeys(l for l in locs if l))


def to_record(x, kind):
    """One API item -> raw record for the pipeline. kind: 'internship' | 'job' | 'program'."""
    jd = x.get("jobDetail") or {}
    regn = x.get("regnRequirements") or {}
    skills = [s.get("skill_name") or s.get("skill") for s in x.get("required_skills") or [] if s.get("skill_name") or s.get("skill")]
    req = ("Required skills: " + ", ".join(skills)) if skills else ""
    mode = jd.get("type") or x.get("region") or ""
    return {"source_id": str(x["id"]), "title": x["title"], "company": (x.get("organisation") or {}).get("name", ""),
            "locations": _locations(x), "remote": mode in ("wfh", "online"), "url": x["seo_url"],
            "posted": x.get("approved_date") and x["approved_date"].replace(" GMT+0530", "+05:30").replace(" ", "T", 1) or "",
            "deadline": regn.get("end_regn_dt") or x.get("end_date") or "", "description": x.get("details") or "",
            "requirements": req, "stipend": _money(jd) if kind != "program" else "", "type": kind,
            "skip_title_filter": kind == "program", "work_mode": mode}


def _rx(patterns):
    return re.compile(r"(?<![A-Za-z0-9])(" + "|".join(patterns) + r")(?![A-Za-z0-9])", re.I) if patterns else None


def fetch(ref, ctx):
    """Returns {"records", "raw_count"}. De-duplicates by id across the search terms.
    ctx["unstop_cfg"]: program_exclude_org / program_exclude_title regex lists (college fests are dropped)."""
    import common
    cfg = (ctx or {}).get("unstop_cfg", {})
    bad_org, bad_title = _rx(cfg.get("program_exclude_org")), _rx(cfg.get("program_exclude_title"))
    seen, recs = {}, []
    plan = [("internships", "internship", t) for t in SEARCH_TERMS] + [("jobs", "job", t) for t in SEARCH_TERMS] + \
           [(k, "program", None) for k in PROGRAM_KINDS]
    for opp, kind, term in plan:
        for page in range(1, MAX_PAGES + 1):
            q = f"{API}?opportunity={opp}&per_page={PER_PAGE}&page={page}&oppstatus=open" + (f"&searchTerm={term.replace(' ', '+')}" if term else "")
            status, data, err = common.get_json(q)
            if data is None:
                raise RuntimeError(f"HTTP {status} {err}")
            items = data["data"]["data"]
            for x in items:
                if x["id"] in seen:
                    continue
                if x.get("status") != "LIVE" or not x.get("regn_open"):
                    continue
                if kind == "program" and ((bad_org and bad_org.search((x.get("organisation") or {}).get("name", ""))) or (bad_title and bad_title.search(x["title"]))):
                    continue  # college / college-fest programs are not wanted
                if kind == "program" and not TECH.search(x["title"] + " " + " ".join(t.get("name", "") for t in x.get("tags") or [] if isinstance(t, dict))):
                    continue
                seen[x["id"]] = 1
                recs.append(to_record(x, kind))
            if page >= data["data"].get("last_page", 1) or not items:
                break
    return {"records": recs, "raw_count": len(recs)}
