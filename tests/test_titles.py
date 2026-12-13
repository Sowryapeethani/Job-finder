import pytest

from scout.titles import yoe_from_title


@pytest.mark.parametrize("title,expected", [
    ("Software Engineering Intern", 0),
    ("Graduate Software Engineer", 0),
    ("Junior Data Analyst", 0),
    ("Software Engineer I", 0),
    ("Software Engineer II", 2),
    ("Software Engineer III", 3),
    ("Senior Software Engineer", 3),
    ("Sr. Solutions Architect", 5),      # senior 3, architect 5: highest wins,
    ("Staff Software Engineer", 5),
    ("Principal Engineer", 8),
    ("Engineering Manager", 3),
    ("Director of Engineering", 7),
    ("VP of Engineering", 15),
    ("Senior Staff Engineer", 5),            # highest matching row wins
    ("Senior Manager Intern", 0),            # an intern word always means 0
    ("Member of Technical Staff - FlashArray", 3),
    ("Member of Technical Staff, Software Engineer", 3),   # not "Staff Engineer" (5)
    ("Senior Member of Technical Staff", 3),
    ("Software Engineer", None),
    ("Staff Accountant", None),              # "staff" without an engineering word is not seniority
    ("Lead Generation Specialist", None),    # plain "lead" is not seniority
])
def test_yoe_from_title(title, expected):
    assert yoe_from_title(title) == expected
