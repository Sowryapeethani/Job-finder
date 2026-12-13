import json

import pytest
import requests
import responses

from scout.config import Company
from scout.models import JobLevel, JobType
from scout.sources.base import SourceError, make_session
from scout.sources.simplify import fetch_simplify, parse_simplify

from .conftest import FIXTURES

INTERNS = Company(name="Simplify Internships", source="simplify", slug="Summer2027-Internships")
NEWGRAD = Company(name="Simplify New Grad", source="simplify", slug="New-Grad-Positions")
URL = ("https://raw.githubusercontent.com/SimplifyJobs/Summer2027-Internships/dev/"
       ".github/scripts/listings.json")


@pytest.fixture
def data():
    return json.loads((FIXTURES / "simplify_sample.json").read_text(encoding="utf-8"))


def test_only_active_visible_complete_listings(data):
    jobs = parse_simplify(data, INTERNS)
    assert [j.source_job_id for j in jobs] == ["a1", "a5"]   # inactive, hidden and link-less skipped


def test_fields_are_mapped(data):
    job = parse_simplify(data, INTERNS)[0]
    assert (job.company, job.title, job.apply_url) == ("Acme", "ML Intern", "https://acme.example/jobs/1")
    assert job.location == "Bangalore, India; Remote" and job.remote is True
    assert job.posted_at.year == 2025 and job.posted_at.tzinfo is not None
    assert "AI/ML/Data" in job.description and "Summer 2027" in job.description
    assert job.source == "simplify"


def test_internship_and_new_grad_lists_set_type_and_level(data):
    assert parse_simplify(data, INTERNS)[0].job_type is JobType.INTERNSHIP
    new_grad = parse_simplify(data, NEWGRAD)[0]
    assert new_grad.job_type is JobType.FULL_TIME and new_grad.level is JobLevel.ENTRY


def test_long_location_list_is_capped_and_missing_date_is_none(data):
    job = parse_simplify(data, INTERNS)[1]
    assert job.location.count(";") == 9 and job.location.endswith("more")  # 10 places + "+N more"
    assert job.posted_at is None


def test_same_listing_in_two_lists_gets_different_ids(data):
    assert parse_simplify(data, INTERNS)[0].id != parse_simplify(data, NEWGRAD)[0].id


def test_garbage_entries_are_skipped_not_fatal():
    assert parse_simplify([None, 5, "x", {}, {"id": "z", "active": True, "is_visible": True}], INTERNS) == []


@responses.activate
def test_fetch_ok(data):
    responses.get(URL, json=data)
    assert len(fetch_simplify(make_session(), INTERNS)) == 2


@responses.activate
def test_fetch_errors_become_source_errors():
    responses.get(URL, body=requests.ConnectionError())
    with pytest.raises(SourceError, match="can't reach simplify"):
        fetch_simplify(make_session(), INTERNS)


@responses.activate
def test_fetch_wrong_shape_is_a_source_error():
    responses.get(URL, json={"not": "a list"})
    with pytest.raises(SourceError, match="unexpected"):
        fetch_simplify(make_session(), INTERNS)
