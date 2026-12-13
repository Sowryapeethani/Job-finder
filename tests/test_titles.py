import pytest

from scout.models import JobLevel
from scout.titles import level_from_title

E, M, S = JobLevel.ENTRY, JobLevel.MID, JobLevel.SPECIALIST


@pytest.mark.parametrize("title,expected", [
    ("Software Engineering Intern", E),
    ("Graduate Software Engineer", E),
    ("Junior Data Analyst", E),
    ("Software Engineer I", E),
    ("Software Engineer II", M),
    ("Mid-level Backend Developer", M),
    ("Engineering Manager", M),
    ("Software Engineer III", S),
    ("Senior Software Engineer", S),
    ("Sr. Solutions Architect", S),
    ("Staff Software Engineer", S),
    ("Principal Engineer", S),
    ("Director of Engineering", S),
    ("VP of Engineering", S),
    ("Senior Staff Engineer", S),            # highest class wins
    ("Senior Manager Intern", E),            # an intern word always means entry
    ("Software Engineer", None),
    ("Member of Technical Staff - FlashArray", None),   # unclear: left to my own judgement
    ("MTS - Performance Engineering", None),
    ("Staff Accountant", None),              # "staff" without an engineering word is not seniority
    ("Lead Generation Specialist", None),    # plain "lead" is not seniority
])
def test_level_from_title(title, expected):
    assert level_from_title(title) == expected
