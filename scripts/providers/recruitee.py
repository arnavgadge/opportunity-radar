NAME = "recruitee"


def request(slug):
    return f"https://{slug}.recruitee.com/api/offers/", None


def board_name(data):
    offers = data.get("offers") or []
    return offers[0].get("company_name") if offers else None


def rows(data):
    return [{"title": o["title"], "location": o.get("location", ""), "url": o["careers_url"]}
            for o in data.get("offers", [])]
