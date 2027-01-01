"""Unit tests. Parsers run on REAL responses captured from live endpoints (tests/fixtures/*.json, see url+captured inside).
Run:  python -m unittest discover -s tests -v"""
import datetime
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import common  # noqa: E402
import fetch  # noqa: E402
import lifecycle  # noqa: E402
import rules  # noqa: E402
from providers import amazon, ashby, greenhouse, lever, recruitee, workable, workday  # noqa: E402


def fx(name):
    return json.loads((ROOT / "tests" / "fixtures" / f"{name}.json").read_text(encoding="utf-8"))


def run_fetch(mod, name, ref="x", ctx=None):
    """Run the provider's real fetch() with the network call replaced by the captured live response."""
    orig = common.get_json
    common.get_json = lambda url, body=None: (200, fx(name)["response"], "")
    try:
        return mod.fetch(ref, ctx)
    finally:
        common.get_json = orig


class TestFixtures(unittest.TestCase):
    def test_fixtures_are_real_captures(self):
        for n in ("greenhouse", "lever", "ashby", "workable", "recruitee", "workday", "amazon"):
            f = fx(n)
            self.assertTrue(f["url"].startswith("https://"), n)
            self.assertRegex(f["captured"], r"^\d{4}-\d\d-\d\d$")

    def test_each_provider_parses(self):
        for mod in (greenhouse, lever, ashby, workable, recruitee):
            recs = run_fetch(mod, mod.NAME)["records"]
            self.assertTrue(recs, mod.NAME)
            for r in recs:
                self.assertTrue(r["source_id"] and r["title"] and r["url"].startswith("http"), (mod.NAME, r))

    def test_amazon_is_india_and_keeps_qualifications(self):
        recs = run_fetch(amazon, "amazon")["records"]
        self.assertTrue(recs)
        self.assertTrue(all(rules.india_ok(r["locations"], False, r["country_codes"]) for r in recs))
        self.assertIn("experience", recs[0]["requirements"])
        self.assertEqual(rules.iso("September  9, 2026"), "2026-09-09")

    def test_greenhouse_double_escaped_html(self):
        d = rules.html_to_text(run_fetch(greenhouse, "greenhouse")["records"][0]["description"])
        self.assertNotIn("&lt;", d)
        self.assertNotIn("<div", d)

    def test_workday_rows_and_india_facet(self):
        d = fx("workday")["response"]
        self.assertTrue(workday.rows(d))
        self.assertEqual(list(workday._india_facets(d["facets"])), ["locationHierarchy1"])

    def test_normalise_builds_listing(self):
        src = {"provider": "amazon", "company": "Amazon"}
        recs = run_fetch(amazon, "amazon")["records"]
        now = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
        out, rej = [], []
        for r in recs:
            r = dict(r, title="Software Development Engineer")  # title filter is tested separately
            out.append(fetch.normalise(r, src, now, rej))
        l = out[0]
        self.assertEqual(l["source"], "amazon")
        self.assertTrue(l["id"].startswith("amazon|Amazon|"))
        self.assertEqual(l["type"], "job")
        self.assertEqual(l["duration"], "")  # never filled when the source gives none


class TestRules(unittest.TestCase):
    def test_india_filter_negative_cases(self):
        for loc in ("Indianapolis, IN", "Punta Gorda, FL", "Indiana, USA", "Remote - US"):
            self.assertFalse(rules.india_ok([loc], remote="Remote" in loc), loc)

    def test_india_filter_positive_cases(self):
        for loc in ("Pune, Maharashtra", "Bengaluru", "Bangalore, Karnataka", "Gurugram, Haryana", "India", "New Delhi"):
            self.assertTrue(rules.india_ok([loc]), loc)
        self.assertTrue(rules.india_ok(["Remote - India"], remote=True))
        self.assertTrue(rules.india_ok(["Remote - Anywhere"], remote=True))
        self.assertFalse(rules.india_ok(["Remote, United States"], remote=True))
        self.assertTrue(rules.india_ok(["Somewhere"], country_codes=["IN"]))

    def test_title_filter(self):
        for t in ("Software Engineer II", "SDE Intern", "Backend Developer", "Machine Learning Engineer", "Member of Technical Staff"):
            self.assertTrue(rules.title_ok(t)[0], t)
        for t in ("Engineering Manager", "Sales Engineer", "Recruiter", "QA Engineer", "Account Executive"):
            self.assertFalse(rules.title_ok(t)[0], t)

    def test_level_and_type(self):
        self.assertEqual(rules.level_of("Software Engineer Intern"), "intern")
        self.assertEqual(rules.level_of("Senior Software Engineer"), "senior")
        self.assertEqual(rules.level_of("Software Development Engineer II"), "mid")
        self.assertEqual(rules.level_of("Software Engineer II"), "mid")
        self.assertEqual(rules.level_of("Graduate Software Engineer"), "entry")
        self.assertEqual(rules.level_of("Software Engineer"), "")

    def test_clean_url(self):
        self.assertEqual(rules.clean_url("https://a.com/j?gh_jid=5&utm_source=x&gh_src=y#frag"), "https://a.com/j?gh_jid=5")
        self.assertEqual(rules.clean_url("https://a.com/j?token=abc&id=2"), "https://a.com/j?id=2")


def L(i, src="greenhouse|Acme", **kw):
    d = {"id": f"{src}|{i}", "first_seen": "2026-12-01T00:00:00+00:00", "last_seen": "", "missing_runs": 0, "status": "open",
         "deadline": "", "title": "t", "baseline": False}
    d.update(kw)
    return d


class TestLifecycle(unittest.TestCase):
    cfg = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
    now = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
    key = "greenhouse|Acme"

    def merge(self, prev, results, **kw):
        return lifecycle.merge(prev, results, self.now, self.cfg, {self.key}, **kw)

    def test_one_miss_does_nothing_two_misses_close(self):
        prev = [L(1), L(2)]
        out, closed = self.merge(prev, {self.key: {"ok": True, "listings": [L(1)]}})
        self.assertEqual({l["id"] for l in out}, {f"{self.key}|1", f"{self.key}|2"})
        self.assertEqual([l for l in out if l["id"].endswith("|2")][0]["missing_runs"], 1)
        self.assertFalse(closed)
        out2, closed2 = self.merge(out, {self.key: {"ok": True, "listings": [L(1)]}})
        self.assertEqual([l["id"] for l in closed2], [f"{self.key}|2"])
        self.assertEqual(len(out2), 1)

    def test_failed_source_keeps_listings_stale(self):
        out, closed = self.merge([L(1, missing_runs=1)], {self.key: {"ok": False, "listings": []}})
        self.assertEqual(out[0]["status"], "stale")
        self.assertEqual(out[0]["missing_runs"], 1)
        self.assertFalse(closed)

    def test_suspect_and_partial_do_not_count_missing(self):
        for flag in ("suspect", "partial"):
            out, closed = self.merge([L(1, missing_runs=1)], {self.key: {"ok": True, flag: True, "listings": []}})
            self.assertFalse(closed, flag)
            self.assertEqual(out[0]["missing_runs"], 1, flag)

    def test_suspect_threshold(self):
        self.assertTrue(lifecycle.is_suspect(100, 20))
        self.assertFalse(lifecycle.is_suspect(100, 40))
        self.assertFalse(lifecycle.is_suspect(5, 0))  # too small a board to judge
        self.assertFalse(lifecycle.is_suspect(None, 0))

    def test_deadline_closes(self):
        out, closed = self.merge([L(1, deadline="2026-12-31")], {self.key: {"ok": True, "listings": [L(1, deadline="2026-12-31")]}})
        self.assertEqual(len(closed), 1)
        self.assertFalse(out)

    def test_new_and_baseline(self):
        out, _ = self.merge([], {self.key: {"ok": True, "listings": [L(9)]}}, first_fetch_sources={self.key})
        self.assertTrue(out[0]["baseline"])
        out, _ = self.merge([], {self.key: {"ok": True, "listings": [L(9)]}})
        self.assertFalse(out[0]["baseline"])
        self.assertEqual(out[0]["first_seen"], self.now.isoformat(timespec="seconds"))

    def test_removed_source_closes_listings(self):
        out, closed = lifecycle.merge([L(1)], {}, self.now, self.cfg, set())
        self.assertEqual(len(closed), 1)

    def test_feed_sources_expire_after_45_days(self):
        old = L(1, first_seen="2026-10-01T00:00:00+00:00")
        out, closed = self.merge([old], {self.key: {"ok": True, "listings": [old]}}, time_limited_sources={self.key})
        self.assertEqual(len(closed), 1)
        out, closed = self.merge([old], {self.key: {"ok": True, "listings": [old]}})  # ATS: still listed = still open
        self.assertFalse(closed)

    def test_archive_purged_after_30_days(self):
        old = dict(L(1), status="closed", closed_at="2026-11-01T00:00:00+00:00")
        recent = dict(L(2), status="closed", closed_at="2026-12-25T00:00:00+00:00")
        arc = lifecycle.update_archive([old, recent], [], self.now, self.cfg, set())
        self.assertEqual([l["id"] for l in arc], [recent["id"]])


class TestVerify(unittest.TestCase):
    def test_company_name_in_text(self):
        self.assertTrue(fetch.verify("Palantir Technologies", ["Palantir builds software", "About Palantir"])[0])
        self.assertFalse(fetch.verify("Hive", ["Join us at Acme Corp"] * 10)[0])
        self.assertFalse(fetch.verify("Circle", ["our circles of trust"] * 5)[0])  # word boundary


class TestLocksAndAtomicWrite(unittest.TestCase):
    def test_run_lock_refuses_second_holder(self):
        with common.run_lock("unittest-x"):
            with self.assertRaises(common.LockBusy):
                with common.run_lock("unittest-x"):
                    pass
        with common.run_lock("unittest-x"):  # released afterwards
            pass

    def test_stale_lock_is_reclaimed(self):
        lk = common.FileLock("unittest-stale", wait=0, stale=0)
        lk.path.parent.mkdir(parents=True, exist_ok=True)
        lk.path.write_text("old")
        with lk:
            pass

    def test_atomic_write_leaves_no_temp_and_threads_take_turns(self):
        import tempfile
        import threading
        d = Path(tempfile.mkdtemp())
        target = d / "out.json"

        def w(i):
            for _ in range(20):
                common.save_json(target, {"writer": i, "pad": "x" * 5000})
        ts = [threading.Thread(target=w, args=(i,)) for i in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertIn(json.loads(target.read_text(encoding="utf-8"))["writer"], range(4))  # always a complete, valid file
        self.assertEqual([p.name for p in d.iterdir()], ["out.json"])


if __name__ == "__main__":
    unittest.main()
