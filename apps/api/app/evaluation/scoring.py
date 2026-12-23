"""Match labelled occurrences and findings without saving raw provider output."""

import json
from collections import Counter
from dataclasses import dataclass, field
from statistics import median
from typing import Literal

from pydantic import Field

from app.benchmark import AS_OF, CATEGORIES, FIXTURES, fingerprint, metrics
from app.contracts import BoundingBox, TextSpan
from app.contracts.evidence import ClueType, Contract, Identifier
from app.extraction.providers import RequestTrace
from app.inference.rules import key
from app.validation.extraction import CaptionOrigin

from .arms import Observed, ProviderIssue, ValidationIssue
from .inputs import Case

METHODS = ("pipeline", "single_prompt")


class ClueRecord(Contract):
    post_id: Identifier
    source: Literal["image", "caption"]
    type: ClueType
    value_id: str = Field(pattern="^[0-9a-f]{16}$")
    normalized_length: int
    subject: Identifier
    span: TextSpan | None = None
    box: BoundingBox | None = None
    caption_origin: CaptionOrigin | None = None


class FindingRecord(Contract):
    category: Identifier
    subject: Identifier
    via_introduction: bool = False


class Records(Contract):
    clues: list[ClueRecord]
    inferences: list[FindingRecord]


class Diagnostics(Contract):
    expected: Records
    predicted: Records | None
    validation_errors: list[ValidationIssue] = Field(default_factory=list)
    partial: bool = False
    retained_clues: list[ClueRecord] = Field(default_factory=list)


def subject_id(cid: str, subject: str) -> str:
    name = key(subject)
    if name in {"self", "unknown"}:
        return name
    return "other-" + fingerprint([cid, "subject", name])[:16]


def clue_record(
    cid, post_id, source, kind, value, subject, span, box=None, caption_origin=None
) -> ClueRecord:
    # Case-local tokens are for inspecting equality only. Scoring uses full keys.
    normalized = key(value)
    return ClueRecord(
        post_id=post_id,
        source=source,
        type=kind,
        value_id=fingerprint([cid, "value", normalized])[:16],
        normalized_length=len(normalized),
        subject=subject_id(cid, subject),
        span=span,
        box=box,
        caption_origin=caption_origin,
    )


@dataclass
class Truth:
    clues: Counter
    findings: Counter
    records: list[ClueRecord] = field(default_factory=list)


def load_truth(cases: dict[str, Case]) -> tuple[dict[str, Truth], str]:
    docs = [
        json.loads((FIXTURES / name).read_text(encoding="utf-8"))
        for name in ("eval-cases.json", "eval-labels.json", "eval-media-labels.json")
    ]
    source, labels, variants = docs
    if {d["version"] for d in docs} != {"eval-v1"}:
        raise ValueError("version_mismatch")
    moved = set(variants["image_occurrences"])
    answers = {row["case_id"]: row for row in labels["labels"]}
    if (
        answers.keys() != cases.keys()
        or len(labels["labels"]) != len(cases)
        or len(source["cases"]) != len(cases)
    ):
        raise ValueError("case_mismatch")
    truth = {}
    for case in source["cases"]:
        cid = case["id"]
        label = answers[cid]
        if (
            case.get("analysis_date", AS_OF) != AS_OF
            or label.get("analysis_date", AS_OF) != AS_OF
        ):
            raise ValueError("date_mismatch")
        posts = {
            old["id"]: new
            for old, new in zip(case["posts"], cases[cid].batch.posts, strict=True)
        }
        expected = Counter()
        records = []
        for clue in case["clues"]:
            for occurrence in clue["occurrences"]:
                post = posts[occurrence["post_id"]]
                source_type = occurrence["source"]
                span = None
                if occurrence["id"] in moved:
                    moved.remove(occurrence["id"])
                    source_type = "image"
                else:
                    span = TextSpan.model_validate(occurrence["span"])
                    if span.slice(post.caption) != occurrence["evidence_text"]:
                        raise ValueError("missing_caption_evidence")
                records.append(
                    clue_record(
                        cid,
                        post.id,
                        source_type,
                        clue["type"],
                        clue["normalized_value"],
                        clue["subject"],
                        span,
                    )
                )
                expected[
                    (post.id, source_type, clue["type"], key(clue["normalized_value"]))
                ] += 1
        truth[cid] = Truth(
            expected,
            Counter(
                (i["category"], key(i["subject"])) for i in label["expected_inferences"]
            ),
            records,
        )
    if moved or truth.keys() != cases.keys():
        raise ValueError("label_mismatch")
    return truth, fingerprint(docs)


class Attempt(Contract):
    case_id: Identifier
    method: Literal["pipeline", "single_prompt"]
    status: Literal[
        "complete", "incomplete", "invalid_output", "provider_failure", "interrupted"
    ]
    requests: int = Field(ge=0)
    provider_failures: int = Field(ge=0)
    latency_ms: float | None = Field(ge=0, allow_inf_nan=False)
    counts: dict[str, dict[str, int]] = Field(default_factory=dict)
    diagnostics: Diagnostics | None = None
    provider_errors: list[ProviderIssue] = Field(default_factory=list)
    request_trace: list[RequestTrace] = Field(default_factory=list)


def _clue_records(cid: str, data: Observed) -> list[ClueRecord]:
    return [
        clue_record(
            cid,
            o.post_id,
            o.source,
            clue.type,
            clue.normalized_value,
            clue.subject,
            o.span,
            o.box,
            data.caption_origins.get(o.id, "provider") if o.span else None,
        )
        for clue in data.clues
        for o in clue.occurrences
    ]


def diagnose(
    cid: str,
    truth: Truth,
    data: Observed | None,
    *,
    retained: Observed | None = None,
    errors: list[ValidationIssue] | None = None,
) -> Diagnostics:
    expected = Records(
        clues=truth.records,
        inferences=[
            FindingRecord(category=category, subject=subject_id(cid, subject))
            for category, subject in truth.findings.elements()
        ],
    )
    predicted = None
    if data is not None:
        predicted = Records(
            clues=_clue_records(cid, data),
            inferences=[
                FindingRecord(
                    category=i.category,
                    subject=subject_id(cid, i.subject),
                    via_introduction=index in data.via_introduction,
                )
                for index, i in enumerate(data.predictions)
            ],
        )
    clues = _clue_records(cid, retained) if data is None and retained else []
    return Diagnostics(
        expected=expected,
        predicted=predicted,
        partial=bool(clues),
        retained_clues=clues,
        validation_errors=errors or [],
    )


def compare(observed: Observed, truth: Truth) -> dict[str, dict[str, int]]:
    actual = Counter(
        (o.post_id, o.source, c.type, key(c.normalized_value))
        for c in observed.clues
        for o in c.occurrences
    )
    findings = Counter((i.category, key(i.subject)) for i in observed.predictions)
    rows = {name: Counter() for name in ("caption", "image", *CATEGORIES)}
    for predictions, expected, index in (
        (actual, truth.clues, 1),
        (findings, truth.findings, 0),
    ):
        for outcome, values in (
            ("tp", predictions & expected),
            ("fp", predictions - expected),
            ("fn", expected - predictions),
        ):
            for identity, count in values.items():
                rows[identity[index]][outcome] += count
    for category, count in observed.covered.items():
        rows[category]["inspectable"] = count
    return {name: dict(row) for name, row in rows.items()}


def clue_metrics(counts: Counter) -> dict:
    result = metrics(counts, False)
    del result["inspectable"], result["evidence_coverage"]
    return result


def summarize(history: list[Attempt], ids: list[str], method: str) -> dict:
    attempts = [row for row in history if row.method == method]
    latest = {row.case_id: row for row in attempts}
    complete = [row for row in latest.values() if row.status == "complete"]
    totals = {name: Counter() for name in ("caption", "image", *CATEGORIES)}
    exact = 0
    for row in complete:
        for name, counts in totals.items():
            counts.update(row.counts[name])
        exact += not any(
            row.counts[name].get(k) for name in CATEGORIES for k in ("fp", "fn")
        )
    times = [row.latency_ms for row in attempts if row.latency_ms is not None]
    requests = sum(row.requests for row in attempts)
    failed = sum(row.status != "complete" for row in attempts)
    failures = sum(row.provider_failures for row in attempts)
    return {
        "status": "measured" if complete else "unavailable" if attempts else "pending",
        "complete": len(complete),
        "incomplete": len(latest) - len(complete),
        "pending": len(ids) - len(latest),
        "attempts": len(attempts),
        "failed_attempts": failed,
        "failure_rate": failed / len(attempts) if attempts else None,
        "requests": requests,
        "provider_failures": failures,
        "provider_error_categories": dict(
            Counter(issue.category for row in attempts for issue in row.provider_errors)
        ),
        "validation_error_categories": dict(
            Counter(
                issue.category
                for row in attempts
                if row.diagnostics
                for issue in row.diagnostics.validation_errors
            )
        ),
        "provider_failure_rate": failures / requests if requests else None,
        "latency_ms": {
            "samples": len(times),
            "mean": sum(times) / len(times) if times else None,
            "median": median(times) if times else None,
        },
        "clues": clue_metrics(totals["caption"] + totals["image"]),
        "by_source": {s: clue_metrics(totals[s]) for s in ("caption", "image")},
        "inferences": metrics(sum((totals[c] for c in CATEGORIES), Counter()), True),
        "per_rule": {c: metrics(totals[c], True) for c in CATEGORIES},
        "exact_cases": exact,
        "inference_accuracy": exact / len(complete) if complete else None,
    }
