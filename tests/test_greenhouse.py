import pytest
import requests
import responses

from scout.config import Company
from scout.models import make_job_id
from scout.sources.base import SourceError, make_session
from scout.sources.greenhouse import fetch_greenhouse, parse_greenhouse

URL = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"
CO = Company(name="Nope", source="greenhouse", slug="nope")


def test_parse_greenhouse_maps_fields(fixture_json):
    jobs = parse_greenhouse(fixture_json, Company(name="Acme", source="greenhouse", slug="acme"))
    assert len(jobs) == 3
    assert jobs[0].description == "Python & SQL" and jobs[0].remote is False
    assert jobs[0].posted_at is not None
    assert jobs[1].remote is True
    assert jobs[2].description == "" and jobs[2].posted_at is None
    assert jobs[0].id == make_job_id("greenhouse", "Acme", jobs[0].source_job_id)


@responses.activate
def test_fetch_greenhouse_ok(fixture_json):
    responses.get(URL.format("acme"), json=fixture_json)
    jobs = fetch_greenhouse(make_session(), Company(name="Acme", source="greenhouse", slug="acme"))
    assert jobs[0].title == "Software Engineering Intern"


@responses.activate
def test_fetch_errors_classified():
    responses.get(URL.format("nope"), status=404)
    with pytest.raises(SourceError, match=r"Nope board not found on greenhouse \(check the slug"):
        fetch_greenhouse(make_session(), CO)


@responses.activate
def test_fetch_connection_error_message():
    responses.get(URL.format("nope"), body=requests.ConnectionError())
    with pytest.raises(SourceError, match="can't reach greenhouse"):
        fetch_greenhouse(make_session(), CO)


@responses.activate
def test_fetch_timeout_message():
    responses.get(URL.format("nope"), body=requests.Timeout())
    with pytest.raises(SourceError, match="timed out"):
        fetch_greenhouse(make_session(), CO)


@responses.activate
def test_fetch_server_error_message():
    responses.get(URL.format("nope"), status=503)
    with pytest.raises(SourceError, match=r"having problems \(HTTP 503\)"):
        fetch_greenhouse(make_session(), CO)


def test_make_session_sets_user_agent():
    assert make_session().headers["User-Agent"] == "job-scout/0.1 (personal portfolio project)"
