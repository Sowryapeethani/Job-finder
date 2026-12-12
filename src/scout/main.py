"""The pipeline and the command line.

fetch -> store (dedupe) -> enrich -> filter -> score -> expire old -> print top jobs
"""

import argparse
import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import requests
from dotenv import load_dotenv

from scout import runlock
from scout.config import ConfigError, PreferencesNotFilled, Settings, load_config
from scout.db import (
    connect,
    expire_stale,
    get_jobs,
    record_run,
    update_job,
    upsert_jobs,
)
from scout.extract import enrich
from scout.filters import apply_filters
from scout.matching import keyword_score
from scout.models import Job, JobStatus
from scout.profile import Profile, ProfileError, load_profile
from scout.sources.base import SourceError, make_session
from scout.sources.greenhouse import fetch_greenhouse

log = logging.getLogger(__name__)

FETCHERS = {"greenhouse": fetch_greenhouse}  # Lever and Remotive are added in Plan 4


class RunStats(NamedTuple):
    fetched: int
    new: int
    filtered: int
    scored: int
    errors: list[str]


def run_pipeline(settings: Settings, profile: Profile, now: datetime,
                 session: requests.Session | None = None, dry_run: bool = False,
                 conn: sqlite3.Connection | None = None) -> RunStats:
    """Run every stage once. `conn` lets the caller keep an in-memory DB (dry run) to read from."""
    owns_conn = conn is None
    if conn is None:
        conn = connect(Path(":memory:") if dry_run else settings.db_path)
    session = session or make_session()
    errors: list[str] = []
    fetched = new = 0

    # 1. fetch + store. One failing company never stops the others.
    for company in settings.companies:
        fetcher = FETCHERS.get(company.source)
        if fetcher is None:
            errors.append(f"{company.name}: source '{company.source}' is not supported yet")
            continue
        try:
            jobs = fetcher(session, company)
        except SourceError as exc:
            errors.append(str(exc))
            continue
        fetched += len(jobs)
        new += len(upsert_jobs(conn, jobs, now).new_ids)

    # 2. process every job that is new and not yet scored (also picks up work left by a crash)
    filtered = scored = 0
    for job in get_jobs(conn, JobStatus.NEW):
        if job.score is not None:
            continue
        job = enrich(job)
        reason = apply_filters(job, settings.preferences)
        if reason:
            job = job.model_copy(update={"status": JobStatus.FILTERED, "filter_reason": reason})
            filtered += 1
        else:
            kw, matched = keyword_score(job.description, profile.skills)
            job = job.model_copy(update={"keyword_score": kw, "matched_skills": matched,
                                         "score": kw})  # Plan 2 mixes in the embedding score
            scored += 1
        update_job(conn, job)

    # 3. housekeeping
    expire_stale(conn, now, settings.expire_after_days)
    record_run(conn, now, {"fetched": fetched, "new": new, "filtered": filtered,
                           "scored": scored}, errors)
    if owns_conn and not dry_run:
        conn.close()
    return RunStats(fetched, new, filtered, scored, errors)


def top_jobs(conn: sqlite3.Connection, n: int, min_score: float) -> list[Job]:
    jobs = [j for j in get_jobs(conn, JobStatus.NEW) if j.score is not None and j.score >= min_score]
    jobs.sort(key=lambda j: (j.score, j.first_seen), reverse=True)
    return jobs[:n]


def _salary_text(job: Job) -> str:
    if job.salary_min is None:
        return "not listed"
    return (f"{job.salary_currency} {job.salary_min:,.0f}-{job.salary_max:,.0f}"
            f"/{job.salary_period}")


def _print_jobs(jobs: list[Job]) -> None:
    if not jobs:
        print("\nNo matching jobs to show.")
        return
    print(f"\nTop {len(jobs)} jobs:")
    for i, job in enumerate(jobs, start=1):
        kind = job.job_type.value if job.job_type else "type not listed"
        print(f"{i:>2}. [{job.score:.2f}] {job.title} - {job.company} "
              f"({job.location or 'location not listed'})")
        print(f"    {kind} | salary: {_salary_text(job)} | skills: {', '.join(job.matched_skills) or '-'}")
        print(f"    {job.apply_url}")


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scout", description="Job Scout")
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="fetch, filter, score and show the top jobs")
    run.add_argument("--config", type=Path, default=Path("config.yaml"))
    run.add_argument("--profile", type=Path, help="profile file (overrides config)")
    run.add_argument("--dry-run", action="store_true", help="don't touch the real database")
    run.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    load_dotenv()

    try:
        settings = load_config(args.config)
        profile = load_profile(args.profile or settings.profile_path)
    except (FileNotFoundError, ConfigError, PreferencesNotFilled, ProfileError) as exc:
        print(exc)
        return 2

    now = datetime.now(UTC)
    conn = connect(Path(":memory:") if args.dry_run else settings.db_path)
    try:
        if args.dry_run:
            stats = run_pipeline(settings, profile, now, dry_run=True, conn=conn)
        else:
            try:
                with runlock.held(settings.lock_path, now):
                    stats = run_pipeline(settings, profile, now, conn=conn)
            except runlock.RunInProgress as exc:
                print(exc)
                return 3
        for message in stats.errors:
            print(f"! {message}")
        print(f"fetched={stats.fetched} new={stats.new} filtered={stats.filtered} "
              f"scored={stats.scored} errors={len(stats.errors)}")
        if stats.fetched == 0 and len(stats.errors) >= len(settings.companies):
            print("No jobs loaded: check your internet connection")
            return 1
        _print_jobs(top_jobs(conn, settings.scoring.top_n, settings.scoring.min_score))
        return 0
    finally:
        conn.close()
