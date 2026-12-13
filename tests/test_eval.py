import csv
import json

import pytest

from scout.eval import (
    EvalError,
    average_precision,
    evaluate,
    format_report,
    load_labels,
    load_snapshot,
    precision_at_k,
    sample_pool,
    write_label_files,
)
from scout.profile import Profile, ProfileChunk

PROFILE = Profile(
    chunks=[ProfileChunk("Projects", "machine learning models python pytorch training data")],
    skills=["Python", "Machine Learning"])


def test_precision_at_k():
    scores = {"a": 0.9, "b": 0.8, "c": 0.7, "d": 0.1}
    labels = {"a": True, "b": False, "c": True, "d": True}
    assert precision_at_k(scores, labels, 2) == 0.5          # a, b -> 1 of 2
    assert precision_at_k(scores, labels, 3) == pytest.approx(2 / 3)
    assert precision_at_k(scores, labels, 10) == 0.75         # fewer jobs than k: use all of them


def test_average_precision():
    scores = {"a": 0.9, "b": 0.8, "c": 0.7}
    assert average_precision(scores, {"a": True, "b": False, "c": True}) == pytest.approx((1 + 2 / 3) / 2)
    assert average_precision(scores, {"a": False, "b": False, "c": False}) == 0.0


def _jobs(make_job):
    ml = [make_job(id=f"ml{i}", title="Machine learning engineer", description="python pytorch models training")
          for i in range(6)]
    other = [make_job(id=f"x{i}", title="Barista", description="coffee espresso milk python")
             for i in range(6)]
    return ml + other


def test_sample_pool_is_deterministic_and_bounded(make_job, fake_embedder):
    jobs = _jobs(make_job)
    a = sample_pool(jobs, PROFILE, fake_embedder, n_each=3, n_random=2, seed=1)
    b = sample_pool(jobs, PROFILE, fake_embedder, n_each=3, n_random=2, seed=1)
    assert [j.id for j in a] == [j.id for j in b]
    assert 3 <= len(a) <= 8 and len({j.id for j in a}) == len(a)


def test_label_files_roundtrip_and_never_overwrite_labels(tmp_path, make_job):
    jobs = _jobs(make_job)[:3]
    write_label_files(jobs, tmp_path)
    rows = list(csv.DictReader((tmp_path / "labels.csv").open(encoding="utf-8")))
    assert [r["job_id"] for r in rows] == ["ml0", "ml1", "ml2"] and rows[0]["relevant"] == ""
    # I label one job, then the sample command runs again with an extra job
    rows[0]["relevant"] = "1"
    with (tmp_path / "labels.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0].keys())
        w.writeheader()
        w.writerows(rows)
    write_label_files(_jobs(make_job)[:4], tmp_path)
    assert load_labels(tmp_path) == {"ml0": True}              # my label is kept
    assert [j.id for j in load_snapshot(tmp_path)] == ["ml0", "ml1", "ml2", "ml3"]
    assert len(json.loads((tmp_path / "jobs.jsonl").read_text().splitlines()[0])["title"]) > 0


def test_evaluate_prefers_meaning_when_keywords_mislead(tmp_path, make_job, fake_embedder):
    jobs = _jobs(make_job)
    labels = {j.id: j.id.startswith("ml") for j in jobs}   # ML jobs are the relevant ones
    report = evaluate(jobs, labels, PROFILE, fake_embedder, k=5)
    by_name = {row.name: row for row in report.rows}
    assert by_name["embedding only"].p_at_k >= by_name["keyword only"].p_at_k
    assert 0.0 <= report.best_weight <= 1.0
    assert "precision@5" in format_report(report) and "hybrid" in format_report(report)


def test_evaluate_needs_labels(make_job, fake_embedder):
    with pytest.raises(EvalError, match="label"):
        evaluate(_jobs(make_job), {}, PROFILE, fake_embedder)
    with pytest.raises(EvalError, match="relevant"):
        evaluate(_jobs(make_job), {"ml0": False, "x0": False}, PROFILE, fake_embedder)
