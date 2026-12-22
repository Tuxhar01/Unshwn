"""Independent, synthetic caption regressions. No labels, credentials or network."""

import json
from collections import Counter
from datetime import date
from io import BytesIO
from unittest.mock import Mock

import pytest
from PIL import Image

from app.contracts import BoundingBox, Post, PrivateDevelopmentInput
from app.evaluation import arms, scoring
from app.evaluation.arms import Answer, validate_baseline
from app.evaluation.inputs import Case
from app.extraction import service
from app.extraction.ocr import OcrResult, Word
from app.extraction.proposals import Rejection, parse_proposal
from app.extraction.providers import MockProvider, ProviderError
from app.inference.service import Scenario
from app.validation.extraction import merge_clues, validate_extraction
from app.validation.normalization import resolve_sources

EMPTY = OcrResult("empty", ())
ADDRESS = "Case.Test+notes@example.invalid"


def post(caption, order=1):
    return Post(
        id=f"post{order}", order=order, image_ref=f"img{order}.png", caption=caption
    )


def observation(kind, quote, subject="self", **fields):
    return {
        "type": kind,
        "source": "caption",
        "subject": subject,
        "evidence_text": quote,
        "time_context": "unknown",
        "place_context": "unknown",
        **fields,
    }


def proposal(source, *clues, facts=()):
    return parse_proposal(
        json.dumps({"clues": clues, "contextual_evidence": facts}), source
    )


def supplement(source, *clues, facts=()):
    origins = {}
    result, tentative = validate_extraction(
        proposal(source, *clues, facts=facts), source, EMPTY, supplement=origins
    )
    assert not tentative
    return result, origins


@pytest.mark.parametrize(
    "caption,token",
    [
        ("🎈 I’m Amélie. Born 2000-02-29.", "2000-02-29"),
        ("My date of birth: 29 February 2000", "29 February 2000"),
        ("I was born on February 29, 2000.", "February 29, 2000"),
        ("My DOB is 29/02/2000.", "29/02/2000"),
        ("My birthdate is 02/29/2000.", "02/29/2000"),
    ],
)
def test_empty_provider_response_gets_literal_spans_in_unicode(caption, token):
    source = post(f"👩🏽‍🎨 Café. {caption}\nMy own email address is {ADDRESS}!")
    result, origins = supplement(source)
    birth, contact = result.clues
    assert (
        birth.normalized_value == "2000-02-29" and contact.normalized_value == ADDRESS
    )
    for clue, text in ((birth, token), (contact, ADDRESS)):
        (occurrence,) = clue.occurrences
        assert origins[occurrence.id] == "deterministic"
        assert occurrence.source == "caption" and clue.subject == "self"
        assert occurrence.span.start == source.caption.index(text)
        assert occurrence.span.end == occurrence.span.start + len(text)
        assert occurrence.span.slice(source.caption) == occurrence.evidence_text == text


@pytest.mark.parametrize(
    "caption",
    [
        "My email is on this badge.",
        f"Email address: {ADDRESS}",
        f"That isn't my email: {ADDRESS}.",
        f"Her email is {ADDRESS}.",
        f"My email is {ADDRESS} or other@example.invalid.",
        "My email is bad..name@example.invalid.",
        "My email is one@sub-.invalid.",
        "My email is user@example.invalid/path.",
        "Born 2001-03-04.",
        "I’m Al. My sister came along. Born 2001-03-04.",
        "I’m Al. I’m Jan. Born 2001-03-04.",
        "My trip starts 2001-03-04.",
        "My birthday party is on 2001-03-04.",
        "I was not born on 2001-03-04.",
        "I was born on 03/04/2001.",
        "I was born on 2001-02-29.",
        "I was born on 2001-03-04 or 2001-03-05.",
        "My DOB: 2001-03-04. My DOB: 2001-03-05.",
        'She said, "I was born on 2001-03-04."',
    ],
)
def test_no_local_guess_for_missing_or_ambiguous_context(caption):
    result, origins = supplement(post(caption))
    assert not result.clues and not origins


@pytest.mark.parametrize(
    "caption,kind,quote,reason",
    [
        (
            "My email is printed below.",
            "contact",
            "My email is printed below.",
            "expected_owned_email",
        ),
        (
            f"My email is {ADDRESS}.",
            "contact",
            f"My email is {ADDRESS}.",
            "expected_owned_email",
        ),
        (
            f"My email is {ADDRESS}.",
            "contact",
            "notes@example.invalid",
            "expected_owned_email",
        ),
        (f"His email is {ADDRESS}.", "contact", ADDRESS, "expected_owned_email"),
        (
            "My DOB: 2000-02-29. Trip on 2023-11-01.",
            "birth_date",
            "2023-11-01",
            "missing_birth_context",
        ),
        (
            "My friend Ren was born on 1990-12-04.",
            "birth_date",
            "1990-12-04",
            "conflicting_owner",
        ),
    ],
)
def test_exact_quote_alone_is_insufficient(caption, kind, quote, reason):
    with pytest.raises(Rejection, match=reason):
        supplement(post(caption), observation(kind, quote))


def test_overlapping_model_and_local_evidence_keep_one_id_and_fact_reference():
    source = post(f"Email me at {ADDRESS}. I was born on 6 April 1993.")
    fact = {
        "predicate": "place_association",
        "subject": "self",
        "time_context": "unknown",
        "place_context": "unknown",
        "occurrence_indices": [0],
    }
    result, origins = supplement(
        source,
        observation("contact", ADDRESS, "unknown"),
        observation("birth_date", "I was born on 6 April 1993."),
        facts=[fact],
    )
    (resolved,) = resolve_sources([source], [result])
    contact, birth = resolved.clues
    assert contact.subject == birth.subject == "self"
    assert birth.normalized_value == "1993-04-06"
    assert birth.occurrences[0].evidence_text == "6 April 1993"
    assert resolved.contextual_evidence[0].occurrence_ids == [contact.occurrences[0].id]
    assert len(origins) == 2 and set(origins.values()) == {"both"}
    resolved.validate_against(source)


def test_repeated_values_keep_distinct_spans_and_owners():
    source = post(
        f"My email: {ADDRESS}. Reach me at {ADDRESS}. My friend Ren’s email is {ADDRESS}."
    )
    result, _ = supplement(source)
    own, other = merge_clues(resolve_sources([source], [result]))
    assert (own.subject, other.subject) == ("self", "Ren")
    assert len(own.occurrences) == 2 and len(other.occurrences) == 1
    assert len({o.span.start for o in own.occurrences + other.occurrences}) == 3


def test_no_deterministic_predictions_in_independent_baseline():
    source = post(f"Email me at {ADDRESS}. My birth date is 2000-02-29.")
    observed = validate_baseline(
        Answer(clues=[], inferences=[]), [(source, b"", EMPTY)]
    )
    assert not observed.clues and not observed.predictions


def test_model_only_phone_contact_remains_supported():
    source = post("My phone number is +1 202 555 0123.")
    assert not supplement(source)[0].clues
    result, origins = supplement(source, observation("contact", "+1 202 555 0123"))
    assert list(origins.values()) == ["provider"]
    assert resolve_sources([source], [result])[0].clues[0].subject == "self"


def test_diagnostics_distinguish_local_only_from_shared_evidence(monkeypatch):
    first, second = post(f"Contact me at {ADDRESS}."), post("My DOB: 2000-02-29.", 2)
    posts = [first, second]
    report, _ = extract_pair(
        monkeypatch,
        posts,
        [proposal(first, observation("contact", ADDRESS)), proposal(second)],
    )
    monkeypatch.setattr(arms, "extract_batch", Mock(return_value=report))
    case = Case(PrivateDevelopmentInput(posts=posts, fictional_authorized=True), {})
    observed = arms.pipeline(case, MockProvider())
    diagnostic = scoring.diagnose(
        "synthetic", scoring.Truth(Counter(), Counter()), observed
    )
    assert {c.type: c.caption_origin for c in diagnostic.predicted.clues} == {
        "contact": "both",
        "birth_date": "deterministic",
    }
    assert ADDRESS not in diagnostic.model_dump_json()


def extract_pair(monkeypatch, posts, replies, readings=(EMPTY, EMPTY)):
    batch = PrivateDevelopmentInput(posts=posts, fictional_authorized=True)
    buf = BytesIO()
    Image.new("RGB", (50, 24), "white").save(buf, format="PNG")
    monkeypatch.setattr(service, "recognize", Mock(side_effect=readings))
    provider = MockProvider()
    monkeypatch.setattr(provider, "extract", Mock(side_effect=replies))
    report = service.extract_batch(
        batch, {p.image_ref: buf.getvalue() for p in posts}, provider
    )
    scenario = Scenario.from_extraction(batch, report, as_of=date(2026, 1, 1))
    return report, scenario.recompute()


@pytest.mark.parametrize(
    "birthday,linked",
    [
        ("🎈 I'm Jo. Born 1993-04-06.", True),
        ("My friend Ren was born on 1993-04-06.", False),
        ("My friend Jo was born on 1993-04-06.", False),
    ],
)
def test_card_contact_and_separate_birth_declaration(monkeypatch, birthday, linked):
    first = post("I'm Jo. My email is on the badge.")
    second = post(birthday, 2)
    box = BoundingBox(x=0.1, y=0.2, width=0.6, height=0.15)
    ocr = OcrResult("ok", (Word(ADDRESS, box, (1, 1, 1)),))
    image = observation("contact", ADDRESS, source="image", box=box.model_dump())
    sentence = observation("contact", first.caption)
    report, result = extract_pair(
        monkeypatch,
        [first, second],
        [
            proposal(first, image, sentence),
            proposal(first, image),
            proposal(second),
        ],
        (ocr, EMPTY),
    )
    assert report.status == "complete"
    card, birth = report.posts
    assert card.issues[0].reason == "expected_owned_email" and card.attempts == 2
    assert list(card.provenance.values()) == ["ocr"]
    assert list(birth.caption_origins.values()) == ["deterministic"]
    assert len(result.clues) == 2
    assert [i.category for i in result.inferences] == (
        ["impersonation_risk"] if linked else []
    )


@pytest.mark.parametrize("failure", ["provider", "validation"])
def test_local_values_cannot_rescue_a_failed_request(monkeypatch, failure):
    first = post(f"Contact me at {ADDRESS}.")
    second = post("I was born on 1993-04-06.", 2)
    invalid = proposal(first, observation("contact", first.caption))
    failed = (
        [ProviderError("provider_failed", "http_503")]
        if failure == "provider"
        else [invalid, invalid]
    )
    report, result = extract_pair(
        monkeypatch, [first, second], [*failed, proposal(second)]
    )
    assert report.status == result.run_status == "incomplete"
    assert report.evidence is None and not result.inferences
    assert report.posts[0].result is None and not report.posts[0].caption_origins
    assert report.posts[1].result.clues
