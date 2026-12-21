"""Offline benchmark checks, including failures the labelled examples do not produce."""

import json
import sys
from collections import Counter
from datetime import date

import pytest

from app import benchmark as bench
from app.contracts import PrivateRecomputeInput, RecomputeResult

HOME = "home_routine_exposure"
CAMPUS = "campus_schedule_exposure"


def test_case_and_subject_matching_counts_extras_and_misses():
    runs = [
        bench.Run(
            case_id="first",
            status="complete",
            latency_ms=2,
            inferences=[
                bench.Prediction(category=HOME, subject=" Self "),
                bench.Prediction(category=HOME, subject="self"),
                bench.Prediction(category=CAMPUS, subject="another"),
            ],
        ),
        bench.Run(case_id="second", status="complete", latency_ms=4, inferences=[]),
    ]
    expected = {
        "first": Counter([(HOME, "self"), (CAMPUS, "self")]),
        "second": Counter([(HOME, "self")]),
    }
    result = bench.score(
        runs, expected, {"first": Counter({HOME: 2}), "second": Counter()}
    )
    totals = result["totals"]
    assert (totals["tp"], totals["fp"], totals["fn"]) == (1, 2, 2)
    assert totals["precision"] == totals["recall"] == totals["f1"] == 1 / 3
    assert totals["evidence_coverage"] == 2 / 3
    assert result["per_rule"][CAMPUS]["fp"] == result["per_rule"][CAMPUS]["fn"] == 1
    assert result["cases"][1]["fn"] == 1
    assert result["latency_ms"] == {"total": 6, "mean": 3, "median": 3}


def test_zero_denominators_and_nonzero_miss_denominator():
    metrics = bench.metrics(Counter(), evidence=True)
    for field in ("precision", "recall", "f1", "evidence_coverage"):
        assert metrics[field] is None
    missed = bench.metrics(Counter(fn=1), evidence=True)
    assert missed["precision"] is None
    assert missed["recall"] == missed["f1"] == 0
    extra = bench.metrics(Counter(fp=1), evidence=True)
    assert extra["recall"] is None
    assert extra["precision"] == extra["evidence_coverage"] == 0
    mixed = bench.metrics(Counter(tp=2, fp=2, fn=1), evidence=True)
    assert mixed["f1"] == 4 / 7


def test_coverage_needs_a_traceable_path_and_subject_comes_from_evidence():
    cases = json.loads((bench.FIXTURES / "eval-cases.json").read_text(encoding="utf-8"))
    case = next(c for c in cases["cases"] if c["id"] == "eval-ir-2")
    payload = PrivateRecomputeInput.model_validate(
        {k: case[k] for k in ("posts", "clues", "contextual_evidence")}
    )
    result = bench.Scenario(payload, as_of=date.fromisoformat(bench.AS_OF)).recompute()
    assert len(result.paths) > 1
    assert bench.observations(result)[1].total() == 1
    result.paths = []
    result.tipping_points = []
    for clue in result.clues:
        clue.subject = "Gale"
    predictions, coverage = bench.observations(RecomputeResult.model_validate(result))
    assert predictions[0].subject == "gale"
    assert not coverage


def test_invalid_evidence_and_incomplete_results_stay_unscored(monkeypatch):
    broken, _ = bench.run_case(
        {"id": "broken", "posts": [], "clues": [], "contextual_evidence": []}
    )
    assert broken.status == "error" and not broken.inferences

    def incomplete(self):
        self.complete = False
        return self.simulate(self.selection)

    monkeypatch.setattr(bench.Scenario, "recompute", incomplete)
    report = bench.benchmark()
    result = report["deterministic_reasoning"]
    assert result["incomplete"] == result["attempted"] == 15
    assert result["complete"] == 0 and result["unscored_expected"] == 10
    assert result["status"] == "unavailable"
    assert all(r["status"] == "incomplete" and "tp" not in r for r in result["cases"])
    assert result["totals"]["recall"] is None
    assert "undefined" in bench.markdown(report)


def test_exports_use_fixed_dates_and_isolate_labels(tmp_path, monkeypatch):
    for name in ("eval-cases.json", "eval-labels.json"):
        (tmp_path / name).write_bytes((bench.FIXTURES / name).read_bytes())
    monkeypatch.setattr(bench, "FIXTURES", tmp_path)
    monkeypatch.setattr(sys, "argv", ["benchmark", "--output-dir", str(tmp_path)])
    assert bench.main() == 0
    report = json.loads((tmp_path / "benchmark.json").read_text(encoding="utf-8"))
    assert (tmp_path / "benchmark.md").read_text(encoding="utf-8") == bench.markdown(
        report
    )
    result = report["deterministic_reasoning"]
    assert result["complete"] == result["attempted"] == 15
    assert set(report["analysis_dates"].values()) == {"2026-12-21"}
    assert len(result["per_rule"]) == 5
    assert all(row["tp"] == 2 for row in result["per_rule"].values())
    assert result["totals"]["inspectable"] == 10
    assert all(r["latency_ms"] >= 0 for r in result["cases"])
    assert (
        report["ai_extraction"]["status"]
        == report["end_to_end"]["status"]
        == "unavailable"
    )
    assert report["single_prompt_baseline"]["status"] == "pending"

    # Change only a temporary answer key. The engine must still report its own subject.
    path = tmp_path / "eval-labels.json"
    labels = json.loads(path.read_text(encoding="utf-8"))
    labels["labels"][0]["expected_inferences"][0]["subject"] = "gale"
    path.write_text(json.dumps(labels), encoding="utf-8")
    other = bench.benchmark()
    assert other["inputs_sha256"] == report["inputs_sha256"]
    assert other["labels_sha256"] != report["labels_sha256"]
    changed = other["deterministic_reasoning"]["totals"]
    assert (changed["tp"], changed["fp"], changed["fn"]) == (9, 1, 1)
    labels["labels"].pop()
    path.write_text(json.dumps(labels), encoding="utf-8")
    with pytest.raises(ValueError, match="one run"):
        bench.benchmark()


def test_saved_baseline_requires_matching_inputs_and_counts_failures(
    tmp_path, monkeypatch
):
    report = bench.benchmark()
    saved = {
        "dataset_version": report["dataset_version"],
        "posts_sha256": report["posts_sha256"],
        "runs": [
            {"case_id": cid, "status": "complete", "latency_ms": 1, "inferences": []}
            for cid in report["analysis_dates"]
        ],
    }
    saved["runs"][0]["status"] = "provider_failure"
    saved["runs"][0]["inferences"] = [{"category": HOME, "subject": "self"}]
    path = tmp_path / "saved.json"
    path.write_text(json.dumps(saved), encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        ["benchmark", "--baseline", str(path), "--output-dir", str(tmp_path)],
    )
    assert bench.main() == 1
    data = json.loads((tmp_path / "benchmark.json").read_text(encoding="utf-8"))
    assert (
        data["deterministic_reasoning"]["totals"]
        == report["deterministic_reasoning"]["totals"]
    )
    baseline = data["single_prompt_baseline"]
    assert baseline["complete"] == 14
    assert baseline["provider_failures"] == baseline["unscored_expected"] == 1
    assert baseline["totals"]["tp"] == 0 and baseline["totals"]["fn"] == 9
    assert baseline["totals"]["evidence_coverage"] is None
    saved["posts_sha256"] = "wrong"
    path.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="same version"):
        bench.benchmark(path)
