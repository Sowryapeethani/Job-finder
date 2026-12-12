import pytest

from scout.matching import keyword_score


def test_keyword_score_basic():
    s, m = keyword_score("We use Python and SQL daily", ["Python", "SQL", "Go"])
    assert m == ["Python", "SQL"] and s == pytest.approx(2 / 3)


def test_keyword_score_boundaries():
    assert keyword_score("JavaScript only", ["Java"]) == (0.0, [])
    assert keyword_score("Modern C++ and C#", ["C++", "C#"])[1] == ["C++", "C#"]


def test_keyword_score_alias():
    assert keyword_score("Experience with ML pipelines", ["Machine Learning"])[1] == [
        "Machine Learning"]


def test_keyword_score_empty_description():
    assert keyword_score("", ["Python"]) == (0.0, [])


def test_keyword_score_no_skills():
    assert keyword_score("Python", []) == (0.0, [])


# ---- meaning-based (embedding) score -----------------------------------------------------

from scout.matching import ProfileIndex, hybrid_score, job_text
from scout.profile import Profile, ProfileChunk

ML_PROFILE = Profile(
    chunks=[ProfileChunk("Projects", "machine learning models python pytorch training"),
            ProfileChunk("Experience", "teaching assistant labs grading students")],
    skills=["Python"])


def test_related_job_scores_higher_than_unrelated(fake_embedder, make_job):
    index = ProfileIndex.build(ML_PROFILE, fake_embedder)
    related = make_job(title="Machine learning engineer", description="python pytorch models")
    unrelated = make_job(title="Barista", description="coffee espresso milk")
    s_related, s_unrelated = index.score(fake_embedder.embed([job_text(related)])[0]), \
        index.score(fake_embedder.embed([job_text(unrelated)])[0])
    assert 0.0 <= s_unrelated < s_related <= 1.0


def test_index_with_no_chunks_gives_no_score(fake_embedder):
    index = ProfileIndex.build(Profile(chunks=[], skills=["Python"]), fake_embedder)
    assert index.score(fake_embedder.embed(["anything"])[0]) is None


def test_top_chunks_returns_best_matching_chunks(fake_embedder):
    index = ProfileIndex.build(ML_PROFILE, fake_embedder)
    best = index.top_chunks(fake_embedder.embed(["pytorch models"])[0], 1)
    assert best[0].heading == "Projects"


def test_job_text_truncates_long_descriptions(make_job):
    text = job_text(make_job(title="T", description="x" * 5000))
    assert text.startswith("T. ") and len(text) <= 2000


def test_hybrid_score_mixes_and_falls_back():
    assert hybrid_score(0.5, 1.0, w_keyword=0.3, w_embedding=0.7) == pytest.approx(0.85)
    assert hybrid_score(0.5, None, w_keyword=0.3, w_embedding=0.7) == 0.5   # no embedding: keyword only
    assert hybrid_score(0.5, 1.0, w_keyword=1, w_embedding=1) == pytest.approx(0.75)  # weights normalised
