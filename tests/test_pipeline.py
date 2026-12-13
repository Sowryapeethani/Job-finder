from datetime import UTC, datetime, timedelta

import pytest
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
    assert [j.title for j in filtered] == ["Data Analyst"]   # its description says 2+ years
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


# ---- embeddings in the pipeline -----------------------------------------------------------

from scout.db import reset_for_rescore
from scout.profile import Profile, ProfileChunk

PROFILE_WITH_CHUNKS = Profile(
    chunks=[ProfileChunk("Projects", "python sql data analysis queries databases")],
    skills=["Python", "SQL"])


@responses.activate
def test_pipeline_adds_embedding_and_hybrid_score(tmp_path, settings_factory, fake_embedder):
    s = settings_factory(tmp_path)
    run_pipeline(s, PROFILE_WITH_CHUNKS, NOW, embedder=fake_embedder)
    jobs = get_jobs(connect(s.db_path), JobStatus.NEW)
    assert jobs and all(j.embedding_score is not None for j in jobs)
    expected = 0.3 * jobs[0].keyword_score + 0.7 * jobs[0].embedding_score
    assert jobs[0].score == pytest.approx(expected)


@responses.activate
def test_embedding_added_later_to_keyword_only_jobs(tmp_path, settings_factory, fake_embedder):
    s = settings_factory(tmp_path)
    run_pipeline(s, PROFILE_WITH_CHUNKS, NOW)                                  # keyword only
    assert all(j.embedding_score is None for j in get_jobs(connect(s.db_path), JobStatus.NEW))
    run_pipeline(s, PROFILE_WITH_CHUNKS, NOW + timedelta(days=1), embedder=fake_embedder)
    assert all(j.embedding_score is not None for j in get_jobs(connect(s.db_path), JobStatus.NEW))


@responses.activate
def test_rescore_applies_changed_preferences(tmp_path, settings_factory, fake_embedder):
    run_pipeline(settings_factory(tmp_path), PROFILE_WITH_CHUNKS, NOW)
    conn = connect(tmp_path / "jobs.db")
    assert get_jobs(conn, JobStatus.FILTERED) == []
    reset_for_rescore(conn)
    conn.close()
    run_pipeline(settings_factory(tmp_path, max_yoe=0), PROFILE_WITH_CHUNKS,
                 NOW + timedelta(days=1))
    assert len(get_jobs(connect(tmp_path / "jobs.db"), JobStatus.FILTERED)) == 1


# ---- eval command line ----------------------------------------------------------------------

@responses.activate
def test_cli_eval_without_labels_explains_what_to_do(tmp_path, capsys, monkeypatch):
    from scout import eval as scout_eval

    d = tmp_path / "ev"
    d.mkdir()
    (d / "jobs.jsonl").write_text("")
    code = cli(["eval", "run", "--config", str(write_config(tmp_path)),
                "--profile", str(write_profile(tmp_path)), "--dir", str(d), "--no-embeddings"])
    assert code == 2 and "No labels yet" in capsys.readouterr().out
    assert scout_eval  # imported to make sure the module loads


def test_cli_eval_sample_needs_embeddings(tmp_path, capsys):
    code = cli(["eval", "sample", "--config", str(write_config(tmp_path)),
                "--profile", str(write_profile(tmp_path)), "--dir", str(tmp_path / "ev"),
                "--no-embeddings"])
    assert code == 2 and "meaning-based" in capsys.readouterr().out


# ---- listing all jobs, posted-date at display time ----------------------------------------------

def test_top_jobs_lists_all_by_score_and_drops_old_postings(tmp_path, make_job):
    from scout.config import Preferences
    from scout.db import update_job

    conn = connect(tmp_path / "j.db")
    jobs = [make_job(id=f"j{i}", posted_at=NOW - timedelta(days=d)) for i, d in enumerate([1, 2, 20, 3])]
    upsert_jobs(conn, jobs, NOW)
    for i, score in enumerate([0.2, 0.9, 0.5, 0.6]):
        update_job(conn, get_job(conn, f"j{i}").model_copy(update={"score": score}))
    prefs = Preferences(locations="any", remote_ok=True, min_salary="any", max_yoe="any",
                        job_types="any", posted_within="week")
    shown = top_jobs(conn, "all", 0.0, prefs, NOW)
    assert [j.id for j in shown] == ["j1", "j3", "j0"]          # by score; the 20-day-old one is gone
    assert [j.id for j in top_jobs(conn, 2, 0.0, prefs, NOW)] == ["j1", "j3"]
    assert len(top_jobs(conn, "all", 0.0)) == 4                   # no preferences: nothing dropped


# ---- daily report and scheduling --------------------------------------------------------------

@responses.activate
def test_run_writes_report_with_local_notes_when_no_key(tmp_path, monkeypatch, fixture_json,
                                                        fake_embedder):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr("scout.main.load_dotenv", lambda: None)
    responses.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
                  json=fixture_json)
    monkeypatch.setattr("scout.main.load_local_embedder", lambda: fake_embedder)
    code = cli(["run", "--config", str(write_config(tmp_path)),
                "--profile", str(write_profile(tmp_path)),
                "--report-dir", str(tmp_path / "out")])
    assert code == 0
    text = (tmp_path / "out" / "latest.md").read_text(encoding="utf-8")
    assert "# Job Scout" in text and "Why it fits" in text and "(local)" in text


def test_schedule_command_line(tmp_path):
    from scout.schedule import build_schtasks_args, parse_time

    assert parse_time("8:00") == "08:00" and parse_time("08:05") == "08:05"
    with pytest.raises(ValueError, match="HH:MM"):
        parse_time("25:00")
    args = build_schtasks_args("08:00", "C:/py/python.exe", "C:/proj")
    assert args[:2] == ["schtasks", "/Create"] and "/SC" in args and "DAILY" in args
    assert "08:00" in args and "/F" in args
    assert "C:/py/python.exe" in args[args.index("/TR") + 1]
    assert "-m scout run" in args[args.index("/TR") + 1] and "last-run.log" in args[args.index("/TR") + 1]


@responses.activate
def test_run_leaves_only_the_database_next_to_it(tmp_path, fixture_json):
    responses.get("https://boards-api.greenhouse.io/v1/boards/acme/jobs?content=true",
                  json=fixture_json)
    code = cli(["run", "--config", str(write_config(tmp_path)),
                "--profile", str(write_profile(tmp_path)), "--no-embeddings",
                "--report-dir", str(tmp_path / "out")])
    assert code == 0
    assert (tmp_path / "jobs.db").exists() and not list(tmp_path.glob("*.new"))
    assert len(get_jobs(connect(tmp_path / "jobs.db"), JobStatus.NEW)) > 0
