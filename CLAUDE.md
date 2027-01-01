# Opportunity Radar: project brief for Claude Code

Working name; the owner may rename it. Read this whole file before doing anything.
Do ONLY the phase the owner tells you to start. At the end of a phase, stop and send the phase report (format at the bottom).

## 1. What we are building
A personal website for one student in India (Pune) that lists REAL, CURRENT software internships, SDE jobs and
opportunity programs, so he opens one page instead of 30 sites. Each listing shows the key details and requirements
and has an Apply button that opens the ORIGINAL posting. Data refreshes automatically every day; closed or expired
listings disappear. Hosting is free: GitHub Actions (scheduled) + GitHub Pages. No backend, no database.

Owner's priorities (use for quick-filter chips and ordering, never to hide things): AI/ML, full-stack (MERN), backend,
Python, C++, and open-source programs such as GSoC.

## 2. Non-negotiable rules
1. **Real data only.** No mock, sample, placeholder or "example" listings anywhere: not in the UI, not in shipped data files,
   not in the README screenshots. `web/*.json` data files are produced only by the scripts. With no data the UI says "No listings yet."
2. **Look before you code.** Never write a parser from memory of an API's shape. Call the live endpoint, inspect the real
   response, then write the code. Endpoint URLs in this file are from memory and must be verified live.
3. **Fixtures must be real.** Tests may use responses captured from live calls, saved under `tests/fixtures/` with the URL
   and capture date. Never invent a fixture.
4. **If a source is dead, blocked, changed or not permitted, say so and drop or adapt it.** Never fake its data.
5. **Allowed access:** official public APIs and feeds, RSS, public JSON or HTML pages whose robots.txt and terms permit it,
   and (Phase 6 only) the owner's own alert emails. **Forbidden:** scraping LinkedIn, Naukri, Indeed, Glassdoor, Wellfound,
   Foundit, Shine, Instahyre, Cutshort, Hirist, Instagram, X, Telegram, WhatsApp or Discord; bypassing logins, CAPTCHAs or
   bot detection; rotating proxies; spoofed browser user agents. If a source would need any of that, stop and tell the owner.
6. **Be polite:** identifiable User-Agent (`opportunity-radar/1.0 (personal project)`), at least 1 s between requests to the
   same host, retry once, cache what rarely changes (job descriptions you already have).
7. **Secrets** (API keys, app passwords) live only in environment variables / GitHub Secrets. Never commit, print or log them.
   Never ask the owner to paste secrets into chat.
8. **Link out only.** Show title, company, location, dates, requirements and a short summary. The Apply button goes to the
   original posting. Strip tracking parameters and personal tokens from every URL before storing it.
9. **Failures are visible.** A failing source appears on the Sources tab with the real error. Its previous listings stay but are
   marked stale. Never silently drop a source and never fill a gap with invented data.
10. **Simple stack:** Python 3.10+ standard library for scripts where practical; the site is static HTML/CSS/JS with no build
    step and no CDN dependencies. Works opened from a local web server with nothing installed.
11. **Scope discipline:** no extra features, no next-phase work. Anything ambiguous → ask the owner (see section 9).

## 3. Repository layout
```
CLAUDE.md                  this file
README.md                  exact setup commands for a beginner (Mac), deploy steps, troubleshooting
companies.txt              company names from github.com/liquidslr/leetcode-company-wise-problems (folder names; skip README)
config.json                title include/exclude rules, India location rules, level rules, expiry settings
sources.json               auto-discovered company -> provider mappings (generated)
custom.json                hand-added sources (Amazon, extra Workday tenants, etc.)
programs.json              curated programs list (Phase 3)
scripts/discover.py        finds which job platform each company uses
scripts/fetch.py           runs all fetchers, merges, applies lifecycle rules, writes web/ data
scripts/check.py           real one-request smoke test per provider, prints OK/FAIL with a real sample
scripts/providers/*.py     one module per provider/source (keep fetch.py small)
tests/                     unit tests + tests/fixtures/ (real captured responses only)
web/index.html             the site (single page, tabs)
web/data/listings.json     generated
web/data/archive.json      generated: closed listings kept 30 days
web/data/status.json       generated: per-source health
.github/workflows/update.yml   daily schedule + deploy to Pages
```

## 4. Data model (every listing, from any source)
`id` (stable: source|company|source_id), `type` (`internship` | `job` | `program` | `post`), `title`, `company`, `location`,
`is_remote`, `url` (clean apply link), `source` (e.g. greenhouse, internshala), `posted` (ISO or empty), `deadline` (ISO or empty),
`stipend`, `duration` (only if the source gives them), `level` (intern/entry/mid/senior), `tags` (ai-ml, fullstack, backend, ...),
`requirements` (text), `description` (text, capped ~9000 chars), `first_seen`, `last_seen`, `missing_runs`, `status`
(`open` | `stale` | `closed`), `alt_sources` (other sites showing the same listing).
Never put a value in a field the source did not provide. Empty means empty.

## 5. Lifecycle rules
- `deadline` earlier than today → `closed`.
- API/ATS sources: absent from the source on 2 consecutive SUCCESSFUL runs → `closed` (1 miss does nothing).
- No deadline and no signal: hide after 45 days from `first_seen`. (Email-sourced: 30 days.)
- Sanity guard: if a source's listing count drops by more than 70% versus the last good run, treat the run as suspect: keep old
  listings, mark the source as "suspect" on the Sources tab, do not count missing_runs.
- Closed listings move to `archive.json` for 30 days, then are purged. The UI hides them by default.
- "NEW" badge = first seen in the last 48 hours. On the very first run nothing is NEW.
- Dedupe across sources by normalized company + title + city. Keep the record with the richest data (description, deadline,
  requirements) and list the others in `alt_sources`.

## 6. Filters and classification (keep in config.json, not hard-coded)
- **India only:** location matches India or a major Indian city (Bengaluru/Bangalore, Hyderabad, Pune, Mumbai, Navi Mumbai, Thane,
  Delhi, Gurgaon/Gurugram, Noida, Chennai, Kolkata, Ahmedabad, Kochi, Coimbatore, Indore, Jaipur, Chandigarh, Mohali, Bhubaneswar,
  Trivandrum, Nagpur, Nashik, Lucknow, Vadodara, Mysuru, Visakhapatnam, Surat). Use word boundaries so "Indianapolis" never matches.
  Remote roles are kept only if the posting says India or worldwide is allowed. Workday's "N Locations" must be resolved from the
  detail call before deciding.
- **Title include:** software engineer/developer, SDE, SWE, backend, frontend, full-stack, member of technical staff (MTS/SMTS),
  ML/AI/data engineer, developer, and software/engineering intern variants.
- **Title exclude:** manager, director, VP, head of, recruiter, sales, marketing, hardware, mechanical, electrical, civil, support
  engineer, solutions engineer, sales engineer, technician, QA/test engineer, network engineer, site reliability.
- **type = internship** if the title says intern/internship/trainee/apprentice, or the source only lists internships.
- **level:** intern / entry (new grad, graduate, associate, junior, SDE 1/I, early career) / mid / senior (senior, staff, lead, principal, SDE 3+).
- These rules will miss edge cases. Log the titles rejected by the filters in a debug file so the owner can review false negatives.

## 7. The site (web/index.html)
Tabs: **Internships**, **Jobs**, **Programs**, **Sources**. A small "Check these manually" box at the bottom with three links only:
National Career Service (ncs.gov.in), the AICTE internship portal, the PM Internship Scheme (verify each URL live).
- Cards collapsed by default: title, company, location, posted/deadline, badges (NEW, closing soon, level, source). Expanded: requirements
  first, then description, then the Apply button (opens original in a new tab, rel=noopener).
- Filters: search (title + text), company, location, level, tags, "New in 48h", "Closing soon (7 days)". Remember filters in
  localStorage inside try/catch (must work if storage is blocked).
- Saved / Applied markers per listing, stored in localStorage (per browser only; say so in the UI).
- Header shows "updated X ago" and counts. Sources tab shows each source's last success, listing count, and error if any.
- Mobile-first responsive, light and dark mode, keyboard accessible, no layout shift, handles thousands of listings (paginate or lazy render).
- Render untrusted text with textContent only, never innerHTML.

## 8. Phases

### Phase 0: Foundation and live verification (no UI)
1. Scaffold the repo per section 3. If the owner has an older `sde-radar.zip`, reuse its ideas/code but re-verify everything live.
2. Build `companies.txt` by cloning the LeetCode company-wise repo and listing folder names (about 470).
3. Candidate providers to check live, one real request each: Greenhouse `boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true`,
   Lever `api.lever.co/v0/postings/{slug}?mode=json`, Ashby `api.ashbyhq.com/posting-api/job-board/{slug}`,
   SmartRecruiters `api.smartrecruiters.com/v1/companies/{id}/postings`, Workday `POST https://{host}/wday/cxs/{tenant}/{site}/jobs`,
   Workable, Recruitee, Amazon `amazon.jobs/en/search.json`. Report which really work today and what their real responses look like.
4. `discover.py`: guess slugs from company names, and confirm the board belongs to that company (Greenhouse returns a board name;
   Lever/Ashby cannot be confirmed, so list them for the owner's spot-check). For Workday, detect host/tenant/site from the company's
   careers page. Output `sources.json` and `discover_report.txt` (found per provider, spot-check list, NOT FOUND list).
5. `check.py`: one real request per provider, prints OK/FAIL, record count and a real sample title.
**Done when:** check.py runs against live endpoints, the coverage report shows real numbers, fixtures are saved, and you have listed which
providers failed and why. Do not build the UI yet.

### Phase 1: Company openings (Jobs + Internships tabs)
Implement fetchers only for providers that passed Phase 0; apply sections 4-6; write listings/archive/status files; build the full UI
from section 7 (Programs tab can say "coming soon" only if the owner hasn't asked for it yet; no fake entries); write the GitHub Actions
workflow (daily cron, run fetch, commit data, deploy Pages); write README with exact beginner steps.
**Done when:** running `python3 scripts/fetch.py` then serving `web/` shows real listings; unit tests on real fixtures pass; the
workflow file is ready and the README explains repo creation, enabling Pages, and running the workflow once.

### Phase 2: Internshala and Unstop
First read each site's robots.txt and terms and report what is permitted. Look for the public JSON the page itself loads; otherwise parse
public HTML. If neither is permitted, stop and ask. Capture deadline, stipend, duration, skills, apply link. Include company
programs/hackathons hosted on Unstop (e.g. Flipkart GRiD, Walmart Sparkathon, Amazon ML Challenge, Myntra HackerRamp, Adobe India
Hackathon, Barclays Hack-o-Hire) as `type=program` with their real deadlines. Filter to software/tech and India-eligible.
**Done when:** real listings from both appear with deadlines, expiry works, fragile-parsing risks are documented.

### Phase 3: Programs tab
Create `programs.json` (curated, human-maintained) for: Google Summer of Code, MLH Fellowship, Outreachy, LFX Mentorship, Summer of Bitcoin,
Season of KDE, JPMorgan Code for Good, Morgan Stanley Code to Give, Barclays Hack-o-Hire, Flipkart GRiD, Walmart Sparkathon, Myntra HackerRamp,
Amazon ML Challenge / ML Summer School, Adobe India Hackathon, TCS CodeVita, Infosys HackWithInfy, Microsoft Engage, Microsoft Imagine Cup,
Google Solution Challenge, Intel Unnati, Smart India Hackathon, ICPC, Meta Hacker Cup, Kaggle competitions, and CodeChef/HackerEarth/HackerRank
hiring challenges. For EACH: open the official page live; record official URL, what it leads to, eligibility, and status (open / upcoming /
closed / unknown) only if the page or an API shows it. Drop programs that no longer exist (e.g. Google Kick Start/Code Jam are gone). Never
guess dates: if no live source gives a date, show "Check official page". Where a program is listed on Unstop or Devfolio, pull the live dates.
**Done when:** every program in the file was verified live on the capture date, dead ones are removed and listed in the report.

### Phase 4: More sources (verify each; drop what is fragile or not permitted)
- APIs with free keys (read from env): Adzuna (country India), Jooble, Careerjet.
- Feeds: Remotive, Remote OK, We Work Remotely RSS, Himalayas (keep only roles open to India/worldwide), ai-jobs.net, Hacker News
  "Who is hiring" (Algolia API, latest thread), Reddit RSS for r/developersIndia and r/cscareerquestionsIN (hiring-style posts only,
  `type=post`, link to the post, no invented parsing).
- Public career pages: YC Work at a Startup, Freshersworld, TechGig, GeeksforGeeks jobs, Naukri Code360 jobs, Apprenticeship India, and PSU/government
  pages (ISRO, DRDO, BARC, C-DAC, NIELIT) for project-intern / trainee postings.
Check robots.txt/terms for each HTML source first. Report per source: works / fragile / not permitted.
**Done when:** each kept source shows real listings on the Sources tab and the rest are documented as dropped with a reason.

### Phase 5: Merge, polish, harden
Cross-source dedupe and `alt_sources`; quick-filter chips for owner priorities; performance with thousands of listings; accessibility pass;
mobile pass (test at 375px width with a real browser screenshot); README final; workflow failure visibility (a failed run must be noticeable);
unit tests for lifecycle, India filter (include "Indianapolis" and "Punta Gorda" as negative cases) and dedupe; final live run of the whole pipeline.
**Done when:** a full live run produces the site, all tests pass, and the report lists every source's real status.

### Phase 6: Email alerts (DO NOT START until the owner says so and provides sample emails)
Read alert emails from an alerts-only Gmail over IMAP using an App Password from GitHub Secrets. Read only the allowlisted sender addresses.
Write one parser per sender against REAL sample emails (personal data removed) saved in `tests/fixtures/emails/`. Extract title, company,
location, link only. Canonicalize and strip tracking params; never store or publish unsubscribe or personal links. Email-sourced listings have
no requirements/deadline, show "Open for details", and expire after 30 days. Merge with other sources via section 5. If a parser fails, show that
sender as failed on the Sources tab.

## 9. Ask the owner before deciding
- Repo name and public vs private (Pages on a private repo may need a paid plan; check and say so).
- Whether to enable The Muse API as a fallback for companies with no public job board (its data can lag the company's own site).
- Refresh cadence (default: daily; the owner originally said every 3-4 days).
- Any source whose terms or robots.txt are unclear.

## 10. Phase report (send this at the end of every phase)
1. What works: list each source with REAL numbers (listings fetched, listings kept after filters).
2. What failed or was dropped, with the real error or reason.
3. Assumptions you made and anything unverified.
4. How to run/verify it (exact commands).
5. What the next phase needs from the owner.
Then stop and wait.
