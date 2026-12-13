"""Simplify's public GitHub lists of internships and new-grad jobs (SimplifyJobs on GitHub).

One JSON file per list, no key needed. Unlike Greenhouse this is not one company: each entry
names its own company, so a `companies:` row in config.yaml with `source: simplify` stands for a
whole list, and `slug` is the repository name:
  Summer2027-Internships   (summer internships)
  New-Grad-Positions       (new-grad roles)
The lists are mostly US jobs and have no job description, only a title, category and locations.
"""

import logging
from datetime import UTC, datetime

import requests

from scout.config import Company
from scout.models import Job, JobLevel, JobType, make_job_id
from scout.sources.base import SourceError, classify_error, get_json

log = logging.getLogger(__name__)

URL = "https://raw.githubusercontent.com/SimplifyJobs/{slug}/dev/.github/scripts/listings.json"
MAX_PLACES = 10  # some listings name every US state; keep the location text readable


def _location_text(places: list) -> str | None:
    places = [str(p) for p in places if p]
    if not places:
        return None
    shown = "; ".join(places[:MAX_PLACES])
    return shown + f" +{len(places) - MAX_PLACES} more" if len(places) > MAX_PLACES else shown


def _description(item: dict) -> str:
    """The lists have no description, so the little they do say becomes the text that is scored."""
    parts = []
    if item.get("category"):
        parts.append(f"Category: {item['category']}.")
    if item.get("terms"):
        parts.append(f"Term: {', '.join(map(str, item['terms']))}.")
    if item.get("degrees"):
        parts.append(f"Degrees: {', '.join(map(str, item['degrees']))}.")
    return " ".join(parts)


def parse_simplify(data: list, company: Company) -> list[Job]:
    """Active, visible listings with a title and link. Bad entries are skipped, not fatal."""
    internships = "intern" in company.slug.lower()
    jobs = []
    for item in data:
        if not isinstance(item, dict) or not (item.get("active") and item.get("is_visible")):
            continue
        if not (item.get("id") and item.get("title") and item.get("url")):
            continue
        places = item.get("locations") or []
        posted = item.get("date_posted")
        source_job_id = str(item["id"])
        jobs.append(Job(
            # The list name is part of the id: the same posting can be on both lists.
            id=make_job_id("simplify", f"{company.slug}:{item.get('company_name', '')}", source_job_id),
            source="simplify",
            source_job_id=source_job_id,
            company=str(item.get("company_name") or "unknown company"),
            title=str(item["title"]),
            location=_location_text(places),
            remote=any("remote" in str(p).lower() for p in places),
            description=_description(item),
            apply_url=str(item["url"]),
            posted_at=datetime.fromtimestamp(posted, UTC) if isinstance(posted, int | float) else None,
            # These lists are made for students and new graduates.
            job_type=JobType.INTERNSHIP if internships else JobType.FULL_TIME,
            level=JobLevel.ENTRY,
        ))
    return jobs


def fetch_simplify(session: requests.Session, company: Company) -> list[Job]:
    try:
        data = get_json(session, URL.format(slug=company.slug))
    except requests.RequestException as exc:
        raise SourceError(classify_error(exc, "simplify", company.name)) from exc
    except ValueError as exc:  # the body was not JSON
        raise SourceError(f"simplify: unexpected answer for {company.name}") from exc
    if not isinstance(data, list):
        raise SourceError(f"simplify: unexpected answer for {company.name} (not a list)")
    jobs = parse_simplify(data, company)
    log.info("simplify/%s: %d jobs", company.slug, len(jobs))
    return jobs
