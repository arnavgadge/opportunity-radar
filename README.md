# Opportunity Radar

A personal website that lists **real, current** software internships and SDE jobs in India (plus programs later), so you open one page instead of 30 sites.
Data is pulled once a day from the public job-board APIs of about 150 companies (Greenhouse, Lever, Ashby, Workable, Recruitee, Workday, Amazon).
Every listing has an Apply button that opens the original posting. Closed or expired listings disappear. Nothing is mocked: with no data the site says "No listings yet."

Hosting is free: a GitHub Actions job refreshes the data every day and GitHub Pages serves the `web/` folder. No server, no database.
The full brief is in `CLAUDE.md`. Current status: Phases 1-3 done (Jobs, Internships, Programs, Sources tabs; Unstop enabled). More sources come in later phases.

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

## Troubleshooting
- **Page says "No listings yet."** Run `python scripts/fetch.py` first, and serve with `python -m http.server`, not by double-click.
- **Garbled characters in PowerShell:** the scripts force UTF-8; if it still looks wrong run `chcp 65001`.
- **`HTTP 429` on a Workday source:** Workday is rate limiting. The scripts back off and retry on their own; the source shows as `partial` and catches up on the next run.
- **Workflow fails at "Commit refreshed data":** you skipped step 3 part 3 (Read and write permissions).
- **A company is missing:** it may use its own careers site (no public API). See `discover_report.txt` -> NOT FOUND.
