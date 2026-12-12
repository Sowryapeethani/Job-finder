# Job Scout

Fetches internship and entry-level jobs every day, filters them by my preferences (location, salary,
years of experience, job type), ranks them against my profile, and shows the best matches.

**Status:** in development (Plan 1: core pipeline).


## Run it locally (Windows)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"

# 1. Create your private profile (never committed)
mkdir data\private
copy data\profile.sample.md data\private\profile.md     # then edit it

# 2. Fill in the preferences in config.yaml (write `any` for "no restriction")

# 3. Run
.venv\Scripts\python -m scout run            # real run, saves to data/state/jobs.db
.venv\Scripts\python -m scout run --dry-run  # try it without touching the database
.venv\Scripts\python -m pytest               # tests
```

Running twice in a row is safe: the second run reports `new=0`.
