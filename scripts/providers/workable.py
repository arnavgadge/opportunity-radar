NAME = "workable"


def request(slug):
    return f"https://apply.workable.com/api/v1/widget/accounts/{slug}", None


def board_name(data):
    return data.get("name")


def rows(data):
    out = []
    for j in data.get("jobs", []):
        loc = ", ".join(x for x in (j.get("city"), j.get("state"), j.get("country")) if x)
        out.append({"title": j["title"], "location": loc, "url": j["url"]})
    return out
