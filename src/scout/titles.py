"""Guessing years of experience from a job title ("Senior ..." means about 3+ years).

The word -> years table is a small CSV collected once from public career-level guides (see the
comments at the top of `data/title_yoe.csv`) and stored in the project, so no internet is
needed when running. Used only when the job description itself doesn't state years.
"""

import csv
import re
from functools import lru_cache
from importlib import resources


@lru_cache(maxsize=1)
def _rules() -> list[tuple[re.Pattern, int]]:
    text = resources.files("scout").joinpath("data/title_yoe.csv").read_text(encoding="utf-8")
    lines = [line for line in text.splitlines() if line.strip() and not line.startswith("#")]
    rows = csv.DictReader(lines)
    return [(re.compile(row["pattern"], re.IGNORECASE), int(row["min_yoe"])) for row in rows]


def yoe_from_title(title: str) -> int | None:
    """Minimum years implied by the title, or None if no seniority word is found."""
    matched = [years for pattern, years in _rules() if pattern.search(title)]
    if not matched:
        return None
    # Intern / trainee / junior words are the only rows worth 0; an intern is always 0.
    if re.search(r"\b(intern(ship)?s?|trainee|apprentice|co-?op)\b", title, re.IGNORECASE):
        return 0
    return max(matched)
