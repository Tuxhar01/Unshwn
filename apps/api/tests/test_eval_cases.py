"""Evaluate fictional evidence offline against independently labelled TRD cases."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from app.contracts import PrivateRecomputeInput, Selection
from app.inference.service import Scenario

FIXTURES_DIR = Path(__file__).resolve().parents[3] / "fixtures"
CASES_PATH = FIXTURES_DIR / "eval-cases.json"
LABELS_PATH = FIXTURES_DIR / "eval-labels.json"
DEFAULT_DATE = date(2026, 12, 21)
EVIDENCE_FIELDS = {"posts", "clues", "contextual_evidence"}


def _load_cases() -> dict[str, Any]:
    return json.loads(CASES_PATH.read_text(encoding="utf-8"))


def _load_labels() -> dict[str, Any]:
    return json.loads(LABELS_PATH.read_text(encoding="utf-8"))


def _build_scenario(case: dict[str, Any]) -> Scenario:
    # Pass the original nested evidence through strict validation, without metadata.
    payload = PrivateRecomputeInput.model_validate(
        {k: case[k] for k in EVIDENCE_FIELDS}
    )
    as_of = (
        date.fromisoformat(case["analysis_date"])
        if "analysis_date" in case
        else DEFAULT_DATE
    )
    return Scenario(payload, as_of=as_of)


def _case_ids() -> list[str]:
    return [c["id"] for c in _load_cases()["cases"]]


def test_dataset_coverage_and_label_separation() -> None:
    cases, labels = _load_cases(), _load_labels()
    assert cases["version"] == labels["version"]
    assert len(cases["cases"]) == len(set(_case_ids())) == 15
    assert len({c["persona"] for c in cases["cases"]}) == 15
    assert sorted(_case_ids()) == sorted(lb["case_id"] for lb in labels["labels"])
    for case in cases["cases"]:
        assert case.keys() <= EVIDENCE_FIELDS | {"id", "persona", "analysis_date"}

    expected = [lb["expected_inferences"] for lb in labels["labels"]]
    assert expected.count([]) == 5
    assert Counter(i["category"] for group in expected for i in group) == {
        "home_routine_exposure": 2,
        "possible_household_absence": 2,
        "campus_schedule_exposure": 2,
        "impersonation_risk": 2,
        "targeted_phishing_risk": 2,
    }


@pytest.mark.parametrize("case_id", _case_ids())
def test_case_validates_against_contracts(case_id: str) -> None:
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    _build_scenario(cases[case_id])


@pytest.mark.parametrize("case_id", _case_ids())
def test_case_matches_independent_label(case_id: str) -> None:
    case = next(c for c in _load_cases()["cases"] if c["id"] == case_id)
    scenario = _build_scenario(case)
    result = scenario.recompute()
    label = next(lb for lb in _load_labels()["labels"] if lb["case_id"] == case_id)

    assert case.get("analysis_date") == label.get("analysis_date")
    assert result.run_status == "complete"
    assert result.exposure_level == label["expected_exposure_level"]
    assert len(result.inferences) == len(label["expected_inferences"])

    # Questions have no structured IDs in the result. Check which evidence
    # prompts them by removing just the unresolved clue, without matching prose.
    unresolved = label["expected_questions"]
    assert len(result.questions) == len(unresolved)
    if unresolved:
        resolved = scenario.recompute(Selection(dismissed_clue_ids=unresolved))
        assert not resolved.questions
        assert resolved.inferences == result.inferences

    subjects = {c.id: c.subject for c in scenario.data.clues}
    predicates = {f.id: f.predicate for f in scenario.data.contextual_evidence}
    for expected in label["expected_inferences"]:
        (finding,) = [
            i for i in result.inferences if i.category == expected["category"]
        ]
        assert finding.severity == expected["severity"]
        assert finding.evidence_level == expected["evidence_level"]
        supports = expected.get("supporting_clue_ids_alternatives")
        if supports is None:
            supports = [expected["supporting_clue_ids"]]
        assert {frozenset(s) for s in finding.support_sets} == {
            frozenset(s) for s in supports
        }
        paths = [p for p in result.paths if p.inference_id == finding.id]
        assert paths
        for path in paths:
            assert {subjects[c] for c in path.clue_ids} == {expected["subject"]}
            assert {predicates[f] for f in path.context_ids} == set(
                expected["required_context_predicates"]
            )


# ---------------------------------------------------------------------------
# Duplicate-evidence resilience tests
# ---------------------------------------------------------------------------


def test_hr2_finding_survives_removal_of_either_home_occurrence() -> None:
    """eval-hr-2 has two home-area occurrences. Removing one must not drop the finding."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-hr-2"])
    for removed_occ in ("hr2-o-home1", "hr2-o-home2"):
        result = scenario.recompute(Selection(removed_occurrence_ids=[removed_occ]))
        assert result.inferences, (
            f"eval-hr-2: inference dropped after removing {removed_occ}"
        )
        assert result.inferences[0].category == "home_routine_exposure"


def test_ha2_only_the_third_home_mention_establishes_absence() -> None:
    """Duplicate mentions cannot undo the explicit confirmation or substitute for it."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-ha-2"])
    for removed in (
        [],
        ["ha2-o-home1"],
        ["ha2-o-home2"],
        ["ha2-o-home1", "ha2-o-home2"],
    ):
        result = scenario.recompute(Selection(removed_occurrence_ids=removed))
        (finding,) = result.inferences
        assert finding.category == "possible_household_absence"
        assert not result.questions
        assert all("ha2-o-home3" in p.occurrence_ids for p in result.paths)

    missing = scenario.recompute(Selection(removed_occurrence_ids=["ha2-o-home3"]))
    assert not missing.inferences
    assert missing.questions


def test_hr2_morning_alarm_alone_needs_clarification() -> None:
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-hr-2"])
    morning = scenario.recompute(Selection(dismissed_clue_ids=["hr2-routine-eve"]))
    assert not morning.inferences
    assert morning.questions


def test_cs2_landmark_is_required_to_locate_the_lab() -> None:
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-cs-2"])
    missing = scenario.recompute(Selection(removed_occurrence_ids=["cs2-o-landmark"]))
    assert not missing.inferences
    assert missing.questions


def test_tp2_finding_survives_removal_of_either_institution_occurrence() -> None:
    """eval-tp-2 has two institution occurrences. Removing one must not drop the finding."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-tp-2"])
    for removed_occ in ("tp2-o-inst1", "tp2-o-inst2"):
        result = scenario.recompute(Selection(removed_occurrence_ids=[removed_occ]))
        assert result.inferences, (
            f"eval-tp-2: inference dropped after removing {removed_occ}"
        )
        assert result.inferences[0].category == "targeted_phishing_risk"


def test_ir2_alternative_support_sets() -> None:
    """Both partners independently support the finding with the same birth date."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-ir-2"])
    for removed, remaining in (
        ("ir2-identifier", "ir2-contact"),
        ("ir2-contact", "ir2-identifier"),
    ):
        result = scenario.recompute(Selection(dismissed_clue_ids=[removed]))
        (finding,) = result.inferences
        assert finding.category == "impersonation_risk"
        (support,) = finding.support_sets
        assert set(support) == {"ir2-birth", remaining}

    for removed_ids in (["ir2-birth"], ["ir2-identifier", "ir2-contact"]):
        result = scenario.recompute(Selection(dismissed_clue_ids=removed_ids))
        assert not result.inferences


def test_ir2_birth_duplicate_occurrence_both_valid() -> None:
    """eval-ir-2 birth date has two occurrences in two posts. Both must be accepted
    as valid direct evidence; removing one must not break the finding."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-ir-2"])
    for removed in ("ir2-o-birth1", "ir2-o-birth2"):
        result = scenario.recompute(Selection(removed_occurrence_ids=[removed]))
        assert result.inferences, (
            f"eval-ir-2: inference dropped after removing birth occurrence {removed}"
        )


# ---------------------------------------------------------------------------
# Negative-control edge-case tests
# ---------------------------------------------------------------------------


def test_neg_past_travel_is_expired_even_without_relative_time_labels() -> None:
    """The dated trip itself is past on the fixed analysis date."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    case = cases["eval-neg-past-travel"]
    for item in case["clues"] + case["contextual_evidence"]:
        if item["time_context"] == "past":
            item["time_context"] = "2026-11-10"
    result = _build_scenario(case).recompute()
    assert not result.inferences
    assert not result.questions


def test_neg_unrelated_blocks_both_finding_and_clarification() -> None:
    """Gale's home and the author's own departure have incompatible subjects."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    scenario = _build_scenario(cases["eval-neg-unrelated"])
    result = scenario.recompute()
    assert not result.inferences
    assert not result.questions


def test_neg_insufficient_no_questions_no_inferences() -> None:
    """eval-neg-insufficient: a lone birth date with no partner clue
    must produce no inference and no questions."""
    cases = {c["id"]: c for c in _load_cases()["cases"]}
    result = _build_scenario(cases["eval-neg-insufficient"]).recompute()
    assert not result.inferences
    assert not result.questions
