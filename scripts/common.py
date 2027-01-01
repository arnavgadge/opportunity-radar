"""Shared helpers: polite HTTP, slug guessing, config loading. Standard library only."""
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
USER_AGENT = "opportunity-radar/1.0 (personal project)"
MIN_GAP = 1.0  # seconds between requests to the same host

# Windows consoles default to cp1252; job data is full of non-ASCII characters.
for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_lock = threading.Lock()
_next_ok = {}  # host -> earliest time of next request


def _wait(host):
    if host.endswith(".myworkdayjobs.com"):
        host = "myworkdayjobs.com"  # all tenants share one rate limit (429 seen when hitting them in parallel)
    gap = 2.5 if host == "myworkdayjobs.com" else MIN_GAP  # Workday returns 429 when hit faster
    with _lock:
        now = time.monotonic()
        at = max(now, _next_ok.get(host, 0.0))
        _next_ok[host] = at + gap
    if at > now:
        time.sleep(at - now)


def http(url, body=None, timeout=30, retry_429=True):
    """One polite request (1 retry on network error / 5xx).
    Returns (status, text). status 0 = network failure (text = error message)."""
    host = urlparse(url).netloc
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    last = (0, "")
    retries_429, retries_other = (2 if retry_429 else 0), 1  # 429: back off twice; 5xx / network error: retry once
    while True:
        _wait(host)
        req = urllib.request.Request(url, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            text = e.read().decode("utf-8", "replace")
            last = (e.code, text)
            if e.code == 429 and retries_429 > 0:
                time.sleep(20 * (3 - retries_429))  # 20 s, then 40 s
                retries_429 -= 1
                continue
            if e.code >= 500 and retries_other > 0:
                retries_other -= 1
                continue
            return last
        except Exception as e:  # DNS failure, timeout, reset ...
            last = (0, f"{type(e).__name__}: {e}")
            if retries_other > 0:
                retries_other -= 1
                continue
            return last



def get_json(url, body=None, retry_429=True):
    """Returns (status, parsed_json_or_None, error_text)."""
    status, text = http(url, body, retry_429=retry_429)
    if status != 200:
        if text.lstrip().startswith("<"):
            text = "HTML error page (rate limited or blocked)" if status in (403, 429) else "HTML error page"
        return status, None, " ".join(text.split())[:200]
    try:
        return status, json.loads(text), ""
    except ValueError as e:
        return status, None, f"invalid JSON: {e}"


def load_json(name, default=None):
    p = ROOT / name
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return default


class LockBusy(RuntimeError):
    pass


class FileLock:
    """Lock file created with O_EXCL (atomic on Windows and Linux). Not released = stale after `stale` seconds.
    No PID probing on purpose: os.kill(pid, 0) would terminate the process on Windows."""

    def __init__(self, name, wait=30, stale=6 * 3600):
        self.path = ROOT / ".cache" / "locks" / (name + ".lock")
        self.wait, self.stale, self.fd = wait, stale, None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + self.wait
        while True:
            try:
                self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
                os.write(self.fd, f"pid={os.getpid()} started={time.strftime('%Y-%m-%dT%H:%M:%S')}\n".encode())
                return self
            except FileExistsError:
                try:
                    if time.time() - self.path.stat().st_mtime > self.stale:
                        self.path.unlink()  # left behind by a crashed run
                        continue
                except (FileNotFoundError, PermissionError):
                    continue
                if time.monotonic() >= deadline:
                    raise LockBusy(f"{self.path} is held by another running process "
                                   f"({self.path.read_text(errors='replace').strip()}). If none is running, delete that file.")
                time.sleep(0.2)

    def __exit__(self, *exc):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None
        try:
            self.path.unlink()
        except FileNotFoundError:
            pass


def run_lock(name):
    """Whole-run lock: a second copy of the same script refuses to start instead of clobbering the first."""
    return FileLock("run-" + name, wait=0)


def write_atomic(path, text):
    """Write to a temp file in the same folder, then rename over the target, under a per-file lock.
    A reader sees the old or the new file, never half of one; two writers take turns."""
    p = Path(path)
    if not p.is_absolute():
        p = ROOT / p
    p.parent.mkdir(parents=True, exist_ok=True)
    with FileLock("file-" + norm(str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name), wait=60, stale=120):
        tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")
        tmp.write_text(text, encoding="utf-8")
        for attempt in range(10):  # Windows refuses to replace a file a reader has open at this instant
            try:
                os.replace(tmp, p)
                return
            except PermissionError:
                time.sleep(0.2)
        os.replace(tmp, p)


def save_json(name, obj, compact=False):
    write_atomic(name, json.dumps(obj, ensure_ascii=False) if compact else json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


_SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|llc|corp|corporation|plc|co|company|se|ag|gmbh|group|technologies|technology|labs|systems)\b\.?", re.I)


def slug_variants(company):
    """Candidate board slugs for a company name (max 4, most likely first)."""
    base = re.sub(r"\([^)]*\)", " ", company)
    base = base.replace("&", " and ")
    words = re.findall(r"[A-Za-z0-9]+", base)
    short = re.findall(r"[A-Za-z0-9]+", _SUFFIX.sub(" ", base)) or words
    out = []
    for w in (short, words):
        if w:
            out.append("".join(w).lower())
            out.append("-".join(w).lower())
    out.append(short[0].lower() if short else "")
    seen, res = set(), []
    for s in out:
        if s and s not in seen:
            seen.add(s)
            res.append(s)
    return res[:4]


def names_match(company, found):
    a, b = norm(company), norm(found)
    if not a or not b:
        return False
    return a == b or a.startswith(b) or b.startswith(a) or (len(b) >= 4 and b in a) or (len(a) >= 4 and a in b)


def india_regex():
    cfg = load_json("config.json", {})
    cities = cfg.get("india", {}).get("locations", [])
    return re.compile(r"\b(" + "|".join(re.escape(c) for c in cities) + r")\b", re.I) if cities else None
