"""Server-produced results. These models are never request or extractor inputs."""

from typing import Literal, Self

from pydantic import Field, model_validator

from .evidence import (
    BoundingBox,
    Clue,
    ContextualEvidence,
    Contract,
    Identifier,
    Post,
    References,
    Text,
    TextSpan,
    check_evidence,
    check_posts,
    references,
    unique,
)


class Inference(Contract):
    id: Identifier
    category: Literal[
        "home_routine_exposure",
        "possible_household_absence",
        "campus_schedule_exposure",
        "impersonation_risk",
        "targeted_phishing_risk",
    ]
    statement: Text
    severity: int = Field(ge=1, le=5)
    evidence_level: Literal["direct", "corroborated", "tentative"]
    support_sets: list[References] = Field(min_length=1)

    @model_validator(mode="after")
    def distinct_support(self) -> Self:
        alternatives = set()
        for support in self.support_sets:
            unique(support, "clue ID in support set")
            key = frozenset(support)
            if key in alternatives:
                raise ValueError("duplicate support set")
            alternatives.add(key)
        return self


class Analysis(Contract):
    version: Identifier
    run_status: Literal["complete", "incomplete", "simulated"]
    provenance: Literal["fresh", "saved"]
    posts: list[Post] = Field(max_length=10)
    clues: list[Clue]
    contextual_evidence: list[ContextualEvidence]
    inferences: list[Inference]
    questions: list[Text]
    exposure_level: Literal["high", "medium", "low", "no_rules_triggered"] | None

    @model_validator(mode="after")
    def validate_analysis(self) -> Self:
        if self.run_status != "simulated" and len(self.posts) < 2:
            raise ValueError("only simulations may use fewer than two posts")
        if self.run_status == "incomplete":
            if self.exposure_level is not None:
                raise ValueError("an incomplete run has no exposure verdict")
        elif self.exposure_level is None or (
            (self.exposure_level == "no_rules_triggered") != (not self.inferences)
        ):
            raise ValueError("exposure verdict inconsistent with findings")

        check_posts(self.posts)
        ids = check_evidence(
            self.clues, self.contextual_evidence, {p.id: p for p in self.posts}
        )
        unique([*ids, *(finding.id for finding in self.inferences)], "analysis ID")
        active = {clue.id for clue in self.clues if not clue.dismissed}
        for finding in self.inferences:
            for support in finding.support_sets:
                if not active.issuperset(support):
                    raise ValueError("support refers to an unknown or dismissed clue")
        return self


ACTION_COSTS = {"blur": 1, "crop": 2, "caption_edit": 3, "remove_post": 10}


class Action(Contract):
    id: Identifier
    kind: Literal["blur", "crop", "caption_edit", "remove_post"]
    post_id: Identifier
    occurrence_ids: References
    cost: int
    box: BoundingBox | None = None
    span: TextSpan | None = None

    @model_validator(mode="after")
    def valid_parameters(self) -> Self:
        unique(self.occurrence_ids, "action occurrence ID")
        if self.cost != ACTION_COSTS[self.kind]:
            raise ValueError("incorrect action cost")
        if (self.box is not None) != (self.kind in {"blur", "crop"}) or (
            (self.span is not None) != (self.kind == "caption_edit")
        ):
            raise ValueError("edit parameters do not match action kind")
        return self


class Fix(Contract):
    edit_version: Identifier
    actions: list[Action]
    occurrences_affected: list[Identifier]
    inferences_removed: list[Identifier]
    total_cost: int = Field(ge=0)
    approximate: bool
    verified: bool

    @model_validator(mode="after")
    def valid_summary(self) -> Self:
        unique((action.id for action in self.actions), "action ID")
        unique(self.occurrences_affected, "affected occurrence ID")
        unique(self.inferences_removed, "removed inference ID")
        affected = {oid for action in self.actions for oid in action.occurrence_ids}
        if affected != set(self.occurrences_affected):
            raise ValueError("affected occurrences do not match actions")
        if self.total_cost != sum(action.cost for action in self.actions):
            raise ValueError("total cost does not match actions")
        if self.inferences_removed and not self.actions:
            raise ValueError("a fix cannot remove findings without actions")
        if self.verified and not self.inferences_removed:
            raise ValueError("verification requires an edit and a removed finding")
        return self

    def validate_against(self, baseline: Analysis) -> None:
        posts = {p.id: p for p in baseline.posts}
        occurrences = {o.id: o for clue in baseline.clues for o in clue.occurrences}
        references(
            self.inferences_removed, (i.id for i in baseline.inferences), "inference ID"
        )
        for action in self.actions:
            if action.post_id not in posts:
                raise ValueError("unknown action post")
            if action.span is not None:
                action.span.slice(posts[action.post_id].caption)
            for oid in action.occurrence_ids:
                occurrence = occurrences.get(oid)
                if occurrence is None or occurrence.post_id != action.post_id:
                    raise ValueError("action occurrence missing from target post")
                if action.box is not None and occurrence.source != "image":
                    raise ValueError("image edit requires image evidence")
                if action.span is not None and occurrence.source != "caption":
                    raise ValueError("caption edit requires caption evidence")


class SavedRun(Contract):
    input_version: Identifier
    edit_version: Identifier
    output_version: Identifier


class VerificationResult(Contract):
    status: Literal["simulated", "incomplete", "failed", "verified", "saved"]
    before: Analysis
    after: Analysis
    fix: Fix
    detail_obscured: bool
    saved_run: SavedRun | None = None

    @model_validator(mode="after")
    def consistent_run(self) -> Self:
        self.fix.validate_against(self.before)
        success = self.status in {"verified", "saved"}
        if self.fix.verified != success:
            raise ValueError("fix verification contradicts run status")
        if (self.saved_run is not None) != (self.status == "saved"):
            raise ValueError("only a saved verification needs a recorded binding")

        statuses = (self.before.run_status, self.after.run_status)
        if "incomplete" in statuses:
            if (
                self.status != "incomplete"
                or self.fix.inferences_removed
                or self.detail_obscured
            ):
                raise ValueError("incomplete runs cannot confirm removal")
        elif self.after.run_status == "simulated":
            if self.status != "simulated" or self.detail_obscured:
                raise ValueError("a simulation cannot confirm an actual edit")
        elif (
            self.status not in {"verified", "saved", "failed"}
            or "simulated" in statuses
        ):
            raise ValueError("verification requires two complete runs")
        elif self.saved_run is not None:
            if self.before.provenance != "saved" or self.after.provenance != "saved":
                raise ValueError("saved verification requires saved analyses")
            if self.saved_run != SavedRun(
                input_version=self.before.version,
                edit_version=self.fix.edit_version,
                output_version=self.after.version,
            ):
                raise ValueError(
                    "saved run does not match the exact input, edit and output"
                )
        elif self.before.provenance != "fresh" or self.after.provenance != "fresh":
            raise ValueError("fresh verification requires fresh analyses")

        if success:
            if not self.detail_obscured or self.before.version == self.after.version:
                raise ValueError(
                    "verification requires an obscured detail and a new output"
                )
            if {p.id: p.order for p in self.before.posts} != {
                p.id: p.order for p in self.after.posts
            }:
                raise ValueError("verification requires the complete ordered post set")
        if set(self.fix.inferences_removed).intersection(
            i.id for i in self.after.inferences
        ):
            raise ValueError("a removed inference is still present")
        return self
