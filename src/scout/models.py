"""The shared data shapes of the project.

`Job` is the one object every stage passes along: sources create it, filters and scoring
fill in fields, the database stores it. Pydantic checks the types for us, so a typo in a
field name or a wrong type fails loudly instead of silently corrupting data.
"""

import hashlib
from datetime import datetime
from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field

SalaryPeriod = Literal["year", "month", "hour"]


class JobType(str, Enum):
    FULL_TIME = "full_time"
    PART_TIME = "part_time"
    INTERNSHIP = "internship"
    CONTRACT = "contract"


class JobLevel(str, Enum):
    """How senior a role looks from its title (decision 0021). Unknown is `None`."""

    ENTRY = "entry"            # intern, graduate, junior, level I
    MID = "mid"                # level II, mid-level, manager
    SPECIALIST = "specialist"  # senior, staff, principal, lead, architect, director and above


class JobStatus(str, Enum):
    NEW = "new"            # seen, passed the filters, not yet sent in a digest
    FILTERED = "filtered"  # rejected by a preference filter (see `filter_reason`)
    SENT = "sent"          # included in a digest already
    EXPIRED = "expired"    # not seen for a while: the posting is probably gone


class Job(BaseModel):
    id: str
    source: str
    source_job_id: str
    company: str
    title: str
    location: str | None = None
    remote: bool = False
    description: str = ""
    apply_url: str
    posted_at: datetime | None = None
    first_seen: datetime | None = None
    last_seen: datetime | None = None
    status: JobStatus = JobStatus.NEW
    filter_reason: str | None = None
    score: float | None = None
    keyword_score: float | None = None
    embedding_score: float | None = None
    matched_skills: list[str] = Field(default_factory=list)
    # Fields below are None when the posting doesn't say (decision 0012: unknown = not evaluated)
    job_type: JobType | None = None
    level: JobLevel | None = None
    salary_min: float | None = None
    salary_max: float | None = None
    salary_currency: str | None = None
    salary_period: SalaryPeriod | None = None
    yoe_min: int | None = None


def make_job_id(source: str, company: str, source_job_id: str) -> str:
    """Stable id for a job: the same posting always gets the same id, so we can spot repeats."""
    raw = f"{source}:{company}:{source_job_id}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
