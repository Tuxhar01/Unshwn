"""Private-only, controlled live AI analysis route for approved fictional datasets.

Registered exclusively when ``create_app(private=True)``. Public builds never
expose this router or import provider credentials.
"""

from __future__ import annotations

import json
import os
from collections import ChainMap
from datetime import UTC, date, datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.contracts import FixPlan, Post, PrivateDevelopmentInput, RecomputeResult
from app.extraction.__main__ import API_ENV
from app.extraction.images import MAX_BYTES
from app.extraction.providers import (
    GEMINI_MODEL,
    GeminiProvider,
    Provider,
    ProviderError,
)
from app.extraction.service import ExtractionReport, Mode, extract_batch
from app.inference.service import Scenario
from app.intervention.solver import solve

FIXTURES = Path(__file__).resolve().parents[4] / "fixtures"
APPROVED_DATASETS: dict[str, tuple[str, str]] = {
    "unseen-campus": (
        "Unseen Campus (3 posts)",
        "7f10b5971792fe31f1e020f65b99b60104474adceb72fc11783de313dabd021e",
    ),
}


class LiveAnalyzeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dataset_id: Literal["unseen-campus"]
    confirm_fictional: Literal[True]
    mode: Mode = "per-post"


class StageStatus(BaseModel):
    id: Literal[
        "preparing_evidence",
        "ai_clue_extraction",
        "evidence_validation",
        "contextual_reasoning",
        "complete",
    ]
    label: str
    status: Literal["complete", "incomplete", "failed", "skipped"]


class LiveAnalysisResponse(BaseModel):
    dataset_id: str
    status: Literal["complete", "incomplete", "failed"]
    provenance: Literal["fresh"] = "fresh"
    provider: str
    model: str
    mode: Mode
    duration_ms: int = Field(ge=0)
    request_count: int = Field(ge=0)
    accepted_clue_count: int = Field(ge=0)
    rejected_issue_count: int = Field(ge=0)
    error: str | None = None
    issues: list[dict[str, object]] = Field(default_factory=list)
    stages: list[StageStatus]
    posts: list[Post]
    analysis: RecomputeResult | None = None
    fix_plan: FixPlan | None = None


def _settings() -> ChainMap[str, str | None]:
    from dotenv import dotenv_values

    local = dotenv_values(API_ENV, encoding="utf-8-sig", interpolate=False)
    return ChainMap(os.environ, local)


def _fingerprint(batch: PrivateDevelopmentInput, images: dict[str, bytes]) -> str:
    digest = sha256()
    for post in batch.posts:
        digest.update(post.model_dump_json().encode("utf-8"))
        digest.update(sha256(images.get(post.image_ref, b"")).digest())
    return digest.hexdigest()


def load_approved_dataset(
    dataset_id: str,
) -> tuple[PrivateDevelopmentInput, dict[str, bytes]]:
    entry = APPROVED_DATASETS.get(dataset_id)
    if entry is None:
        raise HTTPException(422, "Unknown fictional dataset")
    _, expected_digest = entry
    folder = FIXTURES / dataset_id
    manifest = json.loads((folder / "posts.json").read_text(encoding="utf-8"))
    batch = PrivateDevelopmentInput(posts=manifest, fictional_authorized=True)
    images: dict[str, bytes] = {}
    for post in batch.posts:
        path = folder / post.image_ref
        if path.is_file() and not path.is_symlink():
            with path.open("rb") as stream:
                images[post.image_ref] = stream.read(MAX_BYTES + 1)
    if (
        set(images) != {p.image_ref for p in batch.posts}
        or _fingerprint(batch, images) != expected_digest
    ):
        raise HTTPException(422, "Dataset integrity check failed")
    return batch, images


def _build_stages(
    report: ExtractionReport, reasoned: bool, failed_error: str | None
) -> list[StageStatus]:
    prep_ok = all(r.ocr_status not in {"failed", "not_run"} for r in report.posts)
    any_attempt = len(report.requests) > 0
    extraction_ok = report.status == "complete"
    validation_failed = any(
        issue.kind == "validation"
        for log in ([report.batch_request] if report.batch_request else report.posts)
        if log is not None
        for issue in log.issues
    )
    return [
        StageStatus(
            id="preparing_evidence",
            label="Preparing evidence",
            status="complete" if prep_ok else "incomplete",
        ),
        StageStatus(
            id="ai_clue_extraction",
            label="AI clue extraction",
            status="complete"
            if extraction_ok
            else ("failed" if failed_error else "incomplete")
            if any_attempt
            else "skipped",
        ),
        StageStatus(
            id="evidence_validation",
            label="Evidence validation",
            status="complete"
            if extraction_ok
            else ("incomplete" if validation_failed else "skipped"),
        ),
        StageStatus(
            id="contextual_reasoning",
            label="Contextual reasoning",
            status="complete" if reasoned else "skipped",
        ),
        StageStatus(
            id="complete",
            label="Analysis complete",
            status="complete" if reasoned else "incomplete",
        ),
    ]


def _default_provider() -> Provider:
    return GeminiProvider(_settings())


def build_router(
    *,
    as_of: date | None = None,
    provider_factory=None,
) -> APIRouter:
    router = APIRouter()
    factory = provider_factory or _default_provider

    @router.get("/live-status")
    def live_status() -> dict[str, object]:
        settings = _settings()
        enabled = settings.get("UNSHWN_ENABLE_LIVE_GEMINI") == "1"
        configured = bool((settings.get("GEMINI_API_KEY") or "").strip())
        return {
            "enabled": enabled and configured,
            "live_flag_enabled": enabled,
            "credentials_configured": configured,
            "provider": "gemini",
            "model": settings.get("GEMINI_MODEL", GEMINI_MODEL) or GEMINI_MODEL,
            "datasets": [
                {
                    "id": did,
                    "label": label,
                    "post_count": 3,
                    "has_precomputed_clues": False,
                }
                for did, (label, _) in APPROVED_DATASETS.items()
            ],
        }

    @router.post("/live-analyze", response_model=LiveAnalysisResponse)
    def live_analyze(payload: LiveAnalyzeRequest) -> LiveAnalysisResponse:
        batch, images = load_approved_dataset(payload.dataset_id)
        try:
            provider = factory()
        except ProviderError as exc:
            raise HTTPException(503, str(exc)) from None

        today = as_of or datetime.now(UTC).date()
        report = extract_batch(batch, images, provider, mode=payload.mode)

        logs = [report.batch_request] if report.batch_request else report.posts
        issues: list[dict[str, object]] = []
        primary_error: str | None = None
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

        analysis: RecomputeResult | None = None
        fix_plan: FixPlan | None = None
        reasoned = False
        if report.status == "complete" and not report.partial:
            scenario = Scenario.from_extraction(batch, report, as_of=today)
            analysis = scenario.recompute()
            if analysis.run_status == "complete":
                reasoned = True
                fix_plan = solve(scenario)

        accepted = (
            len(analysis.clues)
            if analysis is not None
            else sum(len(r.retained_clues) for r in report.posts)
        )
        status: Literal["complete", "incomplete", "failed"] = (
            "complete"
            if reasoned
            else "failed"
            if primary_error
            in {"provider_timeout", "quota_exhausted", "provider_unavailable", "provider_failed"}
            else "incomplete"
        )

        return LiveAnalysisResponse(
            dataset_id=payload.dataset_id,
            status=status,
            provider=report.provider,
            model=provider.model,
            mode=report.mode,
            duration_ms=report.duration_ms,
            request_count=len(report.requests),
            accepted_clue_count=accepted,
            rejected_issue_count=len(issues),
            error=None if reasoned else (primary_error or "analysis_incomplete"),
            issues=issues,
            stages=_build_stages(report, reasoned, primary_error),
            posts=sorted(batch.posts, key=lambda p: p.order),
            analysis=analysis,
            fix_plan=fix_plan,
        )

    return router
