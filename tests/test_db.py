from datetime import UTC, datetime

from scout.db import connect, expire_stale, get_job, get_jobs, record_run, update_job, upsert_jobs
from scout.models import JobStatus


def test_upsert_twice_no_duplicates(tmp_path, make_job):
    conn = connect(tmp_path / "j.db")
    t1, t2 = datetime(2026, 12, 1, tzinfo=UTC), datetime(2026, 12, 2, tzinfo=UTC)
    r1 = upsert_jobs(conn, [make_job(id="a"), make_job(id="b")], t1)
    r2 = upsert_jobs(conn, [make_job(id="a"), make_job(id="b")], t2)
    assert r1.new_ids == ["a", "b"] and r2.new_ids == [] and sorted(r2.seen_ids) == ["a", "b"]
    assert conn.execute("select count(*) from jobs").fetchone()[0] == 2
    a = get_job(conn, "a")
    assert a.first_seen == t1 and a.last_seen == t2


def test_update_job_roundtrip(tmp_path, make_job):
    conn = connect(tmp_path / "j.db")
    now = datetime(2026, 12, 1, tzinfo=UTC)
    upsert_jobs(conn, [make_job(id="a")], now)
    j = get_job(conn, "a").model_copy(update={
        "status": JobStatus.FILTERED, "filter_reason": "salary", "matched_skills": ["python"],
        "keyword_score": 0.5, "salary_min": 10.0, "salary_period": "hour"})
    update_job(conn, j)
    assert get_job(conn, "a") == j


def test_get_jobs_by_status(tmp_path, make_job):
    conn = connect(tmp_path / "j.db")
    upsert_jobs(conn, [make_job(id="a"), make_job(id="b")], datetime(2026, 12, 1, tzinfo=UTC))
    update_job(conn, get_job(conn, "b").model_copy(update={"status": JobStatus.FILTERED}))
    assert [j.id for j in get_jobs(conn, JobStatus.NEW)] == ["a"]


def test_expire_stale(tmp_path, make_job):
    conn = connect(tmp_path / "j.db")
    upsert_jobs(conn, [make_job(id="old")], datetime(2026, 12, 1, tzinfo=UTC))
    upsert_jobs(conn, [make_job(id="fresh")], datetime(2026, 12, 10, tzinfo=UTC))
    assert expire_stale(conn, datetime(2026, 12, 10, tzinfo=UTC), days=7) == 1
    assert get_job(conn, "old").status is JobStatus.EXPIRED
    assert get_job(conn, "fresh").status is JobStatus.NEW


def test_connect_creates_parent_dir(tmp_path):
    connect(tmp_path / "nested" / "j.db")
    assert (tmp_path / "nested" / "j.db").exists()


def test_record_run(tmp_path):
    conn = connect(tmp_path / "j.db")
    record_run(conn, datetime(2026, 12, 1, tzinfo=UTC),
               {"fetched": 3, "new": 3, "filtered": 1, "scored": 2}, ["boom"])
    row = conn.execute("select fetched, new, errors from runs").fetchone()
    assert tuple(row) == (3, 3, '["boom"]')


# ---- review fixes -------------------------------------------------------------------------

def test_expired_job_seen_again_is_revived_and_rescored(tmp_path, make_job):
    conn = connect(tmp_path / "j.db")
    upsert_jobs(conn, [make_job(id="a")], datetime(2026, 12, 1, tzinfo=UTC))
    update_job(conn, get_job(conn, "a").model_copy(update={"score": 0.5}))
    expire_stale(conn, datetime(2026, 12, 20, tzinfo=UTC), days=7)
    assert get_job(conn, "a").status is JobStatus.EXPIRED
    result = upsert_jobs(conn, [make_job(id="a")], datetime(2026, 12, 21, tzinfo=UTC))
    revived = get_job(conn, "a")
    assert revived.status is JobStatus.NEW and revived.score is None
    assert result.new_ids == []  # not "new", just processed again


def test_old_database_without_level_column_is_upgraded(tmp_path):
    path = tmp_path / "old.db"
    conn = connect(path)
    conn.execute("ALTER TABLE jobs DROP COLUMN level")   # pretend this file was made before `level`
    conn.commit()
    conn.close()
    columns = {row["name"] for row in connect(path).execute("PRAGMA table_info(jobs)")}
    assert "level" in columns


def test_reset_for_rescore_clears_extracted_fields(tmp_path, make_job):
    from scout.db import reset_for_rescore
    from scout.models import JobLevel, JobType

    conn = connect(tmp_path / "j.db")
    upsert_jobs(conn, [make_job(id="a")], datetime(2026, 12, 1, tzinfo=UTC))
    update_job(conn, get_job(conn, "a").model_copy(update={
        "status": JobStatus.FILTERED, "yoe_min": 3, "level": JobLevel.SPECIALIST,
        "job_type": JobType.INTERNSHIP, "salary_min": 5.0, "salary_period": "hour"}))
    reset_for_rescore(conn)
    job = get_job(conn, "a")
    assert job.status is JobStatus.NEW
    assert (job.yoe_min, job.level, job.job_type, job.salary_min, job.salary_period) == (
        None, None, None, None, None)   # recomputed from scratch by the next run
