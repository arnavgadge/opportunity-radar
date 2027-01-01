NAME = "lever"


def request(slug):
    return f"https://api.lever.co/v0/postings/{slug}?mode=json", None


def board_name(data):
    return None  # Lever never names the company: owner spot-check


def rows(data):
    return [{"title": j["text"], "location": (j.get("categories") or {}).get("location", ""), "url": j["hostedUrl"]}
            for j in data]
