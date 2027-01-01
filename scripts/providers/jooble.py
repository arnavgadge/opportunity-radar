"""Jooble jobs API. Needs a free key: env JOOBLE_API_KEY (GitHub Secrets). Without it the source shows 'not configured' and no request is made.
NOT IMPLEMENTED beyond the key check: Jooble's API docs sit behind a Cloudflare challenge (HTTP 403 when fetched with an honest User-Agent), so there is
no real response shape to write a parser against. Once the owner has a key, capture one real response into tests/fixtures/ and finish this module."""
NAME = "jooble"
ENV = ["JOOBLE_API_KEY"]


def request(ref=None):
    return None, None


def fetch(ref, ctx):
    raise RuntimeError("key present but the parser is not written yet: no real Jooble response to build it from (docs are behind a Cloudflare challenge)")
