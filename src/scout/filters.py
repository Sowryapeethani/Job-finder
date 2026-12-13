"""Preference filters (stage 1 of matching).

Rule (decisions 0012, 0015): a preference set to "any" accepts everything, and a field the job
doesn't mention is never held against it. Only a field that IS mentioned and clearly breaks my
preference rejects the job. Each `check_*` returns None if the job passes, or a short reason.
"""

from datetime import UTC, datetime

from scout.config import ANY, Preferences, window_to_timedelta
from scout.countries import canonical_country, detect_countries
from scout.models import Job, SalaryPeriod

_YEARLY_FACTOR = {"hour": 2080, "month": 12, "year": 1}  # 2080 = 40 h/week x 52 weeks


def to_yearly(amount: float, period: SalaryPeriod) -> float:
    return amount * _YEARLY_FACTOR[period]


def check_blocklist(job: Job, prefs: Preferences) -> str | None:
    blocked = {name.casefold() for name in prefs.company_blocklist}
    return "company blocklisted" if job.company.casefold() in blocked else None


def check_job_type(job: Job, prefs: Preferences) -> str | None:
    if prefs.job_types == ANY or job.job_type is None:
        return None
    return None if job.job_type in prefs.job_types else "job type not wanted"


def check_level(job: Job, prefs: Preferences) -> str | None:
    if prefs.levels == ANY or job.level is None:
        return None  # unknown seniority is left for me to judge
    return None if job.level in prefs.levels else "level not wanted"


def check_location(job: Job, prefs: Preferences) -> str | None:
    if prefs.locations == ANY or not job.location:
        return None
    if job.remote and prefs.remote_ok:
        return None
    place = job.location.casefold()
    if any(wanted.casefold() in place for wanted in prefs.locations):
        return None
    return "location not wanted"


def check_country(job: Job, prefs: Preferences) -> str | None:
    """Applies to remote jobs too. A location with no recognisable country is not judged."""
    if prefs.countries == ANY or not job.location:
        return None
    found = detect_countries(job.location)
    if not found:
        return None
    wanted = {canonical_country(name) for name in prefs.countries}
    return None if found & wanted else "country not wanted"


def check_posted(job: Job, prefs: Preferences, now: datetime | None = None) -> str | None:
    window = window_to_timedelta(prefs.posted_within)
    if window is None or job.posted_at is None:
        return None  # no limit, or the posting has no date: not judged
    posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
    return "posted too long ago" if (now or datetime.now(UTC)) - posted > window else None


def check_yoe(job: Job, prefs: Preferences) -> str | None:
    if prefs.max_yoe == ANY or job.yoe_min is None:
        return None
    return "requires too many years of experience" if job.yoe_min > prefs.max_yoe else None


def check_salary(job: Job, prefs: Preferences) -> str | None:
    wanted = prefs.min_salary
    if wanted == ANY or job.salary_max is None or job.salary_period is None:
        return None
    if (job.salary_currency or "").upper() != wanted.currency.upper():
        return None  # different currency: we don't convert, so we don't judge
    job_top = to_yearly(job.salary_max, job.salary_period)
    my_min = to_yearly(wanted.min_amount, wanted.period)
    return "salary below minimum" if job_top < my_min else None


def _unknown_fields(job: Job) -> dict[str, bool]:
    """For each strict-able field: is the value missing from this job?"""
    return {
        "job_type": job.job_type is None,
        "level": job.level is None,
        "country": not (job.location and detect_countries(job.location)),
        "location": not job.location,
        "salary": job.salary_max is None,
        "yoe": job.yoe_min is None,
        "posted": job.posted_at is None,
    }


def check_strict(job: Job, prefs: Preferences) -> str | None:
    """Opt-in (`strict` in config): a field I listed there must be stated by the job."""
    unknown = _unknown_fields(job)
    for field in prefs.strict:
        if unknown[field]:
            return f"{field.replace('_', ' ')} not stated"
    return None


def apply_filters(job: Job, prefs: Preferences, now: datetime | None = None) -> str | None:
    """First failing reason, or None if the job passes every preference."""
    checks = (check_blocklist, check_job_type, check_level, check_location, check_country,
              check_yoe, check_salary, check_strict)
    for check in checks:
        reason = check(job, prefs)
        if reason:
            return reason
    return check_posted(job, prefs, now)
