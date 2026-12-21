"""Offline evaluation of deterministic reasoning on validated fictional evidence."""

import argparse
import json
from collections import Counter
from datetime import date
from hashlib import sha256
from pathlib import Path
from statistics import median
from time import perf_counter_ns
from typing import Literal, get_args

from pydantic import Field

from app.contracts import Inference, PrivateRecomputeInput, RecomputeResult
from app.contracts.evidence import Contract, Identifier, Text
from app.inference.rules import key
from app.inference.service import Scenario
from app.validation.normalization import introductions

ROOT = Path(__file__).resolve().parents[3]
FIXTURES = ROOT / "fixtures"
AS_OF = "2026-12-21"
CATEGORIES = get_args(Inference.model_fields["category"].annotation)


class Prediction(Contract):
    category: Identifier
    subject: Text


class Run(Contract):
    case_id: Identifier
    status: Literal["complete", "incomplete", "provider_failure", "error"]
    latency_ms: float = Field(ge=0, allow_inf_nan=False)
    inferences: list[Prediction]


class Baseline(Contract):
    dataset_version: Identifier
    posts_sha256: str
    runs: list[Run]


def fingerprint(data: object) -> str:
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode()).hexdigest()


def observations(result: RecomputeResult) -> tuple[list[Prediction], Counter]:
    """Use validated source references, never a finding ID or a label, for identity."""
    aliases = {name for p in result.posts for name, _, _ in introductions(p.caption)}
    subjects = {c.id: key(c.subject) for c in result.clues if not c.dismissed}
    # RecomputeResult validates quotes, geometry, active clues and contextual refs.
    # Require a complete path to the cited posts with inspectable text or regions.
    sources = {
        o.id: o.post_id
        for c in result.clues
        if not c.dismissed
        for o in c.occurrences
        if o.span or o.box
    }
    inspectable = {
        p.inference_id
        for p in result.paths
        if p.occurrence_ids
        and all(sources.get(i) in p.post_ids for i in p.occurrence_ids)
    }
    predictions = []
    covered = Counter()
    for finding in result.inferences:
        people = {subjects[i] for support in finding.support_sets for i in support}
        if len(aliases) == 1:
            people = {"self" if person in aliases else person for person in people}
        subject = next(iter(people)) if len(people) == 1 else "unknown"
        predictions.append(Prediction(category=finding.category, subject=subject))
        if finding.id in inspectable:
            covered[finding.category] += 1
    return predictions, covered


def run_case(case: dict) -> tuple[Run, Counter]:
    start = perf_counter_ns()
    try:
        payload = PrivateRecomputeInput.model_validate(
            {k: case[k] for k in ("posts", "clues", "contextual_evidence")}
        )
        scenario = Scenario(
            payload, as_of=date.fromisoformat(case.get("analysis_date", AS_OF))
        )
        result = scenario.recompute()
    except (ValueError, KeyError, TypeError, RuntimeError):
        # Keep the failed attempt in the report without logging source content.
        status, predictions, covered = "error", [], Counter()
        elapsed = perf_counter_ns() - start
    else:
        elapsed = perf_counter_ns() - start
        status = "complete" if result.run_status == "complete" else "incomplete"
        predictions, covered = (
            observations(result) if status == "complete" else ([], Counter())
        )
    return Run(
        case_id=case["id"],
        status=status,
        latency_ms=elapsed / 1e6,
        inferences=predictions,
    ), covered


def metrics(counts: Counter, evidence: bool) -> dict:
    tp, fp, fn = counts["tp"], counts["fp"], counts["fn"]
    reported, expected = tp + fp, tp + fn
    return {
        "expected": expected,
        "reported": reported,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / reported if reported else None,
        "recall": tp / expected if expected else None,
        "f1": 2 * tp / (reported + expected) if reported + expected else None,
        "inspectable": counts["inspectable"] if evidence else None,
        "evidence_coverage": counts["inspectable"] / reported
        if evidence and reported
        else None,
    }


def score(
    runs: list[Run], expected: dict[str, Counter], coverage: dict | None = None
) -> dict:
    """One-to-one matches within each case. An extra copy counts as a false positive."""
    if sorted(r.case_id for r in runs) != sorted(expected):
        raise ValueError("Expected exactly one run for each labelled case")
    per_rule = {category: Counter() for category in CATEGORIES}
    cases = []
    skipped = 0
    complete = 0
    for run in runs:
        truth = expected[run.case_id]
        row = run.model_dump(exclude={"inferences"})
        cases.append(row)
        if run.status != "complete":
            skipped += truth.total()
            continue
        complete += 1
        actual = Counter((i.category, key(i.subject)) for i in run.inferences)
        groups = {"tp": actual & truth, "fp": actual - truth, "fn": truth - actual}
        for field, findings in groups.items():
            row[field] = findings.total()
            for (category, _), count in findings.items():
                per_rule[category][field] += count
        if coverage is not None:
            row["inspectable"] = coverage[run.case_id].total()
            for category, count in coverage[run.case_id].items():
                per_rule[category]["inspectable"] += count

    times = [r.latency_ms for r in runs]
    return {
        "status": "measured" if complete else "unavailable",
        "attempted": len(runs),
        "complete": complete,
        "incomplete": len(runs) - complete,
        "unscored_expected": skipped,
        "totals": metrics(sum(per_rule.values(), Counter()), coverage is not None),
        "per_rule": {k: metrics(v, coverage is not None) for k, v in per_rule.items()},
        "latency_ms": {
            "total": round(sum(times), 6),
            "mean": round(sum(times) / len(times), 6) if times else None,
            "median": median(times) if times else None,
        },
        "cases": cases,
    }


def benchmark(baseline: Path | None = None) -> dict:
    inputs = json.loads((FIXTURES / "eval-cases.json").read_text(encoding="utf-8"))
    cases = inputs["cases"]
    dates = {c["id"]: c.get("analysis_date", AS_OF) for c in cases}
    if not cases or len(dates) != len(cases):
        raise ValueError("Missing or duplicate evaluation cases")
    posts_hash = fingerprint(
        [
            {"id": c["id"], "analysis_date": dates[c["id"]], "posts": c["posts"]}
            for c in cases
        ]
    )
    runs = []
    coverage = {}
    for case in cases:
        run, covered = run_case(case)
        runs.append(run)
        coverage[run.case_id] = covered

    # Load ground truth only after all predictions have been produced.
    labels = json.loads((FIXTURES / "eval-labels.json").read_text(encoding="utf-8"))
    if labels["version"] != inputs["version"]:
        raise ValueError("Dataset and label versions differ")
    expected = {}
    for label in labels["labels"]:
        cid = label["case_id"]
        if cid in expected or label.get("analysis_date", AS_OF) != dates.get(cid):
            raise ValueError("Duplicate label or mismatched case/date")
        expected[cid] = Counter(
            (i["category"], key(i["subject"])) for i in label["expected_inferences"]
        )
    report = {
        "dataset_version": inputs["version"],
        "scope": "These fictional cases also serve as regression tests. Scores apply only to this dataset.",
        "inputs_sha256": fingerprint(inputs),
        "labels_sha256": fingerprint(labels),
        "posts_sha256": posts_hash,
        "analysis_dates": dates,
        "deterministic_reasoning": {
            **score(runs, expected, coverage),
            "timing_scope": "Timing covers validation and recomputation, including ordered prefixes.",
        },
        "ai_extraction": {
            "status": "unavailable",
            "reason": "Clue precision, recall and provider failures require extraction runs.",
        },
        "end_to_end": {
            "status": "unavailable",
            "reason": "No full pipeline timing, fresh re-analysis or removal trials.",
        },
        "single_prompt_baseline": {
            "status": "pending",
            "reason": "No saved single-prompt predictions supplied.",
        },
    }
    if baseline is not None:
        saved = Baseline.model_validate_json(baseline.read_bytes())
        if (
            saved.dataset_version != inputs["version"]
            or saved.posts_sha256 != posts_hash
        ):
            raise ValueError(
                "Baseline must use the same version, posts and analysis dates"
            )
        if any(i.category not in CATEGORIES for r in saved.runs for i in r.inferences):
            raise ValueError("Unknown baseline category")
        report["single_prompt_baseline"] = {
            **score(saved.runs, expected),
            "provider_failures": sum(
                r.status == "provider_failure" for r in saved.runs
            ),
            "source_sha256": fingerprint(saved.model_dump()),
        }
    return report


def percentage(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.1%}"


def markdown(report: dict) -> str:
    lines = [
        "# Offline evaluation",
        "",
        f"Dataset `{report['dataset_version']}` uses fictional captions and supplied evidence.",
        report["scope"],
        "Only complete cases contribute to scores. Matches require the same case, rule and subject.",
        "Evidence coverage counts reported findings with a traceable source path.",
        "",
    ]
    for title, name in (
        ("Deterministic reasoning", "deterministic_reasoning"),
        ("AI extraction", "ai_extraction"),
        ("End-to-end evaluation", "end_to_end"),
        ("Single-prompt baseline", "single_prompt_baseline"),
    ):
        section = report[name]
        lines.extend([f"## {title} ({section['status']})", ""])
        if "reason" in section:
            lines.extend([section["reason"], ""])
            continue
        lines.append(
            f"{section['complete']}/{section['attempted']} complete, "
            f"{section['incomplete']} incomplete, "
            f"{section['unscored_expected']} expected findings excluded."
        )
        if name == "deterministic_reasoning":
            lines.append(section["timing_scope"])
        else:
            lines.append(
                f"Saved timings include {section['provider_failures']} provider failures. "
                "Source paths are unavailable. A full pipeline comparison remains pending."
            )
        timing = section["latency_ms"]
        lines.append(
            f"All attempts took {timing['total']:.3f} ms in total, "
            f"{timing['mean']:.3f} ms mean and {timing['median']:.3f} ms median."
        )
        for row in section["cases"]:
            if row["status"] != "complete":
                lines.append(f"- `{row['case_id']}` ({row['status']})")
        lines.extend(
            [
                "",
                "| Rule | TP | FP | FN | Precision | Recall | F1 | Inspectable / reported |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for rule, counts in {"All": section["totals"], **section["per_rule"]}.items():
            evidence = "unavailable"
            if counts["inspectable"] is not None:
                evidence = (
                    f"{counts['inspectable']}/{counts['reported']} "
                    f"({percentage(counts['evidence_coverage'])})"
                )
            lines.append(
                f"| {rule.replace('_', ' ')} | {counts['tp']} | {counts['fp']} | {counts['fn']} "
                f"| {percentage(counts['precision'])} | {percentage(counts['recall'])} "
                f"| {percentage(counts['f1'])} | {evidence} |"
            )
        lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output-dir", type=Path, default=ROOT / "artifacts" / "evaluation"
    )
    parser.add_argument(
        "--baseline", type=Path, help="Saved single-prompt predictions (JSON)"
    )
    args = parser.parse_args()
    try:
        report = benchmark(args.baseline)
        summary = markdown(report)
        args.output_dir.mkdir(parents=True, exist_ok=True)
        for suffix, content in (
            ("json", json.dumps(report, indent=2, allow_nan=False) + "\n"),
            ("md", summary),
        ):
            path = args.output_dir / f"benchmark.{suffix}"
            path.write_text(content, encoding="utf-8", newline="\n")
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.error(
            f"Invalid benchmark data or export failure ({type(error).__name__})"
        )
    print(summary)
    return int(
        any(
            report[name].get("incomplete")
            for name in ("deterministic_reasoning", "single_prompt_baseline")
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
