"""Cross-source de-duplication. Same normalised company + title + city = same listing.
The richest record (description, requirements, deadline) stays visible; the others stay in listings.json (so the lifecycle still tracks
them and they never come back as 'NEW') but carry `duplicate_of`, and the visible one lists them in `alt_sources`.
Feeds whose terms require their own Apply link and credit (Himalayas, Remote OK, We Work Remotely) and HN posts never take part."""
import common

EXCLUDED_SOURCES = {"himalayas", "remoteok", "wwr", "hackernews"}
TYPES = {"job", "internship"}


def key(l):
    city = (l.get("location") or "").split(",")[0]
    comp = l.get("company", "")
    return "|".join((common.norm(common._SUFFIX.sub(" ", comp)) or common.norm(comp), common.norm(l.get("title", "")), common.norm(city)))


def richness(l):
    return (len(l.get("description") or "") // 200) + (5 if l.get("requirements") else 0) + (5 if l.get("deadline") else 0)


def apply(listings):
    """Mutates and returns listings. Safe to run on every run: it recomputes everything from scratch."""
    groups = {}
    for l in listings:
        l.pop("duplicate_of", None)
        l["alt_sources"] = []
        if l["type"] in TYPES and l["status"] != "closed" and l["source"] not in EXCLUDED_SOURCES and l.get("title"):
            groups.setdefault(key(l), []).append(l)
    for g in groups.values():
        if len(g) < 2:
            continue
        g.sort(key=lambda l: (-richness(l), l.get("first_seen") or "", l["id"]))
        primary = g[0]
        for other in g[1:]:
            if other["source"] == primary["source"]:
                continue  # several openings for the same title and city on ONE site are separate requisitions; only cross-source copies merge
            other["duplicate_of"] = primary["id"]
            primary["alt_sources"].append({"source": other["source"], "url": other["url"]})
    return listings
