"""Stateless evidence selection and prefix evaluation at one fixed analysis date."""

from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING

from app.contracts import (
    Analysis,
    Clue,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
    PublicDemoInput,
    RecomputeResult,
    Selection,
    TippingPoint,
)
from app.validation.normalization import birth_date, introductions, routine_time
from app.validation.places import travel_date

from .rules import direct, evaluate, exposure, key

if TYPE_CHECKING:
    from app.extraction.service import ExtractionReport


def version(value: str) -> str:
    return sha256(value.encode()).hexdigest()[:24]


def _support_keys(result: RecomputeResult) -> dict:
    # An introduction can unify two subject labels. Compare the actual evidence
    # independently of the resulting display ID, never just the rule category.
    categories = {f.id: f.category for f in result.inferences}
    return {
        (
            categories[p.inference_id],
            tuple(p.occurrence_ids),
            tuple(p.context_ids),
            tuple(p.post_ids),
        ): p
        for p in result.paths
    }


DEMO_FIXTURES: dict[str, str] = {
    "mira": "first-proof.json",
    "tara": "tara.json",
    "arjun": "arjun.json",
}


class Scenario:
    def __init__(self, data: PrivateRecomputeInput, *, as_of: date):
        self.data = PrivateRecomputeInput.model_validate(data)
        captions = {post.id: post.caption for post in self.data.posts}
        for clue in self.data.clues:
            for occurrence in clue.occurrences:
                if (
                    occurrence.legibility not in {"legible", "explicit"}
                    or occurrence.source == "metadata"
                ):
                    continue
                quote = occurrence.evidence_text
                value = quote
                if clue.type == "birth_date":
                    value = birth_date(quote, "$.evidence_text")[0]
                elif clue.type == "routine_time":
                    value = routine_time(
                        captions[occurrence.post_id] if occurrence.span else quote,
                        "$.evidence_text",
                        occurrence.span,
                    )[0]
                elif clue.type == "travel_date" and key(quote) != key(
                    clue.normalized_value
                ):
                    value = travel_date(
                        captions[occurrence.post_id] if occurrence.span else quote,
                        "$.evidence_text",
                        occurrence.span,
                    )[0]
                if key(value) != key(clue.normalized_value):
                    raise ValueError("unsubstantiated evidence value")
        self.as_of = as_of
        self.selection = Selection(
            **{k: getattr(self.data, k) for k in Selection.model_fields}
        )
        self.saved = False
        self.complete = True
        self.original_subjects: dict[str, str] = {}

    @classmethod
    def demo(cls, request: PublicDemoInput, *, as_of: date) -> "Scenario":
        fixtures_dir = Path(__file__).resolve().parents[4] / "fixtures"
        filename = DEMO_FIXTURES.get(request.fixture_id)
        if filename is None:
            raise ValueError("unknown saved fixture")
        saved = Analysis.model_validate_json((fixtures_dir / filename).read_bytes())
        request.validate_against({request.fixture_id: saved})
        # Use only saved sources, never the fixture's findings or exposure label.
        scenario = cls(
            PrivateRecomputeInput(
                posts=saved.posts,
                clues=[c.model_dump(exclude={"dismissed"}) for c in saved.clues],
                contextual_evidence=saved.contextual_evidence,
                **request.model_dump(exclude={"fixture_id"}),
            ),
            as_of=as_of,
        )
        scenario.saved = True
        scenario.complete = saved.run_status == "complete"
        return scenario

    @classmethod
    def from_extraction(
        cls, batch: PrivateDevelopmentInput, report: "ExtractionReport", *, as_of: date
    ) -> "Scenario":
        posts = sorted(batch.posts, key=lambda p: p.order)
        if (
            report.status != "complete"
            or report.partial
            or report.evidence is None
            or any(p.status != "complete" or p.result is None for p in report.posts)
            or [p.post_id for p in report.posts] != [p.id for p in posts]
        ):
            scenario = cls(PrivateRecomputeInput(posts=posts, clues=[]), as_of=as_of)
            scenario.complete = False
            return scenario
        if report.evidence.posts != posts:
            raise ValueError("extraction source mismatch")
        scenario = cls(report.evidence, as_of=as_of)
        # Consolidation may have used later self-introductions. Restore the original
        # labels for each named occurrence before evaluating any selected prefix.
        for run in report.posts:
            for clue in run.result.clues:
                if clue.subject.casefold() != "self":
                    for o in clue.occurrences:
                        scenario.original_subjects[o.id] = clue.subject
            for fact in run.result.contextual_evidence:
                if fact.subject.casefold() != "self":
                    scenario.original_subjects[fact.id] = fact.subject
        return scenario

    def _evaluate(
        self, selection: Selection, *, prefix: int | None = None, simulate: bool = False
    ) -> RecomputeResult:
        source = {p.id: p for p in self.data.posts}
        order = selection.ordered_post_ids or sorted(
            source, key=lambda i: source[i].order
        )
        active = [i for i in order if i not in selection.excluded_post_ids][:prefix]
        posts = [source[i] for i in active]
        if selection.ordered_post_ids:
            posts = [p.model_copy(update={"order": n}) for n, p in enumerate(posts, 1)]
        clues = []
        eligible = set()
        for clue in sorted(self.data.clues, key=lambda c: c.id):
            occurrences = [
                o
                for o in clue.occurrences
                if o.post_id in active and o.id not in selection.removed_occurrence_ids
            ]
            if not occurrences:
                continue
            item = Clue(
                **clue.model_dump(exclude={"occurrences"}),
                occurrences=occurrences,
                dismissed=clue.id in selection.dismissed_clue_ids,
            )
            clues.append(item)
            if not item.dismissed:
                eligible.update(o.id for o in item.occurrences if direct(item, o))
        facts = sorted(
            (
                f
                for f in self.data.contextual_evidence
                if eligible.issuperset(f.occurrence_ids)
            ),
            key=lambda f: f.id,
        )
        # When a name is itself a recorded occurrence, its removal must
        # invalidate the alias even though the source caption stays immutable.
        aliases = {}
        for post in posts:
            for name, start, end in introductions(post.caption):
                refs = [
                    o.id
                    for c in self.data.clues
                    for o in c.occurrences
                    if o.post_id == post.id
                    and o.span
                    and o.span.start <= start
                    and end <= o.span.end
                ]
                for oid in refs or [None]:
                    if oid is None or oid in eligible:
                        aliases.setdefault(name, []).append((post.id, oid))
        findings, paths, questions = evaluate(
            posts, clues, facts, self.as_of, self.original_subjects, aliases
        )
        status = (
            "simulated"
            if simulate or prefix is not None or selection != Selection()
            else "complete"
        )
        result = RecomputeResult(
            version="pending",
            provenance="saved" if self.saved else "fresh",
            run_status=status if self.complete else "incomplete",
            posts=posts,
            clues=clues,
            contextual_evidence=facts,
            inferences=findings,
            paths=paths,
            questions=questions,
            exposure_level=exposure([f.severity for f in findings])
            if self.complete
            else None,
            tipping_points=[],
            inferences_removed=[],
            inferences_added=[],
        )
        result.version = version(self.as_of.isoformat() + result.model_dump_json())
        return result

    def recompute(self, selection: Selection | None = None) -> RecomputeResult:
        current = (
            self.selection if selection is None else Selection.model_validate(selection)
        )
        current.check_selection(self.data.posts, self.data.clues)
        if not self.complete:
            return self._evaluate(Selection())
        result = self._evaluate(current)
        ids = {f.id for f in result.inferences}
        if current != Selection():
            before = {f.id for f in self._evaluate(Selection()).inferences}
            result.inferences_removed = sorted(before - ids)
            result.inferences_added = sorted(ids - before)
        pending = set(ids)
        supports = _support_keys(result)
        for n, post in enumerate(result.posts, 1):
            if not pending:
                break
            prefix = (
                result if n == len(result.posts) else self._evaluate(current, prefix=n)
            )
            present = _support_keys(prefix)
            for fid in sorted(pending):
                paths = [
                    p
                    for k, p in supports.items()
                    if k in present and p.inference_id == fid
                ]
                if not paths:
                    continue
                support = {i for path in paths for i in path.post_ids}
                result.tipping_points.append(
                    TippingPoint(
                        inference_id=fid,
                        trigger_post_id=post.id,
                        earlier_post_ids=[
                            p.id for p in result.posts[: n - 1] if p.id in support
                        ],
                        supports=paths,
                    )
                )
                pending.remove(fid)
        return RecomputeResult.model_validate(result)

    def simulate(self, selection: Selection) -> RecomputeResult:
        """Recheck a proposed plan without computing a second tipping timeline."""
        if not self.complete:
            return self._evaluate(Selection())
        selection = Selection.model_validate(selection)
        selection.check_selection(self.data.posts, self.data.clues)
        return self._evaluate(selection, simulate=True)
