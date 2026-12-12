"""Scoring how well a job matches my profile.

- keyword score: the share of my skills that appear in the job description as whole terms.
- embedding score: how close the job's *meaning* is to the best-matching parts of my profile.
- hybrid score: a weighted mix of the two.
"""

import re

from scout.embeddings import Embedder
from scout.models import Job
from scout.profile import Profile, ProfileChunk

# Groups of names for the same thing. Any member matches the whole group.
_ALIAS_GROUPS = [
    ["javascript", "js"],
    ["typescript", "ts"],
    ["machine learning", "ml"],
    ["natural language processing", "nlp"],
    ["postgresql", "postgres"],
    ["kubernetes", "k8s"],
    ["amazon web services", "aws"],
]
ALIASES: dict[str, list[str]] = {
    name: group for group in _ALIAS_GROUPS for name in group
}


def _term_pattern(term: str) -> re.Pattern:
    # Whole-term match: not glued to letters/digits/+/#/. on either side, so "Java" does not
    # match "JavaScript" while "C++", "C#" and ".NET" still work.
    return re.compile(rf"(?<![\w+#.]){re.escape(term)}(?![\w+#])", re.IGNORECASE)


def keyword_score(description: str, skills: list[str]) -> tuple[float, list[str]]:
    """Return (score between 0 and 1, the skills found) for one job description."""
    if not skills or not description:
        return 0.0, []
    matched = []
    for skill in skills:
        names = ALIASES.get(skill.casefold(), [skill])
        if any(_term_pattern(name).search(description) for name in names):
            matched.append(skill)
    return len(matched) / len(skills), matched


# ---- meaning-based score -----------------------------------------------------------------

# bge-small cosine similarities for "related" texts sit roughly between 0.4 and 0.8, so we
# stretch that range to 0-1 to make it comparable with the keyword score. Tuned in the eval.
SIM_FLOOR = 0.4
SIM_CEIL = 0.8
MAX_JOB_CHARS = 2000  # the model reads ~512 tokens; more text only slows it down


def job_text(job: Job) -> str:
    """What we embed for a job: its title and the start of its description."""
    return f"{job.title}. {job.description}"[:MAX_JOB_CHARS]


def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class ProfileIndex:
    """My profile chunks and their vectors, built once per run."""

    def __init__(self, chunks: list[ProfileChunk], vectors: list[list[float]]):
        self.chunks = chunks
        self.vectors = vectors

    @classmethod
    def build(cls, profile: Profile, embedder: Embedder) -> "ProfileIndex":
        texts = [f"{chunk.heading}: {chunk.text}" for chunk in profile.chunks]
        return cls(list(profile.chunks), embedder.embed(texts) if texts else [])

    def _similarities(self, job_vector: list[float]) -> list[float]:
        return [_dot(job_vector, v) for v in self.vectors]

    def score(self, job_vector: list[float]) -> float | None:
        """0-1: mean of the two best chunk similarities, stretched from [FLOOR, CEIL]."""
        sims = sorted(self._similarities(job_vector), reverse=True)[:2]
        if not sims:
            return None
        mean = sum(sims) / len(sims)
        return min(1.0, max(0.0, (mean - SIM_FLOOR) / (SIM_CEIL - SIM_FLOOR)))

    def top_chunks(self, job_vector: list[float], n: int) -> list[ProfileChunk]:
        """The n profile chunks closest to this job (used later to ground the Gemini note)."""
        ranked = sorted(zip(self._similarities(job_vector), self.chunks, strict=True),
                        key=lambda pair: pair[0], reverse=True)
        return [chunk for _, chunk in ranked[:n]]


def hybrid_score(keyword: float, embedding: float | None, w_keyword: float,
                 w_embedding: float) -> float:
    """Weighted mix of the two scores; the weights are normalised so they need not sum to 1.
    Without an embedding score (model not available) the keyword score is used alone."""
    if embedding is None:
        return keyword
    total = w_keyword + w_embedding
    return (w_keyword * keyword + w_embedding * embedding) / total if total else keyword
