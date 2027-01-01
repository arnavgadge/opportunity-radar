"""Filtering, classification and text helpers. All rules come from config.json (nothing hard-coded)."""
import html
import re
from datetime import datetime, timezone
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

import common

CFG = common.load_json("config.json", {})


def _phrase_re(phrases):
    if not phrases:
        return None
    parts = [r"(?<![A-Za-z0-9])" + re.escape(p).replace(r"\ ", r"\s+") + r"(?![A-Za-z0-9])" for p in phrases]
    return re.compile("|".join(parts), re.I)


INCLUDE = _phrase_re(CFG.get("title_include"))
EXCLUDE = _phrase_re(CFG.get("title_exclude"))
INDIA = _phrase_re(CFG.get("india", {}).get("locations"))
LEVEL = {k: _phrase_re(v) for k, v in CFG.get("level_rules", {}).items()}
TAGS = {k: ({"title": _phrase_re(v.get("title")), "body": v.get("body", [])}) for k, v in CFG.get("tags", {}).items()}
REMOTE_OK = re.compile(r"\b(india|anywhere|worldwide|world-wide|global|any location)\b", re.I)
COUNTRY_CODES = {"IN": "India", "IND": "India"}


def title_ok(title):
    """(keep, reason). Reason is logged for rejected titles so false negatives can be reviewed."""
    if EXCLUDE and (m := EXCLUDE.search(title)):
        return False, f"excluded by '{m.group(0).lower()}'"
    if INCLUDE and INCLUDE.search(title):
        return True, ""
    return False, "no include phrase"


def india_ok(locations, remote=False, country_codes=()):
    """Keep a listing only if a location is in India, or it is remote and the posting says India/worldwide."""
    texts = [t for t in locations if t]
    texts += [COUNTRY_CODES[c] for c in country_codes if c in COUNTRY_CODES]
    if any(INDIA.search(t) for t in texts):
        return True
    if remote and any(REMOTE_OK.search(t) for t in texts):
        return True
    return False


def level_of(title, is_intern=False):
    if is_intern or (LEVEL.get("intern") and LEVEL["intern"].search(title)):
        return "intern"
    for lv in ("senior", "mid", "entry"):
        if LEVEL.get(lv) and LEVEL[lv].search(title):
            return lv
    return ""  # no signal in the title: leave empty rather than guess


def tags_of(title, text):
    out = []
    low = text.lower()
    for name, t in TAGS.items():
        if t["title"] and t["title"].search(title):
            out.append(name)
            continue
        hits = sum(len(re.findall(r"(?<![A-Za-z0-9])" + re.escape(p.lower()) + r"(?![A-Za-z0-9])", low)) for p in t["body"])
        if hits >= 2:
            out.append(name)
    return out


_TAG = re.compile(r"<[^>]+>")
_BLOCK = re.compile(r"</?(p|div|br|li|ul|ol|h[1-6]|tr|table|section)\b[^>]*>", re.I)


def html_to_text(s):
    """Strip HTML to plain text (handles the double-escaped HTML Greenhouse returns)."""
    if not s:
        return ""
    if "&lt;" in s and "<" not in s:
        s = html.unescape(s)
    s = re.sub(r"<li[^>]*>", "\n- ", s, flags=re.I)
    s = _BLOCK.sub("\n", s)
    s = _TAG.sub("", s)
    s = html.unescape(s).replace("\xa0", " ")
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n\s*\n\s*\n+", "\n\n", s)
    return "\n".join(line.strip() for line in s.splitlines()).strip()


_REQ_HEAD = re.compile(r"^(minimum |basic |preferred |key )?(qualifications|requirements|what you['’]?ll need|what we['’]?re looking for|who you are|you have|about you|what you bring|skills)\b.{0,30}:?$", re.I)


def extract_requirements(text):
    """Copy the text under a requirements-style heading, if the posting has one. Empty when it does not."""
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if len(ln) <= 60 and _REQ_HEAD.match(ln.strip().strip("*#:").strip()):
            out = []
            for nxt in lines[i + 1:]:
                s = nxt.strip()
                if not s:
                    if out and out[-1] != "":
                        out.append("")
                    continue
                if len(s) <= 45 and not s.startswith("-") and not s.endswith((".", ",", ";")) and out:
                    break  # next heading
                out.append(s)
                if sum(len(x) for x in out) > 2500:
                    break
            return "\n".join(out).strip()
    return ""


_DROP_PARAMS = re.compile(r"^(utm_.*|gh_src|lever-source|lever-origin|source|src|ref|referrer|referral|fbclid|gclid|mc_.*|trk.*|jobboardsource|ashby_source|token|key|session|sid|auth|email|tracking.*|campaign.*|__jvst|__jvsd)$", re.I)


def clean_url(url):
    """Remove tracking parameters, personal tokens and fragments. Keeps ids like gh_jid."""
    if not url:
        return ""
    p = urlsplit(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query, keep_blank_values=True) if not _DROP_PARAMS.match(k)]
    return urlunsplit((p.scheme, p.netloc, p.path, urlencode(q), ""))


def iso(value):
    """Best-effort ISO date from what the source gave; '' if unparseable or missing (never guessed)."""
    if value in (None, "", 0):
        return ""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000 if value > 1e11 else value, tz=timezone.utc).isoformat(timespec="seconds")
    s = str(value).strip()
    for fmt in ("%B %d, %Y", "%Y-%m-%d %H:%M:%S UTC"):  # Amazon "September  9, 2026"; Recruitee
        try:
            d = datetime.strptime(s, fmt)
            return d.date().isoformat() if fmt == "%B %d, %Y" else d.replace(tzinfo=timezone.utc).isoformat(timespec="seconds")
        except ValueError:
            pass
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).isoformat(timespec="seconds")
    except ValueError:
        return ""
