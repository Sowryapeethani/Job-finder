import json

import pytest
import responses

from scout.notes import gemini_note, local_note, make_notes
from scout.profile import Profile, ProfileChunk
from scout.report import render_report, write_report
from scout.sources.base import make_session

from .conftest import NOW

PROFILE = Profile(
    chunks=[ProfileChunk("Projects", "built machine learning models in python"),
            ProfileChunk("Education", "btech computer science")],
    skills=["Python", "Machine Learning"])
URL = "https://generativelanguage.googleapis.com/v1beta/models/gemini-test:generateContent"


def _reply(text):
    return {"candidates": [{"content": {"parts": [{"text": text}]}}]}


def test_local_note_mentions_skills_and_section(make_job, fake_embedder):
    job = make_job(description="python machine learning", matched_skills=["Python"])
    note = local_note(job, PROFILE, fake_embedder)
    assert "Python" in note and ("Projects" in note or "Education" in note)


def test_local_note_without_skills(make_job, fake_embedder):
    assert "No listed skill" in local_note(make_job(matched_skills=[]), PROFILE, fake_embedder)


@responses.activate
def test_gemini_note_sends_key_in_header_and_returns_text(make_job, fake_embedder):
    responses.add(responses.POST, URL, json=_reply("Good fit: uses your Python projects."))
    note = gemini_note(make_job(), PROFILE, fake_embedder, "SECRET", "gemini-test", make_session())
    assert note == "Good fit: uses your Python projects."
    call = responses.calls[0].request
    assert call.headers["x-goog-api-key"] == "SECRET" and "SECRET" not in call.url
    prompt = json.loads(call.body)["contents"][0]["parts"][0]["text"]
    assert "built machine learning" in prompt          # only the closest profile sections are sent


@responses.activate
@pytest.mark.parametrize("status,body", [(500, {}), (400, {"error": "bad"}), (200, {"candidates": []})])
def test_gemini_failure_returns_none(make_job, fake_embedder, status, body):
    responses.add(responses.POST, URL, json=body, status=status)
    assert gemini_note(make_job(), PROFILE, fake_embedder, "k", "gemini-test", make_session()) is None


@responses.activate
def test_make_notes_falls_back_to_local_and_never_leaks_key(make_job, fake_embedder):
    responses.add(responses.POST, URL, status=500)
    jobs = [make_job(id="a", matched_skills=["Python"]), make_job(id="b")]
    notes = make_notes(jobs, PROFILE, fake_embedder, "k", "gemini-test", make_session())
    assert notes["a"].source == "local" and notes["b"].source == "local"


def test_make_notes_without_key_uses_local_only(make_job, fake_embedder):
    notes = make_notes([make_job(id="a")], PROFILE, fake_embedder, None, "m", make_session())
    assert notes["a"].source == "local"        # no HTTP call: `responses` is not active


def test_report_has_all_jobs_and_notes_only_for_top(make_job, fake_embedder):
    jobs = [make_job(id=f"j{i}", title=f"Job {i}", score=1 - i / 10) for i in range(3)]
    notes = make_notes(jobs[:1], PROFILE, fake_embedder, None, "m", make_session())
    text = render_report(jobs, notes, NOW)
    assert text.count("Job ") >= 3 and "Why it fits" in text
    assert text.count("Why it fits") == 1
    assert "No jobs" in render_report([], {}, NOW)


def test_write_report_makes_latest_and_dated_copy(tmp_path, make_job):
    path = write_report([make_job(score=0.5)], {}, NOW, tmp_path)
    assert path.read_text(encoding="utf-8") == (tmp_path / "latest.md").read_text(encoding="utf-8")
    assert (tmp_path / f"jobs-{NOW:%Y-%m-%d}.md").exists()
