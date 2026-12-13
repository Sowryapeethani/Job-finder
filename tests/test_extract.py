import pytest

from scout.extract import SalaryInfo, enrich, parse_job_type, parse_salary, parse_yoe
from scout.models import JobLevel, JobType


@pytest.mark.parametrize("text,expected", [
    ("Software Engineering Intern", JobType.INTERNSHIP),
    ("Summer Internship 2027", JobType.INTERNSHIP),
    ("Part-time Data Assistant", JobType.PART_TIME),
    ("Full time role", JobType.FULL_TIME),
    ("Contractor, 6 months", JobType.CONTRACT),
    ("Internal Tools Engineer", None),
])
def test_parse_job_type(text, expected):
    assert parse_job_type(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("$120,000 - $150,000 per year", SalaryInfo(120000, 150000, "USD", "year")),
    ("$120k–$140k", SalaryInfo(120000, 140000, "USD", "year")),
    ("$25/hr", SalaryInfo(25, 25, "USD", "hour")),
    ("€50,000 annually", SalaryInfo(50000, 50000, "EUR", "year")),
    ("£3,000 per month", SalaryInfo(3000, 3000, "GBP", "month")),
    ("Competitive salary and benefits", None),
    ("Join 500 engineers", None),
    ("$50,000", None),                                   # no period, no k -> unclear
    ("$25", None),
    ("$90k-$110k for NYC, $80k-$100k elsewhere", None),  # several ranges -> unclear
    ("$150,000 - $100,000 per year", None),              # max < min -> unclear
])
def test_parse_salary(text, expected):
    assert parse_salary(text) == expected


@pytest.mark.parametrize("text,expected", [
    ("3+ years of experience with Python", 3),
    ("2-4 years experience", 2),
    ("at least 1 year of professional experience", 1),
    ("5+ years of experience in Java, or 2+ years of experience with a PhD", 2),
    ("We are 10 years old as a company", None),
    ("No experience required", None),
])
def test_parse_yoe(text, expected):
    assert parse_yoe(text) == expected


def test_enrich_fills_only_missing(make_job):
    j = make_job(title="Data Intern", description="$30/hr. 1+ years experience.",
                 job_type=JobType.CONTRACT)
    e = enrich(j)
    assert e.job_type is JobType.CONTRACT          # kept: already set by the source
    assert (e.salary_min, e.salary_period, e.yoe_min) == (30, "hour", 1)
    assert j.salary_min is None                     # original is untouched (enrich returns a copy)


# ---- review fixes -------------------------------------------------------------------------

@pytest.mark.parametrize("text", [
    "Pay $150,000 Key benefits included",
    "We pay $80,000 Kubernetes experience helps",
])
def test_salary_k_must_not_eat_next_word(text):
    assert parse_salary(text) is None


def test_salary_k_still_works_at_word_end():
    assert parse_salary("$120K per year") == SalaryInfo(120000, 120000, "USD", "year")


def test_job_type_ambiguous_description_is_unknown(make_job):
    assert parse_job_type("Full-time engineer; you will mentor interns") is None
    assert parse_job_type("A 12 month contract; full-time role") is None
    assert enrich(make_job(title="Engineer", description="Full-time; mentor interns")).job_type is None
    assert enrich(make_job(title="Data Intern", description="Full-time")).job_type is JobType.INTERNSHIP


def test_enrich_sets_level_from_title_and_never_guesses_years(make_job):
    j = enrich(make_job(title="Senior Software Engineer", description="Build things."))
    assert j.level is JobLevel.SPECIALIST and j.yoe_min is None   # years only from the description
    stated = enrich(make_job(title="Senior Software Engineer", description="1+ years of experience."))
    assert stated.yoe_min == 1
    assert enrich(make_job(title="Software Engineer", description="Build.")).level is None
    assert enrich(make_job(title="X", level=JobLevel.MID)).level is JobLevel.MID  # kept if set
