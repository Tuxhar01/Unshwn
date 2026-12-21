import pytest
from pydantic import ValidationError

from app.contracts import (
    Analysis,
    ExtractionResult,
    Post,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
    PublicDemoInput,
)


def test_private_batch_limits_and_authorization(proof):
    posts = [proof["posts"][0] | {"id": f"p{i}", "order": i} for i in range(11)]
    for count in (2, 10):
        batch = PrivateDevelopmentInput(posts=posts[:count], fictional_authorized=True)
        assert len(batch.posts) == count
    for count in (0, 1, 11):
        with pytest.raises(ValidationError, match="posts"):
            PrivateDevelopmentInput(posts=posts[:count], fictional_authorized=True)
    for value in (False, 1, "true"):
        with pytest.raises(ValidationError):
            PrivateDevelopmentInput(posts=posts[:2], fictional_authorized=value)


def test_small_subsets_are_for_internal_simulations_only(proof):
    for subset in ([], proof["posts"][-1:]):
        data = proof | {
            "posts": subset,
            "clues": [],
            "inferences": [],
            "exposure_level": "no_rules_triggered",
        }
        Analysis.model_validate(data | {"run_status": "simulated"})
        with pytest.raises(ValidationError, match="simulation"):
            Analysis.model_validate(data)
        with pytest.raises(ValidationError, match="posts"):
            PrivateRecomputeInput(posts=subset, clues=[])


def test_private_selection_checks_its_sources_and_excludes_decisions(proof):
    clues = [{k: v for k, v in c.items() if k != "dismissed"} for c in proof["clues"]]
    data = {"posts": proof["posts"], "clues": clues, "excluded_post_ids": ["p2"]}
    PrivateRecomputeInput.model_validate(data)
    for invalid in (
        {"dismissed_clue_ids": ["missing"]},
        {"excluded_post_ids": ["p1", "p1"]},
        {"excluded_post_ids": ["missing"]},
        {"verified": True},
        {"inferences": []},
        {"fix": {}},
        {"exposure_level": "low"},
        {"clues": proof["clues"]},
    ):
        with pytest.raises(ValidationError):
            PrivateRecomputeInput.model_validate(data | invalid)


def test_public_demo_only_accepts_ids_resolved_against_saved_data(proof):
    saved = {"mira": Analysis.model_validate(proof)}
    selection = {
        "fixture_id": "mira",
        "excluded_post_ids": ["p1"],
        "dismissed_clue_ids": ["sol-birth"],
    }
    PublicDemoInput.model_validate(selection).validate_against(saved)
    for invalid in (
        {"fixture_id": "other"},
        {"excluded_post_ids": ["p0"]},
        {"dismissed_clue_ids": ["p1"]},
    ):
        with pytest.raises(ValueError, match="unknown"):
            PublicDemoInput.model_validate(selection | invalid).validate_against(saved)
    for key in (
        "posts",
        "clues",
        "files",
        "verified",
        "saved_run",
        "verification",
        "status",
    ):
        with pytest.raises(ValidationError, match="extra_forbidden"):
            PublicDemoInput.model_validate(selection | {key: True})


def test_single_post_extraction_resolves_quotes_against_the_original(proof):
    post = Post.model_validate(proof["posts"][2])
    clue = proof["clues"][1]
    del clue["dismissed"]
    result = ExtractionResult(post_id=post.id, clues=[clue])
    result.validate_against(post)
    with pytest.raises(ValueError, match="requested post"):
        result.validate_against(Post.model_validate(proof["posts"][3]))
    with pytest.raises(ValidationError, match="unknown occurrence post"):
        ExtractionResult(post_id="p1", clues=[clue])
    clue["occurrences"][0]["evidence_text"] = "invented quote"
    with pytest.raises(ValueError, match="does not match"):
        ExtractionResult(post_id=post.id, clues=[clue]).validate_against(post)


def test_extractor_cannot_supply_application_fields(proof):
    clue = proof["clues"][1]
    del clue["dismissed"]
    data = {"post_id": "p3", "clues": [clue]}
    for key in (
        "severity",
        "inferences",
        "actions",
        "fix",
        "verified",
        "verification",
        "exposure_level",
    ):
        with pytest.raises(ValidationError, match="extra_forbidden"):
            ExtractionResult.model_validate(data | {key: 1})
    for key in ("dismissed", "severity", "evidence_level", "verified"):
        with pytest.raises(ValidationError, match="extra_forbidden"):
            ExtractionResult(post_id="p3", clues=[clue | {key: True}])
