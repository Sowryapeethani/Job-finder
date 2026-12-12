"""Shared test helpers (fixtures). pytest finds this file automatically."""

import json
from pathlib import Path

import pytest

from scout.models import Job

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def fixture_json():
    """The saved Greenhouse sample response, as a dict."""
    return json.loads((FIXTURES / "greenhouse_acme.json").read_text(encoding="utf-8"))


@pytest.fixture
def make_job():
    """Factory: make_job(title="X", location="Y") -> a Job with sensible defaults."""

    def _make(**overrides) -> Job:
        base = {"id": "job1", "source": "greenhouse", "source_job_id": "1", "company": "Acme",
                "title": "Software Engineer", "apply_url": "https://example.com/apply"}
        base.update(overrides)
        return Job(**base)

    return _make


# ---- helpers for pipeline / CLI tests ---------------------------------------------------------

import json as _json
from datetime import UTC, datetime

import responses as _responses

from scout.config import Company, Preferences, Scoring, Settings
from scout.profile import Profile

NOW = datetime(2026, 12, 12, 9, 0, tzinfo=UTC)
GH_URL = "https://boards-api.greenhouse.io/v1/boards/{}/jobs?content=true"


@pytest.fixture
def sample_profile() -> Profile:
    return Profile(chunks=[], skills=["Python", "SQL"])


@pytest.fixture
def settings_factory(fixture_json):
    """settings_factory(tmp_path, extra_broken=False, max_yoe="any") -> Settings.

    Also registers fake Greenhouse responses (the caller must use @responses.activate)."""

    def _make(tmp_path, extra_broken: bool = False, max_yoe="any") -> Settings:
        companies = [Company(name="Acme", source="greenhouse", slug="acme")]
        _responses.get(GH_URL.format("acme"), json=fixture_json)
        if extra_broken:
            companies.append(Company(name="Broken", source="greenhouse", slug="broken"))
            _responses.get(GH_URL.format("broken"), status=404)
        prefs = Preferences(locations="any", remote_ok=True, min_salary="any",
                            max_yoe=max_yoe, job_types="any")
        return Settings(companies=companies, preferences=prefs, scoring=Scoring(),
                        db_path=tmp_path / "jobs.db", lock_path=tmp_path / "run.lock")

    return _make


def write_config(tmp_path, blank_prefs: bool = False) -> Path:
    prefs = ("preferences: {locations: , remote_ok: , min_salary: , max_yoe: , job_types: }"
             if blank_prefs else
             "preferences: {locations: any, remote_ok: true, min_salary: any, "
             "max_yoe: any, job_types: any}")
    path = tmp_path / "config.yaml"
    path.write_text(
        "companies:\n  - {name: Acme, source: greenhouse, slug: acme}\n"
        f"{prefs}\n"
        f"db_path: {_json.dumps(str(tmp_path / 'jobs.db'))}\n"
        f"lock_path: {_json.dumps(str(tmp_path / 'run.lock'))}\n",
        encoding="utf-8")
    return path


def write_profile(tmp_path) -> Path:
    path = tmp_path / "profile.md"
    path.write_text("## Skills\n- Python\n- SQL\n", encoding="utf-8")
    return path


class FakeEmbedder:
    """A tiny stand-in for the real model: hashes words into a 64-number vector.
    Texts that share words get similar vectors, which is enough to test the maths."""

    def embed(self, texts):
        import hashlib
        import math
        import re

        vectors = []
        for text in texts:
            vec = [0.0] * 64
            for word in re.findall(r"[a-z]+", text.lower()):
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % 64] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            vectors.append([x / norm for x in vec])
        return vectors


@pytest.fixture
def fake_embedder():
    return FakeEmbedder()
