# Job Scout

Fetches internship and entry-level jobs every day, filters them by my preferences (location, salary,
years of experience, job type), ranks them against my profile, and shows the best matches.

**Status:** in development (Plan 1: core pipeline).


## Run it locally (Windows)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,ml]"   # "ml" = meaning-based matching (PyTorch, large)

# 1. Create your private profile (never committed)
mkdir data\private
copy data\profile.sample.md data\private\profile.md     # then edit it

# 2. Fill in the preferences in config.yaml (write `any` for "no restriction")

# 3. Run
.venv\Scripts\python -m scout run            # real run, saves to data/state/jobs.db
.venv\Scripts\python -m scout run --dry-run  # try it without touching the database
.venv\Scripts\python -m scout run --rescore  # re-filter and re-score stored jobs (after changing config/profile)
.venv\Scripts\python -m scout run --no-embeddings  # keyword score only (no model)
.venv\Scripts\python -m pytest               # tests
```

Running twice in a row is safe: the second run reports `new=0`.


## Configuration reference (`config.yaml`)

Every setting lives in `config.yaml`. Blank = "not filled in yet", so the run stops and lists what is
missing. Write `any` to mean "no restriction". A job that does not state a value is never rejected
because of it (unless you list that field under `strict`); a job that does state it must match.

### `companies` (required)
Job boards to read. Each entry: `{name: <display name>, source: greenhouse, slug: <board slug>}`.
The slug is in the board URL, e.g. `https://boards.greenhouse.io/<slug>`. `source` can be `greenhouse` (slug = company board) or `simplify` (one entry = a whole list from SimplifyJobs on GitHub; slug = repo name, e.g. `Summer2027-Internships` or `New-Grad-Positions`; mostly US jobs, no descriptions).

### `preferences`
| Setting | Required | Allowed values | Example |
|---|---|---|---|
| `locations` | yes | list of place names, or `any` | `[Bangalore, Hyderabad]` |
| `remote_ok` | yes | `true` / `false` (remote jobs pass the `locations` check) | `true` |
| `min_salary` | yes | `{min_amount, currency, period}` or `any`. Period: `year`, `month`, `hour`. Only compared with jobs stating the same currency | `{min_amount: 30000, currency: INR, period: year}` |
| `max_yoe` | yes | whole number of years, or `any`. Compared with the years the job description states | `2` |
| `job_types` | yes | list of `internship`, `full_time`, `part_time`, `contract`, or `any` | `[internship, full_time]` |
| `countries` | no | list of country names (`India`, `USA`, `UK`...), or `any`. Also applies to remote jobs | `[India]` |
| `levels` | no | list of `entry`, `mid`, `specialist` (senior and above), or `any`. Judged from the job title; titles with no clear level are kept | `[entry, mid]` |
| `posted_within` | no | `any`, or how recent: `24h`, `3d`, `week`, `2 weeks`, `month`, `3months`, `year` (a number + h/d/w/months). Jobs with no posting date are kept | `week` |
| `strict` | no | list of fields a job must state: `job_type`, `level`, `country`, `location`, `salary`, `yoe`, `posted` | `[job_type]` |
| `company_blocklist` | no | list of company names to ignore | `[Acme]` |

### `scoring`
`w_keyword` / `w_embedding` (default 0.3 / 0.7): weights of the keyword score and the meaning-based score.
`min_score` (default 0.0): hide jobs below this score. `top_n` (default `all`): how many jobs to list, a number or `all`; the list is always best score first. `--top N` on the command line overrides it.

### Paths and housekeeping
`profile_path` (default `data/private/profile.md`), `db_path` (`data/state/jobs.db`),
`lock_path` (`data/state/run.lock`), `expire_after_days` (default 7).

### Your profile (`data/private/profile.md`)
Markdown with `## Summary`, `## Skills` (one skill per bullet, required), `## Projects`, `## Experience`,
`## Education`. See `data/profile.sample.md`. This file is never committed.

## Measuring match quality (eval)

Label a sample of jobs by hand, then compare keyword, meaning-based and hybrid scoring:

```powershell
.venv\Scripts\python -m scout eval sample   # writes data\private\eval\labels.csv
# open labels.csv: put 1 in the `relevant` column for jobs you would apply to, 0 for the rest
.venv\Scripts\python -m scout eval run      # precision@10 per method + the best keyword/meaning mix
```

The sample mixes the top jobs by each method with a few random ones, so the labels also cover jobs
no method likes. Labels and the saved sample stay in `data\private\eval` (not committed).

## Daily list and "why it fits" notes

Every run writes `data\state\latest.md` (plus a dated copy): all jobs that pass your filters, best
match first, and a short "why it fits" note on the top 5 (`notes_count`). Put `GEMINI_API_KEY=...` in
`.env` to have Gemini write the notes (only the job and the two closest profile sections are sent);
without a key, or if Gemini fails, a local note is used.

Run it every day with Windows Task Scheduler:

```powershell
.venv\Scripts\python -m scout schedule --time 08:00   # create the daily task
.venv\Scripts\python -m scout schedule --remove       # delete it
```

Optional `config.yaml` keys: `report_dir` (default `data/state`), `gemini_model`, `notes_count`.
