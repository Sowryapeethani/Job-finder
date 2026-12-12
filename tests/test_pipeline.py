from datetime import UTC, datetime, timedelta

import requests
import responses

from scout import runlock
from scout.db import connect, get_job, get_jobs, upsert_jobs
from scout.main import cli, run_pipeline, top_jobs
from scout.models import JobStatus
from tests.conftest import NOW, write_config, write_profile


@responses.activate
def test_pipeline_end_to_end(tmp_path, settings_factory, sample_profile):
    stats = run_pipeline(settings_factory(tmp_path), sample_profile, NOW)
    assert stats.fetched == 3 and stats.new == 3 and stats.errors == []
    top = top_jobs(connect(tmp_path / "jobs.db"), 10, 0.0)
    assert top[0].title == "Software Engineering Intern" and top[0].matched_skills


@responses.activate
def test_pipeline_rerun_no_new_jobs(tmp_path, settings_factory, sample_profile):
    s = settings_factory(tmp_path)
    run_pipeline(s, sample_profile, NOW)
    assert run_pipeline(s, sample_profile, NOW + timedelta(hours=1)).new == 0
    assert connect(s.db_path).execute("select count(*) from jobs").fetchone()[0] == 3


@responses.activate
def test_pipeline_continues_when_one_company_fails(tmp_path, settings_factory, sample_profile):
    stats = run_pipeline(settings_factory(tmp_path, extra_broken=True), sample_profile, NOW)
    assert stats.fetched == 3 and len(stats.errors) == 1
    assert "board not found on greenhouse" in stats.errors[0]


@responses.activate
def test_all_sources_failed_exit_1(tmp_path, capsys):
    responses.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
                  body=requests.ConnectionError())
    code = cli(["run", "--config", str(write_config(tmp_path)),
                "--profile", str(write_profile(tmp_path))])
    out = capsys.readouterr().out
    assert code == 1 and "No jobs loaded: check your internet connection" in out
    assert "can't reach greenhouse" in out


@responses.activate
def test_pipeline_resumes_unscored_jobs(tmp_path, settings_factory, sample_profile, make_job):
    s = settings_factory(tmp_path)
    conn = connect(s.db_path)
    upsert_jobs(conn, [make_job(id="left-behind", description="Python SQL")], NOW)  # never scored
    conn.close()
    run_pipeline(s, sample_profile, NOW + timedelta(days=1))
    left = get_job(connect(s.db_path), "left-behind")
    assert left.score is not None and left.matched_skills


@responses.activate
def test_dry_run_leaves_db_untouched(tmp_path, settings_factory, sample_profile):
    stats = run_pipeline(settings_factory(tmp_path), sample_profile, NOW, dry_run=True)
    assert stats.new == 3
    assert not (tmp_path / "jobs.db").exists()


@responses.activate
def test_filtered_jobs_get_reason(tmp_path, settings_factory, sample_profile):
    run_pipeline(settings_factory(tmp_path, max_yoe=0), sample_profile, NOW)
    filtered = get_jobs(connect(tmp_path / "jobs.db"), JobStatus.FILTERED)
    assert [j.title for j in filtered] == ["Data Analyst"]
    assert filtered[0].filter_reason == "requires too many years of experience"


def test_cli_unfilled_preferences_message(tmp_path, capsys):
    code = cli(["run", "--config", str(write_config(tmp_path, blank_prefs=True)),
                "--profile", str(write_profile(tmp_path))])
    assert code == 2 and "Fill in these preferences" in capsys.readouterr().out


def test_cli_missing_profile_message(tmp_path, capsys):
    code = cli(["run", "--config", str(write_config(tmp_path)),
                "--profile", str(tmp_path / "nope.md")])
    assert code == 2 and "Profile not found" in capsys.readouterr().out


def test_cli_refuses_when_run_in_progress(tmp_path, capsys):
    cfg = write_config(tmp_path)
    runlock.acquire(tmp_path / "run.lock", datetime.now(UTC))
    code = cli(["run", "--config", str(cfg), "--profile", str(write_profile(tmp_path))])
    assert code == 3 and "Another run is in progress" in capsys.readouterr().out


def test_cli_bad_config_value_is_a_message_not_a_traceback(tmp_path, capsys):
    cfg = write_config(tmp_path)
    cfg.write_text(cfg.read_text().replace("job_types: any", "job_types: full_time"))
    code = cli(["run", "--config", str(cfg), "--profile", str(write_profile(tmp_path))])
    out = capsys.readouterr().out
    assert code == 2 and "job_types" in out and "Traceback" not in out
