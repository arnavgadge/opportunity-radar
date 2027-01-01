"""Curated programs (programs.json, human-maintained, each entry verified live by hand/script). No network here."""
import datetime

NAME = "programs"


def request(ref=None):
    return "file://programs.json", None


def board_name(data):
    return "Curated"


def rows(data):
    return [{"title": p["name"], "location": "", "url": p["url"]} for p in data["programs"]]


def fetch(ref, ctx):
    import common
    data = common.load_json("programs.json", {"programs": []})
    today = (ctx or {}).get("today") or datetime.date.today()
    recs = []
    for p in data["programs"]:
        desc = [p["leads_to"], f"Status: {p['status']} ({p['status_basis']}).", f"Dates: {p['dates_text']}", f"Evidence: {p['evidence']}",
                f"Verified live on {p['verified_on']} ({p['source']})."]
        deadline = p.get("deadline") or ""
        if deadline and datetime.date.fromisoformat(deadline[:10]) < today:
            deadline = ""  # passed: keep the program listed (it recurs yearly) instead of letting the deadline rule close it
        recs.append({"source_id": p["id"], "title": p["name"], "company": p["organizer"], "locations": [], "url": p["url"],
                     "posted": "", "deadline": deadline, "description": "\n".join(desc), "requirements": p["eligibility"],
                     "type": "program", "skip_title_filter": True, "curated": True, "program_status": p["status"]})
    return {"records": recs, "raw_count": len(recs)}
