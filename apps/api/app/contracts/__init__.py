"""Canonical Unshwn contracts."""

from .evidence import (
    BoundingBox,
    Clue,
    ContextualEvidence,
    ExtractedClue,
    Occurrence,
    Post,
    TextSpan,
)
from .inputs import (
    ExtractionResult,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
    PublicDemoInput,
    Selection,
)
from .reasoning import FixPlan, RecomputeResult, SupportPath, TippingPoint
from .results import Action, Analysis, Fix, Inference, SavedRun, VerificationResult

__all__ = [
    "Action",
    "Analysis",
    "BoundingBox",
    "Clue",
    "ContextualEvidence",
    "ExtractedClue",
    "ExtractionResult",
    "Fix",
    "FixPlan",
    "Inference",
    "Occurrence",
    "Post",
    "PrivateDevelopmentInput",
    "PrivateRecomputeInput",
    "PublicDemoInput",
    "RecomputeResult",
    "SavedRun",
    "Selection",
    "SupportPath",
    "TextSpan",
    "TippingPoint",
    "VerificationResult",
]
