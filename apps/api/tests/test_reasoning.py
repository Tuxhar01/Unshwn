"""Fictional source-backed cases for rules, selections and ordered prefixes."""

from datetime import date

import pytest

from app.contracts import (
    ContextualEvidence,
    ExtractedClue,
    Occurrence,
    Post,
    PrivateRecomputeInput,
    PublicDemoInput,
    Selection,
    TextSpan,
)
from app.extraction.__main__ import load_fixture
from app.extraction.service import ExtractionReport, PostRun
from app.inference.rules import exposure
from app.inference.service import Scenario
from app.intervention.solver import solve

TODAY = date(2026, 12, 21)


class Case:
    def __init__(self):
        self.posts = [
            Post(id=f"p{i}", order=i, image_ref=f"case-{i}.png", caption="")
            for i in range(1, 6)
        ]
        self.clues = []
        self.facts = []

    def clue(
        self,
        kind,
        text,
        post,
        *,
        name=None,
        subject="self",
        place="unknown",
        when="unknown",
    ):
        source = self.posts[post - 1]
        start = len(source.caption)
        source.caption += text + ". "
        cid = name or kind
        item = ExtractedClue(
            id=cid,
            type=kind,
            subject=subject,
            normalized_value=text,
            place_context=place,
            time_context=when,
            occurrences=[
                Occurrence(
                    id="o-" + cid,
                    post_id=source.id,
                    source="caption",
                    evidence_text=text,
                    span=TextSpan(start=start, end=start + len(text)),
                    legibility="explicit",
                )
            ],
        )
        self.clues.append(item)
        return item

    def fact(
        self, kind, *refs, name=None, place="unknown", when="unknown", subject="self"
    ):
        fact = ContextualEvidence(
            id=name or kind,
            predicate=kind,
            subject=subject,
            time_context=when,
            place_context=place,
            occurrence_ids=["o-" + s for s in refs],
        )
        self.facts.append(fact)
        return fact

    def scenario(self, today=TODAY):
        return Scenario(
            PrivateRecomputeInput(
                posts=self.posts, clues=self.clues, contextual_evidence=self.facts
            ),
            as_of=today,
        )


def case_for(category):
    case = Case()
    if category.startswith(("home", "possible")):
        case.clue("home_area", "Northbank", 1, place="Northbank")
    elif category.startswith(("campus", "targeted")):
        case.clue("institution", "Aster Institute", 1, place="Aster")
    else:
        case.clue("birth_date", "2000-03-19", 1)
    if category.startswith("home"):
        case.clue("routine_time", "08:00", 2, place="Northbank", when="weekdays")
        case.fact("repetition", "routine_time", when="weekdays")
        case.fact("home_return", "routine_time", place="Northbank", when="weekdays")
    elif category.startswith("possible"):
        case.clue("travel_date", "2026-12-23", 2, place="Destination")
        case.fact(
            "household_absence", "travel_date", place="Northbank", when="2026-12-23"
        )
    elif category.startswith("campus"):
        case.clue("routine_time", "10:00", 2, place="Aster", when="Mondays")
    else:
        case.clue("contact", "user@example.invalid", 2)
    return case


@pytest.mark.parametrize(
    ("category", "severity"),
    [
        ("home_routine_exposure", 5),
        ("possible_household_absence", 5),
        ("campus_schedule_exposure", 4),
        ("impersonation_risk", 4),
        ("targeted_phishing_risk", 3),
    ],
)
def test_rule_matrix_requires_a_common_subject(category, severity):
    case = case_for(category)
    result = case.scenario().recompute()
    (finding,) = result.inferences
    assert (finding.category, finding.severity) == (category, severity)
    assert result.exposure_level == ("medium" if severity == 3 else "high")
    assert finding.evidence_level == "corroborated"
    assert result.paths[0].scope == "cross_post" and not result.questions
    case.clues[-1].subject = "Bea"
    assert not case.scenario().recompute().inferences
    case.clues[-1].subject = "unknown"
    result = case.scenario().recompute()
    assert not result.inferences and result.questions


def test_peak_severity_and_empty_complete_result():
    assert [exposure(s) for s in ([], [1], [2], [1, 3], [4, 3], [5, 2])] == [
        "no_rules_triggered",
        "low",
        "low",
        "medium",
        "high",
        "high",
    ]
    result = Case().scenario().recompute()
    assert (
        result.run_status == "complete"
        and result.exposure_level == "no_rules_triggered"
    )


def test_travel_must_be_current_and_household_absence_explicit():
    case = case_for("possible")
    assert case.scenario(date(2026, 12, 23)).recompute().inferences
    assert not case.scenario(date(2026, 12, 24)).recompute().inferences
    fact = case.facts.pop()
    missing = case.scenario().recompute()
    assert not missing.inferences and missing.questions
    case.facts.append(fact)
    for field, value in [
        ("subject", "Bea"),
        ("place_context", "Southbank"),
        ("time_context", "2026-12-25"),
    ]:
        case.facts[0] = fact.model_copy(update={field: value})
        assert not case.scenario().recompute().inferences
    case.facts = [fact]
    case.clues[1].time_context = "past"
    assert not case.scenario().recompute().inferences


def test_trip_needs_grounded_timing_and_distinct_context_can_be_removed():
    case = Case()
    case.clue("home_area", "Northbank", 1, place="Northbank")
    case.clue("travel_date", "winter break", 2)
    case.fact("household_absence", "travel_date", place="Northbank")
    assert case.scenario().recompute().questions
    case.clue("family", "Our upcoming trip", 4)
    case.fact("future_or_ongoing_trip", "travel_date", "family", when="future")
    scenario = case.scenario()
    assert scenario.recompute().tipping_points[0].trigger_post_id == "p4"
    assert not scenario.recompute(
        Selection(removed_occurrence_ids=["o-family"])
    ).inferences


def test_home_requires_repetition_and_matching_departure_or_return():
    case = case_for("home")
    repeat, association = case.facts
    for facts in ([repeat], [association], []):
        case.facts = facts
        result = case.scenario().recompute()
        assert not result.inferences and result.questions
    case.facts = [repeat, association]
    association.predicate = "home_departure"
    association.time_context = "weekends"
    assert not case.scenario().recompute().inferences
    association.time_context = "weekdays"
    assert case.scenario().recompute().inferences
    case.clues[1].place_context = "Southbank"
    assert not case.scenario().recompute().inferences


def test_spatial_association_uses_exact_context_references_not_future_posts():
    case = case_for("campus")
    routine = case.clues[1]
    routine.place_context = "Another campus"
    assert not case.scenario().recompute().inferences
    routine.place_context = "unknown"
    uncertain = case.scenario().recompute()
    assert uncertain.questions and not uncertain.inferences
    link = case.clue("landmark", "Aster gate", 4, place="Aster")
    case.fact(
        "place_association", "routine_time", "landmark", place="Aster", when="Mondays"
    )
    # The same clue survives even when the fact's particular occurrence is lost.
    case.posts[4].caption = case.posts[3].caption
    link.occurrences.append(
        link.occurrences[0].model_copy(update={"id": "other", "post_id": "p5"})
    )
    scenario = case.scenario()
    result = scenario.recompute()
    assert result.tipping_points[0].trigger_post_id == "p4"
    assert result.paths[0].context_ids == ["place_association"]
    assert "landmark" in result.inferences[0].support_sets[0]
    changed = scenario.recompute(Selection(removed_occurrence_ids=["o-landmark"]))
    assert not changed.inferences and not changed.contextual_evidence
    assert any(c.id == "landmark" for c in changed.clues)
    assert not scenario.recompute(Selection(dismissed_clue_ids=["landmark"])).inferences
    assert scenario.recompute() == result


def test_prefix_does_not_borrow_a_future_alias_and_respects_reordering():
    case = case_for("impersonation")
    case.clues[0].subject = "Ada"
    case.posts[3].caption = "I'm Ada."
    scenario = case.scenario()
    result = scenario.recompute()
    (tip,) = result.tipping_points
    assert tip.trigger_post_id == "p4" and tip.earlier_post_ids == ["p1", "p2"]
    assert not scenario.recompute(Selection(excluded_post_ids=["p4"])).inferences
    order = ["p4", "p2", "p5", "p1", "p3"]
    changed = scenario.recompute(Selection(ordered_post_ids=order))
    assert changed.tipping_points[0].trigger_post_id == "p1"
    assert changed.tipping_points[0].earlier_post_ids == ["p4", "p2"]
    assert changed.inferences == result.inferences
    case.posts[2].caption = "I'm Bea."
    assert not case.scenario().recompute().inferences


def test_alternative_support_sets_single_post_reposts_and_tentative_contact():
    case = case_for("impersonation")
    case.clue("identifier", "ID12345", 1)
    case.posts[1].image_ref = case.posts[0].image_ref
    scenario = case.scenario()
    result = scenario.recompute()
    (finding,) = result.inferences
    assert finding.evidence_level == "direct"
    assert {p.scope for p in result.paths} == {"single_post", "repost"}
    assert finding.support_sets == [
        ["birth_date", "contact"],
        ["birth_date", "identifier"],
    ]
    assert result.tipping_points[0].trigger_post_id == "p1"
    assert result.tipping_points[0].earlier_post_ids == []
    dismissed = scenario.recompute(Selection(dismissed_clue_ids=["identifier"]))
    assert dismissed.inferences[0].id == finding.id
    assert dismissed.inferences[0].support_sets == [["birth_date", "contact"]]
    assert scenario.recompute(Selection()) == result
    case.clues[1].occurrences[0].legibility = "partial"
    case.clues.pop()
    assert not case.scenario().recompute().inferences


def test_incomplete_report_cannot_be_a_clean_analysis_or_a_verification():
    batch, _ = load_fixture(confirmed=True)
    report = ExtractionReport(
        provider="mock",
        status="incomplete",
        duration_ms=1,
        evidence=None,
        posts=[PostRun(post_id=p.id, error="provider_timeout") for p in batch.posts],
    )
    scenario = Scenario.from_extraction(batch, report, as_of=TODAY)
    result = scenario.recompute(Selection(excluded_post_ids=["p1"]))
    assert result.run_status == "incomplete" and result.exposure_level is None
    plan = solve(scenario)
    assert plan.after.run_status == "incomplete" and plan.after.exposure_level is None
    assert not plan.verified and not plan.actions and not plan.inferences_removed


def test_first_persona_acceptance():
    scenario = Scenario.demo(PublicDemoInput(fixture_id="mira"), as_of=TODAY)
    original = scenario.data.model_dump_json()
    before = scenario.recompute()
    (finding,) = before.inferences
    assert (finding.category, finding.severity, before.exposure_level) == (
        "impersonation_risk",
        4,
        "high",
    )
    assert finding.support_sets == [["mira-birth", "mira-contact"]]
    assert {tuple(p.occurrence_ids) for p in before.paths} == {
        ("contact-card", "mira-date"),
        ("contact-poster", "mira-date"),
    }
    (tip,) = before.tipping_points
    assert tip.trigger_post_id == "p3" and tip.earlier_post_ids == ["p1", "p2"]
    for post in ("p1", "p2"):
        changed = scenario.recompute(Selection(excluded_post_ids=[post]))
        assert changed.inferences == [finding] and len(changed.paths) == 1
        assert changed.run_status == "simulated"
    for selection in (
        Selection(excluded_post_ids=["p3"]),
        Selection(dismissed_clue_ids=["mira-birth"]),
        Selection(removed_occurrence_ids=["contact-card", "contact-poster"]),
    ):
        changed = scenario.recompute(selection)
        assert not changed.inferences and changed.inferences_removed == [finding.id]
        assert changed.exposure_level == "no_rules_triggered"
    assert scenario.recompute(
        Selection(removed_occurrence_ids=["contact-card"])
    ).inferences
    assert not scenario.recompute(
        Selection(excluded_post_ids=[p.id for p in before.posts])
    ).posts
    plan = solve(scenario)
    assert [
        (a.kind, a.post_id) for a in sorted(plan.actions, key=lambda a: a.post_id)
    ] == [("blur", "p1"), ("blur", "p2")]
    assert plan.total_cost == 2 and not plan.approximate and not plan.verified
    assert (
        plan.after.run_status == "simulated"
        and plan.after.exposure_level == "no_rules_triggered"
    )
    assert plan.inferences_removed == [finding.id] and not plan.unresolved_inference_ids
    assert all(plan.explanations[a.id] for a in plan.actions)
    assert solve(scenario, allowed=frozenset({"caption_edit"})).total_cost == 3
    assert (
        scenario.data.model_dump_json() == original and scenario.recompute() == before
    )


def test_mixed_labels_unify_without_borrowing_future_support():
    case = case_for("impersonation")
    case.clues[0].subject = case.clues[1].subject = "Ada"
    case.clue("identifier", "ID456", 3)
    case.posts[3].caption = "My name is Ada."
    scenario = case.scenario()
    before = scenario.recompute()
    (finding,) = before.inferences
    assert len(finding.support_sets) == 2
    (tip,) = before.tipping_points
    assert tip.trigger_post_id == "p2" and len(tip.supports) == 1
    (without_intro,) = scenario.recompute(
        Selection(excluded_post_ids=["p4"])
    ).inferences
    assert without_intro.support_sets == [["birth_date", "contact"]]
    assert without_intro.id == finding.id


def test_extraction_aliases_are_rechecked_using_each_original_subject():
    from app.contracts import ExtractionResult, PrivateDevelopmentInput

    case = case_for("impersonation")
    case.posts[3].caption = "I am Ada."
    batch = PrivateDevelopmentInput(posts=case.posts, fictional_authorized=True)
    merged = PrivateRecomputeInput(posts=case.posts, clues=case.clues)
    # The consolidated copy says self. The single-post observation still says Ada.
    case.clues[0].subject = "Ada"
    runs = []
    for post in case.posts:
        local = [c for c in case.clues if c.occurrences[0].post_id == post.id]
        result = ExtractionResult(post_id=post.id, clues=local)
        runs.append(PostRun(post_id=post.id, status="complete", result=result))
    report = ExtractionReport(
        provider="mock", status="complete", duration_ms=1, posts=runs, evidence=merged
    )
    scenario = Scenario.from_extraction(batch, report, as_of=TODAY)
    assert scenario.recompute().tipping_points[0].trigger_post_id == "p4"
    assert not scenario.recompute(Selection(excluded_post_ids=["p4"])).inferences


def test_an_edited_name_cannot_keep_an_alias_alive_via_the_original_caption():
    case = case_for("impersonation")
    case.clues[0].subject = "Ada"
    case.posts[3].caption = "I'm "
    case.clue("identifier", "Ada", 4)
    scenario = case.scenario()
    before = scenario.recompute()
    assert all("o-identifier" in p.occurrence_ids for p in before.paths)
    assert before.tipping_points[0].trigger_post_id == "p4"
    after = scenario.recompute(Selection(removed_occurrence_ids=["o-identifier"]))
    assert not after.inferences and before.posts == after.posts
    assert solve(scenario, allowed=frozenset({"blur"})).unresolved_inference_ids


def test_inclusive_ongoing_trip_and_conflicting_date_evidence():
    case = Case()
    case.clue("home_area", "Northbank", 1, place="Northbank")
    trip = case.clue("travel_date", "2026-12-20/2026-12-25", 2)
    case.fact("household_absence", "travel_date", place="Northbank", when="2026-12-21")
    assert case.scenario().recompute().inferences
    assert not case.scenario(date(2026, 12, 26)).recompute().inferences
    trip.time_context = "2026-12-29"
    assert not case.scenario().recompute().inferences


def test_one_edited_occurrence_can_break_two_serious_findings():
    case = case_for("home")
    case.clue("institution", "Northbank Institute", 3, place="Northbank")
    case.clue("contact", "example@example.invalid", 4)
    scenario = case.scenario()
    assert sorted(i.severity for i in scenario.recompute().inferences) == [3, 4, 5]
    plan = solve(scenario)
    assert plan.total_cost == 3 and plan.occurrences_affected == ["o-routine_time"]
    assert not plan.after.contextual_evidence and plan.after.exposure_level == "medium"
    assert len(plan.inferences_removed) == 2 and not plan.unresolved_inference_ids
