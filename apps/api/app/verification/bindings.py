"""Derivatives are generated from the approved bundle. There is no replacement input."""

import json
from hashlib import sha256

from app.contracts import Action, Analysis, PrivateDevelopmentInput, RecomputeResult
from app.extraction.__main__ import APPROVED_INPUT, fingerprint, require_approved
from app.intervention.solver import candidates
from app.redaction.engine import EditedSet, apply


def digest(value: object) -> str:
    return sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def analysis_version(analysis: Analysis, content: str) -> str:
    # Saved copies change provenance, never the bound evidence or pixels.
    data = analysis.model_dump(
        include=set(Analysis.model_fields) - {"version", "provenance"}
    )
    return digest([content, data])


def edit_version(before: Analysis, actions: list[Action]) -> str:
    return digest(
        [
            "upright-padded-v1",
            APPROVED_INPUT,
            before.version,
            [a.model_dump() for a in actions],
        ]
    )


def derive(
    batch: PrivateDevelopmentInput,
    images: dict[str, bytes],
    before: RecomputeResult,
    actions: list[Action],
) -> EditedSet:
    require_approved(batch, images)
    if (
        batch.posts != before.posts
        or before.version != analysis_version(before, APPROVED_INPUT)
        or before.run_status != "complete"
        or before.provenance != "fresh"
    ):
        raise ValueError("stale baseline")
    valid = {a.id: a for a in candidates(before)}
    if not actions or any(valid.get(a.id) != a for a in actions):
        raise ValueError("unauthorized action")
    return apply(before, images, actions)


def check_derivative(
    batch: PrivateDevelopmentInput,
    images: dict[str, bytes],
    before: Analysis,
    actions: list[Action],
    edited: EditedSet,
    version: str,
) -> PrivateDevelopmentInput:
    """Reproduce edits from approved bytes to reject stale or substituted derivatives."""
    require_approved(batch, images)
    if (
        before.posts != batch.posts
        or before.version != analysis_version(before, APPROVED_INPUT)
        or edit_version(before, actions) != version
        or edited != apply(before, images, actions)
    ):
        raise ValueError("derivative binding mismatch")
    return PrivateDevelopmentInput(posts=edited.posts, fictional_authorized=True)


def bound_analysis(
    result: RecomputeResult, batch: PrivateDevelopmentInput, images: dict[str, bytes]
) -> Analysis:
    analysis = Analysis.model_validate(
        result.model_dump(include=set(Analysis.model_fields))
    )
    analysis.version = analysis_version(analysis, fingerprint(batch, images))
    return analysis
