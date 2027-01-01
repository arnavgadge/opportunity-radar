NAME = "amazon"
BASE = "https://www.amazon.jobs"


def request(ref=None):
    return BASE + "/en/search.json?base_query=software&loc_query=India&country=IND&result_limit=100&offset=0", None


def board_name(data):
    return "Amazon"


def rows(data):
    return [{"title": j["title"], "location": j.get("normalized_location") or j.get("location", ""), "url": BASE + j["job_path"]}
            for j in data.get("jobs", [])]


def total(data):
    return data.get("hits", 0)
