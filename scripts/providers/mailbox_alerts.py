"""Phase 6: the owner's own job-alert emails, read over IMAP (alerts-only Gmail + App Password).
Secrets come only from the environment (GitHub Secrets): GMAIL_USER, GMAIL_APP_PASSWORD. Missing => 'not configured', no connection.
Only messages whose From address EXACTLY matches an allowlisted address in config.json are read (mailbox opened read-only,
BODY.PEEK, so nothing is marked read). One custom.json source per sender (ref = sender name); parsers live in email_parsers/.
Listings carry title, company, location and a cleaned link only: no requirements, no deadline ('Open for details')."""
import hashlib
import sys
from datetime import datetime, timedelta, timezone

NAME = "email"
ENV = ["GMAIL_USER", "GMAIL_APP_PASSWORD"]
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def request(ref=None):
    return None, None


def rows(data):
    return []


def board_name(data):
    return ""


def _imap_date(d):
    return f"{d.day:02d}-{_MONTHS[d.month - 1]}-{d.year}"  # locale-independent


def _fetch_messages(cfg, addresses, since):
    """Yield raw RFC822 bytes of messages from the allowlisted addresses since `since` (read-only)."""
    import imaplib, os
    box = imaplib.IMAP4_SSL(cfg["imap_host"])
    try:
        box.login(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
        box.select(cfg.get("folder", "INBOX"), readonly=True)
        for addr in addresses:
            typ, data = box.search(None, "FROM", f'"{addr}"', "SINCE", _imap_date(since))
            for num in (data[0].split() if typ == "OK" and data and data[0] else []):
                typ, msg = box.fetch(num, "(BODY.PEEK[])")
                if typ == "OK" and msg and isinstance(msg[0], tuple):
                    yield msg[0][1]
    finally:
        try:
            box.logout()
        except Exception:
            pass


def fetch(ref, ctx):
    import common, email, email_util
    from email import policy
    from email.utils import parsedate_to_datetime
    from email_parsers import PARSERS
    cfg = common.load_json("config.json", {})["email"]
    days = common.load_json("config.json", {})["expiry"]["email_days"]
    sender = cfg["senders"].get(ref)
    if sender is None or not sender.get("addresses"):
        raise RuntimeError(f"no allowlisted sender address for '{ref}' in config.json (email.senders); add it from a real sample email")
    if ref not in PARSERS:
        raise RuntimeError(f"no parser for '{ref}' yet (needs real sample emails in tests/fixtures/emails/)")
    parse = PARSERS[ref].parse
    since = datetime.now(timezone.utc) - timedelta(days=days)
    recs, seen, msgs, failed, first_err = [], set(), 0, 0, ""
    for raw in _fetch_messages(cfg, sender["addresses"], since):
        msg = email.message_from_bytes(raw, policy=policy.default)
        if not email_util.sender_ok(msg.get("From", ""), sender["addresses"]):
            continue
        msgs += 1
        try:
            items = parse(msg)
        except Exception as e:  # a changed template must show up as a failure, never as silence
            failed += 1
            first_err = first_err or f"{type(e).__name__}: {e}"
            continue
        try:
            posted = parsedate_to_datetime(msg["Date"]).astimezone(timezone.utc).isoformat(timespec="seconds")
        except Exception:
            posted = ""
        for it in items:
            url = email_util.canonical_url(it.get("url", ""))
            if not url or not it.get("title") or not it.get("company"):  # never fall back to the sender as the employer
                continue
            sid = hashlib.sha1(url.encode()).hexdigest()[:16]
            if sid in seen:
                continue
            seen.add(sid)
            recs.append({"source_id": sid, "title": it["title"], "company": it.get("company", ""), "url": url, "posted": posted,
                         "locations": [it["location"]] if it.get("location") else [], "remote": False, "deadline": "",
                         "description": "", "requirements": "", "type": None})
    if msgs and failed == msgs:
        raise RuntimeError(f"parser failed on all {msgs} emails from {ref}: {first_err}")
    out = {"records": recs, "raw_count": len(recs)}
    if failed:
        out["note"] = f"parser failed on {failed} of {msgs} emails: {first_err}"
    return out
