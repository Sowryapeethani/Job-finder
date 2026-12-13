"""The short "why it fits" note shown for the best jobs.

Two sources:
- Gemini (needs GEMINI_API_KEY): reads the job and the two closest sections of my profile.
  Only those two sections are sent to Google, never the whole profile.
- Local: built from the skills that matched and the closest profile section. No network.
If Gemini is missing or fails for any reason, the local note is used, so a run never breaks.
"""

import logging
from typing import NamedTuple

import requests

from scout.embeddings import Embedder
from scout.matching import ProfileIndex, job_text
from scout.models import Job
from scout.profile import Profile

log = logging.getLogger(__name__)
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MAX_JOB_CHARS = 3000
GEMINI_TIMEOUT = 90  # seconds; the model "thinks" first, and 30s was too short (ReadTimeout)


class Note(NamedTuple):
    text: str
    source: str  # "gemini" or "local"


def _closest_sections(job: Job, profile: Profile, embedder: Embedder, n: int = 2):
    index = ProfileIndex.build(profile, embedder)
    return index.top_chunks(embedder.embed([job_text(job)])[0], n)


def local_note(job: Job, profile: Profile, embedder: Embedder) -> str:
    sections = _closest_sections(job, profile, embedder, 1)
    skills = (f"Matches your skills: {', '.join(job.matched_skills)}."
              if job.matched_skills else "No listed skill appears in the posting.")
    close = f" Closest to your {sections[0].heading} section." if sections else ""
    return skills + close


def gemini_note(job: Job, profile: Profile, embedder: Embedder, api_key: str, model: str,
                session: requests.Session) -> str | None:
    """A 2-3 sentence note from Gemini, or None if the call fails."""
    sections = "\n\n".join(f"## {c.heading}\n{c.text}"
                           for c in _closest_sections(job, profile, embedder))
    prompt = (
        "In 2-3 plain sentences, say why this job does or does not fit this candidate. "
        "Use only facts present below; do not invent experience. Mention one gap if there is one.\n\n"
        f"JOB: {job.title} at {job.company} ({job.location or 'location not listed'})\n"
        f"{job.description[:MAX_JOB_CHARS]}\n\nCANDIDATE (closest profile sections):\n{sections}"
    )
    try:
        response = session.post(
            GEMINI_URL.format(model=model),
            headers={"x-goog-api-key": api_key},  # in a header so it never lands in a URL or log
            json={"contents": [{"parts": [{"text": prompt}]}]},
            timeout=GEMINI_TIMEOUT,
        )
        response.raise_for_status()
        text = response.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (requests.RequestException, ValueError, KeyError, IndexError, TypeError) as exc:
        log.warning("Gemini note failed (%s); using the local note", type(exc).__name__)
        return None
    return text or None


def make_notes(jobs: list[Job], profile: Profile, embedder: Embedder, api_key: str | None,
               model: str, session: requests.Session) -> dict[str, Note]:
    notes: dict[str, Note] = {}
    for job in jobs:
        text = gemini_note(job, profile, embedder, api_key, model, session) if api_key else None
        notes[job.id] = (Note(text, "gemini") if text
                         else Note(local_note(job, profile, embedder), "local"))
    return notes
