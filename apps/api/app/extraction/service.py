"""Local extraction only. The public FastAPI application does not expose this service."""

from collections.abc import Mapping
from time import perf_counter
from typing import Literal, NamedTuple

from pydantic import Field, ValidationError

from app.contracts import (
    ContextualEvidence,
    ExtractedClue,
    ExtractionResult,
    Post,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
    TextSpan,
)
from app.contracts.evidence import Contract
from app.validation.context import validate_batch_facts
from app.validation.extraction import (
    CaptionOrigin,
    independent_clues,
    merge_clues,
    validate_extraction,
)
from app.validation.normalization import (
    distinguish_namesakes,
    introductions,
    resolve_sources,
    specific_institution,
)
from app.validation.signs import SignContext, bind_sign, describe_sign

from .groq import GroqProvider
from .images import InvalidImage, preprocess
from .ocr import OcrError, OcrResult, recognize
from .proposals import (
    BatchProposal,
    PostEvidence,
    Rejection,
    parse_batch,
    schema_rejection,
)
from .providers import (
    BATCH_INSTRUCTION,
    MIN_REQUEST_MS,
    REQUEST_BUDGET_MS,
    GeminiProvider,
    PreparedPost,
    Provider,
    ProviderError,
    RequestTrace,
    StructuredProvider,
    check_group,
)

BATCH_BUDGET_MS = 44_000
BATCH_CLEANUP_MS = 1_000
Mode = Literal["per-post", "batch"]
MODES = ("per-post", "batch")


class AttemptIssue(Contract):
    attempt: int
    kind: Literal["validation", "provider"]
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


class RequestLog(Contract):
    error: str | None = None
    attempts: int = 0
    request_trace: list[RequestTrace] = Field(default_factory=list)
    issues: list[AttemptIssue] = Field(default_factory=list)


class PostRun(RequestLog):
    post_id: str
    status: Literal["complete", "incomplete"] = "incomplete"
    duration_ms: int = 0
    width: int | None = None
    height: int | None = None
    gps_present: bool | None = None
    ocr_status: str = "not_run"
    result: ExtractionResult | None = None
    retained_clues: list[ExtractedClue] = Field(default_factory=list)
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
    fact_spans: dict[str, TextSpan] = Field(default_factory=dict)


class ExtractionReport(Contract):
    provider: str
    mode: Mode = "per-post"
    batch_request: RequestLog | None = None
    status: Literal["complete", "incomplete", "diagnostic_complete"]
    posts: list[PostRun]
    duration_ms: int
    evidence: PrivateRecomputeInput | None
    partial: bool = False

    @property
    def requests(self) -> list[RequestTrace]:
        if self.batch_request is not None:
            return self.batch_request.request_trace
        return [t for post in self.posts for t in post.request_trace]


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


class _Validated(NamedTuple):
    result: ExtractionResult
    visuals: list[ExtractedClue]
    origins: dict[str, CaptionOrigin]
    sign: SignContext | None
    anchors: dict[str, TextSpan]


def _validate_post(
    item: PreparedPost, proposal: PostEvidence, aliases: set[str]
) -> _Validated:
    post, _, ocr = item
    origins = {}
    context = describe_sign(post)
    try:
        raw, spans = proposal.bind(post)
        result, visuals = validate_extraction(
            raw,
            post,
            ocr,
            supplement=origins,
            sign_reference=context.span
            if context and context.kind == "home_area"
            else None,
        )
        sign = bind_sign(post, ocr, result, context)
        for index, clue in enumerate(result.clues):
            if clue.type == "home_area" and any(
                o.box and (not sign or sign.image_occurrence_id != o.id)
                for o in clue.occurrences
            ):
                raise Rejection(
                    "unsupported_claim", f"$.clues[{index}]", "unconfirmed_residence"
                )
        result.validate_against(post)
        anchors = {}
        if spans is not None:
            anchors = validate_batch_facts(result, post, spans, aliases)
    except Rejection as exc:
        if proposal.response_index is None:
            raise
        raise exc.at_post(proposal.response_index) from None
    return _Validated(result, visuals, origins, sign, anchors)


def _retain_post(item: PreparedPost, proposal: PostEvidence) -> list[ExtractedClue]:
    post, _, ocr = item
    clues = independent_clues(proposal, post, ocr)
    # A failed response cannot establish a new association or affiliation.
    # Apply the usual sign checks to explicit residential image claims only.
    sign = describe_sign(post)
    if sign and sign.kind == "home_area" and any(c.type == "home_area" for c in clues):
        result = ExtractionResult(post_id=post.id, clues=clues, contextual_evidence=[])
        bind_sign(post, ocr, result, sign)
    return [
        c
        for c in clues
        if not (sign and sign.is_reference(c))
        and not (
            c.type == "institution" and not specific_institution(c.normalized_value)
        )
        and not (
            c.type == "home_area"
            and any(
                o.box and (not sign or sign.image_occurrence_id != o.id)
                for o in c.occurrences
            )
        )
    ]


def _record_result(run: PostRun, validated: _Validated) -> None:
    result, visuals, run.caption_origins, run.sign_context, run.fact_spans = validated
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


def _retry_hint(issue: Rejection) -> str:
    reason = issue.reason
    if reason == "unsupported_fact":
        return (
            f"\nCorrect this validation issue: {issue.field} ({reason}). "
            "Omit contextual_evidence entries (return []) unless a verbatim quote "
            "from that SAME caption explicitly contains a cue for repetition, "
            "place_association, home_departure, home_return, household_absence, "
            "or future_or_ongoing_trip. Do not emit facts for ownership, email, "
            "birthday, or negated/uncertain statements."
        )
    if reason in {"quote_not_found", "quote_does_not_match", "outside_caption"}:
        return (
            f"\nCorrect this validation issue: {issue.field} ({reason}). "
            "If source is 'caption', copy evidence_text verbatim with exact casing "
            "from that post's caption (never from the image or OCR). If the text "
            "appears only in the image, set source='image' with exact OCR text and box."
        )
    if reason in {"unconfirmed_ocr_location", "missing_box"}:
        return (
            f"\nCorrect this validation issue: {issue.field} ({reason}). "
            "Copy the exact OCR text and normalized box object from the supplied "
            "ocr (or candidate_contacts) array for that post. Omit any image text "
            "not present in ocr."
        )
    if reason == "conflicting_owner":
        return (
            f"\nCorrect this validation issue: {issue.field} ({reason}). "
            "Use 'self' only when the text explicitly asserts author ownership; "
            "otherwise use the named subject or 'unknown'. Do not merge distinct people."
        )
    return f"\nCorrect this validation issue: {issue.field} ({reason})."


def _request(
    run: PostRun,
    post: Post,
    png: bytes,
    ocr: OcrResult,
    provider: Provider,
    deadline: float,
    fallback: GroqProvider | None = None,
) -> None:
    _send(run, [run], [(post, png, ocr)], provider, deadline, fallback)


def _send(
    run: RequestLog,
    posts: list[PostRun],
    inputs: list[PreparedPost],
    provider: Provider,
    deadline: float,
    fallback: GroqProvider | None = None,
) -> None:
    grouped = not isinstance(run, PostRun)
    aliases = {
        name for post, _, _ in inputs for name, _, _ in introductions(post.caption)
    }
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
            RequestTrace(
                provider=provider.name,
                model=provider.model,
                post_id=None if grouped else inputs[0][0].id,
            )
        )
        error = "invalid_extraction"
        failure = None
        proposals = []
        for target in posts:
            target.retained_clues = []
        try:
            if grouped:
                body = provider.generate(
                    inputs,
                    instruction=BATCH_INSTRUCTION + retry_hint,
                    schema=BatchProposal.model_json_schema(),
                    timeout_ms=timeout_ms,
                )
                proposals = parse_batch(body, [p for p, _, _ in inputs])
            elif isinstance(provider, StructuredProvider):
                raw = provider.propose(
                    inputs[0], timeout_ms=timeout_ms, retry_hint=retry_hint
                )
                proposals = [PostEvidence(raw)]
            else:
                raw = provider.extract(
                    *inputs[0], timeout_ms=timeout_ms, retry_hint=retry_hint
                )
                proposals = [PostEvidence(raw)]
            # Validate every post before committing any result, including supplements.
            validated = [
                _validate_post(item, proposal, aliases)
                for item, proposal in zip(inputs, proposals, strict=True)
            ]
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
            # The complete schema and all post assignments must be valid first.
            # Nothing retained here can enter a normal result or survive a retry.
            if proposals:
                for target, item, proposal in zip(
                    posts, inputs, proposals, strict=True
                ):
                    if not _remaining(deadline):
                        break
                    target.retained_clues = _retain_post(item, proposal)
        except ValidationError as exc:
            issue = schema_rejection(exc)
        except ValueError:
            issue = Rejection("schema_error", "$", "validation_failed")
        else:
            if not _remaining(deadline):
                run.error = "batch_budget_exhausted"
                return
            run.error = None
            for target, item in zip(posts, validated, strict=True):
                _record_result(target, item)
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
            retry_hint = _retry_hint(issue)
        else:
            retry = "not_retryable"
        if retry != "not_retryable" and attempt == 2:
            retry = "exhausted"
        run.issues.append(
            AttemptIssue(
                attempt=attempt,
                kind="provider" if failure else "validation",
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


def _prepare(
    run: PostRun,
    post: Post,
    data: bytes,
    deadline: float,
    ocr_results: dict[str, OcrResult] | None,
) -> PreparedPost | None:
    start = perf_counter()
    if _request_timeout(_remaining(deadline)) is None:
        run.error = "batch_budget_exhausted"
        return None
    try:
        image = preprocess(data, post.image_ref)
        run.width, run.height = image.width, image.height
        run.gps_present = image.gps_present
        remaining = _remaining(deadline)
        if _request_timeout(remaining) is None:
            run.error = "batch_budget_exhausted"
            return None
        ocr = recognize(image, timeout=(remaining - BATCH_CLEANUP_MS) / 1000)
        if ocr_results is not None:
            ocr_results[post.id] = ocr
        run.ocr_status = ocr.status
        if ocr.status == "low_quality":
            run.error = "ocr_low_quality"
            return None

        return post, image.png, ocr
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
    return None


def _extract_one(
    post: Post,
    data: bytes,
    provider: Provider,
    *,
    deadline: float | None = None,
    ocr_results: dict[str, OcrResult] | None = None,
    fallback: GroqProvider | None = None,
) -> PostRun:
    start = perf_counter()
    if deadline is None:
        deadline = start + BATCH_BUDGET_MS / 1000
    run = PostRun(post_id=post.id)
    prepared = _prepare(run, post, data, deadline, ocr_results)
    if prepared is not None:
        _request(run, *prepared, provider, deadline, fallback)
    run.duration_ms = _elapsed(start)
    return run


def _group(
    ordered: list[Post],
    images: Mapping[str, bytes],
    provider: Provider,
    deadline: float,
    ocr_results: dict[str, OcrResult] | None,
) -> tuple[list[PostRun], RequestLog]:
    runs = [PostRun(post_id=p.id) for p in ordered]
    log = RequestLog()
    inputs = []
    for post, run in zip(ordered, runs, strict=True):
        prepared = _prepare(
            run, post, images.get(post.image_ref, b""), deadline, ocr_results
        )
        if prepared is None:
            log.error = "batch_preparation_failed"
            break
        inputs.append(prepared)
    if log.error is None:
        check_group(provider.name, inputs)
        _send(log, runs, inputs, provider, deadline)
    if log.error:
        for run in runs:
            run.error = run.error or log.error
    return runs, log


def extract_batch(
    batch: PrivateDevelopmentInput,
    images: Mapping[str, bytes],
    provider: Provider,
    *,
    diagnostic_ids: set[str] | None = None,
    ocr_results: dict[str, OcrResult] | None = None,
    fallback: GroqProvider | None = None,
    mode: Mode = "per-post",
) -> ExtractionReport:
    if mode not in MODES or (mode == "batch" and fallback is not None):
        raise ValueError("invalid_mode_or_fallback")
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
    batch_request = None
    if mode == "batch":
        runs, batch_request = _group(ordered, images, provider, deadline, ocr_results)
    else:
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
        mode=mode,
        batch_request=batch_request,
        status=status,
        partial=status == "incomplete"
        and any(r.retained_clues or (r.result and r.result.clues) for r in runs),
        posts=runs,
        duration_ms=_elapsed(start),
        evidence=evidence,
    )
