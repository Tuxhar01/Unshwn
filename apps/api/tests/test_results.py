from copy import deepcopy

import pytest
from pydantic import ValidationError

from app.contracts import Analysis, Fix, VerificationResult


@pytest.fixture
def comparison(proof):
    # Synthetic server results only. No extraction or edits run in this test.
    proof["provenance"] = "fresh"
    contact = proof["clues"][0]
    actions = [
        {
            "id": f"blur-{o['id']}",
            "kind": "blur",
            "post_id": o["post_id"],
            "occurrence_ids": [o["id"]],
            "cost": 1,
            "box": o["box"],
        }
        for o in contact["occurrences"]
    ]
    after = deepcopy(proof)
    after.update(version="after-v1", inferences=[], exposure_level="no_rules_triggered")
    after["clues"].pop(0)
    for post in after["posts"][:2]:
        post["image_ref"] = "edited-" + post["image_ref"]
    return {
        "before": proof,
        "after": after,
        "status": "verified",
        "detail_obscured": True,
        "fix": {
            "edit_version": "two-blurs-v1",
            "actions": actions,
            "occurrences_affected": ["contact-card", "contact-poster"],
            "inferences_removed": ["mira-impersonation"],
            "total_cost": 2,
            "approximate": False,
            "verified": True,
        },
    }


def test_fresh_verification_requires_an_obscured_detail_and_complete_post_set(
    comparison,
):
    result = VerificationResult.model_validate(comparison)
    assert result.fix.verified and result.fix.total_cost == 2
    with pytest.raises(ValidationError, match="obscured detail"):
        VerificationResult.model_validate(comparison | {"detail_obscured": False})
    comparison["after"]["posts"].pop()
    with pytest.raises(ValidationError, match="complete ordered post set"):
        VerificationResult.model_validate(comparison)


def test_failed_verification_cannot_claim_a_surviving_finding_was_removed(comparison):
    comparison["after"] = comparison["before"] | {"version": "after-v1"}
    with pytest.raises(ValidationError, match="still present"):
        VerificationResult.model_validate(comparison)
    comparison.update(status="failed", detail_obscured=False)
    comparison["fix"]["verified"] = False
    with pytest.raises(ValidationError, match="still present"):
        VerificationResult.model_validate(comparison)
    comparison["fix"]["inferences_removed"] = []
    VerificationResult.model_validate(comparison)


def test_saved_verification_binds_all_three_versions(comparison):
    comparison["before"]["provenance"] = comparison["after"]["provenance"] = "saved"
    with pytest.raises(ValidationError, match="fresh"):
        VerificationResult.model_validate(comparison)
    comparison["status"] = "saved"
    with pytest.raises(ValidationError, match="binding"):
        VerificationResult.model_validate(comparison)
    recorded = {
        "input_version": comparison["before"]["version"],
        "edit_version": "two-blurs-v1",
        "output_version": "after-v1",
    }
    VerificationResult.model_validate(comparison | {"saved_run": recorded})
    for key in recorded:
        with pytest.raises(ValidationError, match="exact input"):
            VerificationResult.model_validate(
                comparison | {"saved_run": recorded | {key: "stale"}}
            )


def test_simulations_cannot_verify_a_fix(comparison):
    comparison["after"]["run_status"] = "simulated"
    with pytest.raises(ValidationError, match="simulation"):
        VerificationResult.model_validate(comparison)
    comparison.update(status="simulated", detail_obscured=False)
    with pytest.raises(ValidationError, match="contradicts"):
        VerificationResult.model_validate(comparison)
    comparison["fix"]["verified"] = False
    VerificationResult.model_validate(comparison)


def test_incomplete_run_cannot_report_a_clean_result_or_removal(comparison):
    comparison["after"]["run_status"] = "incomplete"
    with pytest.raises(ValidationError, match="exposure verdict"):
        Analysis.model_validate(comparison["after"])
    comparison["after"]["exposure_level"] = None
    with pytest.raises(ValidationError, match="incomplete"):
        VerificationResult.model_validate(comparison)
    comparison.update(status="incomplete", detail_obscured=False)
    comparison["fix"]["verified"] = False
    with pytest.raises(ValidationError, match="cannot confirm removal"):
        VerificationResult.model_validate(comparison)
    comparison["fix"]["inferences_removed"] = []
    VerificationResult.model_validate(comparison)


def test_action_targets_and_removed_inferences_must_exist_in_baseline(comparison):
    action = comparison["fix"]["actions"][0]
    for post_id in ("missing", "p2"):
        action["post_id"] = post_id
        with pytest.raises(ValidationError, match="post"):
            VerificationResult.model_validate(comparison)
    action["post_id"] = "p1"
    comparison["fix"]["inferences_removed"] = ["missing"]
    with pytest.raises(ValidationError, match="inference ID"):
        VerificationResult.model_validate(comparison)


def test_action_parameters_and_fix_summary_must_agree(comparison):
    fix = comparison["fix"]
    first, second = fix["actions"]
    for change in (
        {"actions": [first | {"cost": 10}, second], "total_cost": 11},
        {"actions": [first | {"box": None}, second]},
        {"actions": [first | {"id": second["id"]}, second]},
        {"total_cost": 1},
        {"occurrences_affected": ["contact-card"]},
    ):
        with pytest.raises(ValidationError):
            Fix.model_validate(fix | change)
