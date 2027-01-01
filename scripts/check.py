"""One real request per provider. Prints OK/FAIL, record count and a real sample title.
Usage:  python scripts/check.py [--save-fixtures]
--save-fixtures stores the live response (first 3 records only, marked truncated) under tests/fixtures/.
"""
import datetime
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common  # noqa: E402
from providers import amazon, ashby, greenhouse, lever, recruitee, workable, workday  # noqa: E402

# Known-live boards used only as smoke-test targets.
TARGETS = [
    (greenhouse, "stripe"),
    (lever, "palantir"),
    (ashby, "ramp"),
    (workable, "huggingface"),
    (recruitee, "bunq"),
    (workday, {"host": "nvidia.wd5.myworkdayjobs.com", "tenant": "nvidia", "site": "NVIDIAExternalCareerSite"}),
    (amazon, None),
]


def truncate(data, n=3):
    """Keep the first n real records; everything else in the response is untouched."""
    if isinstance(data, list):
        return data[:n]
    out = dict(data)
    for k in ("jobs", "offers", "jobPostings"):
        if isinstance(out.get(k), list):
            out[k] = out[k][:n]
    return out


def main():
    save = "--save-fixtures" in sys.argv
    failed = 0
    for mod, ref in TARGETS:
        url, body = mod.request(ref)
        status, data, err = common.get_json(url, body)
        if data is None:
            print(f"FAIL {mod.NAME:<11} HTTP {status} {err}")
            failed += 1
            continue
        rows = mod.rows(data)
        count = mod.total(data) if hasattr(mod, "total") else len(rows)
        if not rows:
            print(f"FAIL {mod.NAME:<11} HTTP {status} parsed 0 records")
            failed += 1
            continue
        print(f"OK   {mod.NAME:<11} HTTP {status} records={count:<5} sample: {rows[0]['title']!r} [{rows[0]['location']}]")
        if save:
            fx = {"url": url, "method": "POST" if body else "GET", "request_body": body,
                  "captured": datetime.date.today().isoformat(), "truncated_to_first_3_records": True,
                  "response": truncate(data)}
            common.save_json(f"tests/fixtures/{mod.NAME}.json", fx)
    print(f"\n{len(TARGETS) - failed}/{len(TARGETS)} providers OK")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
