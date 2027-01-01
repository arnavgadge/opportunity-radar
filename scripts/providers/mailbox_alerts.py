"""Phase 6: the owner's own job-alert emails, read over IMAP (alerts-only Gmail + App Password).
Secrets come only from the environment (GitHub Secrets): GMAIL_ADDRESS, GMAIL_APP_PASSWORD. Missing => 'not configured', no connection.
Only messages whose From address EXACTLY matches an allowlisted address in config.json are read (mailbox opened read-only,
BODY.PEEK, so nothing is marked read). One custom.json source per sender (ref = sender name); parsers live in email_parsers/.
Listings carry title, company, location and a cleaned link only: no requirements, no deadline ('Open for details')."""
import hashlib
import sys
from datetime import datetime, timedelta, timezone

NAME = "email"
ENV = ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"]
LOGIN_CHECK = "Mailbox login check"
_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def request(ref=None):
    return None, None


def rows(data):
    return []


def board_name(data):
    return ""


def _imap_date(d):
    return f"{d.day:02d}-{_MONTHS[d.month - 1]}-{d.year}"  # locale-independent


def _open(cfg):
    """Log in and open the folder read-only. Any failure becomes a RuntimeError with the secrets scrubbed out of the text."""
    import imaplib, os
    user, pw = os.environ["GMAIL_ADDRESS"], os.environ["GMAIL_APP_PASSWORD"]
    box = None
    try:
        box = imaplib.IMAP4_SSL(cfg["imap_host"], timeout=30)
        box.login(user, pw)
        typ, data = box.select(cfg.get("folder", "INBOX"), readonly=True)
        if typ != "OK":
            raise RuntimeError(f"cannot open folder {cfg.get('folder', 'INBOX')}")
        return box
    except Exception as e:
        if box is not None:
            try:
                box.logout()
            except Exception:
                pass
        msg = f"{type(e).__name__}: {e}"
        for secret in (user, pw, pw.replace(" ", "")):
            msg = msg.replace(secret, "***") if secret else msg
        raise RuntimeError(f"Gmail IMAP login failed: {msg}") from None


def _fetch_messages(cfg, addresses, since):
    """Yield raw RFC822 bytes of messages from the allowlisted addresses since `since` (read-only)."""
    box = _open(cfg)
    try:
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
    if ref == LOGIN_CHECK:  # reads no mail: proves the secrets work and shows the real error on the Sources tab if not
        _open(cfg).logout()
        return {"records": [], "raw_count": 0, "note": "login ok (no mail read)"}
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
