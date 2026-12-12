"""Greenhouse job boards: https://boards-api.greenhouse.io (public, no key needed)."""

import logging
from datetime import datetime

import requests

from scout.config import Company
from scout.models import Job, make_job_id
from scout.sources.base import SourceError, classify_error, get_json
from scout.text import html_to_text

log = logging.getLogger(__name__)

URL = "https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true"


def _parse_date(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def parse_greenhouse(data: dict, company: Company) -> list[Job]:
    """Convert Greenhouse's JSON into Job objects. Pure function: easy to test with a saved file."""
    jobs = []
    for item in data.get("jobs", []):
        location = (item.get("location") or {}).get("name")
        source_job_id = str(item["id"])
        jobs.append(Job(
            id=make_job_id("greenhouse", company.name, source_job_id),
            source="greenhouse",
            source_job_id=source_job_id,
            company=company.name,
            title=item["title"],
            location=location,
            remote="remote" in (location or "").lower(),
            description=html_to_text(item.get("content")),
            apply_url=item["absolute_url"],
            posted_at=_parse_date(item.get("first_published") or item.get("updated_at")),
        ))
    return jobs


def fetch_greenhouse(session: requests.Session, company: Company) -> list[Job]:
    """Download and parse one company's board. Failures become a SourceError with a clear message."""
    try:
        data = get_json(session, URL.format(slug=company.slug))
    except requests.RequestException as exc:
        raise SourceError(classify_error(exc, "greenhouse", company.name)) from exc
    jobs = parse_greenhouse(data, company)
    log.info("greenhouse/%s: %d jobs", company.slug, len(jobs))
    return jobs
