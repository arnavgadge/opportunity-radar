"""Remote OK public API: https://remoteok.com/api (JSON list; element 0 is a legal notice, the rest are jobs).
robots.txt allows /. The API terms ask for a visible link back to Remote OK: every Apply button goes to the remoteOK.com
posting and every card carries the 'remoteok' source badge. Only roles whose location says India / worldwide / anywhere pass the India filter."""
NAME = "remoteok"
API = "https://remoteok.com/api"


def request(ref=None):
    return API, None


def rows(data):
    return [{"title": x.get("position", ""), "location": x.get("location", ""), "url": x.get("url", "")} for x in data[1:]]


def board_name(data):
    return "Remote OK"


def _fix(s):
    """The API serves UTF-8 bytes that were decoded as Latin-1 ('â\x80\x99'); undo that when it round-trips."""
    try:
        return s.encode("latin-1").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return s


def to_record(x):
    loc = _fix(x.get("location") or "")
    return {"source_id": str(x["id"]), "title": _fix(x.get("position", "")), "company": _fix(x.get("company", "")),
            "locations": [loc] if loc else [], "remote": True, "url": x.get("url") or x.get("apply_url") or "",
            "posted": x.get("date", ""), "deadline": "", "description": _fix(x.get("description", "")), "requirements": "",
            "type": None}


def fetch(ref, ctx):
    import common
    status, data, err = common.get_json(API)
    if data is None:
        raise RuntimeError(f"HTTP {status} {err}")
    if not isinstance(data, list) or len(data) < 2 or "legal" not in data[0]:
        raise RuntimeError("unexpected response shape (expected a legal notice followed by jobs)")
    recs = [to_record(x) for x in data[1:] if x.get("id") and x.get("position") and x.get("url")]
    return {"records": recs, "raw_count": len(recs)}
