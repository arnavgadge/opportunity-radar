# Opportunity Radar

A personal website that lists **real, current** software internships and SDE jobs in India (plus programs later), so you open one page instead of 30 sites.
Data is pulled once a day from the public job-board APIs of about 150 companies (Greenhouse, Lever, Ashby, Workable, Recruitee, Workday, Amazon).
Every listing has an Apply button that opens the original posting. Closed or expired listings disappear. Nothing is mocked: with no data the site says "No listings yet."

Hosting is free: a GitHub Actions job refreshes the data every day and GitHub Pages serves the `web/` folder. No server, no database.
The full brief is in `CLAUDE.md`. Current status: Phases 1-5 built (Phase 5 waits for the first workflow run to be confirmed) (Jobs, Internships, Programs, Sources tabs; Unstop and four free feeds enabled; one keyed source, Jooble, is not configured).

## What you need
- Windows with **Python 3.10+** (check with `python --version`; the scripts use only the standard library, nothing to `pip install`)
- **Git**
- A GitHub account

All commands below are for **Windows PowerShell**, run from the project folder (`d:\SDE RADAR`). They also work on Linux/Mac (use `python3` if `python` is missing).

## 1. Run it on your computer
```powershell
cd "d:\SDE RADAR"
python scripts/fetch.py            # downloads listings (takes several minutes; Workday is slow on purpose)
python -m http.server 8000 --directory web
```
Open http://localhost:8000 in your browser. (Opening `index.html` by double-click will not work, because browsers block loading the JSON files from `file://`.)
Press Ctrl+C in the terminal to stop the server.

Other useful commands:
```powershell
python -m unittest discover -s tests          # unit tests (run on real captured responses)
python scripts/check.py                       # one live request per provider: OK/FAIL with a real sample
python scripts/fetch.py --only "greenhouse|Stripe"    # fetch a single source (partial run)
python scripts/discover.py                    # re-discover which platform each company uses (slow, resumable)
```
Every data file is written atomically (temp file, then rename) under a lock file in `.cache/locks/`, and each script refuses to start twice ("already running"; if a crash left a lock behind, delete the file it names).
`scripts/discover.py` writes `sources.json`. `scripts/fetch.py` only reads it, so you may run both at the same time. New Workday tenants found by a later discovery run are picked up by the next `fetch.py` run automatically.

## 2. Put it on GitHub (first time)
The repository is https://github.com/arnavgadge/opportunity-radar (public).
```powershell
git status
git push -u origin main         # only when you are ready: this publishes the code
```
## 3. Turn on GitHub Pages
1. Open the repository on github.com, then **Settings -> Pages**.
2. Under **Build and deployment -> Source**, choose **GitHub Actions**.
3. Under **Settings -> Actions -> General -> Workflow permissions**, choose **Read and write permissions** and save.

## 4. Run the workflow once
1. Open the **Actions** tab, choose **Update listings and deploy** in the left list.
2. Click **Run workflow -> Run workflow**.
3. Wait for both jobs (`build`, `deploy`) to turn green. The site address is shown in the `deploy` job and under Settings -> Pages
   (normally https://arnavgadge.github.io/opportunity-radar/).

After that it runs by itself every day at 06:00 IST. Each run commits the refreshed `web/data/*.json` files.
The `debug` artifact on each run has `rejected_titles.txt`: India job titles the filters rejected, so you can spot good jobs that were wrongly filtered out.

## Sources that are not used (and why)
- **SmartRecruiters**: robots.txt disallows all crawlers except LinkedInBot.
- **The Muse**: its public API now returns 404 everywhere.
- **Internshala**: its terms forbid "data mining, scraping, or similar data extraction methods", and robots.txt disallows `/api/`, every URL with a query string, and the search pages. Not permitted, so not built.
- **Unstop** is **enabled** (you checked its terms). It uses only `/api/public/opportunity/search-result`, at most once every 20 hours (`min_interval_hours` in `custom.json`), at least 1 s between requests, and links out only. Work-from-home/online posts count as India and carry an `online` tag; college and college-fest programs are dropped (patterns in `config.json` -> `unstop`).

## Which sources exist
Company boards (Greenhouse, Lever, Ashby, Workable, Recruitee, Workday, Amazon), Unstop, the curated `programs.json`, Remote OK, We Work Remotely, Himalayas and Hacker News "Who is hiring". Everything else was dropped or skipped, with reasons below.

## More sources (Phase 4)
Enabled, no key needed (each at most once every 20 hours):
- **Remote OK** (`https://remoteok.com/api`): robots.txt allows it; its API terms ask for a visible link back, so Apply goes to the remoteOK.com posting and the card shows the `remoteok` badge. Only roles saying worldwide/India pass.
- **We Work Remotely** (public RSS, programming category): the site's RSS page allows use with attribution (Apply goes to weworkremotely.com). Only "Anywhere in the World" regions pass.
- **Himalayas** (terms at https://himalayas.app/terms, section "Terms and Conditions for API Users"; the page footer and every card ("via Himalayas", Remote) credit it) (`https://himalayas.app/jobs/api/search?country=India`): robots.txt allows `/jobs/api`. Its API terms require: Apply uses the supplied `applicationLink` (kept unchanged, including `utm_source=api`), Himalayas is credited (`himalayas` badge), jobs are shown only on a site you operate, and expired jobs are removed (`expiryDate` becomes the deadline).
- **Hacker News "Ask HN: Who is hiring?"** (Algolia HN API, latest thread): each top-level comment is a `post`; the title is its first line, nothing else is parsed. Posts show under Jobs with a `post` badge. Kept only if the first line names India or says remote plus worldwide/anywhere/India.

Keyed source: **Jooble** stays "not configured" (env `JOOBLE_API_KEY`; put it in GitHub -> Settings -> Secrets and variables -> Actions, never in files or chat). Its API docs sit behind a Cloudflare challenge, so there is no real response to build a parser from; with a key present it fails with a clear message rather than guessing.

Not used: **Remotive** (robots.txt disallows `/api/*`), **Reddit** (robots.txt disallows everything), **Y Combinator Work at a Startup** (terms forbid scraping and data mining), **GeeksforGeeks** (terms forbid automated use, scrapers and data mining), **Naukri Code360** (bot-check interstitial; not bypassed), **ai-jobs.net** (now a JavaScript app with no public feed or API found). Dropped: **Adzuna** (paid) and **Careerjet** (its API needs an end user's IP and user agent on every call, which a scheduled job does not have). Skipped on purpose: **Freshersworld** and **TechGig** (terms unclear for an aggregator; may return through email alerts in Phase 6), **Apprenticeship India** (about 63,000 mostly trade roles, search returned nothing for software terms), and the **ISRO / DRDO / BARC / C-DAC / NIELIT** pages (free-form notices and PDFs). Their official pages are plain links in the "Check these manually" box instead.

## Programs (Phase 3)
`programs.json` is the curated, human-maintained list (19 verified programs). Every entry records the official URL, what it leads to, eligibility and status, **only** when the page or an API showed it; otherwise it says "Check official page". Programs that could not be opened are listed under `unverified` (not shown on the site). Check the file and re-open the pages with:
```powershell
python scripts/programs.py              # schema check
python scripts/programs.py --check-live # re-open every official page (robots.txt respected)
```

## How it works (short)
| Piece | Where |
|---|---|
| Filters (India cities, title include/exclude, levels, tags, expiry) | `config.json` (edit this, not the code) |
| Which company uses which job platform | `sources.json` (generated), `custom.json` (hand-added) |
| Fetch + lifecycle rules | `scripts/fetch.py`, `scripts/lifecycle.py` |
| One file per job platform | `scripts/providers/` |
| The website | `web/index.html`, `web/app.js`, `web/style.css` |
| Generated data | `web/data/listings.json`, `archive.json`, `status.json` |

Rules of the game: a listing closes when its deadline passes or when it is missing from its source on 2 successful runs in a row.
If a source fails, its old listings stay (marked stale) and the Sources tab shows the real error. Closed listings are kept in `archive.json` for 30 days.
Saved/Applied marks live only in your browser (localStorage).

## De-duplication, chips, failures (Phase 5)
- **Cross-source duplicates** (same normalised company + title + city on different sites) keep the richest record visible; the others stay in `listings.json` with `duplicate_of` (so they never reappear as NEW) and appear as "Also listed on" under the visible card (`alt_sources`). Himalayas, Remote OK, We Work Remotely and Hacker News posts never merge, because their terms require their own Apply link and credit. Two openings for the same title and city on one site are treated as separate requisitions.
- **Quick chips** for the priorities (AI/ML, Full-stack, Backend, Python, C++, Open source) are always shown first.
- **Failures are noticeable:** each run writes a summary and `::warning::` annotations for failing or suspect sources on the Actions run page; the site header says "(N failing)" and the Sources tab shows each error. GitHub also emails you when a run fails outright.
- Mobile layout was checked at 375 px in a real browser; tabs are keyboard operable (arrow keys).

## First run and the 20-hour guard
Sources marked `min_interval_hours` in `custom.json` (Unstop and the four feeds) are skipped by `fetch.py` if they succeeded less than 20 hours ago, and a skipped or failed source keeps its previous listings (failed ones are marked stale). The **Run workflow** button passes `--force`, so the first deploy never skips a source; the daily schedule keeps the guard. Per-source failures (including Workday 429s) never fail the workflow: they show on the Sources tab and the run still deploys.

## Troubleshooting
- **Page says "No listings yet."** Run `python scripts/fetch.py` first, and serve with `python -m http.server`, not by double-click.
- **Garbled characters in PowerShell:** the scripts force UTF-8; if it still looks wrong run `chcp 65001`.
- **`HTTP 429` on a Workday source:** Workday is rate limiting. The scripts back off and retry on their own; the source shows as `partial` and catches up on the next run.
- **Workflow fails at "Commit refreshed data":** you skipped step 3 part 3 (Read and write permissions).
- **A company is missing:** it may use its own careers site (no public API). See `discover_report.txt` -> NOT FOUND.

## Email alerts (Phase 6, Part A: framework only)

Built but switched off: there are no parsers yet, so **no mailbox is ever contacted**. The Sources tab shows the ten senders
(Internshala, Naukri incl. Naukri Campus, Indeed, Glassdoor, Foundit, Wellfound, Instahyre, Cutshort, Hirist, Shine) as
"disabled: no parser yet". LinkedIn is not an email source; it is a plain "check manually" link.

How it will work once a sender is enabled: an alerts-only Gmail is read over IMAP (read-only, nothing marked read) with the
GitHub Secrets `GMAIL_ADDRESS` and `GMAIL_APP_PASSWORD`. Only messages whose From address exactly matches an address listed for that sender in
`config.json` (`email.senders`) are read. Each parser (`scripts/email_parsers/`) must be written against real sample emails in
`tests/fixtures/emails/`, and returns title, company, location and a link only. Links are stripped of tracking parameters and
unsubscribe/preference/mailto links are never stored. Email listings have no requirements or deadline ("Open for details") and expire after 30 days.
If a parser fails on every email of a sender, that sender shows as failed with the real error.

The "Mailbox login check" row on the Sources tab logs in read-only and reads nothing. If the secrets are wrong it shows "failed" with the
(secret-scrubbed) reason; the workflow itself still succeeds. Without the secrets it shows "not configured".
