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
    # SDE / MTS numbers follow the engineer levels: 1 entry, 2 mid, 3 and up specialist
    ("SDE 1", E), ("SDE-I", E), ("SDE II", M), ("SDE 2 - Backend", M), ("SDE III", S), ("SDE 4", S),
    ("MTS 1", E), ("MTS-2", M), ("MTS 3, Kernel", S), ("Member of Technical Staff I", E),
    ("Member of Technical Staff II - Firmware", M), ("Member of Technical Staff 3", S),
    ("Member of Technical Staff 5", S), ("SDET 2", M), ("SWE 1", E),
    ("MTS I/O Performance", None),           # "I" here is not a level
    ("MTS in Test", None),
    ("MTS 12 months contract", None),        # only a small number counts as a level
    # "Staff" before other professional words is seniority too
    ("Staff Web Application Security Specialist", S),
    ("Staff Machine Learning Manager", S),
    ("Staff Technical Consultant", S),
])
def test_level_from_title(title, expected):
    assert level_from_title(title) == expected
