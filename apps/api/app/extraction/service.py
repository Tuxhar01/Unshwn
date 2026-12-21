"""Local extraction only. The public FastAPI application does not expose this service."""

import re
from collections.abc import Mapping
from time import perf_counter
from typing import Literal

from pydantic import Field, ValidationError

from app.contracts import (
    ContextualEvidence,
    ExtractedClue,
    ExtractionResult,
    Post,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
)
from app.contracts.evidence import Contract
from app.validation.extraction import merge_clues, validate_extraction
from app.validation.normalization import resolve_sources, specific_institution

from .images import InvalidImage, preprocess
from .ocr import OcrError, OcrResult, recognize
from .proposals import Rejection, schema_rejection
from .providers import REQUEST_BUDGET_MS, Provider, ProviderError

MIN_RETRY_MS = 2_000
BATCH_BUDGET_MS = 44_000
TRANSIENT_RETRY_MS = 8_000


class AttemptIssue(Contract):
    attempt: int
    category: str
    field: str
    reason: str
    retry: Literal[
        "validation", "transient", "exhausted", "budget_exhausted", "not_retryable"
    ]


class PostRun(Contract):
    post_id: str
    status: Literal["complete", "incomplete"] = "incomplete"
    error: str | None = None
    duration_ms: int = 0
    attempts: int = 0
    issues: list[AttemptIssue] = Field(default_factory=list)
    width: int | None = None
    height: int | None = None
    gps_present: bool | None = None
    ocr_status: str = "not_run"
    result: ExtractionResult | None = None
    tentative_visuals: list[ExtractedClue] = Field(default_factory=list)
    tentative_institutions: list[ExtractedClue] = Field(default_factory=list)
    tentative_contextual_evidence: list[ContextualEvidence] = Field(
        default_factory=list
    )
    provenance: dict[str, Literal["ocr", "caption", "model_visual"]] = Field(
        default_factory=dict
    )


class ExtractionReport(Contract):
    provider: str
    status: Literal["complete", "incomplete", "diagnostic_complete"]
    posts: list[PostRun]
    duration_ms: int
    evidence: PrivateRecomputeInput | None


def _elapsed(start: float) -> int:
    return round((perf_counter() - start) * 1000)


def _remaining(deadline: float) -> int:
    return max(0, int((deadline - perf_counter()) * 1000))


def _record_result(
    run: PostRun, result: ExtractionResult, visuals: list[ExtractedClue]
) -> None:
    # An exact OCR match proves the label exists, not who it identifies.
    run.tentative_visuals = visuals
    trusted = []
    uncertain = set()
    for clue in result.clues:
        for occurrence in clue.occurrences:
            run.provenance[occurrence.id] = "ocr" if occurrence.box else "caption"
        if clue.type == "institution" and not specific_institution(
            clue.normalized_value
        ):
            run.tentative_institutions.append(clue)
            uncertain.update(o.id for o in clue.occurrences)
        else:
            trusted.append(clue)
    for clue in visuals:
        for occurrence in clue.occurrences:
            run.provenance[occurrence.id] = "model_visual"
    facts = []
    for fact in result.contextual_evidence:
        if uncertain.intersection(fact.occurrence_ids):
            run.tentative_contextual_evidence.append(fact)
        else:
            facts.append(fact)
    run.result = ExtractionResult(
        post_id=result.post_id, clues=trusted, contextual_evidence=facts
    )
    run.status = "complete"


def _provider_issue(exc: TimeoutError | ProviderError) -> Rejection:
    if isinstance(exc, TimeoutError):
        return Rejection("provider_timeout", "$", "transport_timeout")
    category = (
        str(exc)
        if str(exc) in {"provider_timeout", "quota_exhausted"}
        else "provider_failed"
    )
    reason = (
        exc.reason
        if re.fullmatch(
            r"http_[45][0-9]{2}|transport_timeout|api_error|incomplete_response",
            exc.reason,
        )
        else "provider_failed"
    )
    return Rejection(category, "$", reason)


def _request(
    run: PostRun,
    post: Post,
    png: bytes,
    ocr: OcrResult,
    provider: Provider,
    deadline: float,
) -> None:
    start = perf_counter()
    remaining = min(REQUEST_BUDGET_MS, _remaining(deadline))
    if remaining < MIN_RETRY_MS:
        run.error = "batch_budget_exhausted"
        return
    retry_hint = ""
    # Validation and transport failures share one retry slot. A timeout can
    # consume the entire initial request budget, so use only spare batch time.
    for attempt in (1, 2):
        run.attempts = attempt
        error = "invalid_extraction"
        try:
            raw = provider.extract(
                post, png, ocr, timeout_ms=remaining, retry_hint=retry_hint
            )
            result, tentative = validate_extraction(raw, post, ocr)
        except (TimeoutError, ProviderError) as exc:
            issue = _provider_issue(exc)
            error = issue.category
        except Rejection as exc:
            issue = exc
        except ValidationError as exc:
            issue = schema_rejection(exc)
        except ValueError:
            issue = Rejection("schema_error", "$", "validation_failed")
        else:
            if not _remaining(deadline):
                run.error = "batch_budget_exhausted"
                return
            _record_result(run, result, tentative)
            return

        remaining = _remaining(deadline)
        if error == "provider_timeout":
            remaining = min(remaining, TRANSIENT_RETRY_MS)
            retry = "transient"
        elif error == "invalid_extraction":
            remaining = min(remaining, REQUEST_BUDGET_MS - _elapsed(start))
            retry = "validation"
            retry_hint = (
                f"\nCorrect this validation issue: {issue.field} ({issue.reason})."
            )
        else:
            retry = "not_retryable"
        if retry != "not_retryable":
            if attempt == 2:
                retry = "exhausted"
            elif remaining < MIN_RETRY_MS:
                retry = "budget_exhausted"
        run.issues.append(
            AttemptIssue(
                attempt=attempt,
                category=issue.category,
                field=issue.field,
                reason=issue.reason,
                retry=retry,
            )
        )
        if retry not in {"validation", "transient"}:
            run.error = error
            return


def _extract_one(
    post: Post, data: bytes, provider: Provider, *, deadline: float | None = None
) -> PostRun:
    run = PostRun(post_id=post.id)
    start = perf_counter()
    if deadline is None:
        deadline = start + BATCH_BUDGET_MS / 1000
    if _remaining(deadline) < MIN_RETRY_MS:
        run.error = "batch_budget_exhausted"
        return run
    try:
        image = preprocess(data, post.image_ref)
        run.width, run.height = image.width, image.height
        run.gps_present = image.gps_present
        remaining = _remaining(deadline)
        if remaining < MIN_RETRY_MS:
            run.error = "batch_budget_exhausted"
            return run
        ocr = recognize(image, timeout=remaining / 1000)
        run.ocr_status = ocr.status
        if ocr.status == "low_quality":
            run.error = "ocr_low_quality"
            return run

        _request(run, post, image.png, ocr, provider, deadline)
    except InvalidImage:
        run.error = "invalid_image"
    except OcrError as exc:
        run.ocr_status = "failed"
        run.error = (
            str(exc)
            if str(exc) in {"ocr_unavailable", "ocr_timeout", "ocr_invalid_output"}
            else "ocr_failed"
        )
    finally:
        run.duration_ms = _elapsed(start)
    return run


def extract_batch(
    batch: PrivateDevelopmentInput,
    images: Mapping[str, bytes],
    provider: Provider,
    *,
    diagnostic_ids: set[str] | None = None,
) -> ExtractionReport:
    start = perf_counter()
    deadline = start + BATCH_BUDGET_MS / 1000
    ordered = sorted(batch.posts, key=lambda post: post.order)
    if diagnostic_ids is not None:
        if not diagnostic_ids or not diagnostic_ids.issubset(p.id for p in ordered):
            raise ValueError("invalid diagnostic selection")
        ordered = [post for post in ordered if post.id in diagnostic_ids]
    runs = []
    quota_exhausted = False
    for post in ordered:
        if quota_exhausted:
            run = PostRun(post_id=post.id, error="quota_exhausted")
        else:
            run = _extract_one(
                post, images.get(post.image_ref, b""), provider, deadline=deadline
            )
            quota_exhausted = run.error == "quota_exhausted"
        runs.append(run)

    results = [run.result for run in runs if run.result is not None]
    evidence = None
    status = "incomplete"
    if len(results) == len(ordered) and diagnostic_ids is not None:
        status = "diagnostic_complete"
    elif len(results) == len(ordered):
        status = "complete"
        results = resolve_sources(ordered, results)
        evidence = PrivateRecomputeInput(
            posts=ordered,
            clues=merge_clues(results),
            contextual_evidence=[
                fact for result in results for fact in result.contextual_evidence
            ],
        )
    return ExtractionReport(
        provider=provider.name,
        status=status,
        posts=runs,
        duration_ms=_elapsed(start),
        evidence=evidence,
    )
