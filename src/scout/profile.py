"""Loading my profile (a markdown file) and splitting it into chunks and a skills list.

The real profile lives in data/private/profile.md (never committed). `data/profile.sample.md`
shows the expected shape: `## Section` headings, with skills as bullets under `## Skills`.
"""

import re
from pathlib import Path
from typing import NamedTuple


class ProfileError(Exception):
    """The profile is missing or incomplete. `str(error)` tells the user what to do."""


class ProfileChunk(NamedTuple):
    heading: str
    text: str


class Profile(NamedTuple):
    chunks: list[ProfileChunk]
    skills: list[str]


def load_profile(path: Path) -> Profile:
    path = Path(path)
    if not path.exists():
        raise ProfileError(
            f"Profile not found at {path}. "
            "Copy data/profile.sample.md to data/private/profile.md and fill it in."
        )
    text = path.read_text(encoding="utf-8-sig")  # tolerate a BOM
    if not text.strip():
        raise ProfileError(f"Profile at {path} is empty. Fill it in (see data/profile.sample.md).")

    chunks: list[ProfileChunk] = []
    heading, lines = "Intro", []

    def flush():
        body = "\n".join(lines).strip()
        if body:
            chunks.append(ProfileChunk(heading, body))

    for line in text.splitlines():
        if line.startswith("## "):
            flush()
            heading, lines = line[3:].strip(), []
        else:
            lines.append(line)
    flush()

    skills: list[str] = []
    for chunk in chunks:
        if chunk.heading.casefold() == "skills":
            for line in chunk.text.splitlines():
                if re.match(r"\s*[-*]\s+", line):
                    item = re.sub(r"^\s*[-*]\s+", "", line)
                    skills += [part.strip() for part in item.split(",") if part.strip()]
    if not skills:
        raise ProfileError(
            "Profile has no skills. Add a '## Skills' section with one skill per bullet."
        )
    return Profile(chunks, skills)
