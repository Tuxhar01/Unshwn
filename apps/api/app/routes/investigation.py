"""Private-only, in-memory user investigation route for opt-in self-audits.

Mounted exclusively when ``create_app(private=True)``. Public builds return
404 for every route in this module. Uploaded bytes never touch disk and are
discarded as soon as the response finishes.
"""

from __future__ import annotations

import base64
import binascii
import os
import threading
from collections import ChainMap
from datetime import UTC, date, datetime
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.contracts import (
    Action,
    Analysis,
    FixPlan,
    Post,
    PrivateDevelopmentInput,
    RecomputeResult,
)
from app.extraction.__main__ import API_ENV
from app.extraction.images import MAX_BYTES, InvalidImage, preprocess
from app.extraction.providers import (
    GEMINI_MODEL,
    GeminiProvider,
    Provider,
    ProviderError,
)
from app.extraction.service import (
    Mode,
    _extract_one,
    extract_batch,
)
from app.inference.service import Scenario
from app.intervention.solver import solve
from app.redaction.engine import apply as apply_edits
from app.verification.compare import compare as compare_findings
from app.verification.compare import residual as has_residual

MAX_POSTS = 5
MAX_BASE64_LEN = 4 * ((MAX_BYTES + 2) // 3) + 64
_CONCURRENCY = threading.Semaphore(1)


class UserPostUpload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_-]{0,31}$")
    order: int = Field(ge=1, le=MAX_POSTS)
    caption: str = Field(default="", max_length=2000)
    filename: str = Field(min_length=1, max_length=120)
    image_base64: str = Field(min_length=1, max_length=MAX_BASE64_LEN)


class UserInvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    posts: list[UserPostUpload] = Field(min_length=1, max_length=MAX_POSTS)
    confirm_authorized: Literal[True]
    consent_third_party_ai: Literal[True]
    mode: Mode = "per-post"


class UserInvestigationResponse(BaseModel):
    status: Literal["complete", "incomplete", "failed"]
    provenance: Literal["fresh"] = "fresh"
    source: Literal["user_upload"] = "user_upload"
    provider: str
    model: str
    mode: Mode
    duration_ms: int = Field(ge=0)
    request_count: int = Field(ge=0)
    accepted_clue_count: int = Field(ge=0)
    rejected_issue_count: int = Field(ge=0)
    error: str | None = None
    issues: list[dict[str, object]] = Field(default_factory=list)
    posts: list[Post]
    analysis: RecomputeResult | None = None
    fix_plan: FixPlan | None = None
    zero_findings_note: str | None = None


def _settings() -> ChainMap[str, str | None]:
    from dotenv import dotenv_values

    local = dotenv_values(API_ENV, encoding="utf-8-sig", interpolate=False)
    return ChainMap(os.environ, local)


def _decode_image(payload: str) -> bytes:
    # Strip optional data URL prefix safely
    encoded = payload.split(",", 1)[1] if payload.startswith("data:") and "," in payload else payload
    try:
        data = base64.b64decode(encoded, validate=True)
    except (binascii.Error, ValueError):
        raise HTTPException(422, "Invalid image encoding") from None
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, "Image exceeds the 5 MB limit")
    return data


class VerifyInvestigationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    posts: list[UserPostUpload] = Field(min_length=2, max_length=MAX_POSTS)
    before: Analysis
    actions: list[Action] = Field(min_length=1)
    confirm_authorized: Literal[True]
    consent_third_party_ai: Literal[True]
    mode: Mode = "per-post"


class VerifyInvestigationResponse(BaseModel):
    status: Literal["verified", "partially_effective", "failed", "inconclusive"]
    provenance: Literal["fresh"] = "fresh"
    provider: str
    model: str
    mode: Mode
    duration_ms: int = Field(ge=0)
    request_count: int = Field(ge=0)
    total_cost: int = Field(ge=0)
    before_exposure: str | None
    after_exposure: str | None
    removed_finding_ids: list[str]
    remaining_finding_ids: list[str]
    new_finding_ids: list[str]
    residual_detected: bool
    error: str | None = None
    after_posts: list[Post]
    after_clues: list[dict[str, object]] = Field(default_factory=list)
    after_findings: list[dict[str, object]] = Field(default_factory=list)
    modified_images_base64: dict[str, str]


def _decode_and_clean(
    uploads: list[UserPostUpload],
) -> tuple[list[Post], dict[str, bytes]]:
    ordered_uploads = sorted(uploads, key=lambda p: p.order)
    posts: list[Post] = []
    images: dict[str, bytes] = {}
    for idx, item in enumerate(ordered_uploads, 1):
        raw = _decode_image(item.image_base64)
        input_ext = ".jpg" if raw.startswith(b"\xff\xd8\xff") else ".png"
        try:
            clean = preprocess(raw, f"upload-{idx}{input_ext}")
        except InvalidImage:
            raise HTTPException(422, "Unsupported or invalid image file") from None
        ref = f"upload-{idx}.png"
        posts.append(
            Post(id=item.id, order=item.order, image_ref=ref, caption=item.caption)
        )
        images[ref] = clean.png
    return posts, images


def _default_provider() -> Provider:
    return GeminiProvider(_settings())


def build_router(
    *,
    as_of: date | None = None,
    provider_factory=None,
) -> APIRouter:
    router = APIRouter()
    factory = provider_factory or _default_provider

    @router.get("/investigate/status")
    def investigate_status() -> dict[str, object]:
        settings = _settings()
        enabled = settings.get("UNSHWN_ENABLE_LIVE_GEMINI") == "1"
        configured = bool((settings.get("GEMINI_API_KEY") or "").strip())
        return {
            "enabled": enabled and configured,
            "live_flag_enabled": enabled,
            "credentials_configured": configured,
            "max_posts": MAX_POSTS,
            "max_bytes": MAX_BYTES,
            "provider": "gemini",
            "model": settings.get("GEMINI_MODEL", GEMINI_MODEL) or GEMINI_MODEL,
            "disclosure": (
                "Images, captions and OCR text are sent to Google Gemini for clue "
                "extraction only. Uploaded content is processed in memory and not "
                "persisted by Unshwn. Check Gemini API retention terms before uploading."
            ),
        }

    @router.post("/investigate", response_model=UserInvestigationResponse)
    def investigate(payload: UserInvestigationRequest) -> UserInvestigationResponse:
        ids = [p.id for p in payload.posts]
        orders = [p.order for p in payload.posts]
        if len(set(ids)) != len(ids) or len(set(orders)) != len(orders):
            raise HTTPException(422, "Post IDs and orders must be unique")

        if not _CONCURRENCY.acquire(blocking=False):
            raise HTTPException(429, "Another investigation is currently running")
        try:
            posts, images = _decode_and_clean(payload.posts)

            try:
                provider = factory()
            except ProviderError as exc:
                raise HTTPException(503, str(exc)) from None

            today = as_of or datetime.now(UTC).date()
            issues: list[dict[str, object]] = []
            primary_error: str | None = None
            analysis: RecomputeResult | None = None
            fix_plan: FixPlan | None = None
            request_count = 0
            duration_ms = 0
            accepted = 0
            complete = False

            if len(posts) == 1:
                # Single-post self-audit uses the same validator and OCR pipeline.
                post = posts[0]
                run = _extract_one(post, images[post.image_ref], provider)
                duration_ms = run.duration_ms
                request_count = len(run.request_trace)
                primary_error = run.error
                for issue in run.issues:
                    issues.append(
                        {
                            "kind": issue.kind,
                            "category": issue.category,
                            "field": issue.field,
                            "reason": issue.reason,
                            "retry": issue.retry,
                        }
                    )
                if run.status == "complete" and run.result is not None:
                    accepted = len(run.result.clues)
                    complete = True
            else:
                batch = PrivateDevelopmentInput(posts=posts, fictional_authorized=True)
                report = extract_batch(batch, images, provider, mode=payload.mode)
                duration_ms = report.duration_ms
                request_count = len(report.requests)
                logs = [report.batch_request] if report.batch_request else report.posts
                for log in logs:
                    if log is None:
                        continue
                    if log.error and primary_error is None:
                        primary_error = log.error
                    for issue in log.issues:
                        issues.append(
                            {
                                "kind": issue.kind,
                                "category": issue.category,
                                "field": issue.field,
                                "reason": issue.reason,
                                "retry": issue.retry,
                            }
                        )
                if report.status == "complete" and not report.partial:
                    scenario = Scenario.from_extraction(batch, report, as_of=today)
                    analysis = scenario.recompute()
                    if analysis.run_status == "complete":
                        complete = True
                        accepted = len(analysis.clues)
                        fix_plan = solve(scenario)
                else:
                    accepted = sum(len(r.retained_clues) for r in report.posts)

            status: Literal["complete", "incomplete", "failed"] = (
                "complete"
                if complete
                else "failed"
                if primary_error
                in {
                    "provider_timeout",
                    "quota_exhausted",
                    "provider_unavailable",
                    "provider_failed",
                }
                else "incomplete"
            )
            zero_note = None
            if complete and (analysis is None or len(analysis.inferences) == 0):
                zero_note = (
                    "No rules triggered for the analysed content. This only describes "
                    "the rules tested and does not guarantee privacy or safety."
                )

            return UserInvestigationResponse(
                status=status,
                provider=provider.name,
                model=provider.model,
                mode=payload.mode,
                duration_ms=duration_ms,
                request_count=request_count,
                accepted_clue_count=accepted,
                rejected_issue_count=len(issues),
                error=None if complete else (primary_error or "analysis_incomplete"),
                issues=issues,
                posts=posts,
                analysis=analysis,
                fix_plan=fix_plan,
                zero_findings_note=zero_note,
            )
        finally:
            _CONCURRENCY.release()

    @router.post("/investigate/verify", response_model=VerifyInvestigationResponse)
    def verify_investigation(
        payload: VerifyInvestigationRequest,
    ) -> VerifyInvestigationResponse:
        ids = [p.id for p in payload.posts]
        orders = [p.order for p in payload.posts]
        if len(set(ids)) != len(ids) or len(set(orders)) != len(orders):
            raise HTTPException(422, "Post IDs and orders must be unique")
        if payload.before.run_status != "complete":
            raise HTTPException(422, "Baseline analysis must be complete")

        if not _CONCURRENCY.acquire(blocking=False):
            raise HTTPException(429, "Another investigation is currently running")
        try:
            posts, images = _decode_and_clean(payload.posts)
            # Align image_refs between uploaded posts and baseline analysis
            ref_by_id = {p.id: p.image_ref for p in posts}
            before_posts = [
                p.model_copy(update={"image_ref": ref_by_id[p.id]})
                for p in payload.before.posts
                if p.id in ref_by_id
            ]
            if len(before_posts) != len(posts):
                raise HTTPException(422, "Baseline posts do not match uploads")
            aligned_before = payload.before.model_copy(update={"posts": before_posts})
            remapped_images = dict(images)

            try:
                edited = apply_edits(aligned_before, remapped_images, payload.actions)
            except ValueError as exc:
                raise HTTPException(422, f"Invalid edit parameters: {exc}") from None

            try:
                provider = factory()
            except ProviderError as exc:
                raise HTTPException(503, str(exc)) from None

            today = as_of or datetime.now(UTC).date()
            edited_batch = PrivateDevelopmentInput(
                posts=edited.posts, fictional_authorized=True
            )
            fresh_ocr = {}
            report = extract_batch(
                edited_batch,
                edited.images,
                provider,
                ocr_results=fresh_ocr,
                mode=payload.mode,
            )
            total_cost = sum(a.cost for a in payload.actions)
            modified_b64 = {
                p.id: "data:image/png;base64,"
                + base64.b64encode(edited.images[p.image_ref]).decode("ascii")
                for p in edited.posts
            }

            if report.status != "complete" or report.partial:
                logs = [report.batch_request] if report.batch_request else report.posts
                err = next(
                    (log.error for log in logs if log is not None and log.error),
                    "fresh_extraction_incomplete",
                )
                return VerifyInvestigationResponse(
                    status="inconclusive",
                    provider=provider.name,
                    model=provider.model,
                    mode=payload.mode,
                    duration_ms=report.duration_ms,
                    request_count=len(report.requests),
                    total_cost=total_cost,
                    before_exposure=aligned_before.exposure_level,
                    after_exposure=None,
                    removed_finding_ids=[],
                    remaining_finding_ids=[],
                    new_finding_ids=[],
                    residual_detected=False,
                    error=err,
                    after_posts=edited.posts,
                    modified_images_base64=modified_b64,
                )

            rebuilt = Scenario.from_extraction(edited_batch, report, as_of=today)
            after_analysis = rebuilt.recompute()
            changes = compare_findings(aligned_before, after_analysis)
            residual_found = has_residual(
                aligned_before, after_analysis, payload.actions, fresh_ocr
            )
            high_remaining = any(
                i.severity >= 4 and i.id in changes.remaining
                for i in aligned_before.inferences
            )

            if not high_remaining and not residual_found and not changes.new:
                outcome: Literal[
                    "verified", "partially_effective", "failed", "inconclusive"
                ] = "verified"
            elif changes.removed and (high_remaining or residual_found or changes.new):
                outcome = "partially_effective"
            else:
                outcome = "failed"

            return VerifyInvestigationResponse(
                status=outcome,
                provider=provider.name,
                model=provider.model,
                mode=payload.mode,
                duration_ms=report.duration_ms,
                request_count=len(report.requests),
                total_cost=total_cost,
                before_exposure=aligned_before.exposure_level,
                after_exposure=after_analysis.exposure_level,
                removed_finding_ids=changes.removed,
                remaining_finding_ids=changes.remaining,
                new_finding_ids=changes.new,
                residual_detected=residual_found,
                error=None,
                after_posts=edited.posts,
                after_clues=[
                    {
                        "type": c.type,
                        "value": c.normalized_value,
                        "subject": c.subject,
                        "post_ids": [o.post_id for o in c.occurrences],
                        "sources": [o.source for o in c.occurrences],
                    }
                    for c in after_analysis.clues
                ],
                after_findings=[
                    {
                        "id": f.id,
                        "category": f.category,
                        "severity": f.severity,
                        "evidence_level": f.evidence_level,
                    }
                    for f in after_analysis.inferences
                ],
                modified_images_base64=modified_b64,
            )
        finally:
            _CONCURRENCY.release()

    return router
