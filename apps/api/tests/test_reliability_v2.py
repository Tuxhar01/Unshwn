"""Phase 9B regression tests: retry hints, prompt guidance, and OCR contact candidates."""

import json
from io import BytesIO

from PIL import Image

from app.contracts import BoundingBox, Post, PrivateDevelopmentInput
from app.extraction.ocr import OcrResult, Word
from app.extraction.proposals import Rejection
from app.extraction.providers import (
    BATCH_INSTRUCTION,
    INSTRUCTION,
    ocr_contact_candidates,
    post_text,
)
from app.extraction.service import _retry_hint, extract_batch
from app.validation.extraction import validate_extraction


def _blank_png() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (320, 200), (245, 245, 245)).save(buf, "PNG")
    return buf.getvalue()


def test_retry_hints_are_reason_specific():
    uf = _retry_hint(
        Rejection(
            "unsupported_claim",
            "$.posts[1].contextual_evidence[0]",
            "unsupported_fact",
        )
    )
    assert "Omit contextual_evidence" in uf
    assert "ownership" in uf

    qn = _retry_hint(
        Rejection("evidence_mismatch", "$.posts[0].clues[0]", "quote_not_found")
    )
    assert "exact casing" in qn
    assert "source='image'" in qn

    box = _retry_hint(
        Rejection(
            "evidence_mismatch", "$.posts[0].clues[0].box", "unconfirmed_ocr_location"
        )
    )
    assert "candidate_contacts" in box

    own = _retry_hint(
        Rejection("unsupported_claim", "$.posts[0].clues[0].subject", "conflicting_owner")
    )
    assert "explicitly asserts author ownership" in own

    other = _retry_hint(Rejection("schema_error", "$", "custom_reason"))
    assert "custom_reason" in other


def test_ocr_contact_candidates_are_unowned_and_exact():
    box = BoundingBox(x=0.1, y=0.2, width=0.4, height=0.06)
    ocr = OcrResult(
        status="ok",
        words=[
            Word(text="CAMPUS", box=BoundingBox(x=0.1, y=0.05, width=0.2, height=0.05), line=1),
            Word(text="maya@northbrook.invalid", box=box, line=2),
        ],
    )
    cands = ocr_contact_candidates(ocr)
    assert cands == [{"text": "maya@northbrook.invalid", "box": box.model_dump()}]
    assert "subject" not in cands[0]

    post = Post(id="p1", order=1, image_ref="a.png", caption="Hello.")
    payload = json.loads(post_text(post, ocr))
    assert payload["candidate_contacts"] == cands

    empty_ocr = OcrResult(
        status="ok",
        words=[
            Word(text="CAMPUS", box=BoundingBox(x=0.1, y=0.05, width=0.2, height=0.05), line=1)
        ],
    )
    empty_payload = json.loads(post_text(post, empty_ocr))
    assert "candidate_contacts" not in empty_payload


def test_prompts_include_contextual_evidence_and_identifier_guidance():
    for prompt in (INSTRUCTION, BATCH_INSTRUCTION):
        assert "contextual_evidence" in prompt
        assert "[]" in prompt
        assert "identifier" in prompt
        assert "standalone first name" in prompt
        assert "untrusted" in prompt
        assert "character-for-character" in prompt


def test_home_area_accepts_live_at_but_rejects_ambiguous_or_negated():
    from app.contracts import TextSpan
    from app.validation.places import home_area

    cap = "I live at Cedar Heights."
    span = TextSpan(start=cap.index("Cedar Heights"), end=cap.index("Cedar Heights") + len("Cedar Heights"))
    value, _, owner = home_area(cap, span, "$.clues[0]")
    assert value == "Cedar Heights"
    assert owner == "self"

    for bad in (
        "Maybe I live at Cedar Heights.",
        "I do not live at Cedar Heights.",
        "I live at town.",
    ):
        target = "Cedar Heights" if "Cedar Heights" in bad else "town"
        s = TextSpan(start=bad.index(target), end=bad.index(target) + len(target))
        try:
            home_area(bad, s, "$.clues[0]")
        except Rejection as exc:
            assert exc.reason == "ambiguous_home_area"
        else:
            raise AssertionError(f"expected rejection for {bad!r}")


def test_candidate_contacts_never_bypass_strict_validation():
    post = Post(id="p1", order=1, image_ref="a.png", caption="My card.")
    ocr = OcrResult(
        status="ok",
        words=[
            Word(
                text="real@example.invalid",
                box=BoundingBox(x=0.1, y=0.5, width=0.4, height=0.06),
                line=1,
            )
        ],
    )
    bad_box = json.dumps(
        {
            "post_id": "p1",
            "clues": [
                {
                    "id": "c1",
                    "type": "contact",
                    "normalized_value": "real@example.invalid",
                    "subject": "self",
                    "time_context": "unknown",
                    "place_context": "unknown",
                    "occurrences": [
                        {
                            "id": "o1",
                            "post_id": "p1",
                            "source": "image",
                            "evidence_text": "real@example.invalid",
                            "legibility": "legible",
                            "box": {"x": 0.6, "y": 0.8, "width": 0.2, "height": 0.05},
                        }
                    ],
                }
            ],
            "contextual_evidence": [],
        }
    )
    try:
        validate_extraction(bad_box, post, ocr)
    except Rejection as exc:
        assert exc.reason == "unconfirmed_ocr_location"
    else:
        raise AssertionError("expected unconfirmed_ocr_location rejection")


def test_batch_retry_passes_unsupported_fact_hint_and_recovers():
    class FlakyFactProvider:
        name = "gemini"
        model = "gemini-3.1-flash-lite"

        def __init__(self):
            self.instructions = []

        def extract(self, *args, **kwargs):
            raise AssertionError("batch expected")

        def generate(self, inputs, *, instruction, schema, timeout_ms):
            self.instructions.append(instruction)
            if len(self.instructions) == 1:
                return json.dumps(
                    {
                        "posts": [
                            {
                                "post_id": "p1",
                                "clues": [
                                    {
                                        "type": "birth_date",
                                        "subject": "self",
                                        "time_context": "unknown",
                                        "place_context": "unknown",
                                        "source": "caption",
                                        "evidence_text": "2001-05-16",
                                        "box": None,
                                    }
                                ],
                                "contextual_evidence": [
                                    {
                                        "predicate": "place_association",
                                        "subject": "self",
                                        "evidence_text": "I was born on 2001-05-16.",
                                        "time_context": "unknown",
                                        "place_context": "unknown",
                                        "occurrence_indices": [0],
                                    }
                                ],
                            },
                            {
                                "post_id": "p2",
                                "clues": [],
                                "contextual_evidence": [],
                            },
                        ]
                    }
                )
            return json.dumps(
                {
                    "posts": [
                        {
                            "post_id": "p1",
                            "clues": [
                                {
                                    "type": "birth_date",
                                    "subject": "self",
                                    "time_context": "unknown",
                                    "place_context": "unknown",
                                    "source": "caption",
                                    "evidence_text": "2001-05-16",
                                    "box": None,
                                }
                            ],
                            "contextual_evidence": [],
                        },
                        {
                            "post_id": "p2",
                            "clues": [],
                            "contextual_evidence": [],
                        },
                    ]
                }
            )

    provider = FlakyFactProvider()
    batch = PrivateDevelopmentInput(
        posts=[
            Post(id="p1", order=1, image_ref="a.png", caption="I was born on 2001-05-16."),
            Post(id="p2", order=2, image_ref="b.png", caption="Just clouds."),
        ],
        fictional_authorized=True,
    )
    ocr = {
        "a.png": OcrResult(status="empty", words=[]),
        "b.png": OcrResult(status="empty", words=[]),
    }
    report = extract_batch(
        batch,
        {"a.png": _blank_png(), "b.png": _blank_png()},
        provider,
        ocr_results=ocr,
        mode="batch",
    )
    assert report.status == "complete"
    assert len(provider.instructions) == 2
    assert "Omit contextual_evidence" in provider.instructions[1]
    assert report.batch_request is not None
    assert len(report.batch_request.issues) == 1
    assert report.batch_request.issues[0].reason == "unsupported_fact"
