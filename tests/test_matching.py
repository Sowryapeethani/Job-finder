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
