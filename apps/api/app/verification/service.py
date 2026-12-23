"""Two isolated extraction passes over the approved fictional set."""

from dataclasses import dataclass
from datetime import UTC, date, datetime

from app.contracts import Action, Analysis, Fix, VerificationResult
from app.extraction.__main__ import live_provider, load_fixture, require_approved
from app.extraction.ocr import OcrError, recognize
from app.extraction.providers import MockProvider
from app.extraction.service import ExtractionReport, Mode, extract_batch
from app.inference.service import Scenario, version
from app.intervention.solver import solve
from app.redaction.engine import edited_region

from .bindings import bound_analysis, check_derivative, derive, edit_version
from .compare import (
    Changes,
    compare,
    covers_targets,
    lost_ocr,
    lost_untouched_evidence,
    residual,
    text_in_mask,
)


@dataclass(frozen=True)
class Run:
    result: VerificationResult
    reports: list[ExtractionReport]
    regions: dict[str, str]
    reasons: list[str]
    changes: Changes | None
    as_of: date

    @property
    def provider(self) -> str:
        return self.reports[0].provider

    @property
    def label(self) -> str:
        if self.result.status != "verified":
            return self.result.status
        return "live_verified" if self.provider == "gemini" else "offline_mock_passed"

    def diagnostics(self) -> dict:
        return {
            "provider": self.provider,
            "mode": self.reports[0].mode,
            "outcome": self.label,
            "reasons": self.reasons,
            "passes": [
                r.model_dump(
                    include={
                        "status": True,
                        "partial": True,
                        "duration_ms": True,
                        "batch_request": True,
                        "posts": {
                            "__all__": {
                                "post_id",
                                "attempts",
                                "issues",
                                "request_trace",
                                "duration_ms",
                                "error",
                                "ocr_status",
                                "status",
                            }
                        },
                    }
                )
                for r in self.reports
            ],
            "before": self.result.before.exposure_level,
            "after": self.result.after.exposure_level,
            "findings": [
                {"category": i.category, "severity": i.severity}
                for i in self.result.before.inferences
            ],
            "actions": [
                {"kind": a.kind, "post_id": a.post_id} for a in self.result.fix.actions
            ],
            "cost": self.result.fix.total_cost,
            "region_ocr": self.regions,
            "changes": vars(self.changes) if self.changes else None,
        }


def _incomplete(before: Analysis) -> Analysis:
    return Analysis(
        version=version(before.version + "-incomplete"),
        provenance="fresh",
        run_status="incomplete",
        posts=before.posts,
        clues=[],
        contextual_evidence=[],
        inferences=[],
        questions=[],
        exposure_level=None,
    )


def run(
    *,
    confirmed: bool,
    live: bool = False,
    first_action_only: bool = False,
    as_of: date | None = None,
    mode: Mode = "per-post",
) -> Run:
    if first_action_only and live:
        raise ValueError("partial checks are offline only")
    today = as_of or datetime.now(UTC).date()
    batch, images = load_fixture(confirmed=confirmed)
    require_approved(batch, images)
    provider = live_provider(batch, images) if live else MockProvider()
    original_ocr = {}
    original = extract_batch(
        batch, images, provider, ocr_results=original_ocr, mode=mode
    )
    reports = [original]
    scenario = Scenario.from_extraction(batch, original, as_of=today)
    baseline = scenario.recompute()
    before = bound_analysis(baseline, batch, images)
    baseline.version = before.version
    actions: list[Action] = []
    regions = {}
    approximate = False

    def finish(
        status: str,
        reasons: list[str],
        after: Analysis | None = None,
        changes: Changes | None = None,
    ) -> Run:
        success = status == "verified"
        fix = Fix(
            edit_version=edit_version(before, actions),
            actions=actions,
            occurrences_affected=sorted(
                {oid for a in actions for oid in a.occurrence_ids}
            ),
            inferences_removed=changes.removed if changes else [],
            total_cost=sum(a.cost for a in actions),
            approximate=approximate,
            verified=success,
        )
        result = VerificationResult(
            status=status,
            before=before,
            after=after or _incomplete(before),
            fix=fix,
            detail_obscured=success,
        )
        return Run(result, reports, regions, reasons, changes, today)

    if (
        not scenario.complete
        or original.mode != mode
        or original.provider != provider.name
    ):
        return finish("incomplete", ["original_extraction_incomplete"])
    plan = solve(scenario)
    actions = plan.actions[:1] if first_action_only else plan.actions
    approximate = plan.approximate
    if not actions:
        return finish("incomplete", ["no_applicable_intervention"])

    # The second call receives only generated media, captions and the same stateless
    # provider. Neither the previous report nor a fixture label file is an input.
    try:
        edited = derive(batch, images, baseline, actions)
        derivative = check_derivative(
            batch, images, before, actions, edited, edit_version(before, actions)
        )
    except ValueError:
        return finish("incomplete", ["edit_not_applied"])
    fresh_ocr = {}
    fresh = extract_batch(
        derivative, edited.images, provider, ocr_results=fresh_ocr, mode=mode
    )
    reports.append(fresh)
    rebuilt = Scenario.from_extraction(derivative, fresh, as_of=today)
    if (
        fresh.mode != mode
        or fresh.provider != original.provider
        or not rebuilt.complete
        or [(p.id, p.order) for p in derivative.posts]
        != [(p.id, p.order) for p in batch.posts]
    ):
        return finish("incomplete", ["edited_extraction_incomplete"])
    after = bound_analysis(rebuilt.recompute(), derivative, edited.images)
    if set(original_ocr) != set(fresh_ocr) or len(fresh_ocr) != len(batch.posts):
        return finish("incomplete", ["missing_ocr"])
    post_images = {p.id: edited.images[p.image_ref] for p in derivative.posts}
    reasons = []
    unreadable = False
    for post in original.posts:
        size = (post.width, post.height)
        edits = [a for a in actions if a.post_id == post.post_id]
        crop = next((a.box for a in edits if a.kind == "crop"), None)
        if lost_ocr(original_ocr[post.post_id], fresh_ocr[post.post_id], edits, size):
            unreadable = True
        for action in edits:
            if action.kind != "blur":
                continue
            try:
                if text_in_mask(fresh_ocr[post.post_id], action.box, size, crop):
                    reasons.append("full_image_text_in_mask")
                region = edited_region(
                    post_images[post.post_id], action.box, size, crop
                )
                check = recognize(region)
                regions[action.id] = check.status
                if check.status == "low_quality":
                    unreadable = True
                elif check.words:
                    reasons.append("region_text_detected")
            except (OcrError, ValueError):
                regions[action.id] = "failed"
                unreadable = True
    if unreadable or lost_untouched_evidence(before, after, actions):
        return finish("incomplete", ["unreadable_or_missing_evidence"])

    changes = compare(before, after)
    if not covers_targets(baseline, actions):
        reasons.append("uncovered_support")
    if any(i.severity >= 4 and i.id in changes.remaining for i in before.inferences):
        reasons.append("target_finding_remains")
    if residual(before, after, actions, fresh_ocr):
        reasons.append("target_detail_remains")
    return finish(
        "failed" if reasons else "verified", sorted(set(reasons)), after, changes
    )
