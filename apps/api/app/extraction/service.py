"""Local extraction only. The public FastAPI application does not expose this service."""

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
from app.validation.extraction import CaptionOrigin, merge_clues, validate_extraction
from app.validation.normalization import (
    distinguish_namesakes,
    resolve_sources,
    specific_institution,
)
from app.validation.signs import SignContext, bind_sign

from .groq import GroqProvider
from .images import InvalidImage, preprocess
from .ocr import OcrError, OcrResult, recognize
from .proposals import Rejection, schema_rejection
from .providers import (
    MIN_REQUEST_MS,
    REQUEST_BUDGET_MS,
    GeminiProvider,
    Provider,
    ProviderError,
    RequestTrace,
)

BATCH_BUDGET_MS = 44_000
BATCH_CLEANUP_MS = 1_000


class AttemptIssue(Contract):
    attempt: int
    category: str
    field: str
    reason: str
    timeout_ms: int = Field(ge=MIN_REQUEST_MS, le=REQUEST_BUDGET_MS)
    batch_remaining_ms: int = Field(ge=MIN_REQUEST_MS)
    duration_ms: int = Field(ge=0)
    http_status: int | None = None
    exception_class: str | None = None
    provider_code: int | None = None
    provider_status: str | None = None
    provider_reason: str | None = None
    retry: Literal[
        "validation",
        "transient",
        "fallback",
        "exhausted",
        "budget_exhausted",
        "not_retryable",
    ]


class PostRun(Contract):
    post_id: str
    status: Literal["complete", "incomplete"] = "incomplete"
    error: str | None = None
    duration_ms: int = 0
    attempts: int = 0
    request_trace: list[RequestTrace] = Field(default_factory=list)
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
    caption_origins: dict[str, CaptionOrigin] = Field(default_factory=dict)
    sign_context: SignContext | None = None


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


def _request_timeout(remaining_ms: int) -> int | None:
    usable_ms = remaining_ms - BATCH_CLEANUP_MS
    if usable_ms < MIN_REQUEST_MS:
        return None
    # The SDK rounds X-Server-Timeout up to whole seconds. Keep that deadline
    # inside the usable budget too.
    return min(REQUEST_BUDGET_MS, usable_ms // 1000 * 1000)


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
        if run.sign_context and run.sign_context.is_reference(clue):
            run.sign_context.references.append(clue)
            uncertain.update(o.id for o in clue.occurrences)
        elif clue.type == "institution" and not specific_institution(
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


def _request(
    run: PostRun,
    post: Post,
    png: bytes,
    ocr: OcrResult,
    provider: Provider,
    deadline: float,
    fallback: GroqProvider | None = None,
) -> None:
    retry_hint = ""
    # Validation and transport failures share one retry slot and batch deadline.
    for attempt in (1, 2):
        attempt_start = perf_counter()
        available = _remaining(deadline)
        timeout_ms = _request_timeout(available)
        if timeout_ms is None:
            if run.issues:
                run.issues[-1].retry = "budget_exhausted"
            else:
                run.error = "batch_budget_exhausted"
            return
        run.attempts = attempt
        run.request_trace.append(
            RequestTrace(provider=provider.name, model=provider.model, post_id=post.id)
        )
        error = "invalid_extraction"
        failure = None
        try:
            raw = provider.extract(
                post, png, ocr, timeout_ms=timeout_ms, retry_hint=retry_hint
            )
            origins = {}
            result, tentative = validate_extraction(raw, post, ocr, supplement=origins)
            sign_context = bind_sign(post, ocr, result)
            result.validate_against(post)
        except (TimeoutError, ProviderError) as exc:
            if isinstance(exc, TimeoutError):
                failure = ProviderError("provider_timeout", "transport_timeout")
                failure.exception_class = "TimeoutError"
            else:
                failure = exc
            error = str(failure)
            issue = Rejection(failure.category, "$", failure.reason)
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
            run.error = None
            run.sign_context = sign_context
            run.caption_origins = origins
            _record_result(run, result, tentative)
            return

        run.error = error
        if attempt == 1 and fallback and failure and failure.allows_fallback():
            # The secondary uses the only retry slot, with a freshly capped timeout.
            provider = fallback
            retry = "fallback"
        elif error == "provider_timeout":
            retry = "transient"
        elif error == "invalid_extraction":
            retry = "validation"
            retry_hint = (
                f"\nCorrect this validation issue: {issue.field} ({issue.reason})."
            )
        else:
            retry = "not_retryable"
        if retry != "not_retryable" and attempt == 2:
            retry = "exhausted"
        run.issues.append(
            AttemptIssue(
                attempt=attempt,
                category=issue.category,
                field=issue.field,
                reason=issue.reason,
                retry=retry,
                timeout_ms=timeout_ms,
                batch_remaining_ms=available,
                duration_ms=_elapsed(attempt_start),
                http_status=failure.http_status if failure else None,
                exception_class=failure.exception_class if failure else None,
                provider_code=failure.provider_code if failure else None,
                provider_status=failure.provider_status if failure else None,
                provider_reason=failure.provider_reason if failure else None,
            )
        )
        if retry not in {"validation", "transient", "fallback"}:
            return


def _extract_one(
    post: Post,
    data: bytes,
    provider: Provider,
    *,
    deadline: float | None = None,
    ocr_results: dict[str, OcrResult] | None = None,
    fallback: GroqProvider | None = None,
) -> PostRun:
    run = PostRun(post_id=post.id)
    start = perf_counter()
    if deadline is None:
        deadline = start + BATCH_BUDGET_MS / 1000
    if _request_timeout(_remaining(deadline)) is None:
        run.error = "batch_budget_exhausted"
        return run
    try:
        image = preprocess(data, post.image_ref)
        run.width, run.height = image.width, image.height
        run.gps_present = image.gps_present
        remaining = _remaining(deadline)
        if _request_timeout(remaining) is None:
            run.error = "batch_budget_exhausted"
            return run
        ocr = recognize(image, timeout=(remaining - BATCH_CLEANUP_MS) / 1000)
        if ocr_results is not None:
            ocr_results[post.id] = ocr
        run.ocr_status = ocr.status
        if ocr.status == "low_quality":
            run.error = "ocr_low_quality"
            return run

        _request(run, post, image.png, ocr, provider, deadline, fallback)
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
    ocr_results: dict[str, OcrResult] | None = None,
    fallback: GroqProvider | None = None,
) -> ExtractionReport:
    if fallback is not None and not (
        isinstance(provider, GeminiProvider) and isinstance(fallback, GroqProvider)
    ):
        raise ValueError("fallback_requires_gemini_and_groq")
    primary = provider.name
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
                post,
                images.get(post.image_ref, b""),
                provider,
                deadline=deadline,
                ocr_results=ocr_results,
                fallback=fallback,
            )
            quota_exhausted = run.error == "quota_exhausted"
            if fallback and run.issues and run.issues[0].retry == "fallback":
                # Don't keep hitting a rate-limited primary for later posts.
                if run.issues[0].category == "quota_exhausted":
                    provider, fallback = fallback, None
                elif quota_exhausted:
                    # Only the secondary ran out of quota.
                    fallback = None
                    quota_exhausted = False
        runs.append(run)

    results = [run.result for run in runs if run.result is not None]
    evidence = None
    status = "incomplete"
    if len(results) == len(ordered) and diagnostic_ids is not None:
        status = "diagnostic_complete"
    elif len(results) == len(ordered):
        status = "complete"
        friend_signs = frozenset(
            r.sign_context.image_occurrence_id
            for r in runs
            if r.sign_context
            and r.sign_context.subject != "self"
            and r.sign_context.image_occurrence_id
        )
        distinguish_namesakes(ordered, results, friend_signs=friend_signs)
        results = resolve_sources(ordered, results)
        evidence = PrivateRecomputeInput(
            posts=ordered,
            clues=merge_clues(results),
            contextual_evidence=[
                fact for result in results for fact in result.contextual_evidence
            ],
        )
    return ExtractionReport(
        provider="mixed"
        if any(
            request.provider != primary for run in runs for request in run.request_trace
        )
        else primary,
        status=status,
        posts=runs,
        duration_ms=_elapsed(start),
        evidence=evidence,
    )
