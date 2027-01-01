import re

NAME = "workday"


def request(ref):
    """ref = {"host": "nvidia.wd5.myworkdayjobs.com", "tenant": "nvidia", "site": "NVIDIAExternalCareerSite"}"""
    url = f"https://{ref['host']}/wday/cxs/{ref['tenant']}/{ref['site']}/jobs"
    return url, {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""}


def board_name(data):
    return None


def rows(data):
    # locationsText can be "2 Locations": Phase 1 must resolve it from the detail call.
    return [{"title": j["title"], "location": j.get("locationsText", ""), "url": j.get("externalPath", "")}
            for j in data.get("jobPostings", [])]


def total(data):
    return data.get("total", 0)


def site_from_robots(text):
    """Workday tenants publish their career-site names in robots.txt 'Allow:' / 'Sitemap:' lines."""
    sites = re.findall(r"^Sitemap:\s*https://[^/]+/([^/\s]+)/siteMap\.xml", text, re.M | re.I)
    return sites[0] if sites else None
