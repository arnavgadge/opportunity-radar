NAME = "greenhouse"
BOARD = "https://boards-api.greenhouse.io/v1/boards/{}"


def name_request(slug):
    return BOARD.format(slug), None  # {"name": "Stripe", ...} confirms ownership


def request(slug):
    return BOARD.format(slug) + "/jobs?content=true", None


def board_name(data):
    return data.get("name")


def rows(data):
    return [{"title": j["title"], "location": (j.get("location") or {}).get("name", ""), "url": j["absolute_url"]}
            for j in data.get("jobs", [])]
