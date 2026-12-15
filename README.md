# Job Scout

[![CI](https://github.com/Sowryapeethani/Job-finder/actions/workflows/ci.yml/badge.svg)](https://github.com/Sowryapeethani/Job-finder/actions/workflows/ci.yml)

Job Scout downloads job postings once a day, drops the ones that break your preferences, and ranks the rest against your own profile. It writes the result to a Markdown file and adds a short note on why each of the top jobs fits. You choose the job types, levels, places, salary and other limits in one config file, so it works for any role. It can run every day through Windows Task Scheduler.

Every source is free and public (Greenhouse job boards and the SimplifyJobs lists on GitHub), so nothing needs a paid account. The Gemini key is optional.

## What a run does

1. Fetches postings from the sources in `config.yaml` and saves them in a SQLite file. A job fetched twice is stored once, and a job that disappears from its board expires after a week.
2. Reads the job type, salary, years of experience, seniority and country out of each posting's text.
3. Applies your filters. A rejected job keeps the reason it was rejected.
4. Scores what is left in two ways. The keyword score counts how many of your skills appear in the posting. The meaning score compares the posting with your profile using a small embedding model that runs on your machine. The two are mixed, 30% keyword and 70% meaning by default.
5. Writes `data/state/latest.md` with every remaining job, best first, plus a note on the top jobs.

```mermaid
flowchart LR
    A[Greenhouse boards<br/>Simplify GitHub lists] --> B[Fetch once a day<br/>store in SQLite]
    B --> C[Extract job type,<br/>salary, years, level]
    C --> D{Preference<br/>filters}
    D -- rejected, with reason --> X[(stored as filtered)]
    D -- passed --> E[Keyword score]
    D -- passed --> F[Meaning score<br/>local bge-small]
    E --> G[Hybrid score]
    F --> G
    G --> H[latest.md<br/>all jobs, best first]
    G --> I[Top 5 notes<br/>Gemini or local]
    I --> H
```

## Choices I made

A posting that says nothing about a field is not rejected for it. Many postings give no salary or required years, and filtering them out would leave almost nothing. To make a field required, list it under `strict`.

Ranking runs locally with `BAAI/bge-small-en-v1.5`, so your profile stays on your machine. Gemini only sees the job text and the two profile sections closest to it, and only for the top jobs (five by default).

If one source fails, the others still run. A lock file stops two runs from overlapping, and a lock left behind by a crashed run is taken over once its process is gone or the lock is 30 minutes old. The database is written on a temporary copy and swapped in when the run succeeds. The project folder is in OneDrive, and OneDrive can sync a SQLite file halfway through a write.

I do not scrape LinkedIn or Indeed, and each source is fetched once a day.

## Setup on Windows

```powershell
py -3.13 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev,ml]"   # "ml" adds the meaning-based model (PyTorch, large)

# 1. Create a private profile. data\private is never committed.
mkdir data\private
copy data\profile.sample.md data\private\profile.md     # then edit it

# 2. Fill in your preferences in config.yaml (write `any` for "no restriction")

# 3. Optional: put GEMINI_API_KEY=... in a file named .env (never committed)

# 4. Run
.venv\Scripts\python -m scout run            # real run: saves to data/state/jobs.db and writes latest.md
.venv\Scripts\python -m scout run --dry-run  # try it without touching the database
.venv\Scripts\python -m scout run --rescore  # filter and score stored jobs again after changing config or profile
.venv\Scripts\python -m scout run --no-embeddings  # keyword score only, no model
.venv\Scripts\python -m pytest               # tests
```

Running twice in a row is safe. The second run reports `new=0`.

Exit codes: `0` ok, `1` nothing could be loaded, `2` a config or profile problem (the message says what to fix), `3` another run is in progress.

## Configuration reference

Everything lives in `config.yaml`. A blank value means "not filled in yet", and the run stops and lists what is missing. `any` means no restriction. A job that does not state a value is kept, unless the field is listed under `strict`. A job that does state it has to match.

### `companies` (required)

Each entry is `{name: <display name>, source: <greenhouse|simplify>, slug: <slug>}`.

For `greenhouse` the slug is the company's board name, as in `https://boards.greenhouse.io/<slug>`. For `simplify`, one entry is a whole list from SimplifyJobs on GitHub and the slug is the repository name, for example `Summer2027-Internships` or `New-Grad-Positions`. Those lists carry no job descriptions.

### `preferences`

| Setting | Required | Allowed values | Example |
|---|---|---|---|
| `locations` | yes | list of place names, or `any` | `[Bangalore, Hyderabad]` |
| `remote_ok` | yes | `true` or `false`. Remote jobs pass the `locations` check | `true` |
| `min_salary` | yes | `{min_amount, currency, period}` or `any`. Period is `year`, `month` or `hour`. Only compared with jobs that state the same currency | `{min_amount: 30000, currency: INR, period: year}` |
| `max_yoe` | yes | a whole number of years, or `any`. Compared with the years the job description states | `2` |
| `job_types` | yes | list of `internship`, `full_time`, `part_time`, `contract`, or `any` | `[internship, full_time]` |
| `countries` | no | list of country names, or `any`. Also applies to remote jobs | `[India]` |
| `levels` | no | list of `entry`, `mid`, `specialist` (senior and above), or `any`. Read from the title: `SDE 1` or `MTS 1` is entry, `2` is mid, `3` and up is specialist. A title with no clear level is kept | `[entry, mid]` |
| `posted_within` | no | `any`, or `24h`, `3d`, `week`, `2 weeks`, `month`, `3months`, `year`. Jobs with no posting date are kept | `week` |
| `strict` | no | fields a job must state: `job_type`, `level`, `country`, `location`, `salary`, `yoe`, `posted` | `[job_type]` |
| `company_blocklist` | no | company names to ignore | `[Acme]` |

### `scoring`

`w_keyword` and `w_embedding` (default 0.3 and 0.7) set the mix of the two scores. `min_score` (default 0.0) hides jobs below that score. `top_n` (default `all`) is how many jobs to list, a number or `all`, and `--top N` on the command line overrides it. The list is always best score first.

### Paths and other settings

`profile_path` (default `data/private/profile.md`), `db_path` (`data/state/jobs.db`), `lock_path` (`data/state/run.lock`), `expire_after_days` (7), `report_dir` (`data/state`), `gemini_model` and `notes_count` (5).

### Profile

`data/private/profile.md` is Markdown with the sections `## Summary`, `## Skills` (one skill per bullet, required), `## Projects`, `## Experience` and `## Education`. `data/profile.sample.md` shows the layout.

## Daily run and notes

Each run writes `data/state/latest.md` and a dated copy such as `jobs-2026-12-15.md`. With a `GEMINI_API_KEY` in `.env`, Gemini writes the notes for the top jobs (`notes_count`, default 5). Without a key, or if Gemini fails, a local note is built from the skills that matched and the closest profile section. Each note says which of the two wrote it.

To run it every day with Windows Task Scheduler:

```powershell
.venv\Scripts\python -m scout schedule --time 08:00   # create the daily task
.venv\Scripts\python -m scout schedule --remove       # delete it
```

If the PC is off at that time, the task runs once the PC is back and the network is up. The output of each scheduled run goes to `data/state/last-run.log`.

## Checking the ranking

To see whether the scores rank jobs the way you would, label a sample by hand and compare methods:

```powershell
.venv\Scripts\python -m scout eval sample   # writes data\private\eval\labels.csv
# open labels.csv and put 1 in the `relevant` column for jobs you would apply to, 0 for the rest
.venv\Scripts\python -m scout eval run      # precision@10 for each method, and the best mix
```

The sample holds the top jobs by each method plus some random ones, so the labels also cover jobs that no method likes. Labels stay in `data\private\eval` and are not committed.

My first run on my own labels used 35 labelled jobs, 10 of them relevant, so a random ranking would score about 0.29:

| Method | precision@10 | average precision |
|---|---|---|
| keyword only | 0.00 | 0.20 |
| meaning only | 0.20 | 0.33 |
| hybrid (0.3 keyword, 0.7 meaning) | 0.10 | 0.24 |

That is too few labels to say anything firm. None of the methods clearly beat chance, and most of those labels followed seniority and job type, which the filters handle and the score does not. The default weights are starting guesses until there are more labels.

## Code layout

| Path | What it does |
|---|---|
| `src/scout/sources/` | One module per source (`greenhouse.py`, `simplify.py`). `base.py` has the shared HTTP and retry code |
| `extract.py`, `titles.py`, `countries.py` | Pull job type, salary, years, seniority and country out of the text |
| `filters.py` | The preference filters. Each returns a reason when it rejects a job |
| `matching.py`, `embeddings.py` | Keyword score, meaning score and the mix |
| `notes.py`, `report.py` | The notes on the top jobs and the Markdown list |
| `eval.py` | Labelling sheet, precision@k and the weight search |
| `db.py`, `workcopy.py`, `runlock.py` | SQLite storage, the temporary-copy swap, the run lock |
| `schedule.py` | The Task Scheduler entry |
| `tests/` | The pytest suite. Web calls are faked, so it runs offline |
