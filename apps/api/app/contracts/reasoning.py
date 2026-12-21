"""Additional server outputs for tracing and comparing simulations."""

from typing import Literal, Self

from pydantic import model_validator

from .evidence import Contract, Identifier, References, Text, references, unique
from .results import Analysis, Fix


class SupportPath(Contract):
    inference_id: Identifier
    clue_ids: References
    occurrence_ids: References
    context_ids: list[Identifier]
    post_ids: References
    scope: Literal["single_post", "cross_post", "repost"]


class TippingPoint(Contract):
    inference_id: Identifier
    trigger_post_id: Identifier
    earlier_post_ids: list[Identifier]
    supports: list[SupportPath]


class RecomputeResult(Analysis):
    paths: list[SupportPath]
    tipping_points: list[TippingPoint]
    inferences_removed: list[Identifier]
    inferences_added: list[Identifier]

    @model_validator(mode="after")
    def traceability(self) -> Self:
        findings = {i.id: i for i in self.inferences}
        posts = {p.id for p in self.posts}
        occurrences = {
            o.id: c.id for c in self.clues if not c.dismissed for o in c.occurrences
        }
        facts = {f.id: f for f in self.contextual_evidence}
        for path in self.paths:
            finding = findings.get(path.inference_id)
            if finding is None or path.clue_ids not in finding.support_sets:
                raise ValueError("unknown support set")
            references(path.post_ids, posts, "support post")
            references(path.occurrence_ids, occurrences, "support occurrence")
            references(path.context_ids, facts, "context")
            if {occurrences[o] for o in path.occurrence_ids} != set(path.clue_ids):
                raise ValueError("support path must account for all clues")
            if any(
                not set(facts[f].occurrence_ids).issubset(path.occurrence_ids)
                for f in path.context_ids
            ):
                raise ValueError("missing contextual support")
        unique((t.inference_id for t in self.tipping_points), "tipping point")
        for tip in self.tipping_points:
            if not tip.supports or any(
                p not in self.paths or p.inference_id != tip.inference_id
                for p in tip.supports
            ):
                raise ValueError("unknown tipping support")
            references(
                [*tip.earlier_post_ids, tip.trigger_post_id], posts, "tipping post"
            )
        return self


class FixPlan(Fix):
    after: Analysis
    unresolved_inference_ids: list[Identifier]
    explanations: dict[str, Text]

    @model_validator(mode="after")
    def simulation_only(self) -> Self:
        if self.verified or self.after.run_status not in {"simulated", "incomplete"}:
            raise ValueError("a plan is never verified")
        if set(self.explanations) != {a.id for a in self.actions}:
            raise ValueError("every action needs an explanation")
        if self.unresolved_inference_ids != [
            i.id for i in self.after.inferences if i.severity >= 4
        ]:
            raise ValueError("inconsistent outstanding targets")
        return self
