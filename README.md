# Opportunity Radar

A personal site that lists real, current software internships, SDE jobs and programs for one student in India.
Data is fetched by scripts from official public job-board APIs; nothing is mocked. See `CLAUDE.md` for the full brief.

**Status: Phase 0 (foundation + live verification). There is no website yet.**

## Requirements
- Python 3.10+ (tested on 3.14). Only the standard library is used, nothing to `pip install`.
- Git.

## Commands (Windows PowerShell, run from the project folder `d:\SDE RADAR`)
```powershell
python --version                          # or: py --version
python scripts/check.py                   # one live request per provider; prints OK/FAIL with a real sample
python scripts/check.py --save-fixtures   # same, and saves real responses to tests/fixtures/
python scripts/discover.py --limit 20     # quick test on the first 20 companies
python scripts/discover.py                # full run (long: about 30 min for most providers; Workday is slower)
```
The commands are identical on the Linux GitHub Actions runner (use `python3` there if `python` is missing).
`discover.py` caches results in `.cache/discover.json`; if it is interrupted, run it again and it resumes.
Delete `.cache` to force a fresh run. Outputs: `sources.json`, `discover_report.txt`.

## Troubleshooting
- Garbled characters in the console: the scripts force UTF-8 output; if it still looks wrong run `chcp 65001`.
- `HTTP 429` in a result: the site is rate limiting. Wait a few minutes and run again; do not lower the delays.
