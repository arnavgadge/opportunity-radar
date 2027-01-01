NAME = "ashby"


def request(slug):
    return f"https://api.ashbyhq.com/posting-api/job-board/{slug}", None


def board_name(data):
    return None  # not in the response: owner spot-check


def rows(data):
    return [{"title": j["title"], "location": j.get("location", ""), "url": j["jobUrl"]}
            for j in data.get("jobs", []) if j.get("isListed", True)]
