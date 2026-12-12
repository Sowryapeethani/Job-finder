from scout.models import Job, JobStatus, make_job_id


def test_make_job_id_is_stable_and_16_hex():
    a = make_job_id("greenhouse", "acme", "123")
    assert a == make_job_id("greenhouse", "acme", "123")
    assert len(a) == 16 and int(a, 16) >= 0


def test_make_job_id_differs_by_source():
    assert make_job_id("greenhouse", "acme", "1") != make_job_id("lever", "acme", "1")


def test_job_defaults():
    j = Job(id="x", source="greenhouse", source_job_id="1", company="acme",
            title="Intern", apply_url="https://x")
    assert j.status is JobStatus.NEW and j.matched_skills == [] and j.job_type is None
