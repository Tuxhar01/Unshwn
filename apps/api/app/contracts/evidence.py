"""Strict wire types and the source references shared by inputs and results."""

from collections.abc import Iterable, Mapping, Sequence
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

Identifier = Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9_.-]*$")]
Text = Annotated[str, Field(pattern=r"\S")]
References = Annotated[list[Identifier], Field(min_length=1)]
Context = Annotated[Text, Field(description="Use 'unknown' when unavailable.")]


class Contract(BaseModel):
    model_config = ConfigDict(
        strict=True,
        extra="forbid",
        allow_inf_nan=False,
        hide_input_in_errors=True,
        revalidate_instances="always",
    )


def unique(values: Iterable[str | int], label: str) -> None:
    seen = set()
    for value in values:
        if value in seen:
            raise ValueError(f"duplicate {label}")
        seen.add(value)


def references(ids: Sequence[str], available: Iterable[str], label: str) -> None:
    unique(ids, label)
    if not set(ids).issubset(available):
        raise ValueError(f"unknown {label}")


class Post(Contract):
    id: Identifier
    order: int = Field(ge=0)
    image_ref: Identifier
    caption: str


def check_posts(posts: Sequence[Post]) -> None:
    unique((post.id for post in posts), "post ID")
    unique((post.order for post in posts), "post order")


class BoundingBox(Contract):
    """Normalized top-left corner and size in the upright image."""

    x: float = Field(ge=0, lt=1)
    y: float = Field(ge=0, lt=1)
    width: float = Field(gt=0, le=1)
    height: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def within_image(self) -> Self:
        if self.x + self.width > 1 or self.y + self.height > 1:
            raise ValueError("box extends outside the image")
        return self


class TextSpan(Contract):
    """Half-open [start, end) offsets in Unicode code points."""

    start: int = Field(ge=0)
    end: int = Field(gt=0)

    @model_validator(mode="after")
    def positive_length(self) -> Self:
        if self.end <= self.start:
            raise ValueError("span must have positive length")
        return self

    def slice(self, caption: str) -> str:
        if self.end > len(caption):
            raise ValueError("span extends outside the caption")
        return caption[self.start : self.end]


class Occurrence(Contract):
    id: Identifier
    post_id: Identifier
    source: Literal["image", "caption", "metadata"]
    evidence_text: Text
    legibility: Literal["legible", "partial", "illegible", "explicit"]
    box: BoundingBox | None = None
    span: TextSpan | None = None
    metadata_field: Literal["gps_present"] | None = None

    @model_validator(mode="after")
    def source_location(self) -> Self:
        if (
            (self.box is not None) != (self.source == "image")
            or (self.span is not None) != (self.source == "caption")
            or (self.metadata_field is not None) != (self.source == "metadata")
        ):
            raise ValueError("evidence needs exactly the location for its source")
        if self.source == "metadata" and self.evidence_text != "present":
            raise ValueError("GPS evidence may record presence only")
        return self


class ExtractedClue(Contract):
    id: Identifier
    type: Literal[
        "institution",
        "home_area",
        "landmark",
        "routine_time",
        "travel_date",
        "birth_date",
        "contact",
        "identifier",
        "vehicle",
        "family",
    ]
    normalized_value: Text
    subject: Context
    time_context: Context
    place_context: Context
    occurrences: list[Occurrence] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_occurrences(self) -> Self:
        unique((o.id for o in self.occurrences), "occurrence ID")
        if any(o.source == "metadata" for o in self.occurrences) and (
            self.normalized_value != "gps_present" or self.place_context != "unknown"
        ):
            raise ValueError("metadata must not contain coordinates")
        return self


class Clue(ExtractedClue):
    dismissed: bool


class ContextualEvidence(Contract):
    id: Identifier
    predicate: Literal[
        "repetition",
        "place_association",
        "home_departure",
        "home_return",
        "household_absence",
        "future_or_ongoing_trip",
    ]
    subject: Context
    time_context: Context
    place_context: Context
    occurrence_ids: References


def check_evidence(
    clues: Sequence[ExtractedClue],
    facts: Sequence[ContextualEvidence],
    sources: Mapping[str, Post | None],
) -> set[str]:
    """A single-post extraction can check IDs before the original caption is bound."""
    ids = [*sources, *(clue.id for clue in clues), *(fact.id for fact in facts)]
    unique(ids, "post, clue or contextual evidence ID")
    seen: set[str] = set()
    for clue in clues:
        for occurrence in clue.occurrences:
            if occurrence.id in seen:
                raise ValueError("duplicate occurrence ID across clues")
            seen.add(occurrence.id)
            if occurrence.post_id not in sources:
                raise ValueError("unknown occurrence post")
            post = sources[occurrence.post_id]
            if (
                post is not None
                and occurrence.span is not None
                and occurrence.span.slice(post.caption) != occurrence.evidence_text
            ):
                raise ValueError("caption evidence does not match its span")
    for fact in facts:
        references(fact.occurrence_ids, seen, "contextual occurrence ID")
    if seen.intersection(ids):
        raise ValueError("duplicate occurrence ID shared with another object")
    return seen.union(ids)
