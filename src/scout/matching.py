"""Scoring how well a job matches my profile. Plan 1: keyword score only.

Keyword score = the share of my skills that appear in the job description as whole terms.
"""

import re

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
