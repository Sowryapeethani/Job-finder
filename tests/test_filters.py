from scout.config import Preferences, SalaryPref
from scout.filters import (
    apply_filters,
    check_blocklist,
    check_country,
    check_job_type,
    check_level,
    check_location,
    check_salary,
    check_yoe,
    to_yearly,
)
from scout.models import JobLevel, JobType


def strict(**over):
    base = {"locations": ["Toronto"], "remote_ok": False, "max_yoe": 1,
            "job_types": [JobType.INTERNSHIP], "min_salary": SalaryPref(min_amount=60000)}
    return Preferences(**{**base, **over})


def test_unknown_fields_pass_everything(make_job):
    assert apply_filters(make_job(location=None), strict()) is None


def test_any_accepts_everything(make_job):
    prefs = Preferences(locations="any", remote_ok=True, max_yoe="any",
                        job_types="any", min_salary="any")
    job = make_job(location="Mars", yoe_min=30, job_type=JobType.CONTRACT,
                   salary_max=1, salary_currency="USD", salary_period="year")
    assert apply_filters(job, prefs) is None


def test_to_yearly():
    assert to_yearly(30, "hour") == 62400 and to_yearly(5000, "month") == 60000
    assert to_yearly(70000, "year") == 70000


def test_salary_hourly_annualised(make_job):
    prefs = strict(min_salary=SalaryPref(min_amount=50000))
    ok = make_job(salary_min=30, salary_max=30, salary_currency="USD", salary_period="hour")
    low = make_job(salary_min=20, salary_max=20, salary_currency="USD", salary_period="hour")
    assert check_salary(ok, prefs) is None and check_salary(low, prefs) == "salary below minimum"


def test_salary_other_currency_not_evaluated(make_job):
    prefs = strict(min_salary=SalaryPref(min_amount=999999, currency="USD"))
    job = make_job(salary_max=10, salary_currency="EUR", salary_period="year")
    assert check_salary(job, prefs) is None


def test_yoe_uses_job_minimum(make_job):
    prefs = strict(max_yoe=2)
    assert check_yoe(make_job(yoe_min=2), prefs) is None
    assert check_yoe(make_job(yoe_min=3), prefs) == "requires too many years of experience"


def test_job_type_not_allowed(make_job):
    prefs = strict(job_types=[JobType.INTERNSHIP, JobType.FULL_TIME])
    assert check_job_type(make_job(job_type=JobType.PART_TIME), prefs) == "job type not wanted"
    assert check_job_type(make_job(job_type=JobType.INTERNSHIP), prefs) is None


def test_location_remote_and_substring(make_job):
    prefs = strict(locations=["new york"], remote_ok=True)
    assert check_location(make_job(location="New York, NY"), prefs) is None
    assert check_location(make_job(location="Remote - US", remote=True), prefs) is None
    assert check_location(make_job(location="Austin, TX"), prefs) == "location not wanted"


def test_remote_not_ok(make_job):
    prefs = strict(locations=["new york"], remote_ok=False)
    assert check_location(make_job(location="Remote", remote=True), prefs) == "location not wanted"


def test_blocklist(make_job):
    job = make_job(company="Acme")
    assert check_blocklist(job, strict(company_blocklist=["acme"])) == "company blocklisted"


def test_apply_filters_returns_first_reason(make_job):
    job = make_job(company="Acme", job_type=JobType.CONTRACT, yoe_min=9)
    assert apply_filters(job, strict(company_blocklist=["Acme"])) == "company blocklisted"
    assert apply_filters(job, strict()) == "job type not wanted"


# ---- country filter ---------------------------------------------------------------------

def test_country_applies_to_remote_jobs(make_job):
    prefs = strict(countries=["India"], remote_ok=True, locations="any")
    assert check_country(make_job(location="Remote - Japan", remote=True), prefs) == "country not wanted"
    assert check_country(make_job(location="Bangalore, India"), prefs) is None
    assert check_country(make_job(location="Remote - California", remote=True), prefs) == "country not wanted"


def test_country_unknown_or_any_is_not_judged(make_job):
    assert check_country(make_job(location="Remote"), strict(countries=["India"])) is None
    assert check_country(make_job(location=None), strict(countries=["India"])) is None
    assert check_country(make_job(location="Tokyo"), strict(countries="any")) is None


def test_country_accepts_alias_names(make_job):
    prefs = strict(countries=["USA"])
    assert check_country(make_job(location="Remote - US"), prefs) is None
    assert check_country(make_job(location="London"), prefs) == "country not wanted"


def test_country_matches_when_any_listed_country_is_wanted(make_job):
    prefs = strict(countries=["India"])
    assert check_country(make_job(location="Toronto; Bangalore"), prefs) is None


# ---- level (entry / mid / specialist) ----------------------------------------------------

def test_level_filter(make_job):
    prefs = strict(levels=[JobLevel.ENTRY, JobLevel.MID])
    assert check_level(make_job(level=JobLevel.ENTRY), prefs) is None
    assert check_level(make_job(level=JobLevel.SPECIALIST), prefs) == "level not wanted"
    assert check_level(make_job(level=None), prefs) is None            # unknown: my judgement
    assert check_level(make_job(level=JobLevel.SPECIALIST), strict(levels="any")) is None


# ---- strict fields: unknown counts as "no" -------------------------------------------------

def test_strict_field_rejects_unknown(make_job):
    prefs = strict(strict=["job_type", "level"], job_types=[JobType.INTERNSHIP])
    assert apply_filters(make_job(job_type=None, level=JobLevel.ENTRY), prefs) == "job type not stated"
    assert apply_filters(make_job(job_type=JobType.INTERNSHIP, level=None), prefs) == "level not stated"
    assert apply_filters(make_job(job_type=JobType.INTERNSHIP, level=JobLevel.ENTRY), prefs) is None


def test_strict_off_by_default(make_job):
    assert apply_filters(make_job(job_type=None, level=None), strict()) is None


def test_strict_country_and_salary(make_job):
    prefs = strict(strict=["country", "salary"], countries=["India"], locations="any")
    assert apply_filters(make_job(location="Remote"), prefs) == "country not stated"
    stated = make_job(location="Pune, India")
    assert apply_filters(stated, prefs) == "salary not stated"


def test_strict_unknown_field_name_rejected_by_config(tmp_path):
    import pytest as _pytest

    from scout.config import ConfigError, load_config

    p = tmp_path / "c.yaml"
    p.write_text("companies: []\npreferences: {locations: any, remote_ok: true, min_salary: any, "
                 "max_yoe: any, job_types: any, strict: [shoe_size]}\n")
    with _pytest.raises(ConfigError, match="strict"):
        load_config(p)


# ---- posted within -------------------------------------------------------------------------

from datetime import UTC, datetime, timedelta

from scout.filters import check_posted

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def test_posted_within_window(make_job):
    prefs = strict(posted_within="week")
    assert check_posted(make_job(posted_at=NOW - timedelta(days=3)), prefs, NOW) is None
    assert check_posted(make_job(posted_at=NOW - timedelta(days=8)), prefs, NOW) == "posted too long ago"
    assert check_posted(make_job(posted_at=None), prefs, NOW) is None          # unknown: not judged
    assert check_posted(make_job(posted_at=NOW - timedelta(days=400)), strict(posted_within="any"), NOW) is None


def test_posted_naive_datetime_counts_as_utc(make_job):
    old = make_job(posted_at=datetime(2026, 1, 1))
    assert check_posted(old, strict(posted_within="month"), NOW) == "posted too long ago"


def test_strict_posted(make_job):
    prefs = strict(strict=["posted"])
    assert apply_filters(make_job(posted_at=None), prefs, NOW) == "posted not stated"
