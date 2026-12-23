"""The model proposes observations. The application owns identities and offsets."""

from typing import Literal, NamedTuple

from pydantic import Field, ValidationError

from app.contracts import (
    BoundingBox,
    ContextualEvidence,
    ExtractedClue,
    ExtractionResult,
    Occurrence,
    Post,
    TextSpan,
)
from app.contracts.evidence import (
    ClueType,
    Context,
    ContextPredicate,
    Contract,
    Identifier,
    Text,
)


class Rejection(ValueError):
    """Only application-defined constants and numeric indices belong in diagnostics."""

    def __init__(self, category: str, field: str, reason: str):
        super().__init__(reason)
        self.category = category
        self.field = field
        self.reason = reason

    def at_post(self, index: int) -> "Rejection":
        field = f"$.posts[{index}]" + self.field.removeprefix("$")
        return Rejection(self.category, field, self.reason)


class Observation(Contract):
    type: ClueType
    subject: Context
    time_context: Context
    place_context: Context
    source: Literal["caption", "image", "visual"]
    evidence_text: Text
    box: BoundingBox | None = None


class Fact(Contract):
    predicate: ContextPredicate
    subject: Context
    time_context: Context
    place_context: Context
    occurrence_indices: list[int] = Field(min_length=1)


class Proposal(Contract):
    clues: list[Observation]
    contextual_evidence: list[Fact]


class BatchFact(Fact):
    evidence_text: Text


class PostProposal(Contract):
    post_id: Identifier
    clues: list[Observation]
    contextual_evidence: list[BatchFact]


class BatchProposal(Contract):
    posts: list[PostProposal]


class PostEvidence(NamedTuple):
    raw: str | ExtractionResult | Proposal | PostProposal
    response_index: int | None = None

    def bind(self, post: Post) -> tuple[str | ExtractionResult, list[TextSpan] | None]:
        if not isinstance(self.raw, Proposal | PostProposal):
            return self.raw, None
        result = materialize(self.raw, post)
        if isinstance(self.raw, Proposal):
            return result, None
        return result, [
            _caption_span(
                post.caption,
                fact.evidence_text,
                f"$.contextual_evidence[{i}].evidence_text",
            )
            for i, fact in enumerate(self.raw.contextual_evidence)
        ]


_SAFE_FIELDS = {"inferences", "category"} | frozenset(
    name
    for model in (
        Proposal,
        PostProposal,
        BatchProposal,
        Observation,
        Fact,
        BoundingBox,
        ExtractionResult,
        ExtractedClue,
        Occurrence,
        TextSpan,
        ContextualEvidence,
    )
    for name in model.model_fields
)


def schema_rejection(exc: ValidationError) -> Rejection:
    # Extra field names, validator messages and Pydantic inputs can all contain user data.
    error = exc.errors(include_input=False, include_context=False, include_url=False)[0]
    kind = error["type"]
    if kind == "json_invalid":
        return Rejection("malformed_response", "$", "invalid_json")
    path = "$"
    for item in error["loc"]:
        if isinstance(item, int):
            path += f"[{item}]"
        elif item in _SAFE_FIELDS:
            path += f".{item}"
        else:
            path += ".<unknown>"
    if "span" in error["loc"]:
        return Rejection("invalid_span", path, "invalid_offsets")
    return Rejection("schema_error", path, kind)


def _caption_span(caption: str, quote: str, path: str) -> TextSpan:
    start = caption.find(quote)
    if start < 0:
        raise Rejection("evidence_mismatch", path, "quote_not_found")
    # Search from the next code point, including overlapping repetitions.
    if caption.find(quote, start + 1) >= 0:
        raise Rejection("invalid_span", path, "ambiguous_quote")
    return TextSpan(start=start, end=start + len(quote))


def parse_proposal(raw: str, post: Post) -> ExtractionResult:
    return materialize(Proposal.model_validate_json(raw), post)


def parse_batch(raw: str, posts: list[Post]) -> list[PostEvidence]:
    rows = BatchProposal.model_validate_json(raw).posts
    assigned = {row.post_id: (i, row) for i, row in enumerate(rows)}
    if len(rows) != len(assigned):
        raise Rejection("schema_error", "$.posts", "duplicate_post")
    if set(assigned) != {p.id for p in posts}:
        raise Rejection("evidence_mismatch", "$.posts", "missing_or_unexpected_post")
    # Never zip source data to model order. Indices are local to the named post.
    return [PostEvidence(assigned[p.id][1], assigned[p.id][0]) for p in posts]


def materialize(
    proposal: Proposal | PostProposal, post: Post, *, start: int = 0
) -> ExtractionResult:
    clues = []
    for index, item in enumerate(proposal.clues, start):
        path = f"$.clues[{index}]"
        caption = item.source == "caption"
        if (caption and item.box is not None) or (not caption and item.box is None):
            raise Rejection("schema_error", path + ".box", "wrong_source_location")
        span = (
            _caption_span(post.caption, item.evidence_text, path + ".evidence_text")
            if caption
            else None
        )
        occurrence = Occurrence(
            id=f"o{index}",
            post_id=post.id,
            source="caption" if caption else "image",
            legibility={
                "caption": "explicit",
                "image": "legible",
                "visual": "illegible",
            }[item.source],
            evidence_text=item.evidence_text,
            box=item.box,
            span=span,
        )
        clues.append(
            ExtractedClue(
                id=f"c{index}",
                type=item.type,
                normalized_value=item.evidence_text,
                subject=item.subject,
                time_context=item.time_context,
                place_context=item.place_context,
                occurrences=[occurrence],
            )
        )

    facts = []
    for index, fact in enumerate(proposal.contextual_evidence):
        path = f"$.contextual_evidence[{index}].occurrence_indices"
        refs = fact.occurrence_indices
        if len(set(refs)) != len(refs):
            raise Rejection("schema_error", path, "duplicate_reference")
        for position, ref in enumerate(refs):
            if not 0 <= ref < len(clues):
                raise Rejection(
                    "schema_error", f"{path}[{position}]", "unknown_reference"
                )
            if proposal.clues[ref].source == "visual":
                raise Rejection(
                    "unsupported_claim", f"{path}[{position}]", "tentative_support"
                )
        facts.append(
            ContextualEvidence(
                id=f"f{index}",
                predicate=fact.predicate,
                subject=fact.subject,
                time_context=fact.time_context,
                place_context=fact.place_context,
                occurrence_ids=[clues[ref].occurrences[0].id for ref in refs],
            )
        )
    return ExtractionResult(post_id=post.id, clues=clues, contextual_evidence=facts)
