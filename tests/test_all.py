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
import dedupe  # noqa: E402
import fetch  # noqa: E402
import lifecycle  # noqa: E402
import rules  # noqa: E402
from providers import mailbox_alerts  # noqa: E402
import email_util  # noqa: E402
from providers import amazon, ashby, greenhouse, hackernews, himalayas, jooble, lever, programs, recruitee, remoteok, unstop, workable, workday, wwr  # noqa: E402
import programs as programs_script  # noqa: E402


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

    def test_title_filter_priority_roles(self):
        for t in ("Data Scientist II", "Applied Scientist", "Research Engineer, Vision"):
            self.assertTrue(rules.title_ok(t)[0], t)
        self.assertFalse(rules.title_ok("Staff Engineer, Core Infrastructure")[0])  # owner decision: not added
        self.assertFalse(rules.title_ok("Research Scientist Manager")[0])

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


class TestWorkdayDetailHandling(unittest.TestCase):
    """Transport is stubbed. Facets and posting shape come from the real captured fixture (tests/fixtures/workday.json);
    titles/locationsText/paths are edited to exercise the logic. The detail-response shape was observed live on 2027-01-01
    (NVIDIA job JR2031416: jobPostingInfo.{jobReqId,title,jobDescription,location,additionalLocations,startDate,externalUrl})."""
    REF = {"host": "t.wd5.myworkdayjobs.com", "tenant": "t", "site": "Site"}

    def setUp(self):
        import threading
        real = fx("workday")["response"]
        base = real["jobPostings"][0]
        mk = lambda n, loc: dict(base, title=f"Software Engineer {n}", locationsText=loc, externalPath=f"/job/x/Software-Engineer-{n}_JR{n}", bulletFields=[f"JR{n}"])
        self.list = dict(real, total=3, jobPostings=[mk(1, "India, Pune"), mk(2, "2 Locations"), mk(3, "3 Locations")])
        self.calls = []
        self.ctx = {"title_ok": lambda t: (True, ""), "is_india_text": lambda t: bool(rules.INDIA.search(t)), "cache": {},
                    "budget": {"left": 40, "refused": 0, "lock": threading.Lock()}, "need_verify": False}
        self.detail_status = 200
        self._orig = common.get_json
        common.get_json = self.stub

    def tearDown(self):
        common.get_json = self._orig

    def stub(self, url, body=None, retry_429=True):
        self.calls.append((url, retry_429))
        if body is not None:  # list call
            return (self.list_status, None, "HTML error page") if getattr(self, "list_status", 200) != 200 else (200, self.list, "")
        if self.detail_status != 200:
            return self.detail_status, None, "HTML error page (rate limited or blocked)"
        n = url.rsplit("_JR", 1)[-1]
        return 200, {"jobPostingInfo": {"jobReqId": f"JR{n}", "title": f"Software Engineer {n}", "jobDescription": "<p>Acme builds</p>",
                     "location": "India, Pune", "additionalLocations": ["US, CA"], "startDate": "2027-01-01",
                     "externalUrl": f"https://t.wd5.myworkdayjobs.com/Site/job/x/Software-Engineer-{n}_JR{n}", "country": {}}}, ""

    def test_refused_list_call_fails_the_source_without_retry_loop(self):
        self.list_status = 429
        with self.assertRaisesRegex(RuntimeError, "list call refused: HTTP 429"):
            workday.fetch(self.REF, self.ctx)
        self.assertTrue(all(r is False for _, r in self.calls))  # retry_429 switched off
        self.assertEqual(len(self.calls), 1)

    def test_refused_detail_calls_do_not_fail_source_and_unresolved_multi_location_is_held_back(self):
        self.detail_status = 429
        res = workday.fetch(self.REF, self.ctx)
        self.assertEqual([r["source_id"] for r in res["records"]], ["JR1"])  # single explicit India location: shown from list data
        self.assertEqual(res["records"][0]["description"], "")
        self.assertEqual(res["details_pending"], 2)  # "2 Locations" and "3 Locations" are held back, India never guessed
        detail_calls = [c for c in self.calls if "/jobs" not in c[0]]
        self.assertEqual(len(detail_calls), 2)  # stops after 2 refusals in a row: no hammering (3rd posting not tried)

    def test_successful_details_are_cached_and_resolve_locations(self):
        res = workday.fetch(self.REF, self.ctx)
        self.assertEqual(len(res["records"]), 3)
        self.assertEqual(res["details_pending"], 0)
        self.assertEqual(res["records"][1]["locations"], ["India, Pune", "US, CA"])
        self.assertEqual(len(self.ctx["cache"]), 3)
        self.calls.clear()
        workday.fetch(self.REF, self.ctx)  # second run: nothing new to fetch
        self.assertEqual([c for c in self.calls if "/jobs" not in c[0]], [])

    def test_new_detail_budget_is_respected(self):
        self.ctx["budget"]["left"] = 1
        res = workday.fetch(self.REF, self.ctx)
        self.assertEqual(len([c for c in self.calls if "/jobs" not in c[0]]), 1)
        self.assertEqual(res["details_pending"], 2)  # JR1 got the only call; JR2, JR3 ("N Locations") wait for a later run
        self.assertEqual(len(self.ctx["cache"]), 1)


class TestUnstop(unittest.TestCase):
    NOW = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
    SRC = {"provider": "unstop", "company": "Unstop"}

    def items(self, name):
        return fx(f"unstop_{name}")["response"]["data"]["data"]

    def test_internship_record_fields_come_from_the_source(self):
        recs = [unstop.to_record(x, "internship") for x in self.items("internships")]
        r = next(r for r in recs if r["title"].startswith("Sales & Business"))
        self.assertEqual(r["company"], "Next Art Creations")
        self.assertIn("New Delhi", r["locations"][0])
        self.assertEqual(r["stipend"], "8000-10000 INR monthly")
        self.assertTrue(r["deadline"].startswith("2027-01-14"))
        self.assertTrue(r["url"].startswith("https://unstop.com/internships/"))
        self.assertEqual(recs[1]["stipend"], "")  # source gave none: stays empty

    def normalise_all(self, online_counts):
        old = fetch.CFG["unstop"]["online_counts_as_india"]
        fetch.CFG["unstop"]["online_counts_as_india"] = online_counts
        try:
            out = []
            for x in self.items("internships"):
                r = unstop.to_record(x, "internship")
                r["title"] = "Software Developer Intern"  # title filter is tested elsewhere
                out.append(fetch.normalise(r, self.SRC, self.NOW, []))
            return [l for l in out if l]
        finally:
            fetch.CFG["unstop"]["online_counts_as_india"] = old

    def test_online_posts_are_dropped_when_switch_is_off(self):
        kept = self.normalise_all(False)
        self.assertEqual(len(kept), 1)  # only the New Delhi one
        self.assertEqual(kept[0]["type"], "internship")
        self.assertEqual(kept[0]["level"], "intern")
        self.assertEqual(kept[0]["company"], "Next Art Creations")
        self.assertEqual(kept[0]["id"].split("|")[:2], ["unstop", "Unstop"])  # source key stays stable for the lifecycle

    def test_online_posts_count_as_india_with_online_tag(self):
        kept = self.normalise_all(True)
        self.assertEqual(len(kept), 3)
        online = [l for l in kept if l["location"] == "Online"]
        self.assertEqual(len(online), 2)
        self.assertTrue(all("online" in l["tags"] and l["is_remote"] for l in online))

    def test_college_programs_are_excluded_by_pattern(self):
        cfg = fetch.CFG["unstop"]
        bad = unstop._rx(cfg["program_exclude_org"])
        for org in ("IIT Dharwad", "KIET deemed to Univeristy", "NMIMS Bangalore", "Dnyanvilas College of Engineering",
                    "Symbiosis Centre for Management and Human Resource Development (SCMHRD)"):
            self.assertTrue(bad.search(org), org)
        for org in ("Mockagent", "QuillAudits", "XEROX", "HDFC Bank", "Hackathon Raptors"):  # real hosts seen live
            self.assertFalse(bad.search(org), org)
        self.assertTrue(unstop._rx(cfg["program_exclude_title"]).search("Annual Tech Fest 2027"))

    def test_program_skips_title_filter_and_is_typed_program(self):
        recs = [unstop.to_record(x, "program") for x in self.items("hackathons")]
        l = fetch.normalise(recs[0], self.SRC, self.NOW, [])  # Tesseract-2027, IIT Dharwad, Dharwad India
        self.assertEqual(l["type"], "program")
        self.assertEqual(l["level"], "")
        self.assertEqual(l["stipend"], "")

    def test_expired_deadline_is_not_listed(self):
        r = unstop.to_record(self.items("hackathons")[0], "program")
        r["deadline"] = "2026-12-31T00:00:00+05:30"
        self.assertIsNone(fetch.normalise(r, self.SRC, self.NOW, []))

    def test_enabled_flag_controls_whether_source_is_fetched(self):
        orig = common.load_json
        try:
            for enabled in (True, False):
                def fake(name, default=None, enabled=enabled):
                    if name == "custom.json":
                        return {"sources": [{"company": "Unstop", "provider": "unstop", "ref": None, "confirmed": True, "enabled": enabled, "disabled_reason": "x"}]}
                    return orig(name, default)
                common.load_json = fake
                fetch.DISABLED.clear()
                sources, _ = fetch.load_sources()
                self.assertEqual(bool([s for s in sources if s["provider"] == "unstop"]), enabled)
                self.assertEqual(bool(fetch.DISABLED), not enabled)
        finally:
            common.load_json = orig
            fetch.DISABLED.clear()


class TestPrograms(unittest.TestCase):
    NOW = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)

    def test_programs_file_is_valid_and_every_entry_was_verified(self):
        data = common.load_json("programs.json")
        self.assertEqual(programs_script.validate(data), [])
        self.assertTrue(data["programs"])
        for p in data["programs"]:
            self.assertRegex(p["verified_on"], r"^\d{4}-\d\d-\d\d$")

    def test_validator_rejects_guessed_dates_and_unknown_status(self):
        bad = {"programs": [{"id": "x", "name": "X", "organizer": "o", "url": "https://x.org", "leads_to": "l", "eligibility": "e", "status": "maybe",
                             "status_basis": "b", "dates_text": "d", "source": "s", "verified_on": "2027-01-01", "evidence": "e", "deadline": "next spring"}]}
        errs = programs_script.validate(bad)
        self.assertTrue(any("bad status" in e for e in errs))
        self.assertTrue(any("never guessed" in e for e in errs))

    def test_provider_records_become_program_listings_without_india_or_title_filter(self):
        res = programs.fetch(None, {"today": datetime.date(2027, 1, 1)})
        src = {"provider": "programs", "company": "Curated"}
        listings = [fetch.normalise(r, src, self.NOW, []) for r in res["records"]]
        self.assertTrue(all(l for l in listings))
        self.assertTrue(all(l["type"] == "program" and l["level"] == "" for l in listings))
        kde = next(l for l in listings if l["title"] == "Season of KDE")
        self.assertEqual(kde["program_status"], "open")
        self.assertTrue(kde["deadline"].startswith("2027-01-14"))
        gsoc = next(l for l in listings if l["title"] == "Google Summer of Code")
        self.assertEqual(gsoc["deadline"], "")  # no date on the page: stays empty

    def test_passed_deadline_keeps_program_listed(self):
        res = programs.fetch(None, {"today": datetime.date(2027, 2, 1)})  # after Season of KDE's 2027-01-14 deadline
        kde = next(r for r in res["records"] if r["title"] == "Season of KDE")
        self.assertEqual(kde["deadline"], "")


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


NOW = datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)


def keep(mod, recs, name, company):
    src = {"provider": name, "company": company}
    rej = []
    return [l for l in (fetch.normalise(r, src, NOW, rej) for r in recs) if l], rej


class TestPhase4NoKeySources(unittest.TestCase):
    """Real captured responses (tests/fixtures/remoteok|wwr|himalayas|hn_*.json); only the network call is stubbed."""

    def stub_json(self, data_for):
        orig = common.get_json
        common.get_json = lambda url, body=None, retry_429=True: (200, data_for(url), "")
        self.addCleanup(setattr, common, "get_json", orig)

    def test_remoteok_worldwide_kept_us_only_dropped_and_text_repaired(self):
        self.stub_json(lambda url: fx("remoteok")["response"])
        recs = remoteok.fetch(None, {})["records"]
        self.assertEqual(len(recs), 2)  # the legal notice (element 0) is not a job
        self.assertNotIn("\u00e2\u0080", recs[0]["description"])  # UTF-8 mis-decoded as Latin-1 by the API is repaired
        ls, _ = keep(remoteok, recs, "remoteok", "Remote OK")
        self.assertEqual([l["location"] for l in ls], ["Worldwide"])
        self.assertTrue(ls[0]["url"].lower().startswith("https://remoteok.com/"))

    def test_wwr_splits_company_and_keeps_only_worldwide_regions(self):
        orig = common.http
        common.http = lambda url, *a, **k: (200, fx("wwr")["response"]["xml"])
        self.addCleanup(setattr, common, "http", orig)
        recs = wwr.fetch(None, {})["records"]
        self.assertEqual(recs[0]["company"], "Carrot")
        self.assertEqual(recs[0]["title"], "Software Engineer")
        ls, _ = keep(wwr, recs, "wwr", "We Work Remotely")
        self.assertEqual([l["title"] for l in ls], ["Software Engineer"])  # the 'USA Only' role is dropped
        self.assertNotIn("utm_", ls[0]["url"])
        self.assertRegex(ls[0]["posted"], r"^\d{4}-\d\d-\d\dT")

    def test_himalayas_india_and_worldwide_kept_keeps_application_link_and_expiry(self):
        self.stub_json(lambda url: fx("himalayas")["response"])
        recs = himalayas.fetch(None, {})["records"]
        self.assertEqual(len(recs), 3)  # same 3 jobs returned for every query: de-duplicated by guid
        titles = {r["title"] for r in recs}
        fixed = [dict(r, title="Software Engineer") for r in recs]
        ls, _ = keep(himalayas, fixed, "himalayas", "Himalayas")
        self.assertEqual(len(ls), 2, titles)  # India + worldwide pass, the other-countries-only one does not
        self.assertTrue(all("utm_source=api" in l["url"] for l in ls))  # applicationLink kept exactly (API terms)
        self.assertTrue(all(l["deadline"] for l in ls))  # from expiryDate

    def test_hackernews_latest_thread_india_post_kept_non_india_dropped(self):
        def data(url):
            return fx("hn_thread")["response"] if "author_whoishiring" in url else fx("hn_comments")["response"]
        self.stub_json(data)
        res = hackernews.fetch(None, {})
        self.assertEqual(len(res["records"]), 2)
        self.assertIn("Who is hiring", res["note"])
        recs = [dict(r, title=r["title"]) for r in res["records"]]
        ls, _ = keep(hackernews, recs, "hackernews", "Hacker News")
        self.assertEqual(len(ls), 1)
        self.assertEqual(ls[0]["type"], "post")
        self.assertTrue(ls[0]["url"].startswith("https://news.ycombinator.com/item?id="))
        self.assertLess(len(ls[0]["location"]), 40)  # a place, not the whole first line


class TestKeyedSources(unittest.TestCase):
    def setUp(self):
        self.env = __import__("os").environ.pop("JOOBLE_API_KEY", None)
        fetch.NOT_CONFIGURED.clear()

    def tearDown(self):
        import os
        if self.env is not None:
            os.environ["JOOBLE_API_KEY"] = self.env
        fetch.NOT_CONFIGURED.clear()

    def test_missing_key_means_not_configured_and_no_request(self):
        orig = common.http
        common.http = lambda *a, **k: self.fail("a request was made without a key")
        try:
            sources, _ = fetch.load_sources()
        finally:
            common.http = orig
        self.assertEqual(sorted(d["provider"] for d in fetch.NOT_CONFIGURED), ["email", "jooble"])  # email = the mailbox login check
        self.assertEqual(fetch.NOT_CONFIGURED[0]["missing"], ["JOOBLE_API_KEY"])
        self.assertFalse([s for s in sources if s["provider"] == "jooble"])

    def test_key_present_enables_the_source(self):
        import os
        os.environ["JOOBLE_API_KEY"] = "x"
        sources, _ = fetch.load_sources()
        self.assertIn("jooble", {s["provider"] for s in sources})

    def test_unbuilt_source_says_so_instead_of_guessing(self):
        with self.assertRaises(RuntimeError):
            jooble.fetch(None, {})


class TestSkippedSources(unittest.TestCase):
    def test_source_not_run_this_time_keeps_its_listings_untouched(self):
        prev = [{"id": "unstop|Unstop|1", "status": "open", "first_seen": "2026-12-30T00:00:00+00:00", "last_seen": "2026-12-30T00:00:00+00:00", "missing_runs": 0, "deadline": "", "baseline": True}]
        listings, closed = lifecycle.merge(prev, {}, NOW, fetch.CFG, {"unstop|Unstop"}, set())
        self.assertEqual([l["id"] for l in listings], ["unstop|Unstop|1"])
        self.assertEqual(listings[0]["status"], "open")
        self.assertEqual(listings[0]["missing_runs"], 0)
        self.assertFalse(closed)


def mk(id_, source, company, title, location, **kw):
    d = {"id": id_, "source": source, "type": "job", "status": "open", "company": company, "title": title, "location": location,
         "url": f"https://x.test/{id_}", "description": "", "requirements": "", "deadline": "", "first_seen": "2027-01-01", "alt_sources": []}
    d.update(kw)
    return d


class TestDedupe(unittest.TestCase):
    def test_same_company_title_city_merge_richest_wins_and_others_listed(self):
        a = mk("greenhouse|Acme|1", "greenhouse", "Acme Inc.", "Software Engineer", "Pune, India", description="x" * 3000, requirements="Python")
        b = mk("lever|Acme|2", "lever", "ACME", "Software  Engineer", "Pune")
        c = mk("lever|Acme|3", "lever", "Acme", "Software Engineer", "Bengaluru, India")
        out = dedupe.apply([b, a, c])
        self.assertIsNone(a.get("duplicate_of"))
        self.assertEqual(b["duplicate_of"], a["id"])
        self.assertNotIn("duplicate_of", c)  # different city is a different listing
        self.assertEqual([x["source"] for x in a["alt_sources"]], ["lever"])
        d2 = mk("lever|Acme|4", "lever", "Acme", "Software Engineer", "Bengaluru")
        dedupe.apply([c, d2])
        self.assertNotIn("duplicate_of", d2)  # same source twice (two requisitions) is not a cross-source duplicate
        dedupe.apply([b, a, c])
        self.assertEqual(len(out), 3)  # nothing is deleted, so the lifecycle still tracks every record

    def test_rerun_is_idempotent_and_feeds_with_credit_terms_never_merge(self):
        a = mk("greenhouse|Acme|1", "greenhouse", "Acme", "Backend Engineer", "Pune", description="d" * 900)
        h = mk("himalayas|Himalayas|9", "himalayas", "Acme", "Backend Engineer", "Pune")
        dedupe.apply([a, h]); dedupe.apply([a, h])
        self.assertNotIn("duplicate_of", h)
        self.assertEqual(a["alt_sources"], [])

    def test_closed_and_programs_are_left_alone(self):
        a = mk("a|1", "amazon", "Acme", "SDE", "Pune", description="d" * 900)
        b = mk("b|1", "lever", "Acme", "SDE", "Pune", status="closed")
        p1 = mk("p|1", "unstop", "Acme", "Hack", "Online", type="program")
        p2 = mk("p|2", "programs", "Acme", "Hack", "Online", type="program")
        dedupe.apply([a, b, p1, p2])
        self.assertTrue(all("duplicate_of" not in x for x in (a, b, p1, p2)))


class TestEmailFramework(unittest.TestCase):
    """Phase 6 Part A: the framework only. No sample emails exist yet, so no parser and no parsing test (no invented emails)."""
    names = ["Internshala", "Naukri", "Indeed", "Glassdoor", "Foundit", "Wellfound", "Instahyre", "Cutshort", "Hirist", "Shine"]

    def test_config_has_exactly_the_owner_senders_and_no_linkedin(self):
        self.assertEqual(sorted(fetch.CFG["email"]["senders"]), sorted(self.names))
        custom = json.loads((ROOT / "custom.json").read_text(encoding="utf-8"))["sources"]
        self.assertFalse(any("linkedin" in c["company"].lower() for c in custom if c["provider"] == "email"))

    def test_every_sender_is_off_until_a_parser_exists(self):
        custom = json.loads((ROOT / "custom.json").read_text(encoding="utf-8"))["sources"]
        em = {c["company"]: c for c in custom if c["provider"] == "email" and c["company"] != mailbox_alerts.LOGIN_CHECK}
        self.assertEqual(sorted(em), sorted(self.names))
        self.assertTrue(all(c["enabled"] is False and c["ref"] == c["company"] for c in em.values()))
        from email_parsers import PARSERS
        self.assertEqual(PARSERS, {})

    def test_no_address_or_no_parser_means_no_connection(self):
        import imaplib
        real = imaplib.IMAP4_SSL
        imaplib.IMAP4_SSL = lambda *a, **k: self.fail("must not connect")
        try:
            with self.assertRaisesRegex(RuntimeError, "no allowlisted sender address"):
                mailbox_alerts.fetch("Internshala", {})
            with self.assertRaisesRegex(RuntimeError, "no allowlisted sender address"):
                mailbox_alerts.fetch("NotASender", {})
        finally:
            imaplib.IMAP4_SSL = real

    def test_secrets_are_required_from_the_environment(self):
        self.assertEqual(mailbox_alerts.ENV, ["GMAIL_ADDRESS", "GMAIL_APP_PASSWORD"])

    def test_sender_must_match_exactly_not_as_a_substring(self):
        ok = ["alerts@sender.invalid"]
        self.assertTrue(email_util.sender_ok("Jobs <Alerts@Sender.invalid>", ok))
        self.assertFalse(email_util.sender_ok("x-alerts@sender.invalid", ok))
        self.assertFalse(email_util.sender_ok("alerts@sender.invalid.evil.test", ok))
        self.assertFalse(email_util.sender_ok("", ok))

    def test_personal_links_are_dropped_and_tracking_is_stripped(self):
        self.assertEqual(email_util.canonical_url("https://x.invalid/unsubscribe?t=1"), "")
        self.assertEqual(email_util.canonical_url("mailto:a@b.invalid"), "")
        self.assertEqual(email_util.canonical_url("https://x.invalid/job/9?utm_source=mail&id=9#top"), "https://x.invalid/job/9?id=9")

    def test_email_listings_expire_after_email_days_not_45(self):
        cfg, now = fetch.CFG, datetime.datetime(2027, 1, 1, tzinfo=datetime.timezone.utc)
        def l(i): return {"id": i, "status": "open", "first_seen": "2026-11-25T00:00:00+00:00", "last_seen": "2026-12-31T00:00:00+00:00", "missing_runs": 0, "deadline": ""}
        keep = {"ok": True, "listings": [l("email|Shine|1"), l("feed|X|1")]}
        out, closed = lifecycle.merge([l("email|Shine|1"), l("feed|X|1")], {"email|Shine": keep, "feed|X": keep}, now, cfg,
                                      {"email|Shine", "feed|X"}, set(), {"email|Shine", "feed|X"})
        self.assertEqual([c["id"] for c in closed], ["email|Shine|1"])  # 37 days old: past 30, inside 45

    def test_failed_login_raises_a_readable_error_without_leaking_secrets(self):
        import imaplib, os
        class Box:  # stands in for the IMAP server; the library call is the only thing faked
            def __init__(self, *a, **k): pass
            def login(self, u, p): raise imaplib.IMAP4.error(f"[AUTHENTICATIONFAILED] rejected {p} for {u}")
            def logout(self): pass
        real, env = imaplib.IMAP4_SSL, dict(os.environ)
        imaplib.IMAP4_SSL = Box
        os.environ.update(GMAIL_ADDRESS="who@sender.invalid", GMAIL_APP_PASSWORD="hunter2")
        try:
            with self.assertRaises(RuntimeError) as cm:
                mailbox_alerts.fetch(mailbox_alerts.LOGIN_CHECK, {})
        finally:
            imaplib.IMAP4_SSL = real
            os.environ.clear(); os.environ.update(env)
        self.assertIn("login failed", str(cm.exception))
        self.assertNotIn("hunter2", str(cm.exception))
        self.assertNotIn("who@sender.invalid", str(cm.exception))


if __name__ == "__main__":
    unittest.main()
