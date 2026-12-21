import pytest
from pydantic import ValidationError

from app.contracts import Analysis, BoundingBox, Clue, Occurrence, Post, TextSpan


def test_proof_round_trip_preserves_sources_and_subjects(proof):
    analysis = Analysis.model_validate(proof)
    assert Analysis.model_validate_json(analysis.model_dump_json()) == analysis
    assert analysis.model_dump(exclude_none=True) == proof
    contact, own_date, other_date = analysis.clues
    assert [o.post_id for o in contact.occurrences] == ["p1", "p2"]
    assert all(
        o.box and o.evidence_text == contact.normalized_value
        for o in contact.occurrences
    )
    assert contact.subject == own_date.subject != other_date.subject
    assert analysis.inferences[0].support_sets == [[contact.id, own_date.id]]
    assert all(o.post_id != "p5" for clue in analysis.clues for o in clue.occurrences)


@pytest.mark.parametrize(
    "change", [{"order": "1"}, {"order": True}, {"caption": 2}, {"extra": 1}]
)
def test_post_rejects_coercion_and_unexpected_fields(proof, change):
    with pytest.raises(ValidationError):
        Post.model_validate(proof["posts"][0] | change)


def test_requires_explicit_context_and_nonempty_occurrences(proof):
    clue = proof["clues"][0]
    for field in ("subject", "time_context", "place_context"):
        with pytest.raises(ValidationError, match=field):
            Clue.model_validate({k: v for k, v in clue.items() if k != field})
    with pytest.raises(ValidationError, match="occurrences"):
        Clue.model_validate(clue | {"occurrences": []})


@pytest.mark.parametrize(
    ("collection", "field"),
    [("posts", "id"), ("posts", "order"), ("clues", "id")],
)
def test_duplicate_identity(proof, collection, field):
    proof[collection][1][field] = proof[collection][0][field]
    with pytest.raises(ValidationError, match="duplicate"):
        Analysis.model_validate(proof)


def test_finding_cannot_reuse_its_evidence_id(proof):
    proof["inferences"][0]["id"] = "contact-card"
    with pytest.raises(ValidationError, match="duplicate analysis ID"):
        Analysis.model_validate(proof)


def test_occurrence_ids_are_unique_across_clues_and_resolve_to_posts(proof):
    occurrence = proof["clues"][2]["occurrences"][0]
    occurrence["id"] = "mira-date"
    with pytest.raises(ValidationError, match="duplicate occurrence"):
        Analysis.model_validate(proof)
    occurrence.update(id="sol-date", post_id="unknown")
    with pytest.raises(ValidationError, match="unknown occurrence post"):
        Analysis.model_validate(proof)


def test_context_fact_loses_support_when_its_occurrence_is_missing(proof):
    proof["contextual_evidence"] = [
        {
            "id": "repeated-email",
            "predicate": "repetition",
            "subject": "mira",
            "time_context": "unknown",
            "place_context": "unknown",
            "occurrence_ids": ["contact-card", "contact-poster"],
        }
    ]
    Analysis.model_validate(proof)
    proof["clues"][0]["occurrences"].pop()
    with pytest.raises(ValidationError, match="contextual occurrence"):
        Analysis.model_validate(proof)


def test_geometry_source_and_metadata_constraints(proof):
    image = proof["clues"][0]["occurrences"][0]
    for fields in (
        {"box": None},
        {"span": {"start": 0, "end": 1}},
        {"source": "caption"},
    ):
        with pytest.raises(ValidationError, match="location"):
            Occurrence.model_validate(image | fields)

    gps = {
        "id": "gps",
        "post_id": "p1",
        "source": "metadata",
        "legibility": "explicit",
        "evidence_text": "present",
    }
    with pytest.raises(ValidationError, match="location"):
        Occurrence.model_validate(gps)
    gps["metadata_field"] = "gps_present"
    Occurrence.model_validate(gps)
    with pytest.raises(ValidationError, match="presence only"):
        Occurrence.model_validate(gps | {"evidence_text": "0,0"})
    with pytest.raises(ValidationError, match="coordinates"):
        Clue.model_validate(
            proof["clues"][0] | {"occurrences": [gps], "normalized_value": "0,0"}
        )


@pytest.mark.parametrize(
    "change",
    [
        {"x": -0.1},
        {"width": 0},
        {"height": -1},
        {"x": 0.6},
        {"y": 0.6},
        {"y": float("nan")},
    ],
)
def test_rejects_invalid_image_bounds(change):
    with pytest.raises(ValidationError):
        BoundingBox.model_validate(
            {"x": 0.5, "y": 0.5, "width": 0.5, "height": 0.5} | change
        )


def test_half_open_caption_offsets_count_code_points(proof):
    caption = proof["posts"][2]["caption"]
    assert TextSpan(start=0, end=1).slice(caption) == "🎂"
    assert TextSpan(start=26, end=36).slice(caption) == "2001-05-16"
    occurrence = proof["clues"][1]["occurrences"][0]
    for start, end in [(-1, 1), (4, 4), (3, 1), (26, 38), (27, 37)]:
        occurrence["span"] = {"start": start, "end": end}
        with pytest.raises(ValidationError, match="span"):
            Analysis.model_validate(proof)


@pytest.mark.parametrize("severity", [0, 6, "4", True])
def test_severity_bounds_and_type(proof, severity):
    proof["inferences"][0]["severity"] = severity
    with pytest.raises(ValidationError, match="severity"):
        Analysis.model_validate(proof)


@pytest.mark.parametrize(
    "sets",
    [
        [],
        [[]],
        [["missing"]],
        [["mira-contact", "mira-contact"]],
        [["mira-contact", "mira-birth"], ["mira-birth", "mira-contact"]],
    ],
)
def test_invalid_support_sets(proof, sets):
    proof["inferences"][0]["support_sets"] = sets
    with pytest.raises(ValidationError, match="support"):
        Analysis.model_validate(proof)


def test_dismissed_evidence_cannot_sustain_a_finding(proof):
    proof["clues"][0]["dismissed"] = True
    with pytest.raises(ValidationError, match="dismissed clue"):
        Analysis.model_validate(proof)
