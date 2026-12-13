"""The pipeline and the command line.

fetch -> store (dedupe) -> enrich -> filter -> score -> expire old -> print top jobs
"""

import argparse
import logging
import os
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import NamedTuple

import requests
from dotenv import load_dotenv

from scout import eval as scout_eval
from scout import runlock, schedule
from scout.config import ConfigError, Preferences, PreferencesNotFilled, Settings, load_config
from scout.db import (
    connect,
    expire_stale,
    get_all_jobs,
    get_jobs,
    record_run,
    reset_for_rescore,
    update_job,
    upsert_jobs,
)
from scout.embeddings import Embedder, load_local_embedder
from scout.extract import enrich
from scout.filters import apply_filters, check_posted
from scout.matching import ProfileIndex, hybrid_score, job_text, keyword_score
from scout.models import Job, JobStatus
from scout.notes import make_notes
from scout.profile import Profile, ProfileError, load_profile
from scout.report import write_report
from scout.sources.base import SourceError, make_session
from scout.sources.greenhouse import fetch_greenhouse
from scout.sources.simplify import fetch_simplify
from scout.workcopy import working_copy

log = logging.getLogger(__name__)

FETCHERS = {"greenhouse": fetch_greenhouse, "simplify": fetch_simplify}  # Lever etc. come later


class RunStats(NamedTuple):
    fetched: int
    new: int
    filtered: int
    scored: int
    errors: list[str]


def run_pipeline(settings: Settings, profile: Profile, now: datetime,
                 session: requests.Session | None = None, dry_run: bool = False,
                 conn: sqlite3.Connection | None = None,
                 embedder: Embedder | None = None) -> RunStats:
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

    # 2. filter + score every job that still needs it: new jobs, jobs left by a crash, and (when
    #    a model is available) jobs that so far only have a keyword score
    filtered = scored = 0
    candidates: list[Job] = []
    for job in get_jobs(conn, JobStatus.NEW):
        if job.score is not None and not (embedder and job.embedding_score is None):
            continue
        job = enrich(job)
        reason = apply_filters(job, settings.preferences, now)
        if reason:
            update_job(conn, job.model_copy(update={"status": JobStatus.FILTERED,
                                                    "filter_reason": reason}))
            filtered += 1
        else:
            candidates.append(job)

    index = ProfileIndex.build(profile, embedder) if embedder and candidates else None
    vectors = embedder.embed([job_text(j) for j in candidates]) if index else []
    for i, job in enumerate(candidates):
        kw, matched = keyword_score(job.description, profile.skills)
        emb = index.score(vectors[i]) if index else None
        s_cfg = settings.scoring
        update_job(conn, job.model_copy(update={
            "keyword_score": kw, "matched_skills": matched, "embedding_score": emb,
            "score": hybrid_score(kw, emb, s_cfg.w_keyword, s_cfg.w_embedding)}))
        scored += 1

    # 3. housekeeping
    expire_stale(conn, now, settings.expire_after_days)
    record_run(conn, now, {"fetched": fetched, "new": new, "filtered": filtered,
                           "scored": scored}, errors)
    if owns_conn and not dry_run:
        conn.close()
    return RunStats(fetched, new, filtered, scored, errors)


def top_jobs(conn: sqlite3.Connection, n: int | str, min_score: float,
              prefs: Preferences | None = None, now: datetime | None = None) -> list[Job]:
    """Jobs to show, best score first. `n` is a number or "all". The posted-date limit is
    checked again here because a job that was recent when stored may be old by now."""
    jobs = [j for j in get_jobs(conn, JobStatus.NEW) if j.score is not None and j.score >= min_score]
    if prefs is not None:
        jobs = [j for j in jobs if check_posted(j, prefs, now) is None]
    jobs.sort(key=lambda j: (j.score, j.first_seen), reverse=True)
    return jobs if n == "all" else jobs[:n]


def _salary_text(job: Job) -> str:
    if job.salary_min is None:
        return "not listed"
    return (f"{job.salary_currency} {job.salary_min:,.0f}-{job.salary_max:,.0f}"
            f"/{job.salary_period}")


def _posted_text(job: Job, now: datetime) -> str:
    if job.posted_at is None:
        return "posted: date not listed"
    posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
    days = (now - posted).days
    return "posted: today" if days <= 0 else f"posted: {days}d ago"


def _print_jobs(jobs: list[Job], now: datetime) -> None:
    if not jobs:
        print("\nNo matching jobs to show.")
        return
    print(f"\n{len(jobs)} jobs, best match first:")
    for i, job in enumerate(jobs, start=1):
        kind = job.job_type.value if job.job_type else "type not listed"
        print(f"{i:>2}. [{job.score:.2f}] {job.title} - {job.company} "
              f"({job.location or 'location not listed'})")
        level = job.level.value if job.level else "not clear"
        print(f"    {kind} | level: {level} | {_posted_text(job, now)} | salary: {_salary_text(job)} | skills: {', '.join(job.matched_skills) or '-'}")
        print(f"    {job.apply_url}")


def _load_settings_and_profile(args) -> tuple[Settings, Profile]:
    settings = load_config(args.config)
    return settings, load_profile(args.profile or settings.profile_path)


def _eval_command(args) -> int:
    """`scout eval sample` writes jobs to label; `scout eval run` measures the scoring."""
    directory = Path(args.dir)
    try:
        settings, profile = _load_settings_and_profile(args)
        if args.eval_command == "run":
            labels = scout_eval.load_labels(directory)
            scout_eval.check_labels(labels)
        embedder = None if args.no_embeddings else load_local_embedder()
        if embedder is None:
            print("The eval needs meaning-based matching: install it with  pip install -e \".[ml]\"")
            return 2
        if args.eval_command == "sample":
            conn = connect(settings.db_path)
            prefs = settings.preferences.model_copy(update={"strict": []})  # judge by the usual filters
            eligible = [j for j in get_all_jobs(conn) if apply_filters(j, prefs) is None]
            conn.close()
            if not eligible:
                print("No stored jobs pass your filters yet. Run `scout run` first.")
                return 2
            pool = scout_eval.sample_pool(eligible, profile, embedder, args.each, args.random, args.seed)
            scout_eval.write_label_files(pool, directory)
            print(f"{len(pool)} jobs written to {directory / 'labels.csv'} "
                  f"(from {len(eligible)} that pass your filters).\n"
                  "Open it, and in the `relevant` column put 1 for jobs you would apply to, 0 for "
                  "the rest.\nThen run:  python -m scout eval run")
            return 0
        report = scout_eval.evaluate(scout_eval.load_snapshot(directory), labels, profile, embedder,
                                     k=args.k, current_weight=settings.scoring.w_embedding)
        text = scout_eval.format_report(report)
        (directory / "results.md").write_text(text + "\n", encoding="utf-8")
        print(text)
        return 0
    except (FileNotFoundError, ConfigError, PreferencesNotFilled, ProfileError,
            scout_eval.EvalError) as exc:
        print(exc)
        return 2


def _write_daily_report(jobs: list[Job], settings: Settings, profile: Profile,
                        embedder: Embedder | None, report_dir: Path | None, now: datetime) -> None:
    """latest.md + a dated copy: all jobs, with a "why it fits" note on the best few.
    Notes need the embedding model (to find the closest profile section); without it, none."""
    notes = {}
    if embedder is not None and jobs:
        api_key = os.environ.get("GEMINI_API_KEY") or None
        notes = make_notes(jobs[:settings.notes_count], profile, embedder, api_key,
                           settings.gemini_model, make_session())
    path = write_report(jobs, notes, now, report_dir or settings.report_dir)
    print(f"\nList saved to {path.parent / 'latest.md'} (and {path.name})")


def cli(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="scout", description="Job Scout")
    sub = parser.add_subparsers(dest="command", required=True)
    ev = sub.add_parser("eval", help="measure how well the scoring ranks jobs I labelled")
    ev_sub = ev.add_subparsers(dest="eval_command", required=True)
    for name, text in (("sample", "pick jobs to label"), ("run", "report precision@k")):
        e = ev_sub.add_parser(name, help=text)
        e.add_argument("--config", type=Path, default=Path("config.yaml"))
        e.add_argument("--profile", type=Path)
        e.add_argument("--dir", type=Path, default=Path("data/private/eval"))
        e.add_argument("--no-embeddings", action="store_true")
        if name == "sample":
            e.add_argument("--each", type=int, default=20, help="top jobs per method")
            e.add_argument("--random", type=int, default=10, help="extra random jobs")
            e.add_argument("--seed", type=int, default=0)
        else:
            e.add_argument("-k", type=int, default=10)
    run = sub.add_parser("run", help="fetch, filter, score and show the top jobs")
    run.add_argument("--config", type=Path, default=Path("config.yaml"))
    run.add_argument("--profile", type=Path, help="profile file (overrides config)")
    run.add_argument("--dry-run", action="store_true", help="don't touch the real database")
    run.add_argument("--rescore", action="store_true",
                     help="filter and score all stored jobs again (after changing preferences/profile)")
    run.add_argument("--top", type=lambda v: v if v == "all" else int(v),
                     help="how many jobs to list: a number or all (default: from config)")
    run.add_argument("--report-dir", type=Path,
                     help="where latest.md and the dated list are written (default: from config)")
    run.add_argument("--no-embeddings", action="store_true",
                     help="keyword score only (skips the meaning-based model)")
    run.add_argument("-v", "--verbose", action="store_true")
    sched = sub.add_parser("schedule", help="run `scout run` every day (Windows Task Scheduler)")
    sched.add_argument("--time", default="08:00", help="24-hour local time, default 08:00")
    sched.add_argument("--remove", action="store_true", help="delete the daily task")
    args = parser.parse_args(argv)

    logging.basicConfig(level=logging.DEBUG if getattr(args, "verbose", False) else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    load_dotenv()
    if args.command == "eval":
        return _eval_command(args)
    if args.command == "schedule":
        try:
            return schedule.remove() if args.remove else schedule.install(args.time)
        except ValueError as exc:
            print(exc)
            return 2

    try:
        settings, profile = _load_settings_and_profile(args)
    except (FileNotFoundError, ConfigError, PreferencesNotFilled, ProfileError) as exc:
        print(exc)
        return 2

    now = datetime.now(UTC)
    embedder = None if args.no_embeddings else load_local_embedder()
    if embedder is None and not args.no_embeddings:
        print("! meaning-based matching is off: install it with  pip install -e \".[ml]\"  "
              "(using keyword score only)")
    if args.dry_run:
        conn = connect(Path(":memory:"))
        try:
            return _run_and_report(conn, args, settings, profile, embedder, now)
        finally:
            conn.close()
    try:
        # Lock first, then work on a temp copy of the database (see workcopy.py). The connection
        # is closed before the `with` ends, which is when the copy replaces the real file.
        with runlock.held(settings.lock_path, now), working_copy(settings.db_path) as work_db:
            conn = connect(work_db)
            try:
                return _run_and_report(conn, args, settings, profile, embedder, now)
            finally:
                conn.close()
    except runlock.RunInProgress as exc:
        print(exc)
        return 3


def _run_and_report(conn: sqlite3.Connection, args, settings: Settings, profile: Profile,
                    embedder: Embedder | None, now: datetime) -> int:
    """Fetch, filter, score, print and save the list. Returns the exit code."""
    if args.rescore and not args.dry_run:
        print(f"Rescoring {reset_for_rescore(conn)} stored jobs")
    stats = run_pipeline(settings, profile, now, dry_run=args.dry_run, conn=conn, embedder=embedder)
    for message in stats.errors:
        print(f"! {message}")
    print(f"fetched={stats.fetched} new={stats.new} filtered={stats.filtered} "
          f"scored={stats.scored} errors={len(stats.errors)}")
    if stats.fetched == 0 and len(stats.errors) >= len(settings.companies):
        print("No jobs loaded: check your internet connection")
        return 1
    limit = settings.scoring.top_n if args.top is None else args.top
    jobs = top_jobs(conn, limit, settings.scoring.min_score, settings.preferences, now)
    _print_jobs(jobs, now)
    if not args.dry_run:
        _write_daily_report(jobs, settings, profile, embedder, args.report_dir, now)
    return 0
