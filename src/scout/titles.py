"""Classifying a job title as entry / mid / specialist from its seniority words.

The word -> class table is a small CSV collected once from public career-level guides (see the
comments at the top of `data/title_yoe.csv`) and stored in the project, so no internet is
needed when running. A title with no clear seniority word stays unknown (`None`) and is shown
to me to judge, never guessed.
"""

import csv
import re
from functools import lru_cache
from importlib import resources

from scout.models import JobLevel

_ORDER = {JobLevel.ENTRY: 0, JobLevel.MID: 1, JobLevel.SPECIALIST: 2}
_INTERN = re.compile(r"\b(intern(ship)?s?|trainee|apprentice|co-?op)\b", re.IGNORECASE)


@lru_cache(maxsize=1)
def _rules() -> list[tuple[re.Pattern, JobLevel]]:
    text = resources.files("scout").joinpath("data/title_yoe.csv").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    return [(re.compile(row["pattern"], re.IGNORECASE), JobLevel(row["level"]))
            for row in csv.DictReader(lines)]


def level_from_title(title: str) -> JobLevel | None:
    """entry / mid / specialist from the title, or None if no seniority word is found."""
    if _INTERN.search(title):
        return JobLevel.ENTRY  # an intern is always entry level
    matched = [level for pattern, level in _rules() if pattern.search(title)]
    return max(matched, key=_ORDER.__getitem__) if matched else None
