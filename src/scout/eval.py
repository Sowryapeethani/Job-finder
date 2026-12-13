"""Measuring how well the scores rank jobs, using jobs I labelled by hand.

Workflow: `scout eval sample` writes a pool of jobs to label (data/private/eval/labels.csv, the
`relevant` column left blank). I put 1 (would apply / good fit) or 0 in that column. Then
`scout eval run` reports precision@k for keyword, embedding and hybrid scoring, and which mix
of the two works best.

precision@k = of the k jobs a method ranks highest, how many did I mark relevant.
"""

import csv
import random
from pathlib import Path
from typing import NamedTuple

from scout.embeddings import Embedder
from scout.matching import ProfileIndex, hybrid_score, job_text, keyword_score
from scout.models import Job
from scout.profile import Profile

LABEL_FIELDS = ["job_id", "title", "company", "location", "relevant"]
_YES, _NO = {"1", "y", "yes", "true"}, {"0", "n", "no", "false"}


class EvalError(Exception):
    """Something is missing for the eval. `str(error)` tells me what to do."""


# ---- metrics ---------------------------------------------------------------------------------

def _ranked(scores: dict[str, float], labels: dict[str, bool]) -> list[str]:
    ids = [i for i in labels if i in scores]
    return sorted(ids, key=lambda i: (-scores[i], i))  # ties broken by id: reproducible


def precision_at_k(scores: dict[str, float], labels: dict[str, bool], k: int) -> float:
    top = _ranked(scores, labels)[:k]
    return sum(labels[i] for i in top) / len(top) if top else 0.0


def average_precision(scores: dict[str, float], labels: dict[str, bool]) -> float:
    """Mean of the precision measured at each relevant job's rank (1.0 = all relevant on top)."""
    hits, total = 0, 0.0
    for rank, job_id in enumerate(_ranked(scores, labels), start=1):
        if labels[job_id]:
            hits += 1
            total += hits / rank
    return total / hits if hits else 0.0


# ---- scoring a set of jobs ---------------------------------------------------------------------

def _component_scores(jobs: list[Job], profile: Profile,
                      embedder: Embedder) -> tuple[dict[str, float], dict[str, float]]:
    keyword = {j.id: keyword_score(j.description, profile.skills)[0] for j in jobs}
    index = ProfileIndex.build(profile, embedder)
    vectors = embedder.embed([job_text(j) for j in jobs]) if jobs else []
    embedding = {j.id: (index.score(v) or 0.0) for j, v in zip(jobs, vectors, strict=True)}
    return keyword, embedding


def sample_pool(jobs: list[Job], profile: Profile, embedder: Embedder, n_each: int = 20,
                n_random: int = 10, seed: int = 0) -> list[Job]:
    """Jobs to label: the top ones by keyword score, the top ones by meaning score, plus a few
    random ones (so the labels also cover jobs no method likes). Shuffled so the order of the
    labelling sheet doesn't hint at the scores."""
    keyword, embedding = _component_scores(jobs, profile, embedder)
    by_id = {j.id: j for j in jobs}
    pool: dict[str, Job] = {}
    for scores in (keyword, embedding):
        for job_id in sorted(scores, key=lambda i: (-scores[i], i))[:n_each]:
            pool[job_id] = by_id[job_id]
    rng = random.Random(seed)
    rest = sorted(set(by_id) - set(pool))
    for job_id in rng.sample(rest, min(n_random, len(rest))):
        pool[job_id] = by_id[job_id]
    picked = list(pool.values())
    rng.shuffle(picked)
    return picked


# ---- label files -------------------------------------------------------------------------------

def _read_rows(directory: Path) -> dict[str, dict]:
    path = directory / "labels.csv"
    if not path.exists():
        return {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return {row["job_id"]: row for row in csv.DictReader(handle)}


def load_snapshot(directory: Path) -> list[Job]:
    path = Path(directory) / "jobs.jsonl"
    if not path.exists():
        raise EvalError(f"No sample found in {directory}. Run `scout eval sample` first.")
    return [Job.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()]


def write_label_files(jobs: list[Job], directory: Path) -> None:
    """Save the jobs (so the eval can be repeated after postings disappear) and a labelling
    sheet. Jobs and labels from an earlier sample are kept; only new jobs are appended."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rows = _read_rows(directory)
    snapshot = {j.id: j for j in (load_snapshot(directory) if (directory / "jobs.jsonl").exists()
                                  else [])}
    for job in jobs:
        snapshot.setdefault(job.id, job)
        rows.setdefault(job.id, {"job_id": job.id, "title": job.title, "company": job.company,
                                 "location": job.location or "", "relevant": ""})
    (directory / "jobs.jsonl").write_text(
        "\n".join(j.model_dump_json() for j in snapshot.values()) + "\n", encoding="utf-8")
    with (directory / "labels.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=LABEL_FIELDS)
        writer.writeheader()
        writer.writerows({f: row.get(f, "") for f in LABEL_FIELDS} for row in rows.values())


def load_labels(directory: Path) -> dict[str, bool]:
    labels: dict[str, bool] = {}
    for job_id, row in _read_rows(Path(directory)).items():
        value = (row.get("relevant") or "").strip().casefold()
        if not value:
            continue
        if value in _YES:
            labels[job_id] = True
        elif value in _NO:
            labels[job_id] = False
        else:
            raise EvalError(f"labels.csv: '{row['relevant']}' for \"{row['title']}\" is not "
                            "valid. Use 1 (relevant) or 0 (not relevant).")
    return labels


# ---- the report ----------------------------------------------------------------------------------

class Row(NamedTuple):
    name: str
    p_at_k: float
    ap: float


class EvalReport(NamedTuple):
    rows: list[Row]
    k: int
    best_weight: float      # best embedding weight (keyword weight is 1 - this)
    n_labelled: int
    n_relevant: int


def check_labels(labels: dict[str, bool]) -> None:
    if not labels:
        raise EvalError("No labels yet. Fill the `relevant` column in labels.csv with 1 or 0.")
    if not any(labels.values()):
        raise EvalError("None of the labelled jobs is relevant, so there is nothing to measure. "
                        "Label more jobs (mark the good fits with 1).")


def evaluate(jobs: list[Job], labels: dict[str, bool], profile: Profile, embedder: Embedder,
             k: int = 10, current_weight: float = 0.7) -> EvalReport:
    check_labels(labels)
    labelled = [j for j in jobs if j.id in labels]
    keyword, embedding = _component_scores(labelled, profile, embedder)

    def mix(weight: float) -> dict[str, float]:
        return {i: hybrid_score(keyword[i], embedding[i], 1 - weight, weight) for i in keyword}

    def row(name: str, scores: dict[str, float]) -> Row:
        return Row(name, precision_at_k(scores, labels, k), average_precision(scores, labels))

    weights = [w / 10 for w in range(11)]
    best = max(weights, key=lambda w: (round(precision_at_k(mix(w), labels, k), 6),
                                       round(average_precision(mix(w), labels), 6),
                                       -abs(w - current_weight)))
    rows = [row("keyword only", keyword), row("embedding only", embedding),
            row(f"hybrid (current: {current_weight:.1f} embedding)", mix(current_weight)),
            row(f"hybrid (best: {best:.1f} embedding)", mix(best))]
    return EvalReport(rows, k, best, len(labelled), sum(labels[j.id] for j in labelled))


def format_report(report: EvalReport) -> str:
    base = report.n_relevant / report.n_labelled
    lines = [
        (f"Labelled jobs: {report.n_labelled}, relevant: {report.n_relevant} "
         f"({base:.0%}; a random ranking would score about {base:.2f})"),
        "",
        f"| Method | precision@{report.k} | average precision |",
        "|---|---|---|",
    ]
    lines += [f"| {r.name} | {r.p_at_k:.2f} | {r.ap:.2f} |" for r in report.rows]
    lines += [
        "",
        (f"Best mix on these labels: embedding weight {report.best_weight:.1f}, "
         f"keyword weight {1 - report.best_weight:.1f} "
         "(set `w_embedding` / `w_keyword` in config.yaml)."),
    ]
    return "\n".join(lines)

