"""Careerjet search API v4. Needs a free key: env CAREERJET_API_KEY (GitHub Secrets). Without it the source shows 'not configured' and no request is made.
NOT IMPLEMENTED beyond the key check: the API requires 'user_ip' and 'user_agent' of the end user whose action triggered the call
(https://www.careerjet.com/partners/api), which a scheduled job with no end user cannot honestly supply. Needs the owner's decision
(and ideally Careerjet's confirmation that a daily batch job is allowed) before any request is made."""
NAME = "careerjet"
ENV = ["CAREERJET_API_KEY"]


def request(ref=None):
    return None, None


def fetch(ref, ctx):
    raise RuntimeError("key present but not built: Careerjet requires the end user's IP and user agent on every call, and this job has no end user (see module docstring)")
