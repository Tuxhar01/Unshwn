"""Untrusted single-post extraction, development and demo inputs."""

from collections.abc import Mapping
from typing import Annotated, Self

from pydantic import Field, model_validator

from .evidence import (
    ContextualEvidence,
    Contract,
    ExtractedClue,
    Identifier,
    Post,
    check_evidence,
    check_posts,
    references,
    unique,
)
from .results import Analysis


class ExtractionResult(Contract):
    post_id: Identifier
    clues: list[ExtractedClue]
    contextual_evidence: list[ContextualEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def single_post(self) -> Self:
        check_evidence(self.clues, self.contextual_evidence, {self.post_id: None})
        return self

    def validate_against(self, post: Post) -> None:
        if self.post_id != post.id:
            raise ValueError("extraction does not match the requested post")
        check_evidence(self.clues, self.contextual_evidence, {post.id: post})


Batch = Annotated[list[Post], Field(min_length=2, max_length=10)]


class PrivateDevelopmentInput(Contract):
    """Post manifest for approved fictional inputs. Image bytes stay outside JSON."""

    posts: Batch
    fictional_authorized: bool = Field(json_schema_extra={"const": True})

    @model_validator(mode="after")
    def authorized_batch(self) -> Self:
        if not self.fictional_authorized:
            raise ValueError("fictional and authorized examples must be confirmed")
        check_posts(self.posts)
        return self


class Selection(Contract):
    excluded_post_ids: list[Identifier] = Field(default_factory=list)
    dismissed_clue_ids: list[Identifier] = Field(default_factory=list)
    removed_occurrence_ids: list[Identifier] = Field(default_factory=list)
    ordered_post_ids: list[Identifier] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_selection(self) -> Self:
        unique(self.excluded_post_ids, "excluded post ID")
        unique(self.dismissed_clue_ids, "dismissed clue ID")
        unique(self.removed_occurrence_ids, "removed occurrence ID")
        unique(self.ordered_post_ids, "ordered post ID")
        return self

    def check_selection(self, posts: list[Post], clues: list[ExtractedClue]) -> None:
        ids = {p.id for p in posts}
        references(self.excluded_post_ids, ids, "excluded post ID")
        references(self.dismissed_clue_ids, (c.id for c in clues), "dismissed clue ID")
        references(
            self.removed_occurrence_ids,
            (o.id for c in clues for o in c.occurrences),
            "removed occurrence ID",
        )
        if self.ordered_post_ids and set(self.ordered_post_ids) != ids:
            raise ValueError("order must contain every post exactly once")


class PrivateRecomputeInput(Selection):
    posts: Batch
    clues: list[ExtractedClue]
    contextual_evidence: list[ContextualEvidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def valid_evidence(self) -> Self:
        check_posts(self.posts)
        sources = {post.id: post for post in self.posts}
        check_evidence(self.clues, self.contextual_evidence, sources)
        self.check_selection(self.posts, self.clues)
        return self


class PublicDemoInput(Selection):
    fixture_id: Identifier

    def validate_against(self, fixtures: Mapping[str, Analysis]) -> None:
        fixture = fixtures.get(self.fixture_id)
        if fixture is None or fixture.provenance != "saved":
            raise ValueError("unknown saved fixture")
        self.check_selection(fixture.posts, fixture.clues)
