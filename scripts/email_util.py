"""Helpers shared by the email-alert source. Standard library only."""
import re
from email.utils import parseaddr
from urllib.parse import urlsplit

import rules

# links that identify the reader or manage the subscription: never stored or published
_PERSONAL = re.compile(r"unsubscribe|opt[-_]?out|manage[-_]?(?:subscription|preferences|alerts?)|email[-_]?preferences|"
                       r"view[-_]?in[-_]?browser|update[-_]?profile|\bmailto:", re.I)


def is_personal_link(url):
    return bool(_PERSONAL.search(url or ""))


def canonical_url(url):
    """Clean http(s) link with tracking parameters and fragment removed; '' if unusable or personal."""
    url = (url or "").strip()
    if urlsplit(url).scheme not in ("http", "https") or is_personal_link(url):
        return ""
    return rules.clean_url(url)


def sender_ok(from_header, allowed):
    """True only if the From address EXACTLY equals an allowlisted address (IMAP FROM search is a substring match)."""
    addr = parseaddr(from_header or "")[1].strip().lower()
    return bool(addr) and addr in {a.strip().lower() for a in allowed}
