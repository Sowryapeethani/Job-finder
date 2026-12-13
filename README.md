# Job Scout

[![CI](https://github.com/Sowryapeethani/Job-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Sowryapeethani/Job-finder/actions/workflows/ci.yml)

A daily job scout. It downloads internship and entry-level openings, drops the ones that break my
preferences (location, country, salary, experience, job type, seniority, how recently posted),
ranks the rest against my own profile with a keyword score **and** a meaning-based (embedding)
score, and writes a ranked list with a short "why it fits" note on the best five.

Built as a portfolio project: small, tested (200+ tests), no paid services, and honest about what
it can and cannot tell.

## How it works

```mermaid
flowchart LR
    A[Greenhouse boards<br/>Simplify GitHub lists] --> B[Fetch once a day<br/>cache + dedupe in SQLite]
    B --> C[Extract job type,<br/>salary, years, level]
    C --> D{Preference<br/>filters}
    D -- rejected, with reason --> X[(stored as filtered)]
    D -- passed --> E[Keyword score<br/>skills in the text]
    D -- passed --> F[Meaning score<br/>local bge-small embeddings]
    E --> G[Hybrid score]
    F --> G
    G --> H[latest.md<br/>all jobs, best first]
    G --> I[Top 5: why it fits<br/>Gemini, local fallback]
    I --> H
```

Design choices worth knowing:

- **A job that does not state a field is not judged on it.** A posting with no salary is not thrown
  away for "failing" a salary filter. A field I list under `strict` flips this for that field.
- **Meaning-based matching runs on my machine** (`BAAI/bge-small-en-v1.5`), so my profile is not sent
  anywhere to rank jobs. Only the top 5 notes can use Gemini, and then only the job text and the two
  closest profile sections are sent.
- **Every filter explains itself.** A rejected job keeps its reason (`salary below minimum`,
  `country not stated`, ...).
- **Failures are loud and small.** One source failing never stops the others; a second run cannot
  start while one is running (lock file with stale-lock detection); the database is written through a
  temporary copy and swapped in atomically, so a sync tool such as OneDrive never sees a half-written file.
- **No scraping of LinkedIn or Indeed.** Only public job-board APIs and public GitHub lists, fetched
  once a day.

## Run it locally (Windows)

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,ml]"   # "ml" = meaning-based matching (PyTorch, large)

# 1. Create your private profile (never committed)
mkdir data\private
copy data\profile.sample.md data\private\profile.md     # then edit it

# 2. Fill in the preferences in config.yaml (write `any` for "no restriction")

# 3. Optional: Gemini notes. Put GEMINI_API_KEY=... in a file named .env (never committed)

# 4. Run
.venv\Scripts\python -m scout run            # real run: saves to data/state/jobs.db, writes latest.md
.venv\Scripts\python -m scout run --dry-run  # try it without touching the database
.venv\Scripts\python -m scout run --rescore  # re-filter and re-score stored jobs (after changing config/profile)
.venv\Scripts\python -m scout run --no-embeddings  # keyword score only (no model)
.venv\Scripts\python -m pytest               # tests
```

Running twice in a row is safe: the second run reports `new=0`.

Exit codes: `0` ok, `1` nothing could be loaded, `2` config or profile problem (the message says
what to fix), `3` another run is in progress.

## Configuration reference (`config.yaml`)

Every setting lives in `config.yaml`. Blank = "not filled in yet", so the run stops and lists what is
missing. Write `any` to mean "no restriction". A job that does not state a value is never rejected
because of it (unless you list that field under `strict`); a job that does state it must match.

### `companies` (required)
Job sources to read. Each entry: `{name: <display name>, source: <greenhouse|simplify>, slug: <slug>}`.
For Greenhouse the slug is in the board URL, e.g. `https://boards.greenhouse.io/<slug>`. `source` can be `greenhouse` (slug = company board) or `simplify` (one entry = a whole list from SimplifyJobs on GitHub; slug = repo name, e.g. `Summer2027-Internships` or `New-Grad-Positions`; mostly US jobs, no descriptions).

### `preferences`
| Setting | Required | Allowed values | Example |
|---|---|---|---|
| `locations` | yes | list of place names, or `any` | `[Bangalore, Hyderabad]` |
| `remote_ok` | yes | `true` / `false` (remote jobs pass the `locations` check) | `true` |
| `min_salary` | yes | `{min_amount, currency, period}` or `any`. Period: `year`, `month`, `hour`. Only compared with jobs stating the same currency | `{min_amount: 30000, currency: INR, period: year}` |
| `max_yoe` | yes | whole number of years, or `any`. Compared with the years the job description states | `2` |
| `job_types` | yes | list of `internship`, `full_time`, `part_time`, `contract`, or `any` | `[internship, full_time]` |
| `countries` | no | list of country names (`India`, `USA`, `UK`...), or `any`. Also applies to remote jobs | `[India]` |
| `levels` | no | list of `entry`, `mid`, `specialist` (senior and above), or `any`. Judged from the job title (`SDE 1`/`MTS 1` = entry, `2` = mid, `3`+ = specialist); titles with no clear level are kept | `[entry, mid]` |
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

**First result (35 labelled jobs, 10 relevant, so chance is about 0.29):**

| Method | precision@10 | average precision |
|---|---|---|
| keyword only | 0.00 | 0.20 |
| meaning only | 0.20 | 0.33 |
| hybrid (0.3 keyword / 0.7 meaning) | 0.10 | 0.24 |

Honest reading: with this few labels none of the methods clearly beats chance, and the labels were
driven by seniority and job type, which the filters (not the score) are meant to handle. The score
should be re-measured on a larger label set before its weights are trusted.

## Daily list and "why it fits" notes

Every run writes `data\state\latest.md` (plus a dated copy): all jobs that pass your filters, best
match first, and a short "why it fits" note on the top 5 (`notes_count`). Put `GEMINI_API_KEY=...` in
`.env` to have Gemini write the notes; without a key, or if Gemini fails, a local note is used (it
says which one wrote it).

Run it every day with Windows Task Scheduler (it catches up if the PC was off at the time):

```powershell
.venv\Scripts\python -m scout schedule --time 08:00   # create the daily task
.venv\Scripts\python -m scout schedule --remove       # delete it
```

Output of the scheduled run goes to `data\state\last-run.log`.
Optional `config.yaml` keys: `report_dir` (default `data/state`), `gemini_model`, `notes_count`.

## Project layout

| Path | What it does |
|---|---|
| `src/scout/sources/` | One module per source: `greenhouse.py`, `simplify.py` (shared HTTP + retry in `base.py`) |
| `extract.py`, `titles.py`, `countries.py` | Pull job type, salary, years, seniority and country out of the text |
| `filters.py` | The preference filters, each returning a reason when it rejects |
| `matching.py`, `embeddings.py` | Keyword score, meaning score, hybrid score |
| `notes.py`, `report.py` | "Why it fits" notes and the daily Markdown list |
| `eval.py` | Labelling sheet, precision@k, weight search |
| `db.py`, `workcopy.py`, `runlock.py` | SQLite storage, atomic database swap, run lock |
| `schedule.py` | Windows Task Scheduler entry |
| `tests/` | pytest suite; web calls are faked, so tests run offline |

## Known limits

- Many postings state no salary or years of experience, so those filters often have nothing to judge.
- Seniority comes from title words only; a plain "Member of Technical Staff" or "Software Engineer"
  stays "level: not clear" and is left for the reader to judge.
- The Simplify lists are mostly US jobs and have no descriptions.
- Roles outside engineering can still rank on meaning alone (there is deliberately no role-type filter).
- The 0.3 / 0.7 weights and the similarity stretch are starting guesses until the eval has enough labels.
- It runs on one Windows PC; the PC must be on at some point in the day.
