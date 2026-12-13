"""Loading and checking `config.yaml`.

All the knobs of the project (which companies, my preferences, scoring settings) live in one
YAML file so they can change without touching code. Pydantic validates the values.

Preferences must be filled in on purpose (decision 0015): a blank means "I forgot", while
the word `any` means "don't restrict this".
"""

import re
from datetime import timedelta
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ValidationError, field_validator

from scout.models import JobLevel, JobType, SalaryPeriod

ANY = "any"

# Optional preference fields: blank or "any" means no restriction.
OPTIONAL_PREFERENCES = ["countries", "levels", "posted_within"]

# The preference fields that must be filled in (or set to `any`), in the order we report them.
REQUIRED_PREFERENCES = ["locations", "remote_ok", "min_salary", "max_yoe", "job_types"]


_WINDOW = re.compile(r"^(\d+)?\s*(h|hr|hrs|hour|hours|d|day|days|w|wk|week|weeks|m|mo|month|months|y|year|years)$")
_UNIT_HOURS = {"h": 1, "d": 24, "w": 24 * 7, "m": 24 * 30, "y": 24 * 365}


def window_to_timedelta(text: str) -> timedelta | None:
    """'any' -> None; '24h', '3d', 'week', '2 weeks', 'month', '3months', 'year' -> a duration."""
    value = text.strip().casefold()
    if value == ANY:
        return None
    match = _WINDOW.match(value)
    if not match:
        raise ValueError(
            f"posted_within '{text}' is not understood. Use any, or things like 24h, 3d, week, "
            "2 weeks, month, 3months, year."
        )
    count = int(match.group(1) or 1)
    return timedelta(hours=count * _UNIT_HOURS[match.group(2)[0]])


class ConfigError(Exception):
    """config.yaml is not valid. `str(error)` says which setting is wrong."""


class PreferencesNotFilled(Exception):
    """Raised when some preferences in config.yaml are blank."""

    def __init__(self, fields: list[str]):
        self.fields = fields
        super().__init__(
            "Fill in these preferences in config.yaml (or write 'any' to accept everything): "
            + ", ".join(fields)
        )


class Company(BaseModel):
    name: str
    source: Literal["greenhouse", "lever", "simplify"]
    slug: str  # the company's name in the job-board URL


class SalaryPref(BaseModel):
    min_amount: float
    currency: str = "USD"
    period: SalaryPeriod = "year"


class Preferences(BaseModel):
    locations: list[str] | Literal["any"]
    remote_ok: bool
    min_salary: SalaryPref | Literal["any"]
    max_yoe: int | Literal["any"]
    job_types: list[JobType] | Literal["any"]
    # Optional: countries a job must be in, even for remote jobs ("Remote - Japan" is Japan).
    countries: list[str] | Literal["any"] = "any"
    # Optional: allowed seniority classes from the job title (entry, mid, specialist).
    # Titles with no clear seniority word are never judged: they are shown for me to decide.
    levels: list[JobLevel] | Literal["any"] = "any"
    # Optional: only jobs posted within this long ago: any, 24h, 3d, week, 2 weeks, month, 3months...
    posted_within: str = "any"
    # Optional: fields where a job that does NOT state the value is rejected (default: kept).
    strict: list[Literal["job_type", "level", "country", "location", "salary", "yoe",
                         "posted"]] = []
    company_blocklist: list[str] = []

    @field_validator("posted_within")
    @classmethod
    def _check_window(cls, value: str) -> str:
        window_to_timedelta(value)  # raises a clear message if it is not understood
        return value.strip().casefold()


class Scoring(BaseModel):
    w_keyword: float = 0.3
    w_embedding: float = 0.7
    min_score: float = 0.0
    top_n: int | Literal["all"] = "all"  # how many jobs to list: a number, or all


class Settings(BaseModel):
    companies: list[Company]
    preferences: Preferences
    scoring: Scoring = Scoring()
    profile_path: Path = Path("data/private/profile.md")
    db_path: Path = Path("data/state/jobs.db")
    lock_path: Path = Path("data/state/run.lock")
    expire_after_days: int = 7
    report_dir: Path = Path("data/state")   # latest.md and the dated copies go here
    gemini_model: str = "gemini-flash-latest"
    notes_count: int = 5                     # how many top jobs get a "why it fits" note


def _is_blank(value) -> bool:
    # `False` and `0` are real answers; only missing / empty values count as blank.
    return value is None or value == "" or value == []


def load_config(path: Path) -> Settings:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError(f"Config file not found: {path}")
    try:
        # utf-8-sig: also accepts files saved with a BOM (e.g. by Windows Notepad)
        raw = yaml.safe_load(path.read_text(encoding="utf-8-sig")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path} is not valid YAML: {exc}") from exc
    prefs = raw.get("preferences") or {}
    for name in REQUIRED_PREFERENCES:  # accept Any / ANY / any
        if isinstance(prefs.get(name), str) and prefs[name].strip().casefold() == ANY:
            prefs[name] = ANY
    # Optional fields: blank or "any" (any letter case) both mean no limit.
    for name in OPTIONAL_PREFERENCES:
        if _is_blank(prefs.get(name)) or str(prefs.get(name)).strip().casefold() == ANY:
            prefs[name] = ANY
    unfilled = [name for name in REQUIRED_PREFERENCES if _is_blank(prefs.get(name))]
    if unfilled:
        raise PreferencesNotFilled(unfilled)
    try:
        return Settings.model_validate(raw)
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in err['loc'])}: {err['msg']}" for err in exc.errors()
        )
        raise ConfigError(f"Problem in {path}: {problems}") from exc
