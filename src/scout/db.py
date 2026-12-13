"""All database access. This is the only module that knows SQL.

Jobs live in a SQLite file (decision 0008). Re-seeing a job only updates `last_seen`; that is
how duplicates are avoided (decision: id = hash of source + company + the site's job id).
"""

import json
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from scout.models import Job, JobStatus

# Every Job field except those handled specially below is stored as-is.
_SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    source_job_id TEXT NOT NULL,
    company TEXT NOT NULL,
    title TEXT NOT NULL,
    location TEXT,
    remote INTEGER NOT NULL DEFAULT 0,
    description TEXT NOT NULL DEFAULT '',
    apply_url TEXT NOT NULL,
    posted_at TEXT,
    first_seen TEXT,
    last_seen TEXT,
    status TEXT NOT NULL,
    filter_reason TEXT,
    score REAL,
    keyword_score REAL,
    embedding_score REAL,
    matched_skills TEXT NOT NULL DEFAULT '[]',
    job_type TEXT,
    level TEXT,
    salary_min REAL,
    salary_max REAL,
    salary_currency TEXT,
    salary_period TEXT,
    yoe_min INTEGER
);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    fetched INTEGER, new INTEGER, filtered INTEGER, scored INTEGER,
    errors TEXT NOT NULL DEFAULT '[]'
);
"""

_COLUMNS = list(Job.model_fields)
_DATETIME_FIELDS = {"posted_at", "first_seen", "last_seen"}


# Columns added after the first version: older database files get them on connect.
_MIGRATIONS = [("level", "TEXT")]


class UpsertResult(NamedTuple):
    new_ids: list[str]
    seen_ids: list[str]


def connect(path: Path) -> sqlite3.Connection:
    """Open (and create if needed) the database. `:memory:` gives a throwaway in-memory one."""
    path = Path(path)
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    conn.executescript(_SCHEMA)
    existing = {row["name"] for row in conn.execute("PRAGMA table_info(jobs)")}
    for column, kind in _MIGRATIONS:
        if column not in existing:
            conn.execute(f"ALTER TABLE jobs ADD COLUMN {column} {kind}")
    conn.commit()
    return conn


def _to_row(job: Job) -> dict:
    row = {}
    for name in _COLUMNS:
        value = getattr(job, name)
        if name in _DATETIME_FIELDS:
            value = value.isoformat() if value else None
        elif name == "matched_skills":
            value = json.dumps(value)
        elif name in ("status", "job_type", "level"):
            value = value.value if value is not None else None
        elif name == "remote":
            value = int(value)
        row[name] = value
    return row


def _from_row(row: sqlite3.Row) -> Job:
    data = dict(row)
    for name in _DATETIME_FIELDS:
        if data[name]:
            data[name] = datetime.fromisoformat(data[name])
    data["matched_skills"] = json.loads(data["matched_skills"])
    data["remote"] = bool(data["remote"])
    return Job(**data)


def upsert_jobs(conn: sqlite3.Connection, jobs: list[Job], now: datetime) -> UpsertResult:
    """Insert unseen jobs; for jobs we already have, only refresh `last_seen`."""
    new_ids, seen_ids = [], []
    for job in jobs:
        exists = conn.execute("SELECT 1 FROM jobs WHERE id = ?", (job.id,)).fetchone()
        if exists:
            conn.execute("UPDATE jobs SET last_seen = ? WHERE id = ?", (now.isoformat(), job.id))
            # An expired job that reappears (board was down, posting re-opened) is brought back
            # and will be filtered and scored again.
            conn.execute(
                "UPDATE jobs SET status = ?, score = NULL, filter_reason = NULL "
                "WHERE id = ? AND status = ?",
                (JobStatus.NEW.value, job.id, JobStatus.EXPIRED.value),
            )
            seen_ids.append(job.id)
        else:
            row = _to_row(job.model_copy(update={"first_seen": now, "last_seen": now}))
            columns = ", ".join(row)
            marks = ", ".join(f":{name}" for name in row)
            conn.execute(f"INSERT INTO jobs ({columns}) VALUES ({marks})", row)
            new_ids.append(job.id)
    conn.commit()
    return UpsertResult(new_ids, seen_ids)


def get_job(conn: sqlite3.Connection, job_id: str) -> Job | None:
    row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    return _from_row(row) if row else None


def get_jobs(conn: sqlite3.Connection, status: JobStatus) -> list[Job]:
    rows = conn.execute("SELECT * FROM jobs WHERE status = ? ORDER BY first_seen, id",
                        (status.value,)).fetchall()
    return [_from_row(r) for r in rows]


def get_all_jobs(conn: sqlite3.Connection) -> list[Job]:
    return [_from_row(r) for r in conn.execute("SELECT * FROM jobs ORDER BY id").fetchall()]


def update_job(conn: sqlite3.Connection, job: Job) -> None:
    """Save every changeable field of an existing job (status, scores, extracted fields...)."""
    row = _to_row(job)
    assignments = ", ".join(f"{name} = :{name}" for name in row if name != "id")
    conn.execute(f"UPDATE jobs SET {assignments} WHERE id = :id", row)
    conn.commit()


def expire_stale(conn: sqlite3.Connection, now: datetime, days: int) -> int:
    """Mark jobs not seen for `days` days as expired (the posting is probably gone)."""
    cutoff = (now - timedelta(days=days)).isoformat()
    cursor = conn.execute(
        "UPDATE jobs SET status = ? WHERE status IN (?, ?) AND last_seen < ?",
        (JobStatus.EXPIRED.value, JobStatus.NEW.value, JobStatus.SENT.value, cutoff),
    )
    conn.commit()
    return cursor.rowcount


def reset_for_rescore(conn: sqlite3.Connection) -> int:
    """Send every new/filtered job back to "unprocessed" (extracted job type, level, salary and
    years are cleared too and recomputed) so the next run filters and scores them again (use after changing preferences or the profile). Sent/expired jobs are kept."""
    cursor = conn.execute(
        "UPDATE jobs SET status = ?, score = NULL, keyword_score = NULL, embedding_score = NULL, "
        "filter_reason = NULL, matched_skills = '[]', job_type = NULL, level = NULL, "
        "salary_min = NULL, salary_max = NULL, salary_currency = NULL, salary_period = NULL, "
        "yoe_min = NULL WHERE status IN (?, ?)",
        (JobStatus.NEW.value, JobStatus.NEW.value, JobStatus.FILTERED.value),
    )
    conn.commit()
    return cursor.rowcount


def record_run(conn: sqlite3.Connection, started_at: datetime, counts: dict[str, int],
               errors: list[str]) -> None:
    conn.execute(
        "INSERT INTO runs (started_at, fetched, new, filtered, scored, errors) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (started_at.isoformat(), counts.get("fetched", 0), counts.get("new", 0),
         counts.get("filtered", 0), counts.get("scored", 0), json.dumps(errors)),
    )
    conn.commit()
