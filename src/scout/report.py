"""The daily list as a Markdown file: every job, best first, with a note on the top ones."""

from datetime import UTC, datetime
from pathlib import Path

from scout.models import Job
from scout.notes import Note


def _posted(job: Job, now: datetime) -> str:
    if job.posted_at is None:
        return "date not listed"
    posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
    days = (now - posted).days
    return "today" if days <= 0 else f"{days}d ago"


def _salary(job: Job) -> str:
    if job.salary_min is None:
        return "not listed"
    return f"{job.salary_currency} {job.salary_min:,.0f}-{job.salary_max:,.0f}/{job.salary_period}"


def render_report(jobs: list[Job], notes: dict[str, Note], now: datetime) -> str:
    lines = [f"# Job Scout - {now:%Y-%m-%d}", ""]
    if not jobs:
        return "\n".join([*lines, "No jobs matched your filters today.", ""])
    lines += [f"{len(jobs)} jobs, best match first.", ""]
    for rank, job in enumerate(jobs, start=1):
        kind = job.job_type.value if job.job_type else "type not listed"
        level = job.level.value if job.level else "not clear"
        lines += [
            f"## {rank}. {job.title} - {job.company}",
            (f"Score {job.score:.2f} | {job.location or 'location not listed'} | {kind} | "
             f"level: {level} | posted: {_posted(job, now)} | salary: {_salary(job)}"),
            f"Skills: {', '.join(job.matched_skills) or '-'}",
            f"[Apply]({job.apply_url})",
        ]
        note = notes.get(job.id)
        if note:
            lines += ["", f"**Why it fits** ({note.source}): {note.text}"]
        lines.append("")
    return "\n".join(lines)


def write_report(jobs: list[Job], notes: dict[str, Note], now: datetime, directory: Path) -> Path:
    """Write latest.md (overwritten daily) and a dated copy (kept as history)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    text = render_report(jobs, notes, now)
    (directory / "latest.md").write_text(text, encoding="utf-8")
    dated = directory / f"jobs-{now:%Y-%m-%d}.md"
    dated.write_text(text, encoding="utf-8")
    return dated
