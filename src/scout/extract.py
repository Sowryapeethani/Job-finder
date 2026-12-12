"""Pulling job type, salary and years of experience out of free text with simple regex rules.

Rule of thumb (decision 0015): if the text is unclear, return None ("not mentioned") so the
filters leave the job alone instead of guessing.
"""

import re
from typing import NamedTuple

from scout.models import Job, JobType, SalaryPeriod
from scout.titles import yoe_from_title


class SalaryInfo(NamedTuple):
    min: float
    max: float
    currency: str
    period: SalaryPeriod


# ---- job type -------------------------------------------------------------------------------

_JOB_TYPE_RULES = [
    (re.compile(r"\bintern(ship)?s?\b", re.IGNORECASE), JobType.INTERNSHIP),
    (re.compile(r"\bpart[- ]time\b", re.IGNORECASE), JobType.PART_TIME),
    (re.compile(r"\bcontract(or)?s?\b", re.IGNORECASE), JobType.CONTRACT),
    (re.compile(r"\bfull[- ]time\b", re.IGNORECASE), JobType.FULL_TIME),
]


def parse_job_type(text: str) -> JobType | None:
    """The job type named in the text, or None if none is named OR several different ones are
    (e.g. "full-time ... you will mentor interns"): then we can't tell, so we say unknown."""
    found = {job_type for pattern, job_type in _JOB_TYPE_RULES if pattern.search(text)}
    return found.pop() if len(found) == 1 else None


# ---- salary ---------------------------------------------------------------------------------

_CURRENCIES = {"$": "USD", "US$": "USD", "USD": "USD", "£": "GBP", "GBP": "GBP", "€": "EUR",
               "EUR": "EUR", "₹": "INR", "INR": "INR", "C$": "CAD", "CAD": "CAD"}
_CUR = r"(?:C\$|US\$|\$|£|€|₹|USD|GBP|EUR|INR|CAD)"
_NUM = r"(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s?([kK](?![A-Za-z]))?"
_SALARY = re.compile(
    rf"(?P<cur>{_CUR})\s?{_NUM}(?:\s?(?:-|–|—|to)\s?{_CUR}?\s?(?P<n2>\d{{1,3}}(?:,\d{{3}})+|\d+(?:\.\d+)?)\s?(?P<k2>[kK](?![A-Za-z]))?)?"
)
_PERIODS: list[tuple[re.Pattern, SalaryPeriod]] = [
    (re.compile(r"/\s?h(?:ou)?r|per hour|an hour|hourly|/hour", re.IGNORECASE), "hour"),
    (re.compile(r"/\s?mo(?:nth)?|per month|a month|monthly", re.IGNORECASE), "month"),
    (re.compile(r"/\s?y(?:ea)?r|per year|a year|annually|per annum|p\.a\.", re.IGNORECASE), "year"),
]


def _period_after(text: str, end: int) -> SalaryPeriod | None:
    window = text[end:end + 30]
    for pattern, period in _PERIODS:
        if pattern.search(window):
            return period
    return None


def parse_salary(text: str) -> SalaryInfo | None:
    candidates: set[SalaryInfo] = set()
    for m in _SALARY.finditer(text):
        low = float(m.group(2).replace(",", ""))
        k1 = bool(m.group(3))
        if m.group("n2"):
            high = float(m.group("n2").replace(",", ""))
            k2 = bool(m.group("k2"))
            if k2 and not k1 and low < 1000:  # "$120-140k": the k applies to both numbers
                k1 = True
        else:
            high, k2 = low, k1
        low *= 1000 if k1 else 1
        high *= 1000 if k2 else 1
        period = _period_after(text, m.end())
        if period is None and (k1 or k2):
            period = "year"  # "$120k" on its own is a yearly figure
        if period is None:
            continue  # amount without a period (e.g. "$100 million funding"): unclear, ignore it
        if high < low:
            return None  # nonsense range: treat the whole salary as unclear
        candidates.add(SalaryInfo(low, high, _CURRENCIES[m.group("cur")], period))
    return candidates.pop() if len(candidates) == 1 else None  # several different figures: unclear


# ---- years of experience ---------------------------------------------------------------------

_YOE = re.compile(
    r"(\d{1,2})\s*(?:\+|(?:-|–|to)\s*\d{1,2})?\s*years?\b(?=.{0,40}experience)", re.IGNORECASE | re.DOTALL
)


def parse_yoe(text: str) -> int | None:
    """Smallest 'N years ... experience' number in the text (the lowest bar is what filters use)."""
    numbers = [int(m.group(1)) for m in _YOE.finditer(text)]
    numbers = [n for n in numbers if n <= 20]
    return min(numbers) if numbers else None


# ---- put it together -------------------------------------------------------------------------


def enrich(job: Job) -> Job:
    """Return a copy of the job with job type, salary and YOE filled in where still unknown."""
    updates: dict = {}
    if job.job_type is None:
        updates["job_type"] = parse_job_type(job.title) or parse_job_type(job.description)
    if job.salary_min is None and job.salary_max is None:
        salary = parse_salary(job.description)
        if salary:
            updates.update(salary_min=salary.min, salary_max=salary.max,
                           salary_currency=salary.currency, salary_period=salary.period)
    if job.yoe_min is None:
        # The description's own number wins; otherwise guess from the title ("Senior" = 3+).
        updates["yoe_min"] = parse_yoe(job.description)
        if updates["yoe_min"] is None:
            updates["yoe_min"] = yoe_from_title(job.title)
    return job.model_copy(update=updates)
