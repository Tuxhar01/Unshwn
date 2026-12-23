"""New fictional sources, exercising the real validation and consolidation paths."""

import json
from datetime import date
from time import perf_counter
from unittest.mock import Mock

import pytest

from app.contracts import (
    BoundingBox,
    Post,
    PrivateDevelopmentInput,
    PrivateRecomputeInput,
)
from app.extraction import service
from app.extraction.ocr import OcrResult, Word
from app.extraction.proposals import Rejection, parse_proposal
from app.extraction.providers import MockProvider, ProviderError
from app.inference.service import Scenario
from app.validation.extraction import validate_extraction, word_box
from app.validation.normalization import resolve_sources

EMPTY = OcrResult("empty", ())


def source(caption, order=1):
    return Post(
        id=f"note{order}", order=order, caption=caption, image_ref=f"art{order}.png"
    )


def observation(kind, text, subject="self", **changes):
    return {
        "type": kind,
        "subject": subject,
        "source": "caption",
        "time_context": "unknown",
        "place_context": "unknown",
        "evidence_text": text,
        **changes,
    }


def proposed(post, clues, facts=()):
    return parse_proposal(
        json.dumps({"clues": clues, "contextual_evidence": facts}), post
    )


def reading(label, *, split=False):
    return OcrResult(
        "ok",
        tuple(
            Word(
                token,
                BoundingBox(x=0.03 + i * 0.18, y=0.28, width=0.15, height=0.1),
                (1, 1, i if split else 1),
            )
            for i, token in enumerate(label.split())
        ),
    )


def image(kind, ocr, subject="self", **changes):
    return observation(
        kind,
        " ".join(w.text for w in ocr.words),
        subject,
        source="image",
        box=word_box(ocr.words).model_dump(),
        **changes,
    )


def run_post(post, ocr, clues, facts=(), *, failure=None):
    provider = MockProvider()
    provider.extract = Mock(
        return_value=proposed(post, clues, facts), side_effect=failure
    )
    run = service.PostRun(post_id=post.id)
    service._request(run, post, b"", ocr, provider, perf_counter() + 44)
    return run


@pytest.mark.parametrize(
    "clock,canonical",
    [
        ("07:25", "07:25"),
        ("00:04", "00:04"),
        ("23:59", "23:59"),
        ("5:21 PM", "17:21"),
        ("4:06am", "04:06"),
        ("12 am", "00:00"),
        ("12 p.m.", "12:00"),
        ("12:36 a.m.", "00:36"),
        ("6\u202fPM", "18:00"),
    ],
)
def test_single_clock_preserves_unicode_context_and_citations(clock, canonical):
    phrase = f"every Wednesday at {clock}"
    post = source(f"🚲 Café run! I leave {phrase} from Brookfern.")
    context = {
        "subject": "Ren",
        "time_context": "Wednesdays",
        "place_context": "Brookfern",
    }
    fact = {"predicate": "repetition", "occurrence_indices": [0], **context}
    model = proposed(post, [observation("routine_time", phrase, **context)], [fact])
    result, _ = validate_extraction(model, post, EMPTY)
    (clue,) = result.clues
    (item,) = clue.occurrences
    assert clue.normalized_value == canonical
    assert (clue.subject, clue.time_context, clue.place_context) == (
        "Ren",
        "Wednesdays",
        "Brookfern",
    )
    assert item.span.start == post.caption.index(clock)
    assert item.span.end == item.span.start + len(clock)
    assert item.evidence_text == item.span.slice(post.caption) == clock
    assert result.contextual_evidence[0].occurrence_ids == [item.id]
    data = PrivateRecomputeInput(
        posts=[post, source("Unrelated.", 2)],
        clues=result.clues,
        contextual_evidence=result.contextual_evidence,
    )
    Scenario(data, as_of=date(2026, 2, 1)).recompute()
    data.clues[0].normalized_value = "15:43"
    with pytest.raises(ValueError, match="unsubstantiated"):
        Scenario(data, as_of=date(2026, 2, 1))


@pytest.mark.parametrize(
    "phrase",
    [
        "around seven",
        "at 6",
        "at 7:45",
        "at 25:15",
        "at 21:67",
        "around 13:15 pm",
        "at 00:50 AM",
        "from 06:30 to 10:45",
        "around 6 or 8 pm",
        "at 10:40:50",
        "on 2024-01-31",
        "at 08:00 am/pm",
        "at 10:05 PM or AM",
        "at 10:05 AM PM",
    ],
)
def test_ambiguous_or_invalid_clock_is_never_guessed(phrase):
    post = source(phrase)
    raw = proposed(post, [observation("routine_time", phrase)])
    with pytest.raises(Rejection, match="routine_time"):
        validate_extraction(raw, post, EMPTY)


@pytest.mark.parametrize(
    "caption,quote",
    [
        ("Arriving at 03:25 PM.", "03:25"),
        ("See you at 18:15.", "8:15"),
        ("Shift at 10:05 or 12:05.", "10:05"),
    ],
)
def test_partial_clock_cannot_borrow_context_outside_quote(caption, quote):
    post = source(caption)
    with pytest.raises(Rejection, match="routine_time"):
        validate_extraction(
            proposed(post, [observation("routine_time", quote)]), post, EMPTY
        )


def test_ocr_clock_keeps_original_line_and_box():
    post = source("My shift schedule.")
    ocr = reading("Fridays 3:50 PM")
    run = run_post(post, ocr, [image("routine_time", ocr)])
    (clue,) = run.result.clues
    (item,) = clue.occurrences
    assert clue.normalized_value == "15:50"
    assert item.evidence_text == "Fridays 3:50 PM" and item.box == word_box(ocr.words)
    assert item.span is None and run.provenance[item.id] == "ocr"


def test_enrollment_and_one_named_ocr_line_can_recover_an_omission():
    post = source("I study at the college shown on this sign.")
    ocr = reading("Silverbirch College")
    run = run_post(post, ocr, [])
    (clue,) = run.result.clues
    (item,) = clue.occurrences
    assert (clue.type, clue.normalized_value, clue.subject) == (
        "institution",
        "Silverbirch College",
        "self",
    )
    assert (
        item.box == word_box(ocr.words) and item.evidence_text == clue.normalized_value
    )
    assert run.provenance[item.id] == "ocr"
    assert run.sign_context.image_occurrence_id == item.id
    assert run.sign_context.span.slice(post.caption) == post.caption
    assert not run.result.contextual_evidence and clue.place_context == "unknown"
    # Provider-supplied evidence uses its original ID, with no duplicate.
    supplied = run_post(post, ocr, [image("institution", ocr)])
    assert len(supplied.result.clues) == 1 and not supplied.tentative_institutions
    assert supplied.result.clues[0].occurrences[0].id.endswith("-o0")
    # The independent single-prompt path never receives pipeline supplements.
    bare, _ = validate_extraction(proposed(post, []), post, ocr)
    assert not bare.clues


@pytest.mark.parametrize(
    "caption,label,split",
    [
        ("I visited the college on this sign.", "Silverbirch College", False),
        ("My friend attends the college on this sign.", "Silverbirch College", False),
        (
            "I attend the college on this sign. Not anymore!",
            "Silverbirch College",
            False,
        ),
        ("I attend the college on this sign.", "Silverbirch College", True),
        ("I attend the university on this sign.", "Silverbirch College", False),
        ("My final year at the college on this sign.", "College Running Club", False),
        ("My final year at the college on this sign.", "Community College", False),
        ("I attend the college on this sign.", "Rose College Glen College", False),
        ("I attend the college on this sign.", "Rose Academy Glen College", False),
        ("I attend the college on this sign.", "Silverbirch College Parking", False),
    ],
)
def test_no_affiliation_from_ambiguous_evidence(caption, label, split):
    run = run_post(source(caption), reading(label, split=split), [])
    assert run.status == "complete" and not run.result.clues


def test_no_supplement_can_rescue_bad_ocr_geometry_or_a_failed_provider():
    post = source("I attend the academy on this sign.")
    ocr = reading("Sunvale Academy")
    bad = image("institution", ocr)
    bad["box"]["y"] = 0.8
    invalid = run_post(post, ocr, [bad])
    assert (
        invalid.result is None
        and invalid.issues[-1].reason == "unconfirmed_ocr_location"
    )
    failed = run_post(
        post, ocr, [], failure=ProviderError("provider_failed", "http_503")
    )
    assert failed.result is None and failed.status == "incomplete"


def test_ambiguous_town_sign_requires_one_compatible_ocr_line():
    post = source("I live in the city on this sign.")
    pointer = observation("home_area", post.caption)
    split = reading("Hallow Vale", split=True)
    invalid = run_post(post, split, [image("landmark", split)])
    assert (
        invalid.result is None
        and invalid.issues[-1].reason == "unconfirmed_ocr_location"
    )
    for ocr, location in [
        (split, "unknown"),
        (reading("Hallow"), "Elsewhere"),
    ]:
        # A validated single word still cannot resolve competing sign lines.
        run = run_post(
            post,
            ocr,
            [pointer, image("landmark", reading("Hallow"), place_context=location)],
        )
        (clue,) = run.result.clues
        assert clue.type == "landmark" and run.sign_context.correction is None
    assert not run_post(post, EMPTY, [pointer]).result.clues


def test_resident_is_not_linked_to_author_with_same_name(monkeypatch):
    label = reading("Harrowlin")
    other = source("My friend Rian lives in the district shown on the sign.")
    own = source("I'm Rian. I leave home every day at 16:55.", 2)
    home = run_post(other, label, [image("landmark", label, "Rian")])
    routine = run_post(own, EMPTY, [observation("routine_time", "16:55")])
    monkeypatch.setattr(service, "_extract_one", Mock(side_effect=[home, routine]))
    batch = PrivateDevelopmentInput(posts=[other, own], fictional_authorized=True)
    report = service.extract_batch(batch, {}, MockProvider())
    area, clock = report.evidence.clues
    assert area.subject == "friend Rian" and clock.subject == "self"
    assert report.posts[0].result.clues[0].subject == area.subject


def test_named_resident_keeps_one_ocr_value_and_caption_as_context():
    post = source("My friend Neri lives in the village named on the sign.")
    ocr = reading("Amberfold")
    pointer = observation("home_area", post.caption, "Neri")
    fact = {
        "predicate": "place_association",
        "subject": "Neri",
        "place_context": "Amberfold",
        "time_context": "unknown",
        "occurrence_indices": [0],
    }
    run = run_post(post, ocr, [pointer, image("landmark", ocr, "Neri")], [fact])
    (resolved,) = resolve_sources([post], [run.result])
    (home,) = resolved.clues
    assert (home.type, home.subject, home.normalized_value) == (
        "home_area",
        "Neri",
        "Amberfold",
    )
    (item,) = home.occurrences
    assert item.id.endswith("-o1") and item.box == ocr.words[0].box
    assert run.sign_context.image_occurrence_id == item.id
    (reference,) = run.sign_context.references
    assert reference.occurrences[0].span.slice(post.caption) == post.caption
    assert not resolved.contextual_evidence
    assert run.tentative_contextual_evidence[0].occurrence_ids == [
        reference.occurrences[0].id
    ]


@pytest.mark.parametrize(
    "caption,label,owner",
    [
        ("I visited the town on this sign.", "Amberfold", "self"),
        ("I used to live in the town on this sign.", "Amberfold", "self"),
        ("I live near the town on this sign.", "Amberfold", "self"),
        ("I live in the town on this sign.", "Amberfold", "unknown"),
        ("My friend Neri lives in the town on this sign.", "Amberfold", "self"),
        ("I live in the town on this sign.", "Amberfold Station", "self"),
        ("I live in the town on this sign.", "Sunvale Academy", "self"),
    ],
)
def test_no_landmark_promotion_without_clear_compatible_residence(
    caption, label, owner
):
    ocr = reading(label)
    run = run_post(source(caption), ocr, [image("landmark", ocr, owner)])
    (clue,) = run.result.clues
    assert clue.type == "landmark" and clue.subject == owner


@pytest.mark.parametrize(
    "text",
    [
        "Home in the district pictured on that sign after my evening walk.",
        "My home is in the village shown on the sign. Home before dusk.",
        "I live in the town on that sign after work.",
    ],
)
def test_home_timing_keeps_one_explicit_sign_binding(text):
    ocr = reading("Greywick Hollow")
    run = run_post(source(text), ocr, [image("home_area", ocr)])
    (area,) = run.result.clues
    assert area.normalized_value == "Greywick Hollow"
    assert area.occurrences[0].box == word_box(ocr.words)


@pytest.mark.parametrize(
    "text",
    [
        "I visited the village on this sign after dinner.",
        "I live in the town on this sign. Home in a different town.",
        "My friend Juno lives in the district on this sign. Home after work.",
        "I live in the town on this sign. Actually I moved.",
        "I live near the village on this sign. Home after school.",
    ],
)
def test_timing_does_not_override_visits_other_people_or_conflict(text):
    ocr = reading("Greywick Hollow")
    run = run_post(source(text), ocr, [image("home_area", ocr)])
    assert not run.result and not run.retained_clues
    assert run.issues[-1].reason == "unconfirmed_residence"
